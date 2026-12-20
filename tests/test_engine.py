import json
import unittest

from helpers import Script, make_app
from ruche import providers as P
from ruche.modes import parse_plan
from ruche.router import NoKeysAvailable, NoMatchingKey

PLAN = json.dumps([
    {"role": "researcher", "title": "Research", "instruction": "find facts", "deps": []},
    {"role": "coder", "title": "Build", "instruction": "write it", "deps": [0]},
    {"role": "critic", "title": "Review", "instruction": "check it", "deps": [1]},
])


class RouterTests(unittest.TestCase):
    def test_rate_limited_key_fails_over(self):
        def transport(provider, secret, model, messages, **kw):
            if secret in ("s_g1", "s_q1"):
                raise P.RateLimited(30)
            return {"text": "from " + secret, "tokens": 1}

        app = make_app(transport)
        msgs = [{"role": "system", "content": "x"}, {"role": "user", "content": "hi"}]
        reply = app.router.call("assistant", msgs)
        self.assertEqual(reply.key_name, "q2")  # the only healthy key answered
        status = {k["name"]: k["status"] for k in app.pool.snapshot()}
        self.assertEqual(status["g1"], "cooling")
        self.assertEqual(status["q1"], "cooling")

    def test_bad_key_is_disabled_and_skipped(self):
        def transport(provider, secret, model, messages, **kw):
            if secret != "s_q2":
                raise P.AuthError("nope")
            return {"text": "ok", "tokens": 1}

        app = make_app(transport)
        msgs = [{"role": "system", "content": "x"}, {"role": "user", "content": "hi"}]
        self.assertEqual(app.router.call("assistant", msgs).key_name, "q2")
        status = {k["name"]: k["status"] for k in app.pool.snapshot()}
        self.assertEqual(status["g1"], "disabled")
        self.assertEqual(status["q1"], "disabled")
        # and the bad keys are not tried again
        calls_before = len(app.pool.state["g1"]) and app.pool.state["g1"]["calls"]
        app.router.call("assistant", msgs)
        self.assertEqual(app.pool.state["g1"]["calls"], calls_before)

    def test_all_cooling_raises_with_wait(self):
        def transport(provider, secret, model, messages, **kw):
            raise P.RateLimited(120)

        app = make_app(transport)
        msgs = [{"role": "system", "content": "x"}, {"role": "user", "content": "hi"}]
        with self.assertRaises(NoKeysAvailable) as cm:
            app.router.call("assistant", msgs)
        self.assertGreater(cm.exception.wait, 60)

    def test_unservable_role_is_a_config_error(self):
        app = make_app(Script({}))
        app.cfg.roles["impossible"] = {"needs": ["teleportation"]}
        with self.assertRaises(NoMatchingKey):
            app.router.call("impossible", [{"role": "user", "content": "hi"}])


class ParsePlanTests(unittest.TestCase):
    def test_clean_plan(self):
        t = parse_plan("noise " + PLAN + " noise", {"researcher", "coder", "critic", "assistant"}, 8, "g")
        self.assertEqual([x["role"] for x in t], ["researcher", "coder", "critic"])
        self.assertEqual(t[2]["deps"], [1])

    def test_garbage_falls_back_to_one_task(self):
        t = parse_plan("I cannot do JSON", {"assistant"}, 8, "my goal")
        self.assertEqual(len(t), 1)
        self.assertEqual(t[0]["instruction"], "my goal")

    def test_unknown_role_and_bad_deps_are_repaired(self):
        raw = json.dumps([{"role": "wizard", "instruction": "a", "deps": [5, "x"]},
                          {"role": "coder", "instruction": "b", "deps": [0, 1, 7]}])
        t = parse_plan(raw, {"coder", "assistant"}, 8, "g")
        self.assertEqual(t[0]["role"], "assistant")
        self.assertEqual(t[0]["deps"], [])
        self.assertEqual(t[1]["deps"], [0])

    def test_task_cap(self):
        raw = json.dumps([{"instruction": str(i)} for i in range(20)])
        self.assertEqual(len(parse_plan(raw, {"assistant"}, 5, "g")), 5)


class EngineTests(unittest.TestCase):
    def test_quick(self):
        app = make_app(Script({"ASSISTANT": "42"}))
        gid = app.engine.create_goal("meaning of life", "quick")
        self.assertEqual(app.engine.execute(gid), "42")
        self.assertEqual(app.bb.goal(gid)["status"], "done")

    def test_thinking_stops_when_critic_approves(self):
        script = Script({"ARCHITECT": "plan", "CODER": "code", "CRITIC": "APPROVED looks good"})
        app = make_app(script)
        gid = app.engine.create_goal("build x", "thinking")
        self.assertEqual(app.engine.execute(gid), "code")
        roles = [t["role"] for t in app.bb.tasks(gid)]
        self.assertEqual(roles, ["architect", "coder", "critic"])

    def test_thinking_revises_when_critic_objects(self):
        replies = iter(["fix the bug", "APPROVED"])
        script = Script({"ARCHITECT": "plan", "CODER": lambda m: "v2" if "Reviewer feedback" in m[1]["content"] else "v1",
                         "CRITIC": lambda m: next(replies)})
        app = make_app(script)
        gid = app.engine.create_goal("build x", "thinking")
        self.assertEqual(app.engine.execute(gid), "v2")

    def test_swarm_end_to_end(self):
        script = Script({"PLANNER": PLAN, "RESEARCHER": "FACTS", "CODER": "CODE", "CRITIC": "REVIEWED",
                         "ARCHITECT": "FINAL DELIVERABLE"})
        app = make_app(script)
        gid = app.engine.create_goal("make a game", "swarm")
        self.assertEqual(app.engine.execute(gid), "FINAL DELIVERABLE")
        tasks = app.bb.tasks(gid)
        self.assertEqual([t["status"] for t in tasks], ["done"] * 3)
        self.assertEqual(app.bb.notes(gid)[0]["content"], "FACTS")  # researcher result became a shared note
        coder_call = [c for c in script.calls if "CODER" in c[2]]
        self.assertTrue(coder_call)

    def test_dependency_results_reach_the_next_worker(self):
        seen = {}

        def coder(messages):
            seen["prompt"] = messages[1]["content"]
            return "CODE"

        script = Script({"PLANNER": PLAN, "RESEARCHER": "UNIQUE-FACT-123", "CODER": coder,
                         "CRITIC": "ok", "ARCHITECT": "done"})
        app = make_app(script)
        gid = app.engine.create_goal("g", "swarm")
        app.engine.execute(gid)
        self.assertIn("UNIQUE-FACT-123", seen["prompt"])

    def test_swarm_pauses_when_keys_cool_down_then_resumes(self):
        state = {"limited": False, "trip": True}
        script = Script({"PLANNER": PLAN, "RESEARCHER": "FACTS", "CODER": "CODE", "CRITIC": "ok",
                         "ARCHITECT": "FINAL"})

        def transport(provider, secret, model, messages, **kw):
            if state["limited"]:
                raise P.RateLimited(3600)
            if "CODER" in messages[0]["content"] and state["trip"]:
                state["trip"] = False
                state["limited"] = True   # providers run dry right when the coder starts
                raise P.RateLimited(3600)
            return script(provider, secret, model, messages, **kw)

        app = make_app(transport)
        gid = app.engine.create_goal("g", "swarm")
        self.assertIsNone(app.engine.execute(gid))
        self.assertEqual(app.bb.goal(gid)["status"], "paused")
        statuses = [t["status"] for t in app.bb.tasks(gid)]
        self.assertEqual(statuses[0], "done")        # finished work is kept
        self.assertEqual(statuses[1], "pending")     # unfinished work waits in the queue
        # keys recover -> resume picks up where it stopped
        state["limited"] = False
        for k in app.pool.keys:
            app.pool.state[k]["cooldown_until"] = 0
        self.assertEqual(app.engine.resume(gid), "FINAL")
        self.assertEqual([t["status"] for t in app.bb.tasks(gid)], ["done"] * 3)

    def test_unknown_mode(self):
        app = make_app(Script({}))
        with self.assertRaises(ValueError):
            app.engine.create_goal("x", "nope")


if __name__ == "__main__":
    unittest.main()
