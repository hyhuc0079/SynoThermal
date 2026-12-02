const $ = (id) => document.getElementById(id);
const COLORS = ["#51d4e8", "#a78bfa", "#f6bd60", "#5dd6a2", "#f17c86", "#7da6ff"];
const STATUS_TEXT = {
  valid: "正常",
  unverified: "待验证",
  suspect: "可疑读数",
  unavailable: "不可用",
  fault: "传感器故障",
  read_error: "读取失败",
  no_signal: "无转速信号",
  read_only: "只读",
  invalid: "无效"
};

function esc(value) {
  return String(value == null ? "" : value).replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[ch]));
}
function fmt(value, digits = 1) {
  return Number.isFinite(Number(value)) ? Number(value).toFixed(digits) : "—";
}
function tag(status) {
  const label = STATUS_TEXT[status] || status || "未知";
  return '<span class="status-tag ' + esc(status || "") + '">' + esc(label) + '</span>';
}
function findSensor(sensors, predicate) {
  return sensors.find(predicate);
}
function setKpi(valueId, subId, sensor, fallback) {
  if (!sensor || sensor.value == null) {
    $(valueId).innerHTML = '—<small>°C</small>';
    $(subId).textContent = fallback;
    return;
  }
  $(valueId).innerHTML = esc(fmt(sensor.value, 1)) + '<small>°C</small>';
  $(subId).textContent = sensor.label + (sensor.status === "unverified" ? " · 待验证" : "");
}
function renderSensors(sensors) {
  const visible = sensors.filter((item) => item.group !== "disk");
  $("sensor-count").textContent = visible.length + " 个通道";
  if (!visible.length) {
    $("sensor-grid").innerHTML = '<div class="empty-state">尚未发现可用温度传感器</div>';
    return;
  }
  $("sensor-grid").innerHTML = visible.map((item) => {
    const value = item.value == null ? "—" : fmt(item.value, 1);
    const detail = [item.device, item.channel, item.detail].filter(Boolean).join(" · ");
    return '<article class="sensor-card">' +
      '<div class="sensor-top"><span class="sensor-label" title="' + esc(item.label) + '">' + esc(item.label) + '</span>' + tag(item.status) + '</div>' +
      '<div class="sensor-value">' + value + '<small>°C</small></div>' +
      '<div class="sensor-detail">' + esc(detail) + '</div></article>';
  }).join("");
}
function renderFans(fans) {
  $("fan-count").textContent = fans.length + " 个通道";
  if (!fans.length) {
    $("fan-rows").innerHTML = '<tr><td colspan="3" class="empty-cell">未发现风扇转速输入</td></tr>';
    return;
  }
  $("fan-rows").innerHTML = fans.map((fan) =>
    '<tr><td><strong>' + esc(fan.device) + '</strong> / ' + esc(fan.channel) + '</td>' +
    '<td class="value-cell">' + (fan.rpm == null ? "—" : esc(fan.rpm.toLocaleString())) + ' <span class="subtle">RPM</span></td>' +
    '<td>' + tag(fan.status) + '</td></tr>'
  ).join("");
}
function renderPwms(pwms) {
  if (!pwms.length) {
    $("pwm-rows").innerHTML = '<tr><td colspan="4" class="empty-cell">未发现 PWM 读数</td></tr>';
    return;
  }
  $("pwm-rows").innerHTML = pwms.map((pwm) =>
    '<tr><td><strong>' + esc(pwm.device) + '</strong> / ' + esc(pwm.channel) + '</td>' +
    '<td class="value-cell">' + esc(pwm.raw) + ' <span class="subtle">/ 255</span></td>' +
    '<td class="value-cell">' + (pwm.percent == null ? "—" : esc(fmt(pwm.percent, 1) + "%")) + '</td>' +
    '<td>' + esc(pwm.enable == null ? "—" : pwm.enable) + '</td></tr>'
  ).join("");
}
function renderDisks(disks) {
  $("disk-count").textContent = disks.length + " 块设备";
  if (!disks.length) {
    $("disk-rows").innerHTML = '<tr><td colspan="5" class="empty-cell">synodisk 尚未返回磁盘数据</td></tr>';
    return;
  }
  $("disk-rows").innerHTML = disks.map((disk) =>
    '<tr><td><strong>' + esc(disk.path) + '</strong></td>' +
    '<td>' + esc(disk.model) + '</td>' +
    '<td>' + esc(disk.capacity || "—") + '</td>' +
    '<td class="value-cell">' + (disk.temperature_c == null ? "—" : esc(fmt(disk.temperature_c, 0) + " °C")) + '</td>' +
    '<td>' + tag(disk.status) + '</td></tr>'
  ).join("");
}
function renderSources(sources) {
  const names = { hwmon: "hwmon / NCT6798", disks: "Synology synodisk", nvme: "NVMe SMART", hba: "LSI MPI Page 7" };
  const stateText = { ok: "运行正常", partial: "部分可用", pending: "等待采集", not_found: "未发现", error: "读取失败", stale: "数据暂时过期" };
  $("source-status").innerHTML = Object.keys(names).map((key) => {
    const source = sources[key] || {};
    const state = source.status || "pending";
    return '<div class="source-item"><div class="source-name">' + names[key] + '</div>' +
      '<div class="source-state">' + esc(stateText[state] || state) + '</div>' +
      (source.error ? '<div class="source-error">' + esc(source.error) + '</div>' : '') +
      '</div>';
  }).join("");
}
function renderSnapshot(snapshot) {
  const sensors = snapshot.sensors || [];
  const cpu = findSensor(sensors, (s) => s.group === "cpu" && /package/i.test(s.label));
  const board = findSensor(sensors, (s) => s.device === "nct6798" && s.channel === "temp1");
  const hba = findSensor(sensors, (s) => s.group === "hba" && /IOC/i.test(s.label));
  const diskTemps = (snapshot.disks || []).filter((d) => d.temperature_c != null);
  const hottest = diskTemps.sort((a, b) => b.temperature_c - a.temperature_c)[0];

  setKpi("kpi-cpu", "kpi-cpu-sub", cpu, "coretemp");
  setKpi("kpi-board", "kpi-board-sub", board, "NCT6798 · SYSTIN");
  setKpi("kpi-hba", "kpi-hba-sub", hba, "MPI IO Unit Page 7");
  if (hottest) {
    $("kpi-disk").innerHTML = esc(fmt(hottest.temperature_c, 0)) + '<small>°C</small>';
    $("kpi-disk-sub").textContent = hottest.path + " · " + hottest.model;
  } else {
    $("kpi-disk").innerHTML = '—<small>°C</small>';
    $("kpi-disk-sub").textContent = "SATA / Synology";
  }

  const host = snapshot.host || {};
  $("host-line").textContent = [host.hostname, host.platform, host.dsm_version && ("DSM " + host.dsm_version), host.kernel].filter(Boolean).join(" · ");
  $("updated-at").textContent = snapshot.updated_at ? new Date(snapshot.updated_at).toLocaleTimeString() : "等待采集";
  $("server-status").textContent = "采集服务在线";
  $("server-status").className = "connection-status online";

  renderSensors(sensors);
  renderFans(snapshot.fans || []);
  renderPwms(snapshot.pwms || []);
  renderDisks(snapshot.disks || []);
  renderSources(snapshot.source_status || {});
}
function drawChart(canvas, samples, series, mode) {
  const rect = canvas.getBoundingClientRect();
  const width = Math.max(320, rect.width);
  const height = Math.max(170, rect.height);
  const ratio = window.devicePixelRatio || 1;
  canvas.width = Math.floor(width * ratio);
  canvas.height = Math.floor(height * ratio);
  const ctx = canvas.getContext("2d");
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  ctx.clearRect(0, 0, width, height);

  const left = 42, right = 12, top = 12, bottom = 27;
  const plotW = width - left - right, plotH = height - top - bottom;
  const values = [];
  series.forEach((item) => item.values.forEach((v) => { if (Number.isFinite(v)) values.push(v); }));
  if (!values.length || samples.length < 2 || !series.length) return false;

  let min = Math.min(...values), max = Math.max(...values);
  if (mode === "temp") { min = Math.floor((min - 2) / 5) * 5; max = Math.ceil((max + 2) / 5) * 5; }
  else { min = Math.max(0, Math.floor((min - 200) / 500) * 500); max = Math.ceil((max + 200) / 500) * 500; }
  if (max <= min) max = min + 5;
  ctx.font = "10px system-ui";
  ctx.fillStyle = "#71829d";
  ctx.strokeStyle = "rgba(148,163,184,.12)";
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
    const t = first + ((last - first) * i / 4);
    ctx.fillText(new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" }), x - 20, height - 7);
  }

  series.forEach((item) => {
    ctx.beginPath();
    ctx.strokeStyle = item.color;
    ctx.lineWidth = 2;
    ctx.lineJoin = "round";
    ctx.lineCap = "round";
    let started = false;
    item.values.forEach((value, index) => {
      if (!Number.isFinite(value)) { started = false; return; }
      const x = left + (plotW * index / Math.max(1, samples.length - 1));
      const y = top + ((max - value) / (max - min)) * plotH;
      if (!started) { ctx.moveTo(x, y); started = true; }
      else ctx.lineTo(x, y);
    });
    ctx.stroke();
  });
  return true;
}
function renderCharts(snapshot, samples) {
  const sensors = snapshot.sensors || [];
  const preferred = [
    sensors.find((s) => s.group === "cpu" && /package/i.test(s.label)),
    sensors.find((s) => s.device === "nct6798" && s.channel === "temp1"),
    sensors.find((s) => s.group === "hba" && /IOC/i.test(s.label)),
    sensors.find((s) => s.group === "nvme")
  ].filter(Boolean);
  const tempSeries = preferred.map((sensor, index) => ({
    id: sensor.id,
    label: sensor.label,
    color: COLORS[index % COLORS.length],
    values: samples.map((sample) => sample.values ? sample.values[sensor.id] : null)
  }));
  const hasTemp = drawChart($("temp-chart"), samples, tempSeries, "temp");
  $("temp-chart-empty").style.display = hasTemp ? "none" : "grid";
  $("temp-legend").innerHTML = tempSeries.map((item) =>
    '<span class="legend-item"><span class="legend-dot" style="background:' + item.color + '"></span>' + esc(item.label) + '</span>'
  ).join("");

  const validFans = (snapshot.fans || []).filter((fan) => fan.status === "valid");
  const fanSeries = validFans.map((fan, index) => ({
    id: fan.id,
    label: fan.device + " " + fan.channel,
    color: COLORS[index % COLORS.length],
    values: samples.map((sample) => sample.fans ? sample.fans[fan.id] : null)
  }));
  const hasFans = drawChart($("fan-chart"), samples, fanSeries, "rpm");
  $("fan-chart-empty").style.display = hasFans ? "none" : "grid";
  $("fan-legend").innerHTML = fanSeries.map((item) =>
    '<span class="legend-item"><span class="legend-dot" style="background:' + item.color + '"></span>' + esc(item.label) + '</span>'
  ).join("");
}
let lastSnapshot = null;
async function refresh() {
  try {
    const [snapshotResponse, historyResponse] = await Promise.all([
      fetch("/api/v1/snapshot", { cache: "no-store" }),
      fetch("/api/v1/history?minutes=15", { cache: "no-store" })
    ]);
    if (!snapshotResponse.ok || !historyResponse.ok) throw new Error("API request failed");
    const snapshot = await snapshotResponse.json();
    const history = await historyResponse.json();
    lastSnapshot = snapshot;
    renderSnapshot(snapshot);
    renderCharts(snapshot, history.samples || []);
  } catch (error) {
    $("server-status").textContent = "连接失败";
    $("server-status").className = "connection-status offline";
    $("updated-at").textContent = "无法读取数据";
  }
}
$("refresh").addEventListener("click", refresh);
window.addEventListener("resize", () => {
  if (lastSnapshot) refresh();
});
refresh();
window.setInterval(refresh, 3000);
