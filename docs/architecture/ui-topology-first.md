# SynoThermal — Topology-first UI

**Status:** Front-end implementation baseline  
**Scope:** UI-only refactor for v0.1 read-only monitor  
**Branch:** `ui/topology-first`

## Design principles

1. The primary overview represents the physical server, not a flat sensor inventory.
2. Summary metrics are compact shortcuts to the same underlying hardware details; they are not duplicate data sources.
3. Hardware components, storage placement and cooling zones are separate semantic groups.
4. Storage groups are extensible: Front Panel, Internal SSD and M.2 SSD.
5. U.2 NVMe devices belong to Internal SSD when the host layout profile explicitly places them there; NVMe protocol alone does not imply M.2 form factor.
6. Hardware without a readable temperature remains visible and reports N/A / unavailable rather than disappearing or showing a fabricated zero.
7. Sensor quality and collector errors remain visible in Sensors / Diagnostics, not as dense raw tables on the overview.

## Page structure

- **Overview:** compact system summary, system components, storage layout, cooling zones and collector health chips.
- **Cooling:** physical cooling zones, fan tachometer history and PWM readback. No control or PWM write.
- **Sensors:** temperature history and normalized sensor inventory.
- **Diagnostics:** collector health, raw fan channels and disk inventory.

## Host layout profile

The front-bay map is host-specific. The ds10 profile in `web/app.js` uses the live synodisk Disk ID for the Toploong front bays (1–24) and internal SSD (25). The UI deliberately does not use `synodisk --enum` Slot ID because the current ds10 baseline reports `-1` for all devices.

The ds10 profile currently classifies:

- `/dev/sata1` as an internal SATA SSD.
- Known `/dev/sataN` paths as front-panel bays.
- `nvme0` as the installed M.2 Optane device.

For a future U.2 NVMe device, add its controller name to the profile's `nvmePlacement` map with value `internal`. Do not infer U.2 vs M.2 from the NVMe device name or protocol.

Unknown devices remain in an explicit “unmapped storage” group until their physical placement is configured.

## Data contract

The UI consumes the existing endpoints only:

- `GET /api/v1/snapshot`
- `GET /api/v1/history?minutes=15`

No Python collector, API schema, service identity, DSM permission, lifecycle script, port configuration or SPK build behavior is changed in this UI branch.

## Data integrity rules

- Missing values render as N/A, never as 0.
- Unverified readings retain an explicit warning state.
- Invalid / unavailable PCH channels are shown only in motherboard details.
- Fan tachometer and PWM channels are not assigned to physical cooling zones until that mapping is validated.
- A fan channel with no tach signal is not represented as proof that a physical fan is stopped.
- PWM values are readback only. No write control is present.

## Validation

The existing SPK build script already packages all files under `web/`. The existing backend and API tests remain unchanged. Validate the UI by building the SPK, installing it over the existing v0.1 package, checking all four pages and drawer interactions, and confirming that API collection behavior is unchanged.
