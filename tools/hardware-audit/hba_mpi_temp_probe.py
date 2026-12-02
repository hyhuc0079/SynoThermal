#!/usr/bin/env python3
"""Read LSI MPI IO Unit Page 7 temperature.

Validated on DSM 7.4.1-90080, x86_64, LSI SAS2308 / 9207-8i:
  host: /sys/class/scsi_host/host4
  control node: /dev/mpt2ctl

This probe uses MPI CONFIG PAGE HEADER and CONFIG PAGE READ CURRENT.
It does not issue a config-page write, reset, or firmware update.
The host and control-node paths are intentionally fixed to the tested ds10
configuration; verify them before adapting to another HBA or host.
"""

import os
import fcntl
import struct
import ctypes

HOST = "/sys/class/scsi_host/host4"
DEVICE = "/dev/mpt2ctl"

MPTCOMMAND = (
    (3 << 30) |
    (72 << 16) |
    (ord("L") << 8) |
    20
)

REPLY_SIZE = 128
DATA_SIZE = 4096

if os.geteuid() != 0:
    raise SystemExit("Run as root: access to the MPT control node is required.")

with open(HOST + "/unique_id") as f:
    IOC = int(f.read().strip())


def query(fd, action, version=0, words=0):
    reply = ctypes.create_string_buffer(REPLY_SIZE)
    data = ctypes.create_string_buffer(DATA_SIZE)

    msg = bytearray(28)
    msg[0] = action
    msg[3] = 0x04
    msg[20] = version
    msg[21] = words
    msg[22] = 7
    msg[23] = 0

    arg = bytearray(
        struct.pack(
            "<IIIIQQQQIIIII",
            IOC, 0, 0, 10,
            ctypes.addressof(reply),
            ctypes.addressof(data),
            0, 0,
            REPLY_SIZE,
            DATA_SIZE,
            0, 0, 7
        ) + msg
    )

    fcntl.ioctl(fd, MPTCOMMAND, arg, True)

    r = reply.raw
    if r[3] != 0x04:
        raise RuntimeError("Unexpected MPI reply function")

    status = struct.unpack_from("<H", r, 14)[0] & 0x7fff
    if status != 0:
        raise RuntimeError("MPI IOC Status: 0x%04x" % status)

    return r, data.raw


def print_temperature(name, page, offset):
    value, unit = struct.unpack_from("<HB", page, offset)
    if unit == 2:
        print("%s: %d C" % (name, value))
    elif unit == 0:
        print("%s: Not present" % name)
    else:
        print("%s: value=%d unit=%d" % (name, value, unit))


print("========== HBA MPI TEMPERATURE ==========")
print("Host:", HOST)
print("IOC:", IOC)
print("Device:", DEVICE)

fd = os.open(DEVICE, os.O_RDWR)
try:
    # MPI CONFIG PAGE HEADER
    reply, _ = query(fd, 0)
    version = reply[20]
    words = reply[21]

    print("Page Version:", version)
    print("Page Length:", words, "DWORD")

    # MPI CONFIG PAGE READ CURRENT
    reply, data = query(fd, 1, version, words)
    page = data[:words * 4]

    print("Raw Page:", page.hex())
    print_temperature("IOC Temperature", page, 0x10)
    print_temperature("Board Temperature", page, 0x14)
finally:
    os.close(fd)
