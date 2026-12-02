# SynoThermal

群晖设备温度监控及风扇联动控制工具。  
DSM hardware monitoring and intelligent PWM fan control for Synology systems.

## Project status

**Current stage: hardware discovery and prototype definition.**

This repository is collecting verified hardware interfaces and read-only probes before the first production collector, policy engine, dashboard, daemon or SPK package is implemented. The current commit does not implement automatic fan control.

## Hardware discovery baseline

The first empirical baseline was collected on 2026-12-03 from a DSM 7.4.1-90080 test host.

- CPU temperature via coretemp
- Mainboard / Super I/O sensors via NCT6798 hwmon
- Fan RPM and PWM readback via NCT6798 hwmon
- 14 SATA HDD/SSD temperatures via synodisk --enum
- Intel Optane NVMe composite temperature via nvme smart-log
- LSI SAS2308 HBA IOC temperature via MPI IO Unit Page 7
- LSI 2U24 SES enclosure discovery and diagnostic-page reads
- DIMM temperature path not discovered in the current DSM session

See the [ds10 hardware discovery baseline](docs/hardware-discovery/2026-12-03-ds10-baseline.md) for commands, outputs, limitations and prototype implications.

## Tools

Read-only discovery and validation scripts are in [tools/hardware-audit](tools/hardware-audit/):

- synothermal_sensor_audit.sh — broad DSM hardware / storage / hwmon inventory
- hba_mpi_temp_probe.py — tested LSI MPI IO Unit Page 7 temperature probe for the current ds10 host
- ses_capture.sh — read-only SES diagnostic-page capture for SCSI enclosure-services devices
- dimm_i2c_inventory.sh — read-only DIMM DMI, I2C client, hwmon and USB inventory

## Safety

The discovery scripts do not write PWM values, load kernel modules, run SMART self-tests, scan SMBus addresses, or change device configuration. The HBA probe performs MPI configuration-page header/read-current operations only. The SES probe uses RECEIVE DIAGNOSTIC RESULTS.

**Do not treat sensor visibility as proof of physical validity or control capability.** PWM write testing, physical fan mapping, SES element decoding and abnormal-sensor behavior require separate validation.

## License

GPL-3.0.