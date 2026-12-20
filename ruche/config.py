"""Config loading. Everything user-editable lives in plain TOML / Markdown files."""
import os
import tomllib
from pathlib import Path


def load_toml(path):
    p = Path(path)
    if not p.exists():
        return {}
    with p.open("rb") as f:
        return tomllib.load(f)


class Config:
    FILES = (
        "config/providers.toml",
        "config/roles.toml",
        "config/modes.toml",
        "config/plugins.toml",
        "keys.toml",
    )

    def __init__(self, home=None):
        self.home = Path(home or os.environ.get("RUCHE_HOME") or Path.cwd()).resolve()
        self.data_dir = self.home / "data"
        self.workspace = self.home / "workspace"
        self.data_dir.mkdir(exist_ok=True)
        self.workspace.mkdir(exist_ok=True)
        self.load()

    def _fingerprint(self):
        out = []
        for f in self.FILES:
            p = self.home / f
            out.append(p.stat().st_mtime if p.exists() else 0)
        return tuple(out)

    def load(self):
        self.providers = load_toml(self.home / "config/providers.toml").get("provider", {})
        self.roles = load_toml(self.home / "config/roles.toml").get("role", {})
        self.modes = load_toml(self.home / "config/modes.toml").get("mode", {})
        self.plugins = load_toml(self.home / "config/plugins.toml")
        self.keys = []
        self.skipped_keys = []
        for k in load_toml(self.home / "keys.toml").get("key", []):
            name = k.get("name", "?")
            secret = k.get("secret") or os.environ.get(k.get("env", ""), "")
            if not secret or k.get("provider") not in self.providers:
                self.skipped_keys.append(name)
                continue
            self.keys.append({
                "name": name,
                "provider": k["provider"],
                "secret": secret,
                "daily_requests": k.get("daily_requests"),
                "enabled": k.get("enabled", True),
            })
        self._stamp = self._fingerprint()

    def changed(self):
        return self._fingerprint() != self._stamp

    def prompt(self, role_name):
        """Prompt files are re-read on every call, so edits apply instantly."""
        role = self.roles.get(role_name, {})
        path = self.home / role.get("prompt", f"prompts/{role_name}.md")
        try:
            return path.read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            return f"You are the {role_name.upper()} of Ruche. Be accurate and concise."
