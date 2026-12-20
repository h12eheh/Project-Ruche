"""Local dashboard: status lights for every key, an ask box, and live goal progress.

Safety: it only listens on 127.0.0.1, every request needs a random token that is
printed in the terminal, and the Host header is checked (blocks DNS-rebinding).
Write tools cannot be approved from the dashboard, so only auto-approved ones run.
"""
import hmac
import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

INDEX = (Path(__file__).parent / "web" / "index.html").read_bytes()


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
            if u.path == "/":
                if not self._auth(parse_qs(u.query).get("t", [""])[0]):
                    return self._send(403, b"Open the full link printed in Termux (it ends with ?t=...).", "text/plain")
                return self._send(200, INDEX, "text/html; charset=utf-8")
            if not self._auth():
                return self._send(403, {"error": "bad token"})
            app.refresh()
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
            self._send(404, {"error": "not found"})

        @staticmethod
        def _run(gid, pin):
            try:
                app.engine.execute(gid, pin=pin)
            except Exception:
                pass  # the failure is already stored on the goal

    return Handler


def serve(app, port=8787):
    token = secrets.token_urlsafe(16)
    httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(app, token))
    print(f"\nRuche dashboard: http://127.0.0.1:{port}/?t={token}\n(Ctrl+C to stop)\n")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
