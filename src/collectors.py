#!/usr/bin/env python3
"""Read-only hardware collectors for SynoThermal v0.1."""

import collections
import glob
import os
import re
import shutil
import socket
import subprocess
import threading
import time
from datetime import datetime

from hba_mpi import collect_hba_sensors

VERSION = "0.1.0"


def now_iso():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def read_text(path, default=""):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as stream:
            return stream.read().strip()
    except OSError:
        return default


def find_command(name, candidates=()):
    found = shutil.which(name)
    if found:
        return found
    for path in candidates:
        if os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return None


def run_command(args, timeout=12):
    completed = subprocess.run(
        args,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
        timeout=timeout,
        check=False
    )
    if completed.returncode != 0:
        message = completed.stderr.strip() or completed.stdout.strip()
        raise RuntimeError("%s exited %d: %s" % (args[0], completed.returncode, message[:240]))
    return completed.stdout


def _number(path):
    raw = read_text(path)
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def classify_hwmon_temperature(chip, label, raw_value, fault=False):
    """Conservative quality classification; raw readings are never discarded."""
    if fault:
        return "fault"
    if raw_value is None:
        return "read_error"
    if raw_value == 0:
        return "unavailable"
    if raw_value >= 100000 or raw_value <= -55000:
        return "suspect"

    if chip.lower() == "nct6798":
        upper = label.upper()
        if upper.startswith("AUXTIN") or upper.startswith("PCH_"):
            return "unverified"
        if upper in ("SYSTIN", "CPUTIN"):
            return "unverified"
        if upper.startswith("PECI"):
            return "valid"

    if chip.lower() == "coretemp":
        return "valid"
    return "unverified"


def collect_hwmon(root="/sys/class/hwmon"):
    sensors = []
    fans = []
    pwms = []

    for hwmon_path in sorted(glob.glob(os.path.join(root, "hwmon*"))):
        if not os.path.isdir(hwmon_path):
            continue
        chip = read_text(os.path.join(hwmon_path, "name"), "unknown")
        device_path = os.path.realpath(os.path.join(hwmon_path, "device"))

        for input_path in sorted(glob.glob(os.path.join(hwmon_path, "temp*_input"))):
            base = input_path[:-6]
            channel = os.path.basename(base)
            label = read_text(base + "_label", channel)
            raw_value = _number(input_path)
            fault = read_text(base + "_fault", "0") == "1"
            status = classify_hwmon_temperature(chip, label, raw_value, fault)
            maximum = _number(base + "_max")
            critical = _number(base + "_crit")
            sensors.append({
                "id": "hwmon.%s.%s" % (chip, channel),
                "source": "hwmon",
                "device": chip,
                "device_path": device_path,
                "channel": channel,
                "label": label,
                "group": "cpu" if chip.lower() == "coretemp" else ("board" if chip.lower() == "nct6798" else "other"),
                "value": round(raw_value / 1000.0, 1) if raw_value is not None else None,
                "raw_value": raw_value,
                "unit": "C",
                "status": status,
                "max_c": maximum / 1000.0 if maximum is not None else None,
                "crit_c": critical / 1000.0 if critical is not None else None
            })

        for input_path in sorted(glob.glob(os.path.join(hwmon_path, "fan*_input"))):
            base = input_path[:-6]
            channel = os.path.basename(base)
            label = read_text(base + "_label", channel)
            rpm = _number(input_path)
            fans.append({
                "id": "hwmon.%s.%s" % (chip, channel),
                "source": "hwmon",
                "device": chip,
                "channel": channel,
                "label": label,
                "rpm": rpm,
                "status": "no_signal" if rpm == 0 else ("valid" if rpm is not None and rpm > 0 else "read_error")
            })

        for pwm_path in sorted(glob.glob(os.path.join(hwmon_path, "pwm[0-9]*"))):
            channel = os.path.basename(pwm_path)
            if not re.fullmatch(r"pwm[0-9]+", channel):
                continue
            raw_value = _number(pwm_path)
            enable = _number(pwm_path + "_enable")
            if raw_value is None:
                continue
            pwms.append({
                "id": "hwmon.%s.%s" % (chip, channel),
                "source": "hwmon",
                "device": chip,
                "channel": channel,
                "raw": raw_value,
                "percent": round(raw_value * 100.0 / 255.0, 1) if 0 <= raw_value <= 255 else None,
                "enable": enable,
                "status": "read_only" if 0 <= raw_value <= 255 else "invalid"
            })

    return {"sensors": sensors, "fans": fans, "pwms": pwms}


def parse_synodisk_enum(output):
    """Parse the human-readable Disk Info blocks emitted by synodisk --enum."""
    disks = []
    current = None

    def finish():
        if not current:
            return
        path = current.get("disk_path")
        if not path:
            return
        temp = current.get("temperature_c")
        status = "valid" if temp is not None and 0 < temp < 100 else "suspect"
        slot = current.get("slot_id")
        if slot in (None, "", "-1"):
            slot = None
        disks.append({
            "id": current.get("disk_id") or path,
            "path": path,
            "model": current.get("disk_model") or "Unknown model",
            "capacity": current.get("capacity"),
            "slot_id": slot,
            "temperature_c": temp,
            "status": status
        })

    for line in output.splitlines():
        if "Disk Info" in line:
            finish()
            current = {}
            continue
        if current is None:
            continue
        match = re.match(r"\s*>>\s*([^:]+)\s*:\s*(.*?)\s*$", line)
        if not match:
            continue
        key = match.group(1).strip().lower()
        value = match.group(2).strip()
        if key == "disk id":
            current["disk_id"] = value
        elif key == "slot id":
            current["slot_id"] = value
        elif key == "disk path":
            current["disk_path"] = value
        elif key == "disk model":
            current["disk_model"] = value
        elif key == "total capacity":
            current["capacity"] = value
        elif key in ("tempeture", "temperature", "temperature c"):
            temp_match = re.search(r"(-?\d+(?:\.\d+)?)\s*C", value, re.IGNORECASE)
            if temp_match:
                current["temperature_c"] = float(temp_match.group(1))

    finish()
    return disks


def collect_disks():
    command = find_command("synodisk", ("/usr/syno/bin/synodisk",))
    if not command:
        raise RuntimeError("synodisk command not found")
    return parse_synodisk_enum(run_command([command, "--enum"], timeout=20))


def parse_nvme_temperature(output):
    match = re.search(r"^\s*temperature\s*:\s*(\d+)\s*C\b", output, re.IGNORECASE | re.MULTILINE)
    if not match:
        return None
    value = int(match.group(1))
    return value if value > 0 else None


def collect_nvme():
    command = find_command("nvme", ("/sbin/nvme", "/usr/sbin/nvme", "/bin/nvme"))
    if not command:
        raise RuntimeError("nvme-cli not found")

    controllers = []
    for path in sorted(glob.glob("/dev/nvme[0-9]*")):
        if not re.fullmatch(r"/dev/nvme[0-9]+", path):
            continue
        name = os.path.basename(path)
        output = run_command([command, "smart-log", path], timeout=10)
        temperature = parse_nvme_temperature(output)
        if temperature is None:
            continue
        model = read_text("/sys/class/nvme/%s/model" % name, "NVMe")
        controllers.append({
            "id": "%s.composite" % name,
            "source": "nvme-smart",
            "device": name,
            "channel": "Composite",
            "label": "%s Composite Temperature" % name,
            "group": "nvme",
            "value": temperature,
            "unit": "C",
            "status": "valid" if 0 < temperature < 100 else "suspect",
            "detail": model
        })
    return controllers


def _host_info():
    version_text = read_text("/etc.defaults/VERSION")
    version = {}
    for line in version_text.splitlines():
        match = re.match(r'([A-Za-z0-9_]+)="(.*)"', line.strip())
        if match:
            version[match.group(1)] = match.group(2)

    platform_name = "Unknown"
    cmdline = read_text("/proc/cmdline")
    platform_match = re.search(r"(?:^|\s)syno_hw_version=([^\s]+)", cmdline)
    if platform_match:
        platform_name = platform_match.group(1)

    try:
        import platform as platform_module
        kernel = platform_module.release()
        machine = platform_module.machine()
    except Exception:
        kernel = ""
        machine = ""

    return {
        "hostname": socket.gethostname(),
        "platform": platform_name,
        "dsm_version": version.get("productversion", "Unknown"),
        "dsm_build": version.get("buildnumber", "Unknown"),
        "kernel": kernel,
        "machine": machine
    }


class HardwareMonitor:
    """Independent source pollers plus a bounded in-memory history sampler."""

    def __init__(self):
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._threads = []
        self._cache = {
            "hwmon": {"sensors": [], "fans": [], "pwms": []},
            "disks": [],
            "nvme": [],
            "hba": {"sensors": [], "errors": [], "found": False}
        }
        self._source_status = {
            name: {"status": "pending", "updated_at": None, "error": None}
            for name in ("hwmon", "disks", "nvme", "hba")
        }
        self._history = collections.deque(maxlen=450)
        self._host = _host_info()
        self._snapshot = self._compose_snapshot()

    def start(self):
        if self._threads:
            return
        jobs = (
            ("hwmon", 2, collect_hwmon),
            ("disks", 60, collect_disks),
            ("nvme", 15, collect_nvme),
            ("hba", 15, self._poll_hba)
        )
        for name, interval, callback in jobs:
            thread = threading.Thread(
                target=self._source_loop,
                args=(name, interval, callback),
                name="SynoThermal-" + name,
                daemon=True
            )
            self._threads.append(thread)
            thread.start()

        history_thread = threading.Thread(
            target=self._history_loop,
            name="SynoThermalHistory",
            daemon=True
        )
        self._threads.append(history_thread)
        history_thread.start()

    def stop(self):
        self._stop.set()
        for thread in self._threads:
            thread.join(timeout=3)

    def _cache_has_data(self, name, value):
        if name == "hwmon":
            return bool(value.get("sensors") or value.get("fans") or value.get("pwms"))
        if name == "hba":
            return bool(value.get("sensors"))
        return bool(value)

    def _poll(self, name, callback):
        try:
            result = callback()
            if name == "hba":
                if result["sensors"]:
                    status = "partial" if result["errors"] else "ok"
                elif result["found"]:
                    status = "error"
                else:
                    status = "not_found"
                error = "; ".join(result["errors"])[:240] if result["errors"] else None
            else:
                status = "ok" if self._cache_has_data(name, result) else "not_found"
                error = None
            with self._lock:
                self._cache[name] = result
                self._source_status[name] = {
                    "status": status,
                    "updated_at": now_iso(),
                    "error": error
                }
        except Exception as exc:
            with self._lock:
                previous = self._cache.get(name)
                self._source_status[name] = {
                    "status": "stale" if self._cache_has_data(name, previous) else "error",
                    "updated_at": self._source_status[name].get("updated_at"),
                    "error": str(exc)[:240]
                }

    def _poll_hba(self):
        sensors, errors, found = collect_hba_sensors()
        return {"sensors": sensors, "errors": errors, "found": found}

    def _source_loop(self, name, interval, callback):
        while not self._stop.is_set():
            self._poll(name, callback)
            self._stop.wait(interval)

    def _compose_snapshot(self):
        hwmon = self._cache["hwmon"]
        disks = self._cache["disks"]
        nvme = self._cache["nvme"]
        hba = self._cache["hba"]

        disk_sensors = []
        for disk in disks:
            disk_sensors.append({
                "id": "disk:%s" % disk["path"],
                "source": "synodisk",
                "device": disk["path"],
                "channel": "Temperature",
                "label": disk["model"],
                "group": "disk",
                "value": disk["temperature_c"],
                "unit": "C",
                "status": disk["status"],
                "detail": disk.get("capacity")
            })

        sensors = list(hwmon["sensors"]) + disk_sensors + list(nvme) + list(hba["sensors"])
        sensors.sort(key=lambda item: (item.get("group", ""), item.get("label", "")))

        return {
            "version": VERSION,
            "read_only": True,
            "host": self._host,
            "updated_at": now_iso(),
            "sensors": sensors,
            "fans": list(hwmon["fans"]),
            "pwms": list(hwmon["pwms"]),
            "disks": list(disks),
            "source_status": dict(self._source_status),
            "counts": {
                "temperatures": len(sensors),
                "fans": len(hwmon["fans"]),
                "pwms": len(hwmon["pwms"]),
                "disks": len(disks)
            }
        }

    def _history_loop(self):
        while not self._stop.is_set():
            with self._lock:
                self._snapshot = self._compose_snapshot()
                sensor_values = {
                    item["id"]: item["value"]
                    for item in self._snapshot["sensors"]
                    if item.get("value") is not None and item.get("status") in ("valid", "unverified")
                }
                fan_values = {
                    item["id"]: item["rpm"]
                    for item in self._snapshot["fans"]
                    if item.get("rpm") is not None and item.get("status") == "valid"
                }
                self._history.append({
                    "timestamp": time.time(),
                    "values": sensor_values,
                    "fans": fan_values
                })
            self._stop.wait(2)

    def snapshot(self):
        with self._lock:
            return self._snapshot

    def history(self, minutes=10):
        cutoff = time.time() - max(1, min(int(minutes), 15)) * 60
        with self._lock:
            return [sample for sample in self._history if sample["timestamp"] >= cutoff]
