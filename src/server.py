#!/usr/bin/env python3
"""Unprivileged SynoThermal dashboard HTTP service.

Hardware access is delegated to privileged_collector.py. This process only reads
the collector's JSON snapshot and serves the dashboard.
"""

import argparse
import collections
import json
import os
import socket
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs

VERSION = "0.1.0"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.join(BASE_DIR, "www")
MONITOR = None


def now_iso():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def default_snapshot():
    source_status = {
        name: {"status": "pending", "updated_at": None, "error": None}
        for name in ("hwmon", "disks", "nvme", "hba")
    }
    return {
        "version": VERSION,
        "read_only": True,
        "host": {"hostname": socket.gethostname(), "platform": "Unknown"},
        "updated_at": now_iso(),
        "sensors": [],
        "fans": [],
        "pwms": [],
        "disks": [],
        "source_status": source_status,
        "counts": {"temperatures": 0, "fans": 0, "pwms": 0, "disks": 0}
    }


class SnapshotReader:
    """Read the root collector's atomically-published JSON snapshot."""

    def __init__(self, state_file):
        self.state_file = state_file
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread = None
        self._snapshot = default_snapshot()
        self._history = collections.deque(maxlen=450)

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, name="SynoThermalSnapshotReader", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)

    def _read(self):
        with open(self.state_file, "r", encoding="utf-8") as stream:
            payload = json.load(stream)
        if not isinstance(payload, dict) or payload.get("read_only") is not True:
            raise ValueError("collector snapshot is invalid")
        return payload

    def _run(self):
        while not self._stop.is_set():
            try:
                snapshot = self._read()
            except Exception as exc:
                snapshot = default_snapshot()
                for source in snapshot["source_status"].values():
                    source["status"] = "error"
                    source["error"] = ("collector snapshot unavailable: " + str(exc))[:200]

            with self._lock:
                self._snapshot = snapshot
                values = {
                    item["id"]: item["value"]
                    for item in snapshot.get("sensors", [])
                    if item.get("value") is not None and item.get("status") in ("valid", "unverified")
                }
                fans = {
                    item["id"]: item["rpm"]
                    for item in snapshot.get("fans", [])
                    if item.get("rpm") is not None and item.get("status") == "valid"
                }
                self._history.append({
                    "timestamp": time.time(),
                    "values": values,
                    "fans": fans
                })
            self._stop.wait(2)

    def snapshot(self):
        with self._lock:
            return self._snapshot

    def history(self, minutes=10):
        cutoff = time.time() - max(1, min(int(minutes), 15)) * 60
        with self._lock:
            return [sample for sample in self._history if sample["timestamp"] >= cutoff]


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


def main():
    global MONITOR
    parser = argparse.ArgumentParser(description="SynoThermal read-only dashboard")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--state-file", default="/var/packages/SynoThermal/var/telemetry.json")
    args = parser.parse_args()

    MONITOR = SnapshotReader(args.state_file)
    MONITOR.start()

    server = SynoThermalHTTPServer((args.host, args.port), Handler)
    print(
        "SynoThermal %s unprivileged dashboard listening on %s:%d"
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
