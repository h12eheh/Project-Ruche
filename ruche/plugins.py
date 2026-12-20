"""Plugin host. Plugins are plain Python files in plugins/ that register tools.

Every tool has a permission level:
  read   - safe, runs freely
  write  - changes things; needs approval unless listed in auto_approve
Turn plugins on/off and set the policy in config/plugins.toml.
"""
import importlib.util
import json
from dataclasses import dataclass
from typing import Callable

MAX_RESULT_CHARS = 6000


@dataclass
class Tool:
    name: str
    fn: Callable
    permission: str
    description: str
    args: str
    plugin: str


class PluginAPI:
    def __init__(self, host, plugin):
        self._host = host
        self._plugin = plugin
        self.workspace = host.cfg.workspace
        self.config = host.cfg

    def tool(self, name, fn, permission="read", description="", args=""):
        self._host.tools[name] = Tool(name, fn, permission, description, args, self._plugin)


class PluginHost:
    def __init__(self, cfg):
        self.cfg = cfg
        self.tools = {}
        self.errors = {}
        self.load()

    def load(self):
        self.tools, self.errors = {}, {}
        for name in self.cfg.plugins.get("enabled", []):
            path = self.cfg.home / "plugins" / f"{name}.py"
            try:
                spec = importlib.util.spec_from_file_location(f"ruche_plugin_{name}", path)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                mod.register(PluginAPI(self, name))
            except Exception as e:  # a broken plugin must never take the app down
                self.errors[name] = f"{type(e).__name__}: {e}"

    @property
    def policy(self):
        return self.cfg.plugins.get("policy", {})

    def usable(self, names):
        deny = set(self.policy.get("deny", []))
        if names == "*":
            names = list(self.tools)
        return [n for n in names if n in self.tools and n not in deny]

    def describe(self, names):
        auto = set(self.policy.get("auto_approve", []))
        lines = []
        for n in self.usable(names):
            t = self.tools[n]
            flag = "" if (t.permission == "read" or n in auto) else " [asks the user for approval]"
            lines.append(f"- {t.name}({t.args}): {t.description}{flag}")
        return "\n".join(lines)

    def call(self, name, args, allowed, approve=None):
        if name not in self.usable(allowed):
            return f"Tool '{name}' is not available to you."
        tool = self.tools[name]
        auto = set(self.policy.get("auto_approve", []))
        if tool.permission != "read" and name not in auto:
            if approve is None or not approve(name, args):
                return f"Tool '{name}' was not approved by the user. Continue without it."
        try:
            out = tool.fn(**(args or {}))
        except TypeError as e:
            return f"Bad arguments for {name}({tool.args}): {e}"
        except Exception as e:
            return f"Tool {name} failed: {type(e).__name__}: {e}"
        text = out if isinstance(out, str) else json.dumps(out, default=str)
        if len(text) > MAX_RESULT_CHARS:
            text = text[:MAX_RESULT_CHARS] + "\n...[truncated]"
        return text
