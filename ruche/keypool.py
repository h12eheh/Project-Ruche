"""The key pool: tracks every key's state and picks the best one for a job.

Status lights: ready, working, cooling, exhausted, disabled.
Routing is by capability (what the task needs) and quality (reserve strong
models for hard roles, burn cheap ones on bulk work), not just availability.
"""
import json
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

READY, WORKING, COOLING, EXHAUSTED, DISABLED = "ready", "working", "cooling", "exhausted", "disabled"
LONG_COOLDOWN = 900  # a cooldown longer than this shows as "exhausted"


@dataclass
class Lease:
    key: dict
    model: dict
    started: float


def seconds_until_midnight():
    now = datetime.now()
    nxt = now.replace(hour=23, minute=59, second=59, microsecond=0)
    return max((nxt - now).total_seconds() + 1, 1.0)


class KeyPool:
    def __init__(self, keys, providers, state_path=None, clock=time.time):
        self.clock = clock
        self.lock = threading.RLock()
        self.state_path = Path(state_path) if state_path else None
        self.in_use = set()
        self.state = self._load_state()
        self.update(keys, providers)

    def update(self, keys, providers):
        """Swap in new keys/providers (hot reload) while keeping runtime state."""
        with self.lock:
            self.providers = providers
            self.keys = {k["name"]: k for k in keys if k["provider"] in providers}

    # ---- state -----------------------------------------------------------
    def _load_state(self):
        if self.state_path and self.state_path.exists():
            try:
                return json.loads(self.state_path.read_text())
            except (OSError, ValueError):
                pass
        return {}

    def _save(self):
        if not self.state_path:
            return
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state))
        tmp.replace(self.state_path)

    def _st(self, name):
        s = self.state.setdefault(name, {})
        today = datetime.now().strftime("%Y-%m-%d")
        if s.get("day") != today:
            s["day"] = today
            s["used_today"] = 0
        for k, v in (("cooldown_until", 0), ("calls", 0), ("errors", 0),
                     ("latency", 0.0), ("tokens", 0), ("disabled", False)):
            s.setdefault(k, v)
        return s

    def _budget(self, key):
        return key.get("daily_requests") or self.providers[key["provider"]].get("daily_requests")

    # ---- status ----------------------------------------------------------
    def status(self, name):
        key = self.keys[name]
        s = self._st(name)
        now = self.clock()
        if s["disabled"] or not key.get("enabled", True):
            return DISABLED
        if name in self.in_use:
            return WORKING
        if s["cooldown_until"] > now:
            return EXHAUSTED if s["cooldown_until"] - now > LONG_COOLDOWN else COOLING
        budget = self._budget(key)
        if budget and s["used_today"] >= budget:
            return EXHAUSTED
        return READY

    def _models(self, key, needs, min_quality, max_quality, min_context):
        out = []
        for m in self.providers[key["provider"]].get("model", []):
            q = m.get("quality", 3)
            if (set(needs) <= set(m.get("caps", []))
                    and min_quality <= q <= max_quality
                    and m.get("context", 32000) >= min_context):
                out.append(m)
        return out

    def _score(self, key, model, prefer, quality_bias):
        s = self._st(key["name"])
        score = 2.0 * len(set(prefer) & set(model.get("caps", [])))
        score += quality_bias * model.get("quality", 3)
        if s["calls"]:
            score -= 3.0 * (s["errors"] / s["calls"])      # health
            score -= min(s["latency"] / 30.0, 1.0)         # speed
        score -= 0.01 * s["used_today"]                    # spread the load
        return score

    # ---- leasing ---------------------------------------------------------
    def acquire(self, needs=(), prefer=(), quality_bias=0.0, min_quality=0, max_quality=5,
                min_context=0, pin=None, exclude=()):
        with self.lock:
            best = None
            for name, key in self.keys.items():
                if name in exclude or (pin and name != pin):
                    continue
                if self.status(name) != READY:
                    continue
                for m in self._models(key, needs, min_quality, max_quality, min_context):
                    sc = self._score(key, m, prefer, quality_bias)
                    if best is None or sc > best[0]:
                        best = (sc, key, m)
            if best is None:
                return None
            self.in_use.add(best[1]["name"])
            return Lease(best[1], best[2], self.clock())

    def release(self, lease, ok=True, latency=0.0, tokens=0, retry_after=None, auth_failed=False):
        with self.lock:
            name = lease.key["name"]
            s = self._st(name)
            now = self.clock()
            self.in_use.discard(name)
            s["calls"] += 1
            s["used_today"] += 1
            if ok:
                s["tokens"] += tokens
                s["latency"] = latency if not s["latency"] else 0.7 * s["latency"] + 0.3 * latency
                rpm = self.providers[lease.key["provider"]].get("rpm")
                if rpm:  # stay under the provider's requests-per-minute
                    s["cooldown_until"] = max(s["cooldown_until"], now + 60.0 / rpm)
            elif retry_after is None:
                s["errors"] += 1
                s["cooldown_until"] = max(s["cooldown_until"], now + 5)
            if retry_after is not None:
                s["cooldown_until"] = max(s["cooldown_until"], now + retry_after)
            if auth_failed:
                s["disabled"] = True
                s["note"] = "auth failed - check the key, then re-enable"
            self._save()

    def set_disabled(self, name, disabled):
        with self.lock:
            s = self._st(name)
            s["disabled"] = disabled
            if not disabled:
                s["note"] = ""
                s["cooldown_until"] = 0
            self._save()

    def earliest_ready(self, needs=(), min_quality=0, max_quality=5, min_context=0, pin=None, exclude=()):
        """Seconds until a matching key could be used, or None if no key matches at all."""
        with self.lock:
            now = self.clock()
            best = None
            for name, key in self.keys.items():
                if name in exclude or (pin and name != pin):
                    continue
                s = self._st(name)
                if s["disabled"] or not key.get("enabled", True):
                    continue
                if not self._models(key, needs, min_quality, max_quality, min_context):
                    continue
                wait = max(s["cooldown_until"] - now, 0.0)
                budget = self._budget(key)
                if budget and s["used_today"] >= budget:
                    wait = max(wait, seconds_until_midnight())
                elif name in self.in_use:
                    wait = max(wait, 1.0)
                best = wait if best is None else min(best, wait)
            return best

    def snapshot(self):
        """Safe-to-display view of every key (never includes secrets)."""
        with self.lock:
            now = self.clock()
            out = []
            for name, key in self.keys.items():
                s = self._st(name)
                out.append({
                    "name": name,
                    "provider": key["provider"],
                    "status": self.status(name),
                    "cooldown": max(0, round(s["cooldown_until"] - now)),
                    "used_today": s["used_today"],
                    "budget": self._budget(key),
                    "calls": s["calls"],
                    "errors": s["errors"],
                    "latency": round(s["latency"], 2),
                    "tokens": s["tokens"],
                    "note": s.get("note", ""),
                    "models": [m["id"] for m in self.providers[key["provider"]].get("model", [])],
                })
            return out
