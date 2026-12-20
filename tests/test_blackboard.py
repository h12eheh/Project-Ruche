import tempfile
import unittest
from pathlib import Path

from ruche.blackboard import Blackboard


class BlackboardTests(unittest.TestCase):
    def setUp(self):
        self.bb = Blackboard(Path(tempfile.mkdtemp()) / "bb.db")
        self.gid = self.bb.create_goal("goal", "swarm")

    def tasks(self, *specs):
        self.bb.add_tasks(self.gid, [
            {"role": "coder", "title": f"t{i}", "instruction": "do it", "deps": deps}
            for i, deps in enumerate(specs)])

    def test_dependencies_gate_claiming(self):
        self.tasks([], [0])
        first = self.bb.claim_next(self.gid)
        self.assertEqual(first["idx"], 0)
        self.assertIsNone(self.bb.claim_next(self.gid))  # task 1 waits for task 0
        self.bb.complete(first["id"], "result0", "k")
        second = self.bb.claim_next(self.gid)
        self.assertEqual(second["idx"], 1)

    def test_independent_tasks_run_in_parallel(self):
        self.tasks([], [], [])
        self.assertEqual({self.bb.claim_next(self.gid)["idx"] for _ in range(3)}, {0, 1, 2})

    def test_failure_blocks_dependents_instead_of_hanging(self):
        self.tasks([], [0])
        t = self.bb.claim_next(self.gid)
        self.bb.fail(t["id"], "boom", final=True)
        self.assertIsNone(self.bb.claim_next(self.gid))
        self.assertEqual(self.bb.open_count(self.gid), 0)
        self.assertEqual([x["status"] for x in self.bb.tasks(self.gid)], ["failed", "failed"])

    def test_retries_then_gives_up(self):
        self.tasks([])
        for _ in range(3):
            t = self.bb.claim_next(self.gid)
            self.assertIsNotNone(t)
            self.bb.fail(t["id"], "flaky")
        self.assertIsNone(self.bb.claim_next(self.gid))
        self.assertEqual(self.bb.tasks(self.gid)[0]["status"], "failed")

    def test_requeue_does_not_burn_attempts(self):
        self.tasks([])
        for _ in range(5):
            t = self.bb.claim_next(self.gid)
            self.bb.requeue(t["id"])
        self.assertEqual(self.bb.tasks(self.gid)[0]["status"], "pending")

    def test_resume_after_crash(self):
        self.tasks([])
        self.bb.claim_next(self.gid)  # "crash" while running
        self.assertIsNone(self.bb.claim_next(self.gid))
        self.bb.reset_running(self.gid)
        self.assertIsNotNone(self.bb.claim_next(self.gid))

    def test_notes_and_results(self):
        self.tasks([])
        t = self.bb.claim_next(self.gid)
        self.bb.complete(t["id"], "answer", "k")
        self.bb.add_note(self.gid, "researcher", "fact", "src")
        self.assertEqual(self.bb.results(self.gid, [0])[0][2], "answer")
        self.assertEqual(self.bb.notes(self.gid)[0]["content"], "fact")


if __name__ == "__main__":
    unittest.main()
