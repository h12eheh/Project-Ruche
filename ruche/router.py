"""Routes a role's request to the best ready key, failing over automatically."""
import time
from dataclasses import dataclass

from . import providers as P


class NoKeysAvailable(Exception):
    """Matching keys exist but are all busy or cooling down. `wait` = seconds."""

    def __init__(self, wait):
        super().__init__(f"no key ready right now (about {int(wait)}s)")
        self.wait = wait


class NoMatchingKey(Exception):
    """No configured key can serve this role at all (config problem)."""


class RouterError(Exception):
    pass


@dataclass
class Reply:
    text: str
    key_name: str
    model: str
    tokens: int = 0


class Router:
    def __init__(self, cfg, pool, transport=None):
        self.cfg = cfg
        self.pool = pool
        self.transport = transport or P.chat

    def _req(self, role_name):
        r = self.cfg.roles.get(role_name, {})
        return {
            "needs": r.get("needs", []),
            "min_quality": r.get("min_quality", 0),
            "max_quality": r.get("max_quality", 5),
            "min_context": r.get("min_context", 0),
        }, {
            "prefer": r.get("prefer", []),
            "quality_bias": r.get("quality_bias", 0.0),
        }

    def call(self, role_name, messages, pin=None, max_attempts=6):
        role = self.cfg.roles.get(role_name, {})
        hard, soft = self._req(role_name)
        tried, last_err = set(), None
        for _ in range(max_attempts):
            lease = self.pool.acquire(pin=pin, exclude=tried, **hard, **soft)
            if lease is None:
                wait = self.pool.earliest_ready(pin=pin, exclude=tried, **hard)
                if wait is None:
                    if tried:
                        raise RouterError(f"every matching key failed; last error: {last_err}")
                    raise NoMatchingKey(
                        f"no key can serve role '{role_name}' "
                        f"(needs {hard['needs']}, pin={pin}). Add a key or relax the role in config/roles.toml."
                    )
                raise NoKeysAvailable(wait)
            provider = self.pool.providers[lease.key["provider"]]
            t0 = time.time()
            try:
                res = self.transport(
                    provider, lease.key["secret"], lease.model["id"], messages,
                    max_tokens=role.get("max_tokens", 2048),
                    temperature=role.get("temperature", 0.3),
                )
            except P.RateLimited as e:
                self.pool.release(lease, ok=False, retry_after=e.retry_after)
                last_err = e
            except P.AuthError as e:
                self.pool.release(lease, ok=False, auth_failed=True)
                tried.add(lease.key["name"])
                last_err = e
            except P.ProviderError as e:
                self.pool.release(lease, ok=False)
                tried.add(lease.key["name"])
                last_err = e
            else:
                self.pool.release(lease, ok=True, latency=time.time() - t0, tokens=res.get("tokens", 0))
                return Reply(res["text"], lease.key["name"], lease.model["id"], res.get("tokens", 0))
            if pin:  # a pinned key gets exactly one try
                raise RouterError(f"pinned key '{pin}' failed: {last_err}")
        raise RouterError(f"gave up after {max_attempts} attempts; last error: {last_err}")
