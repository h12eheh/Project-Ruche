"""Run shell commands inside the workspace. This is what powers the run-and-fix loop.

It is a WRITE tool: the user is asked to approve each command unless you add
"run_command" to auto_approve in config/plugins.toml.
"""
import subprocess


def register(api):
    def run_command(cmd, timeout=60):
        try:
            p = subprocess.run(
                cmd, shell=True, cwd=api.workspace, capture_output=True, text=True,
                timeout=min(int(timeout), 300))
        except subprocess.TimeoutExpired:
            return f"timed out after {timeout}s"
        out = (p.stdout + p.stderr)[-4000:]
        return f"exit code {p.returncode}\n{out}"

    api.tool("run_command", run_command, "write",
             "Run a shell command in the workspace folder (tests, builds, scripts).", "cmd, timeout=60")
