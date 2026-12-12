# SynoThermal

群晖 DSM 硬件温度、风扇转速及 PWM 只读监控面板。

**源码构建 0014** 修复 DSM 桌面壁纸和任务栏样式异常。覆盖升级后按 Ctrl + F5 刷新桌面。下方 RC2 下载仍为 0013。

**v0.1.0-rc.2 · DSM 只读监控候选版**　[下载 SPK](https://github.com/hyhuc0079/SynoThermal/releases/tag/v0.1.0-rc.2) · [功能、安装步骤与发行说明](docs/releases/v0.1.0-rc.2.md)

SynoThermal v0.1 turns the verified ds10 hardware-discovery work into a small DSM package. The collector and dashboard run as the dedicated, unprivileged `synothermal` package user. There is no resident root daemon or root-running collector service. A single read-only HBA probe is installed as a runtime ownership-checked file outside the replaceable package target; it is invoked only through ARC's administrator-controlled `spm-exec` grant.

## v0.1 scope

| Capability | v0.1 |
|---|---|
| CPU package / core temperatures (coretemp) | Included when readable |
| NCT6798 temperature channels | Included, with conservative validity labels |
| NCT6798 fan tachometer RPM | Included when readable |
| NCT6798 PWM readback | Included when readable; read-only |
| SATA HDD / SSD model and temperature (synodisk --enum) | Included when permitted to the package user |
| NVMe composite temperature (nvme smart-log) | Included through ARC `spm-exec` after administrator authorization |
| LSI SAS2 HBA IOC temperature (MPI IO Unit Page 7) | Included through ARC `spm-exec` after administrator authorization; validated on ds10 host4 |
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
- ARC Control with the **SynoThermal** permission enabled in **Arc Control → Apps & Permissions** for NVMe and HBA telemetry (optional sources)

DSM starts the complete service as the dedicated `synothermal` package user. ARC's package grant is used only for two fixed query paths: `nvme smart-log` against enumerated controller nodes, and `/bin/python3 -I /var/packages/SynoThermal/scripts/hba_mpi_temp_probe.py`. The outer SPK scripts directory carries the standalone probe. DSM installs it alongside the lifecycle scripts. Runtime checks its installed ownership before use. Commands are passed as argument arrays without a shell; executable, probe and all parent paths must be root-owned and not group/world writable. If ARC is absent or authorization is disabled, the affected source reports `arc_missing` or `authorization_required`; hwmon and synodisk continue independently.

The LSI MPI probe reads CONFIG PAGE HEADER and CONFIG PAGE READ CURRENT only. It does not issue configuration writes, resets, or firmware operations. The validated HBA scope is ds10 `host4` / `mpt2sas` / `/dev/mpt2ctl`; do not infer support for other controllers without separate validation.

The first empirical target is DSM 7.4.1-90080 on the ds10 SA6400/x86_64 host. The package is marked noarch because it contains no native binary. The current MPI ioctl layout requires 64-bit userspace.

### Build locally

~~~sh
python3 -m unittest discover -s tests -v
python3 -m py_compile src/*.py
sh -n packaging/scripts/start-stop-status
sh scripts/build-spk.sh
~~~

The output is written to `dist/SynoThermal-0.1.0-0014-noarch.spk`.

### Install

1. Open DSM **Package Center → Manual Install**.
2. Select the generated .spk.
3. Start SynoThermal from Package Center.
4. For build 0014, sign in as a DSM administrator and launch SynoThermal from the main menu. Drag the icon to the desktop to pin it. The DSM window uses a same-origin CGI with DSM session and administrators group checks and requires curl. The original http://NAS-IP:8765/ remains unauthenticated. Restrict it to trusted clients.

On ds10, unassigned NVMe controllers default to M.2, including blank drives. This is a layout assumption, not automatic form factor detection. Set an explicit entry such as `nvmePlacement: { nvme3: "internal" }` in web/app.js for a U.2 controller. Verify controller numbers after hardware changes.

Installing or starting the package does not require a DSM reboot. The service can be stopped and started through Package Center. A small supervisor process also runs as `synothermal` and restarts the HTTP service if it exits unexpectedly; it does not run as root.

The dashboard listens on TCP port 8765 on the NAS interfaces. DSM port-config registration marks this service as not eligible for port forwarding. It has no separate login layer in v0.1; keep the port on a trusted LAN and do not expose it through manual port forwarding or the public Internet. Restrict access with the DSM firewall if needed.


### In-place upgrades

Install SynoThermal once through Package Center → Manual Install. For later releases, upload the newer `.spk` through Manual Install and let DSM perform an **upgrade**; do not uninstall the existing package first. The package identity remains `SynoThermal`, and every release must have a strictly higher `version` in `packaging/INFO`.

DSM runs the old package's stop lifecycle, then the new `preupgrade`, `postinst`, and `postupgrade` hooks. If the package was running before the upgrade, DSM starts the new version afterward. SynoThermal's upgrade hooks validate the replacement and prepare writable directories without deleting existing state.

Writable state lives outside the replaceable package target at `/var/packages/SynoThermal/var`:
- `run/` — transient PID/runtime files
- `log/` — service logs
- `config/` — reserved for user configuration and fan policies
- `data/` — reserved for persistent application data

During upgrade, the old postuninst hook removes the transient PID file. DSM deploys the replacement probe from the outer SPK scripts directory.

## Collection intervals

| Source | Interval | Method |
|---|---:|---|
| hwmon / coretemp / NCT6798 | 2 seconds | Read sysfs attributes |
| HBA | 15 seconds | ARC spm-exec + packaged MPI Page 7 probe |
| NVMe | 15 seconds | ARC spm-exec + nvme smart-log, per controller |
| SATA disks | 60 seconds | One synodisk --enum invocation |

No SMART self-test is run. The collector does not use smartctl as a temperature fallback because standby/power-state behavior was not fully validated across the installed disks.

## Read-only safety boundary

- No code path writes to `/sys/class/hwmon/pwm*`.
- No fan speed, PWM duty, BIOS setting, kernel module, or controller configuration is changed.
- The HBA probe opens the validated MPT control node for its ioctl transaction but issues MPI CONFIG PAGE HEADER and READ CURRENT only; it performs no page writes, reset, or firmware operation.
- The HTTP service and supervisor run as the `synothermal` package user. Root lifecycle hooks install one SHA-256-verified, read-only HBA probe outside `target`; no resident root daemon or root collector service is created. ARC's `spm-exec` grant is invoked only for fixed hardware-query commands.
- HTTP write methods return 405 Method Not Allowed.
- History is kept in memory for up to 15 minutes. No database is installed.

Sensor readings are tagged as valid, unverified, suspect, unavailable, fault, or no_signal. A zero RPM value means there is no tachometer signal; it is not proof that a fan is physically stopped. The synodisk Slot ID is not used as a physical bay mapping.

## API

- GET /api/v1/healthz
- GET /api/v1/dashboard (snapshot and 15 minutes of samples)
- GET /api/v1/snapshot
- GET /api/v1/history?minutes=10

There are no write endpoints.

## Repository layout

- src/ — Python collector and HTTP service
- web/ — static dashboard assets; no external CDN
- packaging/ — DSM SPK metadata and lifecycle scripts
- scripts/build-spk.sh — builds the installable package
- tools/hardware-audit/hba_mpi_temp_probe.py — root-owned, read-only MPI Page 7 probe invoked through ARC
- tests/ — parser, HTTP and package privilege tests
- docs/hardware-discovery/ — empirical hardware baseline and sanitized raw evidence
- .github/workflows/ — automated test and SPK artifact build

## Hardware discovery baseline

See `docs/hardware-discovery/2026-12-03-ds10-baseline.md` for the tested interfaces, captured values, limitations, and source-specific cautions. See `docs/architecture/arc-authorized-collectors.md` for the ARC authorization model, command boundary, polling behavior, and stale-data semantics.

## License

GPL-3.0.

On ds10, NCT6798 SYSTIN is a candidate board temperature. Its physical location remains unverified. The UI displays its reading and channel name; the API preserves the quality flag. Disk heat colors compare current valid SATA readings. Red marks the warmest disk, including ties.
