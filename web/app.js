/* SynoThermal topology-first dashboard.
 * Front-end only: keeps the existing read-only v0.1 API contract.
 * Hardware placement below is a host profile, not inferred from synodisk Slot ID.
 */
const $ = (id) => document.getElementById(id);

const STATUS_TEXT = {
  valid: "正常", unverified: "待验证", suspect: "可疑读数",
  unavailable: "不可用", fault: "传感器故障", read_error: "读取失败",
  no_signal: "无转速信号", read_only: "只读", invalid: "无效",
  ok: "运行正常", partial: "部分可用", pending: "等待采集",
  not_found: "未发现", error: "读取失败", stale: "数据暂时过期",
  authorization_required: "需要 ARC 授权", arc_missing: "未检测到 ARC Control"
};
const SOURCE_NAMES = {
  hwmon: "hwmon / NCT6798",
  disks: "Synology synodisk",
  nvme: "NVMe SMART · ARC spm-exec",
  hba: "LSI MPI Page 7 · ARC spm-exec"
};
const COLORS = ["#218653", "#397fc1", "#bd741c", "#7b68b4", "#c34c52", "#4c9c9b"];

/* ds10 profile: physical slot mapping from the existing Toploong 24-bay layout.
 * synodisk Slot ID is intentionally not used: the current capture reports -1.
 * Add new hosts here only after their physical slot mapping has been verified.
 */
const HOST_LAYOUTS = {
  ds10: {
    internalId: 25,
    frontBays: 24,
    defaultNvmePlacement: "m2",
    nvmePlacement: {}
  }
};

/* Fan header to physical zone mapping remains deliberately empty until verified. */
const ZONES = [
  { id: "storage", name: "Storage Cooling", label: "ZONE 1 · FRONT INTAKE", hardware: "SUNON 12038 × 3", detail: "前置进风 · HDD / Internal SSD / M.2 SSD", cls: "zone-storage", color: "#218653" },
  { id: "hba", name: "HBA Cooling", label: "ZONE 2 · HBA", hardware: "4010 × 1", detail: "阵列卡独立散热 · LSI 9207-8i", cls: "zone-hba", color: "#bd741c" },
  { id: "rear", name: "Rear Exhaust", label: "ZONE 3 · REAR EXHAUST", hardware: "8038 × 2", detail: "机箱后部排风", cls: "zone-rear", color: "#397fc1" }
];
const ZONE_FAN_CHANNELS = { storage: [], hba: [], rear: [] };

function esc(value) {
  return String(value == null ? "" : value).replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[ch]));
}
function fmt(value, digits = 1) {
  return Number.isFinite(Number(value)) ? Number(value).toFixed(digits) : "—";
}
function statusLabel(status) { return STATUS_TEXT[status] || status || "未知"; }
function statusClass(status) {
  if (status === "valid" || status === "ok") return "valid";
  if (status === "unverified" || status === "partial" || status === "stale" || status === "authorization_required") return "unverified";
  if (status === "suspect" || status === "fault" || status === "error" || status === "read_error") return "fault";
  if (status === "no_signal" || status === "unavailable" || status === "not_found" || status === "arc_missing") return "unavailable";
  return "unavailable";
}
function tag(status) {
  return '<span class="status-tag ' + esc(statusClass(status)) + '">' + esc(statusLabel(status)) + '</span>';
}
function icon(name) {
  const paths = {
    cpu: '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4m6-4v4M9 18v4m6-4v4M2 9h4m-4 6h4m12-6h4m-4 6h4"/><path d="M10 10h4v4h-4z"/>',
    memory: '<rect x="3" y="7" width="18" height="10" rx="2"/><path d="M6 4v3m4-3v3m4-3v3m4-3v3M6 17v3m4-3v3m4-3v3m4-3v3"/>',
    board: '<rect x="4" y="4" width="16" height="16" rx="2"/><path d="M8 8h4v4H8zM15 8h2M15 12h2M8 16h9M2 8h2m-2 8h2m16-8h2m-2 8h2"/>',
    server: '<rect x="4" y="3" width="16" height="8" rx="2"/><rect x="4" y="13" width="16" height="8" rx="2"/><path d="M8 7h.01M8 17h.01M12 7h5M12 17h5"/>',
    disk: '<rect x="3" y="5" width="18" height="14" rx="3"/><circle cx="8" cy="12" r="2"/><path d="M13 12h4m-4 3h4"/>',
    nvme: '<ellipse cx="12" cy="5" rx="7" ry="3"/><path d="M5 5v14c0 1.7 3.1 3 7 3s7-1.3 7-3V5M5 12c0 1.7 3.1 3 7 3s7-1.3 7-3"/>',
    fan: '<circle cx="12" cy="12" r="2.2"/><path d="M12 9.8C8.5 4 10 2 13 2c3 0 3 4 1 7.8M14.2 12c5.9-3.5 7.8-2 7.8 1 0 3-4 3-7.8 1M12 14.2c3.5 5.9 2 7.8-1 7.8-3 0-3-4-1-7.8M9.8 12C4 15.5 2 14 2 11c0-3 4-3 7.8-1"/>',
    memoryChip: '<rect x="4" y="5" width="16" height="14" rx="2"/><path d="M8 2v3m4-3v3m4-3v3M8 19v3m4-3v3m4-3v3M2 9h2m-2 4h2m16-4h2m-2 4h2"/>'
  };
  return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + (paths[name] || paths.board) + '</svg>';
}
function getProfile(host, disks) {
  const hostname = String((host || {}).hostname || "").toLowerCase();
  const layout = HOST_LAYOUTS[hostname];
  const profile = { internalDiskPaths: [], frontBayByPath: {}, nvmePlacement: {} };
  if (!layout) return profile;
  profile.nvmePlacement = layout.nvmePlacement;
  profile.defaultNvmePlacement = layout.defaultNvmePlacement;
  profile.frontBays = layout.frontBays;
  const counts = new Map();
  for (const disk of disks) counts.set(disk.id, (counts.get(disk.id) || 0) + 1);
  for (const disk of disks) {
    if (!/^[1-9][0-9]*$/.test(disk.id) || counts.get(disk.id) !== 1) continue;
    const id = Number(disk.id);
    if (id === layout.internalId) profile.internalDiskPaths.push(disk.path);
    else if (id <= layout.frontBays) profile.frontBayByPath[disk.path] = id;
  }
  return profile;
}
function tempText(sensor, digits = 1) {
  if (!sensor || sensor.value == null || sensor.status === "unavailable" || sensor.status === "read_error" || sensor.status === "fault") return "N/A";
  return fmt(sensor.value, digits) + "°C";
}
function hideBoardQualifier(sensor) {
  return sensor && sensor.device === "nct6798" && sensor.channel === "temp1" && sensor.status === "unverified";
}
function valueState(sensor) {
  if (hideBoardQualifier(sensor)) return "";
  if (!sensor || sensor.value == null) return "state-unavailable";
  if (["unverified", "suspect", "stale", "authorization_required"].includes(sensor.status)) return "state-warning";
  if (sensor.status !== "valid") return "state-unavailable";
  return "";
}
function findSensor(sensors, predicate) { return (sensors || []).find(predicate) || null; }
function componentSensors(snapshot, group) {
  return (snapshot.sensors || []).filter((sensor) => sensor.group === group);
}
function sourceStatus(snapshot, name) {
  return (snapshot.source_status || {})[name] || { status: "pending", error: null, updated_at: null };
}
function diskTemp(disk) {
  return disk && disk.temperature_c != null ? fmt(disk.temperature_c, 0) + "°C" : "N/A";
}
function getHottestDisk(disks) {
  return (disks || []).filter((disk) => disk.temperature_c != null && disk.status === "valid")
    .sort((a, b) => b.temperature_c - a.temperature_c)[0] || null;
}
function diskHeat(disk, hottest) {
  if (!disk || disk.status !== "valid" || !Number.isFinite(disk.temperature_c)) return "";
  if (hottest && disk.temperature_c === hottest.temperature_c) return "heat-peak";
  const band = Math.max(0, Math.min(5, Math.floor((disk.temperature_c - 32) / 2)));
  return "heat-" + band;
}
function setText(id, value) {
  const node = $(id);
  if (node) node.textContent = value == null ? "" : String(value);
}
function detailButton(type, id, content, className) {
  return '<button type="button" class="' + className + '" data-detail-type="' + esc(type) + '" data-detail-id="' + esc(id) + '">' + content + '</button>';
}

function renderSummary(snapshot) {
  const sensors = snapshot.sensors || [];
  const cpu = findSensor(sensors, (s) => s.group === "cpu" && /package/i.test(s.label)) || findSensor(sensors, (s) => s.group === "cpu");
  const board = findSensor(sensors, (s) => s.device === "nct6798" && s.channel === "temp1");
  const hba = findSensor(sensors, (s) => s.group === "hba" && /IOC/i.test(s.label)) || findSensor(sensors, (s) => s.group === "hba");
  const hottest = getHottestDisk(snapshot.disks || []);

  setText("summary-cpu", tempText(cpu));
  setText("summary-cpu-meta", cpu ? cpu.label + (cpu.status === "unverified" ? " · 待验证" : "") : "coretemp · 未读取");
  setText("summary-board", tempText(board));
  setText("summary-board-meta", board ? board.label : "NCT6798 · 未读取");
  setText("summary-hba", tempText(hba));
  const hbaSource = sourceStatus(snapshot, "hba");
  setText("summary-hba-meta", hba ? hba.label : ("MPI IO Unit Page 7 · " + statusLabel(hbaSource.status)));
  const profile = getProfile(snapshot.host, snapshot.disks || []);
  const bay = hottest && profile.frontBayByPath[hottest.path];
  const location = bay ? bay + " 号槽位" : hottest && (profile.internalDiskPaths.includes(hottest.path) ? "内置 SSD" : hottest.path);
  setText("summary-disk", hottest ? location + " · " + diskTemp(hottest) : "N/A");
  const summary = $("summary-disk").parentElement;
  summary.className = "summary-item " + diskHeat(hottest, hottest);
  summary.dataset.detailType = hottest ? "disk" : "component";
  summary.dataset.detailId = hottest ? hottest.path : "storage";

  [["summary-cpu", cpu], ["summary-board", board], ["summary-hba", hba]].forEach(([id, sensor]) => {
    const node = $(id);
    node.classList.remove("state-warning", "state-unavailable");
    const state = sensor ? valueState(sensor) : "state-unavailable";
    // A healthy sensor intentionally returns an empty state class. DOMTokenList
    // rejects classList.add(""), which previously aborted the whole dashboard.
    if (state) node.classList.add(state);
  });
  const diskNode = $("summary-disk");
  diskNode.classList.remove("state-warning", "state-unavailable");
  if (!hottest) diskNode.classList.add("state-unavailable");

  const host = snapshot.host || {};
  setText("host-line", [host.hostname, host.platform, host.dsm_version && ("DSM " + host.dsm_version), host.kernel].filter(Boolean).join(" · ") || "DSM 主机信息不可用");
  setText("updated-at", snapshot.updated_at ? new Date(snapshot.updated_at).toLocaleTimeString() : "等待采集");
  setText("server-status", "采集服务在线");
  $("server-status").className = "connection-status online";
}

function renderComponentNode(id, title, iconName, sensor, meta, statusText) {
  const value = sensor ? tempText(sensor) : "N/A";
  const state = sensor ? valueState(sensor) : "state-unavailable";
  const stateLine = sensor ? (sensor.status === "unverified" ? "读数待验证" : statusLabel(sensor.status)) : (statusText || "未发现可用温度");
  return detailButton("component", id,
    '<span class="node-icon">' + icon(iconName) + '</span>' +
    '<span class="node-name">' + esc(title) + '</span>' +
    '<strong class="node-value ' + state + '">' + esc(value) + '</strong>' +
    '<span class="node-meta">' + esc(meta || stateLine) + '</span>' +
    (sensor && !hideBoardQualifier(sensor) && ["unverified", "stale", "authorization_required", "arc_missing"].includes(sensor.status) ? '<span class="node-status">' + tag(sensor.status) + '</span>' : ''),
    "component-node");
}
function renderComponents(snapshot) {
  const sensors = snapshot.sensors || [];
  const cpu = findSensor(sensors, (s) => s.group === "cpu" && /package/i.test(s.label)) || findSensor(sensors, (s) => s.group === "cpu");
  const board = findSensor(sensors, (s) => s.device === "nct6798" && s.channel === "temp1");
  const hba = findSensor(sensors, (s) => s.group === "hba");
  const boardChannels = sensors.filter((s) => s.device === "nct6798" && s.group === "board").length;
  $("component-grid").innerHTML =
    renderComponentNode("cpu", "CPU", "cpu", cpu, cpu ? "coretemp · Package" : "coretemp · 未读取", "未发现 CPU 温度") +
    renderComponentNode("ram", "RAM", "memory", null, "DIMM · 温度未发现", "未发现 DIMM 温度传感器") +
    renderComponentNode("board", "Motherboard", "board", board, board ? "NCT6798 · SYSTIN" : "NCT6798 · 待读取", "主板温度不可用") +
    renderComponentNode("hba", "LSI HBA", "server", hba, hba ? "LSI SAS2308 · 9207-8i" : "9207-8i · 温度不可用", "HBA 温度不可用");
  $("component-grid").setAttribute("data-board-channel-count", String(boardChannels));
}

function renderDiskCard(disk, iconName, hottest) {
  const state = ["suspect", "stale"].includes(disk.status) ? "state-warning" : (disk.temperature_c == null ? "state-unavailable" : "");
  return detailButton("disk", disk.path,
    '<span class="device-icon">' + icon(iconName || "disk") + '</span>' +
    '<span class="device-copy"><strong>' + esc(disk.model || disk.path) + '</strong><small>' + esc(disk.path) + ' · ' + esc(disk.capacity || "容量未知") + '</small></span>' +
    '<strong class="device-temp ' + state + '">' + esc(diskTemp(disk)) + '</strong>',
    "device-card " + diskHeat(disk, hottest));
}
function renderNvmeCard(sensor) {
  return detailButton("sensor", sensor.id,
    '<span class="device-icon">' + icon("nvme") + '</span>' +
    '<span class="device-copy"><strong>' + esc(sensor.detail || sensor.device || "NVMe Device") + '</strong><small>' + esc(sensor.device || "NVMe") + ' · ' + esc(sensor.channel || "Composite") + ' · ' + esc(statusLabel(sensor.status)) + '</small></span>' +
    '<strong class="device-temp ' + valueState(sensor) + '">' + esc(tempText(sensor, 0)) + '</strong>',
    "device-card");
}
function renderBay(disk, bay, hottest) {
  if (!disk) {
    return detailButton("bay", String(bay), '<span class="bay-number">' + String(bay).padStart(2, "0") + '</span>' + icon("disk") + '<span class="bay-temp">—</span>', "bay empty");
  }
  const state = ["suspect", "stale"].includes(disk.status) ? "warning" : "occupied";
  return detailButton("disk", disk.path,
    '<span class="bay-number">' + String(bay).padStart(2, "0") + '</span>' + icon("disk") +
    '<span class="bay-temp">' + esc(diskTemp(disk)) + '</span><span class="bay-model">' + esc(disk.model || disk.path) + '</span>',
    "bay " + state + " " + diskHeat(disk, hottest));
}
function renderStorage(snapshot) {
  const disks = snapshot.disks || [];
  const sensors = snapshot.sensors || [];
  const profile = getProfile(snapshot.host, snapshot.disks || []);
  const internalPaths = new Set(profile.internalDiskPaths || []);
  const bayByPath = profile.frontBayByPath || {};
  const m2Devices = [];
  const internalNvme = [];
  const unplacedNvme = [];
  const internalDisks = disks.filter((disk) => internalPaths.has(disk.path));
  const frontDisks = disks.filter((disk) => Object.prototype.hasOwnProperty.call(bayByPath, disk.path));
  const unplacedDisks = disks.filter((disk) => !internalPaths.has(disk.path) && !Object.prototype.hasOwnProperty.call(bayByPath, disk.path));

  sensors.filter((sensor) => sensor.group === "nvme").forEach((sensor) => {
    const placement = profile.nvmePlacement[sensor.device] || profile.defaultNvmePlacement;
    if (placement === "m2") m2Devices.push(sensor);
    else if (placement === "internal") internalNvme.push(sensor);
    else unplacedNvme.push(sensor);
  });

  const hottest = getHottestDisk(disks);
  const bayMap = {};
  frontDisks.forEach((disk) => { bayMap[Number(bayByPath[disk.path])] = disk; });
  const occupiedCount = frontDisks.length;
  $("front-panel-count").textContent = occupiedCount + " / 24";
  setText("front-panel-meta", profile.frontBays
    ? "DS10 · Toploong 24-bay 物理映射"
    : "尚未配置此主机的物理盘位映射");
  $("front-bays").innerHTML = Array.from({ length: 24 }, (_, index) => renderBay(bayMap[index + 1], index + 1, hottest)).join("");

  const internalItems = internalDisks.map((disk) => renderDiskCard(disk, "disk", hottest)).concat(internalNvme.map(renderNvmeCard));
  $("internal-ssd-count").textContent = String(internalItems.length);
  $("internal-ssds").innerHTML = internalItems.length ? internalItems.join("") : '<div class="empty-device">尚未发现已配置的内置 SSD</div>';

  $("m2-ssd-count").textContent = String(m2Devices.length);
  $("m2-ssds").innerHTML = m2Devices.length ? m2Devices.map(renderNvmeCard).join("") : '<div class="empty-device">尚未发现已配置的 M.2 SSD</div>';

  const unplacedItems = unplacedDisks.map((disk) => ({ label: disk.path + " · " + disk.model, type: "disk", id: disk.path }))
    .concat(unplacedNvme.map((sensor) => ({ label: sensor.device + " · " + (sensor.detail || "NVMe"), type: "sensor", id: sensor.id })));
  const unplaced = $("unmapped-storage");
  if (unplacedItems.length) {
    unplaced.hidden = false;
    unplaced.innerHTML = '<div class="unmapped-title">未配置物理位置 · ' + unplacedItems.length + ' 个设备</div><div class="unmapped-items">' +
      unplacedItems.map((item) => detailButton(item.type, item.id, esc(item.label), "unmapped-chip")).join("") + '</div>';
  } else {
    unplaced.hidden = true;
    unplaced.innerHTML = "";
  }
}

function zoneCard(zone, detailed) {
  const channelCount = (ZONE_FAN_CHANNELS[zone.id] || []).length;
  const feedback = channelCount ? "已配置通道" : "物理通道映射待验证";
  const rpm = "—";
  const pwm = "—";
  return detailButton("zone", zone.id,
    '<div class="zone-top"><span class="zone-fan-icon">' + icon("fan") + '</span>' +
    '<span class="zone-title"><strong>' + esc(zone.name) + '</strong><small>' + esc(zone.hardware) + '</small></span>' +
    '<span class="zone-state">MONITOR</span></div>' +
    '<div class="zone-metrics"><div class="zone-metric"><span>Fan Speed</span><strong>' + rpm + ' <small>RPM</small></strong></div>' +
    '<div class="zone-metric"><span>PWM Readback</span><strong>' + pwm + '</strong></div></div>' +
    '<div class="zone-note">' + esc(zone.detail) + ' · ' + esc(feedback) + '</div>',
    "zone-card " + zone.cls + (detailed ? " zone-card-detail" : ""));
}
function renderZones() {
  $("overview-zones").innerHTML = ZONES.map((zone) => zoneCard(zone, false)).join("");
  $("cooling-detail-zones").innerHTML = ZONES.map((zone) => zoneCard(zone, true)).join("");
}

function renderSources(snapshot) {
  const sources = snapshot.source_status || {};
  $("source-status").innerHTML = Object.keys(SOURCE_NAMES).map((key) => {
    const source = sources[key] || {};
    const state = source.status || "pending";
    return '<article class="source-item"><div class="source-name">' + esc(SOURCE_NAMES[key]) + '</div>' +
      '<div class="source-state">' + tag(state) + '</div>' +
      ((source.last_success_at || source.updated_at) ? '<div class="source-error">最近成功：' + esc(new Date(source.last_success_at || source.updated_at).toLocaleTimeString()) + '</div>' : '') +
      (source.error ? '<div class="source-error">' + esc(source.error) + '</div>' : '') +
      '</article>';
  }).join("");
  const entries = Object.keys(SOURCE_NAMES).map((key) => ({ key, status: (sources[key] || {}).status || "pending" }));
  const healthy = entries.filter((item) => item.status === "ok").length;
  const warnings = entries.filter((item) => !["ok", "pending"].includes(item.status)).length;
  setText("diagnostic-source-count", entries.length + " 个数据源");
  setText("health-summary", warnings ? warnings + " 项需关注" : healthy + " / " + entries.length + " 正常");
  $("health-summary").classList.toggle("has-warning", warnings > 0);
  $("overview-source-chips").innerHTML = entries.map((item) =>
    '<span class="source-chip ' + esc(item.status) + '">' + esc(SOURCE_NAMES[item.key]) + ' · ' + esc(statusLabel(item.status)) + '</span>'
  ).join("");
}

function renderFans(fans) {
  setText("fan-count", (fans || []).length + " 个通道");
  if (!fans || !fans.length) {
    $("fan-rows").innerHTML = '<tr><td colspan="3" class="empty-cell">未发现风扇转速输入</td></tr>';
    return;
  }
  $("fan-rows").innerHTML = fans.map((fan) =>
    '<tr><td><strong>' + esc(fan.device) + '</strong> / ' + esc(fan.channel) + '</td>' +
    '<td class="value-cell">' + (fan.rpm == null ? "—" : esc(Number(fan.rpm).toLocaleString())) + ' <span class="subtle">RPM</span></td>' +
    '<td>' + tag(fan.status) + '</td></tr>'
  ).join("");
}
function renderPwms(pwms) {
  if (!pwms || !pwms.length) {
    $("pwm-rows").innerHTML = '<tr><td colspan="5" class="empty-cell">未发现 PWM 读数</td></tr>';
    return;
  }
  $("pwm-rows").innerHTML = pwms.map((pwm) =>
    '<tr><td><strong>' + esc(pwm.device) + '</strong> / ' + esc(pwm.channel) + '</td>' +
    '<td class="value-cell">' + esc(pwm.raw) + ' <span class="subtle">/ 255</span></td>' +
    '<td class="value-cell">' + (pwm.percent == null ? "—" : esc(fmt(pwm.percent, 1) + "%")) + '</td>' +
    '<td>' + esc(pwm.enable == null ? "—" : pwm.enable) + '</td><td>' + tag(pwm.status) + '</td></tr>'
  ).join("");
}
function renderDisks(disks) {
  setText("disk-count", (disks || []).length + " 块设备");
  if (!disks || !disks.length) {
    $("disk-rows").innerHTML = '<tr><td colspan="5" class="empty-cell">synodisk 尚未返回磁盘数据</td></tr>';
    return;
  }
  $("disk-rows").innerHTML = disks.map((disk) =>
    '<tr><td><strong>' + esc(disk.path) + '</strong></td><td>' + esc(disk.model) + '</td>' +
    '<td>' + esc(disk.capacity || "—") + '</td><td class="value-cell">' + esc(diskTemp(disk)) + '</td><td>' + tag(disk.status) + '</td></tr>'
  ).join("");
}

function renderSensorRows(sensors) {
  setText("sensor-count", (sensors || []).length + " 个通道");
  if (!sensors || !sensors.length) {
    $("sensor-rows").innerHTML = '<tr><td colspan="5" class="empty-cell">尚未发现温度传感器</td></tr>';
    return;
  }
  $("sensor-rows").innerHTML = sensors.map((sensor) => {
    const category = sensor.group === "cpu" ? "CPU" : sensor.group === "board" ? "Motherboard" :
      sensor.group === "hba" ? "HBA" : sensor.group === "disk" ? "Storage" :
      sensor.group === "nvme" ? "NVMe" : "Other";
    const detail = [sensor.device, sensor.channel].filter(Boolean).join(" / ");
    const value = sensor.value == null ? "N/A" : fmt(sensor.value, 1) + "°C";
    return '<tr><td>' + esc(category) + '</td><td><strong>' + esc(sensor.label) + '</strong></td>' +
      '<td class="value-cell">' + esc(value) + '</td><td>' + (hideBoardQualifier(sensor) ? '—' : tag(sensor.status)) + '</td>' +
      '<td>' + esc(sensor.source || "") + ' · ' + esc(detail) + '</td></tr>';
  }).join("");
}

function drawChart(canvas, samples, series, mode) {
  if (!canvas) return false;
  const rect = canvas.getBoundingClientRect();
  const width = Math.max(280, rect.width);
  const height = Math.max(160, rect.height);
  const ratio = window.devicePixelRatio || 1;
  canvas.width = Math.floor(width * ratio);
  canvas.height = Math.floor(height * ratio);
  const ctx = canvas.getContext("2d");
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  ctx.clearRect(0, 0, width, height);

  const left = 43, right = 12, top = 12, bottom = 28;
  const plotW = width - left - right, plotH = height - top - bottom;
  const values = [];
  series.forEach((item) => item.values.forEach((value) => { if (Number.isFinite(value)) values.push(value); }));
  if (!values.length || samples.length < 2 || !series.length) return false;

  let min = Math.min.apply(null, values), max = Math.max.apply(null, values);
  if (mode === "temp") { min = Math.floor((min - 2) / 5) * 5; max = Math.ceil((max + 2) / 5) * 5; }
  else { min = Math.max(0, Math.floor((min - 200) / 500) * 500); max = Math.ceil((max + 200) / 500) * 500; }
  if (max <= min) max = min + (mode === "temp" ? 5 : 100);
  ctx.font = "10px system-ui";
  ctx.fillStyle = "#8b9790";
  ctx.strokeStyle = "#edf1ed";
  ctx.lineWidth = 1;
  for (let i = 0; i <= 4; i++) {
    const y = top + (plotH * i / 4);
    const val = max - ((max - min) * i / 4);
    ctx.beginPath(); ctx.moveTo(left, y); ctx.lineTo(width - right, y); ctx.stroke();
    ctx.fillText(String(Math.round(val)), 3, y + 3);
  }
  const first = samples[0].timestamp, last = samples[samples.length - 1].timestamp;
  for (let i = 0; i <= 4; i++) {
    const x = left + plotW * i / 4;
    const timestamp = first + ((last - first) * i / 4);
    ctx.fillStyle = "#8b9790";
    ctx.fillText(new Date(timestamp * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }), x - 18, height - 7);
  }
  series.forEach((item) => {
    ctx.beginPath(); ctx.strokeStyle = item.color; ctx.lineWidth = 2;
    ctx.lineJoin = "round"; ctx.lineCap = "round";
    let started = false;
    item.values.forEach((value, index) => {
      if (!Number.isFinite(value)) { started = false; return; }
      const x = left + (plotW * index / Math.max(1, samples.length - 1));
      const y = top + ((max - value) / (max - min)) * plotH;
      if (!started) { ctx.moveTo(x, y); started = true; } else ctx.lineTo(x, y);
    });
    ctx.stroke();
  });
  return true;
}
let lastSnapshot = null;
let lastSamples = [];
function renderCharts(snapshot, samples) {
  renderDetailChart();
  const sensors = snapshot.sensors || [];
  const preferred = [
    findSensor(sensors, (s) => s.group === "cpu" && /package/i.test(s.label)),
    findSensor(sensors, (s) => s.device === "nct6798" && s.channel === "temp1"),
    findSensor(sensors, (s) => s.group === "hba"),
    findSensor(sensors, (s) => s.group === "nvme")
  ].filter((sensor) => sensor && ["valid", "unverified"].includes(sensor.status));
  const tempSeries = preferred.map((sensor, index) => ({
    id: sensor.id, label: sensor.label, color: COLORS[index % COLORS.length],
    values: samples.map((sample) => sample.values ? sample.values[sensor.id] : null)
  }));
  const hasTemp = drawChart($("temp-chart"), samples, tempSeries, "temp");
  $("temp-chart-empty").style.display = hasTemp ? "none" : "grid";
  $("temp-legend").innerHTML = tempSeries.map((item) =>
    '<span class="legend-item"><span class="legend-dot" style="background:' + item.color + '"></span>' + esc(item.label) + '</span>'
  ).join("");

  const validFans = (snapshot.fans || []).filter((fan) => fan.status === "valid");
  const fanSeries = validFans.map((fan, index) => ({
    id: fan.id, label: fan.device + " " + fan.channel, color: COLORS[index % COLORS.length],
    values: samples.map((sample) => sample.fans ? sample.fans[fan.id] : null)
  }));
  const hasFans = drawChart($("fan-chart"), samples, fanSeries, "rpm");
  $("fan-chart-empty").style.display = hasFans ? "none" : "grid";
  $("fan-legend").innerHTML = fanSeries.map((item) =>
    '<span class="legend-item"><span class="legend-dot" style="background:' + item.color + '"></span>' + esc(item.label) + '</span>'
  ).join("");
}

function detailField(label, value) {
  return '<div class="detail-field"><span>' + esc(label) + '</span><strong>' + esc(value == null || value === "" ? "—" : value) + '</strong></div>';
}
function detailSection(title, content) {
  return '<section class="detail-section"><h3>' + esc(title) + '</h3>' + content + '</section>';
}
function detailRows(items) {
  return '<div class="detail-list">' + items.map((item) =>
    '<div class="detail-row"><span>' + esc(item[0]) + '</span><strong>' + esc(item[1] == null || item[1] === "" ? "—" : item[1]) + '</strong></div>'
  ).join("") + '</div>';
}
function sensorDetail(sensor) {
  return detailSection("Sensor reading", '<div class="detail-grid">' +
    detailField("当前读数", sensor.value == null ? "N/A" : fmt(sensor.value, 1) + " °C") +
    (hideBoardQualifier(sensor) ? "" : detailField("质量状态", statusLabel(sensor.status))) +
    detailField("传感器来源", sensor.source) +
    detailField("硬件类别", sensor.group) +
    detailField("设备", sensor.device) +
    detailField("通道", sensor.channel) +
    detailField("原始值", sensor.raw_value == null ? "—" : sensor.raw_value) +
    detailField("设备路径", sensor.device_path || sensor.detail || "—") +
    detailField("最近成功", sensor.last_success_at ? new Date(sensor.last_success_at).toLocaleString() : "尚无成功采样") +
    detailField("最近错误", sensor.last_error || sensor.error || "—") + '</div>');
}
function openDetails(type, id) {
  if (!lastSnapshot) return;
  const snapshot = lastSnapshot;
  const sensors = snapshot.sensors || [];
  const disks = snapshot.disks || [];
  const fans = snapshot.fans || [];
  const pwms = snapshot.pwms || [];
  const profile = getProfile(snapshot.host, snapshot.disks || []);
  let trend = null;
  let title = "设备详情", subtitle = "", body = "";

  if (type === "component") {
    if (id === "cpu") {
      const items = sensors.filter((sensor) => sensor.group === "cpu");
      trend = items.find((sensor) => /package/i.test(sensor.label)) || items[0];
      title = "CPU"; subtitle = "coretemp / PECI · 处理器温度遥测";
      body = detailSection("CPU sensors", items.length ? items.map((sensor) => '<div class="detail-row"><span>' + esc(sensor.label) + '</span><strong>' + esc(tempText(sensor)) + ' · ' + esc(statusLabel(sensor.status)) + '</strong></div>').join("") : '<div class="detail-callout">当前没有可用的 CPU 温度传感器。</div>');
    } else if (id === "ram") {
      title = "RAM"; subtitle = "内存模块信息";
      body = detailSection("DIMM temperature", '<div class="detail-callout warning">当前硬件发现记录未找到可读取的 DIMM 温度通道。内存仍作为硬件组件显示，但不会虚构温度读数。</div>') +
        detailSection("Discovery", detailRows([["采集状态", "未发现温度传感器"], ["当前版本", "只读监控"], ["后续", "如发现有效 TSOD / SPD 温度路径再接入"]]));
    } else if (id === "board") {
      const items = sensors.filter((sensor) => sensor.device === "nct6798" && sensor.group === "board");
      trend = items.find((sensor) => sensor.channel === "temp1");
      title = "Motherboard"; subtitle = "NCT6798 Super I/O · 主板传感器";
      body = detailSection("Board sensors", items.length ? items.map((sensor) => '<div class="detail-row"><span>' + esc(sensor.label + " · " + sensor.channel) + '</span><strong>' + esc(tempText(sensor)) + (hideBoardQualifier(sensor) ? '' : ' · ' + esc(statusLabel(sensor.status))) + '</strong></div>').join("") : '<div class="detail-callout">NCT6798 传感器尚未读取。</div>') +
        detailSection("PCH", '<div class="detail-callout warning">PCH 是主板芯片组（传统称南桥）。当前 PCH_CHIP_* / PCH_CPU_* 通道读数为 0 或不可用，尚不能作为真实温度使用。</div>');
    } else if (id === "hba") {
      const items = sensors.filter((sensor) => sensor.group === "hba");
      const source = sourceStatus(snapshot, "hba");
      trend = items[0];
      title = "LSI HBA"; subtitle = "LSI SAS2308 · 9207-8i";
      body = detailSection("Controller", '<div class="detail-grid">' + detailField("型号", "LSI 9207-8i") + detailField("芯片", "SAS2308") + detailField("PCI ID", "1000:0087") + detailField("采集方式", "MPI IO Unit Page 7") + '</div>') +
        detailSection("Temperature", items.length ? items.map((sensor) => '<div class="detail-row"><span>' + esc(sensor.label) + '</span><strong>' + esc(tempText(sensor)) + ' · ' + esc(statusLabel(sensor.status)) + ' · 最近成功 ' + esc(sensor.last_success_at ? new Date(sensor.last_success_at).toLocaleTimeString() : "无") + '</strong></div>').join("") : '<div class="detail-callout warning">当前服务未取得 HBA 温度。' + esc(source.error || "采集数据不可用") + '</div>') +
        (source.error ? '<div class="detail-callout warning">' + esc(source.error) + '</div>' : '');
    } else if (id === "storage") {
      const hottest = getHottestDisk(disks);
      title = "Storage"; subtitle = "所有已发现存储设备";
      body = detailSection("Summary", detailRows([["设备数量", disks.length], ["最高温度设备", hottest ? hottest.path + " · " + hottest.model : "暂无有效读数"], ["最高温度", hottest ? diskTemp(hottest) : "N/A"]]));
    }
  } else if (type === "disk") {
    const disk = disks.find((item) => item.path === id);
    if (!disk) return;
    trend = sensors.find((sensor) => sensor.id === "disk:" + disk.path);
    title = disk.model || disk.path; subtitle = disk.path;
    const placement = profile.internalDiskPaths.includes(disk.path) ? "Internal SSD" :
      (profile.frontBayByPath[disk.path] ? "Front Bay " + profile.frontBayByPath[disk.path] : "物理位置待配置");
    body = detailSection("Storage device", '<div class="detail-grid">' +
      detailField("设备路径", disk.path) + detailField("物理位置", placement) +
      detailField("型号", disk.model) + detailField("容量", disk.capacity) +
      detailField("温度", diskTemp(disk)) + detailField("状态", statusLabel(disk.status)) +
      detailField("最近成功", disk.last_success_at ? new Date(disk.last_success_at).toLocaleString() : "尚无成功采样") +
      detailField("最近错误", disk.last_error || "—") +
      detailField("synodisk Slot ID", disk.slot_id) + '</div>') +
      '<div class="detail-callout">ds10 物理位置取自 synodisk Disk ID。</div>';
  } else if (type === "sensor") {
    const sensor = sensors.find((item) => item.id === id);
    if (!sensor) return;
    title = sensor.detail || sensor.label; subtitle = sensor.device + " · " + sensor.channel;
    trend = sensor;
    body = sensorDetail(sensor);
  } else if (type === "bay") {
    const bay = Number(id);
    const path = Object.keys(profile.frontBayByPath).find((devicePath) => Number(profile.frontBayByPath[devicePath]) === bay);
    const disk = path ? disks.find((item) => item.path === path) : null;
    title = "Front Bay " + String(bay).padStart(2, "0"); subtitle = "24-bay front panel";
    body = disk ? detailSection("Drive", detailRows([["设备", disk.path], ["型号", disk.model], ["容量", disk.capacity], ["温度", diskTemp(disk)]])) :
      '<div class="detail-callout">当前盘位没有匹配到已采集设备。空位与未配置映射都会保留为独立状态。</div>';
  } else if (type === "zone") {
    const zone = ZONES.find((item) => item.id === id);
    if (!zone) return;
    title = zone.name; subtitle = zone.label;
    const configured = ZONE_FAN_CHANNELS[zone.id] || [];
    body = detailSection("Cooling zone", '<div class="detail-grid">' +
      detailField("风扇配置", zone.hardware) + detailField("散热职责", zone.detail) +
      detailField("已验证转速通道", configured.length ? configured.join(", ") : "尚未映射") +
      detailField("控制能力", "当前版本只读") + '</div>') +
      detailSection("Available tach channels", fans.length ? fans.map((fan) => '<div class="detail-row"><span>' + esc(fan.device + " / " + fan.channel) + '</span><strong>' + esc(fan.rpm == null ? "N/A" : Number(fan.rpm).toLocaleString() + " RPM") + ' · ' + esc(statusLabel(fan.status)) + '</strong></div>').join("") : '<div class="detail-callout">尚未发现风扇转速通道。</div>') +
      detailSection("PWM readback", pwms.length ? pwms.map((pwm) => '<div class="detail-row"><span>' + esc(pwm.device + " / " + pwm.channel) + '</span><strong>' + esc(pwm.raw + "/255 · " + (pwm.percent == null ? "—" : fmt(pwm.percent, 1) + "%")) + '</strong></div>').join("") : '<div class="detail-callout">尚未发现 PWM 读数。</div>') +
      '<div class="detail-callout warning">物理风扇与 NCT6798 通道的对应关系尚未完成验证，因此不会把任意 RPM / PWM 读数错误归属到此分区。</div>';
  }
  if (trend) {
    body += detailSection("最近 15 分钟 · " + trend.label + " (°C)",
      '<div class="chart-wrap detail-chart"><canvas id="detail-chart" data-sensor="' + esc(trend.id) + '" aria-label="最近温度趋势"></canvas><span id="detail-empty" class="chart-empty">等待有效采样</span></div>');
  }
  setText("drawer-title", title);
  setText("drawer-subtitle", subtitle);
  $("drawer-content").innerHTML = body || '<div class="detail-callout">暂无更多详情。</div>';
  $("drawer-backdrop").hidden = false;
  document.body.classList.add("drawer-open");
  renderDetailChart();
  $("drawer-close").focus();
}
function renderDetailChart() {
  const canvas = $("detail-chart");
  if (!canvas || $("drawer-backdrop").hidden) return;
  const values = lastSamples.map((sample) => sample.values && sample.values[canvas.dataset.sensor]);
  const drawn = drawChart(canvas, lastSamples, [{ color: COLORS[0], values }], "temp");
  $("detail-empty").style.display = drawn ? "none" : "grid";
}
function closeDetails() {
  $("drawer-backdrop").hidden = true;
  document.body.classList.remove("drawer-open");
}

function setPage(page) {
  document.querySelectorAll(".page").forEach((section) => {
    const active = section.id === "page-" + page;
    section.hidden = !active;
    section.classList.toggle("active", active);
  });
  document.querySelectorAll(".nav-button").forEach((button) => {
    const active = button.dataset.page === page;
    button.classList.toggle("active", active);
    button.setAttribute("aria-current", active ? "page" : "false");
  });
  if (lastSnapshot) requestAnimationFrame(() => renderCharts(lastSnapshot, lastSamples));
}
function renderSnapshot(snapshot) {
  lastSnapshot = snapshot;
  const host = snapshot.host || {};
  renderSummary(snapshot);
  renderComponents(snapshot);
  renderStorage(snapshot);
  renderZones();
  renderSources(snapshot);
  renderFans(snapshot.fans || []);
  renderPwms(snapshot.pwms || []);
  renderDisks(snapshot.disks || []);
  renderSensorRows(snapshot.sensors || []);
}
let dsmToken;
async function getDashboard() {
  const options = { cache: "no-store", mode: "same-origin", redirect: "error" };
  if (!window.location.pathname.startsWith("/webman/3rdparty/SynoThermal/")) {
    return fetch("/api/v1/dashboard", options);
  }
  if (dsmToken === undefined) {
    try {
      const session = await fetch("/webman/login.cgi", options);
      dsmToken = (await session.json()).SynoToken || "";
    } catch (_) {
      dsmToken = "";
    }
  }
  if (dsmToken) options.headers = { "X-SYNO-TOKEN": dsmToken };
  const response = await fetch("dashboard.cgi", options);
  if (response.status === 403) dsmToken = undefined;
  return response;
}

async function refresh() {
  const button = $("refresh");
  button.disabled = true;
  try {
    const response = await getDashboard();
    if (!response.ok) throw new Error("HTTP " + response.status);
    const { snapshot, samples } = await response.json();
    lastSamples = samples || [];
    try {
      renderSnapshot(snapshot);
      renderCharts(snapshot, lastSamples);
    } catch (renderError) {
      console.error("SynoThermal dashboard render failed:", renderError);
      setText("server-status", "页面渲染异常");
      $("server-status").className = "connection-status offline";
      setText("updated-at", "API 数据已返回，请检查前端错误");
    }
  } catch (error) {
    console.error("SynoThermal API request failed:", error);
    setText("server-status", "连接失败");
    $("server-status").className = "connection-status offline";
    setText("updated-at", error.message === "HTTP 403" ? "请使用 DSM 管理员账号重新登录" : "无法读取数据 · " + error.message);
  } finally {
    button.disabled = false;
  }
}

document.addEventListener("click", (event) => {
  const pageButton = event.target.closest("[data-page]");
  if (pageButton) { setPage(pageButton.dataset.page); return; }
  const goButton = event.target.closest("[data-go-page]");
  if (goButton) { setPage(goButton.dataset.goPage); return; }
  const detail = event.target.closest("[data-detail-type]");
  if (detail) { openDetails(detail.dataset.detailType, detail.dataset.detailId); return; }
});
$("refresh").addEventListener("click", refresh);
$("drawer-close").addEventListener("click", closeDetails);
$("drawer-backdrop").addEventListener("click", (event) => {
  if (event.target === $("drawer-backdrop")) closeDetails();
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !$("drawer-backdrop").hidden) closeDetails();
});
window.addEventListener("resize", () => {
  if (lastSnapshot) renderCharts(lastSnapshot, lastSamples);
});
refresh();
window.setInterval(refresh, 5000);
