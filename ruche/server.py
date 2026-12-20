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
            if not isinstance(body, bytes):
                body = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _host_ok(self):
            return self.headers.get("Host", "").split(":")[0] in ("127.0.0.1", "localhost")

        def _auth(self, query_token=None):
            given = query_token or self.headers.get("X-Ruche-Token", "")
            return hmac.compare_digest(given, token)

        def do_GET(self):
            if not self._host_ok():
                return self._send(403, {"error": "bad host"})
            u = urlparse(self.path)
            if u.path in ("/", "/setup"):
                t = parse_qs(u.query).get("t", [""])[0]
                if not self._auth(t):
                    return self._send(403, b"Open the full link printed in Termux (it ends with ?t=...).", "text/plain")
                app.refresh()
                if u.path == "/" and not _has_keys(app):
                    self.send_response(302)
                    self.send_header("Location", f"/setup?t={t}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                page = SETUP if u.path == "/setup" else INDEX.replace(b"</body>", LINK + b"</body>")
                return self._send(200, page, "text/html; charset=utf-8")
            if not self._auth():
                return self._send(403, {"error": "bad token"})
            app.refresh()
            if u.path == "/api/providers":
                return self._send(200, {
                    "providers": [{"name": n, "signup": p.get("signup", "")} for n, p in app.cfg.providers.items()],
                    "keys": [{"name": k.get("name"), "provider": k.get("provider"),
                              "tail": str(k["secret"])[-4:] if k.get("secret") else "env"}
                             for k in _stored(app)]})
            if u.path == "/api/status":
                goals = []
                for g in app.bb.goals(15):
                    tasks = app.bb.tasks(g["id"])
                    goals.append({"id": g["id"], "text": g["text"][:120], "mode": g["mode"], "status": g["status"],
                                  "done": sum(t["status"] == "done" for t in tasks), "total": len(tasks)})
                return self._send(200, {"keys": app.pool.snapshot(), "goals": goals,
                                        "modes": list(app.cfg.modes)})
            if u.path.startswith("/api/goal/"):
                try:
                    gid = int(u.path.rsplit("/", 1)[1])
                except ValueError:
                    return self._send(404, {"error": "not found"})
                g = app.bb.goal(gid)
                if not g:
                    return self._send(404, {"error": "not found"})
                tasks = [{k: t[k] for k in ("idx", "role", "title", "status", "result", "key_name")}
                         for t in app.bb.tasks(gid)]
                return self._send(200, {"goal": g, "tasks": tasks})
            self._send(404, {"error": "not found"})

        def do_POST(self):
            if not self._host_ok():
                return self._send(403, {"error": "bad host"})
            if not self._auth():
                return self._send(403, {"error": "bad token"})
            if "application/json" not in self.headers.get("Content-Type", ""):
                return self._send(415, {"error": "send JSON"})
            try:
                n = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(min(n, 100_000)) or b"{}")
            except ValueError:
                return self._send(400, {"error": "bad JSON"})
            app.refresh()
            path = urlparse(self.path).path
            if path == "/api/ask":
                text = str(body.get("text", "")).strip()[:20000]
                mode = body.get("mode", "quick")
                pin = body.get("pin") or None
                if not text or mode not in app.cfg.modes:
                    return self._send(400, {"error": "need text and a valid mode"})
                if pin and pin not in app.pool.keys:
                    return self._send(400, {"error": "unknown key"})
                gid = app.engine.create_goal(text, mode)
                threading.Thread(target=self._run, args=(gid, pin), daemon=True).start()
                return self._send(200, {"goal_id": gid})
            if path == "/api/enable":
                name = body.get("name")
                if name not in app.pool.keys:
                    return self._send(400, {"error": "unknown key"})
                app.pool.set_disabled(name, False)
                return self._send(200, {"ok": True})
            if path == "/api/keys/add":
                secret = str(body.get("secret", "")).strip().strip("\"'")
                prov = str(body.get("provider") or "")
                if prov and prov not in app.cfg.providers:
                    return self._send(400, {"error": "unknown provider"})
                if not prov:
                    prov = next((n for p, n in PREFIXES if secret.startswith(p) and n in app.cfg.providers), "")
                if not prov:
                    return self._send(400, {"error": "Couldn't tell the provider. Pick it from the list.",
                                            "need_provider": True})
                if prov == "ollama" and not secret:
                    secret = "ollama"
                if prov != "ollama" and not (8 <= len(secret) <= 500 and secret.isprintable()
                                             and not any(c.isspace() for c in secret)):
                    return self._send(400, {"error": "That doesn't look like a key."})
                with _keys_lock:
                    keys = _stored(app)
                    if any(k.get("secret") == secret for k in keys):
                        return self._send(400, {"error": "That key is already added."})
                    taken = {k.get("name") for k in keys}
                    i, name = 1, f"Me-{prov}"
                    while name in taken:
                        i += 1
                        name = f"Me-{prov}-{i}"
                    keys.append({"name": name, "provider": prov, "secret": secret})
                    _write_keys(app, keys)
                return self._send(200, {"name": name, "provider": prov})
            if path == "/api/keys/remove":
                name = body.get("name")
                with _keys_lock:
                    keys = _stored(app)
                    kept = [k for k in keys if k.get("name") != name]
                    if len(kept) == len(keys):
                        return self._send(404, {"error": "no such key"})
                    _write_keys(app, kept)
                return self._send(200, {"ok": True})
            if path == "/api/keys/test":
                name = body.get("name")
                if name not in app.pool.keys:
                    return self._send(400, {"error": "unknown key"})
                try:
                    r = app.router.call("assistant", [{"role": "user", "content": "Reply with the single word OK."}],
                                        pin=name, max_attempts=1)
                    return self._send(200, {"ok": True, "model": r.model})
                except Exception as e:
                    return self._send(200, {"ok": False, "error": str(e)[:200]})
            self._send(404, {"error": "not found"})

        @staticmethod
        def _run(gid, pin):
            try:
                app.engine.execute(gid, pin=pin)
            except Exception:
                pass  # the failure is already stored on the goal

    return Handler


def _open(url):
    try:
        if shutil.which("termux-open-url"):
            subprocess.Popen(["termux-open-url", url])
        else:
            webbrowser.open(url)
    except Exception:
        pass


def serve(app, port=8787):
    token = secrets.token_urlsafe(16)
    httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(app, token))
    url = f"http://127.0.0.1:{port}/?t={token}"
    print(f"\nRuche dashboard: {url}\n(Ctrl+C to stop)\n")
    _open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
