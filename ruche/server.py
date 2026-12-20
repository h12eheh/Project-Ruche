"""Local dashboard: status lights for every key, an ask box, live goal progress, and key setup.

Safety: it only listens on 127.0.0.1, every request needs a random token that is
printed in the terminal, and the Host header is checked (blocks DNS-rebinding).
Write tools cannot be approved from the dashboard, so only auto-approved ones run.
Keys are written to keys.toml and never sent back to the page.
"""
import hmac
import json
import secrets
import shutil
import subprocess
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .config import load_toml

WEB = Path(__file__).parent / "web"
INDEX = (WEB / "index.html").read_bytes()
SETUP = (WEB / "setup.html").read_bytes()
PLACEHOLDER = "paste-your-key-here"
PREFIXES = (("AIza", "gemini"), ("gsk_", "groq"), ("csk-", "cerebras"),
            ("sk-or-", "openrouter"), ("github_pat_", "github"), ("ghp_", "github"))
LINK = ('<a href="#" onclick="location.href=\'/setup\'+location.search;return false" '
        'style="position:fixed;right:12px;bottom:12px;background:#f5b400;color:#201a0f;'
        'padding:10px 14px;border-radius:20px;font-weight:700;text-decoration:none">⚙ Keys</a>').encode()
_keys_lock = threading.Lock()


def _keys_file(app):
    return app.cfg.home / "keys.toml"


def _stored(app):
    return [k for k in load_toml(_keys_file(app)).get("key", [])
            if PLACEHOLDER not in str(k.get("secret", ""))]


def _write_keys(app, keys):
    path = _keys_file(app)
    out = ["# Managed by the Ruche app. Keep this file private.\n"]
    for k in keys:
        out.append("[[key]]")
        for f in ("name", "provider", "secret", "env"):
            if k.get(f):
                out.append(f"{f} = {json.dumps(str(k[f]))}")
        if k.get("daily_requests"):
            out.append(f"daily_requests = {int(k['daily_requests'])}")
        if k.get("enabled") is False:
            out.append("enabled = false")
        out.append("")
    tmp = path.with_suffix(".tmp")
    tmp.write_text("\n".join(out), encoding="utf-8")
    try:
        tmp.chmod(0o600)
    except OSError:
        pass
    tmp.replace(path)
    app.cfg.load()
    app.pool.update(app.cfg.keys, app.cfg.providers)


def _has_keys(app):
    return any(PLACEHOLDER not in k["secret"] for k in app.cfg.keys)


def make_handler(app, token):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype="application/json"):
            if not isinstance(body, by
