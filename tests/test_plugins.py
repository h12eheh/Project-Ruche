import unittest

from helpers import Script, make_app
from ruche.agents import run_agent


class PluginTests(unittest.TestCase):
    def app(self, **kw):
        return make_app(Script({}), **kw)

    def test_all_builtin_plugins_load(self):
        app = self.app()
        self.assertEqual(app.plugins.errors, {})
        for tool in ("list_dir", "read_file", "write_file", "web_search", "fetch_page",
                     "run_command", "clipboard_get", "battery_status", "clipboard_set"):
            self.assertIn(tool, app.plugins.tools)

    def test_files_cannot_escape_workspace(self):
        app = self.app()
        allowed = "*"
        out = app.plugins.call("read_file", {"path": "../../etc/passwd"}, allowed)
        self.assertIn("escapes the workspace", out)

    def test_write_file_is_auto_approved_and_works(self):
        app = self.app()
        out = app.plugins.call("write_file", {"path": "a/b.txt", "content": "hi"}, "*")
        self.assertIn("wrote", out)
        self.assertEqual(app.plugins.call("read_file", {"path": "a/b.txt"}, "*"), "hi")

    def test_run_command_needs_approval(self):
        app = self.app()
        self.assertIn("not approved", app.plugins.call("run_command", {"cmd": "echo hi"}, "*"))
        self.assertIn("not approved", app.plugins.call("run_command", {"cmd": "echo hi"}, "*", approve=lambda n, a: False))
        out = app.plugins.call("run_command", {"cmd": "echo hi"}, "*", approve=lambda n, a: True)
        self.assertIn("hi", out)
        self.assertIn("exit code 0", out)

    def test_deny_list_switches_tool_off(self):
        app = self.app(plugins_toml='enabled = ["files"]\n[policy]\ndeny = ["read_file"]\n')
        self.assertIn("not available", app.plugins.call("read_file", {"path": "x"}, "*"))

    def test_role_only_gets_its_own_tools(self):
        app = self.app()
        self.assertIn("not available", app.plugins.call("run_command", {"cmd": "echo hi"}, ["read_file"], approve=lambda n, a: True))

    def test_broken_plugin_does_not_crash(self):
        app = self.app()
        (app.cfg.home / "plugins" / "broken.py").write_text("raise RuntimeError('oops')")
        app.cfg.plugins["enabled"] = ["files", "broken"]
        app.plugins.load()
        self.assertIn("broken", app.plugins.errors)
        self.assertIn("read_file", app.plugins.tools)

    def test_agent_tool_loop(self):
        """Model asks for a tool, gets the result, then answers."""
        step = {"n": 0}

        def coder(messages):
            step["n"] += 1
            if step["n"] == 1:
                return 'TOOL: write_file {"path": "hello.py", "content": "print(1)"}'
            self.assertIn("TOOL RESULT (write_file)", messages[-1]["content"])
            return "all done"

        app = make_app(Script({"CODER": coder}))
        reply = run_agent(app.router, app.cfg, app.plugins, "coder", "write hello")
        self.assertEqual(reply.text, "all done")
        self.assertTrue((app.cfg.workspace / "hello.py").exists())

    def test_agent_stops_after_tool_budget(self):
        app = make_app(Script({"CODER": 'TOOL: list_dir {"path": "."}'}))
        reply = run_agent(app.router, app.cfg, app.plugins, "coder", "loop forever", max_rounds=3)
        self.assertIsNotNone(reply.text)


if __name__ == "__main__":
    unittest.main()
