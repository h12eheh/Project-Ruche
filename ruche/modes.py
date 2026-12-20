"""Modes are recipes. Three built in: quick, thinking, swarm.

Add your own by copying a block in config/modes.toml and changing the roles,
passes or worker count. `kind` picks which recipe runs.
"""
import json
import shutil
import subprocess
import threading
import time

from .agents import run_agent
from .router import NoKeysAvailable, NoMatchingKey


class Paused(Exception):
    pass


def notify(title, text):
    """Phone notification when a job finishes (needs termux-api; silently skipped otherwise)."""
    exe = shutil.which("termux-notification")
    if exe:
        try:
            subprocess.run([exe, "--title", title, "--content", text[:200]], timeout=10)
        except Exception:
            pass


def parse_plan(text, valid_roles, max_tasks, fallback_goal):
    """Turn the planner's JSON into clean tasks. Never raises; falls back to one task."""
    tasks = []
    try:
        start, end = text.index("["), text.rindex("]") + 1
        items = json.loads(text[start:end])
    except ValueError:
        items = []
    mapping = {}
    for orig, item in enumerate(items if isinstance(items, list) else []):
        if not isinstance(item, dict) or not str(item.get("instruction", "")).strip():
            continue
        if len(tasks) >= max_tasks:
            break
        role = item.get("role") if item.get("role") in valid_roles else "assistant"
        deps = []
        for d in item.get("deps", []) if isinstance(item.get("deps"), list) else []:
            if isinstance(d, int) and d in mapping:
                deps.append(mapping[d])
        mapping[orig] = len(tasks)
        tasks.append({
            "role": role,
            "title": str(item.get("title") or f"Task {len(tasks)}")[:80],
            "instruction": str(item["instruction"]),
            "deps": sorted(set(deps)),
        })
    if not tasks:
        tasks = [{"role": "assistant", "title": "Do the goal", "instruction": fallback_goal, "deps": []}]
    return tasks


class Engine:
    def __init__(self, cfg, router, bb, plugins, approve=None, log=None):
        self.cfg, self.router, self.bb, self.plugins = cfg, router, bb, plugins
        self.approve = approve
        self.log = log or (lambda msg: None)

    # ---- public ----------------------------------------------------------
    def create_goal(self, text, mode="quick"):
        if mode not in self.cfg.modes:
            raise ValueError(f"unknown mode '{mode}'. Modes: {', '.join(self.cfg.modes)}")
        return self.bb.create_goal(text, mode)

    def execute(self, goal_id, pin=None):
        goal = self.bb.goal(goal_id)
        mode = self.cfg.modes[goal["mode"]]
        self.bb.set_goal_status(goal_id, "running")
        try:
            runner = getattr(self, f"_run_{mode.get('kind', goal['mode'])}")
            final = runner(goal, mode, pin)
            self.bb.set_goal_status(goal_id, "done", final)
            notify("Ruche: done", goal["text"][:80])
            return final
        except Paused as e:
            self.bb.set_goal_status(goal_id, "paused", str(e))
            notify("Ruche: paused", str(e))
            return None
        except NoKeysAvailable as e:
            msg = f"Paused: all matching keys are cooling down (about {int(e.wait)}s). Resume later."
            self.bb.set_goal_status(goal_id, "paused", msg)
            return None
        except Exception as e:
            self.bb.set_goal_status(goal_id, "failed", f"{type(e).__name__}: {e}")
            raise

    def resume(self, goal_id, pin=None):
        self.bb.reset_running(goal_id)
        return self.execute(goal_id, pin)

    # ---- helpers ---------------------------------------------------------
    def _agent(self, role, instruction, context="", pin=None):
        return run_agent(self.router, self.cfg, self.plugins, role, instruction,
                         context=context, pin=pin, approve=self.approve, log=self.log)

    def _step(self, goal, role, title, instruction, pin=None):
        self.log(f"{role}: {title}")
        r = self._agent(role, instruction, pin=pin)
        self.bb.log_step(goal["id"], role, title, instruction, r.text, r.key_name)
        return r.text

    # ---- quick -----------------------------------------------------------
    def _run_quick(self, goal, mode, pin):
        return self._step(goal, mode.get("role", "assistant"), "Answer", goal["text"], pin)

    # ---- thinking: plan -> draft -> critique -> revise -------------------
    def _run_thinking(self, goal, mode, pin):
        g = goal["text"]
        draft_role = mode.get("draft_role", "coder")
        plan = self._step(goal, mode.get("plan_role", "architect"), "Plan",
                          f"Goal:\n{g}\n\nWrite a short numbered plan (max 8 steps) and list the main risks.", pin)
        draft = self._step(goal, draft_role, "Draft",
                           f"Goal:\n{g}\n\nPlan:\n{plan}\n\nProduce the complete deliverable.", pin)
        for i in range(int(mode.get("passes", 1))):
            review = self._step(
                goal, mode.get("critic_role", "critic"), f"Review {i + 1}",
                f"Goal:\n{g}\n\nDeliverable:\n{draft}\n\nIf it is good, reply with APPROVED on the first "
                f"line. Otherwise list concrete fixes.", pin)
            if review.strip().upper().startswith("APPROVED"):
                break
            draft = self._step(
                goal, draft_role, f"Revise {i + 1}",
                f"Goal:\n{g}\n\nCurrent deliverable:\n{draft}\n\nReviewer feedback:\n{review}\n\n"
                f"Return the complete improved deliverable.", pin)
        return draft

    # ---- swarm: plan -> parallel workers on the blackboard -> synthesize -
    def _run_swarm(self, goal, mode, pin):
        gid = goal["id"]
        if not self.bb.tasks(gid):
            roles = "\n".join(f"- {n}: {r.get('about', '')}" for n, r in self.cfg.roles.items() if n != "planner")
            max_tasks = int(mode.get("max_tasks", 8))
            self.log("planner: splitting the goal")
            plan = self._agent(
                mode.get("planner_role", "planner"),
                f"Goal:\n{goal['text']}\n\nAvailable roles:\n{roles}\n\nReturn at most {max_tasks} tasks.",
                pin=pin)
            tasks = parse_plan(plan.text, set(self.cfg.roles), max_tasks, goal["text"])
            self.bb.add_tasks(gid, tasks)
            self.log(f"planner: {len(tasks)} tasks")

        stop = threading.Event()
        threads = [threading.Thread(target=self._worker, args=(gid, mode, stop, pin, i), daemon=True)
                   for i in range(int(mode.get("workers", 3)))]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        if self.bb.open_count(gid):
            raise Paused("Paused: all matching keys are cooling down. Resume later with: ruche resume %d" % gid)

        done = [t for t in self.bb.tasks(gid) if t["status"] == "done"]
        failed = [t for t in self.bb.tasks(gid) if t["status"] == "failed"]
        if not done:
            raise RuntimeError("every task failed: " + "; ".join(t["result"] or "?" for t in failed))
        body = "\n\n".join(f"## {t['title']} ({t['role']})\n{t['result']}" for t in done)
        if failed:
            body += "\n\nTASKS THAT FAILED:\n" + "\n".join(f"- {t['title']}: {t['result']}" for t in failed)
        self.log("synthesizer: merging results")
        final = self._agent(
            mode.get("synth_role", "architect"),
            f"Goal:\n{goal['text']}\n\nWorker results:\n{body[:24000]}\n\n"
            "Merge this into one final deliverable for the user. Keep code complete and runnable. "
            "Say plainly if anything is missing or failed.", pin=pin)
        return final.text

    def _worker(self, gid, mode, stop, pin, wid):
        while not stop.is_set():
            task = self.bb.claim_next(gid, f"w{wid}")
            if task is None:
                if self.bb.open_count(gid) == 0:
                    return
                time.sleep(0.3)
                continue
            self.log(f"{task['role']}: {task['title']}")
            try:
                reply = self._agent(task["role"], task["instruction"],
                                    context=self._context(gid, task, mode), pin=task["pin"] or pin)
                self.bb.complete(task["id"], reply.text, reply.key_name)
                if self.cfg.roles.get(task["role"], {}).get("note"):
                    self.bb.add_note(gid, task["role"], reply.text, task["title"])
            except NoKeysAvailable as e:
                self.bb.requeue(task["id"])
                if mode.get("overnight") or e.wait <= 60:
                    stop.wait(min(max(e.wait, 1.0), 300.0))
                else:
                    stop.set()  # long cooldown: checkpoint and pause the whole goal
                    return
            except NoMatchingKey as e:
                self.bb.fail(task["id"], str(e), final=True)
            except Exception as e:
                self.bb.fail(task["id"], f"{type(e).__name__}: {e}")

    def _context(self, gid, task, mode):
        goal = self.bb.goal(gid)
        parts = [f"OVERALL GOAL: {goal['text']}"]
        for idx, title, res in self.bb.results(gid, json.loads(task["deps"] or "[]")):
            parts.append(f"RESULT OF TASK {idx} ({title}):\n{res}")
        notes = self.bb.notes(gid)
        if notes:
            parts.append("SHARED NOTES:\n" + "\n\n".join(f"[{n['kind']}: {n['source']}]\n{n['content']}" for n in notes))
        return "\n\n".join(parts)[: int(mode.get("context_chars", 12000))]
