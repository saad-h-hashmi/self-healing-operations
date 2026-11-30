"""HTTP interface of the controller.

GET  /                 dashboard (HTML page that reads /api/status every few seconds)
GET  /api/status       live status, open incidents and history (JSON)
GET  /api/incidents    incident history (JSON); /api/incidents/<id> for one incident
GET  /healthz          200 while the monitoring loop is running (used by the liveness probe)
GET  /metrics          Prometheus metrics of the controller
POST /api/alerts       Alertmanager webhook receiver
"""
from __future__ import annotations

import json
import logging
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources

log = logging.getLogger("selfheal.http")
MAX_BODY = 1024 * 1024


def make_server(engine, port: int) -> ThreadingHTTPServer:
    dashboard = resources.files("selfheal").joinpath("dashboard.html").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        server_version = "selfheal"

        def log_message(self, fmt, *args):  # quiet access log (health checks every few seconds)
            pass

        def _send(self, code: int, body: bytes, ctype: str = "application/json") -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, obj) -> None:
            self._send(code, json.dumps(obj, default=str).encode())

        def do_GET(self):  # noqa: N802 - name required by BaseHTTPRequestHandler
            path = self.path.split("?", 1)[0]
            if path in ("/", "/index.html"):
                self._send(200, dashboard, "text/html; charset=utf-8")
            elif path == "/api/status":
                self._json(200, engine.snapshot())
            elif path == "/api/incidents":
                self._json(200, engine.snapshot()["history"])
            elif path.startswith("/api/incidents/"):
                inc_id = path.rsplit("/", 1)[1]
                match = [i for i in engine.snapshot()["history"] if i["id"] == inc_id]
                self._json(200, match[0]) if match else self._json(404, {"error": "not found"})
            elif path == "/healthz":
                age = time.time() - engine.last_tick
                limit = max(60, engine.s.poll_interval * 6)
                ok = engine.last_tick > 0 and age < limit
                self._json(200 if ok else 503, {"ok": ok, "last_check_seconds_ago": round(age, 1)})
            elif path == "/metrics":
                self._send(200, engine.metrics().encode(), "text/plain; version=0.0.4")
            else:
                self._json(404, {"error": "not found"})

        def do_POST(self):  # noqa: N802
            if self.path.split("?", 1)[0] != "/api/alerts":
                return self._json(404, {"error": "not found"})
            length = int(self.headers.get("Content-Length", 0) or 0)
            if length <= 0 or length > MAX_BODY:
                return self._json(400, {"error": "missing or too large body"})
            try:
                payload = json.loads(self.rfile.read(length))
            except json.JSONDecodeError:
                return self._json(400, {"error": "invalid JSON"})
            count = engine.receive_alerts(payload)
            log.info("alerts received from Alertmanager", extra={"count": count,
                                                                "status": payload.get("status")})
            self._json(200, {"received": count})

    return ThreadingHTTPServer(("0.0.0.0", port), Handler)
