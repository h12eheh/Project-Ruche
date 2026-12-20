"""Phone powers via Termux:API (pkg install termux-api, plus the Termux:API app)."""
import shutil
import subprocess


def _run(cmd, stdin=None):
    if not shutil.which(cmd[0]):
        return f"{cmd[0]} not found. Run: pkg install termux-api (and install the Termux:API app)."
    p = subprocess.run(cmd, input=stdin, capture_output=True, text=True, timeout=15)
    return (p.stdout or p.stderr).strip() or "(no output)"


def register(api):
    api.tool("clipboard_get", lambda: _run(["termux-clipboard-get"]), "read",
             "Read the phone clipboard.", "")
    api.tool("battery_status", lambda: _run(["termux-battery-status"]), "read",
             "Battery level and charging state.", "")
    api.tool("clipboard_set", lambda text: _run(["termux-clipboard-set"], stdin=text), "write",
             "Put text on the phone clipboard.", "text")
