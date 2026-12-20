import shutil
import tempfile
from pathlib import Path

from ruche.app import App

REPO = Path(__file__).resolve().parent.parent

KEYS = """
[[key]]
name = "g1"
provider = "gemini"
secret = "s_g1"

[[key]]
name = "q1"
provider = "groq"
secret = "s_q1"

[[key]]
name = "q2"
provider = "groq"
secret = "s_q2"
"""


def make_home(keys=KEYS, plugins_toml=None):
    """A throwaway copy of the repo's config so tests never touch real keys or data."""
    home = Path(tempfile.mkdtemp(prefix="ruche_test_"))
    for d in ("config", "prompts", "plugins"):
        shutil.copytree(REPO / d, home / d)
    (home / "keys.toml").write_text(keys)
    if plugins_toml:
        (home / "config" / "plugins.toml").write_text(plugins_toml)
    return home


def make_app(transport, **kw):
    app = App(make_home(**kw), transport=transport, approve=None)
    for p in app.cfg.providers.values():  # no rpm spacing in tests, so nothing waits
        p.pop("rpm", None)
    return app


class Script:
    """A fake provider. `rules` maps a word found in the system prompt to a reply."""

    def __init__(self, rules, default="ok"):
        self.rules, self.default, self.calls = rules, default, []

    def __call__(self, provider, secret, model, messages, **kw):
        system = messages[0]["content"]
        self.calls.append((secret, model, system[:40]))
        for word, reply in self.rules.items():
            if word in system:
                text = reply(messages) if callable(reply) else reply
                return {"text": text, "tokens": 10}
        return {"text": self.default, "tokens": 10}
