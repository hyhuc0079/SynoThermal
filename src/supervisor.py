#!/usr/bin/env python3
"""Package-user supervisor that restarts the read-only HTTP service on failure."""

import argparse
import os
import signal
import subprocess
import sys
import time

STOPPING = False
CHILD = None


def _request_stop(_signum, _frame):
    global STOPPING
    STOPPING = True


def _wait_or_stop(seconds):
    deadline = time.monotonic() + seconds
    while not STOPPING and time.monotonic() < deadline:
        time.sleep(min(0.5, max(0.0, deadline - time.monotonic())))


def main():
    global CHILD
    parser = argparse.ArgumentParser(description="SynoThermal package-user supervisor")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()

    server_script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "server.py")
    if not os.path.isfile(server_script):
        raise SystemExit("SynoThermal server.py is missing: %s" % server_script)

    signal.signal(signal.SIGTERM, _request_stop)
    signal.signal(signal.SIGINT, _request_stop)

    while not STOPPING:
        print("[supervisor] starting SynoThermal HTTP service", flush=True)
        try:
            CHILD = subprocess.Popen(
                [sys.executable, server_script, "--host", args.host, "--port", str(args.port)],
                stdin=subprocess.DEVNULL,
                close_fds=True
            )
        except OSError as exc:
            print("[supervisor] failed to launch HTTP service: %s" % exc, flush=True)
            _wait_or_stop(5)
            continue

        while CHILD.poll() is None and not STOPPING:
            time.sleep(1)

        if STOPPING and CHILD.poll() is None:
            print("[supervisor] stopping HTTP service", flush=True)
            CHILD.terminate()
            try:
                CHILD.wait(timeout=10)
            except subprocess.TimeoutExpired:
                CHILD.kill()
                CHILD.wait()
            break

        return_code = CHILD.wait()
        CHILD = None
        if STOPPING:
            break

        print(
            "[supervisor] HTTP service exited with status %s; restarting in 5 seconds"
            % return_code,
            flush=True
        )
        _wait_or_stop(5)

    print("[supervisor] stopped", flush=True)


if __name__ == "__main__":
    main()
