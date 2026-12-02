#!/usr/bin/env python3
"""Privileged, read-only hardware collector.

This helper has no HTTP listener or control API. It publishes telemetry snapshots
for the unprivileged dashboard process to read.
"""

import argparse
import json
import os
import signal
import threading
import time

from collectors import HardwareMonitor, VERSION


def publish_snapshot(monitor, state_file):
    payload = json.dumps(monitor.snapshot(), ensure_ascii=False, separators=(",", ":"))
    parent = os.path.dirname(state_file)
    if parent:
        os.makedirs(parent, exist_ok=True)
    temporary = state_file + ".tmp"
    with open(temporary, "w", encoding="utf-8") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
    os.chmod(temporary, 0o644)
    os.replace(temporary, state_file)


def main():
    parser = argparse.ArgumentParser(description="SynoThermal privileged read-only collector")
    parser.add_argument("--state-file", default="/var/packages/SynoThermal/var/telemetry.json")
    args = parser.parse_args()

    stop_event = threading.Event()
    signal.signal(signal.SIGTERM, lambda _signum, _frame: stop_event.set())
    signal.signal(signal.SIGINT, lambda _signum, _frame: stop_event.set())

    monitor = HardwareMonitor()
    monitor.start()
    print("SynoThermal %s privileged read-only collector started" % VERSION, flush=True)

    try:
        while not stop_event.is_set():
            try:
                publish_snapshot(monitor, args.state_file)
            except Exception as exc:
                print("snapshot publish failed: %s" % exc, flush=True)
            stop_event.wait(2)
    finally:
        monitor.stop()
        print("SynoThermal privileged collector stopped", flush=True)


if __name__ == "__main__":
    main()
