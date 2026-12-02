#!/usr/bin/env python3
"""Read-only hardware collectors for SynoThermal v0.1."""

import collections
import glob
import hashlib
import os
import re
import shutil
import socket
import subprocess
import threading
import time
from datetime import datetime

VERSION = "0.1.0"

# ARC Control grants this package a narrowly scoped execution path. Never pass
# request data or arbitrary user input to spm-exec.
ARC_SPM_EXEC = "/var/packages/arc-control/target/app/bin/spm-exec"
NVME_BIN_CANDIDATES = ("/sbin/nvme", "/usr/sbin/nvme", "/bin/nvme", "/usr/bin/nvme")
PYTHON_BIN_CANDIDATES = ("/bin/python3", "/usr/bin/python3")
HBA_HOST_PATH = "/sys/class/scsi_host/host4"
HBA_PROBE_PATH = "/var/packages/SynoThermal/scripts/hba_mpi_temp_probe.py"

HBA_PROBE_SHA256 = "6e8fbefe1070976f2e6ec597a1b105e451b361e4fcbd7bd4a8de147fe6a8bfe5"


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


def is_trusted_root_file(path, executable=False):
    """Require a root-owned, non-group/world-writable file and parent path."""
    try:
        absolute_path = os.path.abspath(path)
        real_path = os.path.realpath(absolute_path)
        if not os.path.isfile(real_path):
            return False
        file_info = os.stat(real_path)
        if file_info.st_uid != 0 or file_info.st_mode & 0o022:
            return False
        if executable and not os.access(real_path, os.X_OK):
            return False

        # Check both the supplied path and its resolved target so a package
        # user cannot replace a symlink in a writable parent directory.
        for candidate in (absolute_path, real_path):
            directory = os.path.dirname(candidate)
            while True:
                info = os.stat(directory)
                if info.st_uid != 0 or info.st_mode & 0o022:
                    return False
                parent = os.path.dirname(directory)
                if parent == directory:
                    break
                directory = parent
        return True
    except OSError:
        return False


def find_trusted_executable(candidates, label):
    for candidate in candidates:
        if is_trusted_root_file(candidate, executable=True):
            return os.path.realpath(candidate)
    raise RuntimeError("%s not found at a trusted root-owned path" % label)


def run_spm_exec(command_args, timeout=12):
    """Run one fixed, root-owned hardware query through ARC's package grant."""
    if not command_args or not os.path.isabs(command_args[0]):
        raise RuntimeError("Refusing a privileged command without an absolute executable path")
    if not is_trusted_root_file(ARC_SPM_EXEC, executable=True):
        raise RuntimeError("ARC Control spm-exec is unavailable or fails root-owned path checks")
    if not is_trusted_root_file(command_args[0], executable=True):
        raise RuntimeError("Refusing an untrusted privileged executable: %s" % command_args[0])
    return run_command([ARC_SPM_EXEC] + list(command_args), timeout=timeout)


def classify_spm_error(error):
    message = str(error).lower()
    if "arc control" in message and "spm-exec" in message:
        return "arc_missing"
    if any(token in message for token in (
        "permission", "not authorized", "unauthorized", "authorization",
        "not permitted", "access denied", "not allowed"
    )):
        return "authorization_required"
    return "error"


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
            if chip.lower() == "coretemp" or (
                chip.lower() == "nct6798" and label.upper().startswith("PECI AGENT")
            ):
                group = "cpu"
            elif chip.lower() == "nct6798":
                group = "board"
            else:
                group = "other"
            sensors.append({
                "id": "hwmon.%s.%s" % (chip, channel),
                "source": "hwmon",
                "device": chip,
                "device_path": device_path,
                "channel": channel,
                "label": label,
                "group": group,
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
    # Match only the composite "temperature :" field. Sensor 1..8 are
    # auxiliary fields and may legitimately report zero on the Optane device.
    match = re.search(
        r"^\s*temperature\s*:\s*(-?\d+(?:\.\d+)?)\s*C\b",
        output,
        re.IGNORECASE | re.MULTILINE
    )
    if not match:
        return None
    value = float(match.group(1))
    if not 0 < value < 150:
        return None
    return int(value) if value.is_integer() else value


def _nvme_sensor(name, model, value=None, status="error", error=None):
    return {
        "id": "%s.composite" % name,
        "source": "arc-spm-exec / nvme-cli",
        "device": name,
        "channel": "Composite",
        "label": "%s Composite Temperature" % name,
        "group": "nvme",
        "value": value,
        "unit": "C",
        "status": status,
        "detail": model,
        "last_success_at": now_iso() if value is not None else None,
        "error": error
    }


def collect_nvme():
    """Collect each NVMe controller independently through ARC spm-exec."""
    paths = [
        path for path in sorted(glob.glob("/dev/nvme[0-9]*"))
        if re.fullmatch(r"/dev/nvme[0-9]+", path)
    ]
    if not paths:
        return {"sensors": [], "errors": [], "found": False}

    sensors = []
    errors = []
    try:
        command = find_trusted_executable(NVME_BIN_CANDIDATES, "nvme-cli")
    except Exception as exc:
        message = str(exc)
        status = classify_spm_error(exc)
        for path in paths:
            name = os.path.basename(path)
            model = read_text("/sys/class/nvme/%s/model" % name, "NVMe Controller")
            sensors.append(_nvme_sensor(name, model, status=status, error=message))
        return {"sensors": sensors, "errors": [message], "found": True}

    for path in paths:
        name = os.path.basename(path)
        model = read_text("/sys/class/nvme/%s/model" % name, "NVMe Controller")
        try:
            output = run_spm_exec([command, "smart-log", path], timeout=10)
            temperature = parse_nvme_temperature(output)
            if temperature is None:
                raise RuntimeError(
                    "%s returned no valid composite temperature; zero and -1.00 C are rejected"
                    % name
                )
            status = "valid" if temperature < 100 else "suspect"
            sensors.append(_nvme_sensor(name, model, temperature, status=status))
        except Exception as exc:
            message = "%s: %s" % (name, str(exc)[:200])
            errors.append(message)
            sensors.append(_nvme_sensor(
                name, model, status=classify_spm_error(exc), error=message
            ))

    return {"sensors": sensors, "errors": errors, "found": True}


def parse_hba_probe_output(output):
    """Parse the fixed ds10 MPI Page 7 probe; Board Temperature may be absent."""
    sensors = []
    for label, channel, sensor_id in (
        ("IOC Temperature", "IOC Temperature", "hba.host4.ioc"),
        ("Board Temperature", "Board Temperature", "hba.host4.board")
    ):
        match = re.search(
            r"^\s*%s\s*:\s*(-?\d+(?:\.\d+)?)\s*C\s*$" % re.escape(label),
            output,
            re.IGNORECASE | re.MULTILINE
        )
        if not match:
            continue
        value = float(match.group(1))
        if not 0 < value < 150:
            continue
        sensors.append({
            "id": sensor_id,
            "source": "arc-spm-exec / MPI IO Unit Page 7",
            "device": "mpt2sas",
            "channel": channel,
            "label": "HBA %s" % channel,
            "group": "hba",
            "value": int(value) if value.is_integer() else value,
            "unit": "C",
            "status": "valid",
            "detail": "LSI SAS2308 · 9207-8i",
            "last_success_at": now_iso(),
            "error": None
        })
    if not any(sensor["id"] == "hba.host4.ioc" for sensor in sensors):
        raise RuntimeError("HBA probe did not return a valid IOC Temperature")
    return sensors


def collect_hba():
    """Read only the validated ds10 host4 /dev/mpt2ctl path via ARC spm-exec."""
    if not os.path.isdir(HBA_HOST_PATH):
        return {"sensors": [], "errors": [], "found": False}

    proc_name = read_text(os.path.join(HBA_HOST_PATH, "proc_name"))
    if proc_name != "mpt2sas":
        message = "Validated host4 controller is not mpt2sas (found %s)" % (proc_name or "unknown")
        sensor = {
            "id": "hba.host4.ioc", "source": "arc-spm-exec / MPI IO Unit Page 7",
            "device": proc_name or "host4", "channel": "IOC Temperature",
            "label": "HBA IOC Temperature", "group": "hba", "value": None,
            "unit": "C", "status": "error", "detail": "LSI 9207-8i",
            "last_success_at": None, "error": message
        }
        return {"sensors": [sensor], "errors": [message], "found": True}

    probe = HBA_PROBE_PATH
    try:
        if not is_trusted_root_file(probe, executable=False):
            raise RuntimeError("Trusted HBA probe is missing or not root-owned/read-only")
        with open(probe, "rb") as stream:
            if hashlib.sha256(stream.read()).hexdigest() != HBA_PROBE_SHA256:
                raise RuntimeError("Installed HBA probe SHA-256 mismatch")
        python_bin = find_trusted_executable(PYTHON_BIN_CANDIDATES, "Python 3")
        output = run_spm_exec([python_bin, "-I", probe], timeout=15)
        return {"sensors": parse_hba_probe_output(output), "errors": [], "found": True}
    except Exception as exc:
        message = str(exc)[:240]
        sensor = {
            "id": "hba.host4.ioc", "source": "arc-spm-exec / MPI IO Unit Page 7",
            "device": "mpt2sas", "channel": "IOC Temperature",
            "label": "HBA IOC Temperature", "group": "hba", "value": None,
            "unit": "C", "status": classify_spm_error(exc), "detail": "LSI SAS2308 · 9207-8i",
            "last_success_at": None, "error": message
        }
        return {"sensors": [sensor], "errors": [message], "found": True}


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
            "nvme": {"sensors": [], "errors": [], "found": False},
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
            ("hba", 15, collect_hba)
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
        if name in ("nvme", "hba"):
            return any(sensor.get("value") is not None for sensor in value.get("sensors", []))
        return bool(value)

    def _stamp_success(self, name, result, timestamp):
        if name == "hwmon":
            for collection in ("sensors", "fans", "pwms"):
                for item in result.get(collection, []):
                    item["last_success_at"] = timestamp
        elif name == "disks":
            for item in result:
                item["last_success_at"] = timestamp

    def _merge_device_sensors(self, previous, current, found):
        previous_by_id = {item.get("id"): item for item in previous}
        merged = []
        for item in current:
            sensor = dict(item)
            sensor_id = sensor.get("id")
            old = previous_by_id.pop(sensor_id, None)
            is_fresh = (
                sensor.get("value") is not None
                and sensor.get("status") in ("valid", "suspect", "unverified")
            )
            if is_fresh:
                sensor.setdefault("last_success_at", now_iso())
                merged.append(sensor)
            elif old and old.get("last_success_at"):
                stale = dict(old)
                stale["status"] = "stale"
                stale["last_error"] = sensor.get("error") or "Latest sensor query failed"
                stale["error"] = stale["last_error"]
                merged.append(stale)
            else:
                merged.append(sensor)

        # Keep disappeared devices visible as stale rather than silently
        # deleting their last known temperature from the dashboard.
        for old in previous_by_id.values():
            stale = dict(old)
            stale["status"] = "stale" if old.get("last_success_at") else "unavailable"
            stale["last_error"] = (
                "Device is no longer detected" if found else "No controller detected"
            )
            stale["error"] = stale["last_error"]
            merged.append(stale)
        return merged

    def _mark_cache_stale(self, name, previous, error):
        def mark(items):
            marked = []
            for item in items:
                copy = dict(item)
                copy["status"] = "stale"
                copy["last_error"] = error[:240]
                copy["error"] = error[:240]
                marked.append(copy)
            return marked

        if name == "hwmon":
            return {
                "sensors": mark(previous.get("sensors", [])),
                "fans": mark(previous.get("fans", [])),
                "pwms": mark(previous.get("pwms", []))
            }
        if name == "disks":
            return mark(previous)
        if name in ("nvme", "hba"):
            result = dict(previous)
            result["sensors"] = mark(previous.get("sensors", []))
            result["errors"] = [error[:240]]
            return result
        return previous

    def _poll(self, name, callback):
        attempted_at = now_iso()
        try:
            result = callback()
            previous_status = self._source_status[name]
            if name in ("nvme", "hba"):
                current_sensors = list(result.get("sensors", []))
                fresh_sensors = [
                    item for item in current_sensors
                    if item.get("value") is not None
                    and item.get("status") in ("valid", "suspect", "unverified")
                ]
                for item in fresh_sensors:
                    item.setdefault("last_success_at", attempted_at)

                previous = self._cache.get(name, {})
                result["sensors"] = self._merge_device_sensors(
                    previous.get("sensors", []),
                    current_sensors,
                    result.get("found", False)
                )
                errors = result.get("errors", [])
                if not result.get("found"):
                    status = "not_found"
                elif errors and fresh_sensors:
                    status = "partial"
                elif errors:
                    states = [item.get("status") for item in current_sensors]
                    status = next(
                        (candidate for candidate in ("authorization_required", "arc_missing")
                         if candidate in states),
                        "error"
                    )
                else:
                    status = "ok" if fresh_sensors else "error"

                error = "; ".join(errors)[:240] if errors else None
                last_success_at = (
                    max(item["last_success_at"] for item in fresh_sensors)
                    if fresh_sensors else previous_status.get("last_success_at")
                )
            else:
                self._stamp_success(name, result, attempted_at)
                status = "ok" if self._cache_has_data(name, result) else "not_found"
                error = None
                last_success_at = (
                    attempted_at if self._cache_has_data(name, result)
                    else previous_status.get("last_success_at")
                )

            with self._lock:
                self._cache[name] = result
                self._source_status[name] = {
                    "status": status,
                    "updated_at": last_success_at,
                    "last_success_at": last_success_at,
                    "last_attempt_at": attempted_at,
                    "error": error
                }
        except Exception as exc:
            message = str(exc)[:240]
            with self._lock:
                previous = self._cache.get(name)
                has_data = self._cache_has_data(name, previous)
                self._cache[name] = self._mark_cache_stale(name, previous, message)
                previous_status = self._source_status[name]
                status = "stale" if has_data else (
                    classify_spm_error(exc) if name in ("nvme", "hba") else "error"
                )
                last_success_at = (
                    previous_status.get("last_success_at")
                    or previous_status.get("updated_at")
                )
                self._source_status[name] = {
                    "status": status,
                    "updated_at": last_success_at,
                    "last_success_at": last_success_at,
                    "last_attempt_at": attempted_at,
                    "error": message
                }

    def _source_loop(self, name, interval, callback):
        while not self._stop.is_set():
            self._poll(name, callback)
            self._stop.wait(interval)

    def _compose_snapshot(self):
        hwmon = self._cache["hwmon"]
        disks = self._cache["disks"]
        nvme = self._cache["nvme"]["sensors"]
        hba = self._cache["hba"]["sensors"]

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
                "detail": disk.get("capacity"),
                "last_success_at": disk.get("last_success_at"),
                "last_error": disk.get("last_error")
            })

        sensors = list(hwmon["sensors"]) + disk_sensors + list(nvme) + list(hba)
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
            try:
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
            except Exception as exc:
                print("[history] snapshot update failed: %s" % str(exc)[:240], flush=True)
            self._stop.wait(2)

    def snapshot(self):
        with self._lock:
            return self._snapshot

    def history(self, minutes=10):
        cutoff = time.time() - max(1, min(int(minutes), 15)) * 60
        with self._lock:
            return [sample for sample in self._history if sample["timestamp"] >= cutoff]
