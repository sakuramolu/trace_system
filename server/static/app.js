function byId(id) {
  return document.getElementById(id);
}

const state = {
  apiKey: localStorage.getItem("tracehub_api_key") || "trace-qc-6f8d2b9e1a3c",
  selected: null,
  selectedGroup: null,
  selectedRowEl: null,
  latestItems: [],
  latestTotal: 0,
  groupByRun: true,
  page: 1,
  pageSize: 50,
  totalPages: 1,
};
const STRUCTURED_LINE_RE =
  /^\s*(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\s*\|\s*(TRACE|DEBUG|INFO|SUCCESS|WARN|WARNING|ERROR|FATAL)\s*\|\s*([^|]+?)\s*\|\s*(.*)$/i;
const SEPARATOR_RE = /^\s*[=\-_*#]{8,}\s*$/;
const LEVEL_PRIORITY = {
  TRACE: 0,
  DEBUG: 1,
  INFO: 2,
  SUCCESS: 2,
  WARN: 3,
  WARNING: 3,
  ERROR: 4,
  FATAL: 5,
};
const LEVEL_BY_PRIORITY = {
  0: "TRACE",
  1: "DEBUG",
  2: "INFO",
  3: "WARN",
  4: "ERROR",
  5: "FATAL",
};
const LEADING_DECOR_RE = /^[^A-Za-z0-9\u4e00-\u9fff]+/;
const CLIENT_NOISE_PATTERNS = [
  /^\*\s*Running on\s+https?:\/\//i,
  /Running on\s+https?:\/\//i,
  /^\*\s*Running on all addresses/i,
  /Running on all addresses/i,
  /^Press CTRL\+C to quit$/i,
  /Press CTRL\+C to quit/i,
  /^\*\s*Serving Flask app/i,
  /Serving Flask app/i,
  /^\*\s*Debug mode:/i,
  /Debug mode:/i,
  /This is a development server/i,
  /^访问:\s*http:\/\/localhost:\d+\s*$/i,
  /^启动邮件审核系统/i,
  /^翻译补偿任务线程已启动$/i,
  /^耗时\s*-\s*$/i,
  /^\s*\"?\s*HTTPStatus\.[A-Z_]+\s*-\s*$/i,
  /^\s*\"?\s*\d{3}\s*-\s*$/i,
  /^\s*\d{1,3}(?:\.\d{1,3}){3}\s+-\s+-\s+\[[^\]]+\]\s*\"?\s*$/i,
];
const RUN_SAMPLE_NOISE_PATTERNS = [
  /^trace runtime ready:/i,
  /^访问:\s*http:\/\/localhost:\d+\s*$/i,
  /^启动邮件审核系统/i,
  /^翻译补偿任务线程已启动$/i,
  /^耗时\s*-\s*$/i,
];

byId("apiKey").value = state.apiKey;

byId("saveKey").addEventListener("click", () => {
  state.apiKey = byId("apiKey").value.trim();
  localStorage.setItem("tracehub_api_key", state.apiKey);
  showToast("API Key 已保存", "success");
  runSearch();
});

byId("searchBtn").addEventListener("click", runSearch);
if (byId("runModeBtn")) {
  byId("runModeBtn").addEventListener("click", toggleRunMode);
}
["q", "sessionId"].forEach((id) => {
  const el = byId(id);
  if (el) {
    el.addEventListener("keydown", (e) => {
      if (e.key === "Enter") runSearch();
    });
  }
});

async function api(path) {
  const resp = await fetch(path, {
    headers: { "X-API-Key": state.apiKey },
  });
  if (!resp.ok) {
    const text = await resp.text();
    throw new Error(`${resp.status}: ${text}`);
  }
  return resp.json();
}

function fmtTs(ts) {
  return new Date(ts).toLocaleString();
}

function truncate(text, maxLen) {
  const value = String(text || "");
  if (value.length <= maxLen) return value;
  return `${value.slice(0, maxLen - 1)}...`;
}


function canonicalMessage(value) {
  return String(value || "").replace(LEADING_DECOR_RE, "").trim();
}

function escapeHtml(value) {
  return String(value || "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function normalizeLevel(level) {
  const key = String(level || "INFO").toUpperCase();
  if (key === "WARNING") return "WARN";
  if (key in LEVEL_PRIORITY) return key;
  return "INFO";
}

function levelPriority(level) {
  return LEVEL_PRIORITY[normalizeLevel(level)] ?? 2;
}

function levelFromPriority(priority) {
  const safe = Math.max(0, Math.min(5, Number(priority || 0)));
  return LEVEL_BY_PRIORITY[safe] || "INFO";
}

function fmtDuration(ms) {
  const value = Math.max(0, Number(ms || 0));
  if (value < 1000) return `${Math.round(value)}ms`;
  if (value < 60000) return `${(value / 1000).toFixed(2)}s`;
  return `${(value / 60000).toFixed(2)}m`;
}

function tryParseJsonStrings(obj, depth = 0) {
  if (depth > 5 || obj == null) return obj;
  if (typeof obj === 'string') {
    const s = obj.trim();
    if ((s.startsWith('{') && s.endsWith('}')) || (s.startsWith('[') && s.endsWith(']'))) {
      try {
        const parsed = JSON.parse(s);
        return tryParseJsonStrings(parsed, depth + 1);
      } catch(e) {}
    }
    return obj;
  }
  if (Array.isArray(obj)) {
    return obj.map(item => tryParseJsonStrings(item, depth + 1));
  }
  if (typeof obj === 'object') {
    const res = {};
    for (const key in obj) {
      res[key] = tryParseJsonStrings(obj[key], depth + 1);
    }
    return res;
  }
  return obj;
}

function cleanObjectForDisplay(obj, depth = 0) {
  if (depth > 6 || obj == null || typeof obj !== 'object') return obj;
  if (Array.isArray(obj)) return obj.map(item => cleanObjectForDisplay(item, depth + 1));
  
  const res = {};
  let hasContent = false;
  for (const key in obj) {
    // 过滤掉以 _ 开头的内部字段 (如 _norm, _allNodes)
    if (key.startsWith('_')) continue;
    // 过滤掉空的 indexed_fields
    if (key === 'indexed_fields' && obj[key] && typeof obj[key] === 'object' && Object.keys(obj[key]).length === 0) continue;
    
    res[key] = cleanObjectForDisplay(obj[key], depth + 1);
    hasContent = true;
  }
  return hasContent ? res : obj;
}

function prettyJson(value, maxLen = 30000) {
  if (value == null) return "";
  let text = "";
  try {
    const displayValue = cleanObjectForDisplay(tryParseJsonStrings(value));
    text = JSON.stringify(displayValue, null, 2);
  } catch (e) {
    text = String(value);
  }
  text = text.replace(/\\n/g, '\n');
  if (text.length <= maxLen) return text;
  return `${text.slice(0, maxLen)}\n...(truncated ${text.length - maxLen} chars)`;
}

function setLoading(isLoading) {
  const bar = byId("pageLoading");
  if (!bar) return;
  bar.classList.toggle("is-loading", Boolean(isLoading));
}

function showToast(message, kind = "success") {
  const host = byId("toastHost");
  if (!host) return;
  const item = document.createElement("div");
  item.className = `toast toast-${kind}`;
  item.textContent = String(message || "");
  host.appendChild(item);
  setTimeout(() => {
    item.style.opacity = "0";
    item.style.transform = "translateY(-4px)";
    setTimeout(() => item.remove(), 180);
  }, 2200);
}

function setActiveRow(rowEl) {
  if (state.selectedRowEl && state.selectedRowEl !== rowEl) {
    state.selectedRowEl.classList.remove("row-active");
  }
  state.selectedRowEl = rowEl || null;
  if (state.selectedRowEl) {
    state.selectedRowEl.classList.add("row-active");
  }
}

function normalizeEventDisplay(it) {
  const fields = it.fields && typeof it.fields === "object" ? it.fields : {};
  let displayMsg = String(it.message || "");
  let moduleName = String(fields.module || "");
  const parsed = displayMsg.match(STRUCTURED_LINE_RE);
  if (parsed) {
    moduleName = moduleName || String(parsed[3] || "").trim();
    displayMsg = String(parsed[4] || "").trim();
  }
  const canonicalMsg = canonicalMessage(displayMsg);
  let skip = SEPARATOR_RE.test(canonicalMsg || displayMsg || "");
  if (!skip) {
    for (const noiseRe of CLIENT_NOISE_PATTERNS) {
      if (noiseRe.test(canonicalMsg || displayMsg || "")) {
        skip = true;
        break;
      }
    }
  }
  let displayName = String(it.name || "");
  if (moduleName && !displayName.endsWith(`.${moduleName}`)) {
    displayName = `${displayName}.${moduleName}`;
  }
  return {
    displayMsg,
    displayName,
    moduleName,
    skip,
  };
}

function extractWaterfallFromEvent(event) {
  if (!event || typeof event !== "object") return null;
  const fields = event.fields && typeof event.fields === "object" ? event.fields : {};
  if (fields.waterfall && typeof fields.waterfall === "object") {
    return fields.waterfall;
  }
  if (fields.payload && typeof fields.payload === "object") {
    if (fields.payload.waterfall && typeof fields.payload.waterfall === "object") {
      return fields.payload.waterfall;
    }
  }
  return null;
}

function runIdentityFromEvent(it) {
  // 优先使用 id（会话ID）作为分组key
  const sessionId = String(it.id || "").trim();
  if (sessionId) {
    return { key: `session:${sessionId}`, kind: "session", traceId: String(it.trace_id || ""), runId: sessionId };
  }
  const fields = it.fields && typeof it.fields === "object" ? it.fields : {};
  const runId = String(fields.run_id || fields.runId || "").trim();
  if (runId) {
    return { key: `run:${runId}`, kind: "run", traceId: String(it.trace_id || ""), runId };
  }
  const traceId = String(it.trace_id || "").trim();
  if (traceId) {
    return { key: `trace:${traceId}`, kind: "trace", traceId, runId: "" };
  }
  const wf = extractWaterfallFromEvent(it) || {};
  const payload = fields.payload && typeof fields.payload === "object" ? fields.payload : {};
  const callId = String(
    fields.call_id ||
      fields.callId ||
      payload.call_id ||
      payload.callId ||
      wf.call_id ||
      "",
  ).trim();
  if (callId) {
    return { key: `call:${callId}`, kind: "call", traceId: "", runId: callId };
  }
  return null;
}

function setDetailText(text) {
  byId("detail").innerHTML = `<pre>${escapeHtml(String(text || ""))}</pre>`;
}

function extractModelOutput(payload) {
  if (!payload || typeof payload !== "object") return null;
  const candidates = [
    payload.outputs,
    payload.output,
    payload.workflow_outputs,
    payload.result,
    payload.response,
    payload.data && typeof payload.data === "object" ? payload.data.outputs : null,
    payload.data && typeof payload.data === "object" ? payload.data.output : null,
  ];
  for (const item of candidates) {
    if (item == null) continue;
    if (typeof item === "string" && item.trim()) return item;
    if (typeof item === "object") return item;
  }
  return null;
}

function firstNonEmptyText(...values) {
  for (const value of values) {
    const text = String(value || "").trim();
    if (text) return text;
  }
  return "";
}

function toIntOrNull(value) {
  if (value == null || value === "") return null;
  const num = Number(value);
  if (!Number.isFinite(num)) return null;
  return Math.trunc(num);
}

function extractModelRuntime(payload) {
  if (!payload || typeof payload !== "object") return null;
  const data = payload.data && typeof payload.data === "object" ? payload.data : {};
  const outputs = data.outputs && typeof data.outputs === "object" ? data.outputs : {};
  const processData = data.process_data && typeof data.process_data === "object" ? data.process_data : {};
  const runtime = payload.runtime && typeof payload.runtime === "object" ? payload.runtime : {};

  const modelName = firstNonEmptyText(
    runtime.model_name,
    payload.model_name,
    data.model_name,
    data.model,
    outputs.model_name,
    outputs.model,
    processData.model_name,
  );
  const modelProvider = firstNonEmptyText(
    runtime.model_provider,
    payload.model_provider,
    data.model_provider,
    outputs.model_provider,
    processData.model_provider,
  );
  const modelMode = firstNonEmptyText(
    runtime.model_mode,
    payload.model_mode,
    data.model_mode,
    outputs.model_mode,
    processData.model_mode,
  );

  const usageCandidates = [
    runtime.usage,
    payload.usage,
    data.usage,
    outputs.usage,
    processData.usage,
  ];
  let usage = null;
  for (const candidate of usageCandidates) {
    if (!candidate || typeof candidate !== "object") continue;
    const promptTokens = toIntOrNull(candidate.prompt_tokens ?? candidate.input_tokens);
    const completionTokens = toIntOrNull(candidate.completion_tokens ?? candidate.output_tokens);
    const totalTokens = toIntOrNull(candidate.total_tokens);
    const ttf = candidate.time_to_first_token;
    if (
      promptTokens == null &&
      completionTokens == null &&
      totalTokens == null &&
      (ttf == null || ttf === "")
    ) {
      continue;
    }
    usage = {};
    if (promptTokens != null) usage.prompt_tokens = promptTokens;
    if (completionTokens != null) usage.completion_tokens = completionTokens;
    if (totalTokens != null) usage.total_tokens = totalTokens;
    if (ttf != null && ttf !== "") usage.time_to_first_token = ttf;
    break;
  }

  if (!modelName && !modelProvider && !modelMode && !usage) return null;
  return {
    model_name: modelName || "",
    model_provider: modelProvider || "",
    model_mode: modelMode || "",
    usage,
  };
}

function extractRootCause(fields) {
  if (!fields || typeof fields !== "object") return null;
  const direct = fields.root_cause;
  if (direct && typeof direct === "object") return direct;
  const primary = String(fields.root_cause_primary || "").trim();
  const confidenceRaw = fields.root_cause_confidence;
  if (!primary && (confidenceRaw == null || confidenceRaw === "")) return null;
  const confidenceNum = Number(confidenceRaw);
  return {
    primary: primary || "",
    confidence: Number.isFinite(confidenceNum) ? confidenceNum : null,
    evidence: [],
  };
}


function buildRunTimelineSteps(runRow) {
  const steps = [];
  const events = Array.isArray(runRow.events) ? runRow.events : [];
  for (const event of events) {
    const norm = event._norm || normalizeEventDisplay(event);
    const fields = event.fields && typeof event.fields === "object" ? event.fields : {};
    const payload = fields.payload && typeof fields.payload === "object" ? fields.payload : null;
    const message = norm.displayMsg || String(event.message || "");
    const modelOutput = extractModelOutput(payload);
    const modelRuntime = extractModelRuntime(payload);
    const rootCause = extractRootCause(fields);
    const lowSignal = /^耗时\s*-\s*$/i.test(canonicalMessage(message));
    const hasContext = Boolean(
      fields.event ||
        fields.call_id ||
        fields.callId ||
        fields.run_id ||
        fields.runId ||
        event.trace_id ||
        event.status ||
        event.duration_ms != null ||
        payload ||
        modelOutput ||
        modelRuntime ||
        rootCause,
    );
    if (lowSignal && !hasContext) continue;
    steps.push({
      source: "event",
      ts_ms: Number(event.ts_ms || 0),
      level: normalizeLevel(event.level),
      name: norm.displayName || event.name || "",
      message,
      full_message: String(event.message || ""),
      duration_ms: event.duration_ms != null ? Number(event.duration_ms) : null,
      status: event.status || "",
      payload,
      model_output: modelOutput,
      model_runtime: modelRuntime,
      root_cause: rootCause,
      meta: {
        event: fields.event || "",
        call_id: fields.call_id || "",
        run_id: fields.run_id || fields.runId || "",
        trace_id: event.trace_id || "",
        root_cause_primary: fields.root_cause_primary || "",
        root_cause_confidence: fields.root_cause_confidence ?? null,
      },
    });
  }

  const hasDifyNodeEvent = steps.some((step) => {
    const lowerName = String(step.name || "").toLowerCase();
    return lowerName.includes(".stream.node_") || lowerName.includes(".node.output");
  });

  if (!hasDifyNodeEvent) {
    for (const event of events) {
      const wf = extractWaterfallFromEvent(event);
      if (!wf || typeof wf !== "object") continue;
      const attempts = Array.isArray(wf.attempts) ? wf.attempts : [];
      for (const attempt of attempts) {
        const wfSteps = Array.isArray(attempt.waterfall_steps) ? attempt.waterfall_steps : [];
        const startedAt = Number(attempt.started_at_ms || wf.started_at_ms || 0);
        for (const step of wfSteps) {
          const rawTs = Number(step.ts_ms || 0);
          const fallbackTs = Number(step.offset_ms || 0) + startedAt;
          const ts = rawTs > 0 ? rawTs : fallbackTs;
          const payload = step.payload && typeof step.payload === "object" ? step.payload : null;
          steps.push({
            source: "waterfall_step",
            ts_ms: ts,
            level: normalizeLevel(step.level || "INFO"),
            name: `${step.stage || "-"}.${step.name || "-"}`,
            message: String(step.message || ""),
            full_message: String(step.message || ""),
            duration_ms: step.duration_ms != null ? Number(step.duration_ms) : null,
            status: step.status || "",
            payload,
            model_output: extractModelOutput(payload),
            model_runtime: extractModelRuntime(payload),
            root_cause:
              payload && typeof payload.root_cause === "object" ? payload.root_cause : null,
            meta: {
              attempt: Number(step.attempt || attempt.attempt || 0),
              idx: Number(step.idx || 0),
            },
          });
        }
      }
    }
  }

  steps.sort((a, b) => Number(a.ts_ms || 0) - Number(b.ts_ms || 0));
  for (let i = 0; i < steps.length; i += 1) {
    const current = steps[i];
    const next = steps[i + 1];
    if (current.duration_ms == null && next && next.ts_ms > current.ts_ms) {
      current.duration_ms = Number(next.ts_ms - current.ts_ms);
    }
  }
  return steps;
}

function renderEventDetail(event) {
  if (!event || typeof event !== "object") {
    setDetailText("无可展示详情");
    return;
  }
  const norm = normalizeEventDisplay(event);
  const payload = null; // fields 已移除，暂设为 null
  const modelOutput = null; 
  const modelRuntime = null;
  const rootCause = null;
  
  // 解析工作流数据
  const workflow = parseWorkflowMessage(event.message);
  
  const parts = [];
  parts.push('<div class="event-head">');
  // 如果有独立的 title 字段则优先使用，否则检查工作流数据，最后使用默认消息
  const displayTitle = event.title ? event.title : (workflow && workflow.title ? workflow.title : (norm.displayMsg || "(空消息)"));
  parts.push(`<div class="event-title">${escapeHtml(displayTitle)}</div>`);
  parts.push(
    `<div class="event-meta">${escapeHtml(
      `${fmtTs(event.ts_ms)} | ${normalizeLevel(event.level)} | ${norm.displayName || ""}`,
    )}</div>`,
  );
  parts.push("</div>");
  
  // 如果有工作流 nodes，显示可展开的节点列表
  // 优先使用聚合后的所有 nodes（如果有）
  const nodesToShow = event._allNodes || (workflow && workflow.nodes) || [];
  if (nodesToShow.length > 0) {
    parts.push('<div class="event-block"><h4>工作流节点</h4>');
    parts.push('<div class="workflow-nodes">');
    nodesToShow.forEach((node, index) => {
      const nodeName = node.name || `节点 ${index + 1}`;
      const nodeStatus = node.status || 'unknown';
      const statusClass = nodeStatus === 'succeeded' ? 'status-success' : 
                         nodeStatus === 'failed' ? 'status-error' : 'status-pending';
      // 显示来源信息（如果是聚合的节点）
      let sourceInfo = '';
      if (node._sourceEvent) {
        sourceInfo = `<span class="node-source" style="color: var(--text-muted); font-size: 11px; margin-left: 8px;">${escapeHtml(fmtTs(node._sourceEvent.ts_ms))}</span>`;
      }
      parts.push(`<div class="workflow-node" data-node-index="${index}">`);
      parts.push(`<button class="node-toggle" onclick="toggleNodeDetail(${index})">`);
      parts.push(`<span class="node-name">${escapeHtml(nodeName)}${sourceInfo}</span>`);
      parts.push(`<span class="node-status ${statusClass}">${escapeHtml(nodeStatus)}</span>`);
      parts.push('<span class="toggle-icon">▼</span>');
      parts.push('</button>');
      parts.push(`<div class="node-detail" id="node-detail-${index}" style="display:none;">`);
      parts.push(`<pre>${escapeHtml(prettyJson(node, 8000))}</pre>`);
      parts.push('</div>');
      parts.push('</div>');
    });
    parts.push('</div></div>');
  }
  
  if (modelOutput != null) {
    parts.push('<div class="event-block"><h4>模型输出</h4>');
    parts.push(`<pre>${escapeHtml(prettyJson(modelOutput, 16000))}</pre></div>`);
  }
  if (modelRuntime) {
    parts.push('<div class="event-block"><h4>模型信息</h4>');
    parts.push(`<pre>${escapeHtml(prettyJson(modelRuntime, 5000))}</pre></div>`);
  }
  if (rootCause) {
    parts.push('<div class="event-block"><h4>根因</h4>');
    parts.push(`<pre>${escapeHtml(prettyJson(rootCause, 7000))}</pre></div>`);
  }
  if (payload) {
    parts.push('<div class="event-block"><h4>Payload</h4>');
    parts.push(`<pre>${escapeHtml(prettyJson(payload, 18000))}</pre></div>`);
  }
  parts.push('<div class="event-block"><h4>完整事件</h4>');
  parts.push(`<pre>${escapeHtml(prettyJson(event, 25000))}</pre></div>`);
  byId("detail").innerHTML = parts.join("");
}

// 切换节点详情显示/隐藏
function toggleNodeDetail(index) {
  const detailEl = document.getElementById(`node-detail-${index}`);
  const buttonEl = detailEl.previousElementSibling;
  const iconEl = buttonEl.querySelector('.toggle-icon');
  if (detailEl.style.display === 'none') {
    detailEl.style.display = 'block';
    iconEl.textContent = '▲';
  } else {
    detailEl.style.display = 'none';
    iconEl.textContent = '▼';
  }
}

function renderRunDetailPanel(runRow) {
  if (!runRow) {
    setDetailText("无可展示 Run 明细");
    return;
  }
  const steps = buildRunTimelineSteps(runRow);
  const summary = [
    `开始: ${runRow.start_ms ? fmtTs(runRow.start_ms) : "-"}`,
    `结束: ${runRow.end_ms ? fmtTs(runRow.end_ms) : "-"}`,
    `耗时: ${fmtDuration(runRow.duration_ms || 0)}`,
    `事件: ${runRow.event_count || 0}`,
    `错误: ${runRow.error_count || 0}`,
    `告警: ${runRow.warn_count || 0}`,
  ];
  const html = [];
  html.push('<div class="run-detail">');
  html.push('<div class="run-summary">');
  html.push(`<div><strong>Run</strong> ${escapeHtml(runRow.run_id || runRow.trace_id || runRow.key)}</div>`);
  html.push(`<div>${escapeHtml(summary.join(" | "))}</div>`);
  if (Array.isArray(runRow.top_names) && runRow.top_names.length) {
    html.push(`<div>关键步骤: ${escapeHtml(runRow.top_names.join(" | "))}</div>`);
  }
  html.push("</div>");
  html.push('<div class="run-steps">');
  const events = runRow.events || [];
  let globalNodeIdx = 0;
  for (let idx = 0; idx < events.length; idx += 1) {
    const event = events[idx];
    const workflow = parseWorkflowMessage(event.message);
    const rawTitle = event.title ? event.title : (workflow && workflow.title ? workflow.title : event.message);
    const title = truncate(rawTitle || "(空消息)", 180);
    const durationText = event.duration_ms != null ? fmtDuration(event.duration_ms) : "-";
    const levelClass = `level-${String(event.level || "INFO").toLowerCase()}`;
    
    html.push(`<details class="run-step ${levelClass}">`);
    html.push(`<summary>${escapeHtml(title)}</summary>`);
    html.push('<div class="run-step-body">');
    html.push(
      `<div class="run-step-meta">${escapeHtml(
        `${fmtTs(event.ts_ms)} | ${event.level || "INFO"} | ${event.name || "-"} | 耗时 ${durationText}`,
      )}</div>`,
    );
    
    if (workflow && workflow.nodes && workflow.nodes.length > 0) {
      html.push('<div class="run-step-block" style="margin-bottom: 12px;"><h4>工作流节点</h4>');
      html.push('<div class="workflow-nodes">');
      workflow.nodes.forEach((node) => {
        const nodeName = node.name || `节点`;
        const nodeStatus = node.status || 'unknown';
        const statusClass = nodeStatus === 'succeeded' ? 'status-success' : 
                           nodeStatus === 'failed' ? 'status-error' : 'status-pending';
        const currentIndex = globalNodeIdx++;
        
        html.push(`<div class="workflow-node" data-node-index="${currentIndex}">`);
        html.push(`<button class="node-toggle" onclick="toggleNodeDetail(${currentIndex})">`);
        html.push(`<span class="node-name">${escapeHtml(nodeName)}</span>`);
        html.push(`<span class="node-status ${statusClass}">${escapeHtml(nodeStatus)}</span>`);
        html.push('<span class="toggle-icon">▼</span>');
        html.push('</button>');
        html.push(`<div class="node-detail" id="node-detail-${currentIndex}" style="display:none;">`);
        html.push(`<pre>${escapeHtml(prettyJson(node, 8000))}</pre>`);
        html.push('</div>');
        html.push('</div>');
      });
      html.push('</div></div>');
    }
    
    html.push('<div class="run-step-block"><h4>完整事件</h4>');
    html.push(`<pre>${escapeHtml(prettyJson(event, 25000))}</pre></div>`);
    
    html.push("</div>");
    html.push("</details>");
  }
  if (!events.length) {
    html.push('<div class="run-empty">该 Run 暂无日志</div>');
  }
  html.push("</div>");
  
  html.push("</div>");
  byId("detail").innerHTML = html.join("");
}

function renderEmptyRow(message) {
  const tb = byId("rows");
  const tr = document.createElement("tr");
  tr.innerHTML = `<td colspan="5">${escapeHtml(message)}</td>`;
  tb.appendChild(tr);
}

function buildRunRows(items) {
  const orderedItems = [...items].sort((a, b) => Number(a.ts_ms || 0) - Number(b.ts_ms || 0));
  const groups = new Map();
  const sessionByApp = new Map();
  const fallbackWindowMs = 20 * 60 * 1000;
  for (let idx = 0; idx < orderedItems.length; idx += 1) {
    const it = orderedItems[idx];
    const norm = normalizeEventDisplay(it);
    if (norm.skip) continue;
    const identity = runIdentityFromEvent(it);
    let key = identity ? identity.key : "";
    if (!key) {
      const app = String(it.app || "unknown");
      const ts = Number(it.ts_ms || 0);
      const prev = sessionByApp.get(app);
      if (prev && ts - prev.last_ts <= fallbackWindowMs) {
        key = prev.key;
        prev.last_ts = ts;
      } else {
        key = `session:${app}:${ts}`;
        sessionByApp.set(app, { key, last_ts: ts });
      }
    }
    if (!groups.has(key)) {
      const ts = Number(it.ts_ms || 0);
      groups.set(key, {
        key,
        kind: identity ? identity.kind : "event",
        trace_id: identity ? identity.traceId : String(it.trace_id || ""),
        run_id: identity ? identity.runId : "",
        start_ms: ts,
        end_ms: ts,
        max_priority: -1,
        error_count: 0,
        warn_count: 0,
        level_dist: {},
        names: new Map(),
        apps: new Map(),
        sample_messages: [],
        events: [],
      });
    }
    const group = groups.get(key);
    const ts = Number(it.ts_ms || 0);
    group.start_ms = Math.min(group.start_ms, ts);
    group.end_ms = Math.max(group.end_ms, ts);
    const lvl = normalizeLevel(it.level);
    const prio = levelPriority(lvl);
    group.max_priority = Math.max(group.max_priority, prio);
    group.level_dist[lvl] = (group.level_dist[lvl] || 0) + 1;
    if (prio >= 4) group.error_count += 1;
    else if (prio >= 3) group.warn_count += 1;
    if (norm.displayName) {
      group.names.set(norm.displayName, (group.names.get(norm.displayName) || 0) + 1);
    }
    if (it.app) {
      group.apps.set(it.app, (group.apps.get(it.app) || 0) + 1);
    }
    if (
      norm.displayMsg &&
      group.sample_messages.length < 5 &&
      !group.sample_messages.includes(norm.displayMsg)
    ) {
      let skipSample = false;
      const sampleCanonical = canonicalMessage(norm.displayMsg || "");
      for (const sampleNoiseRe of RUN_SAMPLE_NOISE_PATTERNS) {
        if (sampleNoiseRe.test(sampleCanonical || norm.displayMsg || "")) {
          skipSample = true;
          break;
        }
      }
      if (!skipSample) {
        group.sample_messages.push(norm.displayMsg);
      }
    }
    group.events.push({
      ...it,
      _norm: norm,
    });
  }

  const rows = [];
  for (const group of groups.values()) {
    group.events.sort((a, b) => Number(a.ts_ms || 0) - Number(b.ts_ms || 0));
    const topNames = Array.from(group.names.entries())
      .sort((a, b) => b[1] - a[1])
      .slice(0, 3)
      .map(([name, cnt]) => (cnt > 1 ? `${name} x${cnt}` : name));
    const topApps = Array.from(group.apps.entries())
      .sort((a, b) => b[1] - a[1])
      .slice(0, 2)
      .map(([name]) => name);
    const durationMs = Math.max(0, group.end_ms - group.start_ms);
    const level = levelFromPriority(group.max_priority < 0 ? 2 : group.max_priority);
    const density = [`${group.events.length}条`, `耗时 ${fmtDuration(durationMs)}`];
    if (group.error_count) density.push(`错误 ${group.error_count}`);
    if (group.warn_count) density.push(`告警 ${group.warn_count}`);
    const fallbackSample = group.events.length ? group.events[group.events.length - 1]._norm?.displayMsg || "" : "";
    const sampleMsgSource = group.sample_messages[0] || fallbackSample;
    const sampleMsg = sampleMsgSource ? truncate(sampleMsgSource, 96) : "";
    const traceCell = group.trace_id || group.run_id || "";
    const appSegment = topApps.join(",") || "mixed";
    rows.push({
      key: group.key,
      ts_ms: group.end_ms,
      level,
      name: `run.${appSegment}`,
      message: `${density.join(" | ")}${sampleMsg ? ` | ${sampleMsg}` : ""}`,
      trace_id: group.trace_id || "",
      run_id: group.run_id || "",
      run_kind: group.kind,
      start_ms: group.start_ms,
      end_ms: group.end_ms,
      duration_ms: durationMs,
      event_count: group.events.length,
      error_count: group.error_count,
      warn_count: group.warn_count,
      level_dist: group.level_dist,
      top_names: topNames,
      sample_messages: group.sample_messages,
      apps: topApps,
      trace_cell: traceCell,
      events: group.events,
    });
  }

  rows.sort((a, b) => Number(b.ts_ms || 0) - Number(a.ts_ms || 0));
  return rows;
}

function pickPrimaryEvent(events) {
  for (let i = events.length - 1; i >= 0; i -= 1) {
    if (extractWaterfallFromEvent(events[i])) return events[i];
  }
  for (let i = events.length - 1; i >= 0; i -= 1) {
    if (events[i].trace_id) return events[i];
  }
  return events.length ? events[events.length - 1] : null;
}

function buildRunDetail(runRow) {
  const steps = runRow.events.map((event) => {
    const norm = event._norm || normalizeEventDisplay(event);
    const fields = event.fields && typeof event.fields === "object" ? event.fields : {};
    return {
      at: fmtTs(event.ts_ms),
      level: normalizeLevel(event.level),
      name: norm.displayName || event.name || "",
      status: event.status || "",
      span_id: event.span_id || "",
      duration_ms: event.duration_ms ?? null,
      module: fields.module || "",
      message: truncate(norm.displayMsg || "", 240),
    };
  });
  return {
    mode: "run",
    run_key: runRow.key,
    run_kind: runRow.run_kind,
    trace_id: runRow.trace_id || null,
    run_id: runRow.run_id || null,
    apps: runRow.apps || [],
    started_at: runRow.start_ms ? new Date(runRow.start_ms).toISOString() : null,
    ended_at: runRow.end_ms ? new Date(runRow.end_ms).toISOString() : null,
    duration_ms: runRow.duration_ms,
    event_count: runRow.event_count,
    error_count: runRow.error_count,
    warn_count: runRow.warn_count,
    level_distribution: runRow.level_dist || {},
    top_names: runRow.top_names || [],
    sample_messages: runRow.sample_messages || [],
    steps,
  };
}

// 解析 message 字段中的工作流 JSON
function parseWorkflowMessage(message) {
  if (!message || typeof message !== 'string') return null;
  try {
    const data = JSON.parse(message);
    if (data && Array.isArray(data.nodes)) {
      return data;
    }
  } catch (e) {}
  return null;
}

function renderRows(items) {
  const tb = byId("rows");
  tb.innerHTML = "";
  for (const it of items) {
    // 解析工作流数据
    const workflow = parseWorkflowMessage(it.message);
    
    // 决定列表显示的摘要内容
    let displayMessage = it.title || "";
    if (!displayMessage && workflow) {
      displayMessage = workflow.title || `工作流 (${workflow.nodes.length} 节点)`;
    }
    if (!displayMessage) {
      displayMessage = it.message || "";
    }
    
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${escapeHtml(it.app || "")}</td>
      <td>${escapeHtml(truncate(it.id || "", 20))}</td>
      <td>${escapeHtml(truncate(it.trace_id || "", 30))}</td>
      <td>${escapeHtml(truncate(displayMessage, 160))}</td>
      <td>${escapeHtml(fmtTs(it.ts_ms))}</td>
    `;
    tr.addEventListener("click", () => {
      setActiveRow(tr);
      state.selectedGroup = null;
      state.selected = it;
      renderEventDetail(it);
    });
    tb.appendChild(tr);
  }
  if (!tb.children.length) {
    renderEmptyRow("当前筛选条件下没有有效日志");
  }
}

function renderRunRows(runRows) {
  const tb = byId("rows");
  tb.innerHTML = "";
  for (const runRow of runRows) {
    // 从 runRow 中提取字段用于展示
    const primaryEvent = pickPrimaryEvent(runRow.events || []);
    const fields = primaryEvent?.fields || {};
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${escapeHtml(fields["游戏编号"] || primaryEvent?.app || "")}</td>
      <td title="${escapeHtml(fields["会话ID"] || primaryEvent?.id || "")}">${escapeHtml(truncate(fields["会话ID"] || primaryEvent?.id || "", 30))}</td>
      <td>${escapeHtml(fmtTs(runRow.ts_ms))}</td>
    `;
    tr.addEventListener("click", () => {
      setActiveRow(tr);
      state.selectedGroup = runRow;
      state.selected = primaryEvent;
      renderRunDetailPanel(runRow);
    });
    tb.appendChild(tr);
  }
  if (!tb.children.length) {
    renderEmptyRow("当前筛选条件下没有可聚合的 run");
  }
}

function syncRunModeButton() {
  const btn = byId("runModeBtn");
  if (!btn) return;
  btn.classList.toggle("is-active", state.groupByRun);
  btn.textContent = state.groupByRun ? "按日志显示" : "按ID聚合";
}

function resetDetailPanels() {
  setDetailText(
    state.groupByRun ? "点击左侧任意 ID 查看聚合明细" : "点击左侧任意行查看详情",
  );
}

function refreshRows() {
  const theadTr = document.querySelector(".list thead tr");
  const grid = document.querySelector(".grid");
  if (state.groupByRun) {
    if (theadTr) {
      theadTr.innerHTML = `
        <th style="width: 25%;">游戏编号</th>
        <th style="width: 50%;">会话ID</th>
        <th style="width: 25%;">最新时间</th>
      `;
    }
    if (grid) {
      grid.style.gridTemplateColumns = "minmax(0, 1fr) minmax(0, 2fr)";
    }
    const runs = buildRunRowsFromAggregated(state.latestItems || []);
    byId("total").textContent = `ID聚合数: ${runs.length} / 每页: ${state.pageSize} / 总数: ${state.latestTotal}`;
    renderRunRows(runs);
    renderPager();
    return;
  }
  
  if (theadTr) {
    theadTr.innerHTML = `
      <th style="width: 12%;">游戏编号</th>
      <th style="width: 15%;">会话ID</th>
      <th style="width: 15%;">消息ID</th>
      <th style="width: 40%;">展开事件</th>
      <th style="width: 18%;">时间</th>
    `;
  }
  if (grid) {
    grid.style.gridTemplateColumns = "minmax(0, 1.6fr) minmax(0, 1fr)";
  }
  
  byId("total").textContent = `总数: ${state.latestTotal}`;
  renderRows(state.latestItems || []);
  renderPager();
}

function buildRunRowsFromAggregated(aggregatedItems) {
  const rows = [];
  for (const g of (aggregatedItems || [])) {
    const topApps = (g.apps || []).slice(0, 2);
    const appSegment = topApps.join(",") || "mixed";
    const durationMs = g.duration_ms || 0;
    const density = [`${g.event_count}条`, `耗时 ${fmtDuration(durationMs)}`];
    if (g.error_count) density.push(`错误 ${g.error_count}`);
    if (g.warn_count) density.push(`告警 ${g.warn_count}`);
    rows.push({
      key: `session:${g.id}`,
      ts_ms: g.latest_ts_ms,
      level: g.error_count > 0 ? "ERROR" : (g.warn_count > 0 ? "WARN" : "INFO"),
      name: `run.${appSegment}`,
      message: density.join(" | "),
      trace_id: "",
      run_id: g.id,
      run_kind: "session",
      start_ms: g.earliest_ts_ms,
      end_ms: g.latest_ts_ms,
      duration_ms: durationMs,
      event_count: g.event_count,
      error_count: g.error_count,
      warn_count: g.warn_count,
      level_dist: {},
      top_names: [],
      sample_messages: [],
      apps: topApps,
      trace_cell: g.id,
      events: g.events || [],
    });
  }
  return rows;
}

window.goPage = function(page) {
  if (page < 1 || page > state.totalPages) return;
  state.page = page;
  runSearch();
};

function renderPager() {
  const bar = byId("pagerBar");
  const info = byId("pagerInfo");
  const controls = byId("pagerControls");
  if (!bar || !info || !controls) return;

  const total = state.totalPages;
  if (total <= 1 && (state.latestItems || []).length === 0) {
    bar.style.display = "none";
    return;
  }
  bar.style.display = "flex";

  if (total === 0) {
    info.textContent = "没有数据";
    controls.innerHTML = "";
    return;
  }

  const start = (state.page - 1) * state.pageSize + 1;
  const end = Math.min(state.page * state.pageSize, state.latestTotal);
  info.textContent = `显示 ${start}-${end}，共 ${state.latestTotal} 条`;

  let html = "";
  html += `<button class="nav-btn" onclick="goPage(${state.page - 1})"${state.page <= 1 ? " disabled" : ""}>上一页</button>`;

  const maxButtons = 5;
  let firstPage = Math.max(1, state.page - Math.floor(maxButtons / 2));
  let lastPage = Math.min(total, firstPage + maxButtons - 1);
  if (lastPage - firstPage < maxButtons - 1) {
    firstPage = Math.max(1, lastPage - maxButtons + 1);
  }

  if (firstPage > 1) {
    html += `<button onclick="goPage(1)">1</button>`;
    if (firstPage > 2) html += `<button disabled>...</button>`;
  }

  for (let p = firstPage; p <= lastPage; p++) {
    if (p === state.page) {
      html += `<button class="active">${p}</button>`;
    } else {
      html += `<button onclick="goPage(${p})">${p}</button>`;
    }
  }

  if (lastPage < total) {
    if (lastPage < total - 1) html += `<button disabled>...</button>`;
    html += `<button onclick="goPage(${total})">${total}</button>`;
  }

  html += `<button class="nav-btn" onclick="goPage(${state.page + 1})"${state.page >= total ? " disabled" : ""}>下一页</button>`;

  html += `<span class="page-jump">跳至 <input type="number" id="pageJumpInput" min="1" max="${total}" value="${state.page}" onkeydown="if(event.key==='Enter')goPage(parseInt(this.value)||1)" /> 页</span>`;

  controls.innerHTML = html;
}

function toggleRunMode() {
  state.groupByRun = !state.groupByRun;
  state.page = 1;
  state.selected = null;
  state.selectedGroup = null;
  setActiveRow(null);
  resetDetailPanels();
  syncRunModeButton();
  runSearch();
  showToast(state.groupByRun ? "已切换到 ID 聚合视图" : "已切换到原始日志视图", "success");
}

function fmtSize(n) {
  if (!n && n !== 0) return "-";
  const units = ["B", "KB", "MB", "GB"];
  let val = n;
  let i = 0;
  while (val >= 1024 && i < units.length - 1) {
    val /= 1024;
    i += 1;
  }
  return `${val.toFixed(i === 0 ? 0 : 2)} ${units[i]}`;
}

async function loadStats() {
  try {
    const s = await api("./v1/stats");
    byId("sTotal").textContent = String(s.total_events ?? "-");
    byId("sSize").textContent = fmtSize(s.db_size_bytes);
    byId("sNewest").textContent = s.newest_ts_ms ? fmtTs(s.newest_ts_ms) : "-";
  } catch (_) {}
}

async function runSearch(isSilent = false) {
  if (!isSilent) setLoading(true);
  try {
    const params = new URLSearchParams();
    const q = byId("q").value.trim();
    const sessionId = byId("sessionId").value.trim();
    const startTs = byId("startTs").value;
    const endTs = byId("endTs").value;
    
    if (q) params.set("q", q);
    if (sessionId) params.set("session_id", sessionId);
    if (startTs) params.set("start_ms", new Date(startTs).getTime());
    if (endTs) params.set("end_ms", new Date(endTs).getTime());

    if (state.groupByRun) {
      params.set("page", String(state.page));
      params.set("page_size", String(state.pageSize));
      const data = await api(`./v1/events/aggregated?${params.toString()}`);
      state.latestItems = Array.isArray(data.items) ? data.items : [];
      state.latestTotal = Number(data.total || 0);
      state.totalPages = Number(data.total_pages || 1);
    } else {
      params.set("limit", String(state.pageSize));
      params.set("offset", String((state.page - 1) * state.pageSize));
      const data = await api(`./v1/events?${params.toString()}`);
      state.latestItems = Array.isArray(data.events) ? data.events : (Array.isArray(data.items) ? data.items : []);
      state.latestTotal = Number(data.total || 0);
      state.totalPages = Math.max(1, Math.ceil(state.latestTotal / state.pageSize));
    }
    
    if (!isSilent) {
      state.selected = null;
      state.selectedGroup = null;
      setActiveRow(null);
      resetDetailPanels();
    }
    
    syncRunModeButton();
    refreshRows();
    loadStats();
  } catch (e) {
    if (!isSilent) {
      setDetailText(`查询失败:\n${String(e)}`);
      showToast("查询失败，请检查 API Key 或网络", "error");
    }
  } finally {
    if (!isSilent) setLoading(false);
  }
}

let autoRefreshTimer = null;
function toggleAutoRefresh() {
  const cb = byId("autoRefreshCb");
  if (cb && cb.checked) {
    if (!autoRefreshTimer) {
      autoRefreshTimer = setInterval(() => {
        runSearch(true);
      }, 5000);
      showToast("已开启自动刷新", "success");
    }
  } else {
    if (autoRefreshTimer) {
      clearInterval(autoRefreshTimer);
      autoRefreshTimer = null;
      showToast("已关闭自动刷新", "success");
    }
  }
}

const autoRefreshCb = byId("autoRefreshCb");
if (autoRefreshCb) {
  autoRefreshCb.addEventListener("change", toggleAutoRefresh);
}

runSearch();
