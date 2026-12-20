"""The blackboard: shared memory every agent reads from and writes to.

Goals, tasks and notes live in SQLite, so a half-finished job survives crashes,
cooldowns and restarts. That is what makes pause/resume possible.
"""
import json
import sqlite3
import threading
import time
from contextlib import contextmanager

SCHEMA = """
CREATE TABLE IF NOT EXISTS goals(
  id INTEGER PRIMARY KEY, text TEXT, mode TEXT, status TEXT, final TEXT,
  created REAL, updated REAL);
CREATE TABLE IF NOT EXISTS tasks(
  id INTEGER PRIMARY KEY, goal_id INTEGER, idx INTEGER, role TEXT, title TEXT,
  instruction TEXT, deps TEXT, status TEXT, result TEXT, key_name TEXT, pin TEXT,
  attempts INTEGER DEFAULT 0, created REAL, updated REAL);
CREATE TABLE IF NOT EXISTS notes(
  id INTEGER PRIMARY KEY, goal_id INTEGER, kind TEXT, content TEXT, source TEXT, created REAL);
CREATE INDEX IF NOT EXISTS tasks_goal ON tasks(goal_id, idx);
"""

MAX_ATTEMPTS = 3


class Blackboard:
    def __init__(self, path):
        self.path = str(path)
        self.lock = threading.Lock()
        with self._conn() as c:
            c.executescript(SCHEMA)

    @contextmanager
    def _conn(self):
        c = sqlite3.connect(self.path, timeout=30)
        c.row_factory = sqlite3.Row
        try:
            c.execute("PRAGMA journal_mode=WAL")
        except sqlite3.DatabaseError:
            pass
        try:
            yield c
            c.commit()
        finally:
            c.close()

    # ---- goals -----------------------------------------------------------
    def create_goal(self, text, mode):
        now = time.time()
        with self.lock, self._conn() as c:
            cur = c.execute(
                "INSERT INTO goals(text,mode,status,created,updated) VALUES(?,?,?,?,?)",
                (text, mode, "queued", now, now))
            return cur.lastrowid

    def goal(self, goal_id):
        with self._conn() as c:
            r = c.execute("SELECT * FROM goals WHERE id=?", (goal_id,)).fetchone()
            return dict(r) if r else None

    def goals(self, limit=20):
        with self._conn() as c:
            return [dict(r) for r in c.execute(
                "SELECT * FROM goals ORDER BY id DESC LIMIT ?", (limit,))]

    def set_goal_status(self, goal_id, status, final=None):
        with self.lock, self._conn() as c:
            if final is None:
                c.execute("UPDATE goals SET status=?, updated=? WHERE id=?", (status, time.time(), goal_id))
            else:
                c.execute("UPDATE goals SET status=?, final=?, updated=? WHERE id=?",
                          (status, final, time.time(), goal_id))

    # ---- tasks -----------------------------------------------------------
    def add_tasks(self, goal_id, tasks):
        now = time.time()
        with self.lock, self._conn() as c:
            for i, t in enumerate(tasks):
                c.execute(
                    "INSERT INTO tasks(goal_id,idx,role,title,instruction,deps,status,pin,created,updated)"
                    " VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (goal_id, i, t["role"], t["title"], t["instruction"],
                     json.dumps(t.get("deps", [])), "pending", t.get("pin"), now, now))

    def log_step(self, goal_id, role, title, instruction, result, key_name):
        """Record a finished step for modes that run sequentially (quick/thinking)."""
        now = time.time()
        with self.lock, self._conn() as c:
            n = c.execute("SELECT COUNT(*) FROM tasks WHERE goal_id=?", (goal_id,)).fetchone()[0]
            c.execute(
                "INSERT INTO tasks(goal_id,idx,role,title,instruction,deps,status,result,key_name,attempts,created,updated)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (goal_id, n, role, title, instruction, "[]", "done", result, key_name, 1, now, now))

    def tasks(self, goal_id):
        with self._conn() as c:
            return [dict(r) for r in c.execute(
                "SELECT * FROM tasks WHERE goal_id=? ORDER BY idx", (goal_id,))]

    def claim_next(self, goal_id, worker=""):
        """Atomically take the next pending task whose dependencies are done."""
        with self.lock, self._conn() as c:
            c.execute("BEGIN IMMEDIATE")
            rows = c.execute("SELECT * FROM tasks WHERE goal_id=? ORDER BY idx", (goal_id,)).fetchall()
            status = {r["idx"]: r["status"] for r in rows}
            now = time.time()
            for r in rows:
                if r["status"] != "pending":
                    continue
                deps = json.loads(r["deps"] or "[]")
                if any(status.get(d) == "failed" for d in deps):
                    c.execute("UPDATE tasks SET status='failed', result=?, updated=? WHERE id=?",
                              ("a task this one depends on failed", now, r["id"]))
                    status[r["idx"]] = "failed"
                    continue
                if all(status.get(d) == "done" for d in deps):
                    c.execute("UPDATE tasks SET status='running', attempts=attempts+1, updated=? WHERE id=?",
                              (now, r["id"]))
                    task = dict(r)
                    task["status"] = "running"
                    return task
            return None

    def complete(self, task_id, result, key_name):
        with self.lock, self._conn() as c:
            c.execute("UPDATE tasks SET status='done', result=?, key_name=?, updated=? WHERE id=?",
                      (result, key_name, time.time(), task_id))

    def fail(self, task_id, error, final=False):
        """Put a task back in the queue, or mark it failed after MAX_ATTEMPTS tries."""
        with self.lock, self._conn() as c:
            att = c.execute("SELECT attempts FROM tasks WHERE id=?", (task_id,)).fetchone()["attempts"]
            status = "failed" if (final or att >= MAX_ATTEMPTS) else "pending"
            c.execute("UPDATE tasks SET status=?, result=?, updated=? WHERE id=?",
                      (status, error, time.time(), task_id))

    def requeue(self, task_id):
        """Give a task back without counting the attempt (e.g. all keys cooling down)."""
        with self.lock, self._conn() as c:
            c.execute("UPDATE tasks SET status='pending', attempts=MAX(attempts-1,0), updated=? WHERE id=?",
                      (time.time(), task_id))

    def reset_running(self, goal_id):
        """After a crash or pause: anything marked running goes back to pending."""
        with self.lock, self._conn() as c:
            c.execute("UPDATE tasks SET status='pending', attempts=MAX(attempts-1,0) "
                      "WHERE goal_id=? AND status='running'", (goal_id,))

    def open_count(self, goal_id):
        with self._conn() as c:
            return c.execute(
                "SELECT COUNT(*) FROM tasks WHERE goal_id=? AND status IN ('pending','running')",
                (goal_id,)).fetchone()[0]

    def results(self, goal_id, idxs):
        if not idxs:
            return []
        with self._conn() as c:
            q = ",".join("?" * len(idxs))
            rows = c.execute(
                f"SELECT idx,title,result FROM tasks WHERE goal_id=? AND status='done' AND idx IN ({q}) ORDER BY idx",
                (goal_id, *idxs)).fetchall()
            return [(r["idx"], r["title"], r["result"]) for r in rows]

    # ---- notes (shared findings) -----------------------------------------
    def add_note(self, goal_id, kind, content, source=""):
        with self.lock, self._conn() as c:
            c.execute("INSERT INTO notes(goal_id,kind,content,source,created) VALUES(?,?,?,?,?)",
                      (goal_id, kind, content, source, time.time()))

    def notes(self, goal_id):
        with self._conn() as c:
            return [dict(r) for r in c.execute(
                "SELECT * FROM notes WHERE goal_id=? ORDER BY id", (goal_id,))]
