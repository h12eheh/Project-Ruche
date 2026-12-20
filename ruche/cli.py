"""Command line: python -m ruche <command>"""
import argparse
import json
import shutil
import sys
import threading
from pathlib import Path

from .app import App

ICON = {"ready": "🟢", "working": "🔵", "cooling": "🟡", "exhausted": "🔴", "disabled": "⚫"}
_approve_lock = threading.Lock()


def cli_approve(name, args):
    """Ask on the terminal before a write tool runs. Non-interactive = deny."""
    if not sys.stdin.isatty():
        return False
    with _approve_lock:
        ans = input(f"\n⚠ Allow tool '{name}' with {json.dumps(args)[:300]}? [y/N] ")
    return ans.strip().lower() in ("y", "yes")


def log(msg):
    print(f"· {msg}", file=sys.stderr, flush=True)


def make_app():
    return App(approve=cli_approve, log=log)


def cmd_init(args):
    home = Path.cwd()
    target, example = home / "keys.toml", home / "keys.example.toml"
    if target.exists():
        print("keys.toml already exists.")
    elif example.exists():
        shutil.copy(example, target)
        print("Created keys.toml. Open it and paste your keys.")
    else:
        print("keys.example.toml not found. Run this inside the Project-Ruche folder.")
        return
    app = App(home)
    print("\nGet free keys here:")
    for name, p in app.cfg.providers.items():
        print(f"  {name:11} {p.get('signup', '')}")
    print("\nNext: python -m ruche test-keys")


def cmd_status(args):
    app = make_app()
    snap = app.pool.snapshot()
    if not snap:
        print("No keys yet. Run: python -m ruche init")
    for k in snap:
        budget = f"/{k['budget']}" if k["budget"] else ""
        cool = f"  cooldown {k['cooldown']}s" if k["cooldown"] and k["status"] in ("cooling", "exhausted") else ""
        note = f"  ({k['note']})" if k["note"] else ""
        print(f"{ICON[k['status']]} {k['name']:16} {k['provider']:11} {k['status']:9}"
              f" today {k['used_today']}{budget}{cool}{note}")
    if app.cfg.skipped_keys:
        print("\nSkipped (no value or unknown provider):", ", ".join(app.cfg.skipped_keys))
    for name, err in app.plugins.errors.items():
        print(f"\nPlugin '{name}' failed to load: {err}")


def cmd_test_keys(args):
    app = make_app()
    msgs = [{"role": "user", "content": "Reply with the single word OK."}]
    for k in app.pool.snapshot():
        try:
            r = app.router.call("assistant", msgs, pin=k["name"], max_attempts=1)
            print(f"✅ {k['name']:16} {r.model:40} {r.text.strip()[:20]!r}")
        except Exception as e:
            print(f"❌ {k['name']:16} {str(e)[:140]}")


def cmd_ask(args):
    app = make_app()
    gid = app.engine.create_goal(args.text, args.mode)
    print(f"Goal #{gid} ({args.mode})", file=sys.stderr)
    final = app.engine.execute(gid, pin=args.key)
    if final is None:
        print(app.bb.goal(gid)["final"] or "Paused.")
        sys.exit(2)
    print(final)


def cmd_resume(args):
    app = make_app()
    final = app.engine.resume(args.goal_id, pin=args.key)
    print(final if final is not None else app.bb.goal(args.goal_id)["final"])


def cmd_goals(args):
    app = make_app()
    for g in app.bb.goals():
        tasks = app.bb.tasks(g["id"])
        done = sum(t["status"] == "done" for t in tasks)
        print(f"#{g['id']:<4} {g['status']:8} {g['mode']:9} {done}/{len(tasks)} tasks  {g['text'][:60]}")


def cmd_show(args):
    app = make_app()
    g = app.bb.goal(args.goal_id)
    if not g:
        print("No such goal.")
        return
    print(f"Goal #{g['id']} [{g['status']}] {g['text']}\n")
    for t in app.bb.tasks(g["id"]):
        print(f"  {t['idx']}. [{t['status']}] {t['role']}: {t['title']}  (key: {t['key_name'] or '-'})")
    if g["final"]:
        print("\n" + g["final"])


def cmd_tools(args):
    app = make_app()
    for name, t in app.plugins.tools.items():
        print(f"{name:16} {t.permission:6} {t.plugin:8} {t.description}")
    for name, err in app.plugins.errors.items():
        print(f"! plugin '{name}' failed: {err}")


def cmd_serve(args):
    from .server import serve
    serve(App(approve=None, log=log), args.port)


def main(argv=None):
    p = argparse.ArgumentParser(prog="ruche", description="Ruche: a hive of free AI keys that works as one.")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init", help="create keys.toml and show where to get free keys").set_defaults(fn=cmd_init)
    sub.add_parser("status", help="show every key's status light").set_defaults(fn=cmd_status)
    sub.add_parser("test-keys", help="check that each key works").set_defaults(fn=cmd_test_keys)
    a = sub.add_parser("ask", help="give the hive a goal")
    a.add_argument("text")
    a.add_argument("--mode", default="quick", help="quick, thinking, swarm, overnight, or your own")
    a.add_argument("--key", default=None, help="send everything to one named key")
    a.set_defaults(fn=cmd_ask)
    r = sub.add_parser("resume", help="continue a paused goal")
    r.add_argument("goal_id", type=int)
    r.add_argument("--key", default=None)
    r.set_defaults(fn=cmd_resume)
    sub.add_parser("goals", help="list recent goals").set_defaults(fn=cmd_goals)
    s = sub.add_parser("show", help="show a goal's tasks and result")
    s.add_argument("goal_id", type=int)
    s.set_defaults(fn=cmd_show)
    sub.add_parser("tools", help="list plugin tools").set_defaults(fn=cmd_tools)
    sv = sub.add_parser("serve", help="open the dashboard (status lights) in your browser")
    sv.add_argument("--port", type=int, default=8787)
    sv.set_defaults(fn=cmd_serve)
    args = p.parse_args(argv)
    try:
        args.fn(args)
    except KeyboardInterrupt:
        print("\nStopped. Unfinished swarm goals can be continued with: ruche resume <id>", file=sys.stderr)
        sys.exit(130)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
