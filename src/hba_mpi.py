#!/usr/bin/env python3
"""Read-only LSI Fusion-MPT MPI IO Unit Page 7 temperature collector.

The ioctl sequence mirrors the probe validated on ds10 (LSI SAS2308 / 9207-8i).
It issues CONFIG PAGE HEADER and CONFIG PAGE READ CURRENT only. No config-page
write, controller reset, firmware operation, or fan-control operation exists here.
"""

import ctypes
import fcntl
import glob
import os
import struct

MPTCOMMAND = (3 << 30) | (72 << 16) | (ord("L") << 8) | 20
REPLY_SIZE = 128
DATA_SIZE = 4096


def _read(path, default=""):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as stream:
            return stream.read().strip()
    except OSError:
        return default


def _query(fd, ioc, action, version=0, words=0):
    reply = ctypes.create_string_buffer(REPLY_SIZE)
    data = ctypes.create_string_buffer(DATA_SIZE)

    message = bytearray(28)
    message[0] = action
    message[3] = 0x04
    message[20] = version
    message[21] = words
    message[22] = 7
    message[23] = 0

    argument = bytearray(
        struct.pack(
            "<IIIIQQQQIIIII",
            ioc, 0, 0, 10,
            ctypes.addressof(reply),
            ctypes.addressof(data),
            0, 0,
            REPLY_SIZE,
            DATA_SIZE,
            0, 0, 7
        ) + message
    )

    fcntl.ioctl(fd, MPTCOMMAND, argument, True)
    response = reply.raw

    if response[3] != 0x04:
        raise RuntimeError("Unexpected MPI reply function")

    status = struct.unpack_from("<H", response, 14)[0] & 0x7fff
    if status != 0:
        raise RuntimeError("MPI IOC status 0x%04x" % status)

    return response, data.raw


def decode_temperature(page, offset):
    """Return Celsius value for an MPI temperature field, or None if absent."""
    if len(page) < offset + 3:
        return None
    value, unit = struct.unpack_from("<HB", page, offset)
    if unit == 2:
        return int(value)
    return None


def _read_controller(host_path, proc_name):
    if ctypes.sizeof(ctypes.c_void_p) != 8:
        raise RuntimeError("The validated MPI ioctl layout currently requires a 64-bit DSM userspace")

    ioc_text = _read(os.path.join(host_path, "unique_id"))
    if not ioc_text:
        raise RuntimeError("SCSI host has no readable unique_id")
    ioc = int(ioc_text)

    control_node = "/dev/mpt2ctl" if proc_name == "mpt2sas" else "/dev/mpt3ctl"
    if not os.path.exists(control_node):
        raise FileNotFoundError(control_node)

    fd = os.open(control_node, os.O_RDONLY)
    try:
        header, _ = _query(fd, ioc, 0)
        version = header[20]
        words = header[21]
        if words < 7 or words * 4 > DATA_SIZE:
            raise RuntimeError("Unexpected MPI Page 7 length: %d DWORD" % words)

        _, data = _query(fd, ioc, 1, version, words)
        page = data[:words * 4]
        if len(page) < 0x17:
            raise RuntimeError("MPI Page 7 response is too short")

        pci_path = os.path.realpath(os.path.join(host_path, "device", ".."))
        vendor = _read(os.path.join(pci_path, "vendor"))
        device = _read(os.path.join(pci_path, "device"))
        host_name = os.path.basename(host_path)

        sensors = []
        ioc_temp = decode_temperature(page, 0x10)
        if ioc_temp is not None and 0 < ioc_temp < 150:
            sensors.append({
                "id": "hba.%s.ioc" % host_name,
                "source": "mpi",
                "device": proc_name,
                "channel": "IOC Temperature",
                "label": "HBA IOC Temperature",
                "group": "hba",
                "value": ioc_temp,
                "unit": "C",
                "status": "valid",
                "detail": "%s %s" % (vendor or "LSI", device or "HBA")
            })

        board_temp = decode_temperature(page, 0x14)
        if board_temp is not None and 0 < board_temp < 150:
            sensors.append({
                "id": "hba.%s.board" % host_name,
                "source": "mpi",
                "device": proc_name,
                "channel": "Board Temperature",
                "label": "HBA Board Temperature",
                "group": "hba",
                "value": board_temp,
                "unit": "C",
                "status": "valid",
                "detail": "%s %s" % (vendor or "LSI", device or "HBA")
            })
        return sensors
    finally:
        os.close(fd)


def collect_hba_sensors():
    """Return (sensors, errors, controller_found)."""
    sensors = []
    errors = []
    found = False

    for host_path in sorted(glob.glob("/sys/class/scsi_host/host*")):
        proc_name = _read(os.path.join(host_path, "proc_name"))
        if proc_name not in ("mpt2sas", "mpt3sas"):
            continue
        found = True
        try:
            sensors.extend(_read_controller(host_path, proc_name))
        except Exception as exc:
            errors.append("%s: %s" % (os.path.basename(host_path), str(exc)))

    return sensors, errors, found
