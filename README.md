# SynoThermal

群晖 DSM 硬件温度、风扇转速及 PWM 只读监控面板。

**Current release line: v0.1.0 — Read-only monitoring prototype**

SynoThermal v0.1 turns the verified ds10 hardware-discovery work into a small DSM package. The complete collector and dashboard run as the dedicated, unprivileged `synothermal` package user. There is no root helper and no privilege escalation.

## v0.1 scope

| Capability | v0.1 |
|---|---|
| CPU package / core temperatures (coretemp) | Included when readable |
| NCT6798 temperature channels | Included, with conservative validity labels |
| NCT6798 fan tachometer RPM | Included when readable |
| NCT6798 PWM readback | Included when readable; read-only |
| SATA HDD / SSD model and temperature (synodisk --enum) | Included when permitted to the package user |
| NVMe composite temperature (nvme smart-log) | Included when device access is permitted |
| LSI SAS2 HBA IOC temperature (MPI IO Unit Page 7) | Best effort; may be unavailable if DSM restricts the MPT device node |
| Temperature and fan-RPM trend charts | Included; in-memory history |
| Fan curve editor / PWM write / control policies | Not included |
| Condition builder / automatic fan control | Not included |
| SES temperature and cooling-element decoding | Deferred until standards-correct decoding is validated |
| DIMM temperature | Deferred; no readable path was discovered on ds10 |

## DSM package

A pure-Python .spk package is built by `scripts/build-spk.sh`.

Requirements:

- DSM 7.0 or later
- Python 3 runtime available on the NAS (`python3`)
- `synodisk` for SATA disk telemetry (optional source)
- `nvme-cli` for NVMe telemetry (optional source)

No root execution or root development token is requested. DSM starts the complete service as the dedicated `synothermal` package user. Each hardware source is independently polled; if the package user cannot access a particular command or device node, that source reports its permission error while the rest of the dashboard remains available.

The LSI MPI adapter only issues CONFIG PAGE HEADER and CONFIG PAGE READ CURRENT commands. It does not issue configuration writes, resets, or firmware operations. Access to `/dev/mpt2ctl` or `/dev/mpt3ctl` is not elevated by SynoThermal; on systems where DSM restricts the device node to root, HBA temperature will be unavailable in v0.1.

The first empirical target is DSM 7.4.1-90080 on the ds10 SA6400/x86_64 host. The package is marked noarch because it contains no native binary. The current MPI ioctl layout requires 64-bit userspace.

### Build locally

~~~sh
python3 -m unittest discover -s tests -v
python3 -m py_compile src/*.py
sh -n packaging/scripts/start-stop-status
sh scripts/build-spk.sh
~~~

The output is written to `dist/SynoThermal-0.1.0-0002-noarch.spk`.

### Install

1. Open DSM **Package Center → Manual Install**.
2. Select the generated .spk.
3. Start SynoThermal from Package Center.
4. Open http://NAS-IP:8765/.

Installing or starting the package does not require a DSM reboot. The service can be stopped and started through Package Center.

The dashboard listens on TCP port 8765 on the NAS interfaces. DSM port-config registration marks this service as not eligible for port forwarding. It has no separate login layer in v0.1; keep the port on a trusted LAN and do not expose it through manual port forwarding or the public Internet. Restrict access with the DSM firewall if needed.

## Collection intervals

| Source | Interval | Method |
|---|---:|---|
| hwmon / coretemp / NCT6798 | 2 seconds | Read sysfs attributes |
| HBA | 15 seconds | MPI Config Page Header + Read Current |
| NVMe | 15 seconds | nvme smart-log |
| SATA disks | 60 seconds | One synodisk --enum invocation |

No SMART self-test is run. The collector does not use smartctl as a temperature fallback because standby/power-state behavior was not fully validated across the installed disks.

## Read-only safety boundary

- No code path writes to `/sys/class/hwmon/pwm*`.
- No fan speed, PWM duty, BIOS setting, kernel module, or controller configuration is changed.
- The HBA adapter requests read-only file access and issues MPI read operations only.
- All package scripts and the HTTP service run as the `synothermal` package user; there is no root helper or root lifecycle action.
- HTTP write methods return 405 Method Not Allowed.
- History is kept in memory for up to 15 minutes. No database is installed.

Sensor readings are tagged as valid, unverified, suspect, unavailable, fault, or no_signal. A zero RPM value means there is no tachometer signal; it is not proof that a fan is physically stopped. The synodisk Slot ID is not used as a physical bay mapping.

## API

- GET /api/v1/healthz
- GET /api/v1/snapshot
- GET /api/v1/history?minutes=10

There are no write endpoints.

## Repository layout

- src/ — Python collector and HTTP service
- web/ — static dashboard assets; no external CDN
- packaging/ — DSM SPK metadata and lifecycle scripts
- scripts/build-spk.sh — builds the installable package
- tests/ — parser, HTTP and package privilege tests
- docs/hardware-discovery/ — empirical hardware baseline and sanitized raw evidence
- .github/workflows/ — automated test and SPK artifact build

## Hardware discovery baseline

See `docs/hardware-discovery/2026-12-03-ds10-baseline.md` for the tested interfaces, captured values, limitations, and source-specific cautions.

## License

GPL-3.0.
