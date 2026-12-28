"use strict";

const STATE_LABELS = {
  INGESTING: "取込中", EXTRACTING_RULES: "ルール抽出中", AWAITING_APPROVAL: "承認待ち",
  GENERATING_CQ: "CQ生成中", DEFINING_TERMS: "用語定義中", DESIGNING_ONTOLOGY: "オントロジー設計中",
  GENERATING_SPARQL: "SPARQL生成中", VALIDATING: "検証中", REPAIRING: "修復中",
  AUDITING_FIDELITY: "忠実性監査中", COMPLETED: "完了", FAILED: "失敗", NEEDS_REVIEW: "確認が必要",
};
const VIEW_GROUPS = {
  INGESTING: "running", EXTRACTING_RULES: "running", GENERATING_CQ: "running", DEFINING_TERMS: "running",
  DESIGNING_ONTOLOGY: "running", GENERATING_SPARQL: "running", VALIDATING: "running", REPAIRING: "running",
  AUDITING_FIDELITY: "running", AWAITING_APPROVAL: "awaiting", NEEDS_REVIEW: "needs-review",
  FAILED: "failed", COMPLETED: "completed",
};
const STEP_LABELS = ["取込", "ルール抽出", "承認", "CQ生成", "用語定義", "オントロジー設計", "SPARQL生成", "検証・修復", "忠実性監査", "レポート"];
const STEP_INDEX = {
  INGESTING: 0, EXTRACTING_RULES: 1, AWAITING_APPROVAL: 2, GENERATING_CQ: 3, DEFINING_TERMS: 4,
  DESIGNING_ONTOLOGY: 5, GENERATING_SPARQL: 6, VALIDATING: 7, REPAIRING: 7, AUDITING_FIDELITY: 8,
  COMPLETED: 9, FAILED: 9, NEEDS_REVIEW: 9,
};
const TERMINAL = new Set(["COMPLETED", "FAILED", "NEEDS_REVIEW"]);
const TAB_BODIES = {
  overview: "tab-overview-body", rules: "tab-rules-body", cqs: "tab-cqs-body", glossary: "tab-glossary-body",
  ontology: "tab-ontology-body", sparql: "tab-sparql-body", validation: "tab-validation-body",
  fidelity: "tab-fidelity-body", report: "tab-report-body", chat: "tab-chat-body",
};
const TAB_ARTIFACT_KEYS = {
  rules: ["rules"], cqs: ["cqs"], glossary: ["glossary"], ontology: ["assertions", "ttl"],
  sparql: ["queries"], validation: ["validation"], fidelity: ["fidelity"], report: ["report"],
};
const CHAT_STATES = new Set(["COMPLETED", "NEEDS_REVIEW"]);
const CHAT_TARGET_LABELS = { rules: "ルール", cqs: "CQ", glossary: "用語集", ontology: "オントロジー", queries: "SPARQL" };
const CHAT_STATUS_LABELS = { pending: "承認待ち", applied: "反映済み", failed: "失敗（復元済み）", rejected: "破棄済み" };

const el = (id) => document.getElementById(id);
const attentionListEl = el("attention-list");
const runListEl = el("run-list");
const detailEmptyEl = el("detail-empty");
const detailContentEl = el("detail-content");
const detailTitleEl = el("detail-title");
const detailStatusEl = el("detail-status");
const stepperEl = el("stepper");
const resumeBtn = el("resume-btn");
const reportBtn = el("report-btn");
const ttlLinkEl = el("ttl-link");
const reportLinkEl = el("report-link");
const actionErrorEl = el("action-error");
const approvalPanelEl = el("approval-panel");
const approvalBodyEl = el("approval-body");
const approvalErrorEl = el("approval-error");
const approveUnspecifiedBtn = el("approve-unspecified-btn");
const approveIndividualBtn = el("approve-individual-btn");
const eventsEl = el("events");
const newRunBtn = el("new-run-btn");
const newRunDialog = el("new-run-dialog");
const newRunForm = el("new-run-form");
const fileInputEl = el("upload-file");
const thinkingSelectEl = el("thinking-select");
const newRunErrorEl = el("new-run-error");
const newRunSubmitBtn = el("new-run-submit");
const newRunCancelBtn = el("new-run-cancel");

let runs = [];
let selectedRunId = null;
let detail = null;
let activeRunId = null;
let activeTab = "overview";
let detailLoading = false;
let detailReloadPending = false;
let submittingNewRun = false;
let approvalBusy = false;
let actionBusy = false;
let actionErrorText = "";
let approvalErrorText = "";
let reportProbeFor = null;
let reportPresent = false;
let lastDetailKey = null;
let lastEventsKey = null;
let lastRunsKey = null;
let sparqlRequestSeq = 0;
let chatBusy = false;
let chatApplyPid = null;
let chatErrorText = "";
let chatDraft = "";
const artifactCache = new Map();
const approvalDrafts = new Map();

function isRecord(value) {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function formatCell(value) {
  if (value === null || value === undefined) return "";
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  return JSON.stringify(value);
}

function createEl(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function missingEl(text) {
  return createEl("div", "empty", text || "まだありません");
}

function errorMessage(error) {
  return error instanceof Error ? error.message : String(error);
}

async function getJson(path) {
  const response = await fetch(path);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
  return data;
}

async function postJson(path, body) {
  const response = await fetch(path, {
    method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body || {}),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
  return data;
}

function artifactUrl(runId, key) {
  return `/api/runs/${encodeURIComponent(runId)}/artifact/${encodeURIComponent(key)}`;
}

function invalidateArtifact(runId, key) {
  artifactCache.delete(`${runId}:${key}`);
}

function loadArtifact(runId, key) {
  const cacheKey = `${runId}:${key}`;
  if (artifactCache.has(cacheKey)) return artifactCache.get(cacheKey);
  const promise = (async () => {
    const response = await fetch(artifactUrl(runId, key));
    if (response.status === 404) return null;
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return response.text();
  })();
  artifactCache.set(cacheKey, promise);
  promise.catch(() => artifactCache.delete(cacheKey));
  return promise;
}

async function loadJsonArtifact(runId, key) {
  const text = await loadArtifact(runId, key);
  return text === null ? null : JSON.parse(text);
}

function viewGroupOf(status) {
  return VIEW_GROUPS[status] || "running";
}

function statusBadge(status) {
  const badge = createEl("span", `badge view-${viewGroupOf(status)}`);
  badge.append(document.createTextNode(STATE_LABELS[status] || status));
  badge.append(createEl("span", "code", status));
  return badge;
}

function isTerminal(status) {
  return TERMINAL.has(status);
}

function isAttentionRun(run) {
  const group = viewGroupOf(run.status);
  return group === "awaiting" || group === "needs-review" || group === "failed";
}

function unionColumns(rows) {
  const columns = [];
  for (const row of rows) {
    if (!isRecord(row)) continue;
    for (const key of Object.keys(row)) {
      if (!columns.includes(key)) columns.push(key);
    }
  }
  return columns;
}

function renderJsonPre(container, data) {
  container.append(createEl("pre", "text-block", JSON.stringify(data, null, 2)));
}

function renderArrayTable(container, data, options) {
  const opts = options || {};
  if (!Array.isArray(data)) {
    renderJsonPre(container, data);
    return;
  }
  if (data.length === 0) {
    container.append(missingEl());
    return;
  }
  const columns = opts.columns || unionColumns(data);
  if (columns.length === 0) {
    renderJsonPre(container, data);
    return;
  }
  const wrap = createEl("div", "table-wrap");
  const table = document.createElement("table");
  const headRow = document.createElement("tr");
  for (const col of columns) headRow.append(createEl("th", "", col));
  const thead = document.createElement("thead");
  thead.append(headRow);
  table.append(thead);
  const tbody = document.createElement("tbody");
  for (const row of data) tbody.append(tableRowEl(row, columns, opts));
  table.append(tbody);
  wrap.append(table);
  container.append(wrap);
}

function tableRowEl(row, columns, opts) {
  const tr = document.createElement("tr");
  if (opts.onRow) {
    tr.className = "clickable";
    tr.addEventListener("click", () => opts.onRow(row));
  }
  for (const col of columns) {
    const value = isRecord(row) ? row[col] : row;
    tr.append(createEl("td", "", formatCell(value)));
  }
  return tr;
}

function appendKvTable(container, rows) {
  const wrap = createEl("div", "table-wrap");
  const table = createEl("table", "kv-table");
  const tbody = document.createElement("tbody");
  for (const [label, value] of rows) {
    const tr = document.createElement("tr");
    tr.append(createEl("th", "", label));
    tr.append(createEl("td", "", formatCell(value)));
    tbody.append(tr);
  }
  table.append(tbody);
  wrap.append(table);
  container.append(wrap);
}

function renderStepper(status) {
  stepperEl.replaceChildren();
  const current = STEP_INDEX[status] !== undefined ? STEP_INDEX[status] : 9;
  STEP_LABELS.forEach((label, index) => {
    const li = createEl("li", "", label);
    if (status === "COMPLETED" || index < current) li.classList.add("done");
    if (index === current && status !== "COMPLETED") li.classList.add("current");
    stepperEl.append(li);
  });
}

function refreshReportButton() {
  const manifest = detail && detail.manifest;
  const terminal = manifest ? isTerminal(manifest.status) : false;
  const hasReport = manifest ? reportProbeFor === manifest.run_id && reportPresent : false;
  reportBtn.hidden = !(terminal || hasReport);
  reportBtn.disabled = actionBusy || activeRunId !== null;
}

function renderActions(manifest, active) {
  resumeBtn.hidden = isTerminal(manifest.status) || active;
  resumeBtn.disabled = actionBusy || activeRunId !== null;
  actionErrorEl.textContent = actionErrorText;
  actionErrorEl.hidden = actionErrorText === "";
  refreshReportButton();
}

function updateDownloadLinks(runId) {
  const probes = [["ttl", ttlLinkEl], ["report", reportLinkEl]];
  for (const [key, link] of probes) {
    invalidateArtifact(runId, key);
    loadArtifact(runId, key).then((text) => {
      if (selectedRunId !== runId) return;
      link.hidden = text === null;
      if (text !== null) link.href = artifactUrl(runId, key);
      if (key === "report") {
        reportProbeFor = runId;
        reportPresent = text !== null;
        refreshReportButton();
      }
    }).catch(() => {
      if (selectedRunId === runId) link.hidden = true;
    });
  }
}

function eventSummaryText(event) {
  const parts = [];
  for (const key of ["stage", "status", "verb", "message", "agent", "iteration", "passed"]) {
    if (event[key] !== undefined) parts.push(`${key}=${formatCell(event[key])}`);
  }
  return parts.join(" ");
}

function eventEl(event) {
  const item = createEl("div", "event-item");
  const head = createEl("div", "event-head");
  head.append(createEl("span", "event-time", `${formatCell(event.ts)} `));
  head.append(document.createTextNode(formatCell(event.kind)));
  item.append(head);
  const summary = eventSummaryText(event);
  if (summary !== "") item.append(createEl("div", "event-summary", summary));
  return item;
}

function renderEvents(events) {
  const key = JSON.stringify(events);
  if (key === lastEventsKey) return;
  lastEventsKey = key;
  eventsEl.replaceChildren();
  const list = Array.isArray(events) ? events : [];
  if (list.length === 0) {
    eventsEl.append(createEl("div", "event-item", "イベントはまだありません"));
    return;
  }
  for (const event of [...list].reverse()) {
    if (isRecord(event)) eventsEl.append(eventEl(event));
  }
}

function runItemEl(run) {
  const button = createEl("button", "run-item");
  button.type = "button";
  button.dataset.runId = run.run_id;
  if (run.run_id === selectedRunId) button.classList.add("selected");
  button.append(createEl("span", "run-id", run.run_id));
  button.append(statusBadge(run.status));
  return button;
}

function fillRunList(container, items) {
  container.replaceChildren();
  if (items.length === 0) {
    container.append(createEl("div", "list-empty", "実行はありません"));
    return;
  }
  for (const run of items) container.append(runItemEl(run));
}

function renderRunLists() {
  const key = JSON.stringify({ runs, selected: selectedRunId, activeRunId });
  if (key === lastRunsKey) return;
  lastRunsKey = key;
  fillRunList(attentionListEl, runs.filter(isAttentionRun));
  fillRunList(runListEl, runs.filter((run) => !isAttentionRun(run)));
}

function refreshNewRunButton() {
  newRunBtn.disabled = activeRunId !== null || submittingNewRun;
}

function isTypingInApproval() {
  const active = document.activeElement;
  return active instanceof HTMLTextAreaElement && approvalPanelEl.contains(active);
}

function isCurrent(runId, tab) {
  return selectedRunId === runId && activeTab === tab;
}

function tabBodyEl(tab) {
  return el(TAB_BODIES[tab]);
}

async function renderOverviewTab(container, manifest) {
  const retry = isRecord(manifest.retry) ? manifest.retry : {};
  const approval = isRecord(manifest.approval) ? manifest.approval : {};
  const artifacts = isRecord(manifest.artifacts) ? manifest.artifacts : {};
  const artifactText = Object.entries(artifacts).map(([k, v]) => `${k}: ${formatCell(v)}`).join("\n");
  appendKvTable(container, [
    ["run_id", manifest.run_id], ["ステータス", `${STATE_LABELS[manifest.status] || manifest.status} (${formatCell(manifest.status)})`],
    ["current_stage", manifest.current_stage], ["pipeline_version", manifest.pipeline_version],
    ["approval.status", approval.status], ["approval.approved_at", approval.approved_at || ""],
    ["attempts", `${formatCell(retry.attempts)} / ${formatCell(retry.max_attempts)}`],
    ["audit_attempts", `${formatCell(retry.audit_attempts)} / ${formatCell(retry.max_audit_attempts)}`],
    ["retry.failures", JSON.stringify(retry.failures || {})], ["retry.context", retry.context || ""],
    ["last_error", manifest.last_error || "—"], ["artifact_keys", Object.keys(artifacts).join(", ")],
    ["artifacts", artifactText],
  ]);
}

async function renderGenericJsonTab(container, runId, key, tab) {
  const text = await loadArtifact(runId, key);
  if (!isCurrent(runId, tab)) return;
  if (text === null) {
    container.append(missingEl());
    return;
  }
  renderArrayTable(container, JSON.parse(text));
}

async function renderOntologyTab(container, runId) {
  const [assertionsText, ttlText] = await Promise.all([loadArtifact(runId, "assertions"), loadArtifact(runId, "ttl")]);
  if (!isCurrent(runId, "ontology")) return;
  if (assertionsText === null && ttlText === null) {
    container.append(missingEl());
    return;
  }
  if (assertionsText !== null) {
    container.append(createEl("h3", "section-title", "公理（assertions）"));
    renderArrayTable(container, JSON.parse(assertionsText));
  }
  container.append(createEl("h3", "section-title", "TTL"));
  container.append(createEl("pre", "text-block", ttlText === null ? "まだありません" : ttlText));
}

function sparqlNameOf(row) {
  if (!isRecord(row)) return null;
  if (typeof row.file === "string" && row.file !== "") return row.file.split("/").pop();
  if (typeof row.cq_id === "string" && row.cq_id !== "") return `${row.cq_id}.rq`;
  return null;
}

async function loadSparqlText(runId, row, pre) {
  const name = sparqlNameOf(row);
  const seq = ++sparqlRequestSeq;
  if (!name) {
    pre.textContent = "まだありません";
    return;
  }
  const response = await fetch(`/api/runs/${encodeURIComponent(runId)}/sparql/${encodeURIComponent(name)}`);
  if (seq !== sparqlRequestSeq || selectedRunId !== runId) return;
  pre.textContent = response.status === 404 ? "まだありません" : await response.text();
}

async function renderSparqlTab(container, runId) {
  const data = await loadJsonArtifact(runId, "queries");
  if (!isCurrent(runId, "sparql")) return;
  if (data === null) {
    container.append(missingEl());
    return;
  }
  if (!Array.isArray(data)) {
    renderJsonPre(container, data);
    return;
  }
  const pre = createEl("pre", "text-block", "クエリを選択してください");
  const columns = unionColumns(data).filter((col) => col !== "sparql");
  renderArrayTable(container, data, { columns, onRow: (row) => { void loadSparqlText(runId, row, pre); } });
  container.append(createEl("h3", "section-title", "SPARQL"));
  container.append(pre);
}

function countWhere(rows, predicate) {
  return rows.filter(predicate).length;
}

async function renderValidationTab(container, runId) {
  const data = await loadJsonArtifact(runId, "validation");
  if (!isCurrent(runId, "validation")) return;
  if (data === null) {
    container.append(missingEl());
    return;
  }
  if (!isRecord(data)) {
    renderJsonPre(container, data);
    return;
  }
  const results = Array.isArray(data.results) ? data.results : [];
  appendKvTable(container, [
    ["passed", formatCell(data.passed)], ["iteration", formatCell(data.iteration)],
    ["results", String(results.length)], ["PASSED", String(countWhere(results, (r) => isRecord(r) && r.status === "PASSED"))],
    ["FAILED", String(countWhere(results, (r) => isRecord(r) && r.status !== "PASSED"))],
  ]);
  if (results.length > 0) {
    container.append(createEl("h3", "section-title", "検証結果"));
    renderArrayTable(container, results);
  }
}

async function renderFidelityTab(container, runId) {
  const data = await loadJsonArtifact(runId, "fidelity");
  if (!isCurrent(runId, "fidelity")) return;
  if (data === null) {
    container.append(missingEl());
    return;
  }
  if (!isRecord(data)) {
    renderJsonPre(container, data);
    return;
  }
  const findings = Array.isArray(data.findings) ? data.findings : [];
  appendKvTable(container, [["passed", formatCell(data.passed)], ["findings", String(findings.length)]]);
  if (findings.length > 0) {
    container.append(createEl("h3", "section-title", "指摘"));
    const preferred = ["finding_id", "kind", "affected_artifact", "affected", "detail", "message"];
    const columns = preferred.filter((col) => findings.some((f) => isRecord(f) && col in f));
    renderArrayTable(container, findings, columns.length > 0 ? { columns } : {});
  }
}

async function renderReportTab(container, runId) {
  const text = await loadArtifact(runId, "report");
  if (!isCurrent(runId, "report")) return;
  if (text === null) {
    container.append(missingEl());
    return;
  }
  container.append(createEl("pre", "text-block", text));
}

function chatRoleLabel(message) {
  if (message.role === "user") return "ユーザー";
  if (message.role === "assistant") return "アシスタント";
  return "システム";
}

function chatMessageEl(message) {
  const role = typeof message.role === "string" ? message.role : "system";
  const wrap = createEl("div", `chat-msg chat-${role}`);
  wrap.append(createEl("div", "chat-msg-head", `${chatRoleLabel(message)} ${formatCell(message.ts)}`));
  if (message.text !== undefined) wrap.append(createEl("div", "chat-msg-body", formatCell(message.text)));
  return wrap;
}

function chatVisibleMessages(messages) {
  const list = (Array.isArray(messages) ? messages : []).filter((m) => isRecord(m) && m.kind === "message");
  if (chatErrorText !== "") list.push({ role: "system", text: chatErrorText });
  return list;
}

function renderChatMessages(container, messages) {
  const wrap = createEl("div", "chat-messages");
  const list = chatVisibleMessages(messages);
  if (list.length === 0) wrap.append(missingEl("メッセージはまだありません"));
  for (const message of list) wrap.append(chatMessageEl(message));
  container.append(wrap);
}

function targetLabel(target) {
  return CHAT_TARGET_LABELS[target] || formatCell(target);
}

function proposalStatusLine(proposal) {
  const status = CHAT_STATUS_LABELS[proposal.status] || formatCell(proposal.status);
  return createEl("p", "proposal-status", `${formatCell(proposal.proposal_id)} ${targetLabel(proposal.target)} ${status}`);
}

function proposalApplyBtn(runId, proposal) {
  const btn = createEl("button", "primary", chatApplyPid === proposal.proposal_id ? "検証を再実行中です…" : "反映して検証を再実行する");
  btn.type = "button";
  btn.disabled = chatBusy || chatApplyPid !== null;
  btn.addEventListener("click", () => { void postProposalAction(runId, proposal.proposal_id, "apply"); });
  return btn;
}

function proposalRejectBtn(runId, proposal) {
  const btn = createEl("button", "", "破棄する");
  btn.type = "button";
  btn.disabled = chatBusy || chatApplyPid !== null;
  btn.addEventListener("click", () => { void postProposalAction(runId, proposal.proposal_id, "reject"); });
  return btn;
}

function proposalCardEl(runId, proposal) {
  const card = createEl("div", "proposal-card");
  card.append(createEl("h4", "", `${formatCell(proposal.proposal_id)} ${targetLabel(proposal.target)}`));
  card.append(createEl("p", "proposal-summary", formatCell(proposal.summary)));
  card.append(createEl("p", "proposal-instruction", formatCell(proposal.instruction)));
  const actions = createEl("div", "proposal-actions");
  actions.append(proposalApplyBtn(runId, proposal));
  actions.append(proposalRejectBtn(runId, proposal));
  card.append(actions);
  return card;
}

function renderProposals(container, runId, proposals) {
  const list = (Array.isArray(proposals) ? proposals : []).filter(isRecord);
  container.append(createEl("h3", "section-title", "修正提案"));
  if (list.length === 0) {
    container.append(missingEl("提案はまだありません"));
    return;
  }
  for (const proposal of list) container.append(proposal.status === "pending" ? proposalCardEl(runId, proposal) : proposalStatusLine(proposal));
}

function chatTextarea() {
  const textarea = document.createElement("textarea");
  textarea.id = "chat-input";
  textarea.rows = 3;
  textarea.placeholder = "runの内容について質問する、または修正指示を入力してください";
  textarea.value = chatDraft;
  textarea.disabled = chatBusy;
  textarea.addEventListener("input", () => { chatDraft = textarea.value; });
  return textarea;
}

function chatInputRow(runId) {
  const textarea = chatTextarea();
  const sendBtn = createEl("button", "primary", chatBusy ? "送信中…" : "送信");
  sendBtn.type = "button";
  sendBtn.disabled = chatBusy;
  sendBtn.addEventListener("click", () => { void sendChatMessage(runId, textarea.value); });
  const row = createEl("div", "chat-input-row");
  row.append(textarea);
  row.append(sendBtn);
  return row;
}

function renderChatGating(container, runId, manifest, data) {
  if (!manifest || !CHAT_STATES.has(manifest.status)) {
    container.append(createEl("p", "empty-note", "この状態のrunではチャットと修正は使えません"));
    return;
  }
  renderProposals(container, runId, data.proposals);
  if (chatBusy) container.append(createEl("p", "chat-busy", "アシスタントが応答を生成中…"));
  container.append(chatInputRow(runId));
}

function renderChatPanel(container, runId, manifest, data) {
  renderChatMessages(container, data.messages);
  renderChatGating(container, runId, manifest, data);
}

async function renderChatTab(container, runId, manifest) {
  const data = await getJson(`/api/runs/${encodeURIComponent(runId)}/chat`);
  if (!isCurrent(runId, "chat")) return;
  renderChatPanel(container, runId, manifest, data);
}

async function refreshChatPanel(runId) {
  if (selectedRunId !== runId || activeTab !== "chat" || !detail) return;
  const container = tabBodyEl("chat");
  try {
    const data = await getJson(`/api/runs/${encodeURIComponent(runId)}/chat`);
    if (selectedRunId !== runId || activeTab !== "chat") return;
    container.replaceChildren();
    renderChatPanel(container, runId, detail.manifest, data);
  } catch (error) {
    chatErrorText = `チャットの読み込みに失敗しました: ${errorMessage(error)}`;
  }
}

async function sendChatMessage(runId, text) {
  if (chatBusy || text.trim() === "") return;
  chatBusy = true;
  chatErrorText = "";
  chatDraft = "";
  await refreshChatPanel(runId);
  try {
    await postJson(`/api/runs/${encodeURIComponent(runId)}/chat`, { message: text.trim() });
  } catch (error) {
    chatErrorText = `送信に失敗しました: ${errorMessage(error)}`;
  }
  chatBusy = false;
  await refreshChatPanel(runId);
}

async function postProposalAction(runId, pid, action) {
  if (chatBusy || chatApplyPid !== null) return;
  chatApplyPid = pid;
  chatErrorText = "";
  await refreshChatPanel(runId);
  try {
    await postJson(`/api/runs/${encodeURIComponent(runId)}/chat/proposals/${encodeURIComponent(pid)}/${action}`, {});
    artifactCache.clear();
  } catch (error) {
    chatErrorText = `${action === "apply" ? "反映" : "破棄"}に失敗しました: ${errorMessage(error)}`;
  }
  chatApplyPid = null;
  await refreshChatPanel(runId);
}

const TAB_RENDERERS = {
  overview: (c, _runId, manifest) => renderOverviewTab(c, manifest),
  rules: (c, runId) => renderGenericJsonTab(c, runId, "rules", "rules"),
  cqs: (c, runId) => renderGenericJsonTab(c, runId, "cqs", "cqs"),
  glossary: (c, runId) => renderGenericJsonTab(c, runId, "glossary", "glossary"),
  ontology: (c, runId) => renderOntologyTab(c, runId),
  sparql: (c, runId) => renderSparqlTab(c, runId),
  validation: (c, runId) => renderValidationTab(c, runId),
  fidelity: (c, runId) => renderFidelityTab(c, runId),
  report: (c, runId) => renderReportTab(c, runId),
  chat: (c, runId, manifest) => renderChatTab(c, runId, manifest),
};

async function renderActiveTab() {
  if (!selectedRunId || !detail) return;
  const container = tabBodyEl(activeTab);
  container.replaceChildren();
  try {
    await TAB_RENDERERS[activeTab](container, selectedRunId, detail.manifest);
  } catch (error) {
    if (selectedRunId && tabBodyEl(activeTab) === container) {
      container.append(createEl("div", "empty", `読み込みに失敗しました: ${errorMessage(error)}`));
    }
  }
}

function updateIndividualApproveBtn() {
  const any = [...approvalBodyEl.querySelectorAll("textarea")].some((t) => t.value.trim() !== "");
  approveIndividualBtn.disabled = approvalBusy || !any;
  approveUnspecifiedBtn.disabled = approvalBusy;
}

function askedItemsOf(review) {
  if (!isRecord(review) || !Array.isArray(review.items)) return [];
  return review.items.filter((item) => isRecord(item) && Array.isArray(item.judgment_questions) && item.judgment_questions.length > 0);
}

function approvalItemEl(item) {
  const itemId = formatCell(item.item_id);
  const wrap = createEl("div", "approval-item");
  wrap.append(createEl("h4", "", `${itemId} ${formatCell(item.summary)}`.trim()));
  for (const question of item.judgment_questions) {
    if (!isRecord(question)) continue;
    wrap.append(createEl("p", "", formatCell(question.question)));
    const interpretations = Array.isArray(question.interpretations) ? question.interpretations : [];
    if (interpretations.length > 0) {
      const ol = document.createElement("ol");
      for (const text of interpretations) ol.append(createEl("li", "", formatCell(text)));
      wrap.append(ol);
    }
  }
  const label = createEl("label", "", "上書き回答（任意）");
  const textarea = document.createElement("textarea");
  textarea.id = `approval-answer-${itemId}`;
  label.htmlFor = textarea.id;
  textarea.rows = 2;
  textarea.placeholder = "UNSPECIFIED";
  textarea.dataset.itemId = itemId;
  textarea.value = approvalDrafts.get(itemId) || "";
  label.append(document.createTextNode(" "));
  wrap.append(label);
  wrap.append(textarea);
  return wrap;
}

async function renderApproval(runId) {
  approvalBodyEl.replaceChildren();
  approvalErrorEl.textContent = approvalErrorText;
  approvalErrorEl.hidden = approvalErrorText === "";
  let text;
  try {
    text = await loadArtifact(runId, "review");
  } catch (error) {
    if (selectedRunId === runId) approvalBodyEl.append(createEl("div", "empty", `読み込みに失敗しました: ${errorMessage(error)}`));
    return;
  }
  if (selectedRunId !== runId) return;
  if (text === null) {
    approvalBodyEl.append(missingEl());
    approveUnspecifiedBtn.disabled = true;
    approveIndividualBtn.disabled = true;
    return;
  }
  let asked;
  try {
    asked = askedItemsOf(JSON.parse(text));
  } catch (error) {
    approvalBodyEl.append(createEl("div", "empty", `読み込みに失敗しました: ${errorMessage(error)}`));
    return;
  }
  if (asked.length === 0) approvalBodyEl.append(createEl("p", "", "確認項目はありません。全件UNSPECIFIEDで承認できます。"));
  for (const item of asked) approvalBodyEl.append(approvalItemEl(item));
  updateIndividualApproveBtn();
}

function renderDetail() {
  if (!detail) return;
  const manifest = detail.manifest;
  const key = JSON.stringify({ manifest, active: detail.active, tab: activeTab });
  if (key === lastDetailKey) {
    renderEvents(detail.events);
    return;
  }
  lastDetailKey = key;
  detailEmptyEl.hidden = true;
  detailContentEl.hidden = false;
  detailTitleEl.textContent = manifest.run_id;
  detailStatusEl.replaceChildren(statusBadge(manifest.status));
  renderStepper(manifest.status);
  renderActions(manifest, detail.active === true);
  ttlLinkEl.href = artifactUrl(manifest.run_id, "ttl");
  reportLinkEl.href = artifactUrl(manifest.run_id, "report");
  const awaiting = manifest.status === "AWAITING_APPROVAL";
  approvalPanelEl.hidden = !awaiting;
  if (!awaiting) approvalDrafts.clear();
  if (awaiting) {
    invalidateArtifact(manifest.run_id, "review");
    if (!isTypingInApproval()) void renderApproval(manifest.run_id);
  }
  for (const key of TAB_ARTIFACT_KEYS[activeTab] || []) invalidateArtifact(manifest.run_id, key);
  renderEvents(detail.events);
  updateDownloadLinks(manifest.run_id);
  void renderActiveTab();
}

function showDetailError(error) {
  detailEmptyEl.textContent = `読み込みに失敗しました: ${errorMessage(error)}`;
  detailEmptyEl.hidden = false;
  detailContentEl.hidden = true;
}

async function fetchDetailOnce() {
  const runId = selectedRunId;
  if (!runId) return;
  try {
    const data = await getJson(`/api/runs/${encodeURIComponent(runId)}`);
    if (selectedRunId !== runId) return;
    detail = data;
    renderDetail();
  } catch (error) {
    if (selectedRunId === runId) showDetailError(error);
  }
}

async function loadDetail() {
  if (detailLoading) {
    detailReloadPending = true;
    return;
  }
  detailLoading = true;
  try {
    do {
      detailReloadPending = false;
      await fetchDetailOnce();
    } while (detailReloadPending && selectedRunId);
  } finally {
    detailLoading = false;
  }
}

async function loadRuns() {
  try {
    const [list, health] = await Promise.all([getJson("/api/runs"), getJson("/api/health")]);
    runs = Array.isArray(list) ? list : [];
    activeRunId = health && health.activeRunId ? health.activeRunId : null;
    renderRunLists();
    refreshNewRunButton();
    refreshReportButton();
    if (!selectedRunId && runs.length > 0) selectRun(runs[0].run_id);
  } catch (error) {
    attentionListEl.replaceChildren(createEl("div", "list-empty", `読み込みに失敗しました: ${errorMessage(error)}`));
  }
}

function selectRun(runId) {
  if (selectedRunId === runId) {
    void loadDetail();
    return;
  }
  selectedRunId = runId;
  detail = null;
  lastDetailKey = null;
  lastEventsKey = null;
  approvalDrafts.clear();
  artifactCache.clear();
  reportProbeFor = null;
  reportPresent = false;
  actionErrorText = "";
  approvalErrorText = "";
  chatDraft = "";
  chatErrorText = "";
  approvalErrorEl.hidden = true;
  eventsEl.replaceChildren();
  renderRunLists();
  void loadDetail();
}

async function reloadAfterAction() {
  void loadRuns();
  await loadDetail();
}

async function postApproval(answers) {
  if (!selectedRunId || approvalBusy) return;
  approvalBusy = true;
  approvalErrorText = "";
  approvalErrorEl.hidden = true;
  updateIndividualApproveBtn();
  const runId = selectedRunId;
  try {
    await postJson(`/api/runs/${encodeURIComponent(runId)}/approve`, { answers });
    approvalDrafts.clear();
    approvalBusy = false;
    updateIndividualApproveBtn();
    await reloadAfterAction();
  } catch (error) {
    approvalBusy = false;
    approvalErrorText = `承認に失敗しました: ${errorMessage(error)}`;
    approvalErrorEl.textContent = approvalErrorText;
    approvalErrorEl.hidden = false;
    updateIndividualApproveBtn();
  }
}

function approveUnspecified() {
  const count = approvalBodyEl.querySelectorAll("textarea").length;
  void postApproval(Array.from({ length: count }, () => ""));
}

function approveIndividual() {
  const answers = [...approvalBodyEl.querySelectorAll("textarea")].map((t) => t.value);
  void postApproval(answers);
}

async function resumeSelected() {
  if (!selectedRunId || actionBusy) return;
  actionBusy = true;
  actionErrorText = "";
  refreshReportButton();
  if (detail) renderActions(detail.manifest, detail.active === true);
  try {
    await postJson(`/api/runs/${encodeURIComponent(selectedRunId)}/resume`, {});
    actionBusy = false;
    await reloadAfterAction();
  } catch (error) {
    actionBusy = false;
    actionErrorText = `再開に失敗しました: ${errorMessage(error)}`;
    if (detail) renderActions(detail.manifest, detail.active === true);
  }
}

async function regenerateReport() {
  if (!selectedRunId || actionBusy) return;
  actionBusy = true;
  actionErrorText = "";
  refreshReportButton();
  if (detail) renderActions(detail.manifest, detail.active === true);
  try {
    await postJson(`/api/runs/${encodeURIComponent(selectedRunId)}/report`, {});
    actionBusy = false;
    await reloadAfterAction();
  } catch (error) {
    actionBusy = false;
    actionErrorText = `レポート再生成に失敗しました: ${errorMessage(error)}`;
    if (detail) renderActions(detail.manifest, detail.active === true);
  }
}

function setActiveTab(tab) {
  activeTab = tab;
  document.querySelectorAll(".tab").forEach((button) => {
    const isActive = button.dataset.tab === tab;
    button.classList.toggle("active", isActive);
    button.setAttribute("aria-selected", isActive ? "true" : "false");
  });
  for (const [name, id] of Object.entries(TAB_BODIES)) el(id).parentElement.hidden = name !== tab;
  if (selectedRunId) {
    for (const key of TAB_ARTIFACT_KEYS[tab] || []) invalidateArtifact(selectedRunId, key);
  }
  void renderActiveTab();
}

function arrayBufferToBase64(buffer) {
  const bytes = new Uint8Array(buffer);
  let binary = "";
  const chunkSize = 0x8000;
  for (let i = 0; i < bytes.length; i += chunkSize) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunkSize));
  }
  return btoa(binary);
}

async function fileToBase64(file) {
  return arrayBufferToBase64(await file.arrayBuffer());
}

function showNewRunError(message) {
  newRunErrorEl.textContent = message;
  newRunErrorEl.hidden = message === "";
}

function openNewRunDialog() {
  showNewRunError("");
  if (typeof newRunDialog.showModal === "function") newRunDialog.showModal();
  else newRunDialog.setAttribute("open", "");
}

function closeNewRunDialog() {
  if (typeof newRunDialog.close === "function") newRunDialog.close();
  else newRunDialog.removeAttribute("open");
}

async function submitNewRun(event) {
  event.preventDefault();
  const file = fileInputEl.files && fileInputEl.files[0];
  if (!file) {
    showNewRunError("ファイルを選択してください。");
    return;
  }
  submittingNewRun = true;
  newRunSubmitBtn.disabled = true;
  refreshNewRunButton();
  showNewRunError("");
  try {
    const contentBase64 = await fileToBase64(file);
    const thinking = thinkingSelectEl.value || "low";
    const data = await postJson("/api/runs", { filename: file.name, contentBase64, thinking });
    closeNewRunDialog();
    newRunForm.reset();
    thinkingSelectEl.value = "low";
    submittingNewRun = false;
    selectRun(String(data.runId));
    void loadRuns();
  } catch (error) {
    submittingNewRun = false;
    showNewRunError(`実行を開始できませんでした: ${errorMessage(error)}`);
  } finally {
    newRunSubmitBtn.disabled = false;
    refreshNewRunButton();
  }
}

function bindEvents() {
  const onListClick = (event) => {
    const target = event.target instanceof Element ? event.target.closest("[data-run-id]") : null;
    if (target) selectRun(target.dataset.runId);
  };
  attentionListEl.addEventListener("click", onListClick);
  runListEl.addEventListener("click", onListClick);
  document.querySelector(".tabs").addEventListener("click", (event) => {
    const target = event.target instanceof Element ? event.target.closest(".tab") : null;
    if (target && target.dataset.tab) setActiveTab(target.dataset.tab);
  });
  approvalPanelEl.addEventListener("input", (event) => {
    const target = event.target;
    if (target instanceof HTMLTextAreaElement && target.dataset.itemId) {
      approvalDrafts.set(target.dataset.itemId, target.value);
      updateIndividualApproveBtn();
    }
  });
  approveUnspecifiedBtn.addEventListener("click", approveUnspecified);
  approveIndividualBtn.addEventListener("click", approveIndividual);
  resumeBtn.addEventListener("click", () => { void resumeSelected(); });
  reportBtn.addEventListener("click", () => { void regenerateReport(); });
  newRunBtn.addEventListener("click", openNewRunDialog);
  newRunCancelBtn.addEventListener("click", closeNewRunDialog);
  newRunForm.addEventListener("submit", (event) => { void submitNewRun(event); });
}

bindEvents();
setActiveTab("overview");
void loadRuns();
setInterval(() => { void loadRuns(); }, 3000);
setInterval(() => { void loadDetail(); }, 2000);
