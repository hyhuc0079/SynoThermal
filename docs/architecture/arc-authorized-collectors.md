# ARC-authorized hardware collectors

## Runtime model

SynoThermal remains a normal DSM package. Its default package privilege configuration stays at
`run-as: package`, and `server.py`, the supervisor and `start-stop-status` run as the `synothermal`
package user. Only the `postinst`, `postupgrade` and `postuninst` control hooks are explicitly
configured as root for installation, integrity verification and cleanup of the static probe.
There is no resident root daemon, sudoers rule, or privileged collector service. The DSM
`postinst` / `postupgrade` lifecycle hooks install one SHA-256-verified, read-only HBA probe
as a root-owned file outside the replaceable package target. A small supervisor runs as the
package user and restarts the HTTP service after an unexpected exit.

On the validated ds10 setup (DSM 7.4.1-90080-2 and ARC Control 5.0.47-0), an administrator
enables the SynoThermal grant in **Arc Control → Apps & Permissions**. ARC records the
package identity and UID in its own permissions file; the UID is assigned by DSM and must
never be hard-coded by SynoThermal.

The package uses the fixed ARC entry point:

```text
/var/packages/arc-control/target/app/bin/spm-exec
```

The application invokes it directly with an argument array (never through a shell):

- NVMe: the root-owned system `nvme` executable, `smart-log`, and one enumerated
  controller device such as `/dev/nvme0`.
- HBA: the root-owned `/bin/python3` interpreter, isolated mode `-I`, and the
  root-owned runtime probe at
  `/var/packages/SynoThermal/privileged/hba_mpi_temp_probe.py`.

Before invoking the grant, SynoThermal verifies that the executable, probe and every parent
directory are root-owned and not group/world writable. The source probe is shipped in the
package payload; the root lifecycle hooks copy it to the separate `privileged` directory
only after verifying its SHA-256 against the digest embedded in the SPK lifecycle scripts.
The probe is not executed from the package-user-owned `target` tree or downloaded to `/tmp`.
It only reads MPI IO Unit Page 7 and does not issue page writes, resets, or firmware operations.

## Sensor sources and cadence

| Source | Method | Interval | Scope |
| --- | --- | ---: | --- |
| CPU / motherboard | Direct `/sys/class/hwmon` reads | 2 s | `coretemp`, `nct6798` and other discovered hwmon chips |
| SATA disks | `/usr/syno/bin/synodisk --enum` | 60 s | Internal SATA SSD and front-panel SATA/SAS disks |
| NVMe | ARC `spm-exec` + `nvme smart-log` | 15 s | Each enumerated `/dev/nvmeN` controller independently |
| LSI HBA | ARC `spm-exec` + packaged MPI Page 7 probe | 15 s | Validated ds10 `host4` / `/dev/mpt2ctl` only |

For NVMe, only the exact composite `temperature` field is used. Auxiliary
`Temperature Sensor 1..8` values are not substituted. Zero, negative sentinel values
(such as DSM's previously observed `-1.00 C`), and out-of-range values are rejected.
Multiple controllers are polled independently so one failed device does not suppress
another device's reading.

The HBA probe is intentionally limited to the already validated ds10 topology:
`/sys/class/scsi_host/host4` using `mpt2sas`, and `/dev/mpt2ctl`. Do not generalize
this mapping to another host or HBA without a separate hardware validation.

## Failure and freshness semantics

Every temperature sensor and disk record carries `last_success_at`. Each source also
exposes `last_success_at`, `last_attempt_at`, `status`, and an error message.

- A successful device query refreshes its value and `last_success_at`.
- If a query fails after a previous successful reading, the last value is retained and
  marked `stale`; the previous successful timestamp is preserved.
- If there has never been a successful reading, the device reports its specific failure
  state, including `authorization_required` or `arc_missing` where identifiable.
- A disappeared device remains visible as stale rather than silently disappearing.
- NVMe and HBA pollers run independently from hwmon and synodisk. A timeout or missing
  ARC grant cannot stop CPU, motherboard, fan, PWM, or SATA disk sampling.

The web dashboard continues to use the existing read-only snapshot and history APIs.
No PWM write path, fan-control strategy, or root-owned background service is introduced.
