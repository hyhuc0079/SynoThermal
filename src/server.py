#!/usr/bin/env python3
"""Read-only SynoThermal collector and dashboard service.

The complete service runs as the DSM package user. Hardware sources that are not
readable by that identity are reported as unavailable; this process never elevates
privileges or delegates work to a root helper.
"""

import argparse
import json
import os
import signal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs

from collectors import HardwareMonitor, VERSION

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.join(BASE_DIR, "www")
MONITOR = None


class SynoThermalHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class Handler(BaseHTTPRequestHandler):
    server_version = "SynoThermal/%s" % VERSION

    def _headers(self, content_type, length):
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; connect-src 'self'; object-src 'none'; "
            "base-uri 'none'; frame-ancestors 'self'"
        )

    def _send_bytes(self, status, payload, content_type):
        self.send_response(status)
        self._headers(content_type, len(payload))
        self.end_headers()
        if payload:
            self.wfile.write(payload)

    def _send_json(self, status, payload):
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self._send_bytes(status, encoded, "application/json; charset=utf-8")

    def do_GET(self):
        path = urlsplit(self.path).path

        if path == "/api/v1/healthz":
            self._send_json(200, {"ok": True, "version": VERSION, "read_only": True})
            return

        if path == "/api/v1/dashboard":
            self._send_json(200, {"snapshot": MONITOR.snapshot(), "samples": MONITOR.history(15)})
            return

        if path == "/api/v1/snapshot":
            self._send_json(200, MONITOR.snapshot())
            return

        if path == "/api/v1/history":
            query = parse_qs(urlsplit(self.path).query)
            try:
                minutes = int(query.get("minutes", ["10"])[0])
            except (TypeError, ValueError):
                minutes = 10
            self._send_json(200, {"version": VERSION, "samples": MONITOR.history(minutes)})
            return

        static_files = {
            "/": ("index.html", "text/html; charset=utf-8"),
            "/index.html": ("index.html", "text/html; charset=utf-8"),
            "/app.js": ("app.js", "application/javascript; charset=utf-8"),
            "/style.css": ("style.css", "text/css; charset=utf-8")
        }
        if path in static_files:
            filename, content_type = static_files[path]
            try:
                with open(os.path.join(WEB_DIR, filename), "rb") as stream:
                    payload = stream.read()
            except OSError:
                self._send_json(500, {"error": "Dashboard asset is missing"})
                return
            self._send_bytes(200, payload, content_type)
            return

        if path == "/favicon.ico":
            self._send_bytes(204, b"", "image/x-icon")
            return

        self._send_json(404, {"error": "Not found"})

    def _method_not_allowed(self):
        self._send_json(405, {
            "error": "Method not allowed",
            "message": "SynoThermal v0.1 is read-only; no write API is available."
        })

    def do_POST(self):
        self._method_not_allowed()

    def do_PUT(self):
        self._method_not_allowed()

    def do_PATCH(self):
        self._method_not_allowed()

    def do_DELETE(self):
        self._method_not_allowed()

    def do_OPTIONS(self):
        self._method_not_allowed()

    def log_message(self, fmt, *args):
        message = fmt % args
        if "GET /api/v1/" in message and " 200 " in message:
            return
        print("[http] %s - %s" % (self.address_string(), message), flush=True)


def _handle_shutdown(_signum, _frame):
    raise KeyboardInterrupt


def main():
    global MONITOR
    parser = argparse.ArgumentParser(description="SynoThermal read-only monitoring service")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()

    server = SynoThermalHTTPServer((args.host, args.port), Handler)
    MONITOR = HardwareMonitor()
    MONITOR.start()
    signal.signal(signal.SIGTERM, _handle_shutdown)
    signal.signal(signal.SIGINT, _handle_shutdown)

    print(
        "SynoThermal %s package-user service listening on %s:%d"
        % (VERSION, args.host, args.port),
        flush=True
    )
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        MONITOR.stop()


if __name__ == "__main__":
    main()
