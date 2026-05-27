function byId(id) { return document.getElementById(id); }

const COLORS = [
  "#3b82f6", "#8b5cf6", "#ec4899", "#f59e0b", "#10b981",
  "#6366f1", "#14b8a6", "#f43f5e", "#0ea5e9", "#84cc16"
];

const APP_MAP = {
  10: "欧美-蜗牛",
  20: "日本-蜗牛",
  21: "欧美-最强蜗牛",
  30: "港澳台-最强蜗牛",
  31: "越南-小樱",
  32: "港澳台-小樱",
  33: "东南亚-仙剑(英文)",
  34: "东南亚-仙剑(简体中文)",
  35: "东南亚-仙剑(泰语)",
  36: "越南-最强蜗牛",
  38: "东南亚-最强蜗牛",
  42: "日本-肥鹅",
  51: "日本-小樱",
  200: "泰国-仙剑",
  201: "欧美-仙剑",
  202: "印尼-最强蜗牛",
  203: "越南-最强蜗牛",
  204: "泰国-最强蜗牛",
  205: "欧美-仙剑",
  206: "中国台湾-小樱",
  207: "东南亚(英文)-最强蜗牛",
  208: "东南亚(中文)-最强蜗牛",
  209: "中国台湾-最强蜗牛",
  210: "中国大陆-仙剑",
  211: "越南-小樱",
};

function appName(appId) {
  const key = String(appId || "").trim();
  const mapped = APP_MAP[key];
  return mapped ? `${key}-${mapped}` : key;
}

const state = {
  apiKey: localStorage.getItem("tracehub_api_key") || "trace-qc-6f8d2b9e1a3c",
  stats: null,
  chartTypes: { appChart: "bar", aiPassChart: "bar" },
  period: "day",
};

function escHtml(s) {
  const d = document.createElement("div");
  d.textContent = String(s || "");
  return d.innerHTML;
}

function fmtTs(ms) {
  if (!ms) return "-";
  const d = new Date(Number(ms));
  if (isNaN(d.getTime())) return "-";
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}/${pad(d.getMonth() + 1)}/${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
}

function fmtTsShort(ms) {
  if (!ms) return "-";
  const d = new Date(Number(ms));
  if (isNaN(d.getTime())) return "-";
  const pad = (n) => String(n).padStart(2, "0");
  return `${pad(d.getMonth() + 1)}/${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function fmtNumber(n) {
  if (n === undefined || n === null) return "-";
  return Number(n).toLocaleString();
}

function toast(msg, type = "") {
  const host = byId("toastHost");
  const el = document.createElement("div");
  el.className = "toast" + (type ? " toast-" + type : "");
  el.textContent = msg;
  host.appendChild(el);
  setTimeout(() => el.remove(), 3500);
}

function getTimeRangeMs() {
  const range = byId("timeRange").value;
  const now = Date.now();
  switch (range) {
    case "1h": return now - 3600000;
    case "6h": return now - 21600000;
    case "24h": return now - 86400000;
    case "7d": return now - 604800000;
    case "30d": return now - 2592000000;
    case "all": return 0;
    default: return now - 86400000;
  }
}

function updatePeriodUI() {
  const period = state.period;
  const timeRange = byId("timeRange");

  if (period === "day") {
    timeRange.innerHTML = `
      <option value="1h">最近1小时</option>
      <option value="6h">最近6小时</option>
      <option value="24h" selected>最近24小时</option>`;
    byId("timelineTitle").textContent = "24小时日志趋势";
  } else if (period === "week") {
    timeRange.innerHTML = `<option value="7d" selected>最近7天</option>`;
    byId("timelineTitle").textContent = "7天日志趋势";
  } else if (period === "month") {
    timeRange.innerHTML = `<option value="30d" selected>最近30天</option>`;
    byId("timelineTitle").textContent = "30天日志趋势";
  }
}

async function apiFetch(path, opts = {}) {
  const headers = { "X-API-Key": state.apiKey, "Content-Type": "application/json" };
  const resp = await fetch(`./v1${path}`, { ...opts, headers: { ...headers, ...opts.headers } });
  if (!resp.ok) throw new Error(`${resp.status}: ${await resp.text().catch(() => "")}`);
  return resp.json();
}

async function loadDashboardStats() {
  byId("pageLoading").classList.add("is-loading");
  try {
    const startMs = getTimeRangeMs();
    const params = new URLSearchParams();
    if (startMs) params.set("start_ms", String(startMs));
    const qs = "?" + params;
    state.stats = await apiFetch("/dashboard/stats" + qs);
    renderDashboard(state.stats);
    loadAiPassRate(qs);
  } catch (e) {
    toast("加载失败: " + e.message, "error");
  } finally {
    byId("pageLoading").classList.remove("is-loading");
  }
}

async function loadAiPassRate(qs) {
  byId("aiPassChart").innerHTML = '<div class="empty-state">加载AI通过率数据中...</div>';
  try {
    state.aiPassRate = await apiFetch("/dashboard/ai-pass-rate" + qs);
    renderAiPassRate(state.aiPassRate);
    const total = (state.aiPassRate || {}).total_sessions || 0;
    const passCount = (state.aiPassRate || {}).pass_count || 0;
    const rate = total > 0 ? ((passCount / total) * 100).toFixed(1) : "0.0";
    byId("kpiAiPassRate").textContent = rate + "%";
    byId("kpiAiPassRateSub").innerHTML = '<span class="up">' + fmtNumber(passCount) + ' / ' + fmtNumber(total) + ' 会话</span>';
  } catch (e) {
    byId("aiPassChart").innerHTML = '<div class="empty-state">AI通过率数据加载失败</div>';
  }
}

function renderDashboard(stats) {
  renderKPI(stats);
  renderAppChart(stats);
  renderTimeline(stats);
}

function renderKPI(stats) {
  const totalSessions = stats.session_count || 0;
  const totalEvents = stats.total_events || 0;
  const errorCount = stats.error_count || 0;
  const errorRate = totalEvents > 0 ? ((errorCount / totalEvents) * 100).toFixed(1) : "0.0";
  const newestTs = stats.newest_ts_ms || 0;

  byId("kpiSessions").textContent = fmtNumber(totalSessions);
  byId("kpiEvents").textContent = fmtNumber(totalEvents);
  byId("kpiApps").textContent = fmtNumber(stats.app_count || 0);
  byId("kpiErrorRate").textContent = errorRate + "%";
  byId("kpiNewest").textContent = newestTs ? fmtTsShort(newestTs) : "-";

  byId("kpiSessionsSub").innerHTML = '<span class="up">聚合自 ' + fmtNumber(totalEvents) + ' 条日志</span>';
  byId("kpiEventsSub").innerHTML = '<span class="up">覆盖 ' + fmtNumber(stats.app_count || 0) + ' 个游戏</span>';
  byId("kpiErrorRateSub").innerHTML = errorCount > 0
    ? '<span class="down">' + fmtNumber(errorCount) + ' 条错误日志</span>'
    : '<span class="up">无错误</span>';
}

function renderAppChart(stats) {
  const appDist = stats.app_distribution || [];
  const mapped = appDist.map(d => [appName(d.app), d.count]);
  const sorted = mapped.sort((a, b) => b[1] - a[1]);
  const type = state.chartTypes.appChart || "bar";

  if (type === "pie") {
    renderPieChart(byId("appChart"), sorted, "游戏");
  } else {
    renderBarChart(byId("appChart"), sorted, COLORS);
  }
}

function renderAiPassRate(aiPassRate) {
  const container = byId("aiPassChart");
  const type = state.chartTypes.aiPassChart || "bar";

  const reasonDist = (aiPassRate || {}).reason_distribution || [];

  const data = [];
  for (const d of reasonDist) {
    data.push([d.reason, d.count]);
  }

  if (!data.length) {
    container.innerHTML = '<div class="empty-state">暂无客诉审核数据</div>';
    return;
  }

  const COLORS = [
    "#22c55e", "#3b82f6", "#8b5cf6", "#ec4899",
    "#f59e0b", "#ef4444", "#6366f1", "#14b8a6",
    "#f43f5e", "#0ea5e9", "#84cc16"
  ];

  if (type === "pie") {
    renderPieChart(container, data, "", null);
  } else {
    const colors = data.map((_, i) => COLORS[i % COLORS.length]);
    renderBarChart(container, data, colors);
  }
}

function renderBarChart(container, data, colors) {
  if (!data.length) {
    container.innerHTML = '<div class="empty-state">暂无数据</div>';
    return;
  }
  const maxVal = Math.max(...data.map(d => d[1]), 1);
  let html = '<div class="bar-chart">';
  for (let i = 0; i < data.length; i++) {
    const [label, count] = data[i];
    const pct = (count / maxVal * 100).toFixed(1);
    const color = Array.isArray(colors) ? (colors[i] || COLORS[i % COLORS.length]) : (colors[label] || COLORS[i % COLORS.length]);
    html += `
      <div class="bar-row">
        <div class="bar-label" title="${escHtml(label)}">${escHtml(label)}</div>
        <div class="bar-track">
          <div class="bar-fill" style="width:${pct}%;background:${color};"></div>
        </div>
        <div class="bar-count">${fmtNumber(count)}</div>
      </div>`;
  }
  html += '</div>';
  container.innerHTML = html;
}

function renderPieChart(container, data, labelPrefix, colorMap) {
  if (!data.length) {
    container.innerHTML = '<div class="empty-state">暂无数据</div>';
    return;
  }
  const total = data.reduce((s, d) => s + d[1], 0);
  const cx = 90, cy = 90, r = 70;
  let paths = "";
  let legendHtml = "";
  let startAngle = -Math.PI / 2;

  for (let i = 0; i < data.length; i++) {
    const [label, count] = data[i];
    const pct = count / total;
    const angle = pct * 2 * Math.PI;
    const endAngle = startAngle + angle;
    const largeArc = angle > Math.PI ? 1 : 0;

    const x1 = cx + r * Math.cos(startAngle);
    const y1 = cy + r * Math.sin(startAngle);
    const x2 = cx + r * Math.cos(endAngle);
    const y2 = cy + r * Math.sin(endAngle);

    const color = colorMap
      ? (colorMap[label] || COLORS[i % COLORS.length])
      : COLORS[i % COLORS.length];

    if (pct > 0.001) {
      paths += `<path d="M${cx},${cy} L${x1.toFixed(2)},${y1.toFixed(2)} A${r},${r} 0 ${largeArc},1 ${x2.toFixed(2)},${y2.toFixed(2)} Z" fill="${color}" stroke="#fff" stroke-width="2"/>`;
    }

    legendHtml += `
      <div class="pie-legend-item">
        <div class="pie-legend-dot" style="background:${color}"></div>
        <div class="pie-legend-label">${escHtml(label)}</div>
        <div class="pie-legend-val">${fmtNumber(count)} (${(pct * 100).toFixed(1)}%)</div>
      </div>`;

    startAngle = endAngle;
  }

  container.innerHTML = `
    <div class="pie-chart">
      <div class="pie-svg-wrap">
        <svg viewBox="0 0 180 180" width="180" height="180">${paths}</svg>
      </div>
      <div class="pie-legend">${legendHtml}</div>
    </div>`;
}

function renderTimeline(stats) {
  const container = byId("timelineChart");
  const period = state.period;

  if (period === "day") {
    const timeline = stats.timeline || [];
    if (!timeline.length) {
      container.innerHTML = '<div class="empty-state">暂无数据</div>';
      return;
    }
    const maxVal = Math.max(...timeline.map(d => d.count || 0), 1);
    let html = '<div class="timeline-chart">';
    for (const slot of timeline) {
      const h = slot.hour;
      const count = slot.count || 0;
      const pct = (count / maxVal * 100).toFixed(1);
      html += `
        <div class="tl-row">
          <div class="tl-hour" style="width:50px;">${String(h).padStart(2, "0")}:00</div>
          <div class="tl-track">
            <div class="tl-fill" style="width:${pct}%"></div>
          </div>
          <div class="tl-count">${fmtNumber(count)}</div>
        </div>`;
    }
    html += '</div>';
    container.innerHTML = html;
  } else {
    const diary = stats.daily_timeline || [];
    if (!diary.length) {
      container.innerHTML = '<div class="empty-state">暂无数据</div>';
      return;
    }
    const days = period === "week" ? 7 : 30;
    const recent = diary.slice(-days);
    const maxVal = Math.max(...recent.map(d => d.count || 0), 1);
    const pad = (n) => String(n).padStart(2, "0");
    let html = '<div class="timeline-chart">';
    for (const slot of recent) {
      const dateStr = slot.date || "";
      const parts = dateStr.split("-");
      const label = parts.length >= 3 ? `${pad(parseInt(parts[1]))}/${pad(parseInt(parts[2]))}` : dateStr;
      const count = slot.count || 0;
      const pct = (count / maxVal * 100).toFixed(1);
      html += `
        <div class="tl-row">
          <div class="tl-hour" style="width:50px;">${label}</div>
          <div class="tl-track">
            <div class="tl-fill" style="width:${pct}%"></div>
          </div>
          <div class="tl-count">${fmtNumber(count)}</div>
        </div>`;
    }
    html += '</div>';
    container.innerHTML = html;
  }
}

function toggleChartType(chartId, type) {
  state.chartTypes[chartId] = type;
  if (state.stats) renderDashboard(state.stats);
  if (state.aiPassRate && chartId === "aiPassChart") renderAiPassRate(state.aiPassRate);
}

byId("saveKey").addEventListener("click", () => {
  const key = byId("apiKey").value.trim();
  if (!key) return;
  state.apiKey = key;
  localStorage.setItem("tracehub_api_key", key);
  toast("API Key 已保存", "success");
  loadDashboardStats();
});

byId("refreshBtn").addEventListener("click", loadDashboardStats);
byId("timeRange").addEventListener("change", loadDashboardStats);

byId("periodRange").addEventListener("change", () => {
  state.period = byId("periodRange").value;
  updatePeriodUI();
  loadDashboardStats();
});

const savedKey = localStorage.getItem("tracehub_api_key");
if (savedKey) {
  byId("apiKey").value = savedKey;
  state.apiKey = savedKey;
}

updatePeriodUI();
loadDashboardStats();
