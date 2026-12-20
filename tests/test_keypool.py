import unittest

from ruche.keypool import KeyPool

PROVIDERS = {
    "fastco": {"rpm": 30, "model": [
        {"id": "small", "caps": ["fast", "bulk"], "quality": 2, "context": 8000},
        {"id": "big", "caps": ["fast", "code"], "quality": 4, "context": 100000}]},
    "longco": {"daily_requests": 2, "model": [
        {"id": "long", "caps": ["long_context"], "quality": 3, "context": 1000000}]},
}
KEYS = [
    {"name": "a", "provider": "fastco", "secret": "x"},
    {"name": "b", "provider": "longco", "secret": "x"},
]


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class KeyPoolTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.pool = KeyPool(KEYS, PROVIDERS, clock=self.clock)

    def test_capability_filter(self):
        lease = self.pool.acquire(needs=["long_context"])
        self.assertEqual(lease.key["name"], "b")

    def test_no_match_returns_none_and_wait_is_none(self):
        self.assertIsNone(self.pool.acquire(needs=["vision"]))
        self.assertIsNone(self.pool.earliest_ready(needs=["vision"]))

    def test_quality_bias_saves_strong_models(self):
        self.assertEqual(self.pool.acquire(needs=["fast"], quality_bias=1.0).model["id"], "big")
        self.pool.in_use.clear()
        self.assertEqual(self.pool.acquire(needs=["fast"], quality_bias=-1.0).model["id"], "small")

    def test_min_context(self):
        lease = self.pool.acquire(needs=["fast"], min_context=50000)
        self.assertEqual(lease.model["id"], "big")

    def test_working_then_free_again(self):
        lease = self.pool.acquire(needs=["code"])
        self.assertEqual(self.pool.status("a"), "working")
        self.assertIsNone(self.pool.acquire(needs=["code"]))
        self.pool.release(lease, ok=True)
        self.clock.t += 5
        self.assertEqual(self.pool.status("a"), "ready")

    def test_rate_limit_sets_cooldown_then_recovers(self):
        lease = self.pool.acquire(needs=["code"])
        self.pool.release(lease, ok=False, retry_after=30)
        self.assertEqual(self.pool.status("a"), "cooling")
        self.assertAlmostEqual(self.pool.earliest_ready(needs=["code"]), 30, delta=1)
        self.clock.t += 31
        self.assertEqual(self.pool.status("a"), "ready")

    def test_long_cooldown_shows_exhausted(self):
        lease = self.pool.acquire(needs=["code"])
        self.pool.release(lease, ok=False, retry_after=7200)
        self.assertEqual(self.pool.status("a"), "exhausted")

    def test_daily_budget(self):
        for _ in range(2):
            lease = self.pool.acquire(needs=["long_context"])
            self.pool.release(lease, ok=True)
        self.assertEqual(self.pool.status("b"), "exhausted")
        self.assertIsNone(self.pool.acquire(needs=["long_context"]))

    def test_auth_failure_disables_key(self):
        lease = self.pool.acquire(needs=["code"])
        self.pool.release(lease, ok=False, auth_failed=True)
        self.assertEqual(self.pool.status("a"), "disabled")
        self.pool.set_disabled("a", False)
        self.assertEqual(self.pool.status("a"), "ready")

    def test_pin_and_exclude(self):
        self.assertEqual(self.pool.acquire(pin="b").key["name"], "b")
        self.assertIsNone(self.pool.acquire(pin="b"))

    def test_snapshot_never_leaks_secrets(self):
        self.assertNotIn("secret", str(self.pool.snapshot()))

    def test_state_survives_restart(self):
        import tempfile, pathlib
        path = pathlib.Path(tempfile.mkdtemp()) / "state.json"
        pool = KeyPool(KEYS, PROVIDERS, state_path=path, clock=self.clock)
        lease = pool.acquire(needs=["code"])
        pool.release(lease, ok=False, retry_after=60)
        again = KeyPool(KEYS, PROVIDERS, state_path=path, clock=self.clock)
        self.assertEqual(again.status("a"), "cooling")


if __name__ == "__main__":
    unittest.main()
