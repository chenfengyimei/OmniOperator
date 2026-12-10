import {
  BootstrapError,
  ProtocolError,
  RequestError,
  TransportError,
  WorkbenchClient,
  bootstrapLocalToken,
  imagePreview,
  readReadiness,
} from "./api.js?v=20261207w23r1";
import { TOOL_PREFILL, approvalLabel, clearWorkerDetail, readApprovals, runLabels, selectDirectoryFeature, showDirectoryPage, showWorkPage, workTitles } from "./work-pages.js?v=61";
import { demoContents, demoThreads, demoWork, demoWorkspace } from "./demo.js?v=5";
import { featureById, featureForBookmark } from "./feature-directory.js?v=40";
import { mountMediaPage } from "./media-page.js?v=8";
import { mountScheduleHistory } from "./schedule-history.js?v=6";
import { mountDeliveryPage } from "./delivery-page.js?v=6";
import { mountBilibiliRisk } from "./bilibili-risk.js?v=2";
import { mountOwnerPanels } from "./owner-panels.js?v=10";
import { mountProactiveRules } from "./proactive-rules.js?v=1";
import { mountOfflineGuide } from "./offline-guide.js?v=2";
import { mountConfigurationPage } from "./configuration-page.js?v=10";
import { mountTicketPage } from "./ticket-page.js?v=12";
import { mountReviewPage } from "./review-page.js?v=9";

const element = (id) => document.getElementById(id);
const draft = element("draft");
const messages = element("messages");
const threadLog = element("thread-log");
const messageEmpty = element("messages-empty");
const send = element("send");
const settings = element("settings-dialog");
const detail = element("artifact-dialog");
const approvalDialog = element("approval-dialog");
const narrow = matchMedia("(max-width: 900px)");
const ticketPage = mountTicketPage({
  getContext: () => ({ api: client, agentId: connection.agentId, selection, agentName: workspace.name,
    sessionTitle: workspace.sessions.find((item) => item.id === selection?.id)?.title || "未命名会话" }),
  onUnauthorized: expireConnection,
});
const reviewPage = mountReviewPage({
  getContext: () => ({ api: client, agentId: connection.agentId, agentName: workspace.name }),
  onUnauthorized: expireConnection,
});
const mediaPage = mountMediaPage({ getClient: () => client, onUnauthorized: expireConnection });
const scheduleHistory = mountScheduleHistory({
  getClient: () => client, showDialog, onUnauthorized: expireConnection, formatSchedule: schedulePattern,
});
const deliveryPage = mountDeliveryPage({ getClient: () => client, showDialog, onUnauthorized: expireConnection });
const ownerContext = () => ({ api: client, agentId: connection.agentId, sessionId: selection?.id, page });
const offlineGuide = mountOfflineGuide();
const biliRisk = mountBilibiliRisk({ getContext: ownerContext, showDialog, onUnauthorized: expireConnection });
const ownerPanels = mountOwnerPanels({
  getContext: ownerContext, onUnauthorized: expireConnection,
  openQqDelivery(row) {
    deliveryPage.fromBinding(selection?.id, row);
    openWorkPage("deliveries");
  },
  openPublicationDelivery(id) {
    deliveryPage.openRecord(id);
    openWorkPage("deliveries");
  },
  onRotated(token) {
    if (!client || typeof token !== "string" || token.length < 32) return;
    lastToken = token;
    client = client.withOwnerToken(token);
    startEventStream();
  },
});
const configurationPage = mountConfigurationPage({
  getContext: () => ({ api: client, agentId: connection.agentId }),
  onUnauthorized: expireConnection,
  onSettingsSaved: async () => {
    const api = client;
    if (!api) return;
    try {
      const meta = await api.workspace(AbortSignal.timeout(10000));
      if (api !== client) return;
      connection.model = meta.model;
      workspace = { ...workspace, model: meta.model };
      renderSettings(); renderModelBanner(); setSendState();
    } catch { /* 独立配置页已确认写入；主会话摘要下次读取时恢复。 */ }
  },
});

const drafts = new Map();
/** 每个会话待附加的图片记录（object_id/width/height/bytes），只留在内存里。 */
const imageDrafts = new Map();
/** 每个会话的本地发送队列（网络失败时入队，显式重发复用原幂等键），只留在内存里。 */
const sendQueue = new Map();
let queueSending = false;
let eraseTarget = null;
const QUEUE_LIMIT = 20;
const QUEUE_TEXT_LIMIT = 4000;
const positions = new Map();
let conversationFocus = null;
const artifactSelections = new Map();
const uncertainSends = new Map();

const terminalRuns = new Set(["succeeded", "failed", "cancelled", "interrupted"]);
const dateFormat = new Intl.DateTimeFormat("zh-CN", { month: "short", day: "numeric" });
const timeFormat = new Intl.DateTimeFormat("zh-CN", { hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
// The same-origin workbench is served under /workweb/. Any other
// location is the static preview: it serves demo.js only and never calls the API.
const runtime = /^\/workweb(?:\/|$)/.test(location.pathname) ? "instance" : "preview";
const mode = runtime;
const ownerNameKey = "workweb.ownerName";
function readOwnerName() {
  try {
    return (localStorage.getItem(ownerNameKey) || "").trim().slice(0, 20);
  } catch {
    return "";
  }
}
let ownerDisplayName = readOwnerName();
let modelChoices = [];
/** 路由编辑的下拉数据源（含停用配置，与 model-select 用的 modelChoices 分开）。 */
let routingModelChoices = [];
let currentModelId = "";
let modelCreateBusy = false;
let modelProviders = [];
let modelDisableBusy = false;
let modelDisableTarget = null;
let modelEditTarget = null;
/** 编辑保存撞 409 后的输入草稿（按模型 id），重开对话框时还原等核对。 */
const modelDrafts = new Map();
/** 打开编辑对话框时读到的修订号；保存用它，并发推进时如实 409。 */
let modelEditRevision = null;
const blankWorkspace = { name: "", sessions: [], mainId: "", canStart: true, model: null, ownerDisplayName };

let client;
let workspace = blankWorkspace;
let selection;
let artifactRequest;
let receiptCheck;
let connectionAttempt;
let manualStarted = false;
let restoreDrafts = false;
let lastToken = "";
let sending = false;
let sendingSelection;
let page = "conversation";
/** W22–W25 发送前可用工具：请求归属令牌、列表版本、已加载分页与参数草稿表单。 */
const runtimeToolsState = {
  token: 0,
  controller: undefined,
  items: [],
  nextCursor: null,
  busy: false,
  scope: "",
  listVersion: null,
  search: "",
  reloads: 0,
};
const runtimeToolForm = {
  token: 0,
  controller: undefined,
  binding: null,
  fields: [],
  snapshot: null,
  busy: false,
};
const proactiveRules = mountProactiveRules(() => page === "files" ? client : null, expireConnection);
let workRevision = 0;
/** 页头 h1 在主会话里显示的文案：会话标题，或者连接前的「主会话」。 */
let sessionHeadText = "主会话";
/**
 * 页头 h1 的唯一真源。主会话显示会话欢迎语，工具页换成业务标题——
 * 从目录或侧栏进入工作页时，页头先回答「这里是什么」。
 */
function renderSessionHead() {
  document.body.classList.toggle("configuration-view", page === "configurations");
  document.body.classList.toggle("ticket-view", page === "tickets");
  element("session-title").textContent =
    page === "conversation" ? sessionHeadText : (workTitles[page] || "主会话");
  renderDecisionTools(selection);
}
let approvalConfirm = null;
const decisionOperations = new Map();
const clarificationDrafts = new Map();
let decisionGeneration = 0;
let renderedClarification = "";
let renderedClarificationRequest = null;
let renderedClarificationAgent = "";
let bindingBusy = false;
let reviseBusy = false;
let revisionAwaiting = null;
let memoryBusy = false;
let memoryForget = null;
let memorySearchToken = 0;
let memorySelection = new Map();
let memorySource = null;
let memorySourceRows = [];
let memorySourceCursor = null;
let memorySourceToken = 0;
let semanticBusy = false;
let semanticBatches = [];
let semanticCursor = "";
let semanticDetail = null;
let semanticBatchToken = 0;
let semanticIndexCursor = "";
let organizationBusy = false;
let organizationBatches = [];
let organizationCursor = null;
let organizationDetail = null;
let organizationToken = 0;
let organizationDecideTarget = null;
let organizationCancelTarget = null;
let decayBusy = false;
let peopleBusy = false;
let peopleToken = 0;
let peopleRows = [];
let peopleCursor = "";
let peopleSelected = "";
let peopleAccounts = [];
let accountsCursor = "";
let peopleNameDraft = null;
const peopleNameDrafts = new Map();
const peopleDocDrafts = new Map();
let peopleObjects = [];
let peopleDetailRecord = null;
let personaGrowthToken = 0;
let personaGrowthBusy = false;
let reflectionToken = 0;
let reflectionBusy = false;
let reflectionKind = "";
let reflectionSelected = "";
let reflectionDetail = null;
let reflectionPending = [];
let reflectionApproved = [];
let reflectionEditTarget = null;
let reflectionEditDraft = null;
let reflectionRetractTarget = null;
let batchToken = 0;
let batchBusy = false;
let batchRows = [];
let batchCursor = "";
let batchSelected = "";
let batchDetail = null;
let batchCancelTarget = null;
let skillToken = 0;
let skillBusy = false;
let skillRows = [];
let skillCursor = "";
let skillSelected = "";
let skillDetailRow = null;
let skillDirty = false;
let skillSwitchTarget = "";
let skillHistoryRows = [];
let skillHistoryCursor = 0;
let skillHistoryTicket = 0;
let skillConfirm = null;
let skillConfirmDone = false;
let extToken = 0;
let extBusy = false;
let extRows = [];
let extCursor = 0;
let extSelected = "";
let extDetailRow = null;
let extMarketItems = [];
let extMarketSource = "";
let extConfirm = null;
let extConfirmDone = false;
let extActionsRows = [];
let extActionsCursor = "";
let extActionsTicket = 0;
let mcpWorkToken = 0;
let mcpWorkBusy = false;
let mcpWorkRows = [];
let mcpWorkSelected = "";
let mcpWorkDetailRow = null;
let mcpOAuthToken = 0;
const mcpOAuthLinks = new Map();
let mcpActionConfirm = null;
let mcpCatalogRows = [];
let mcpCatalogCursor = null;
let mcpCatalogFingerprint = "";
let mcpCatalogTicket = 0;
const mcpBatchSelection = new Map();
let mcpCallsRows = [];
let mcpCallsCursor = null;
let mcpCallsTicket = 0;
let objectsRows = [];
let objectsCursor = null;
let objectsTicket = 0;
let objectsSelected = "";
let objectsDetailRow = null;
let objectsBusy = false;
let personEraseTarget = null;
let accountBindTarget = null;
let scheduleBusy = false;
let scheduleRows = [];
let scheduleCursor = null;
let scheduleRequest = 0;
let scheduleToggleBusy = false;
let scheduleToggleTarget = null;
let scheduleDeleteBusy = false;
let scheduleDeleteTarget = null;
let scheduleEditTarget = null;
let scheduleOptions = null;
let documentBusy = false;
let documentEdit = null;
let documentReading = null;
let documentForget = null;
let documentReadToken = 0;
let documentReadLatest = null;
let documentHistoryRows = [];
let documentIndexData = null;
let documentSearchToken = 0;
let documentCursor = null;
let documentTotal = 0;
let documentHistoryCursor = null;
const DOCUMENT_LOAD_CAP = 500;
let ticketTimer;
let ticketPollUntil = 0;
let ticketTailUntil = 0;
let stoppingRun = null;
let demoApprovalResolved = false;
let openedPane;
let paneTrigger;
let connection = {
  phase: runtime === "instance" ? "boot" : "preview",
  problem: null,
  agents: [],
  agentId: "",
  model: null,
};

function isReady() {
  return connection.phase === "ready" || connection.phase === "preview";
}

function child(tag, content, className) {
  const node = document.createElement(tag);
  node.textContent = content;
  if (className) node.className = className;
  return node;
}

function sessionIcon(href) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "pane-icon");
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
  use.setAttribute("href", href);
  svg.append(use);
  return svg;
}

/** V2 reads a session by recency, not by an absolute stamp. */
function relTime(value) {
  const then = Date.parse(String(value || ""));
  if (!Number.isFinite(then)) return "";
  const diff = Date.now() - then;
  if (diff < 60_000) return "刚刚";
  if (diff < 3_600_000) return Math.floor(diff / 60_000) + " 分钟前";
  if (diff < 86_400_000) return Math.floor(diff / 3_600_000) + " 小时前";
  if (diff < 172_800_000) return "昨天";
  return Math.floor(diff / 86_400_000) + " 天前";
}

function buttonRow(label, action, selected) {
  const item = child("li", "");
  const control = child("button", label);
  control.type = "button";
  control.setAttribute("aria-pressed", String(selected));
  if (selected) control.setAttribute("aria-current", "true");
  control.addEventListener("click", action);
  item.append(control);
  return item;
}

function bindThemeControls() {
  const group = document.querySelector(".themes");
  if (!group) return;
  const options = [...group.querySelectorAll("[data-theme-choice]")];
  if (!options.length) return;
  const api = window.WorkWebTheme;
  const choose = (choice) => api?.set(choice);
  const system = element("theme-system");
  const render = (pref) => {
    system.setAttribute("aria-pressed", String(api?.pref() === "auto"));
    for (const option of options) {
      const selected = option.dataset.themeChoice === pref;
      option.setAttribute("aria-checked", String(selected));
      option.tabIndex = selected ? 0 : -1;
    }
  };
  system.addEventListener("click", () => choose("auto"));
  for (const option of options) {
    option.addEventListener("click", () => choose(option.dataset.themeChoice));
  }
  group.addEventListener("keydown", (event) => {
    const current = options.indexOf(document.activeElement);
    if (current < 0) return;
    let next;
    if (event.key === "ArrowRight" || event.key === "ArrowDown") next = (current + 1) % options.length;
    else if (event.key === "ArrowLeft" || event.key === "ArrowUp") next = (current - 1 + options.length) % options.length;
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = options.length - 1;
    else return;
    event.preventDefault();
    options[next].focus();
    choose(options[next].dataset.themeChoice);
  });
  document.addEventListener("workweb:theme-change", (event) => render(event.detail.effective));
  render(document.documentElement.getAttribute("data-theme") || "light");
}

function syncPaneVisibility() {
  element("sessions-pane").hidden = narrow.matches && openedPane !== "sessions";
  element("artifacts-pane").hidden = (narrow.matches && openedPane !== "artifacts") ||
    (!narrow.matches && document.body.classList.contains("artifacts-collapsed"));
  element("open-artifacts").setAttribute("aria-expanded", String(!element("artifacts-pane").hidden));
}

function closePane(restore = true) {
  if (!openedPane) return;
  document.body.classList.remove(openedPane + "-open");
  paneTrigger?.setAttribute("aria-expanded", "false");
  element("workspace").inert = false;
  element(openedPane === "sessions" ? "artifacts-pane" : "sessions-pane").inert = false;
  if (restore) paneTrigger?.focus();
  openedPane = null;
  paneTrigger = null;
  syncPaneVisibility();
}

function openPane(name, trigger) {
  if (!narrow.matches) {
    if (name === "artifacts") document.body.classList.toggle("artifacts-collapsed");
    syncPaneVisibility();
    return;
  }
  closePane(false);
  openedPane = name;
  paneTrigger = trigger;
  document.body.classList.add(name + "-open");
  trigger.setAttribute("aria-expanded", "true");
  element("workspace").inert = true;
  element(name === "sessions" ? "artifacts-pane" : "sessions-pane").inert = true;
  syncPaneVisibility();
  element("close-" + name).focus();
}

function showDialog(dialog, trigger) {
  if (dialog.open) return;
  dialog.addEventListener("close", () => {
    if (trigger?.isConnected) trigger.focus();
  }, { once: true });
  dialog.showModal();
}

/* ── Connection lifecycle ───────────────────────────────────────────────
 * One phase drives the capsule, the center gate, the settings summary and
 * the composer. `preview` is a runtime mode, not a connection state. */

const failures = {
  manual: {
    title: "需要手动连接",
    description: "这个实例没有提供本机自动连接，或自动连接被关闭了。用所有者令牌连接；令牌只留在当前页面的内存里。",
    detail: "本机自动连接不可用。",
    action: "连接实例",
  },
  auth: {
    title: "凭据未通过验证",
    description: "令牌可能已经轮换。重新填入所有者令牌后再连接；已读取的内容已经撤下。",
    detail: "服务端拒绝了这次认证。",
    action: "重新填写令牌",
  },
  unreachable: {
    title: "暂时连不上实例",
    description: "实例可能没有启动，或这个页面不是从它的同源入口打开的。确认实例可用后可以重试。",
    detail: "没有收到实例的响应。",
    action: "重试连接",
  },
  expired: {
    title: "连接已失效",
    description: "服务端没有接受当前令牌。重新连接后可以继续；旧内容不会再显示。",
    detail: "这次请求需要重新认证。",
    action: "重新连接",
  },
  startup: {
    title: "实例没有完成启动",
    description: "服务端返回了无法读取的状态。可以重试；如果持续出现，查看实例日志确认启动情况。",
    detail: "读取实例信息时失败。",
    action: "重试连接",
  },
};

function connectionPanel() {
  switch (connection.phase) {
    case "preview":
    case "ready":
      return null;
    case "boot":
    case "connecting":
      return {
        title: "正在连接本机实例",
        description: "打开的是同源联调入口，只读取这个实例里的会话与产物，不会载入演示内容。",
        detail: "正在读取实例信息…",
      };
    case "disconnected":
      return {
        title: "还没有连接实例",
        description: "这是同源联调入口。连接后会读取真实会话、运行和产物；演示内容只在静态预览出现。",
        detail: "",
        action: "连接实例",
      };
    case "needs_agent":
      return {
        title: "实例里还没有 Agent 空间",
        description: "可以直接在这里新建一个空间：全新默认配置，不复制任何现有空间的消息、记忆、模型凭据或权限。",
        detail: "",
        action: "新建空间",
        retry: "重新检查",
      };
    case "failed":
      return failures[connection.problem] || failures.startup;
    default:
      return null;
  }
}

function connectionLabel() {
  if (connection.phase === "preview") return "本地演示";
  if (connection.phase === "ready") return "已连接实例";
  if (connection.phase === "needs_agent") return "等待创建 Agent";
  if (connection.phase === "failed") return "未连接";
  if (connection.phase === "disconnected") return "未连接";
  return "正在连接…";
}

function connectionTone() {
  if (connection.phase === "preview") return "demo";
  if (connection.phase === "ready") return "connected";
  if (connection.phase === "connecting" || connection.phase === "boot") return "connecting";
  if (connection.phase === "needs_agent") return "attention";
  return "offline";
}

function renderConnection() {
  const ready = isReady();
  const directoryOpen = page === "directory";
  const publicPage = directoryOpen || page === "offline";
  document.body.dataset.runtime = runtime;
  document.body.dataset.connection = connection.phase;
  element("workspace").dataset.ready = String(ready);
  const capsule = element("connection-status");
  capsule.textContent = connectionLabel();
  capsule.dataset.state = connectionTone();
  element("connection-view").hidden = ready || publicPage;
  element("session-head").hidden = !ready || page !== "conversation";
  element("conversation-view").hidden = !ready || page !== "conversation";
  element("work-view").hidden = (!ready && !publicPage) || page === "conversation";
  for (const control of document.querySelectorAll("[data-page]")) control.disabled = !ready;
  element("session-search").disabled = !ready;
  element("workspace-persona").textContent = ready ? workspace.name : "本机实例";
  element("session-footer").textContent = ready ? "草稿仅保留在当前页面" : "连接后可读取会话";
  const empty = element("artifact-empty");
  empty.querySelector("p").textContent = ready ? "这段会话还没有产物。" : "还没有连接实例。";
  empty.querySelector("span").textContent = ready ?
    "完成的清单、文档或其他交付物会显示在这里。" : "连接后可以读取这个实例的产物。";
  if (!ready && !publicPage) {
    page = "conversation";
    element("view-location").textContent = "主会话";
    element("artifacts-status").textContent = "";
  }
  renderDirectoryNotice();
  renderConnectionPanel();
  renderSettings();
  setSendState();
}

function renderConnectionPanel() {
  if (page === "offline") return;
  const copy = connectionPanel();
  const panel = element("connection-view");
  if (!copy) return;
  element("connection-title").textContent = copy.title || "";
  element("connection-description").textContent = copy.description || "";
  element("connection-detail").textContent = copy.detail || "";
  const primary = element("connection-action");
  primary.hidden = !copy.action;
  primary.textContent = copy.action || "";
  const retry = element("connection-retry");
  retry.hidden = !copy.retry;
  retry.textContent = copy.retry || "重新检查";
  panel.hidden = false;
}

function setPhase(phase, problem = null) {
  connection.phase = phase;
  connection.problem = problem;
  renderConnection();
  if (phase === "failed" || phase === "disconnected" || phase === "needs_agent") {
    // Put keyboard focus on the one action that can move the gate forward.
    const primary = element("connection-action");
    const target = primary.hidden ? element("connection-retry") : primary;
    if (!settings.open) target.focus({ preventScroll: true });
  }
}

function clearSessionSurface() {
  workspace = blankWorkspace;
  selection = undefined;
  stopTicketPoll();
  resetDecisionSession();
  renderedClarification = "";
  renderedClarificationRequest = null;
  stoppingRun = null;
  demoApprovalResolved = false;
  if (approvalDialog.open) approvalDialog.close();
  notifySession("");
  element("stop").hidden = true;
  element("session-clarification").hidden = true;
  sessionHeadText = "主会话";
  renderSessionHead();
  element("session-ticket").textContent = "";
  element("session-work-meta").hidden = true;
  element("worker-total").hidden = true;
  element("task-total").hidden = true;
  element("session-approval").hidden = true;
  element("approval-count").hidden = true;
  element("session-approval-link").hidden = true;
  element("artifact-list").replaceChildren();
  element("artifact-preview").hidden = true;
  element("artifact-empty").hidden = false;
  element("artifacts-status").textContent = "";
  element("artifacts-status").hidden = true;
  messageEmpty.hidden = false;
  messageEmpty.textContent = "在下方写一条消息，开始会话。";
  imageDrafts.clear();
  renderImageDrafts();
  renderMessages([], false);
  renderSessions();
}

function adoptWorkspace(api, nextWorkspace, { keepDrafts = false } = {}) {
  rememberClarificationDraft();
  closeRuntimeTools();
  if (approvalDialog.open) approvalDialog.close();
  receiptCheck?.abort();
  receiptCheck = undefined;
  selection?.controller.abort();
  artifactRequest?.controller.abort();
  artifactRequest = undefined;
  selection = undefined;
  sending = false;
  sendingSelection = undefined;
  if (!keepDrafts) {
    drafts.clear();
    uncertainSends.clear();
  }
  positions.clear();
  artifactSelections.clear();
  resetCredentialState();
  configurationPage.reset();
  ticketPage.reset();
  reviewPage.reset();
  mediaPage.reset();
  resetScheduleViews();
  deliveryPage.reset();
  ownerPanels.reset();
  biliRisk.reset();
  resetRoutingView();
  client = api;
  workspace = { ...nextWorkspace, ownerDisplayName };
  element("workspace-persona").textContent = workspace.name || "";
  element("session-search").value = "";
  element("session-empty").hidden = true;
  element("artifacts-status").hidden = false;
  page = "conversation";
  element("view-location").textContent = "主会话";
  setPhase(api ? "ready" : "preview");
  startEventStream();
  const preferred = workspace.workflow?.enabled && !workspace.mainId ? undefined :
    workspace.sessions.find((session) => session.id === workspace.mainId) ?? workspace.sessions[0];
  openSession(preferred);
  if (settings.open && client) {
    void loadModelChoices();
    void loadPersona();
    void loadCredentialList();
    void loadRouting();
  }
  applyFeatureFragment();
}

function preserveDraft() {
  if (selection && draft.value.trim()) drafts.set(selection.id, draft.value);
}

function expireConnection() {
  if (mode !== "instance" || !isReady()) return;
  preserveDraft();
  closeRuntimeTools();
  restoreDrafts = true;
  receiptCheck?.abort();
  receiptCheck = undefined;
  selection?.controller.abort();
  artifactRequest?.controller.abort();
  artifactRequest = undefined;
  client = undefined;
  resetCredentialState();
  resetRoutingView({ clearDrafts: true });
  configurationPage.reset({ clearDrafts: true });
  ticketPage.reset({ clearSelections: true });
  reviewPage.reset({ clearDrafts: true });
  mediaPage.reset();
  resetScheduleViews();
  deliveryPage.reset();
  ownerPanels.reset();
  biliRisk.reset();
  clearSemanticState();
  clearOrganizationState();
  clearPeopleState();
  clearPersonaGrowthState();
  clearReflectionState();
  clearReviewBatchState();
  clearSkillState();
  clearExtensionState();
  clearMcpWorkState();
  clearMemorySelection();
  clearMemorySourceState();
  connection.agents = [];
  connection.model = null;
  connection.agentId = "";
  sending = false;
  sendingSelection = undefined;
  clearSessionSurface();
  renderQueue();
  stopEventStream();
  setPhase("failed", "expired");
}

/** 实时事件流的唯一连接：失效通知驱动链路与运行摘要刷新，内容仍走常规查询。 */
let eventStreamCtl = undefined;

function startEventStream() {
  if (!client) return;
  // adoptWorkspace 可能连续发生（自动连接与手动连接各一次）：以最新 client 为准重建流。
  stopEventStream();
  void pumpEventStream(client);
}

function stopEventStream() {
  const previous = eventStreamCtl;
  eventStreamCtl = undefined;
  previous?.controller.abort();
}

/** 流生命周期：每条连接 15s 寿命上限（AbortSignal.timeout 网络层中断，对齐旧工作台 15s 心跳语义）；自然结束立即重连（Last-Event-ID 续位），失败按指数退避。 */
async function pumpEventStream(api, { idleMs = 15000 } = {}) {
  let cursor = "";
  let failures = 0;
  while (client === api) {
    const controller = new AbortController();
    eventStreamCtl = { controller, owner: api };
    try {
      await api.eventStream({
        cursor,
        // 寿命上限走网络层中断：即使响应读取悬挂也会按期重连；stopEventStream 用 controller 并行中断。
        signal: AbortSignal.any([controller.signal, AbortSignal.timeout(idleMs)]),
        onEvent: ({ event, id, data }) => {
          if (event === "history") {
            if (typeof id === "string" && id) cursor = id;
            handleRunNotifications(data, false);
          } else if (event === "reset") {
            cursor = "";
            handleRunNotifications({}, true);
          } else if (event === "unauthenticated") {
            controller.abort();
            expireConnection();
          }
        },
      });
      failures = 0;
    } catch (error) {
      if (client !== api) return;
      if (error instanceof RequestError && error.status === 401) {
        expireConnection();
        return;
      }
      failures += 1;
    }
    if (client !== api) return;
    if (eventStreamCtl?.controller !== controller) return;
    await new Promise((resolve) => setTimeout(resolve, Math.min(8000, 400 * 2 ** failures)));
  }
}

/** 通知处理：命中当前链路的 run 即时刷新；运行摘要（跨会话的 run 列表）随通知刷新。 */
function handleRunNotifications(data, reset) {
  const current = selection;
  if (reset) {
    if (current?.loaded) {
      void loadConversation(current).catch(() => {
        // A reset can race a page reload or session switch; the next render owns the screen.
      });
      void refreshActivitySummary(current).catch(() => {
        // Supplemental work history stays optional during reset races.
      });
    }
    return;
  }
  const runIds = Array.isArray(data?.run_ids) ?
    data.run_ids.filter((runId) => typeof runId === "string" && runId) : [];
  if (!current || !runIds.length) return;
  for (const runId of runIds) {
    const chain = current.chains.get(runId);
    if (chain) void chain.refresh().catch(() => {});
  }
  void refreshActivitySummary(current).catch(() => {});
}

function retryConnection() {
  if (connectionAttempt) return;
  manualStarted = false;
  if (lastToken) void connectWith(lastToken);
  else void bootInstance();
}

function runConnectionPrimary() {
  if (connection.phase === "needs_agent") {
    openAgentNameDialog("create");
    return;
  }
  if (connection.phase === "failed" &&
      (connection.problem === "unreachable" || connection.problem === "startup")) {
    retryConnection();
    return;
  }
  openConnectionDialog({ focusToken: mode === "instance" && !isReady() });
}

async function bootInstance() {
  if (manualStarted) return;
  setPhase("connecting");
  let token;
  try {
    token = await bootstrapLocalToken();
  } catch (error) {
    if (manualStarted) return;
    if (error instanceof BootstrapError) {
      setPhase("failed", error.reason === "unreachable" ? "unreachable" : "manual");
    } else {
      setPhase("failed", "startup");
    }
    return;
  }
  if (manualStarted) return;
  lastToken = token;
  await connectWith(token, { automatic: true });
}

function connectionMessage(error) {
  if (error instanceof RequestError && error.status === 401) return "凭据未通过验证。请检查后再试。";
  if (error instanceof RequestError && error.status === 403) return "这个令牌没有访问该实例的权限。";
  if (error instanceof TransportError) return "暂时无法连接实例。确认实例已启动后再试。";
  if (error?.name === "TimeoutError") return "实例响应超时。确认实例已启动后再试。";
  if (error instanceof ProtocolError) return "实例返回了无法读取的响应。刷新或重试后再看。";
  return "暂时无法连接实例。";
}

async function connectWith(token, { automatic = false } = {}) {
  if (connectionAttempt) return false;
  const attempt = connectionAttempt = new AbortController();
  const hadWorkspace = isReady();
  const api = new WorkbenchClient(token);
  if (!hadWorkspace) setPhase("connecting");
  const signal = () => AbortSignal.any([attempt.signal, AbortSignal.timeout(15000)]);
  try {
    await api.version(signal());
    const agents = await api.agents(signal());
    if (attempt.signal.aborted) return false;
    lastToken = token;
    if (!agents.length) {
      connection.agents = [];
      connection.agentId = "";
      connection.model = null;
      // A late automatic bootstrap must not close settings that the owner
      // has just opened. Explicit submission may reveal the create-space path.
      if (!automatic) settings.close();
      setPhase("needs_agent");
      return false;
    }
    const chosen = agents.find((agent) => agent.id === connection.agentId) ?? agents[0];
    api.select(chosen);
    const meta = await api.workspace(signal());
    if (attempt.signal.aborted) return false;
    configurationPage.reset({ clearDrafts: true });
    ticketPage.reset({ clearSelections: true });
    reviewPage.reset({ clearDrafts: true });
    mediaPage.reset();
    resetScheduleViews();
    deliveryPage.reset();
    ownerPanels.reset();
    biliRisk.reset();
    clearSemanticState();
    clearOrganizationState();
    clearPeopleState();
    clearPersonaGrowthState();
    clearReflectionState();
    clearReviewBatchState();
  clearSkillState();
  clearExtensionState();
  clearMcpWorkState();
    clearMemorySelection();
    resetDecisionSession();
    connection.agents = agents;
    connection.agentId = chosen.id;
    connection.model = meta.model;
    adoptWorkspace(api, meta, { keepDrafts: hadWorkspace || restoreDrafts });
    restoreDrafts = false;
    return true;
  } catch (error) {
    if (attempt.signal.aborted) return false;
    element("connection-error").textContent = connectionMessage(error);
    if (hadWorkspace) return false;
    if (error instanceof RequestError && error.status === 401) {
      lastToken = "";
      setPhase("failed", "auth");
    } else if (error instanceof TransportError || error?.name === "TimeoutError") {
      setPhase("failed", "unreachable");
    } else {
      setPhase("failed", "startup");
    }
    return false;
  } finally {
    if (connectionAttempt === attempt) connectionAttempt = undefined;
    element("connect").disabled = false;
  }
}

function disconnect() {
  connectionAttempt?.abort();
  connectionAttempt = undefined;
  manualStarted = false;
  restoreDrafts = false;
  lastToken = "";
  receiptCheck?.abort();
  receiptCheck = undefined;
  selection?.controller.abort();
  artifactRequest?.controller.abort();
  artifactRequest = undefined;
  ownerPanels.leave(page);
  client = undefined;
  resetCredentialState();
  resetRoutingView({ clearDrafts: true });
  configurationPage.reset({ clearDrafts: true });
  ticketPage.reset({ clearSelections: true });
  reviewPage.reset({ clearDrafts: true });
  mediaPage.reset();
  resetScheduleViews();
  deliveryPage.reset();
  ownerPanels.reset();
  biliRisk.reset();
  clearSemanticState();
  clearOrganizationState();
  clearPeopleState();
  clearPersonaGrowthState();
  clearReflectionState();
  clearReviewBatchState();
  clearSkillState();
  clearExtensionState();
  clearMcpWorkState();
  clearMemorySelection();
  clearMemorySourceState();
  resetDecisionSession();
  selection = undefined;
  connection.agents = [];
  connection.agentId = "";
  connection.model = null;
  stopEventStream();
  drafts.clear();
  positions.clear();
  artifactSelections.clear();
  uncertainSends.clear();
  sending = false;
  sendingSelection = undefined;
  clearSessionSurface();
  element("workspace-persona").textContent = "";
  element("session-search").value = "";
  settings.close();
  setPhase("disconnected");
}

async function switchAgent(id) {
  const agent = connection.agents.find((item) => item.id === id);
  if (!agent || !client || connectionAttempt) {
    renderSettings();
    return;
  }
  element("agent-select").disabled = true;
  element("connection-error").textContent = "正在切换到 " + agent.name + "…";
  // Read the new agent on a separate client so a failed switch cannot leave the
  // live client pointing at another agent than the workspace on screen.
  const candidate = new WorkbenchClient(lastToken);
  candidate.select(agent);
  const live = client;
  try {
    const meta = await candidate.workspace(AbortSignal.timeout(15000));
    if (client !== live) return;
    ownerPanels.leave(page);
    connection.agentId = agent.id;
    connection.model = meta.model;
    // Switching agents drops drafts, positions, artifacts and in-flight reads
    // so nothing from the previous agent can be written back.
    adoptWorkspace(candidate, meta);
    restoreDrafts = false;
    element("connection-error").textContent = "";
  } catch (error) {
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    element("connection-error").textContent = "切换 Agent 没有完成。可以再选一次。";
  } finally {
    element("agent-select").disabled = false;
    renderSettings();
  }
}

function renderSettings() {
  const preview = mode === "preview";
  const connected = Boolean(client) && isReady();
  element("preview-note").hidden = !preview;
  element("preview-facts").hidden = !preview;
  element("preview-close").hidden = !preview;
  element("token-field").hidden = preview;
  element("connect").hidden = preview;
  element("connect").textContent = connected ? "重新连接" : "连接";
  element("disconnect").hidden = preview || !connected;
  element("connection-summary").hidden = preview || !client;
  element("model-section").hidden = preview || !connected;
  element("persona-section").hidden = preview || !connected;
  element("credential-section").hidden = preview || !connected;
  element("routing-section").hidden = preview || !connected;
  element("owner-token").placeholder = connected ?
    "输入新令牌以重新连接" : "输入令牌以连接真实空间";
  const title = element("settings-title");
  const description = element("settings-description");
  if (preview) {
    title.textContent = "静态预览";
    description.textContent = "这里只展示演示数据，不连接任何实例。";
  } else if (connected) {
    title.textContent = "实例连接";
    description.textContent = "当前页面已连接这个实例。令牌只留在内存里，关闭页面后需要重新连接。";
  } else {
    title.textContent = "连接你的空间";
    description.textContent = "令牌只留在当前页面的内存里，关闭后不会保存。";
  }
  if (!client) return;
  const agent = connection.agents.find((item) => item.id === connection.agentId);
  element("connection-agent").textContent = agent?.name || workspace.name || "未命名 Agent";
  const model = connection.model;
  element("connection-model").textContent =
    model?.ready === false ? "未配置可用模型" : model?.ready === true ? (model.name || "可用") : "未能读取";
  const field = element("agent-field");
  const select = element("agent-select");
  field.hidden = connection.agents.length < 2;
  if (!field.hidden) {
    select.replaceChildren(...connection.agents.map((item) => new Option(item.name, item.id)));
    select.value = connection.agentId;
  }
  element("rename-space").hidden = !client || !isReady() || mode === "preview";
}

function openConnectionDialog({ focusToken = false, trigger } = {}) {
  renderSettings();
  element("owner-name").value = ownerDisplayName;
  element("owner-name-status").textContent = "";
  delete element("owner-name-status").dataset.tone;
  showDialog(settings, trigger || element("open-settings"));
  if (client && isReady() && mode !== "preview") {
    void loadModelChoices();
    void loadPersona();
    void loadCredentialList();
    void loadRouting();
  }
  if (focusToken && mode !== "preview") element("owner-token").focus();
  else element("settings-title").focus();
}

function saveOwnerName() {
  const value = element("owner-name").value.trim().slice(0, 20);
  ownerDisplayName = value;
  try {
    if (value) localStorage.setItem(ownerNameKey, value);
    else localStorage.removeItem(ownerNameKey);
  } catch {
    // The name still applies to this page when storage is unavailable.
  }
  if (workspace) workspace = { ...workspace, ownerDisplayName: value };
  element("owner-name-status").textContent = value ?
    "已保存为「" + value + "」。" : "已恢复默认署名「你」。";
  element("owner-name-status").dataset.tone = "success";
}

async function loadModelChoices() {
  const api = client;
  const section = element("model-section");
  if (!api || !isReady()) {
    section.hidden = true;
    return;
  }
  section.hidden = false;
  const status = element("model-status");
  const select = element("model-select");
  const switchButton = element("switch-model");
  status.dataset.tone = "muted";
  status.textContent = "正在读取模型…";
  select.disabled = true;
  switchButton.disabled = true;
  try {
    const [models, settings] = await Promise.all([
      api.models(AbortSignal.timeout(10000)),
      api.settings(AbortSignal.timeout(10000)),
    ]);
    if (api !== client) return;
    modelChoices = models;
    currentModelId = settings.value && typeof settings.value === "object" ?
      String(settings.value.model_profile_id || "") : "";
    select.replaceChildren(...models.map((model) => {
      const option = document.createElement("option");
      option.value = model.id;
      option.textContent = model.name;
      return option;
    }));
    if (models.some((model) => model.id === currentModelId)) select.value = currentModelId;
    const canSwitch = models.length > 1;
    select.disabled = !canSwitch;
    switchButton.disabled = !canSwitch;
    status.textContent = models.length === 0 ? "还没有可用模型。" :
      canSwitch ? "" : "当前只有一个可用模型。";
    status.dataset.tone = canSwitch ? "" : "muted";
    if (canSwitch) delete status.dataset.tone;
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    select.replaceChildren();
    select.disabled = true;
    switchButton.disabled = true;
    delete status.dataset.tone;
    status.textContent = "暂时无法读取模型列表。";
  }
}

async function loadPersona() {
  const api = client;
  const section = element("persona-section");
  if (!api || !isReady()) {
    section.hidden = true;
    return;
  }
  section.hidden = false;
  const status = element("persona-status");
  status.dataset.tone = "muted";
  status.textContent = "正在读取人物设定…";
  try {
    const settings = await api.settings(AbortSignal.timeout(10000));
    if (api !== client) return;
    const persona = settings.value && typeof settings.value === "object" ?
      String(settings.value.persona || "") : "";
    element("persona-draft").value = persona;
    status.textContent = "";
    delete status.dataset.tone;
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    delete status.dataset.tone;
    status.textContent = "暂时无法读取人物设定。";
  }
}

async function savePersona() {
  const api = client;
  if (!api || !isReady()) return;
  const text = element("persona-draft").value.trim();
  const status = element("persona-status");
  const button = element("save-persona");
  if (text.length > 4000) {
    status.textContent = "人物设定太长了。";
    return;
  }
  status.dataset.tone = "muted";
  button.disabled = true;
  status.textContent = "正在保存人物设定…";
  try {
    await api.saveSettings({ persona: text }, AbortSignal.timeout(15000));
    if (api !== client) return;
    status.textContent = "人物设定已保存。";
    status.dataset.tone = "success";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    if (error instanceof RequestError && error.status === 409) {
      await loadPersona();
      element("persona-status").textContent = "设置已经变化，已重新读取。";
      element("persona-status").dataset.tone = "muted";
    } else if (error instanceof RequestError && (error.status === 403 || error.status === 422)) {
      delete status.dataset.tone;
      status.textContent = "人物设定不符合要求。";
    } else {
      delete status.dataset.tone;
      status.textContent = "暂时无法保存人物设定。可以再试一次。";
    }
  } finally {
    button.disabled = false;
  }
}

/** 凭据引用（实例所有者级）：只管授权状态，不读取、不显示、不存储密钥值。 */
let credentialRows = [];
let credentialSelected = "";
let credentialNextAfter = "";
let credentialDetail = null;
let credentialBusy = false;
let credentialListLoading = false;
let credentialListVersion = 0;
let credentialDetailVersion = 0;
let credentialDeleteTarget = null;
let credentialOperations = [];
let credentialReviews = [];
let credentialHistoryCursors = { operations: "", reviews: "" };
let credentialHistoryLoading = new Set();
const CREDENTIAL_STATES = {
  ready: "允许尝试使用",
  changing: "修改执行中",
  unknown: "待人工核查",
  revoked: "已撤销使用",
};

function credentialBusyControls() {
  const busy = credentialBusy || credentialListLoading;
  for (const id of ["credential-refresh", "credential-register", "credential-save", "credential-more"]) {
    element(id).disabled = busy;
  }
  element("credential-select").disabled = busy;
  element("credential-ref-input").disabled = credentialBusy;
  element("credential-secret").disabled = credentialBusy;
  element("credential-delete").disabled = busy || !credentialDetail;
  element("credential-review-submit").disabled = busy || credentialDetail?.state !== "unknown";
  for (const kind of ["operations", "reviews"]) {
    const button = element("credential-" + kind + "-more");
    button.hidden = !credentialHistoryCursors[kind];
    button.disabled = busy || credentialHistoryLoading.has(kind);
  }
}

function closeCredentialDelete() {
  credentialDeleteTarget = null;
  if (element("credential-delete-dialog").open) element("credential-delete-dialog").close();
}

function clearCredentialDetail() {
  credentialDetailVersion += 1;
  credentialDetail = null;
  credentialOperations = [];
  credentialReviews = [];
  credentialHistoryCursors = { operations: "", reviews: "" };
  credentialHistoryLoading = new Set();
  closeCredentialDelete();
  for (const id of ["credential-state", "credential-tech", "credential-history"]) element(id).textContent = "";
  element("credential-evidence").value = "";
  element("credential-decision").value = "allow_current";
  element("credential-review-wrap").open = false;
  credentialBusyControls();
}

function resetCredentialState() {
  credentialListVersion += 1;
  credentialRows = [];
  credentialSelected = "";
  credentialNextAfter = "";
  credentialBusy = false;
  credentialListLoading = false;
  clearCredentialDetail();
  element("credential-ref-input").value = "";
  element("credential-secret").value = "";
  element("credential-status").textContent = "";
  element("credential-section").hidden = true;
  renderCredentialList();
}

function credentialLabel(row) {
  const name = row.reference || (row.referenceSha ? row.referenceSha.slice(0, 16) + "…（名称未绑定）" : "未知引用");
  return name + " · " + (CREDENTIAL_STATES[row.state] || row.state || "未知状态");
}

function renderCredentialList() {
  const select = element("credential-select");
  select.replaceChildren(
    new Option("选择凭据引用", ""),
    ...credentialRows.map((row) => new Option(credentialLabel(row), row.id)),
  );
  select.value = credentialSelected;
  element("credential-more").hidden = !credentialNextAfter;
  element("credential-delete").hidden = !credentialDetail?.reference;
  credentialBusyControls();
}

function renderCredentialHistory() {
  const lines = [];
  for (const row of credentialOperations) {
    lines.push("操作 " + (row.operation || "?") + " → " + (row.state || "?") +
      (row.errorCode ? "（" + row.errorCode + "）" : "") + (row.at ? " · " + row.at : ""));
  }
  for (const row of credentialReviews) {
    lines.push("核查 " + (row.decision === "revoke" ? "撤销未来使用" : "允许未来尝试使用") +
      (row.evidence ? " · " + row.evidence : "") + (row.at ? " · " + row.at : ""));
  }
  element("credential-history").dataset.tone = "muted";
  element("credential-history").textContent = lines.length ? lines.join("\n") : "这条引用还没有操作或核查记录。";
  credentialBusyControls();
}

/** 路由档位草稿（按空间 id）：修订号快照 + 是否有未保存改动。 */
const routingDrafts = new Map();
let routingEpoch = 0;
let routingLoadVersion = 0;
let routingBusy = false;

function resetRoutingView({ clearDrafts = false } = {}) {
  routingEpoch += 1;
  routingLoadVersion += 1;
  routingBusy = false;
  if (clearDrafts) routingDrafts.clear();
  element("routing-reload").disabled = false;
  routingModelChoices = [];
  element("routing-fields").disabled = true;
  element("routing-section").hidden = true;
  element("routing-status").textContent = "";
}

const ROUTING_MODES = ["chat", "retrieval", "agent"];
const ROUTING_KERNEL_FLAGS = ["tool_discovery", "safe_resume", "empty_recovery", "verify_completion", "background_learning"];

function routingMicroToUsd(value) {
  const number = Number(value) / 1e6;
  return "$" + number.toFixed(6).replace(/(\.\d*?)0+$/, "$1").replace(/\.$/, "");
}

function routingReadForm() {
  const value = {
    default_mode: element("route-default").value,
    allow_escalation: element("route-escalation").checked,
  };
  for (const mode of ROUTING_MODES) {
    value[mode + "_model_id"] = element("route-" + mode + "-model").value || null;
    const amount = element("route-" + mode + "-reserve").value.trim();
    value[mode + "_reservation_micro"] = amount === "" ? null : Number(amount);
  }
  value.kernel = Object.fromEntries(
    ROUTING_KERNEL_FLAGS.map((key) => [key, element("kernel-" + key).checked]),
  );
  value.kernel.fallback_model_ids = [1, 2, 3]
    .map((slot) => element("kernel-fallback-" + slot).value)
    .filter(Boolean);
  return value;
}

function routingUsdHints() {
  for (const mode of ROUTING_MODES) {
    const input = element("route-" + mode + "-reserve");
    const hint = element("route-" + mode + "-reserve-usd");
    hint.textContent = input.value.trim() === "" ?
      "输入单位：微美元（1 美元 = 1000000）" :
      "≈ " + routingMicroToUsd(input.value.trim()) + " 美元 · 输入单位微美元";
  }
}

function routingModelOptions(select, identity, { fallback = false } = {}) {
  const options = [new Option(fallback ? "未授权备用模型" : "跟随本空间默认模型", "")];
  for (const model of routingModelChoices) {
    const option = new Option(model.name + (model.enabled ? "" : model.id === identity ? "（停用，请重新选择）" : "（停用）"), model.id);
    if (!model.enabled) option.disabled = true;
    options.push(option);
  }
  if (identity && !routingModelChoices.some((model) => model.id === identity)) {
    options.push(new Option(fallback ? "原配置已停用，请重新选择" : "原配置不可用，请重新选择", identity));
  }
  select.replaceChildren(...options);
  select.value = identity || "";
  if (select.value !== (identity || "")) select.value = "";
}

function routingRenderFields(value, revision, dirty) {
  element("route-default").value = value.default_mode;
  element("route-escalation").checked = Boolean(value.allow_escalation);
  for (const mode of ROUTING_MODES) {
    routingModelOptions(element("route-" + mode + "-model"), value[mode + "_model_id"]);
    element("route-" + mode + "-reserve").value = value[mode + "_reservation_micro"] ?? "";
  }
  for (const key of ROUTING_KERNEL_FLAGS) {
    element("kernel-" + key).checked = Boolean(value.kernel && value.kernel[key]);
  }
  const fallbacks = Array.isArray(value.kernel && value.kernel.fallback_model_ids) ?
    value.kernel.fallback_model_ids : [];
  for (let index = 0; index < 3; index += 1) {
    routingModelOptions(element("kernel-fallback-" + (index + 1)), fallbacks[index] || "", { fallback: true });
  }
  routingUsdHints();
  const status = element("routing-status");
  status.dataset.tone = dirty ? "muted" : "success";
  status.textContent = dirty ?
    "档位草稿尚未保存，已有运行继续使用原修订 " + revision + "。" :
    "已载入修订 " + revision + "。修改后记得保存。";
}

function routingPolicyValue(policy) {
  return {
    default_mode: policy.default_mode,
    allow_escalation: policy.allow_escalation,
    ...Object.fromEntries(ROUTING_MODES.flatMap((mode) => [
      [mode + "_model_id", policy[mode + "_model_id"] ?? null],
      [mode + "_reservation_micro", policy[mode + "_reservation_micro"] ?? null],
    ])),
    kernel: { ...policy.kernel },
  };
}

async function loadRouting() {
  const api = client;
  const agentId = connection.agentId;
  if (!api || !isReady() || !agentId || routingBusy) return false;
  const epoch = routingEpoch;
  const version = ++routingLoadVersion;
  const current = () => api === client && connection.agentId === agentId &&
    epoch === routingEpoch && version === routingLoadVersion;
  element("routing-section").hidden = false;
  element("routing-fields").disabled = true;
  const status = element("routing-status");
  status.dataset.tone = "muted";
  status.textContent = "正在读取路由配置…";
  try {
    const [policy, configs] = await Promise.all([
      api.routePolicy(AbortSignal.timeout(10000)),
      api.allModels(AbortSignal.timeout(10000)),
    ]);
    if (!current()) return false;
    routingModelChoices = configs;
    let draft = routingDrafts.get(agentId);
    // 只有用户改过的草稿才能遮蔽最新读取；已保存快照必须跟随服务端。
    if (!draft?.dirty) {
      draft = { revision: policy.revision, dirty: false, value: routingPolicyValue(policy) };
      routingDrafts.set(agentId, draft);
    }
    routingRenderFields(draft.value, draft.revision, draft.dirty);
    element("routing-fields").disabled = false;
    return true;
  } catch (error) {
    if (!current()) return false;
    status.dataset.tone = "muted";
    if (error instanceof RequestError && error.status === 401) expireConnection();
    else status.textContent = "暂时读不到路由配置。请点重新载入后再修改。";
    return false;
  }
}

function markRoutingDirty() {
  const draft = routingDrafts.get(connection.agentId);
  if (!draft || routingBusy || element("routing-fields").disabled) return;
  draft.value = routingReadForm();
  draft.dirty = true;
  routingUsdHints();
  const status = element("routing-status");
  status.dataset.tone = "muted";
  status.textContent = "档位草稿尚未保存，已有运行继续使用原修订 " + draft.revision + "。";
}

async function submitRouting() {
  const api = client;
  const agentId = connection.agentId;
  if (!api || !isReady() || !agentId || routingBusy || element("routing-fields").disabled) return;
  const draft = routingDrafts.get(agentId);
  if (!draft) return;
  for (const input of element("routing-fields").querySelectorAll("input, select")) {
    if (!input.reportValidity()) return;
  }
  markRoutingDirty();
  const value = structuredClone(draft.value);
  const status = element("routing-status");
  const epoch = routingEpoch;
  // 使较早的打开设置/读取响应失效，不能在写入期间重新启用控件。
  routingLoadVersion += 1;
  const current = () => api === client && connection.agentId === agentId && epoch === routingEpoch;
  routingBusy = true;
  element("routing-fields").disabled = true;
  element("routing-reload").disabled = true;
  status.dataset.tone = "muted";
  status.textContent = "正在保存档位配置…";
  let saved = null;
  try {
    saved = await api.saveRoutePolicy(value, draft.revision, AbortSignal.timeout(15000));
    if (!current()) return;
    // 写入回执与回读分开：回读失败不能描述成可以重复提交的写入失败。
    routingDrafts.set(agentId, { revision: saved.revision, dirty: false, value: routingPolicyValue(saved) });
    const readback = await api.routePolicy(AbortSignal.timeout(10000));
    if (!current()) return;
    routingDrafts.set(agentId, { revision: readback.revision, dirty: false, value: routingPolicyValue(readback) });
    routingRenderFields(routingPolicyValue(readback), readback.revision, false);
    status.dataset.tone = "success";
    status.textContent = "已保存，现在生效的是修订 " + readback.revision + "。";
  } catch (error) {
    if (!current()) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    status.dataset.tone = "muted";
    if (saved) {
      routingRenderFields(routingPolicyValue(saved), saved.revision, false);
      status.textContent = "已保存修订 " + saved.revision + "，但回读未完成。请重新载入核对。";
    } else if (error instanceof RequestError && error.status === 409) {
      status.textContent = "配置在别处已经更新。草稿仍保留在表单里；请核对后点「放弃草稿重新载入」，再按最新修订修改。";
    } else if (error instanceof RequestError && error.status === 422) {
      status.textContent = "档位或预算不符合要求：所选模型必须启用，预留须为正整数微美元，备用模型不能重复。";
    } else {
      status.textContent = "保存结果未确认。草稿仍保留，请重新载入核对服务端状态后再决定是否修改。";
    }
  } finally {
    if (current()) {
      routingBusy = false;
      element("routing-fields").disabled = false;
      element("routing-reload").disabled = false;
    }
  }
}

async function loadCredentialList({ more = false } = {}) {
  const api = client;
  if (!api || !isReady()) return false;
  if (more && (!credentialNextAfter || credentialListLoading || credentialBusy)) return false;
  const version = ++credentialListVersion;
  const after = more ? credentialNextAfter : "";
  const current = () => api === client && version === credentialListVersion;
  element("credential-section").hidden = false;
  const status = element("credential-status");
  credentialListLoading = true;
  credentialBusyControls();
  status.dataset.tone = "muted";
  status.textContent = "正在读取凭据引用…";
  try {
    const result = await api.credentialsPage(after, AbortSignal.timeout(10000));
    if (!current()) return false;
    if (result.items.length === 100 && (!result.nextAfter || result.nextAfter === after)) {
      throw new ProtocolError("credential_cursor");
    }
    const rows = more ? [...credentialRows, ...result.items] : result.items;
    credentialRows = [...new Map(rows.map((row) => [row.id, row])).values()];
    credentialNextAfter = result.items.length === 100 ? result.nextAfter : "";
    // 刷新首屏也保留已从后续页选中的对象；详情端点会重新确认它。
    if (credentialSelected && !credentialRows.some((row) => row.id === credentialSelected)) {
      if (credentialDetail?.id === credentialSelected) credentialRows.push(credentialDetail);
      else {
        credentialSelected = "";
        clearCredentialDetail();
      }
    }
    renderCredentialList();
    status.textContent = credentialRows.length ? "" : "还没有凭据引用。登记后可写入密钥并核查授权。";
    if (credentialSelected) return await loadCredentialDetail();
    return true;
  } catch (error) {
    if (!current()) return false;
    if (error instanceof RequestError && error.status === 401) expireConnection();
    else {
      delete status.dataset.tone;
      status.textContent = "暂时无法读取凭据引用。请刷新后核对。";
    }
    return false;
  } finally {
    if (current()) {
      credentialListLoading = false;
      credentialBusyControls();
    }
  }
}

async function loadCredentialDetail() {
  const api = client;
  const identity = credentialSelected;
  if (!api || !identity) return false;
  const version = ++credentialDetailVersion;
  credentialDetail = null;
  credentialHistoryLoading = new Set();
  closeCredentialDelete();
  element("credential-tech").textContent = "";
  credentialBusyControls();
  const current = () => api === client && identity === credentialSelected && version === credentialDetailVersion;
  const status = element("credential-status");
  element("credential-state").dataset.tone = "muted";
  element("credential-state").textContent = "正在读取凭据详情…";
  try {
    const detail = await api.credential(identity, AbortSignal.timeout(10000));
    if (!current()) return false;
    credentialDetail = detail;
    credentialRows = credentialRows.map((row) => row.id === identity ? { ...row, ...detail } : row);
    element("credential-state").dataset.tone = detail.state === "unknown" ? "warning" : "muted";
    element("credential-state").textContent = (CREDENTIAL_STATES[detail.state] || "未知状态") +
      "。此状态只代表所有者授权，不证明密钥或账号有效。";
    element("credential-tech").textContent = "修订 " + (detail.revision ?? "?") + " · 授权代次 " + (detail.authorityEpoch ?? "?") +
      " · 引用指纹 " + (detail.fingerprint ? detail.fingerprint.slice(0, 16) + "…" : "—");
    element("credential-review-wrap").open = detail.state === "unknown";
    renderCredentialList();
    const [operations, reviews] = await Promise.all([
      api.credentialHistory(identity, false, AbortSignal.timeout(10000)),
      api.credentialHistory(identity, true, AbortSignal.timeout(10000)),
    ]);
    if (!current()) return false;
    credentialOperations = operations.items;
    credentialReviews = reviews.items;
    credentialHistoryCursors = { operations: operations.nextAfter, reviews: reviews.nextAfter };
    renderCredentialHistory();
    return true;
  } catch (error) {
    if (!current()) return false;
    if (error instanceof RequestError && error.status === 401) expireConnection();
    else {
      delete status.dataset.tone;
      status.textContent = "暂时无法读取这条凭据的详情或历史。请刷新后核对。";
      if (!credentialDetail) element("credential-state").textContent = "凭据详情未载入，请核对当前选中的引用。";
    }
    return false;
  }
}

async function loadMoreCredentialHistory(kind) {
  const api = client;
  const identity = credentialSelected;
  const version = credentialDetailVersion;
  const after = credentialHistoryCursors[kind];
  if (!api || !identity || !after || credentialBusy || credentialHistoryLoading.has(kind)) return;
  const current = () => api === client && identity === credentialSelected && version === credentialDetailVersion;
  credentialHistoryLoading.add(kind);
  credentialBusyControls();
  try {
    const result = await api.credentialHistory(identity, kind === "reviews", AbortSignal.timeout(10000), after);
    if (!current()) return;
    if (result.nextAfter && result.nextAfter === after) throw new ProtocolError("credential_history_cursor");
    const rows = kind === "reviews" ? credentialReviews : credentialOperations;
    const merged = [...new Map([...rows, ...result.items].map((row) => [row.id, row])).values()];
    if (kind === "reviews") credentialReviews = merged;
    else credentialOperations = merged;
    credentialHistoryCursors[kind] = result.nextAfter;
    renderCredentialHistory();
  } catch (error) {
    if (!current()) return;
    if (error instanceof RequestError && error.status === 401) expireConnection();
    else element("credential-status").textContent = "暂时无法读取更多记录。已载入的历史仍保留。";
  } finally {
    if (current()) {
      credentialHistoryLoading.delete(kind);
      credentialBusyControls();
    }
  }
}

async function registerCredential() {
  const api = client;
  if (!api || credentialBusy || credentialListLoading) return;
  const reference = element("credential-ref-input").value.trim();
  const status = element("credential-status");
  if (!reference) {
    status.textContent = "先填写引用名称。";
    element("credential-ref-input").focus();
    return;
  }
  credentialBusy = true;
  credentialBusyControls();
  status.dataset.tone = "muted";
  status.textContent = "正在登记引用…";
  try {
    const result = await api.registerCredential(reference, AbortSignal.timeout(15000));
    if (api !== client) return;
    credentialSelected = result.id;
    clearCredentialDetail();
    element("credential-secret").value = "";
    element("credential-ref-input").value = "";
    // 新登记对象可能落在列表后续页，先按其 ID 回读，不能丢掉当前对象。
    const fresh = await loadCredentialDetail();
    if (api !== client) return;
    const refreshed = await loadCredentialList();
    if (api !== client) return;
    const actual = credentialDetail?.id === result.id ? credentialDetail : result;
    status.dataset.tone = actual.state === "ready" ? "success" : "muted";
    status.textContent = "已登记「" + reference + "」：" + (CREDENTIAL_STATES[actual.state] || "状态待核对") +
      "。登记不读取或验证密钥。" + (fresh && refreshed ? "" : " 部分回读未完成，请刷新核对。");
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) expireConnection();
    else {
      delete status.dataset.tone;
      status.textContent = error instanceof RequestError && error.status === 422 ?
        "引用名称不符合要求：只允许字母数字与 . _ : / -。" : "登记没有确认完成，请先刷新核对引用状态。";
    }
  } finally {
    if (api === client) {
      credentialBusy = false;
      credentialBusyControls();
    }
  }
}

async function saveCredential() {
  const api = client;
  if (!api || credentialBusy || credentialListLoading) return;
  const status = element("credential-status");
  const selected = credentialRows.find((row) => row.id === credentialSelected);
  const reference = element("credential-ref-input").value.trim() || selected?.reference || "";
  const value = element("credential-secret").value;
  if (!reference) {
    status.textContent = "先填写引用名称，或从列表选择一条凭据。";
    return;
  }
  if (!value) {
    status.textContent = "密钥值不能为空。";
    element("credential-secret").focus();
    return;
  }
  credentialBusy = true;
  credentialBusyControls();
  status.dataset.tone = "muted";
  status.textContent = "正在写入凭据…";
  element("credential-secret").value = "";
  try {
    await api.saveCredential(reference, value, AbortSignal.timeout(15000));
    if (api !== client) return;
    const refreshed = await loadCredentialList();
    if (api !== client) return;
    status.dataset.tone = "success";
    status.textContent = "凭据修改已完成并记录；密钥值已从页面清空。" +
      (refreshed ? "" : " 回读未完成，请刷新核对。");
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    await loadCredentialList();
    if (api !== client) return;
    delete status.dataset.tone;
    status.textContent = error instanceof RequestError && error.status === 409 ?
      "这条引用状态已变化或有未完成操作，请核对最新状态；结果未知时须先人工核查。" :
      "凭据修改没有确认完成；请先核对引用状态与操作历史，结果未知时须人工核查，不会自动重发。";
  } finally {
    if (api === client) {
      credentialBusy = false;
      credentialBusyControls();
    }
  }
}

function deleteCredential() {
  if (!client || credentialBusy || credentialListLoading || !credentialDetail?.reference ||
      credentialDetail.id !== credentialSelected) return;
  credentialDeleteTarget = { api: client, ...credentialDetail };
  element("credential-delete-name").textContent = credentialDetail.reference;
  showDialog(element("credential-delete-dialog"), element("credential-delete"));
  element("credential-delete-cancel").focus();
}

async function confirmCredentialDelete() {
  const target = credentialDeleteTarget;
  const api = client;
  if (!api || !target || target.api !== api || target.id !== credentialSelected ||
      target.fingerprint !== credentialDetail?.fingerprint || credentialBusy) {
    closeCredentialDelete();
    return;
  }
  credentialBusy = true;
  credentialBusyControls();
  closeCredentialDelete();
  const status = element("credential-status");
  status.dataset.tone = "muted";
  status.textContent = "正在删除凭据…";
  try {
    await api.deleteCredential(target.reference, AbortSignal.timeout(15000));
    if (api !== client) return;
    await loadCredentialList();
    if (api !== client) return;
    status.dataset.tone = "success";
    status.textContent = "凭据已删除，未来使用已撤销。";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) expireConnection();
    else {
      await loadCredentialList();
      if (api !== client) return;
      delete status.dataset.tone;
      status.textContent = "删除没有确认完成；请核对引用状态和操作历史，结果未知时先人工核查。";
    }
  } finally {
    if (api === client) {
      credentialBusy = false;
      credentialBusyControls();
    }
  }
}

async function submitCredentialReview() {
  const api = client;
  const target = credentialDetail;
  if (!api || credentialBusy || credentialListLoading) return;
  const status = element("credential-status");
  if (!target || target.id !== credentialSelected || target.state !== "unknown") {
    status.textContent = "只有当前选中的结果未知凭据需要人工核查。";
    return;
  }
  const decision = element("credential-decision").value;
  const evidence = element("credential-evidence").value.trim();
  if (!evidence) {
    status.textContent = "请填写人工核查依据，不要填写密钥。";
    element("credential-evidence").focus();
    return;
  }
  credentialBusy = true;
  credentialBusyControls();
  status.dataset.tone = "muted";
  status.textContent = "正在提交核查…";
  try {
    const result = await api.reviewCredential(target.id, {
      revision: target.revision, authority_epoch: target.authorityEpoch,
      fingerprint: target.fingerprint, policy: target.policy, decision, evidence,
    }, AbortSignal.timeout(15000));
    if (api !== client) return;
    element("credential-evidence").value = "";
    await loadCredentialList();
    if (api !== client) return;
    status.dataset.tone = "success";
    status.textContent = result.state === "revoked" ?
      "已撤销未来使用；历史未知操作仍保留，投递需要重新审批。" : "核查完成：允许未来尝试使用。";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) expireConnection();
    else {
      await loadCredentialList();
      if (api !== client) return;
      delete status.dataset.tone;
      status.textContent = error instanceof RequestError && (error.status === 409 || error.status === 422) ?
        "核查已被拒绝：引用已变化或实际操作未结束，请按最新快照核对后重新填写。" :
        "核查没有确认完成，请先刷新核对核查历史。";
    }
  } finally {
    if (api === client) {
      credentialBusy = false;
      credentialBusyControls();
    }
  }
}

function updateModelDialogControls() {
  for (const id of ["model-name", "model-identifier", "model-base-url",
    "model-provider", "model-preset", "model-create", "model-dialog-cancel", "close-model-dialog"]) {
    element(id).disabled = modelCreateBusy;
  }
}

function applyModelPreset() {
  const provider = modelProviders.find((row) => row.id === element("model-provider").value);
  const preset = provider?.models.find((row) => row.id === element("model-preset").value);
  if (!provider || !preset) return;
  element("model-name").value = provider.name + " · " + preset.id.split("/").at(-1);
  element("model-identifier").value = preset.id;
  element("model-base-url").value = provider.base;
  element("model-cred-ref").value = "";
}

element("model-provider").addEventListener("change", () => {
  const provider = modelProviders.find((row) => row.id === element("model-provider").value);
  element("model-preset").replaceChildren(...(provider?.models || []).map((row) => new Option(row.id, row.id)));
  element("model-provider-choice").hidden = !provider?.models.length;
  applyModelPreset();
});
element("model-preset").addEventListener("change", applyModelPreset);

async function openModelDialog({ focusProvider = false } = {}) {
  const api = client;
  if (!api || !isReady()) return;
  modelEditTarget = null;
  element("model-provider-fields").hidden = false;
  element("model-provider-choice").hidden = true;
  element("model-provider").value = "";
  element("model-dialog-title").textContent = "新建模型";
  element("model-dialog-copy").textContent = "其余参数沿用当前模型；不会复制凭据值。";
  element("model-create").textContent = "创建";
  element("model-dialog-note").textContent = "保存后可在模型下拉中选择并切换；不会自动切换。";
  const status = element("model-dialog-status");
  element("model-name").value = "";
  element("model-identifier").value = "";
  element("model-base-url").value = "";
  element("model-cred-ref").value = "";
  status.dataset.tone = "muted";
  status.textContent = "正在读取当前模型…";
  modelCreateBusy = true;
  updateModelDialogControls();
  element("model-dialog").showModal();
  element("model-name").focus();
  const presets = import("./panels/model-presets.js?v=1").then(({ PROVIDERS }) => {
    if (api !== client || !element("model-dialog").open) return;
    modelProviders = PROVIDERS;
    element("model-provider").replaceChildren(
      new Option("手动填写", ""), ...PROVIDERS.filter((row) => row.models.length).map((row) => new Option(row.name, row.id)),
    );
  }).catch(() => {});
  try {
    const settings = await api.settings(AbortSignal.timeout(10000));
    const currentId = settings.value && typeof settings.value === "object" ?
      String(settings.value.model_profile_id || "") : "";
    if (!currentId) throw new ProtocolError("settings");
    const profile = await api.modelProfile(currentId, AbortSignal.timeout(10000));
    if (api !== client) return;
    element("model-identifier").value = String(profile.value.model || "");
    element("model-base-url").value = String(profile.value.base_url || "");
    status.textContent = "";
    delete status.dataset.tone;
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      element("model-dialog").close();
      expireConnection();
      return;
    }
    delete status.dataset.tone;
    status.textContent = "暂时无法读取当前模型。可以关闭后再试。";
  } finally {
    await presets;
    modelCreateBusy = false;
    updateModelDialogControls();
    if (focusProvider && api === client && element("model-dialog").open) element("model-provider").focus();
  }
}

function closeModelDialog() {
  if (modelCreateBusy) return;
  if (element("model-dialog").open) element("model-dialog").close();
}

async function openModelEdit() {
  const api = client;
  if (!api || !isReady()) return;
  const id = element("model-select").value;
  const choice = modelChoices.find((row) => row.id === id);
  if (!id || !choice) {
    element("model-status").textContent = "先选择一个模型。";
    delete element("model-status").dataset.tone;
    return;
  }
  modelEditTarget = choice;
  element("model-provider-fields").hidden = true;
  element("model-dialog-title").textContent = "编辑模型";
  element("model-dialog-copy").textContent = "可修改名称、模型 ID、Base URL 与凭据引用；其余参数沿用。";
  element("model-create").textContent = "保存";
  element("model-dialog-note").textContent = "保存只修改这个模型的配置；不会自动切换当前模型。";
  element("model-name").value = choice.name;
  element("model-identifier").value = "";
  element("model-base-url").value = "";
  element("model-cred-ref").value = "";
  const status = element("model-dialog-status");
  status.dataset.tone = "muted";
  status.textContent = "正在读取模型…";
  modelCreateBusy = true;
  updateModelDialogControls();
  element("model-dialog").showModal();
  element("model-name").focus();
  try {
    const profile = await api.modelProfile(choice.id, AbortSignal.timeout(10000));
    if (api !== client) return;
    modelEditRevision = Number.isInteger(profile.revision) ? profile.revision : null;
    element("model-name").value = profile.name || choice.name;
    element("model-identifier").value = String(profile.value.model || "");
    element("model-base-url").value = String(profile.value.base_url || "");
    element("model-cred-ref").value = String(profile.value.credential_ref || "");
    status.textContent = "";
    delete status.dataset.tone;
    // 先填远端值；有未保存草稿时整组覆盖，让用户从上次中断处继续。
    const saved = modelDrafts.get(choice.id);
    if (saved) {
      element("model-name").value = saved.name;
      element("model-identifier").value = saved.model;
      element("model-base-url").value = saved.baseUrl;
      element("model-cred-ref").value = saved.credentialRef;
      status.dataset.tone = "muted";
      status.textContent = "上次修改没保存成功（实例已有变化）；已还原你的输入，核对后可再保存。";
    }
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      element("model-dialog").close();
      expireConnection();
      return;
    }
    delete status.dataset.tone;
    status.textContent = "暂时无法读取这个模型。可以关闭后再试。";
  } finally {
    modelCreateBusy = false;
    updateModelDialogControls();
  }
}

async function submitNewModel() {
  const api = client;
  if (!api || modelCreateBusy) return;
  const target = modelEditTarget;
  const name = element("model-name").value.trim();
  const model = element("model-identifier").value.trim();
  const baseUrl = element("model-base-url").value.trim();
  const credentialRef = element("model-cred-ref").value.trim();
  const status = element("model-dialog-status");
  if (!name || !model) {
    status.textContent = "名称和模型 ID 都要有。";
    element(!name ? "model-name" : "model-identifier").focus();
    return;
  }
  modelCreateBusy = true;
  updateModelDialogControls();
  status.dataset.tone = "muted";
  status.textContent = target ? "正在保存…" : "正在创建…";
  try {
    const saved = target ?
      await api.saveModel(target.id, { name, model, baseUrl, credentialRef, revision: modelEditRevision }, AbortSignal.timeout(15000)) :
      await api.createModel({ name, model, baseUrl, credentialRef }, AbortSignal.timeout(15000));
    if (api !== client) return;
    modelDrafts.delete(target ? target.id : saved.id);
    element("model-dialog").close();
    await loadModelChoices();
    element("model-status").textContent = target ?
      "已保存「" + saved.name + "」。" :
      "已创建「" + saved.name + "」，可在下拉中选择并切换。";
    element("model-status").dataset.tone = "success";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      element("model-dialog").close();
      expireConnection();
      return;
    }
    if (target && error instanceof RequestError && error.status === 404) {
      element("model-dialog").close();
      await loadModelChoices();
      element("model-status").textContent = "模型已经不存在，列表已重新读取。";
      element("model-status").dataset.tone = "muted";
      return;
    }
    if (target && error instanceof RequestError && error.status === 409) {
      // 修订号已被其他保存推进：对话框不关、草稿保留，重开时还原输入等核对。
      modelDrafts.set(target.id, { name, model, baseUrl, credentialRef });
      status.textContent = "模型已在其他地方更新。你的修改已保留；关闭后重新打开即可核对最新值再保存。";
      return;
    }
    delete status.dataset.tone;
    if (error instanceof RequestError && error.status === 409) {
      status.textContent = "这个名称已经有模型使用。可以换一个名称。";
    } else if (error instanceof RequestError && error.status === 422) {
      status.textContent = "名称、模型 ID、Base URL 或凭据引用不符合要求。";
    } else {
      status.textContent = target ? "暂时无法保存模型。可以再试一次。" : "暂时无法创建模型。可以再试一次。";
    }
  } finally {
    modelCreateBusy = false;
    modelEditTarget = null;
    updateModelDialogControls();
  }
}

/** 连接测试：对选中的模型发起一次最小真实调用，回执显回复或明确拒绝原因。 */
let modelProbeBusy = false;

async function probeSelectedModel() {
  const api = client;
  if (!api || !isReady() || modelProbeBusy) return;
  const id = element("model-select").value;
  const choice = modelChoices.find((row) => row.id === id);
  const status = element("model-status");
  if (!id || !choice) {
    status.textContent = "先选择一个模型。";
    delete status.dataset.tone;
    return;
  }
  modelProbeBusy = true;
  element("probe-model").disabled = true;
  status.dataset.tone = "muted";
  status.textContent = "正在探测「" + choice.name + "」…（用所存配置发起一次最小调用）";
  try {
    const result = await api.probeModel(id, AbortSignal.timeout(20000));
    if (api !== client) return;
    status.dataset.tone = "success";
    status.textContent = "探测成功：「" + (result.model || choice.name) + "」回复「" +
      (result.content || "（空）") + "」。";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    delete status.dataset.tone;
    if (error instanceof RequestError && error.status === 409) {
      status.textContent = "探测被拒绝：模型未启用或当前不可用（" + choice.name + "）。先核对配置再试。";
    } else if (error instanceof RequestError && error.status === 503) {
      status.textContent = "这个实例没有接入模型适配器，无法探测。";
    } else if (error instanceof RequestError && error.status === 422) {
      status.textContent = "只有模型配置可以探测。";
    } else if (error instanceof TransportError || error?.name === "TimeoutError") {
      status.textContent = "探测超时或连接失败：确认实例与端点可达后再试。";
    } else {
      status.textContent = "探测没有完成。可以稍后再试。";
    }
  } finally {
    modelProbeBusy = false;
    element("probe-model").disabled = false;
  }
}

function updateModelDisableControls() {
  for (const id of ["model-disable-confirm", "model-disable-cancel", "close-model-disable"]) {
    element(id).disabled = modelDisableBusy;
  }
}

function openModelDisable() {
  if (!client || !isReady()) return;
  const id = element("model-select").value;
  const choice = modelChoices.find((row) => row.id === id);
  if (!id || !choice) {
    element("model-status").textContent = "先选择一个模型。";
    delete element("model-status").dataset.tone;
    return;
  }
  if (id === currentModelId) {
    element("model-status").textContent = "当前模型不能停用；先切换到另一个模型。";
    delete element("model-status").dataset.tone;
    return;
  }
  if (!Number.isInteger(choice.revision)) {
    element("model-status").textContent = "这个模型缺少修订号，暂时不能停用。";
    delete element("model-status").dataset.tone;
    return;
  }
  modelDisableTarget = choice;
  element("model-disable-name").textContent = "「" + choice.name + "」";
  element("model-disable-status").textContent = "";
  modelDisableBusy = false;
  updateModelDisableControls();
  element("model-disable-dialog").showModal();
  element("model-disable-cancel").focus();
}

function closeModelDisable() {
  if (modelDisableBusy) return;
  if (element("model-disable-dialog").open) element("model-disable-dialog").close();
}

async function confirmModelDisable() {
  const api = client;
  const target = modelDisableTarget;
  if (!api || !target || modelDisableBusy) return;
  const status = element("model-disable-status");
  modelDisableBusy = true;
  updateModelDisableControls();
  status.dataset.tone = "muted";
  status.textContent = "正在停用…";
  try {
    await api.archiveModel(target.id, target.revision, AbortSignal.timeout(15000));
    if (api !== client) return;
    element("model-disable-dialog").close();
    await loadModelChoices();
    element("model-status").textContent = "已停用「" + target.name + "」。";
    element("model-status").dataset.tone = "success";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      element("model-disable-dialog").close();
      expireConnection();
      return;
    }
    delete status.dataset.tone;
    if (error instanceof RequestError && (error.status === 409 || error.status === 404)) {
      element("model-disable-dialog").close();
      await loadModelChoices();
      element("model-status").textContent = "模型已经变化，已重新读取。";
      element("model-status").dataset.tone = "muted";
      return;
    }
    status.textContent = "暂时无法停用这个模型。可以再试一次。";
  } finally {
    modelDisableBusy = false;
    modelDisableTarget = null;
    updateModelDisableControls();
  }
}

async function switchSelectedModel() {
  const api = client;
  const select = element("model-select");
  const target = select.value;
  const status = element("model-status");
  if (!api || !isReady() || !target) return;
  if (target === currentModelId) {
    status.textContent = "已经是当前模型。";
    return;
  }
  const targetName = modelChoices.find((model) => model.id === target)?.name || "新模型";
  select.disabled = true;
  element("switch-model").disabled = true;
  status.dataset.tone = "muted";
  status.textContent = "正在切换到「" + targetName + "」…";
  try {
    const result = await api.switchModel(target, AbortSignal.timeout(15000));
    if (api !== client) return;
    currentModelId = target;
    connection.model = result.model;
    if (workspace) workspace = { ...workspace, model: result.model };
    renderSettings();
    renderModelBanner();
    setSendState();
    status.textContent = "已切换到「" + targetName + "」。";
    status.dataset.tone = "success";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    if (error instanceof RequestError && error.status === 409) {
      await loadModelChoices();
      element("model-status").textContent = "设置已经变化，已重新读取。";
      element("model-status").dataset.tone = "muted";
      return;
    }
    if (error instanceof RequestError && (error.status === 403 || error.status === 422)) {
      delete status.dataset.tone;
      status.textContent = "这个模型不能切换。可以到实例设置核对。";
    } else {
      delete status.dataset.tone;
      status.textContent = "暂时无法切换模型。可以再试一次。";
    }
  } finally {
    const canSwitch = modelChoices.length > 1;
    select.disabled = !canSwitch;
    element("switch-model").disabled = !canSwitch;
  }
}

function renderMemoryRows(rows) {
  element("memory-list").replaceChildren(...rows.map(memoryRecord));
  updateMemorySelection();
}

function integrationStateLabel(value) {
  return { ready: "已连接", starting: "连接中", idle: "未连接", failed: "连接失败", unknown: "状态未知" }[
    String(value || "")
  ] || "状态未知";
}

async function loadIntegration() {
  const api = client;
  if (!api) return;
  const extensionsNode = element("extensions-state");
  const mcpNode = element("mcp-state");
  const runtimeNode = element("mcp-runtime");
  extensionsNode.textContent = "正在读取…";
  mcpNode.textContent = "正在读取…";
  runtimeNode.textContent = "";
  const [extensionsResult, mcpResult] = await Promise.allSettled([
    api.extensions(AbortSignal.timeout(10000)),
    api.mcpServers(AbortSignal.timeout(10000)),
  ]);
  if (api !== client) return;
  for (const result of [extensionsResult, mcpResult]) {
    if (result.status === "rejected" && result.reason instanceof RequestError && result.reason.status === 401) {
      expireConnection();
      return;
    }
  }
  if (extensionsResult.status === "fulfilled") {
    const rows = extensionsResult.value;
    extensionsNode.textContent = rows.length ?
      rows.map((row) => row.name + (row.version ? " · " + row.version : "") +
        (row.enabled ? "" : " · 已停用")).join("；") :
      "没有安装扩展。扩展由实例设置管理。";
  } else {
    extensionsNode.textContent = "暂时无法读取扩展。可以稍后刷新。";
  }
  if (mcpResult.status === "fulfilled") {
    const data = mcpResult.value;
    mcpNode.textContent = data.items.length ?
      data.items.map((row) => row.name + " · " + integrationStateLabel(row.state) +
        (row.tools != null ? " · " + row.tools + " 个工具" : "")).join("；") :
      "没有配置 MCP 服务器。在实例设置添加后，这里会显示连接状态。";
    const parts = [];
    if (data.runtime.resident != null) parts.push("运行时 " + data.runtime.resident + " 个会话");
    if (data.runtime.pending != null) parts.push(data.runtime.pending + " 个等待");
    if (data.runtime.maxSessions != null) parts.push("上限 " + data.runtime.maxSessions);
    runtimeNode.textContent = parts.length ? parts.join(" · ") : "";
  } else {
    mcpNode.textContent = "暂时无法读取 MCP 服务器。可以稍后刷新。";
  }
}

function updateScheduleControls() {
  for (const id of ["schedule-create", "schedule-dialog-cancel", "close-schedule-dialog"]) {
    element(id).disabled = scheduleBusy;
  }
  const kind = element("schedule-kind").value;
  for (const [field, visible] of [
    ["time", kind === "daily"],
    ["expression", kind === "cron"],
    ["interval", kind === "interval"],
    ["start", kind === "once" || kind === "interval"],
  ]) {
    element("schedule-" + field + "-field").hidden = !visible;
    element("schedule-" + field).disabled = scheduleBusy || !visible;
  }
  for (const id of ["schedule-name", "schedule-kind", "schedule-timezone", "schedule-prompt",
    "schedule-session", "schedule-skills", "schedule-context", "schedule-continuity"]) {
    element(id).disabled = scheduleBusy;
  }
  element("schedule-start-label").textContent = kind === "once"
    ? "执行时间（含时区偏移）" : "开始时间（可选，含时区偏移）";
}

const scheduleChoices = [
  ["schedule-session", "session_id", "按计划建立会话"],
  ["schedule-skills", "skills", ""],
  ["schedule-context", "context_from", ""],
];

function scheduleField(input) {
  if (input.type === "checkbox") return input.checked;
  if (input.multiple) return [...input.selectedOptions].map((option) => option.value);
  return input.value || null;
}

function renderScheduleOptions(state, value) {
  for (const [id, key, placeholder] of scheduleChoices) {
    const input = element(id);
    const selection = state.edited.has(key) ? scheduleField(input) : value[key];
    const selected = Array.isArray(selection) ? selection : selection ? [selection] : [];
    const choices = new Map(state.choices[key].map((row) => [row.id, row.name || row.title]));
    const options = selected.map((ref) => new Option(choices.get(ref) || ref + " · 已保存", ref, true, true));
    for (const [ref, name] of choices) if (!selected.includes(ref)) options.push(new Option(name, ref));
    if (placeholder) options.unshift(new Option(placeholder, "", false, !selected.length));
    input.replaceChildren(...options);
  }
  if (!state.edited.has("continuity")) element("schedule-continuity").checked = value.continuity === true;
}

async function loadScheduleChoices(state) {
  const signal = AbortSignal.timeout(10000);
  const status = element("schedule-execution-status");
  const fetchPlans = async () => {
    const rows = [];
    let after = null;
    do {
      const result = await state.api.schedules(after, false, signal);
      rows.push(...result.items.filter((row) => row.id !== state.id));
      after = result.nextAfter;
    } while (after && scheduleOptions === state && element("schedule-dialog").open);
    return rows;
  };
  const results = await Promise.allSettled([state.api.sessions(signal), state.api.availableSkills(signal), fetchPlans()]);
  if (state !== scheduleOptions || state.api !== client || !element("schedule-dialog").open) return;
  if (results.some((result) => result.reason instanceof RequestError && result.reason.status === 401)) {
    expireConnection();
    return;
  }
  for (const [index, key] of ["session_id", "skills", "context_from"].entries()) {
    if (results[index].status === "fulfilled") state.choices[key] = results[index].value;
  }
  renderScheduleOptions(state, scheduleEditTarget?.value || {});
  status.textContent = results.some((result) => result.status === "rejected")
    ? "部分可选项暂时不可用，已保存的引用仍可核对。" : "";
}

function openScheduleForm(row, initialKind = "daily") {
  if (!client || page !== "files" || scheduleBusy) return;
  const value = row?.value || {};
  const daily = value.kind === "cron" && /^(\d{1,2}) (\d{1,2}) \* \* \*$/.exec(value.expression);
  scheduleEditTarget = row;
  element("schedule-dialog-title").textContent = row ? "编辑计划" : "新建计划";
  element("schedule-create").textContent = row ? "保存" : "创建";
  element("schedule-dialog-note").textContent = row
    ? "保存会保留当前启用状态。" : "创建后默认停用。";
  element("schedule-name").value = row?.name || "";
  element("schedule-kind").value = daily ? "daily" : value.kind || initialKind;
  element("schedule-timezone").value = value.timezone || Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  element("schedule-time").value = daily ? daily[2].padStart(2, "0") + ":" + daily[1].padStart(2, "0") : "09:00";
  element("schedule-expression").value = value.expression || "0 9 * * 1-5";
  element("schedule-interval").value = value.interval_seconds || "";
  element("schedule-start").value = value.start_at || "";
  element("schedule-prompt").value = value.prompt || "";
  const state = scheduleOptions = {
    api: client, id: row?.id, edited: new Set(),
    choices: { session_id: workspace.sessions, skills: [], context_from: [] },
  };
  renderScheduleOptions(state, value);
  element("schedule-execution").open = Boolean(value.session_id || value.skills?.length ||
    value.context_from?.length || value.continuity);
  element("schedule-execution-status").textContent = "正在读取会话、技能和上游计划…";
  element("schedule-dialog-status").textContent = "";
  delete element("schedule-dialog-status").dataset.tone;
  updateScheduleControls();
  const trigger = document.activeElement?.closest("#schedule-section") ? document.activeElement : element("schedule-add");
  showDialog(element("schedule-dialog"), trigger);
  element("schedule-name").focus();
  void loadScheduleChoices(state);
}

function closeScheduleAdd() {
  if (scheduleBusy) return;
  if (element("schedule-dialog").open) element("schedule-dialog").close();
}

async function submitSchedule() {
  const api = client;
  if (!api || scheduleBusy) return;
  const target = scheduleEditTarget;
  const name = element("schedule-name").value.trim();
  const prompt = element("schedule-prompt").value.trim();
  const kind = element("schedule-kind").value;
  const timezone = element("schedule-timezone").value.trim();
  const status = element("schedule-dialog-status");
  const required = ["name", "timezone", "prompt", { daily: "time", cron: "expression", once: "start", interval: "interval" }[kind]];
  const invalid = required.map((field) => element("schedule-" + field))
    .find((input) => !input.value.trim() || !input.checkValidity());
  if (invalid) {
    status.textContent = "请填写高亮的计划字段，并核对时间或间隔格式。";
    invalid.focus();
    return;
  }
  const value = {
    ...target?.value,
    kind: kind === "daily" ? "cron" : kind,
    timezone,
    prompt,
    expression: kind === "cron" ? element("schedule-expression").value.trim() : "",
    interval_seconds: kind === "interval" ? element("schedule-interval").valueAsNumber : null,
    start_at: ["once", "interval"].includes(kind) ? element("schedule-start").value.trim() || null : null,
  };
  for (const input of element("schedule-execution").querySelectorAll("[data-schedule-field]")) {
    const key = input.dataset.scheduleField;
    if (scheduleOptions?.edited.has(key)) value[key] = scheduleField(input);
  }
  for (const key of ["skills", "context_from"]) {
    if (value[key]?.length > 4) {
      status.textContent = "技能和上游计划各最多可选 4 项。";
      return;
    }
  }
  if (kind === "daily") {
    const [hour, minute] = element("schedule-time").value.split(":").map(Number);
    value.expression = `${minute} ${hour} * * *`;
  }
  scheduleBusy = true;
  updateScheduleControls();
  status.dataset.tone = "muted";
  status.textContent = target ? "正在保存…" : "正在创建…";
  try {
    const signal = AbortSignal.timeout(15000);
    const saved = target
      ? await api.saveSchedule({ ...target, name, value }, target.enabled, signal)
      : await api.createSchedule(name, value, signal);
    if (api !== client) return;
    scheduleEditTarget = null;
    element("schedule-dialog").close();
    await loadSchedules();
    if (api === client) element("schedule-status").textContent =
      (target ? "已保存「" : "已创建「") + (saved.name || name) + "」。";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      element("schedule-dialog").close();
      expireConnection();
      return;
    }
    delete status.dataset.tone;
    if (target && error instanceof RequestError && error.status === 409) {
      try {
        const fresh = await api.schedule(target.id, AbortSignal.timeout(10000));
        if (api !== client) return;
        scheduleEditTarget = fresh;
        if (scheduleOptions) renderScheduleOptions(scheduleOptions, fresh.value);
        status.textContent = "计划已更新至修订 " + fresh.revision + "。草稿仍在，请核对后再保存。";
      } catch (readError) {
        if (api !== client) return;
        if (readError instanceof RequestError && readError.status === 401) expireConnection();
        else status.textContent = "无法读取最新修订。草稿仍在，请先核对计划状态。";
      }
      return;
    }
    status.textContent = error instanceof RequestError && error.status === 422 ?
      "计划未被接受。请核对时区、周期、时间和提醒内容。" :
      "保存结果待核对。请先刷新计划列表确认后再操作。";
  } finally {
    if (api === client) {
      scheduleBusy = false;
      updateScheduleControls();
    }
  }
}

function schedulePattern(value) {
  const zone = value.timezone ? " · " + value.timezone : "";
  if (value.kind === "interval" && Number.isInteger(value.interval_seconds)) {
    return (value.interval_seconds % 60 === 0
      ? "每 " + value.interval_seconds / 60 + " 分钟"
      : "每 " + value.interval_seconds + " 秒") + zone;
  }
  if (value.kind === "once" && value.start_at) return "一次 · " + value.start_at + zone;
  return String(value.expression || "") + zone;
}

function resetScheduleViews() {
  proactiveRules.reset();
  scheduleRequest += 1;
  scheduleRows = [];
  scheduleCursor = null;
  scheduleBusy = scheduleDeleteBusy = scheduleToggleBusy = false;
  scheduleEditTarget = scheduleDeleteTarget = scheduleToggleTarget = null;
  scheduleOptions = null;
  scheduleHistory.reset();
  for (const id of ["schedule-dialog", "schedule-delete-dialog", "schedule-toggle-dialog"]) {
    if (element(id).open) element(id).close();
  }
  element("schedule-archived").checked = false;
  element("schedule-more").hidden = true;
  element("schedule-list").replaceChildren();
}

async function loadSchedules(more = false) {
  const api = client;
  if (!api || (more && !scheduleCursor)) return;
  const request = ++scheduleRequest;
  const status = element("schedule-status");
  const next = element("schedule-more");
  status.textContent = "正在读取…";
  next.disabled = true;
  try {
    const result = await api.schedules(
      more ? scheduleCursor : null, element("schedule-archived").checked, AbortSignal.timeout(10000),
    );
    if (api !== client || request !== scheduleRequest) return;
    scheduleCursor = result.nextAfter;
    scheduleRows = more ? [...scheduleRows, ...result.items] : result.items;
    next.hidden = !scheduleCursor;
    element("schedule-list").replaceChildren(...scheduleRows.map((row) => {
      const item = document.createElement("li");
      item.className = "schedule-row";
      const name = document.createElement("strong");
      name.textContent = row.name;
      const side = document.createElement("div");
      side.className = "schedule-side";
      const detail = document.createElement("span");
      detail.className = "work-detail";
      detail.textContent = (row.deletedAt ? "已归档" : row.enabled ? "已启用" : "未启用") +
        " · " + schedulePattern(row.value);
      const toggle = document.createElement("button");
      toggle.type = "button";
      toggle.className = "inline-button";
      toggle.textContent = row.enabled ? "停用" : "启用";
      toggle.addEventListener("click", () => openScheduleToggle(row));
      const edit = document.createElement("button");
      edit.type = "button";
      edit.className = "inline-button";
      edit.textContent = "编辑";
      edit.addEventListener("click", () => openScheduleForm(row));
      const history = document.createElement("button");
      history.type = "button";
      history.className = "inline-button";
      history.textContent = "历史";
      history.addEventListener("click", () => scheduleHistory.open(row, history));
      const rule = child("button", "主动规则", "inline-button");
      rule.type = "button";
      rule.addEventListener("click", () => proactiveRules.openSchedule(row.id));
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "inline-button danger-text";
      remove.textContent = "删除";
      remove.addEventListener("click", () => openScheduleDelete(row));
      if (row.deletedAt) side.append(detail, history);
      else side.append(detail, edit, history, rule, toggle, remove);
      item.append(name, side);
      return item;
    }));
    element("schedule-empty").hidden = scheduleRows.length > 0;
    status.textContent = "";
  } catch (error) {
    if (api !== client || request !== scheduleRequest) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    status.textContent = "暂时无法读取计划。可以稍后刷新。";
  } finally {
    if (api === client && request === scheduleRequest) next.disabled = false;
  }
}

function updateScheduleDeleteControls() {
  for (const id of ["schedule-delete-confirm", "schedule-delete-cancel", "close-schedule-delete"]) {
    element(id).disabled = scheduleDeleteBusy;
  }
}

function openScheduleDelete(row) {
  if (!client || !row || !Number.isInteger(row.revision)) return;
  scheduleDeleteTarget = row;
  element("schedule-delete-name").textContent =
    "「" + row.name + "」 · " + schedulePattern(row.value);
  element("schedule-delete-status").textContent = "";
  scheduleDeleteBusy = false;
  updateScheduleDeleteControls();
  element("schedule-delete-dialog").showModal();
  element("schedule-delete-cancel").focus();
}

function closeScheduleDelete() {
  if (scheduleDeleteBusy) return;
  if (element("schedule-delete-dialog").open) element("schedule-delete-dialog").close();
}

async function confirmScheduleDelete() {
  const api = client;
  const target = scheduleDeleteTarget;
  if (!api || !target || scheduleDeleteBusy) return;
  const status = element("schedule-delete-status");
  scheduleDeleteBusy = true;
  updateScheduleDeleteControls();
  status.dataset.tone = "muted";
  status.textContent = "正在删除…";
  try {
    await api.archiveSchedule(target.id, target.revision, AbortSignal.timeout(15000));
    if (api !== client) return;
    element("schedule-delete-dialog").close();
    await loadSchedules();
    element("schedule-status").textContent = "已删除「" + target.name + "」。";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      element("schedule-delete-dialog").close();
      expireConnection();
      return;
    }
    delete status.dataset.tone;
    if (error instanceof RequestError && (error.status === 409 || error.status === 404)) {
      element("schedule-delete-dialog").close();
      await loadSchedules();
      element("schedule-status").textContent = "计划已经变化，已重新读取。";
      return;
    }
    status.textContent = "暂时无法删除这个计划。可以再试一次。";
  } finally {
    scheduleDeleteBusy = false;
    scheduleDeleteTarget = null;
    updateScheduleDeleteControls();
  }
}

function updateScheduleToggleControls() {
  for (const id of ["schedule-toggle-confirm", "schedule-toggle-cancel", "close-schedule-toggle"]) {
    element(id).disabled = scheduleToggleBusy;
  }
}

function openScheduleToggle(row) {
  if (!client || !row || !Number.isInteger(row.revision)) return;
  scheduleToggleTarget = row;
  const enable = !row.enabled;
  element("schedule-toggle-title").textContent = enable ? "启用计划？" : "停用计划？";
  element("schedule-toggle-copy").textContent = enable ?
    "启用后，角色会在设定时间自动运行这条例行提醒。" :
    "停用后，这条计划不再自动运行；已发生的运行保持。";
  element("schedule-toggle-name").textContent =
    "「" + row.name + "」 · " + schedulePattern(row.value);
  element("schedule-toggle-confirm").textContent = enable ? "启用" : "停用";
  element("schedule-toggle-confirm").dataset.enable = enable ? "true" : "false";
  element("schedule-toggle-status").textContent = "";
  scheduleToggleBusy = false;
  updateScheduleToggleControls();
  element("schedule-toggle-dialog").showModal();
  element("schedule-toggle-cancel").focus();
}

function closeScheduleToggle() {
  if (scheduleToggleBusy) return;
  if (element("schedule-toggle-dialog").open) element("schedule-toggle-dialog").close();
}

async function confirmScheduleToggle() {
  const api = client;
  const target = scheduleToggleTarget;
  if (!api || !target || scheduleToggleBusy) return;
  const enable = !target.enabled;
  const status = element("schedule-toggle-status");
  scheduleToggleBusy = true;
  updateScheduleToggleControls();
  status.dataset.tone = "muted";
  status.textContent = enable ? "正在启用…" : "正在停用…";
  try {
    await api.saveSchedule(target, enable, AbortSignal.timeout(15000));
    if (api !== client) return;
    element("schedule-toggle-dialog").close();
    await loadSchedules();
    element("schedule-status").textContent = (enable ? "已启用「" : "已停用「") + target.name + "」。";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      element("schedule-toggle-dialog").close();
      expireConnection();
      return;
    }
    delete status.dataset.tone;
    if (error instanceof RequestError && (error.status === 409 || error.status === 404)) {
      element("schedule-toggle-dialog").close();
      await loadSchedules();
      element("schedule-status").textContent = "计划已经变化，已重新读取。";
      return;
    }
    status.textContent = "暂时无法更新计划。可以再试一次。";
  } finally {
    scheduleToggleBusy = false;
    scheduleToggleTarget = null;
    updateScheduleToggleControls();
  }
}

async function loadChannels() {
  const api = client;
  if (!api) return;
  const status = element("channel-status");
  status.textContent = "正在读取…";
  try {
    const rows = await api.channels(AbortSignal.timeout(10000));
    if (api !== client) return;
    element("channel-list").replaceChildren(...rows.map((row) => {
      const item = document.createElement("li");
      item.className = "schedule-row";
      const name = document.createElement("strong");
      name.textContent = row.name;
      const detail = document.createElement("span");
      detail.className = "work-detail";
      detail.textContent = (row.driver || "渠道") + " · " +
        (row.available ? "可用" : row.error ? "不可用" : "未启用");
      item.append(name, detail);
      return item;
    }));
    element("channel-empty").hidden = rows.length > 0;
    status.textContent = "";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    status.textContent = "暂时无法读取渠道。可以稍后刷新。";
  }
}

async function loadMemory() {
  const api = client;
  if (!api || page !== "files") return false;
  const status = element("memory-status");
  status.textContent = "正在读取长期记忆…";
  element("memory-empty").hidden = true;
  try {
    const rows = await api.memories(AbortSignal.timeout(10000));
    if (api !== client || page !== "files") return false;
    renderMemoryRows(rows);
    element("memory-empty").hidden = rows.length > 0;
    status.textContent = "";
    return true;
  } catch (error) {
    if (api !== client) return false;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return false;
    }
    status.textContent = "暂时无法读取长期记忆。可以重新打开这个页面再试。";
    return false;
  }
}

function memoryRecord(row) {
  const item = child("li", "");
  const pick = child("input", "");
  pick.type = "checkbox";
  pick.className = "memory-pick";
  pick.setAttribute("aria-label", "选择事实 " + row.id);
  pick.dataset.memoryId = row.id;
  pick.dataset.revision = String(row.revision ?? "");
  pick.disabled = semanticBusy;
  pick.checked = memorySelection.has(row.id);
  pick.addEventListener("change", updateMemorySelection);
  const body = child("div", "");
  body.append(child("p", row.content, "memory-content"));
  const kinds = { fact: "事实", preference: "偏好", event: "事件", relationship: "关系", identity: "身份" };
  const meta = [kinds[row.kind] || row.kind, row.pinned ? "置顶" : "", formatDate(row.at, timeFormat)]
    .filter(Boolean).join(" · ");
  if (meta) body.append(child("p", meta, "memory-meta"));
  const forget = child("button", "忘记", "work-action");
  forget.type = "button";
  forget.addEventListener("click", () => openMemoryForget(row));
  const source = child("button", "来源与修订", "work-action");
  source.type = "button";
  source.addEventListener("click", () => void openMemorySource(row));
  item.append(pick, body, forget, source);
  return item;
}

/** 记录勾选（memory_id+revision 对）；生成候选要求 2–32 条同空间事实，数量在提交前核对。 */
function updateMemorySelection() {
  memorySelection = new Map([...document.querySelectorAll("#memory-list .memory-pick:checked")]
    .map((pick) => [pick.dataset.memoryId, Number(pick.dataset.revision)])
    .filter(([, revision]) => Number.isInteger(revision)));
  element("semantic-propose").textContent =
    memorySelection.size ? "生成相关候选（已选 " + memorySelection.size + " 条）" : "生成相关候选";
  element("organization-propose").textContent =
    memorySelection.size ? "生成整理提案（已选 " + memorySelection.size + " 条）" : "生成整理提案";
}

/** 只允许选择当前记忆列表已渲染的行；切列表或切空间后选择自然失效。 */
function clearMemorySelection() {
  memorySelection = new Map();
  element("semantic-propose").textContent = "生成相关候选";
  element("organization-propose").textContent = "生成整理提案";
}

function updateSemanticControls() {
  for (const id of ["semantic-batches", "semantic-refresh", "semantic-detail-refresh",
    "semantic-index", "semantic-propose"]) {
    element(id).disabled = semanticBusy;
  }
  element("semantic-more").disabled = semanticBusy || !semanticCursor;
  for (const pick of document.querySelectorAll("#memory-list .memory-pick")) pick.disabled = semanticBusy;
}

function clearSemanticState() {
  semanticBatchToken += 1;
  semanticBusy = false;
  semanticBatches = [];
  semanticCursor = "";
  semanticDetail = null;
  semanticIndexCursor = "";
  element("semantic-batches").replaceChildren(new Option("选择语义批次", ""));
  element("semantic-detail").replaceChildren();
  for (const id of ["semantic-status", "semantic-index-status"]) element(id).textContent = "";
  element("semantic-more").hidden = true;
  updateSemanticControls();
}

/** 批次列表与向量状态：不可用时如实显示原因，批次照常可回看。 */
async function loadSemanticBatches(more = false) {
  const api = client;
  if (!api || page !== "files") return;
  const token = ++semanticBatchToken;
  try {
    const result = await api.semanticBatches(more ? semanticCursor : "", AbortSignal.timeout(10000));
    if (token !== semanticBatchToken || api !== client) return;
    const select = element("semantic-batches");
    if (!more) select.replaceChildren(new Option("选择语义批次", ""));
    for (const row of result.items) {
      select.append(new Option(
        (row.at ? row.at.slice(0, 19).replace("T", " ") + " · " : "") +
        (row.candidateCount !== null ? row.candidateCount + " 项候选 · " : "") + row.id.slice(0, 8),
        row.id,
      ));
    }
    semanticBatches = more ? semanticBatches.concat(result.items) : result.items;
    semanticCursor = result.nextAfter;
    element("semantic-more").hidden = !semanticCursor;
    element("semantic-status").textContent = result.vectorAvailable ?
      "本地向量可用" + (result.vectorVersion ? "：" + result.vectorVersion : "") + "，可混合召回。" :
      "当前使用全文检索" + (result.vectorReason ? "：" + result.vectorReason : "") +
      "。建立索引或配置本地向量前，语义候选不可用。";
  } catch (error) {
    if (token !== semanticBatchToken || api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    element("semantic-status").textContent = "暂时无法读取语义批次。可以重新打开这个页面再试。";
  }
}

async function refreshSemanticDetail() {
  const api = client;
  const identity = element("semantic-batches").value;
  element("semantic-detail").replaceChildren();
  semanticDetail = null;
  if (!api || !identity) return;
  const token = semanticBatchToken;
  try {
    const detail = await api.semanticDetail(identity, AbortSignal.timeout(10000));
    if (token !== semanticBatchToken || api !== client) return;
    semanticDetail = detail;
    renderSemanticDetail(detail);
  } catch (error) {
    if (token !== semanticBatchToken || api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    element("semantic-status").textContent = "暂时无法读取这个语义批次。可以重新选择再试。";
  }
}

function renderSemanticDetail(detail) {
  const host = element("semantic-detail");
  host.replaceChildren();
  const heading = child("p", "批次 " + detail.id.slice(0, 8) + " · " +
    (detail.sourceCount ?? "?") + " 条来源 · " +
    (detail.candidateCount ?? "?") + " 项相关候选" +
    (detail.version ? " · " + detail.version : "") +
    (detail.valid ? "" : "；来源、恢复代次或本地模型已变化，旧正文不再显示。"), "work-detail");
  host.append(heading);
  if (!detail.links.length) {
    host.append(child("p", "本批次没有相关候选。", "work-detail"));
    return;
  }
  for (const link of detail.links) {
    const card = child("article", "", "semantic-link");
    const similarity = link.similarityMicro === null ?
      "相似度未知" : "相似度 " + (link.similarityMicro / 1000000).toFixed(3) + "（不是同义或事实正确性证明）";
    card.append(child("p", link.state + " · " + similarity, "memory-meta"));
    const pair = child("p", "");
    for (const side of [link.left, link.right]) {
      pair.append(child("span", side.memoryId.slice(0, 8) + " 修订 " + side.revision + "：" +
        (side.content ?? "来源不可用"), "memory-quote"));
    }
    card.append(pair);
    card.append(child("p", "仅标记相关，不合并、删除或抑制召回。", "memory-meta"));
    const choices = detail.valid && link.valid ?
      link.state === "pending" ? [["apply", "标记为相关"], ["reject", "拒绝关联"]] :
      link.state === "accepted" ? [["undo", "撤销关联"]] : [] : [];
    for (const [decision, label] of choices) {
      const button = child("button", label, "work-action");
      button.type = "button";
      button.disabled = semanticBusy;
      button.addEventListener("click", () => openSemanticDecide(link, decision, label));
      card.append(button);
    }
    host.append(card);
  }
}

let semanticDecideTarget = null;

/** 决定确认框默认取消，Esc 恢复原按钮焦点。 */
function openSemanticDecide(link, decision, label) {
  if (!client || semanticBusy || !semanticDetail?.valid || !link.valid) return;
  semanticDecideTarget = { link, decision };
  element("semantic-decide-copy").textContent =
    "空间 " + connection.agentId + "；候选 " + link.id.slice(0, 8) +
    "。两条事实原文与来源保留，关联可撤销，召回仍独立进行。";
  element("semantic-decide-status").textContent = "";
  element("semantic-decide-confirm").textContent = label;
  element("semantic-decide-dialog").showModal();
  element("semantic-decide-cancel").focus();
}

function closeSemanticDecide() {
  if (semanticBusy) return;
  const dialog = element("semantic-decide-dialog");
  if (dialog.open) dialog.close();
  const trigger = element("semantic-detail").querySelector("button:not([disabled])");
  trigger?.focus();
}

async function submitSemanticDecide() {
  const api = client;
  const target = semanticDecideTarget;
  if (!api || semanticBusy || !target || !semanticDetail) return;
  const { link, decision } = target;
  semanticBusy = true;
  updateSemanticControls();
  const status = element("semantic-decide-status");
  try {
    await api.decideSemanticLink(
      link.id, link.revision, link.fingerprint, semanticDetail.historyEpoch, decision,
      AbortSignal.timeout(12000),
    );
    if (api !== client) return;
    semanticBusy = false;
    element("semantic-decide-dialog").close();
    await refreshSemanticDetail();
    if (semanticDetail) renderSemanticDetail(semanticDetail);
    element("semantic-decide-confirm").focus();
  } catch (error) {
    if (api !== client) return;
    semanticBusy = false;
    if (error instanceof RequestError && error.status === 401) {
      element("semantic-decide-dialog").close();
      expireConnection();
      return;
    }
    if (error instanceof RequestError && (error.status === 409 || error.status === 422)) {
      status.textContent = "候选或来源已变化（" + (error.code || "冲突") + "）。请刷新批次后重新核对。";
      return;
    }
    status.textContent = "未能确认结果。请关闭后刷新服务端状态核查，不要直接重试。";
  } finally {
    if (api === client) updateSemanticControls();
  }
}

/** 逐页建立向量索引：单页 32 条，再次点击从上次游标继续。 */
async function buildSemanticIndex() {
  const api = client;
  if (!api || semanticBusy) return;
  semanticBusy = true;
  updateSemanticControls();
  const status = element("semantic-index-status");
  try {
    const result = await api.buildMemoryIndex(semanticIndexCursor, AbortSignal.timeout(20000));
    if (api !== client) return;
    const ready = result.items.filter((row) => row.state === "ready").length;
    semanticIndexCursor = result.nextAfter;
    status.textContent = "本页 " + result.items.length + " 条，已就绪 " + ready + " 条；" +
      (semanticIndexCursor ? "可继续建立下一页。" : "已到末尾，再次点击将从头检查。");
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    status.textContent = "暂时无法建立索引。可以再试一次。";
  } finally {
    if (api === client) {
      semanticBusy = false;
      updateSemanticControls();
    }
  }
}

let semanticProposeKeys = new Map();

/** 生成候选：key 按选择组合幂等；同一组合重复提交复用同一 key，不换标识重发。 */
async function proposeSemantic() {
  const api = client;
  if (!api || semanticBusy) return;
  const sources = [...memorySelection.entries()].map(([memoryId, revision]) => ({ memoryId, revision }));
  const status = element("semantic-status");
  if (sources.length < 2 || sources.length > 32) {
    status.textContent = "先在上方选择 2–32 条已建立索引的事实。";
    return;
  }
  semanticBusy = true;
  updateSemanticControls();
  try {
    const identity = connection.agentId + "::" + JSON.stringify(sources);
    if (!semanticProposeKeys.has(identity)) {
      if (semanticProposeKeys.size >= 64) semanticProposeKeys.clear();
      semanticProposeKeys.set(identity, crypto.randomUUID());
    }
    const key = semanticProposeKeys.get(identity);
    const batchId = await api.proposeSemantics(key, sources, AbortSignal.timeout(20000));
    if (api !== client) return;
    await loadSemanticBatches();
    if (api !== client) return;
    element("semantic-batches").value = batchId;
    await refreshSemanticDetail();
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    if (error instanceof RequestError && error.status === 503) {
      status.textContent = "本地向量不可用，无法生成候选。先用「建立索引」检查，或查看降级原因。";
      return;
    }
    status.textContent = error instanceof RequestError && error.status === 422 ?
      "所选事实尚未建立索引或不在同一作用域，先建立索引再试。" :
      "暂时无法生成候选。可以再试一次。";
  } finally {
    if (api === client) {
      semanticBusy = false;
      updateSemanticControls();
      if (semanticDetail) renderSemanticDetail(semanticDetail);
    }
  }
}

function updateOrganizationControls() {
  for (const id of ["organization-batches", "organization-refresh", "organization-detail-refresh",
    "organization-propose"]) {
    element(id).disabled = organizationBusy;
  }
  element("organization-more").disabled = organizationBusy || organizationCursor === null;
  element("organization-cancel").disabled = organizationBusy;
  element("organization-cancel").hidden = !organizationDetail ||
    !["queued", "ready"].includes(organizationDetail.state);
  for (const pick of document.querySelectorAll("#memory-list .memory-pick")) pick.disabled = semanticBusy;
}

function clearOrganizationState() {
  organizationToken += 1;
  organizationBusy = false;
  organizationBatches = [];
  organizationCursor = null;
  organizationDetail = null;
  organizationDecideTarget = null;
  organizationCancelTarget = null;
  element("organization-batches").replaceChildren(new Option("选择整理批次", ""));
  element("organization-detail").replaceChildren();
  element("organization-status").textContent = "";
  element("organization-more").hidden = true;
  element("organization-cancel").hidden = true;
  updateOrganizationControls();
}

/** 整理批次列表：服务端按 sequence 升序返回，游标取自最后一批。 */
async function loadOrganizationBatches(more = false) {
  const api = client;
  if (!api || page !== "files") return;
  const token = ++organizationToken;
  try {
    const result = await api.organizationBatches(more ? organizationCursor : null, AbortSignal.timeout(10000));
    if (token !== organizationToken || api !== client) return;
    const select = element("organization-batches");
    if (!more) select.replaceChildren(new Option("选择整理批次", ""));
    const labels = {
      queued: "处理中", ready: "待决定", complete: "已完成",
      cancelled: "已取消", invalidated: "已失效", failed: "失败",
    };
    for (const row of result.items) {
      select.append(new Option(
        (row.at ? row.at.slice(0, 19).replace("T", " ") + " · " : "") +
        (labels[row.state] || row.state) + " · " +
        (row.candidateCount !== null ? row.candidateCount + " 项候选 · " : "") + row.id.slice(0, 8),
        row.id,
      ));
    }
    organizationBatches = more ? organizationBatches.concat(result.items) : result.items;
    organizationCursor = result.nextAfter;
    element("organization-more").hidden = organizationCursor === null;
  } catch (error) {
    if (token !== organizationToken || api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    element("organization-status").textContent = "暂时无法读取整理批次。可以重新打开这个页面再试。";
  }
}

async function refreshOrganizationDetail() {
  const api = client;
  const identity = element("organization-batches").value;
  element("organization-detail").replaceChildren();
  organizationDetail = null;
  updateOrganizationControls();
  if (!api || !identity) return;
  const token = organizationToken;
  try {
    const detail = await api.organizationDetail(identity, AbortSignal.timeout(10000));
    if (token !== organizationToken || api !== client) return;
    organizationDetail = detail;
    renderOrganizationDetail(detail);
  } catch (error) {
    if (token !== organizationToken || api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    element("organization-status").textContent = "暂时无法读取这个整理批次。可以重新选择再试。";
  }
}

function organizationStateLabel(state, errorCode) {
  const labels = {
    queued: "提案准备中", ready: "待逐条决定", complete: "已决定完毕",
    cancelled: "已取消", invalidated: "已失效：来源或代次变化，旧正文不再显示", failed: "失败" + (errorCode ? "（" + errorCode + "）" : ""),
  };
  return labels[state] || state;
}

function renderOrganizationDetail(detail) {
  const host = element("organization-detail");
  host.replaceChildren();
  const heading = child("p", "批次 " + detail.id.slice(0, 8) + " · " +
    (detail.sourceCount ?? "?") + " 条来源 · " + (detail.candidateCount ?? "?") + " 项候选 · " +
    organizationStateLabel(detail.state, detail.errorCode) +
    (detail.valid || ["invalidated"].includes(detail.state) ? "" : "；代次或策略已变化。"), "work-detail");
  host.append(heading);
  if (!detail.candidates.length) {
    host.append(detail.state === "queued" ?
      child("p", "提案正在准备，稍后点「重读批次」查看候选。", "work-detail") :
      child("p", "本批次没有重复候选。", "work-detail"));
    updateOrganizationControls();
    return;
  }
  for (const candidate of detail.candidates) {
    const card = child("article", "", "semantic-link");
    card.append(child("p", candidate.state + " · 保留与重复内容相同，召回独立进行。", "memory-meta"));
    const pair = child("p", "");
    for (const [role, side] of [["保留", candidate.keep], ["重复", candidate.duplicate]]) {
      pair.append(child("span", role + " " + side.memoryId.slice(0, 8) + " 修订 " + side.revision + "：" +
        (side.content ?? "来源不可用"), "memory-quote"));
    }
    card.append(pair);
    card.append(child("p", "应用后重复事实不再独立召回，可撤销恢复；原文与来源始终保留。", "memory-meta"));
    const choices = detail.valid && candidate.valid && ["ready", "complete"].includes(detail.state) ?
      candidate.state === "pending" ? [["apply", "应用合并"], ["reject", "拒绝提案"]] :
      candidate.state === "applied" ? [["undo", "撤销合并"]] : [] : [];
    for (const [decision, label] of choices) {
      const button = child("button", label, "work-action");
      button.type = "button";
      button.disabled = organizationBusy;
      button.addEventListener("click", () => openOrganizationDecide(candidate, decision, label));
      card.append(button);
    }
    host.append(card);
  }
  updateOrganizationControls();
}

/** 决定确认框默认取消，Esc 恢复原按钮焦点。 */
function openOrganizationDecide(candidate, decision, label) {
  if (!client || organizationBusy || !organizationDetail?.valid || !candidate.valid) return;
  organizationDecideTarget = { candidate, decision };
  element("organization-decide-copy").textContent =
    "空间 " + connection.agentId + "；候选 " + candidate.id.slice(0, 8) +
    (decision === "apply" ? "。应用后重复事实不再独立召回，可随时撤销。" :
      decision === "reject" ? "。拒绝后本候选关闭，两条事实照常独立召回。" :
        "。撤销后两条事实恢复独立召回。");
  element("organization-decide-status").textContent = "";
  element("organization-decide-confirm").textContent = label;
  element("organization-decide-dialog").showModal();
  element("organization-decide-cancel").focus();
}

function closeOrganizationDecide() {
  if (organizationBusy) return;
  const dialog = element("organization-decide-dialog");
  if (dialog.open) dialog.close();
  const trigger = element("organization-detail").querySelector("button:not([disabled])");
  trigger?.focus();
}

async function submitOrganizationDecide() {
  const api = client;
  const target = organizationDecideTarget;
  if (!api || organizationBusy || !target || !organizationDetail) return;
  const { candidate, decision } = target;
  organizationBusy = true;
  updateOrganizationControls();
  const status = element("organization-decide-status");
  try {
    await api.decideOrganization(
      candidate.id, candidate.revision, candidate.fingerprint, organizationDetail.historyEpoch, decision,
      AbortSignal.timeout(12000),
    );
    if (api !== client) return;
    organizationBusy = false;
    element("organization-decide-dialog").close();
    await refreshOrganizationDetail();
  } catch (error) {
    if (api !== client) return;
    organizationBusy = false;
    if (error instanceof RequestError && error.status === 401) {
      element("organization-decide-dialog").close();
      expireConnection();
      return;
    }
    if (error instanceof RequestError && (error.status === 409 || error.status === 422)) {
      status.textContent = "候选或来源已变化（" + (error.code || "冲突") + "）。请重读批次后重新核对，不要换标识重发。";
      return;
    }
    status.textContent = "未能确认结果。请关闭后重读批次核查服务端状态，不要直接重试。";
  } finally {
    if (api === client) updateOrganizationControls();
  }
}

function openOrganizationCancel() {
  if (!client || organizationBusy || !organizationDetail || !["queued", "ready"].includes(organizationDetail.state)) return;
  organizationCancelTarget = { batch: organizationDetail };
  element("organization-cancel-copy").textContent =
    "批次 " + organizationDetail.id.slice(0, 8) + " 尚未决定完毕。取消后未决定的候选全部关闭，已应用的合并保留并可撤销。";
  element("organization-cancel-status").textContent = "";
  element("organization-cancel-dialog").showModal();
  element("organization-cancel-keep").focus();
}

function closeOrganizationCancel() {
  if (organizationBusy) return;
  const dialog = element("organization-cancel-dialog");
  if (dialog.open) dialog.close();
  element("organization-cancel").focus();
}

async function submitOrganizationCancel() {
  const api = client;
  const target = organizationCancelTarget;
  if (!api || organizationBusy || !target) return;
  organizationBusy = true;
  updateOrganizationControls();
  const status = element("organization-cancel-status");
  try {
    await api.cancelOrganization(target.batch.id, target.batch.revision, AbortSignal.timeout(12000));
    if (api !== client) return;
    organizationBusy = false;
    element("organization-cancel-dialog").close();
    await refreshOrganizationDetail();
    await loadOrganizationBatches();
  } catch (error) {
    if (api !== client) return;
    organizationBusy = false;
    if (error instanceof RequestError && error.status === 401) {
      element("organization-cancel-dialog").close();
      expireConnection();
      return;
    }
    if (error instanceof RequestError && (error.status === 409 || error.status === 422)) {
      status.textContent = "批次已变化（" + (error.code || "冲突") + "）。请关闭后重读批次再试。";
      return;
    }
    status.textContent = "未能确认结果。请关闭后重读批次核查服务端状态，不要直接重试。";
  } finally {
    if (api === client) updateOrganizationControls();
  }
}

let organizationProposeKeys = new Map();

/** 生成整理提案：key 按选择组合幂等；同一组合重复提交复用同一 key，不换标识重发。 */
async function proposeOrganizationBatch() {
  const api = client;
  if (!api || organizationBusy) return;
  const sources = [...memorySelection.entries()].map(([memoryId, revision]) => ({ memoryId, revision }));
  const status = element("organization-status");
  if (sources.length < 2 || sources.length > 32) {
    status.textContent = "先在上方选择 2–32 条事实；整理只针对内容完全相同的事实。";
    return;
  }
  organizationBusy = true;
  updateOrganizationControls();
  try {
    const identity = connection.agentId + "::" + JSON.stringify(sources);
    if (!organizationProposeKeys.has(identity)) {
      if (organizationProposeKeys.size >= 64) organizationProposeKeys.clear();
      organizationProposeKeys.set(identity, crypto.randomUUID());
    }
    const key = organizationProposeKeys.get(identity);
    const detail = await api.proposeOrganization(key, sources, AbortSignal.timeout(20000));
    if (api !== client) return;
    await loadOrganizationBatches();
    if (api !== client) return;
    element("organization-batches").value = detail.id;
    await refreshOrganizationDetail();
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    if (error instanceof RequestError && error.status === 503) {
      status.textContent = "整理队列已满，稍后再试。";
      return;
    }
    status.textContent = error instanceof RequestError && error.status === 422 ?
      "所选事实不在同一空间或修订已变化，重选后再试。" :
      "暂时无法生成整理提案。可以再试一次。";
  } finally {
    if (api === client) {
      organizationBusy = false;
      updateOrganizationControls();
    }
  }
}

/** 衰减状态与执行：状态如实显示；409 表示今天已跑过，强制重跑需显式确认。 */
async function loadDecayState() {
  const api = client;
  if (!api || page !== "files") return;
  try {
    const state = await api.decayState(AbortSignal.timeout(10000));
    if (api !== client) return;
    renderDecayState(state, null);
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    element("decay-status").textContent = "暂时无法读取衰减状态。可以重新打开这个页面再试。";
  }
}

function renderDecayState(state, note) {
  const detail = element("decay-detail");
  detail.replaceChildren();
  detail.append(child("p",
    (state.lastDecayDate ? "上次衰减 " + state.lastDecayDate : "从未执行衰减") +
    " · 累计降级 " + state.decayed + " 条 · 累计遗忘 " + state.forgotten + " 条", "work-detail"));
  if (note) detail.append(child("p", note, "memory-meta"));
}

async function runDecayPass(force) {
  const api = client;
  if (!api || decayBusy) return;
  decayBusy = true;
  element("decay-run").disabled = true;
  element("decay-force").disabled = true;
  const status = element("decay-status");
  try {
    const state = await api.runDecay(force, AbortSignal.timeout(20000));
    if (api !== client) return;
    element("decay-force").hidden = true;
    status.textContent = "";
    renderDecayState(state, force ? "本次为强制重跑。" : null);
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    if (error instanceof RequestError && error.status === 409) {
      status.textContent = "今天已执行过衰减。确有需要可强制重跑；否则等明天。";
      element("decay-force").hidden = false;
      return;
    }
    status.textContent = "暂时无法执行衰减。可以再试一次。";
  } finally {
    if (api === client) {
      decayBusy = false;
      element("decay-run").disabled = false;
      element("decay-force").disabled = false;
    }
  }
}

// ---------------------------------------------------------------- 人物与账号（W08.1）

function updatePeopleControls() {
  for (const id of ["people-select", "people-refresh", "people-owner", "people-add", "person-rename-name",
    "person-rename-save", "person-rename-discard", "account-channel", "account-external",
    "account-bind-save", "accounts-more", "doc-profile-content", "doc-profile-save",
    "doc-resident-content", "doc-resident-save", "person-doc-kind", "person-doc-object",
    "person-doc-import-save"]) {
    element(id).disabled = peopleBusy;
  }
  // 列表内的解除关联按钮随忙态统一刷新：加载期间渲染出的行不能停留在禁用态。
  for (const button of document.querySelectorAll("#accounts-list button")) button.disabled = peopleBusy;
  element("people-more").disabled = peopleBusy || !peopleCursor;
  updatePeopleEraseControls();
}

/** 结构化重置：列表、选择、账号与确认目标；名称草稿按人物保留，连接失效时才整体清空。 */
function resetPeopleView() {
  peopleToken += 1;
  peopleBusy = false;
  peopleRows = [];
  peopleCursor = "";
  peopleSelected = "";
  peopleAccounts = [];
  accountsCursor = "";
  accountBindTarget = null;
  peopleDetailRecord = null;
  personEraseTarget = null;
  element("people-select").replaceChildren(new Option("选择人物", ""));
  element("people-more").hidden = true;
  element("people-status").textContent = "";
  element("person-role").textContent = "";
  element("person-rename-name").value = "";
  element("person-rename-name").disabled = false;
  element("person-rename-discard").hidden = true;
  element("person-detail-status").textContent = "";
  element("accounts-list").replaceChildren();
  element("accounts-more").hidden = true;
  element("accounts-status").textContent = "";
  element("account-channel").value = "";
  element("account-external").value = "";
  for (const kind of ["profile", "resident"]) {
    element("doc-" + kind + "-content").value = "";
    element("doc-" + kind + "-discard").hidden = true;
    element("doc-" + kind + "-history").disabled = true;
    element("doc-" + kind + "-status").textContent = "";
  }
  element("person-doc-object").replaceChildren(new Option("选择已保存的 UTF-8 文件", ""));
  element("person-doc-import-status").textContent = "";
  element("person-erase-consent").checked = false;
  element("person-erase").disabled = true;
  updatePeopleControls();
}

function clearPeopleState() {
  resetPeopleView();
  peopleNameDrafts.clear();
  peopleNameDraft = null;
  peopleDocDrafts.clear();
  peopleObjects = [];
}

function renderPeopleOptions() {
  const select = element("people-select");
  select.replaceChildren(new Option("选择人物", ""));
  for (const row of peopleRows) {
    select.append(new Option((row.owner ? "所有者 · " : "") + row.name, row.id));
  }
  if (peopleSelected) select.value = peopleSelected;
  element("people-more").hidden = !peopleCursor;
}

/** 人物列表分页：after 为上一页最后一个人的 id；首次载入默认选第一个（通常是所有者）。 */
async function loadPeople(more = false) {
  const api = client;
  if (!api || page !== "files") return;
  const token = ++peopleToken;
  const status = element("people-status");
  if (!more) status.textContent = "正在读取人物…";
  try {
    const result = await api.peoplePage(more ? peopleCursor : "", AbortSignal.timeout(10000));
    if (token !== peopleToken || api !== client) return;
    const known = new Set(peopleRows.map((row) => row.id));
    peopleRows = more ? peopleRows.concat(result.items.filter((row) => !known.has(row.id))) : result.items;
    peopleCursor = result.nextAfter;
    if (!more) {
      peopleSelected = peopleRows.some((row) => row.id === peopleSelected) ?
        peopleSelected : (peopleRows[0]?.id || "");
    }
    renderPeopleOptions();
    status.textContent = "";
    updatePeopleControls();
    if (!more) void loadPeopleObjects();
    await loadPersonDetail();
  } catch (error) {
    if (token !== peopleToken || api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    status.textContent = "暂时无法读取人物列表。可以刷新再试。";
  }
}

async function showOwnerPerson() {
  const api = client;
  if (!api || peopleBusy || page !== "files") return;
  const selected = peopleSelected;
  const token = ++peopleToken;
  const status = element("people-status");
  status.textContent = "正在读取所有者档案…";
  try {
    const owner = await api.ownerPerson(AbortSignal.timeout(10000));
    if (token !== peopleToken || api !== client || page !== "files" || selected !== peopleSelected) return;
    const otherPeople = peopleRows.filter((item) => item.id !== owner.id);
    peopleRows = [owner, ...otherPeople];
    peopleSelected = owner.id;
    renderPeopleOptions();
    onPeopleSelectChange();
  } catch (error) {
    if (token !== peopleToken || api !== client || page !== "files") return;
    if (error instanceof RequestError && error.status === 401) expireConnection();
    else status.textContent = "暂时无法读取所有者档案。";
  }
}

/** 可导入对象列表：失败时保留下拉占位并提示，不阻塞人物详情。 */
async function loadPeopleObjects() {
  const api = client;
  if (!api || page !== "files") return;
  try {
    const result = await api.objectsPage("", AbortSignal.timeout(10000));
    if (api !== client) return;
    peopleObjects = result.items;
    const select = element("person-doc-object");
    const previous = select.value;
    select.replaceChildren(new Option("选择已保存的 UTF-8 文件", ""));
    for (const row of peopleObjects) {
      select.append(new Option(
        (row.sha256 ? row.sha256.slice(0, 16) + "… · " : "") + (row.bytes !== null ? row.bytes + " 字节" : "未知大小"),
        row.id,
      ));
    }
    if (peopleObjects.some((row) => row.id === previous)) select.value = previous;
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    element("person-doc-import-status").textContent = "暂时无法读取对象列表；导入前需要先上传文件。";
  }
}

function nameDraftKey(personId) {
  return connection.agentId + "/" + personId;
}

function renderAccounts() {
  const list = element("accounts-list");
  list.replaceChildren();
  for (const row of peopleAccounts) {
    const item = child("li", "");
    const body = child("div", "");
    body.append(child("p", row.channel + " · " + row.externalId, "memory-content"));
    body.append(child("p",
      (row.verification === "manual" ? "人工记录" : "通道核验") + " · 修订 " + row.revision, "memory-meta"));
    const unbind = child("button", "解除关联", "work-action");
    unbind.type = "button";
    unbind.disabled = peopleBusy;
    unbind.addEventListener("click", () => openAccountUnbind(row));
    item.append(body, unbind);
    list.append(item);
  }
}

/** 人物详情与账号一并回读；脏草稿保留内容，基准与修订随服务端刷新，服务端改名时如实提示。 */
async function loadPersonDetail() {
  const api = client;
  const token = peopleToken;
  const personId = peopleSelected;
  if (!api || page !== "files" || !personId) {
    element("person-role").textContent = "";
    element("accounts-list").replaceChildren();
    element("accounts-more").hidden = true;
    element("account-channel").value = "";
    element("account-external").value = "";
    return;
  }
    const status = element("person-detail-status");
  element("person-rename-name").disabled = true;
  try {
    const [person, accounts, profileDoc, residentDoc] = await Promise.all([
      api.personDetail(personId, AbortSignal.timeout(10000)),
      api.accountsPage(personId, "", AbortSignal.timeout(10000)),
      api.personalDocument(personId, "profile", AbortSignal.timeout(10000)),
      api.personalDocument(personId, "resident", AbortSignal.timeout(10000)),
    ]);
    if (token !== peopleToken || api !== client || peopleSelected !== personId) return;
    peopleDetailRecord = person;
    const row = peopleRows.find((item) => item.id === person.id);
    if (row) {
      row.name = person.name;
      row.revision = person.revision;
      row.owner = person.owner;
    }
    renderPeopleOptions();
    peopleAccounts = accounts.items;
    accountsCursor = accounts.nextAfter;
    renderAccounts();
    element("accounts-more").hidden = !accountsCursor;
    const key = nameDraftKey(personId);
    const draft = peopleNameDrafts.get(key);
    if (draft?.dirty) {
      const changed = draft.base !== person.name;
      // 草稿基准保持创建草稿时的名称，直到保存成功或放弃：并发重叠的两次详情回读
      // 都会得到同一个 changed 结论，后到的一次不能把「服务端名称已变」的提示清空。
      draft.revision = person.revision;
      peopleNameDraft = draft;
      element("person-rename-name").value = draft.content;
      element("person-rename-discard").hidden = false;
      status.textContent = changed ?
        "名称已被其他人改为「" + person.name + "」，你的草稿保留；再次保存将以最新修订提交。" : "";
    } else {
      peopleNameDraft = { content: person.name, base: person.name, revision: person.revision, dirty: false };
      peopleNameDrafts.set(key, peopleNameDraft);
      element("person-rename-name").value = person.name;
      element("person-rename-discard").hidden = true;
      status.textContent = "";
    }
    element("person-role").textContent = (person.owner ? "所有者人物（受保护）" : "普通人物") +
      " · 修订 " + person.revision;
    element("person-rename-name").disabled = false;
    renderPersonDoc("profile", profileDoc, personId);
    renderPersonDoc("resident", residentDoc, personId);
    element("person-doc-import-status").textContent = "";
    updatePeopleEraseControls();
  } catch (error) {
    if (token !== peopleToken || api !== client || peopleSelected !== personId) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    element("person-rename-name").disabled = false;
    if (error instanceof RequestError && error.status === 404) {
      status.textContent = "这个人物已不存在。刷新列表后重新选择。";
    } else if (error instanceof RequestError && error.status === 410) {
      status.textContent = "这个人物已被擦除。刷新列表后重新选择。";
    } else {
      status.textContent = "暂时无法读取人物详情。可以刷新再试。";
    }
    element("person-role").textContent = "";
    element("accounts-list").replaceChildren();
    element("accounts-more").hidden = true;
    element("account-channel").value = "";
    element("account-external").value = "";
    for (const kind of ["profile", "resident"]) {
      element("doc-" + kind + "-content").value = "";
      element("doc-" + kind + "-discard").hidden = true;
      element("doc-" + kind + "-history").disabled = true;
      element("doc-" + kind + "-status").textContent = "";
    }
    element("person-erase-consent").checked = false;
    element("person-erase").disabled = true;
  }
}

/** 文档草稿键：连接失效时才整体清空；人物切换不丢未保存正文。 */
function docDraftKey(personId, kind) {
  return connection.agentId + "/" + personId + "/" + kind;
}

/** 回读一份常驻文档：脏草稿保留内容与目标，entryId/修订/基准随服务端刷新；服务端已变时如实提示。 */
function renderPersonDoc(kind, doc, personId) {
  const key = docDraftKey(personId, kind);
  const draft = peopleDocDrafts.get(key);
  const status = element("doc-" + kind + "-status");
  if (draft?.dirty) {
    const changed = draft.base !== doc.content;
    draft.base = doc.content;
    draft.entryId = doc.entryId;
    draft.revision = doc.revision;
    element("doc-" + kind + "-content").value = draft.content;
    element("doc-" + kind + "-discard").hidden = false;
    status.textContent = changed ?
      "文档已被其他人修改，你的草稿保留；再次保存将以最新修订提交。" :
      "草稿已保留，尚未保存。";
  } else {
    const fresh = {
      content: doc.content,
      base: doc.content,
      entryId: doc.entryId,
      revision: doc.revision,
      dirty: false,
    };
    peopleDocDrafts.set(key, fresh);
    element("doc-" + kind + "-content").value = doc.content;
    element("doc-" + kind + "-discard").hidden = true;
    status.textContent = doc.entryId ? "已载入修订 " + doc.revision + "。" : "还没有这份文档。";
  }
  element("doc-" + kind + "-history").disabled = !(
    draft?.dirty ? draft.entryId : doc.entryId);
}

function onPersonDocInput(kind) {
  const personId = peopleSelected;
  if (!personId) return;
  const draft = peopleDocDrafts.get(docDraftKey(personId, kind));
  if (!draft) return;
  draft.content = element("doc-" + kind + "-content").value;
  draft.dirty = draft.content !== draft.base;
  element("doc-" + kind + "-discard").hidden = !draft.dirty;
}

function discardPersonDoc(kind) {
  if (peopleBusy || !peopleSelected) return;
  peopleDocDrafts.delete(docDraftKey(peopleSelected, kind));
  void loadPersonDetail();
}

async function savePersonDoc(kind) {
  const api = client;
  const personId = peopleSelected;
  const draft = peopleDocDrafts.get(docDraftKey(personId || "", kind));
  if (!api || peopleBusy || !personId || !draft) return;
  const content = element("doc-" + kind + "-content").value;
  const status = element("doc-" + kind + "-status");
  peopleBusy = true;
  updatePeopleControls();
  try {
    const saved = await api.savePersonalDocument(
      personId, kind, content, draft.entryId, draft.revision, AbortSignal.timeout(10000));
    if (api !== client) return;
    const fresh = {
      content: saved.content,
      base: saved.content,
      entryId: saved.entryId,
      revision: saved.revision,
      dirty: false,
    };
    peopleDocDrafts.set(docDraftKey(personId, kind), fresh);
    element("doc-" + kind + "-content").value = saved.content;
    element("doc-" + kind + "-discard").hidden = true;
    element("doc-" + kind + "-history").disabled = !saved.entryId;
    status.textContent = saved.entryId ?
      "已保存，修订 " + saved.revision + "。" : "文档已清除。";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    if (error instanceof RequestError && error.status === 409) {
      element("doc-" + kind + "-discard").hidden = false;
      status.textContent = "文档已被其他人修改，草稿已保留；点「刷新」回读后再次保存。";
      return;
    }
    if (error instanceof RequestError && error.status === 422) {
      status.textContent = "正文最多 8000 字。";
      return;
    }
    status.textContent = "暂时无法保存文档。可以稍后再试。";
  } finally {
    if (api === client) {
      peopleBusy = false;
      updatePeopleControls();
    }
  }
}

/** 文档修订历史复用 W07.3 的「来源与修订」对话框：按修订号升序游标分页。 */
function openPersonDocHistory(kind) {
  const draft = peopleDocDrafts.get(docDraftKey(peopleSelected || "", kind));
  const entryId = draft?.dirty ? draft.entryId : draft?.entryId;
  if (!client || !entryId) return;
  void openMemorySource({ id: entryId, revision: draft.revision || 0 });
}

async function submitPersonDocImport(event) {
  event.preventDefault();
  const api = client;
  const personId = peopleSelected;
  if (!api || peopleBusy || !personId) return;
  const kind = element("person-doc-kind").value;
  const objectId = element("person-doc-object").value;
  const status = element("person-doc-import-status");
  if (!objectId) {
    status.textContent = "请选择要导入的文件对象。";
    return;
  }
  const draft = peopleDocDrafts.get(docDraftKey(personId, kind));
  if (draft?.dirty) {
    status.textContent = "目标文档有未保存草稿；请先保存或放弃，再导入。";
    return;
  }
  peopleBusy = true;
  updatePeopleControls();
  try {
    const saved = await api.importPersonalDocument(
      personId, kind, objectId, draft?.entryId ?? null, draft?.revision ?? 0, AbortSignal.timeout(10000));
    if (api !== client) return;
    const fresh = {
      content: saved.content,
      base: saved.content,
      entryId: saved.entryId,
      revision: saved.revision,
      dirty: false,
    };
    peopleDocDrafts.set(docDraftKey(personId, kind), fresh);
    element("doc-" + kind + "-content").value = saved.content;
    element("doc-" + kind + "-discard").hidden = true;
    element("doc-" + kind + "-history").disabled = !saved.entryId;
    element("doc-" + kind + "-status").textContent = "已导入，修订 " + saved.revision + "。";
    status.textContent = "导入完成。";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    if (error instanceof RequestError && error.status === 409) {
      status.textContent = "文档已被其他人修改；点「刷新」回读后再导入。";
      return;
    }
    if (error instanceof RequestError && error.status === 422) {
      status.textContent = "导入要求 UTF-8 文本且不超过 32000 字节。";
      return;
    }
    status.textContent = "暂时无法导入。可以稍后再试。";
  } finally {
    if (api === client) {
      peopleBusy = false;
      updatePeopleControls();
    }
  }
}

/** 擦除按钮：所有者受保护；勾选确认后才可用，确认框绑定详情快照修订。 */
function updatePeopleEraseControls() {
  const owner = peopleDetailRecord?.owner === true;
  element("person-erase-consent").disabled = peopleBusy || owner;
  element("person-erase").disabled = peopleBusy || owner || !element("person-erase-consent").checked;
}

function openPersonErase() {
  const person = peopleDetailRecord;
  if (!client || peopleBusy || !person || person.owner) return;
  personEraseTarget = { personId: person.id, revision: person.revision, name: person.name };
  element("person-erase-copy").textContent =
    "擦除「" + person.name + "」会解除其全部账号并遗忘相关记忆；已有对话与产物不受影响。";
  element("person-erase-status").textContent = "";
  element("person-erase-dialog").showModal();
}

function closePersonErase() {
  if (peopleBusy) return;
  if (element("person-erase-dialog").open) element("person-erase-dialog").close();
  personEraseTarget = null;
}

async function confirmPersonErase() {
  const api = client;
  const target = personEraseTarget;
  if (!api || peopleBusy || !target) return;
  if (target.personId !== peopleSelected) {
    closePersonErase();
    return;
  }
  peopleBusy = true;
  updatePeopleControls();
  const status = element("person-erase-status");
  try {
    await api.erasePerson(target.personId, target.revision, AbortSignal.timeout(15000));
    if (api !== client) return;
    if (element("person-erase-dialog").open) element("person-erase-dialog").close();
    personEraseTarget = null;
    for (const key of [...peopleNameDrafts.keys()]) {
      if (key.startsWith(connection.agentId + "/" + target.personId)) peopleNameDrafts.delete(key);
    }
    for (const key of [...peopleDocDrafts.keys()]) {
      if (key.startsWith(connection.agentId + "/" + target.personId)) peopleDocDrafts.delete(key);
    }
    peopleSelected = "";
    peopleDetailRecord = null;
    element("person-erase-consent").checked = false;
    await loadPeople();
    if (api === client) element("people-status").textContent = "已擦除人物「" + target.name + "」。";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    if (error instanceof RequestError && error.status === 409) {
      status.textContent = "人物已被其他人修改或受保护；关闭后重读再试。";
      return;
    }
    status.textContent = "暂时无法擦除。可以稍后再试。";
  } finally {
    if (api === client) {
      peopleBusy = false;
      updatePeopleControls();
    }
  }
}

function onPeopleSelectChange() {
  peopleSelected = element("people-select").value;
  peopleAccounts = [];
  accountsCursor = "";
  element("accounts-status").textContent = "";
  element("person-detail-status").textContent = "";
  element("people-status").textContent = "";
  void loadPersonDetail();
}

function onPersonRenameInput() {
  const draft = peopleNameDraft;
  if (!draft) return;
  draft.content = element("person-rename-name").value;
  draft.dirty = draft.content !== draft.base;
  if (peopleSelected) peopleNameDrafts.set(nameDraftKey(peopleSelected), draft);
  element("person-rename-discard").hidden = !draft.dirty;
}

function discardPersonRename() {
  if (peopleBusy || !peopleSelected) return;
  peopleNameDrafts.delete(nameDraftKey(peopleSelected));
  peopleNameDraft = null;
  void loadPersonDetail();
}

async function submitPersonRename(event) {
  event.preventDefault();
  const api = client;
  const personId = peopleSelected;
  const draft = peopleNameDraft;
  if (!api || peopleBusy || !personId || !draft) return;
  const name = element("person-rename-name").value.trim();
  const status = element("person-detail-status");
  if (!name) {
    status.textContent = "名称不能为空。";
    return;
  }
  peopleBusy = true;
  updatePeopleControls();
  try {
    const saved = await api.renamePerson(personId, name, draft.revision, AbortSignal.timeout(10000));
    if (api !== client) return;
    const fresh = { content: saved.name, base: saved.name, revision: saved.revision, dirty: false };
    peopleNameDrafts.set(nameDraftKey(personId), fresh);
    peopleNameDraft = fresh;
    element("person-rename-name").value = saved.name;
    element("person-rename-discard").hidden = true;
    const row = peopleRows.find((item) => item.id === personId);
    if (row) {
      row.name = saved.name;
      row.revision = saved.revision;
    }
    renderPeopleOptions();
    element("person-role").textContent = (saved.owner ? "所有者人物（受保护）" : "普通人物") +
      " · 修订 " + saved.revision;
    status.textContent = "已保存名称，修订 " + saved.revision + "。";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    if (error instanceof RequestError && error.status === 409) {
      element("person-rename-discard").hidden = false;
      status.textContent = "名称已被其他人修改，草稿已保留；点「刷新」回读后再次保存。";
      return;
    }
    if (error instanceof RequestError && error.status === 422) {
      status.textContent = "名称需要 1–100 个可见字符。";
      return;
    }
    status.textContent = "暂时无法保存名称。可以稍后再试。";
  } finally {
    if (api === client) {
      peopleBusy = false;
      updatePeopleControls();
    }
  }
}

function openPeopleAdd() {
  if (!client || peopleBusy) return;
  element("people-add-status").textContent = "";
  element("people-add-name").value = "";
  element("people-add-dialog").showModal();
  element("people-add-name").focus();
}

function closePeopleAdd() {
  if (peopleBusy) return;
  if (element("people-add-dialog").open) element("people-add-dialog").close();
}

async function submitPeopleAdd() {
  const api = client;
  if (!api || peopleBusy) return;
  const name = element("people-add-name").value.trim();
  const status = element("people-add-status");
  if (!name) {
    status.textContent = "请填写人物名称。";
    return;
  }
  peopleBusy = true;
  updatePeopleControls();
  try {
    const person = await api.createPerson(name, AbortSignal.timeout(10000));
    if (api !== client) return;
    if (element("people-add-dialog").open) element("people-add-dialog").close();
    peopleSelected = person.id;
    if (!peopleRows.some((row) => row.id === person.id)) peopleRows.push(person);
    renderPeopleOptions();
    await loadPersonDetail();
    if (api === client) element("people-status").textContent = "已创建人物「" + person.name + "」。";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    if (error instanceof RequestError && error.status === 422) {
      status.textContent = "名称需要 1–100 个可见字符。";
      return;
    }
    status.textContent = "暂时无法创建人物。可以稍后再试。";
  } finally {
    if (api === client) {
      peopleBusy = false;
      updatePeopleControls();
    }
  }
}

async function submitAccountBind(event) {
  event.preventDefault();
  const api = client;
  const personId = peopleSelected;
  if (!api || peopleBusy || !personId) return;
  const channel = element("account-channel").value.trim();
  const externalId = element("account-external").value.trim();
  const status = element("accounts-status");
  if (!channel || !externalId) {
    status.textContent = "请填写通道与外部标识。";
    return;
  }
  peopleBusy = true;
  updatePeopleControls();
  try {
    const saved = await api.bindAccount(personId, channel, externalId, AbortSignal.timeout(10000));
    if (api !== client) return;
    element("account-channel").value = "";
    element("account-external").value = "";
    status.textContent = peopleAccounts.some((row) => row.id === saved.id) ?
      "这个身份已绑定在当前人物，未重复创建。" :
      "已绑定账号 " + saved.channel + " · " + saved.externalId + "。";
    await loadPersonDetail();
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    if (error instanceof RequestError && error.status === 409) {
      status.textContent = "这个外部身份已绑定到别的人物；先在对方档案解除关联。";
      return;
    }
    if (error instanceof RequestError && error.status === 422) {
      status.textContent = "通道需要小写字母开头的短标识，外部标识需要 1–200 个可见字符。";
      return;
    }
    status.textContent = "暂时无法绑定账号。可以稍后再试。";
  } finally {
    if (api === client) {
      peopleBusy = false;
      updatePeopleControls();
    }
  }
}

async function loadMoreAccounts() {
  const api = client;
  const personId = peopleSelected;
  if (!api || peopleBusy || !personId || !accountsCursor) return;
  peopleBusy = true;
  updatePeopleControls();
  try {
    const result = await api.accountsPage(personId, accountsCursor, AbortSignal.timeout(10000));
    if (api !== client || peopleSelected !== personId) return;
    peopleAccounts = peopleAccounts.concat(result.items);
    accountsCursor = result.nextAfter;
    renderAccounts();
    element("accounts-more").hidden = !accountsCursor;
    element("accounts-status").textContent = "";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    element("accounts-status").textContent = "暂时无法读取更多账号。可以稍后再试。";
  } finally {
    if (api === client) {
      peopleBusy = false;
      updatePeopleControls();
    }
  }
}

/** 解除关联绑定快照：{人物, 账号, 修订}；切换人物后旧确认自动失效。 */
function openAccountUnbind(row) {
  if (peopleBusy || !client || !peopleSelected) return;
  accountBindTarget = {
    personId: peopleSelected,
    accountId: row.id,
    revision: row.revision,
  };
  element("account-unbind-copy").textContent =
    "解除 " + row.channel + " · " + row.externalId + " 与当前人物的关联；解绑后需要重新绑定。";
  element("account-unbind-status").textContent = "";
  element("account-unbind-dialog").showModal();
}

function closeAccountUnbind() {
  if (peopleBusy) return;
  if (element("account-unbind-dialog").open) element("account-unbind-dialog").close();
  accountBindTarget = null;
}

async function confirmAccountUnbind() {
  const api = client;
  const target = accountBindTarget;
  if (!api || peopleBusy || !target) return;
  if (target.personId !== peopleSelected) {
    closeAccountUnbind();
    return;
  }
  peopleBusy = true;
  updatePeopleControls();
  const status = element("account-unbind-status");
  try {
    await api.unbindAccount(target.personId, target.accountId, target.revision, AbortSignal.timeout(10000));
    if (api !== client) return;
    if (element("account-unbind-dialog").open) element("account-unbind-dialog").close();
    accountBindTarget = null;
    element("accounts-status").textContent = "已解除关联。";
    await loadPersonDetail();
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    if (error instanceof RequestError && error.status === 409) {
      status.textContent = "账号状态已变化，关联保留；关闭后重读列表再试。";
      return;
    }
    if (error instanceof RequestError && error.status === 404) {
      status.textContent = "这条账号已不存在；重读列表后它会消失。";
      return;
    }
    status.textContent = "暂时无法解除关联。可以稍后再试。";
  } finally {
    if (api === client) {
      peopleBusy = false;
      updatePeopleControls();
    }
  }
}

// ---------------------------------------------------------------- 人格成长（派生视图，W08.3）

function clearPersonaGrowthState() {
  personaGrowthToken += 1;
  personaGrowthBusy = false;
  element("growth-status").textContent = "";
  element("growth-detail").replaceChildren();
  element("growth-refresh").disabled = false;
  element("growth-rebuild").disabled = false;
}

function renderPersonaGrowth(record) {
  const detail = element("growth-detail");
  detail.replaceChildren();
  const meta = [
    "已批准 " + (record.approvedCount ?? "?") + " 条",
    "视图含 " + (record.includedCount ?? "?") + " 条",
    record.builtAt ? "构建于 " + record.builtAt.slice(0, 19).replace("T", " ") : "",
    record.sha256 ? "指纹 " + record.sha256.slice(0, 16) + "…" : "",
  ].filter(Boolean).join(" · ");
  detail.append(child("p", meta, "memory-meta"));
  if (record.truncated) {
    detail.append(child("p", "已批准条目超过单视图上限，仅显示最新部分；完整台账在反思记录里。", "work-detail"));
  }
  const body = child("pre", "", "persona-content");
  body.textContent = record.content;
  detail.append(body);
}

/** 读取派生视图；409（缓存与当前渲染不一致，如来源被撤回）时清空旧正文并如实提示需要重建。 */
async function loadPersonaGrowth() {
  const api = client;
  if (!api || page !== "files") return;
  const token = ++personaGrowthToken;
  const status = element("growth-status");
  status.textContent = "正在读取派生视图…";
  try {
    const record = await api.personaGrowth(AbortSignal.timeout(10000));
    if (token !== personaGrowthToken || api !== client) return;
    status.textContent = "";
    renderPersonaGrowth(record);
  } catch (error) {
    if (token !== personaGrowthToken || api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    // 409 persona_growth_stale：来源（已批准反思）变化后缓存失效；旧正文不残留。
    element("growth-detail").replaceChildren();
    status.textContent = error instanceof RequestError && error.status === 409 ?
      "派生视图已过期：来源变化后需要重建才能读取；重建前不显示旧正文。" :
      "暂时无法读取派生视图。可以刷新再试。";
  }
}

async function rebuildPersonaGrowthNow() {
  const api = client;
  if (!api || personaGrowthBusy) return;
  personaGrowthBusy = true;
  element("growth-refresh").disabled = true;
  element("growth-rebuild").disabled = true;
  const status = element("growth-status");
  try {
    const record = await api.rebuildPersonaGrowth(AbortSignal.timeout(20000));
    if (api !== client) return;
    status.textContent = "已按当前已批准反思重建。";
    renderPersonaGrowth(record);
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    status.textContent = "暂时无法重建派生视图。可以稍后再试。";
  } finally {
    if (api === client) {
      personaGrowthBusy = false;
      element("growth-refresh").disabled = false;
      element("growth-rebuild").disabled = false;
    }
  }
}

// ---------------------------------------------------------------- 反思信笺（W08.4）

const REFLECTION_FIELDS = [
  ["encounter", "遇见"],
  ["facts", "事实"],
  ["author_view", "作者观点"],
  ["inference", "推断"],
  ["previous_judgment", "先前判断"],
  ["revision", "修正"],
  ["missing", "缺失"],
  ["next_response", "下次回应"],
];

const REFLECTION_CANDIDATE_STATES = {
  proposed: "待所有者决定",
  skipped: "已跳过",
  approved: "已批准",
  rejected: "已拒绝",
  superseded: "已被新修订取代",
  retracted: "已撤回",
};

const REFLECTION_SOURCE_KINDS = { frame: "抽帧", asr: "字幕" };

function clearReflectionState() {
  reflectionToken += 1;
  reflectionBusy = false;
  reflectionKind = "";
  reflectionSelected = "";
  reflectionDetail = null;
  reflectionPending = [];
  reflectionApproved = [];
  reflectionEditTarget = null;
  reflectionEditDraft = null;
  reflectionRetractTarget = null;
  element("reflection-pending").replaceChildren(new Option("选择信笺", ""));
  element("reflection-approved").replaceChildren(new Option("选择信笺", ""));
  element("reflection-status").textContent = "";
  element("reflection-detail").replaceChildren();
  syncReflectionControls();
}

function reflectionOptions(rows) {
  const options = [new Option("选择信笺", "")];
  for (const row of rows) {
    options.push(new Option(row.sentence + " · 来源日 " + row.source_day, row.id));
  }
  return options;
}

function syncReflectionControls() {
  const candidate = reflectionDetail?.candidate;
  const proposed = reflectionKind === "pending" && candidate?.state === "proposed";
  const retractable = reflectionKind === "approved" && reflectionDetail && !reflectionDetail.withdrawn &&
    candidate?.state === "approved";
  element("reflection-refresh").disabled = reflectionBusy;
  element("reflection-pending").disabled = reflectionBusy;
  element("reflection-approved").disabled = reflectionBusy;
  element("reflection-approve").disabled = reflectionBusy || !proposed;
  element("reflection-reject").disabled = reflectionBusy || !proposed;
  element("reflection-retract").disabled = reflectionBusy || !retractable;
  element("reflection-edit").disabled = reflectionBusy || !reflectionDetail;
}

function reflectionRowText(detail) {
  const body = detail.body || {};
  const candidate = detail.candidate;
  const lines = [
    "信笺 " + detail.id + " · 记录修订 " + detail.revision + " · 来源日 " + detail.source_day,
    "候选：" + (candidate ? REFLECTION_CANDIDATE_STATES[candidate.state] || candidate.state : "尚未摘录"),
  ];
  if (detail.withdrawn) {
    lines.push("本来源日已撤回：不会再进入待决定队列，也不能再次批准。");
  }
  lines.push("");
  for (const [field, label] of REFLECTION_FIELDS) lines.push(label + "：" + (body[field] || "（空）"));
  if (candidate) {
    const value = body[candidate.field];
    const sentence = typeof value === "string" ? value.slice(candidate.start, candidate.end) : "";
    lines.push("", "摘录原文：" + sentence);
  }
  lines.push("", "来源 " + (detail.sources || []).length + " 条（只读区间与指纹，不重放正文）：");
  for (const source of detail.sources || []) {
    const kind = REFLECTION_SOURCE_KINDS[source.kind] || source.kind || "文档";
    const fingerprint = String(source.sha256 || source.snippet_sha256 || "").slice(0, 12);
    lines.push("· " + kind + " · 字段 " + source.field + " · 区间 " + source.start + "–" + source.end +
      " · 指纹 " + fingerprint);
  }
  return lines.join("\n");
}

function renderReflectionDetail() {
  const node = element("reflection-detail");
  node.replaceChildren();
  if (!reflectionDetail) {
    node.textContent = "";
    syncReflectionControls();
    return;
  }
  node.textContent = reflectionRowText(reflectionDetail);
  syncReflectionControls();
}

function renderReflections() {
  element("reflection-pending").replaceChildren(...reflectionOptions(reflectionPending));
  element("reflection-approved").replaceChildren(...reflectionOptions(reflectionApproved));
  const visible = reflectionKind === "pending" ? reflectionPending :
    reflectionKind === "approved" ? reflectionApproved : [];
  if (visible.some((row) => row.id === reflectionSelected)) {
    (reflectionKind === "pending" ? element("reflection-pending") : element("reflection-approved")).value =
      reflectionSelected;
  }
  element("reflection-status").textContent =
    reflectionPending.length || reflectionApproved.length ?
      "待决定 " + reflectionPending.length + " 条 · 已批准 " + reflectionApproved.length + " 条" :
      "暂无待审或已批准的反思";
  renderReflectionDetail();
}

/** 读取两列信笺并回到当前选择；选中的信笺失效（批准/拒绝/撤回会移出队列）时回退到第一行。 */
async function loadReflections() {
  const api = client;
  if (!api || page !== "files") return;
  const token = ++reflectionToken;
  element("reflection-detail").replaceChildren();
  element("reflection-status").textContent = "正在读取反思信笺…";
  try {
    const [pending, approved] = await Promise.all([
      api.reflectionsPage("", false, AbortSignal.timeout(10000)),
      api.reflectionsPage("", true, AbortSignal.timeout(10000)),
    ]);
    if (token !== reflectionToken || api !== client) return;
    reflectionPending = pending;
    reflectionApproved = approved;
    const visible = reflectionKind === "pending" ? pending : reflectionKind === "approved" ? approved : [];
    if (!visible.some((row) => row.id === reflectionSelected)) {
      reflectionKind = pending.length ? "pending" : approved.length ? "approved" : "";
      reflectionSelected = reflectionKind ?
        (reflectionKind === "pending" ? pending[0] : approved[0]).id : "";
    }
    reflectionDetail = null;
    renderReflections();
    if (reflectionSelected) await loadReflectionDetail(reflectionSelected, token);
    else renderReflectionDetail();
  } catch (error) {
    if (token !== reflectionToken || api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    element("reflection-status").textContent = "暂时无法读取反思信笺。可以刷新再试。";
  }
}

async function loadReflectionDetail(journalId, token) {
  const api = client;
  element("reflection-detail").textContent = "正在读取所选信笺…";
  try {
    const detail = await api.reflectionDetail(journalId, AbortSignal.timeout(10000));
    if (token !== reflectionToken || api !== client || reflectionSelected !== journalId) return;
    reflectionDetail = detail;
    renderReflections();
  } catch (error) {
    if (token !== reflectionToken || api !== client) return;
    reflectionDetail = null;
    renderReflectionDetail();
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    element("reflection-status").textContent = error instanceof RequestError && error.status === 409 ?
      "这条信笺的来源已失效，列表已刷新。" : "暂时无法读取这条信笺。可以刷新再试。";
    void loadReflections();
  }
}

function onReflectionPickerChange(kind) {
  const value = element(kind === "pending" ? "reflection-pending" : "reflection-approved").value;
  reflectionKind = kind;
  reflectionSelected = value;
  reflectionDetail = null;
  renderReflectionDetail();
  if (value) void loadReflectionDetail(value, reflectionToken);
}

/** 决定提交绑定当前详情快照的候选修订与摘录指纹；409/404 说明摘录已失效，刷新列表而非重发。 */
async function decideReflection(decision) {
  const api = client;
  const candidate = reflectionDetail?.candidate;
  if (!api || reflectionBusy || !candidate) return;
  const journalId = reflectionDetail.id;
  const target = { agent: client, token: reflectionToken };
  if (decision === "retract") {
    reflectionRetractTarget = { candidate: candidate, journalId: journalId, token: target.token };
    element("reflection-retract-copy").textContent =
      "撤回后「来源日 " + reflectionDetail.source_day + "」不再接受新的批准，也不会自动恢复；" +
      "该句会从人格成长派生视图中消失（重建后生效）。";
    element("reflection-retract-status").textContent = "";
    element("reflection-retract-confirm").disabled = false;
    element("reflection-retract-dialog").showModal();
    return;
  }
  reflectionBusy = true;
  syncReflectionControls();
  element("reflection-status").textContent = "正在提交所有者决定…";
  try {
    await api.decideReflection(
      candidate.id, candidate.revision, candidate.digest, decision, AbortSignal.timeout(10000));
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    if (error instanceof RequestError && (error.status === 409 || error.status === 404)) {
      reflectionBusy = false;
      await loadReflections();
      element("reflection-status").textContent =
        "该摘录已失效（来源、修订或决定已变化），列表已刷新。";
      return;
    }
    element("reflection-status").textContent = "暂时无法提交决定。可以稍后再试。";
    return;
  } finally {
    if (api === client) {
      reflectionBusy = false;
      syncReflectionControls();
    }
  }
  if (api !== client || target.token !== reflectionToken) return;
  await loadReflections();
  element("reflection-status").textContent = decision === "approve" ?
    "已批准：该句成为正式反思条目。" : "已拒绝：不产生正式条目。";
}

async function confirmRetraction() {
  const api = client;
  const target = reflectionRetractTarget;
  if (!api || !target || reflectionBusy) return;
  reflectionBusy = true;
  element("reflection-retract-confirm").disabled = true;
  element("reflection-retract-status").textContent = "正在撤回…";
  try {
    await api.decideReflection(
      target.candidate.id, target.candidate.revision, target.candidate.digest, "retract",
      AbortSignal.timeout(10000));
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      element("reflection-retract-dialog").close();
      return;
    }
    if (error instanceof RequestError && (error.status === 409 || error.status === 404)) {
      element("reflection-retract-dialog").close();
      reflectionRetractTarget = null;
      await loadReflections();
      element("reflection-status").textContent =
        "该摘录已失效（来源、修订或决定已变化），列表已刷新。";
      return;
    }
    element("reflection-retract-status").textContent = "暂时无法撤回。可以关闭后稍后再试。";
    return;
  } finally {
    if (api === client) {
      reflectionBusy = false;
      syncReflectionControls();
    }
  }
  element("reflection-retract-dialog").close();
  reflectionRetractTarget = null;
  await loadReflections();
  if (api === client) element("reflection-status").textContent = "已撤回：该来源日不再接受新的批准。";
}

// ---- 编辑八栏正文（对话框；修订快照提交，409 留草稿） ----

const EDIT_FIELD_IDS = ["encounter", "facts", "author_view", "inference", "previous_judgment",
  "revision", "missing", "next_response"];

function readEditFields() {
  const body = {};
  for (const field of EDIT_FIELD_IDS) {
    const value = element("edit-" + field).value;
    if (value.length > 12000) {
      throw new Error("field_too_long:" + field);
    }
    body[field] = value;
  }
  return body;
}

function fillEditFields(body, draft) {
  for (const field of EDIT_FIELD_IDS) element("edit-" + field).value = draft ? draft.body[field] : (body[field] || "");
}

function openReflectionEdit() {
  const api = client;
  if (!api || reflectionBusy || !reflectionDetail) return;
  reflectionEditTarget = { id: reflectionDetail.id, revision: reflectionDetail.revision };
  reflectionEditDraft = null;
  fillEditFields(reflectionDetail.body, null);
  element("reflection-edit-status").textContent = "";
  element("reflection-edit-cancel").hidden = true;
  element("reflection-edit-save").disabled = false;
  element("reflection-edit-dialog").showModal();
  element("edit-encounter").focus();
}

function onReflectionEditInput() {
  if (!reflectionEditTarget) return;
  try {
    const body = readEditFields();
    const changed = EDIT_FIELD_IDS.some((field) => body[field] !==
      (reflectionDetail?.body?.[field] || ""));
    reflectionEditDraft = { body: body, dirty: changed };
    element("reflection-edit-cancel").hidden = !changed;
    element("reflection-edit-status").textContent = "";
  } catch (error) {
    element("reflection-edit-status").textContent = String(error.message).startsWith("field_too_long:") ?
      "单个栏位不能超过 12000 字。" : "";
  }
}

function discardReflectionEdit() {
  if (!reflectionEditTarget || !reflectionDetail) return;
  reflectionEditDraft = null;
  fillEditFields(reflectionDetail.body, null);
  element("reflection-edit-cancel").hidden = true;
  element("reflection-edit-status").textContent = "";
}

/** 保存绑定打开对话框时的修订快照；409 时草稿保留，重读后以最新修订再提交。 */
async function saveReflectionEdit() {
  const api = client;
  const target = reflectionEditTarget;
  if (!api || !target || reflectionBusy) return;
  let body;
  try {
    body = readEditFields();
  } catch (error) {
    element("reflection-edit-status").textContent = "单个栏位不能超过 12000 字。";
    return;
  }
  if (!body.encounter.trim() || !body.missing.trim()) {
    element("reflection-edit-status").textContent = "「遇见」与「缺失」不能为空。";
    return;
  }
  reflectionBusy = true;
  element("reflection-edit-save").disabled = true;
  element("reflection-edit-status").textContent = "正在保存…";
  try {
    const detail = await api.editReflection(target.id, target.revision, body, AbortSignal.timeout(10000));
    if (api !== client) return;
    reflectionEditDraft = null;
    reflectionEditTarget = null;
    element("reflection-edit-dialog").close();
    reflectionDetail = detail;
    await loadReflections();
    element("reflection-status").textContent = "正文已保存。";
    return;
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      element("reflection-edit-dialog").close();
      return;
    }
    if (error instanceof RequestError && error.status === 409) {
      // 修订不符：草稿保留；重读刷新基准修订，提示后再次保存以最新修订提交。
      element("reflection-edit-status").textContent =
        "信笺已被其他人修改（你的草稿保留；再次保存将以最新修订提交）。";
      const detail = await api.reflectionDetail(target.id, AbortSignal.timeout(10000)).catch(() => null);
      if (detail && api === client) {
        reflectionEditTarget = { id: target.id, revision: detail.revision };
      }
      return;
    }
    if (error instanceof RequestError && error.status === 422) {
      element("reflection-edit-status").textContent = "服务端拒绝了这组正文：请检查各栏位内容与长度。";
      return;
    }
    element("reflection-edit-status").textContent = "暂时无法保存。可以稍后再试。";
    return;
  } finally {
    if (api === client) {
      reflectionBusy = false;
      element("reflection-edit-save").disabled = false;
    }
  }
}

// ---------------------------------------------------------------- 记忆评审批次（W08.5）

const BATCH_STATES = {
  queued: "排队中",
  running: "评审中",
  ready: "待决定",
  complete: "已完成",
  cancelled: "已取消",
  invalidated: "已失效",
  failed: "已失败",
};

const CANDIDATE_STATES = {
  pending: "待决定",
  applied: "已采纳",
  rejected: "已拒绝",
  revoked: "已撤销",
  invalidated: "已失效",
  cancelled: "已随批次取消",
};

function clearReviewBatchState() {
  batchToken += 1;
  batchBusy = false;
  batchRows = [];
  batchCursor = "";
  batchSelected = "";
  batchDetail = null;
  batchCancelTarget = null;
  element("batch-select").replaceChildren(new Option("选择批次", ""));
  element("batch-more").hidden = true;
  element("batch-status").textContent = "";
  element("batch-detail").replaceChildren();
  element("batch-candidates").replaceChildren();
  element("batch-run-id").value = "";
  syncBatchControls();
}

function batchOptionLabel(row) {
  return (BATCH_STATES[row.state] || row.state) + " · 候选 " + row.candidate_count + " · " +
    String(row.updated_at || "").slice(0, 19).replace("T", " ");
}

function syncBatchControls() {
  const live = batchDetail && ["queued", "running", "ready"].includes(batchDetail.state);
  element("batch-refresh").disabled = batchBusy;
  element("batch-select").disabled = batchBusy;
  element("batch-more").disabled = batchBusy || !batchCursor;
  element("batch-submit").disabled = batchBusy;
  element("batch-run-id").disabled = batchBusy;
  element("batch-cancel").disabled = batchBusy || !live;
  for (const button of document.querySelectorAll("#batch-candidates button")) button.disabled = batchBusy;
}

function batchLine(detail) {
  return [
    "批次 " + detail.id + " · " + (BATCH_STATES[detail.state] || detail.state) + " · 修订 " + detail.revision,
    "回合 " + detail.run_id,
    "候选 " + detail.candidate_count + " 条 · 历史纪元 " + String(detail.history_epoch || "").slice(0, 8) + "…",
    detail.error_code ? "错误码 " + detail.error_code : "",
    detail.valid === false ? "已失效：历史纪元变化后本批次不再可决定，仅保留审计记录。" : "",
  ].filter(Boolean).join("\n");
}

function proposalLine(candidate) {
  const p = candidate.proposal || {};
  if (p.tool === "memory_remember") {
    return "记住：" + (p.content || "") + (p.quote ? "（引用 " + p.quote + "）" : "");
  }
  if (p.tool === "memory_forget") {
    return "遗忘记忆 " + String(p.memory_id || "").slice(0, 8) + "…（修订 " + p.revision + "）";
  }
  return "技能修改：" + p.tool;
}

function renderBatchDetail() {
  const node = element("batch-detail");
  const list = element("batch-candidates");
  node.replaceChildren();
  list.replaceChildren();
  if (!batchDetail) {
    node.textContent = "";
    syncBatchControls();
    return;
  }
  node.textContent = batchLine(batchDetail);
  for (const candidate of batchDetail.candidates || []) {
    const card = child("article", "", "batch-candidate");
    card.append(child("h4", "候选 " + (CANDIDATE_STATES[candidate.state] || candidate.state) +
      (candidate.valid ? "" : " · 不可决定"), "batch-candidate-head"));
    card.append(child("p", (candidate.kind === "memory" ? "记忆" : "技能") + " · " +
      proposalLine(candidate), "work-detail"));
    card.append(child("p", "修订 " + candidate.revision + " · 指纹 " +
      String(candidate.fingerprint || "").slice(0, 16) + "…", "memory-meta"));
    const actions = child("div", "", "semantic-actions");
    const canDecide = candidate.valid && candidate.state === "pending" && batchDetail.state === "ready";
    if (canDecide) {
      const apply = child("button", "采纳", "quiet-button");
      apply.type = "button";
      apply.dataset.candidate = candidate.id;
      apply.dataset.decision = "apply";
      const reject = child("button", "拒绝", "quiet-button");
      reject.type = "button";
      reject.dataset.candidate = candidate.id;
      reject.dataset.decision = "reject";
      actions.append(apply, reject);
    }
    if (candidate.valid && candidate.state === "applied" && candidate.kind === "memory" &&
      batchDetail.state === "complete") {
      const undo = child("button", "撤销写入", "quiet-button");
      undo.type = "button";
      undo.dataset.candidate = candidate.id;
      undo.dataset.decision = "undo";
      actions.append(undo);
    }
    if (actions.childNodes.length) card.append(actions);
    list.append(card);
  }
  syncBatchControls();
}

function renderReviewBatches() {
  element("batch-select").replaceChildren(
    ...[new Option("选择批次", "")].concat(batchRows.map((row) => new Option(batchOptionLabel(row), row.id))));
  if (batchRows.some((row) => row.id === batchSelected)) element("batch-select").value = batchSelected;
  element("batch-more").hidden = !batchCursor;
  element("batch-status").textContent = batchRows.length ?
    "共 " + batchRows.length + " 个批次（按提交顺序）" : "还没有评审批次。粘贴已完成回合的 ID 提交评审。";
  syncBatchControls();
}

async function loadReviewBatches(selectId) {
  const api = client;
  if (!api || page !== "files") return;
  const token = ++batchToken;
  try {
    const result = await api.reviewBatchesPage("", AbortSignal.timeout(10000));
    if (token !== batchToken || api !== client) return;
    batchRows = result.items;
    batchCursor = result.nextAfter;
    const previous = batchSelected;
    if (selectId && batchRows.some((row) => row.id === selectId)) {
      batchSelected = selectId;
    } else if (!batchRows.some((row) => row.id === batchSelected)) {
      batchSelected = batchRows.length ? batchRows[0].id : "";
    }
    renderReviewBatches();
    if (batchSelected !== previous) {
      batchDetail = null;
      renderBatchDetail();
    }
    if (batchSelected) await loadReviewBatchDetail(batchSelected, token);
  } catch (error) {
    if (token !== batchToken || api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    element("batch-status").textContent = "暂时无法读取评审批次。可以刷新再试。";
  }
}

async function loadMoreReviewBatches() {
  const api = client;
  if (!api || batchBusy || !batchCursor) return;
  const token = batchToken;
  batchBusy = true;
  syncBatchControls();
  try {
    const result = await api.reviewBatchesPage(batchCursor, AbortSignal.timeout(10000));
    if (token !== batchToken || api !== client) return;
    batchRows = batchRows.concat(result.items);
    batchCursor = result.nextAfter;
    renderReviewBatches();
  } catch (error) {
    if (token !== batchToken || api !== client) return;
    element("batch-status").textContent = "暂时无法读取更多批次。可以再试一次。";
  } finally {
    if (api === client) {
      batchBusy = false;
      syncBatchControls();
    }
  }
}

async function loadReviewBatchDetail(batchId, token) {
  const api = client;
  try {
    const detail = await api.reviewBatchDetail(batchId, AbortSignal.timeout(10000));
    if (token !== batchToken || api !== client || batchSelected !== batchId) return;
    // Keep the current action buttons and their focus while an identical snapshot is refreshed.
    if (JSON.stringify(detail) === JSON.stringify(batchDetail)) return;
    batchDetail = detail;
    renderBatchDetail();
  } catch (error) {
    if (token !== batchToken || api !== client) return;
    batchDetail = null;
    renderBatchDetail();
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    element("batch-status").textContent = "暂时无法读取这个批次。可以刷新再试。";
  }
}

function onBatchSelectChange() {
  batchSelected = element("batch-select").value;
  batchDetail = null;
  renderBatchDetail();
  if (batchSelected) void loadReviewBatchDetail(batchSelected, batchToken);
}

/** 提交评审：202 语义由路由受理后返回完整详情；幂等（同回合同批次）；未完成回合 422 如实提示。 */
async function submitReviewBatch() {
  const api = client;
  if (!api || batchBusy) return;
  const runId = element("batch-run-id").value.trim();
  if (!runId) {
    element("batch-status").textContent = "先粘贴要评审的回合 ID。";
    return;
  }
  batchBusy = true;
  syncBatchControls();
  element("batch-status").textContent = "正在提交评审…";
  try {
    const detail = await api.submitReview(runId, AbortSignal.timeout(15000));
    if (api !== client) return;
    element("batch-run-id").value = "";
    await loadReviewBatches(detail.id);
    element("batch-status").textContent = "已受理评审。批次进入队列，完成后在这里决定候选。";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    if (error instanceof RequestError && error.status === 422) {
      element("batch-status").textContent = "只能评审已完成的回合：请核对回合 ID 与回合状态。";
      return;
    }
    if (error instanceof RequestError && error.status === 404) {
      element("batch-status").textContent = "找不到这个回合：请核对回合 ID 是否属于当前实例。";
      return;
    }
    if (error instanceof RequestError && error.status === 503) {
      element("batch-status").textContent = "共享维护队列已满：请稍后再提交。";
      return;
    }
    element("batch-status").textContent = "暂时无法提交评审。可以稍后再试。";
  } finally {
    if (api === client) {
      batchBusy = false;
      syncBatchControls();
    }
  }
}

function openBatchCancel() {
  const api = client;
  if (!api || batchBusy || !batchDetail) return;
  batchCancelTarget = { id: batchDetail.id, revision: batchDetail.revision, state: batchDetail.state };
  element("batch-cancel-copy").textContent = batchDetail.state === "ready" ?
    "取消后这批待决候选全部作废，不能再决定；已采纳的写入保留，可逐条撤销。" :
    "取消后队列里的这批评审停止执行；已产生的结果保留。";
  element("batch-cancel-status").textContent = "";
  element("batch-cancel-confirm").disabled = false;
  element("batch-cancel-dialog").showModal();
}

/** 取消绑定详情快照修订；修订不符 409、已完成 422、已取消幂等——按回执如实提示并刷新。 */
async function confirmBatchCancel() {
  const api = client;
  const target = batchCancelTarget;
  if (!api || !target || batchBusy) return;
  batchBusy = true;
  element("batch-cancel-confirm").disabled = true;
  element("batch-cancel-status").textContent = "正在取消…";
  try {
    const detail = await api.cancelReviewBatch(target.id, target.revision, AbortSignal.timeout(10000));
    if (api !== client) return;
    batchCancelTarget = null;
    element("batch-cancel-dialog").close();
    batchDetail = detail;
    renderBatchDetail();
    await loadReviewBatches(detail.id);
    if (api === client) element("batch-status").textContent =
      detail.state === "cancelled" ? "已取消：这批候选不再等待决定。" : "批次状态已更新。";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      element("batch-cancel-dialog").close();
      return;
    }
    if (error instanceof RequestError && error.status === 409) {
      element("batch-cancel-status").textContent = "批次已变化（你的取消基于旧修订）；关闭后刷新列表再试。";
      return;
    }
    if (error instanceof RequestError && error.status === 422) {
      element("batch-cancel-status").textContent = "这个批次已经完成，不能再取消。";
      return;
    }
    element("batch-cancel-status").textContent = "暂时无法取消。可以关闭后稍后再试。";
    return;
  } finally {
    if (api === client) {
      batchBusy = false;
      syncBatchControls();
    }
  }
}

/** 决定绑定候选修订、不可变指纹与历史纪元；失效（取消/纪元变化/修订不符）统一刷新并提示。 */
async function decideReviewCandidate(candidateId, decision) {
  const api = client;
  const candidate = (batchDetail?.candidates || []).find((item) => item.id === candidateId);
  if (!api || batchBusy || !candidate) return;
  batchBusy = true;
  syncBatchControls();
  element("batch-status").textContent =
    decision === "apply" ? "正在采纳…" : decision === "undo" ? "正在撤销…" : "正在拒绝…";
  try {
    await api.decideReviewCandidate(
      candidateId, candidate.revision, candidate.fingerprint, batchDetail.history_epoch, decision,
      AbortSignal.timeout(15000));
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    if (error instanceof RequestError && (error.status === 409 || error.status === 404 || error.status === 422)) {
      batchBusy = false;
      await loadReviewBatches(batchSelected);
      // 结果未知时先显式核对：刷新后的候选若已按本次请求落定，说明提交实际生效（响应丢失），如实报告成功。
      const settled = (batchDetail?.candidates || []).find((item) => item.id === candidateId);
      const settledState = { apply: "applied", reject: "rejected", undo: "revoked" }[decision];
      if (settled && settled.state === settledState) {
        element("batch-status").textContent =
          decision === "apply" ? "已采纳：建议已写入。" :
            decision === "undo" ? "已撤销：这次的写入已回退。" : "已拒绝：不产生任何写入。";
        return;
      }
      element("batch-status").textContent =
        "该候选已失效（批次取消、历史纪元变化或候选修订已推进），列表已刷新。";
      return;
    }
    element("batch-status").textContent = "暂时无法提交决定。可以稍后再试。";
    return;
  } finally {
    if (api === client) {
      batchBusy = false;
      syncBatchControls();
    }
  }
  if (api !== client) return;
  await loadReviewBatches(batchSelected);
  element("batch-status").textContent =
    decision === "apply" ? "已采纳：建议已写入。" :
      decision === "undo" ? "已撤销：这次的写入已回退。" : "已拒绝：不产生任何写入。";
}

// ---------- 文本技能（W09.1）：列表分页、新建草稿、保存为停用修订与详情回读 ----------

const SKILL_STATES = { enabled: "已启用", disabled: "已停用", archived: "已归档" };
const SKILL_TEMPLATE = "---\nname: my-skill\ndescription: 说明适用的流程\nplatforms: [windows, macos, linux]\n---\n\n## When to Use\n说明适用条件。\n\n## Procedure\n写出可执行并需要逐步验证的流程，所有操作仍遵守原有权限与审批。\n\n## Pitfalls\n列出失败、未知状态和停止条件。\n\n## Verification\n说明如何核验真实结果。\n";

function clearSkillState() {
  skillToken += 1;
  skillBusy = false;
  skillRows = [];
  skillCursor = "";
  skillSelected = "";
  skillDetailRow = null;
  skillDirty = false;
  skillSwitchTarget = "";
  skillHistoryRows = [];
  skillHistoryCursor = 0;
  skillHistoryTicket += 1;
  skillConfirm = null;
  skillConfirmDone = false;
  element("skill-list").replaceChildren(new Option("新建技能", ""));
  element("skill-more").hidden = true;
  element("skill-content").value = "";
  element("skill-status").textContent = "";
  element("skill-detail").replaceChildren();
  element("skill-discard").hidden = true;
  element("skill-history").replaceChildren();
  element("skill-history-more").hidden = true;
  element("skill-import-status").textContent = "";
  element("skill-import-form").reset();
  syncSkillControls();
}

function syncSkillControls() {
  element("skill-refresh").disabled = skillBusy;
  element("skill-list").disabled = skillBusy;
  element("skill-more").disabled = skillBusy || !skillCursor;
  element("skill-save").disabled = skillBusy;
  element("skill-content").disabled = skillBusy;
  element("skill-discard").hidden = !skillDirty;
  const row = skillDetailRow;
  const canAct = !skillBusy && Boolean(row) && !skillDirty;
  element("skill-enable").disabled = !canAct || row.state !== "disabled";
  element("skill-disable").disabled = !canAct || row.state !== "enabled";
  element("skill-archive").disabled = !canAct || row.state === "archived";
  element("skill-restore").disabled = !canAct || row.state !== "archived";
  element("skill-export").disabled = !canAct;
  element("skill-history").disabled = skillBusy || !row;
  element("skill-history-more").disabled = skillBusy || !skillHistoryCursor;
  element("skill-rollback").disabled = !canAct || !element("skill-history").value;
  element("skill-import").disabled = skillBusy || skillDirty;
  element("skill-import-file").disabled = skillBusy;
}

function renderSkillDetail() {
  const node = element("skill-detail");
  node.replaceChildren();
  if (!skillDetailRow || skillSelected === "") {
    node.textContent = "";
    return;
  }
  const row = skillDetailRow;
  node.textContent = [
    row.name + " · " + (SKILL_STATES[row.state] || row.state) +
      " · 内容修订 " + row.content_revision + " · 编辑修订 " + row.revision,
    "清单 " + String(row.manifest_sha256 || "").slice(0, 16) + "… · 修订 " +
      String(row.revision_id || "").slice(0, 8) + "…",
    "文件：" + (Array.isArray(row.files) ? row.files : [])
      .map((f) => f.path + "（" + f.bytes + " 字节）").join("、"),
  ].join("\n");
}

function renderSkills() {
  element("skill-list").replaceChildren(...[new Option("新建技能", "")].concat(
    skillRows.map((row) => new Option(row.name + " · " + (SKILL_STATES[row.state] || row.state), row.id))));
  element("skill-list").value = skillSelected;
  element("skill-more").hidden = !skillCursor;
  renderSkillDetail();
  syncSkillControls();
}

async function loadSkills(options = {}) {
  const api = client;
  if (!api || page !== "files") return;
  const token = ++skillToken;
  try {
    const result = await api.skillsPage(options.more ? skillCursor : "", AbortSignal.timeout(10000));
    if (token !== skillToken || api !== client) return;
    skillRows = options.more ? skillRows.concat(result.items) : result.items;
    skillCursor = result.nextAfter;
    if (skillSelected && skillDetailRow && !skillRows.some((row) => row.id === skillSelected)) {
      skillRows = [skillDetailRow].concat(skillRows);
    }
    renderSkills();
    if (!options.more && !skillRows.length && !skillDirty) {
      element("skill-status").textContent = "还没有文本技能。选择「新建技能」从模板开始，保存即生成停用的新修订。";
    }
  } catch (error) {
    if (token !== skillToken || api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    element("skill-status").textContent = "暂时无法读取技能列表。可以稍后刷新再试。";
  }
}

async function openSkillDetail(id) {
  const api = client;
  if (!api) return;
  const token = ++skillToken;
  skillBusy = true;
  syncSkillControls();
  try {
    const row = await api.skillDetail(id, AbortSignal.timeout(10000));
    if (token !== skillToken || api !== client) return;
    skillSelected = id;
    skillDetailRow = row;
    skillDirty = false;
    element("skill-content").value = typeof row.content === "string" ? row.content : "";
    renderSkills();
    void loadSkillHistory();
    element("skill-status").textContent =
      "已读取「" + row.name + "」当前修订；编辑后保存会生成停用的新修订，须重新审阅并启用。";
  } catch (error) {
    if (token !== skillToken || api !== client) return;
    element("skill-list").value = skillSelected;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    element("skill-status").textContent = "暂时无法读取这个技能的详情。可以稍后再试。";
  } finally {
    if (api === client) {
      skillBusy = false;
      syncSkillControls();
    }
  }
}

function newSkillDraft() {
  skillSelected = "";
  skillDetailRow = null;
  skillDirty = true;
  element("skill-content").value = SKILL_TEMPLATE;
  element("skill-list").value = "";
  renderSkillDetail();
  element("skill-status").textContent =
    "新技能草稿：保存即生成停用的新修订（新建不需要修订号），重新审阅并启用后才进入回合。";
  syncSkillControls();
}

function onSkillSelectChange() {
  const target = element("skill-list").value;
  if (target === skillSelected) return;
  if (skillDirty) {
    skillSwitchTarget = target;
    const name = target === "" ? "新建技能" :
      (skillRows.find((row) => row.id === target)?.name || "所选技能");
    element("skill-switch-copy").textContent = "切换到「" + name + "」会放弃当前未保存的草稿。";
    element("skill-switch-dialog").showModal();
    element("skill-switch-title").focus();
    return;
  }
  applySkillSwitch(target);
}

function applySkillSwitch(target) {
  if (target === "") newSkillDraft();
  else void openSkillDetail(target);
}

function revertSkillSelection() {
  element("skill-list").value = skillSelected;
  skillSwitchTarget = "";
}

function discardSkillDraft() {
  if (skillBusy) return;
  if (skillSelected === "") newSkillDraft();
  else void openSkillDetail(skillSelected);
}

function onSkillContentInput() {
  if (!skillDirty) {
    skillDirty = true;
    element("skill-status").textContent = "草稿未保存；保存会生成停用的新修订，此前的启用授权随之撤销。";
    syncSkillControls();
  }
}

async function saveSkillDraft() {
  const api = client;
  if (!api || skillBusy) return;
  const content = element("skill-content").value;
  const isNew = skillSelected === "";
  const skillId = isNew ? null : skillSelected;
  const revision = isNew ? 0 : Number(skillDetailRow?.revision || 0);
  if (!content.trim()) {
    element("skill-status").textContent = "正文为空；按模板填写 frontmatter 与四个小节后再保存。";
    return;
  }
  skillBusy = true;
  syncSkillControls();
  element("skill-status").textContent = "正在保存…";
  try {
    const row = await api.saveSkill(content, skillId, revision, AbortSignal.timeout(20000));
    if (api !== client) return;
    skillRows = skillRows.some((item) => item.id === row.id) ?
      skillRows.map((item) => (item.id === row.id ? row : item)) : [row].concat(skillRows);
    skillSelected = row.id;
    skillDetailRow = row;
    skillDirty = false;
    renderSkills();
    void loadSkillHistory();
    element("skill-status").textContent =
      "已保存为停用的新修订（内容修订 " + row.content_revision + "，编辑修订 " + row.revision +
      "）；须重新审阅并启用后才进入回合。";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    if (error instanceof RequestError && error.status === 409) {
      // 修订冲突或已归档：草稿保留在编辑框；重读详情快照推进到最新编辑修订，核对后可直接再提交。
      try {
        const fresh = await api.skillDetail(skillSelected, AbortSignal.timeout(10000));
        if (api === client) {
          skillDetailRow = fresh;
          renderSkillDetail();
        }
      } catch {
        // 详情重读失败时保留旧快照；下方提示已引导用户手动刷新。
      }
      element("skill-status").textContent =
        "保存冲突（409）：技能已在别处更新或已归档；草稿已保留，请核对详情的最新编辑修订后再提交。";
      return;
    }
    if (error instanceof RequestError && error.status === 422) {
      element("skill-status").textContent =
        "实例拒绝了这份正文（422）：检查 name/description/platforms 与四个小节" +
        "（When to Use / Procedure / Pitfalls / Verification），正文 50–24000 字。草稿已保留。";
      return;
    }
    element("skill-status").textContent = "暂时无法保存。可以稍后再试。";
  } finally {
    if (api === client) {
      skillBusy = false;
      syncSkillControls();
    }
  }
}

// ---------- 文本技能生命周期（W09.2）：修订历史分页、审阅启停/归档/恢复、回滚、导入与导出 ----------

function renderSkillHistory() {
  element("skill-history").replaceChildren(...skillHistoryRows.map((row) => new Option(
    "修订 " + row.revision + " · " + String(row.created_at || "").slice(0, 19).replace("T", " ") +
    " · " + String(row.manifest_sha256 || "").slice(0, 8), row.id)));
  element("skill-history-more").hidden = !skillHistoryCursor;
  syncSkillControls();
}

async function loadSkillHistory(more = false) {
  const api = client;
  const row = skillDetailRow;
  if (!api || !row || page !== "files") return;
  const ticket = ++skillHistoryTicket;
  try {
    const result = await api.skillHistory(row.id, more ? skillHistoryCursor : 0, AbortSignal.timeout(10000));
    if (ticket !== skillHistoryTicket || api !== client || skillDetailRow?.id !== row.id) return;
    skillHistoryRows = more ? skillHistoryRows.concat(result.items) : result.items;
    skillHistoryCursor = result.nextAfter;
    renderSkillHistory();
  } catch (error) {
    if (ticket !== skillHistoryTicket || api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    element("skill-status").textContent = "暂时无法读取修订历史。可以稍后再试。";
  }
}

function replaceOrPrependSkillRow(row) {
  skillRows = skillRows.some((item) => item.id === row.id) ?
    skillRows.map((item) => (item.id === row.id ? row : item)) : [row].concat(skillRows);
}

async function refreshSkillDetailQuiet() {
  const api = client;
  const id = skillSelected;
  if (!api || !id) return;
  try {
    const fresh = await api.skillDetail(id, AbortSignal.timeout(10000));
    if (api === client) {
      skillDetailRow = fresh;
      renderSkills();
    }
  } catch {
    // 重读失败时保留旧快照；提示已引导用户手动刷新。
  }
}

function openSkillConfirm(title, copy, confirmLabel, payload) {
  skillConfirm = payload;
  element("skill-action-title").textContent = title;
  element("skill-action-copy").textContent = copy;
  element("skill-action-confirm").textContent = confirmLabel;
  element("skill-action-dialog").showModal();
  element("skill-action-title").focus();
}

function confirmSkillState(state, label) {
  const row = skillDetailRow;
  if (!row || skillBusy || skillDirty) return;
  openSkillConfirm(label,
    row.name + "；修订 " + String(row.revision_id || "").slice(0, 8) + "…；清单 " +
    String(row.manifest_sha256 || "").slice(0, 16) + "…；文件 " +
    (Array.isArray(row.files) ? row.files : []).map((f) => f.path).join("、") +
    "。技能仅提供流程说明，不授权工具；停用或改写会撤销已使用它的运行。",
    label, { type: "state", state: state, label: label });
}

function confirmSkillRollback() {
  const row = skillDetailRow;
  const version = element("skill-history").value;
  if (!row || skillBusy || skillDirty || !version) return;
  const chosen = skillHistoryRows.find((item) => item.id === version);
  openSkillConfirm("复制历史为新修订",
    "把修订 " + (chosen ? chosen.revision : "") + " 复制为新修订；不会改写历史，新修订保持停用，须重新审阅并启用。",
    "创建停用修订", { type: "rollback", revisionId: version });
}

function confirmSkillImport(file, format) {
  const selected = skillSelected || null;
  openSkillConfirm("导入停用修订",
    file.name + "；" + (selected ?
      "将替换所选技能的完整文件集合并停用，旧版本保留。" :
      "新技能将保持停用，审阅后才能启用。") + "不会执行文件。",
    "仅导入为停用", { type: "import", file: file, format: format, skillId: selected,
      revision: selected && skillDetailRow ? Number(skillDetailRow.revision) : 0 });
}

async function runSkillStateChange(state, label) {
  const api = client;
  const row = skillDetailRow;
  if (!api || skillBusy || !row || skillDirty) return;
  skillBusy = true;
  syncSkillControls();
  try {
    const updated = await api.changeSkillState(
      row.id, row.revision, state, row.revision_id, row.manifest_sha256, AbortSignal.timeout(15000));
    if (api !== client) return;
    skillDetailRow = updated;
    replaceOrPrependSkillRow(updated);
    renderSkills();
    element("skill-status").textContent =
      label + "：「" + updated.name + "」现在是" + (SKILL_STATES[updated.state] || updated.state) +
      "（编辑修订 " + updated.revision + "）。";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    if (error instanceof RequestError && error.status === 409) {
      await refreshSkillDetailQuiet();
      element("skill-status").textContent =
        "状态决定冲突（409）：技能已在别处审阅、更新或归档；详情已重读，请核对后再操作。";
      return;
    }
    if (error instanceof RequestError && error.status === 422) {
      element("skill-status").textContent =
        "实例拒绝（422）：最多 32 个启用技能，或修订数已达上限；详情未变化。";
      return;
    }
    element("skill-status").textContent = "暂时无法完成状态决定。可以稍后再试。";
  } finally {
    if (api === client) {
      skillBusy = false;
      syncSkillControls();
    }
  }
}

async function runSkillRollback(payload) {
  const api = client;
  const row = skillDetailRow;
  if (!api || skillBusy || !row || skillDirty) return;
  skillBusy = true;
  syncSkillControls();
  try {
    const updated = await api.rollbackSkill(
      row.id, row.revision, payload.revisionId, AbortSignal.timeout(20000));
    if (api !== client) return;
    skillDetailRow = updated;
    replaceOrPrependSkillRow(updated);
    renderSkills();
    skillBusy = false;
    // 回执不含正文：重读详情同步编辑框正文（复制的历史修订）与修订历史。
    await openSkillDetail(row.id);
    if (api !== client) return;
    element("skill-status").textContent =
      "已复制为新修订（内容修订 " + updated.content_revision + "，编辑修订 " + updated.revision +
      "，保持停用）；须重新审阅并启用。";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    if (error instanceof RequestError && error.status === 409) {
      await refreshSkillDetailQuiet();
      await loadSkillHistory();
      element("skill-status").textContent =
        "回滚冲突（409）：技能已在别处更新或已归档；详情与历史已重读，请核对后再操作。";
      return;
    }
    if (error instanceof RequestError && error.status === 422) {
      element("skill-status").textContent =
        "实例拒绝（422）：修订数已达上限（128），无法再复制历史修订。";
      return;
    }
    element("skill-status").textContent = "暂时无法回滚。可以稍后再试。";
  } finally {
    if (api === client) {
      skillBusy = false;
      syncSkillControls();
    }
  }
}

async function runSkillImport(payload) {
  const api = client;
  if (!api || skillBusy) return;
  skillBusy = true;
  syncSkillControls();
  element("skill-import-status").textContent = "正在导入…";
  try {
    const objectId = await api.uploadObject(
      payload.file, payload.format === "zip" ? "application/zip" : "text/markdown", AbortSignal.timeout(30000));
    if (api !== client) return;
    const row = await api.importSkill(
      objectId, payload.format, payload.skillId, payload.revision, AbortSignal.timeout(30000));
    if (api !== client) return;
    replaceOrPrependSkillRow(row);
    skillSelected = row.id;
    skillDetailRow = row;
    skillDirty = false;
    renderSkills();
    skillBusy = false;
    await openSkillDetail(row.id);
    if (api !== client) return;
    element("skill-import-status").textContent =
      "已导入为停用修订（内容修订 " + row.content_revision + "）；须重新审阅并启用。";
    element("skill-import-form").reset();
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    if (error instanceof RequestError && error.status === 409) {
      await refreshSkillDetailQuiet();
      element("skill-import-status").textContent =
        "导入冲突（409）：所选技能已在别处更新或已归档；详情已重读，请核对后重试。";
      return;
    }
    if (error instanceof RequestError && error.status === 422) {
      element("skill-import-status").textContent =
        "实例拒绝了这个包（422）：检查 SKILL.md frontmatter 与四个小节；ZIP 须为扁平文本包（≤17 个文件）。";
      return;
    }
    element("skill-import-status").textContent = "暂时无法导入。可以稍后再试。";
  } finally {
    if (api === client) {
      skillBusy = false;
      syncSkillControls();
    }
  }
}

async function exportSkillZip() {
  const api = client;
  const row = skillDetailRow;
  if (!api || skillBusy || !row || skillDirty) return;
  skillBusy = true;
  syncSkillControls();
  try {
    const value = await api.exportSkill(row.id, row.revision_id, AbortSignal.timeout(30000));
    if (api !== client) return;
    const blob = await api.objectBlob(value.objectId, AbortSignal.timeout(30000));
    if (api !== client) return;
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = value.filename;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    element("skill-status").textContent =
      "已导出 " + value.filename + "（清单 " + value.sha256.slice(0, 16) + "…）。";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    element("skill-status").textContent = "暂时无法导出。可以稍后再试。";
  } finally {
    if (api === client) {
      skillBusy = false;
      syncSkillControls();
    }
  }
}

async function submitSkillImport(event) {
  event?.preventDefault();
  if (!client || skillBusy || skillDirty) return;
  const file = element("skill-import-file").files[0];
  if (!file || file.size > 1048576 || !/\.(md|zip)$/i.test(file.name)) {
    element("skill-import-status").textContent = "请选择不超过 1 MiB 的 SKILL.md 或扁平 ZIP 文本包。";
    return;
  }
  confirmSkillImport(file, /\.zip$/i.test(file.name) ? "zip" : "markdown");
}

async function runSkillConfirm(payload) {
  if (payload.type === "state") await runSkillStateChange(payload.state, payload.label);
  else if (payload.type === "rollback") await runSkillRollback(payload);
  else if (payload.type === "import") await runSkillImport(payload);
}

// ---------- 可信插件（W09.3）：本地市场扫描、来源登记、列表分页与详情回读 ----------

const EXTENSION_STATES = { enabled: "已启用", disabled: "已停用" };

function clearExtensionState() {
  extToken += 1;
  extBusy = false;
  extRows = [];
  extCursor = 0;
  extSelected = "";
  extDetailRow = null;
  extMarketItems = [];
  extMarketSource = "";
  extConfirm = null;
  extConfirmDone = false;
  element("extension-select").replaceChildren(new Option("选择插件", ""));
  element("extension-more").hidden = true;
  element("extension-market-source").value = "";
  element("extension-source").value = "";
  element("extension-market-status").textContent = "";
  element("extension-install-status").textContent = "";
  element("extension-status").textContent = "";
  element("extension-candidates").replaceChildren();
  element("extension-detail").replaceChildren();
  extActionsRows = [];
  extActionsCursor = "";
  element("extension-actions").replaceChildren();
  element("extension-actions-more").hidden = true;
  element("extension-install-form").reset();
  element("extension-market-form").reset();
  syncExtensionControls();
}

function syncExtensionControls() {
  element("extension-refresh").disabled = extBusy;
  element("extension-select").disabled = extBusy;
  element("extension-more").disabled = extBusy || !extCursor;
  element("extension-market-source").disabled = extBusy;
  element("extension-market-scan").disabled = extBusy;
  element("extension-source").disabled = extBusy;
  element("extension-install").disabled = extBusy;
  element("extension-authorize").disabled = extBusy || !extDetailRow ||
    extDetailRow.is_current_version === false || !selectedExtensionTools().length;
  element("extension-disable").disabled = extBusy || !extDetailRow;
  for (const box of document.querySelectorAll("#extension-tools input")) box.disabled = extBusy;
  element("extension-actions-refresh").disabled = extBusy || !extDetailRow;
  element("extension-actions-more").disabled = extBusy || !extActionsCursor;
  for (const button of document.querySelectorAll("#extension-candidates button")) {
    button.disabled = extBusy || button.dataset.staticDisabled === "1";
  }
}

function extensionOptionLabel(row) {
  return row.name + (row.version ? " · " + row.version : "") +
    " · " + (EXTENSION_STATES[row.state] || row.state || "未知状态");
}

function renderExtensions() {
  element("extension-select").replaceChildren(...[new Option("选择插件", "")].concat(
    extRows.map((row) => new Option(extensionOptionLabel(row), row.id))));
  element("extension-select").value = extSelected;
  element("extension-more").hidden = !extCursor;
  renderExtensionDetail();
  syncExtensionControls();
}

function renderExtensionTools() {
  const holder = element("extension-tools");
  const row = extDetailRow;
  const tools = row && extSelected && Array.isArray(row.tools) ? row.tools : [];
  holder.replaceChildren(...tools.map((tool) => {
    const item = child("label", "", "extension-tool");
    const box = document.createElement("input");
    box.type = "checkbox";
    box.value = String(tool.name || "");
    box.dataset.granted = tool.granted ? "1" : "";
    item.append(box, document.createTextNode(
      tool.name + (tool.granted ? "（已授权）" : "（未授权）")));
    return item;
  }));
  holder.hidden = !tools.length;
  syncExtensionControls();
}

function selectedExtensionTools() {
  return Array.from(document.querySelectorAll("#extension-tools input:checked"))
    .map((box) => box.value);
}

function renderExtensionDetail() {
  const node = element("extension-detail");
  node.replaceChildren();
  renderExtensionTools();
  if (!extDetailRow || extSelected === "") {
    node.textContent = "";
    return;
  }
  const row = extDetailRow;
  const tools = Array.isArray(row.tools) ? row.tools : [];
  node.textContent = [
    row.name + (row.version ? " · " + row.version : "") + " · " +
      (EXTENSION_STATES[row.state] || row.state || "未知状态") + " · 修订 " + row.revision,
    "包 " + String(row.package_sha256 || "").slice(0, 16) + "… · 清单 " +
      String(row.catalog_sha256 || "").slice(0, 16) + "…",
    String(row.source || "") ? "来源 " + row.source : "",
    "工具 " + tools.length + " 个：" + (tools.map((tool) =>
      tool.name + (tool.granted ? "（已授权）" : "（未授权）")).join("、") || "无"),
    (Number.isInteger(row.file_count) ? "文件 " + row.file_count + " 个" : "") +
      (Number.isInteger(row.total_bytes) ? " · " + row.total_bytes + " 字节" : ""),
    row.is_current_version === false ? "登记的快照不是当前头修订；以详情回读为准。" : "",
    row.runtime_error_code ? "最近运行错误码 " + row.runtime_error_code : "",
  ].filter(Boolean).join("\n");
}

async function loadExtensions(options = {}) {
  const api = client;
  if (!api || page !== "files") return;
  const token = ++extToken;
  try {
    const result = await api.extensionsPage(options.more ? extCursor : 0, AbortSignal.timeout(10000));
    if (token !== extToken || api !== client) return;
    extRows = options.more ? extRows.concat(result.items) : result.items;
    extCursor = result.nextAfter;
    if (extSelected && extDetailRow && !extRows.some((row) => row.id === extSelected)) {
      extRows = [extDetailRow].concat(extRows);
    }
    renderExtensions();
    if (!options.more && !extRows.length) {
      element("extension-status").textContent =
        "还没有登记插件。从本机来源目录登记，或先扫描本地市场目录。";
    }
  } catch (error) {
    if (token !== extToken || api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    element("extension-status").textContent = "暂时无法读取插件列表。可以稍后刷新再试。";
  }
}

async function openExtensionDetail(id) {
  const api = client;
  if (!api) return;
  const token = ++extToken;
  extBusy = true;
  syncExtensionControls();
  try {
    const row = await api.extensionDetail(id, AbortSignal.timeout(10000));
    if (token !== extToken || api !== client) return;
    extSelected = id;
    extDetailRow = row;
    renderExtensions();
    void loadExtensionActions();
    element("extension-status").textContent =
      "已读取「" + row.name + "」当前登记快照；换包指纹后原授权失效，工具须重新逐个授权。";
  } catch (error) {
    if (token !== extToken || api !== client) return;
    element("extension-select").value = extSelected;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    element("extension-status").textContent = "暂时无法读取这个插件的详情。可以稍后再试。";
  } finally {
    if (api === client) {
      extBusy = false;
      syncExtensionControls();
    }
  }
}

function replaceOrPrependExtensionRow(row) {
  extRows = extRows.some((item) => item.id === row.id) ?
    extRows.map((item) => (item.id === row.id ? row : item)) : [row].concat(extRows);
}

function openExtensionConfirm(title, copy, confirmLabel, payload) {
  extConfirm = payload;
  element("extension-action-title").textContent = title;
  element("extension-action-copy").textContent = copy;
  element("extension-action-confirm").textContent = confirmLabel;
  element("extension-action-dialog").showModal();
  element("extension-action-title").focus();
}

async function registerExtensionFlow(payload) {
  const api = client;
  if (!api || extBusy) return;
  extBusy = true;
  syncExtensionControls();
  element("extension-install-status").textContent = "正在登记…";
  try {
    const row = await api.registerExtension(
      crypto.randomUUID(), payload.source, payload.extensionId, payload.revision, AbortSignal.timeout(30000));
    if (api !== client) return;
    replaceOrPrependExtensionRow(row);
    extSelected = row.id;
    extDetailRow = row;
    renderExtensions();
    await loadExtensions({ quiet: true });
    if (api !== client) return;
    element("extension-install-status").textContent =
      "已登记「" + row.name + (row.version ? " " + row.version : "") +
      "」（修订 " + row.revision + "）；工具尚未授权，须逐个授权后才能进入回合。";
    if (extMarketSource) void scanExtensionMarket(extMarketSource, { quiet: true });
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    if (error instanceof RequestError && error.status === 409) {
      await loadExtensions({ quiet: true });
      await openExtensionDetail(extSelected);
      if (api !== client) return;
      element("extension-install-status").textContent =
        "登记冲突（409）：插件已在别处登记或更新；列表与详情已重读，请核对后重试。";
      return;
    }
    if (error instanceof RequestError && error.status === 503) {
      element("extension-install-status").textContent =
        "来源目录当前不可读（503）：确认路径在本机且实例可访问后重试。";
      return;
    }
    if (error instanceof RequestError && error.status === 422) {
      element("extension-install-status").textContent =
        "实例拒绝了这个来源（422）：目录必须存在且为绝对路径，并包含合法的 extension.json 与入口模块。";
      return;
    }
    element("extension-install-status").textContent = "暂时无法登记。可以稍后再试。";
  } finally {
    if (api === client) {
      extBusy = false;
      syncExtensionControls();
    }
  }
}

async function scanExtensionMarket(source, options = {}) {
  const api = client;
  if (!api || extBusy) return;
  const statusNode = element("extension-market-status");
  if (!options.quiet) statusNode.textContent = "正在扫描…";
  extBusy = true;
  syncExtensionControls();
  try {
    const result = await api.scanExtensionMarket(source, AbortSignal.timeout(20000));
    if (api !== client) return;
    extMarketItems = result.items;
    extMarketSource = source;
    renderExtensionMarket();
    statusNode.textContent = result.items.length ?
      "市场 " + source + " 扫描到 " + result.scanned + " 个插件。" :
      "市场目录里没有可识别的插件（每个插件需为含 extension.json 的子目录）。";
  } catch (error) {
    if (api !== client) return;
    extMarketItems = [];
    extMarketSource = "";
    element("extension-candidates").replaceChildren();
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    if (error instanceof RequestError && error.status === 422) {
      statusNode.textContent = "请输入存在的绝对目录路径（422）。";
      return;
    }
    statusNode.textContent = "暂时无法扫描市场目录。可以稍后再试。";
  } finally {
    if (api === client) {
      extBusy = false;
      syncExtensionControls();
    }
  }
}

function renderExtensionMarket() {
  const list = element("extension-candidates");
  list.replaceChildren();
  for (const item of extMarketItems) {
    const card = child("article", "", "extension-candidate");
    card.append(child("h4", item.name + (item.version ? " · " + item.version : ""), "batch-candidate-head"));
    card.append(child("p", "来源 " + String(item.source || ""), "work-detail"));
    card.append(child("p", "清单 " + String(item.catalog_sha256 || "").slice(0, 16) + "…" +
      (item.installed ? " · 已登记" + (item.is_current_version ? "且为当前版本" : "（版本或清单已变化，可更新）") : " · 未登记"),
      "work-detail"));
    const actions = child("div", "", "semantic-actions");
    const button = child("button", item.installed ? (item.is_current_version ? "已是当前版本" : "更新插件") : "登记插件",
      "quiet-button");
    button.type = "button";
    if (item.installed && item.is_current_version) {
      button.disabled = true;
      button.dataset.staticDisabled = "1";
    }
    else {
      button.dataset.source = String(item.source || "");
      button.dataset.extensionId = item.extension_id ? String(item.extension_id) : "";
      button.dataset.revision = String(item.revision || 0);
      button.dataset.name = String(item.name || "");
      button.dataset.version = String(item.version || "");
    }
    actions.append(button);
    card.append(actions);
    list.append(card);
  }
  syncExtensionControls();
}

function confirmExtensionInstall(button) {
  const source = button.dataset.source;
  if (!source || extBusy) return;
  const extensionId = button.dataset.extensionId || null;
  const revision = Number(button.dataset.revision || 0);
  const name = button.dataset.name || "插件";
  const version = button.dataset.version || "";
  const update = Boolean(extensionId);
  openExtensionConfirm(update ? "更新插件" : "登记插件",
    name + (version ? " " + version : "") + "；来源 " + source +
    "。登记只读取包快照、不执行任何代码；换包指纹后原授权失效，工具须重新逐个授权。",
    update ? "更新登记" : "登记插件",
    { source: source, extensionId: extensionId, revision: update ? revision : 0 });
}

const EXTENSION_ACTION_STATES = {
  pending: "待审批", approved: "已批准", executing: "执行中",
  ok: "已完成", error: "已失败", denied: "已拒绝", cancelled: "已取消",
};
const EXTENSION_EFFECTS = { none: "无副作用", applied: "已生效", unknown: "效果未知" };

function renderExtensionActions() {
  const holder = element("extension-actions");
  if (!extSelected) {
    holder.replaceChildren();
    return;
  }
  if (!extActionsRows.length) {
    holder.replaceChildren(child("p", "还没有调用记录。插件被回合调用后，这里会显示每次调用的状态、效果与产物元数据。", "work-detail"));
  } else {
    holder.replaceChildren(...extActionsRows.map((row) => {
      const card = child("article", "", "extension-candidate");
      card.append(child("h4", String(row.tool || "") + " · " +
        (EXTENSION_ACTION_STATES[row.state] || row.state || "未知状态") + " · " +
        (EXTENSION_EFFECTS[row.effect] || row.effect || ""), "batch-candidate-head"));
      const artifacts = Array.isArray(row.artifacts) ? row.artifacts : [];
      const lines = [String(row.ended_at || "").slice(0, 19).replace("T", " ")];
      if (artifacts.length) {
        lines.push("产物 " + artifacts.length + " 个：" + artifacts.map((item) =>
          String(item.media_type || "") + " · " + String(item.bytes ?? "?") + " 字节").join("；"));
      }
      card.append(child("p", lines.filter(Boolean).join(" · "), "work-detail"));
      return card;
    }));
  }
  element("extension-actions-more").hidden = !extActionsCursor;
  syncExtensionControls();
}

async function loadExtensionActions(more = false) {
  const api = client;
  const row = extDetailRow;
  if (!api || !row || !extSelected) return;
  const ticket = ++extActionsTicket;
  try {
    const result = await api.extensionActions(row.id, more ? extActionsCursor : "", AbortSignal.timeout(10000));
    if (ticket !== extActionsTicket || api !== client || extDetailRow?.id !== row.id) return;
    extActionsRows = more ? extActionsRows.concat(result.items) : result.items;
    extActionsCursor = result.nextAfter;
    renderExtensionActions();
  } catch (error) {
    if (ticket !== extActionsTicket || api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    extActionsRows = [];
    extActionsCursor = "";
    renderExtensionActions();
    element("extension-actions").replaceChildren(
      child("p", "最近调用读取失败，请稍后用「刷新调用记录」重试。", "work-detail"));
  }
}

async function refreshExtensionDetailQuiet() {
  const api = client;
  const id = extSelected;
  if (!api || !id) return;
  try {
    const fresh = await api.extensionDetail(id, AbortSignal.timeout(10000));
    if (api === client) {
      extDetailRow = fresh;
      renderExtensions();
    }
  } catch {
    // 重读失败时保留旧快照；状态行已引导用户核对。
  }
}

async function runExtensionAuthorize(payload) {
  const api = client;
  const row = extDetailRow;
  if (!api || extBusy || !row) return;
  extBusy = true;
  syncExtensionControls();
  try {
    const updated = await api.authorizeExtension(
      row.id, row.revision, row.package_sha256, row.catalog_sha256, row.history_epoch,
      payload.tools, AbortSignal.timeout(20000));
    if (api !== client) return;
    extDetailRow = updated;
    replaceOrPrependExtensionRow(updated);
    renderExtensions();
    element("extension-status").textContent =
      "已授权并启用「" + updated.name + "」：" + (Array.isArray(updated.tools) ?
        updated.tools.filter((tool) => tool.granted).map((tool) => tool.name).join("、") : "") +
      "；旧授权已撤销，已排队的调用被取消。";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    if (error instanceof RequestError && error.status === 409) {
      await refreshExtensionDetailQuiet();
      element("extension-status").textContent =
        "授权冲突（409）：插件已在别处登记、更新或授权（或快照指纹已过期）；详情已重读，请核对后再授权。";
      return;
    }
    if (error instanceof RequestError && error.status === 422) {
      element("extension-status").textContent =
        "实例拒绝（422）：所选工具须来自当前目录清单，且整个 Agent 最多同时启用 64 个插件工具。";
      return;
    }
    element("extension-status").textContent = "暂时无法完成授权。可以稍后再试。";
  } finally {
    if (api === client) {
      extBusy = false;
      syncExtensionControls();
    }
  }
}

async function runExtensionDisable() {
  const api = client;
  const row = extDetailRow;
  if (!api || extBusy || !row) return;
  extBusy = true;
  syncExtensionControls();
  try {
    const updated = await api.disableExtension(row.id, row.revision, AbortSignal.timeout(20000));
    if (api !== client) return;
    extDetailRow = updated;
    replaceOrPrependExtensionRow(updated);
    renderExtensions();
    element("extension-status").textContent = "已停用「" + updated.name +
      "」；全部工具授权已撤销，须重新授权后才能进入回合。";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    if (error instanceof RequestError && error.status === 409) {
      await refreshExtensionDetailQuiet();
      element("extension-status").textContent =
        "停用冲突（409）：插件已在别处更新；详情已重读，请核对修订后再停用。";
      return;
    }
    element("extension-status").textContent = "暂时无法停用。可以稍后再试。";
  } finally {
    if (api === client) {
      extBusy = false;
      syncExtensionControls();
    }
  }
}

// ---------- MCP 服务器（W10.1）：配置引导、显式连接与状态回读 ----------

const MCP_WORK_STATES = {
  idle: "未连接", starting: "连接中", ready: "已连接",
  failed: "连接失败", unknown: "结果未知",
};

const MCP_CALL_STATES = {
  prepared: "准备中", dispatched: "已下发", done: "已完成",
  failed: "失败", denied: "已拒绝", unknown: "结果未知", cancelled: "已取消",
};

function clearMcpWorkState() {
  mcpWorkToken += 1;
  mcpWorkBusy = false;
  mcpWorkRows = [];
  mcpWorkSelected = "";
  mcpWorkDetailRow = null;
  element("mcp-server-select").replaceChildren(new Option("选择服务器", ""));
  element("mcp-work-status").textContent = "";
  element("mcp-work-detail").replaceChildren();
  mcpCatalogRows = [];
  mcpCatalogCursor = null;
  mcpCatalogFingerprint = "";
  mcpBatchSelection.clear();
  mcpCatalogTicket += 1;
  element("mcp-catalog").replaceChildren();
  element("mcp-catalog-status").textContent = "";
  element("mcp-catalog-more").hidden = true;
  element("mcp-evidence").value = "";
  element("mcp-catalog-area").hidden = true;
  mcpCallsRows = [];
  mcpCallsCursor = null;
  mcpCallsTicket += 1;
  element("mcp-health-line").textContent = "";
  element("mcp-calls-status").textContent = "";
  element("mcp-calls").replaceChildren();
  element("mcp-calls-more").hidden = true;
  element("mcp-calls-area").hidden = true;
  mcpOAuthToken += 1;
  mcpOAuthLinks.clear();
  element("mcp-oauth-status").textContent = "";
  clearMcpOAuthLinkDom();
  element("mcp-oauth-area").hidden = true;
  mcpActionConfirm = null;
  syncMcpWorkControls();
}

function syncMcpWorkControls() {
  element("mcp-work-refresh").disabled = mcpWorkBusy;
  element("mcp-server-select").disabled = mcpWorkBusy;
  const row = mcpWorkDetailRow;
  element("mcp-work-connect").disabled = mcpWorkBusy || !row ||
    row.state === "ready" || row.state === "starting";
  element("mcp-work-disconnect").disabled = mcpWorkBusy || !row;
  element("mcp-work-reset").disabled = mcpWorkBusy || !row;
  element("mcp-catalog-refresh").disabled = mcpWorkBusy || !row;
  element("mcp-catalog-more").disabled = mcpWorkBusy || mcpCatalogCursor === null;
  element("mcp-authorization-batch").disabled = mcpWorkBusy || row?.state !== "ready" ||
    !mcpCatalogFingerprint || mcpCatalogCursor !== null;
  element("mcp-evidence").disabled = mcpWorkBusy;
  for (const button of document.querySelectorAll("#mcp-catalog button")) button.disabled = mcpWorkBusy;
  for (const box of document.querySelectorAll("#mcp-catalog input[type=\"checkbox\"]")) box.disabled = mcpWorkBusy;
  element("mcp-calls-refresh").disabled = mcpWorkBusy || !mcpWorkDetailRow;
  element("mcp-calls-more").disabled = mcpWorkBusy || mcpCallsCursor === null;
  element("mcp-oauth-start").disabled = mcpWorkBusy || !mcpWorkDetailRow ||
    mcpWorkDetailRow.transport !== "streamable_http" || mcpWorkDetailRow.auth_mode !== "oauth";
}

function mcpWorkOptionLabel(row) {
  return row.name + " · " + (MCP_WORK_STATES[row.state] || row.state || "未知状态") +
    (Number.isInteger(row.tool_count) && row.tool_count ? " · " + row.tool_count + " 个工具" : "");
}

function renderMcpServers() {
  element("mcp-server-select").replaceChildren(...[new Option("选择服务器", "")].concat(
    mcpWorkRows.map((row) => new Option(mcpWorkOptionLabel(row), row.config_id))));
  element("mcp-server-select").value = mcpWorkSelected;
  renderMcpWorkDetail();
  renderMcpOAuth();
  syncMcpWorkControls();
}

function renderMcpWorkDetail() {
  const node = element("mcp-work-detail");
  node.replaceChildren();
  if (!mcpWorkDetailRow || mcpWorkSelected === "") {
    node.textContent = "";
    return;
  }
  const row = mcpWorkDetailRow;
  const transport = String(row.transport || "") === "streamable_http" ?
    "HTTP " + String(row.endpoint || "") + " · 认证 " + String(row.auth_mode || "none") :
    "本地命令 " + String(row.command || "") + " " + (Array.isArray(row.arguments) ? row.arguments.join(" ") : "");
  node.textContent = [
    row.name + " · " + (MCP_WORK_STATES[row.state] || row.state || "未知状态") +
      " · 配置修订 " + row.revision,
    transport,
    row.connected_at ? "连接于 " + String(row.connected_at).slice(0, 19).replace("T", " ") : "",
    Number.isInteger(row.tool_count) && row.tool_count ?
      "目录 " + row.tool_count + " 个工具 · 已授权 " + (row.authorized_tools ?? 0) +
      " · 只读 " + (row.read_only_tools ?? 0) : "",
    row.error_code ? "最近错误码 " + row.error_code : "",
    row.enabled === false ? "配置已停用；启用后才能连接。" : "",
  ].filter(Boolean).join("\n");
}

async function loadMcpServers(options = {}) {
  const api = client;
  if (!api || page !== "files") return;
  const token = ++mcpWorkToken;
  try {
    const result = await api.mcpServersOverview(AbortSignal.timeout(10000));
    if (token !== mcpWorkToken || api !== client) return;
    mcpWorkRows = result.items;
    if (mcpWorkSelected && !mcpWorkRows.some((row) => row.config_id === mcpWorkSelected)) {
      mcpWorkSelected = "";
      mcpWorkDetailRow = null;
    } else if (mcpWorkSelected) {
      mcpWorkDetailRow = mcpWorkRows.find((row) => row.config_id === mcpWorkSelected) || null;
    }
    renderMcpServers();
    if (!options.quiet && !mcpWorkRows.length) {
      element("mcp-work-status").textContent =
        "还没有 MCP 配置。到设置页「配置」区新建（类型选 MCP），再回这里显式连接。";
    }
  } catch (error) {
    if (token !== mcpWorkToken || api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    element("mcp-work-status").textContent = "暂时无法读取 MCP 服务器列表。可以稍后刷新再试。";
  }
}

async function openMcpServerDetail(configId) {
  const api = client;
  if (!api) return;
  const token = ++mcpWorkToken;
  // W19：切换目标服务器时先撤下上一台的授权链接与结果状态，迟到回执按令牌丢弃。
  mcpOAuthToken += 1;
  clearMcpOAuthLinkDom();
  element("mcp-oauth-status").textContent = "";
  mcpWorkBusy = true;
  syncMcpWorkControls();
  try {
    const fresh = await api.mcpServerDetail(configId, AbortSignal.timeout(10000));
    if (token !== mcpWorkToken || api !== client) return;
    mcpWorkSelected = configId;
    mcpWorkDetailRow = fresh;
    renderMcpServers();
    void loadMcpCatalog();
    void loadMcpCalls();
    void loadMcpHealth();
    element("mcp-work-status").textContent =
      "已读取「" + fresh.name + "」；连接会握手并拉取工具目录，本区块不会自动连接。";
  } catch (error) {
    if (token !== mcpWorkToken || api !== client) return;
    element("mcp-server-select").value = mcpWorkSelected;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    element("mcp-work-status").textContent = "暂时无法读取这个服务器的详情。可以稍后再试。";
  } finally {
    if (api === client) {
      mcpWorkBusy = false;
      syncMcpWorkControls();
    }
  }
}

async function connectMcpServer() {
  const api = client;
  const row = mcpWorkDetailRow;
  if (!api || mcpWorkBusy || !row) return;
  mcpWorkBusy = true;
  syncMcpWorkControls();
  element("mcp-work-status").textContent = "正在连接「" + row.name + "」…";
  try {
    const result = await api.mcpConnect(row.config_id, row.revision, AbortSignal.timeout(60000));
    if (api !== client) return;
    const fresh = await api.mcpServerDetail(row.config_id, AbortSignal.timeout(10000));
    if (api !== client) return;
    mcpWorkDetailRow = fresh;
    mcpWorkRows = mcpWorkRows.some((item) => item.config_id === fresh.config_id) ?
      mcpWorkRows.map((item) => (item.config_id === fresh.config_id ? fresh : item)) :
      mcpWorkRows.concat([fresh]);
    renderMcpServers();
    void loadMcpCatalog();
    void loadMcpCalls();
    void loadMcpHealth();
    if (result.connected) {
      element("mcp-work-status").textContent =
        "已连接「" + fresh.name + "」：目录 " + (fresh.tool_count ?? 0) +
        " 个工具；工具须逐个授权后才会进入回合（授权属目录审查）。";
    } else {
      element("mcp-work-status").textContent =
        "连接未成功（" + (fresh.error_code || "未知错误码") +
        "）：服务器状态已如实记录；核对配置与远端后再试，不影响其他功能。";
    }
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    if (error instanceof RequestError && error.status === 409) {
      await loadMcpServers({ quiet: true });
      element("mcp-work-status").textContent =
        "连接冲突（409）：配置已在别处更新；列表已刷新，请核对修订后再连接。";
      return;
    }
    element("mcp-work-status").textContent = "暂时无法连接。可以稍后再试。";
  } finally {
    if (api === client) {
      mcpWorkBusy = false;
      syncMcpWorkControls();
    }
  }
}

function openMcpConfirm(title, copy, confirmLabel, payload, items = []) {
  mcpActionConfirm = payload;
  element("mcp-action-title").textContent = title;
  element("mcp-action-copy").textContent = copy;
  const list = element("mcp-action-items");
  list.replaceChildren(...items.map((item) => child("li", item)));
  element("mcp-action-review").hidden = !items.length;
  element("mcp-action-confirm").textContent = confirmLabel;
  element("mcp-action-dialog").showModal();
  element(payload.kind === "batch" ? "mcp-action-cancel" : "mcp-action-title").focus();
}

async function runMcpLifecycle(kind) {
  const api = client;
  const row = mcpWorkDetailRow;
  if (!api || mcpWorkBusy || !row) return;
  mcpWorkBusy = true;
  syncMcpWorkControls();
  try {
    const fresh = kind === "disconnect" ?
      await api.mcpDisconnect(row.config_id, AbortSignal.timeout(15000)) :
      await api.mcpReset(row.config_id, AbortSignal.timeout(15000));
    if (api !== client) return;
    mcpWorkDetailRow = fresh;
    mcpWorkRows = mcpWorkRows.some((item) => item.config_id === fresh.config_id) ?
      mcpWorkRows.map((item) => (item.config_id === fresh.config_id ? fresh : item)) :
      mcpWorkRows.concat([fresh]);
    renderMcpServers();
    void loadMcpHealth();
    element("mcp-work-status").textContent = kind === "disconnect" ?
      "已断开「" + fresh.name + "」；工具授权保持，重新连接后仍受原授权约束。" :
      "已重置「" + fresh.name + "」状态；错误码已清除。";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    element("mcp-work-status").textContent =
      kind === "disconnect" ? "暂时无法断开。可以稍后再试。" : "暂时无法重置。可以稍后再试。";
  } finally {
    if (api === client) {
      mcpWorkBusy = false;
      syncMcpWorkControls();
    }
  }
}

// ---------- MCP 工具目录与逐工具授权（W10.2） ----------

function renderMcpCatalog() {
  const holder = element("mcp-catalog");
  const connected = mcpWorkDetailRow && mcpWorkDetailRow.state === "ready" && mcpCatalogFingerprint;
  element("mcp-catalog-area").hidden = !mcpWorkDetailRow;
  if (!mcpWorkDetailRow) return;
  if (!connected) {
    holder.replaceChildren(child("p",
      "连接并发现工具目录后，才能在这里审查与授权工具。", "work-detail"));
    element("mcp-catalog-more").hidden = true;
    syncMcpWorkControls();
    return;
  }
  if (!mcpCatalogRows.length) {
    holder.replaceChildren(child("p", "目录里没有工具。", "work-detail"));
    syncMcpWorkControls();
    return;
  }
  holder.replaceChildren(...mcpCatalogRows.map((row) => {
    const card = child("article", "", "extension-candidate");
    const head = child("div", "", "mcp-tool-head");
    head.append(child("h4", String(row.name || "") +
      (row.exposed_name && row.exposed_name !== row.name ? "（暴露为 " + row.exposed_name + "）" : ""), ""));
    const badge = child("span", row.authorized ? "已授权" : "未授权", "badge");
    badge.dataset.granted = row.authorized ? "1" : "0";
    head.append(badge);
    const readOnlyBadge = child("span", row.read_only ? "只读" : "可写", "badge");
    head.append(readOnlyBadge);
    card.append(head);
    card.append(child("p", String(row.description || "（无描述）"), "work-detail"));
    const body = child("div", "", "mcp-tool-body");
    const selected = document.createElement("input");
    selected.type = "checkbox";
    selected.checked = mcpBatchSelection.get(row.tool_id) ?? row.authorized === true;
    selected.addEventListener("change", () => mcpBatchSelection.set(row.tool_id, selected.checked));
    const selectionLabel = child("label", " 在批量保存中授权 " + (row.name || "此工具"));
    selectionLabel.prepend(selected);
    body.append(selectionLabel);
    const readOnlyBox = child("label", " 只读（无需审批；仅所有者声明）", "");
    const box = document.createElement("input");
    box.type = "checkbox";
    box.checked = row.read_only === true;
    box.dataset.toolId = String(row.tool_id || "");
    box.addEventListener("change", () => { row.read_only = box.checked; });
    readOnlyBox.prepend(box);
    body.append(readOnlyBox);
    const schemaWrap = document.createElement("details");
    schemaWrap.append(child("summary", "inputSchema", ""));
    const schema = document.createElement("pre");
    schema.className = "reflection-detail";
    schema.textContent = JSON.stringify(row.input_schema ?? {}, null, 1);
    schemaWrap.append(schema);
    body.append(schemaWrap);
    const actions = child("div", "", "semantic-actions");
    const decide = child("button", row.authorized ? "撤销授权" : "授予授权", "quiet-button");
    decide.type = "button";
    decide.dataset.decide = row.authorized ? "revoke" : "grant";
    decide.dataset.toolId = String(row.tool_id || "");
    actions.append(decide);
    body.append(actions);
    card.append(body);
    return card;
  }));
  element("mcp-catalog-more").hidden = mcpCatalogCursor === null;
  syncMcpWorkControls();
}

async function loadMcpCatalog(more = false) {
  const api = client;
  const row = mcpWorkDetailRow;
  if (!api || !row) return;
  // 未连接（尚无服务器行）时不请求目录：直接渲染引导文案。
  if (row.state !== "ready") {
    mcpCatalogTicket += 1;
    mcpCatalogRows = [];
    mcpCatalogCursor = null;
    mcpCatalogFingerprint = "";
    mcpBatchSelection.clear();
    renderMcpCatalog();
    return;
  }
  const ticket = ++mcpCatalogTicket;
  try {
    const result = await api.mcpCatalog(
      row.config_id, more ? mcpCatalogCursor : null, AbortSignal.timeout(10000));
    if (ticket !== mcpCatalogTicket || api !== client || mcpWorkDetailRow?.config_id !== row.config_id) return;
    const fingerprint = result.catalog ? String(result.catalog.fingerprint || "") : "";
    if (more && fingerprint !== mcpCatalogFingerprint) {
      element("mcp-catalog-status").textContent = "分页期间目录已更新，请刷新目录后重新审查。";
      return;
    }
    if (!more) mcpBatchSelection.clear();
    mcpCatalogRows = more ? mcpCatalogRows.concat(result.items) : result.items;
    mcpCatalogCursor = result.nextAfter;
    mcpCatalogFingerprint = fingerprint;
    renderMcpCatalog();
    if (!more) {
      element("mcp-catalog-status").textContent = result.catalog ?
        "目录指纹 " + String(result.catalog.fingerprint || "").slice(0, 16) + "… · 已授权 " +
        result.authorized.length + " 个工具。批量保存前需加载完整目录。" : "";
    }
  } catch (error) {
    if (ticket !== mcpCatalogTicket || api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    element("mcp-catalog-status").textContent = "暂时无法读取工具目录。可以稍后刷新再试。";
  }
}

async function decideMcpTool(toolId, grant) {
  const api = client;
  const row = mcpWorkDetailRow;
  if (!api || mcpWorkBusy || !row || !mcpCatalogFingerprint) return;
  const evidence = element("mcp-evidence").value.trim();
  if (!evidence) {
    element("mcp-catalog-status").textContent = "审查依据必填：写下核对 inputSchema 与描述的依据（1–200 字）。";
    return;
  }
  const target = mcpCatalogRows.find((item) => item.tool_id === toolId);
  if (!target) return;
  mcpWorkBusy = true;
  syncMcpWorkControls();
  try {
    await api.mcpAuthorizeTool(row.config_id, toolId, mcpCatalogFingerprint,
      target.read_only === true, grant, evidence, AbortSignal.timeout(15000));
    if (api !== client) return;
    await loadMcpCatalog();
    if (api !== client) return;
    element("mcp-catalog-status").textContent =
      (grant ? "已授权「" : "已撤销「") + (target.name || "") + "」；决定已记录审查依据。";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    if (error instanceof RequestError && error.status === 409) {
      await loadMcpCatalog();
      element("mcp-catalog-status").textContent =
        "目录指纹已变化（409）：目录已重读，请核对当前工具后重新决定。";
      return;
    }
    if (error instanceof RequestError && error.status === 422) {
      element("mcp-catalog-status").textContent =
        "实例拒绝（422）：工具不在当前目录，或审查依据缺失/超长。";
      return;
    }
    element("mcp-catalog-status").textContent = "暂时无法完成授权决定。可以稍后再试。";
  } finally {
    if (api === client) {
      mcpWorkBusy = false;
      syncMcpWorkControls();
    }
  }
}

function confirmMcpBatch() {
  const api = client;
  const row = mcpWorkDetailRow;
  if (!api || !row || element("mcp-authorization-batch").disabled) return;
  const evidence = element("mcp-evidence").value.trim();
  if (!evidence) {
    element("mcp-catalog-status").textContent = "请先填写审查依据。";
    element("mcp-evidence").focus();
    return;
  }
  const selected = mcpCatalogRows.filter((tool) => mcpBatchSelection.get(tool.tool_id) ?? tool.authorized === true);
  const tools = selected.map((tool) => ({ tool_id: tool.tool_id, read_only: tool.read_only === true }));
  const readOnly = tools.filter((tool) => tool.read_only).length;
  const changes = selected.map((tool) => `${tool.name} · ${tool.read_only ? "只读" : "可写"}`);
  for (const tool of mcpCatalogRows) {
    if (tool.authorized && mcpBatchSelection.get(tool.tool_id) === false) changes.push(`${tool.name} · 撤销`);
  }
  openMcpConfirm("批量保存 MCP 授权",
    `「${row.name}」将授权 ${tools.length} 项工具（只读 ${readOnly} 项，可写 ${tools.length - readOnly} 项）。未勾选的工具会撤销授权。`,
    "保存授权", { kind: "batch", api, configId: row.config_id, fingerprint: mcpCatalogFingerprint,
      ticket: mcpCatalogTicket, tools, evidence }, changes);
}

async function saveMcpBatch(draft) {
  const current = () => draft.api === client && page === "files" && mcpWorkDetailRow?.config_id === draft.configId;
  if (!current() || mcpWorkBusy || draft.ticket !== mcpCatalogTicket) return;
  mcpWorkBusy = true;
  syncMcpWorkControls();
  const status = element("mcp-catalog-status");
  try {
    const receipt = await draft.api.mcpReplaceAuthorization(draft.configId, draft.fingerprint, draft.tools,
      draft.evidence, AbortSignal.timeout(15000));
    if (!current()) return;
    await loadMcpCatalog();
    if (current()) status.textContent = `批量保存已受理。实例回执授权 ${receipt.authorized.length} 项工具。`;
  } catch (error) {
    if (!current()) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    if (error instanceof RequestError && error.status === 409) {
      mcpCatalogFingerprint = "";
      status.textContent = "目录已改变。请刷新并重新审查后再提交。";
    } else {
      mcpCatalogFingerprint = "";
      status.textContent = "尚未确认授权结果。请刷新目录检查服务器记录。";
    }
  } finally {
    if (draft.api === client) {
      mcpWorkBusy = false;
      syncMcpWorkControls();
    }
  }
}

// ---------- MCP 调用记录与健康（W10.3） ----------

function renderMcpHealth(data) {
  const node = element("mcp-health-line");
  if (!data) {
    node.textContent = "";
    return;
  }
  const transports = data.transports;
  const parts = [];
  if (data.pending !== null && data.maxPending !== null) {
    parts.push("在途业务 " + data.pending + "/" + data.maxPending);
  }
  if (transports && Number.isInteger(transports.resident) && Number.isInteger(transports.max_sessions)) {
    parts.push("常驻会话 " + transports.resident + "/" + transports.max_sessions);
    if (recordCheck(transports.oauth) && Number.isInteger(transports.oauth.pending)) {
      parts.push("OAuth 待决 " + transports.oauth.pending);
    }
  }
  if (data.cleanupPending) parts.push("传输清理未完成");
  if (data.closing) parts.push("服务关闭中");
  node.textContent = parts.length ? "健康快照：" + parts.join(" · ") : "健康快照暂不可用。";
}

function recordCheck(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function renderMcpCalls() {
  const holder = element("mcp-calls");
  const row = mcpWorkDetailRow;
  element("mcp-calls-area").hidden = !row;
  if (!row) return;
  if (!row.authority_epoch) {
    // 服务器行尚未创建（从未连接过）：直接渲染引导文案，不发注定 404 的请求。
    holder.replaceChildren(child("p",
      "该服务器还没有连接过；连接一次后，这里会显示调用记录与健康。", "work-detail"));
    element("mcp-calls-more").hidden = true;
    syncMcpWorkControls();
    return;
  }
  if (!mcpCallsRows.length) {
    holder.replaceChildren(child("p", "尚无调用记录。", "work-detail"));
    element("mcp-calls-more").hidden = true;
    syncMcpWorkControls();
    return;
  }
  holder.replaceChildren(...mcpCallsRows.map((call) => {
    const card = child("article", "", "extension-candidate");
    const head = child("div", "", "mcp-tool-head");
    head.append(child("h4", String(call.name || "未知工具"), ""));
    const stateBadge = child("span", MCP_CALL_STATES[call.state] || call.state || "未知状态", "badge");
    stateBadge.dataset.callState = String(call.state || "");
    head.append(stateBadge);
    if (call.writes === true) head.append(child("span", "写操作", "badge"));
    card.append(head);
    const detail = [
      String(call.created_at || "").slice(0, 19).replace("T", " "),
      Number.isInteger(call.text_chars) ? "结果 " + call.text_chars + " 字符" +
        (call.truncated === true ? "（截断）" : "") : "",
      Number.isInteger(call.duration_ms) ? call.duration_ms + " ms" : "",
      call.error_code ? "错误码 " + call.error_code : "",
      call.run_id ? "run " + String(call.run_id).slice(0, 8) : "",
      call.action_id ? "action " + String(call.action_id).slice(0, 8) : "",
    ].filter(Boolean).join(" · ");
    card.append(child("p", detail, "work-detail"));
    return card;
  }));
  element("mcp-calls-more").hidden = mcpCallsCursor === null;
  syncMcpWorkControls();
}

async function loadMcpCalls(more = false) {
  const api = client;
  const row = mcpWorkDetailRow;
  if (!api || !row) return;
  if (!row.authority_epoch) {
    mcpCallsTicket += 1;
    mcpCallsRows = [];
    mcpCallsCursor = null;
    renderMcpCalls();
    return;
  }
  const ticket = ++mcpCallsTicket;
  try {
    const result = await api.mcpCalls(
      row.config_id, more ? mcpCallsCursor : null, AbortSignal.timeout(10000));
    if (ticket !== mcpCallsTicket || api !== client || mcpWorkDetailRow?.config_id !== row.config_id) return;
    mcpCallsRows = more ? mcpCallsRows.concat(result.items) : result.items;
    mcpCallsCursor = result.nextAfter;
    renderMcpCalls();
    if (!more) {
      element("mcp-calls-status").textContent = mcpCallsRows.length ?
        "已读 " + mcpCallsRows.length + " 条调用记录。" : "尚无调用记录。";
    }
  } catch (error) {
    if (ticket !== mcpCallsTicket || api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    element("mcp-calls-status").textContent = "暂时无法读取调用记录。可以稍后刷新再试。";
  }
}

async function loadMcpHealth() {
  const api = client;
  if (!api || !mcpWorkDetailRow) return;
  try {
    const data = await api.mcpHealth(AbortSignal.timeout(10000));
    if (api !== client) return;
    renderMcpHealth(data);
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    renderMcpHealth(null);
    element("mcp-health-line").textContent = "暂时无法读取健康快照。可以稍后再试。";
  }
}

// ---------- MCP OAuth 授权回环（W10.4） ----------

function clearMcpOAuthLinkDom() {
  element("mcp-oauth-link-row").hidden = true;
  element("mcp-oauth-link").textContent = "";
  element("mcp-oauth-link").removeAttribute("href");
}

/** 待授权链接只在其所属服务器详情出现；过期链接按已失效处理。 */
function mcpOAuthLinkFor(row) {
  if (!row) return { entry: null, expired: false };
  const entry = mcpOAuthLinks.get(row.config_id);
  if (!entry) return { entry: null, expired: false };
  const expires = typeof entry.expiresAt === "string" ? Date.parse(entry.expiresAt) : NaN;
  if (Number.isFinite(expires) && expires <= Date.now()) {
    mcpOAuthLinks.delete(row.config_id);
    return { entry: null, expired: true };
  }
  return { entry, expired: false };
}

function renderMcpOAuth() {
  const row = mcpWorkDetailRow;
  element("mcp-oauth-area").hidden = !row;
  if (!row) {
    clearMcpOAuthLinkDom();
    syncMcpWorkControls();
    return;
  }
  const eligible = row.transport === "streamable_http" && row.auth_mode === "oauth";
  const { entry, expired } = eligible ? mcpOAuthLinkFor(row) : { entry: null, expired: false };
  if (entry) {
    element("mcp-oauth-link").textContent = entry.url;
    element("mcp-oauth-link").href = entry.url;
    element("mcp-oauth-link-row").hidden = false;
    element("mcp-oauth-status").textContent =
      "已发起「" + entry.name + "」的授权：在新标签完成提供方登录后，本机回环地址会接住结果；" +
      "授权完成后请重新连接并复查工具（旧授权与目录会失效）。" +
      (entry.expiresAt ? " 授权请求有效期至 " + String(entry.expiresAt).slice(0, 19).replace("T", " ") + "。" : "");
  } else {
    // 当前服务器没有可用链接：可见性、href 与旧结果一起清掉，不留上一台服务器的链接。
    clearMcpOAuthLinkDom();
    element("mcp-oauth-status").textContent = !eligible ?
      "该服务器未配置远程 OAuth；仅 streamable_http + oauth 的服务器支持回环授权。" :
      expired ?
        "上次授权链接已过期，请重新发起。" :
        "发起后在新标签打开提供方授权页；完成或失败都会回到本机回环地址，之后请重新连接并复查工具。";
  }
  syncMcpWorkControls();
}

async function startMcpOAuth() {
  const api = client;
  const row = mcpWorkDetailRow;
  if (!api || mcpWorkBusy || !row ||
      row.transport !== "streamable_http" || row.auth_mode !== "oauth") return;
  const configId = row.config_id;
  const token = ++mcpOAuthToken;
  mcpWorkBusy = true;
  syncMcpWorkControls();
  // 新请求开始：先撤下同一服务器上一次的链接和等待状态，结果只回填仍匹配的选择。
  mcpOAuthLinks.delete(configId);
  clearMcpOAuthLinkDom();
  element("mcp-oauth-status").textContent = "正在发起 OAuth 授权…";
  try {
    const result = await api.mcpOAuthStart(configId, AbortSignal.timeout(30000));
    if (api !== client) return;
    if (token !== mcpOAuthToken || mcpWorkSelected !== configId) return;
    mcpOAuthLinks.set(configId, {
      name: result.server || row.name,
      url: result.authorizationUrl,
      expiresAt: result.expiresAt || "",
    });
    renderMcpOAuth();
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    if (token !== mcpOAuthToken || mcpWorkSelected !== configId) return;
    if (error instanceof RequestError && error.status === 422) {
      element("mcp-oauth-status").textContent =
        "实例拒绝（422）：该服务器未配置远程 OAuth、端点无效或回环地址不符。";
      return;
    }
    if (error instanceof RequestError && error.status === 502) {
      element("mcp-oauth-status").textContent =
        "提供方元数据发现或客户端注册失败（502）：核对端点后稍后再试。";
      return;
    }
    if (error instanceof RequestError && error.status === 503) {
      element("mcp-oauth-status").textContent =
        "授权请求过多（503）：每个服务器同时只保留一个待授权请求，稍后再试。";
      return;
    }
    element("mcp-oauth-status").textContent = "暂时无法发起 OAuth 授权。可以稍后再试。";
  } finally {
    if (api === client) {
      mcpWorkBusy = false;
      syncMcpWorkControls();
    }
  }
}

// ---------- 实例对象：列表、详情、固定与下载（W11.1） ----------

const OBJECT_SIZES = [
  [1073741824, " GiB"], [1048576, " MiB"], [1024, " KiB"],
];

function objectSize(bytes) {
  if (!Number.isInteger(bytes) || bytes < 0) return "未知大小";
  for (const [unit, label] of OBJECT_SIZES) {
    if (bytes >= unit) return (Math.round(bytes / unit * 10) / 10) + label;
  }
  return bytes + " B";
}

function syncObjectsControls() {
  element("objects-refresh").disabled = objectsBusy;
  const row = objectsDetailRow;
  element("objects-download").disabled = objectsBusy || !row;
  element("objects-pin").disabled = objectsBusy || !row;
  element("objects-pin").textContent = row && row.pinned ? "取消固定" : "固定";
  // 图片对象才能走视觉登记（prepare 合同只接受图像）；按钮随详情显隐。
  const isImage = Boolean(row) && String(row.media_type || "").startsWith("image/");
  element("objects-attach").hidden = !isImage;
  element("objects-attach").disabled = objectsBusy || !isImage;
}

function renderObjects() {
  const holder = element("objects-list");
  if (!objectsRows.length) {
    holder.replaceChildren(child("p", "还没有实例对象。在「资料」区块导入文件，或经接口上传后，这里会显示。", "work-detail"));
    element("objects-more").hidden = true;
    syncObjectsControls();
    return;
  }
  holder.replaceChildren(...objectsRows.map((row) => {
    const card = child("article", "", "extension-candidate");
    const head = child("div", "", "mcp-tool-head");
    head.append(child("h4", String(row.media_type || "未知类型"), ""));
    const badge = child("span", row.pinned ? "已固定" : "未固定", "badge");
    badge.dataset.pinned = row.pinned ? "1" : "0";
    head.append(badge);
    card.append(head);
    card.append(child("p", [
      objectSize(row.bytes),
      "修订 " + row.revision,
      String(row.created_at || "").slice(0, 19).replace("T", " "),
      row.sha256 ? "sha256 " + String(row.sha256).slice(0, 12) + "…" : "",
      row.id === objectsSelected ? "（已选中）" : "",
    ].filter(Boolean).join(" · "), "work-detail"));
    const actions = child("div", "", "semantic-actions");
    const open = child("button", row.id === objectsSelected ? "刷新详情" : "查看详情", "quiet-button");
    open.type = "button";
    open.dataset.open = String(row.id || "");
    actions.append(open);
    card.append(actions);
    return card;
  }));
  element("objects-more").hidden = objectsCursor === null;
  syncObjectsControls();
}

function renderObjectsDetail() {
  const row = objectsDetailRow;
  element("objects-detail-area").hidden = !row;
  const node = element("objects-detail");
  if (!row || objectsSelected === "") {
    node.textContent = "";
    syncObjectsControls();
    return;
  }
  node.textContent = [
    "对象 " + row.id,
    String(row.media_type || "") + " · " + objectSize(row.bytes) +
      " · " + (row.pinned ? "已固定" : "未固定") + " · 修订 " + row.revision,
    row.references !== undefined ? "引用 " + row.references + " 处" : "",
    row.created_at ? "上传于 " + String(row.created_at).slice(0, 19).replace("T", " ") : "",
    row.expires_at ? "未固定过期时间 " + String(row.expires_at).slice(0, 19).replace("T", " ") : "",
    row.sha256 ? "sha256 " + row.sha256 : "",
  ].filter(Boolean).join("\n");
  syncObjectsControls();
}

async function loadObjects(more = false) {
  const api = client;
  if (!api || page !== "files") return;
  const ticket = ++objectsTicket;
  if (more && objectsCursor === null) return;
  objectsBusy = more ? objectsBusy : true;
  if (!more) syncObjectsControls();
  try {
    const result = await api.objectsPage(more ? objectsCursor : null, AbortSignal.timeout(10000));
    if (ticket !== objectsTicket || api !== client) return;
    objectsRows = more ? objectsRows.concat(result.items) : result.items;
    objectsCursor = result.nextAfter;
    if (objectsSelected && !objectsRows.some((row) => row.id === objectsSelected)) {
      objectsSelected = "";
      objectsDetailRow = null;
      renderObjectsDetail();
    }
    renderObjects();
    if (!more) {
      element("objects-status").textContent = objectsRows.length ?
        "已读 " + objectsRows.length + " 个对象。" : "";
    }
  } catch (error) {
    if (ticket !== objectsTicket || api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    element("objects-status").textContent = "暂时无法读取对象列表。可以稍后刷新再试。";
  } finally {
    if (api === client) {
      objectsBusy = false;
      syncObjectsControls();
    }
  }
}

async function openObjectDetail(objectId) {
  const api = client;
  if (!api) return;
  const ticket = ++objectsTicket;
  objectsBusy = true;
  syncObjectsControls();
  try {
    const fresh = await api.objectDescribe(objectId, AbortSignal.timeout(10000));
    if (ticket !== objectsTicket || api !== client) return;
    objectsSelected = objectId;
    objectsDetailRow = fresh;
    renderObjects();
    renderObjectsDetail();
    element("objects-status").textContent =
      "已读取对象详情；固定绑定这份快照的修订，下载按当前内容返回。";
  } catch (error) {
    if (ticket !== objectsTicket || api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    objectsSelected = "";
    objectsDetailRow = null;
    renderObjectsDetail();
    element("objects-status").textContent =
      error instanceof RequestError && error.status === 404 ?
        "对象不存在（404）：可能已被回收或属于其他作用域。列表已刷新。" :
        "暂时无法读取这个对象的详情。可以稍后再试。";
    if (error instanceof RequestError && error.status === 404) void loadObjects();
  } finally {
    if (api === client) {
      objectsBusy = false;
      syncObjectsControls();
    }
  }
}

async function pinSelectedObject() {
  const api = client;
  const row = objectsDetailRow;
  if (!api || objectsBusy || !row) return;
  const target = !row.pinned;
  objectsBusy = true;
  syncObjectsControls();
  try {
    let fresh;
    try {
      fresh = await api.objectPin(row.id, target, row.revision, AbortSignal.timeout(10000));
    } catch (error) {
      if (error instanceof RequestError && error.status === 409) {
        // 修订不符：重读详情快照，以最新修订重试一次；再冲突则如实提示。
        const latest = await api.objectDescribe(row.id, AbortSignal.timeout(10000));
        if (api !== client) return;
        fresh = await api.objectPin(row.id, target, latest.revision, AbortSignal.timeout(10000));
      } else {
        throw error;
      }
    }
    if (api !== client) return;
    objectsDetailRow = fresh;
    objectsRows = objectsRows.map((item) => (item.id === fresh.id ?
      { ...item, pinned: fresh.pinned, revision: fresh.revision } : item));
    renderObjects();
    renderObjectsDetail();
    element("objects-status").textContent =
      (target ? "已固定" : "已取消固定") + "；未固定且过期的对象由实例回收。";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    if (error instanceof RequestError && error.status === 409) {
      element("objects-status").textContent =
        "对象仍在变化（409）：请刷新详情核对当前修订后再试。";
      return;
    }
    element("objects-status").textContent = "暂时无法完成固定决定。可以稍后再试。";
  } finally {
    if (api === client) {
      objectsBusy = false;
      syncObjectsControls();
    }
  }
}

async function downloadSelectedObject() {
  const api = client;
  const row = objectsDetailRow;
  if (!api || objectsBusy || !row) return;
  objectsBusy = true;
  syncObjectsControls();
  try {
    const blob = await api.objectBlob(row.id, AbortSignal.timeout(60000));
    if (api !== client) return;
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "object-" + String(row.id).slice(0, 8) + ".bin";
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
    element("objects-status").textContent =
      "已按当前内容下载（" + objectSize(row.bytes) + "）；下载不经过修订快照。";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    element("objects-status").textContent = "暂时无法下载这个对象。可以稍后再试。";
  } finally {
    if (api === client) {
      objectsBusy = false;
      syncObjectsControls();
    }
  }
}

async function searchMemories(event) {
  event?.preventDefault();
  const api = client;
  const query = element("memory-search").value.trim();
  if (!api || page !== "files") return;
  if (!query) {
    clearMemorySearch(true);
    return;
  }
  const token = ++memorySearchToken;
  const status = element("memory-search-status");
  element("memory-search-clear").hidden = false;
  status.textContent = "正在搜索…";
  try {
    const result = await api.searchMemories(query, AbortSignal.timeout(10000));
    if (token !== memorySearchToken || api !== client) return;
    renderMemoryRows(result.items);
    element("memory-empty").hidden = true;
    element("memory-status").textContent = "";
    const shown = query.length > 40 ? query.slice(0, 40) + "…" : query;
    const mode = result.mode === "hybrid" ? "混合召回" :
      result.mode === "full_text" ? "全文检索" : "";
    const degraded = result.degradedReason ? " · " + result.degradedReason : "";
    const limited = result.vectorCandidatesLimited ? " · 向量候选超过单次上限" : "";
    status.textContent = result.items.length ?
      "“" + shown + "” 找到 " + result.items.length + " 条" + (mode ? "（" + mode + degraded + "）" : "") + limited :
      "没有找到与“" + shown + "” 匹配的记忆。";
  } catch (error) {
    if (token !== memorySearchToken) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    status.textContent = "暂时无法搜索记忆。可以再试一次。";
  }
}

function clearMemorySearch(reload = false) {
  memorySearchToken += 1;
  element("memory-search").value = "";
  element("memory-search-clear").hidden = true;
  element("memory-search-status").textContent = "";
  if (reload && client && page === "files") void loadMemory();
}

function updateMemoryControls() {
  for (const id of ["memory-add", "memory-add-submit", "memory-add-cancel", "close-memory-add",
    "memory-delete-confirm", "memory-delete-cancel", "close-memory-delete"]) {
    element(id).disabled = memoryBusy;
  }
  element("memory-draft").readOnly = memoryBusy;
}

function openMemoryAdd() {
  if (!client || memoryBusy) return;
  element("memory-add-status").textContent = "";
  element("memory-draft").value = "";
  updateMemoryControls();
  element("memory-add-dialog").showModal();
  element("memory-draft").focus();
}

function closeMemoryAdd() {
  if (memoryBusy) return;
  if (element("memory-add-dialog").open) element("memory-add-dialog").close();
}

async function submitMemory() {
  const api = client;
  if (!api || memoryBusy) return;
  const text = element("memory-draft").value.trim();
  const status = element("memory-add-status");
  if (!text) {
    status.textContent = "先写一句要记住的内容。";
    element("memory-draft").focus();
    return;
  }
  memoryBusy = true;
  updateMemoryControls();
  status.textContent = "正在记住…";
  try {
    await api.remember(text, AbortSignal.timeout(12000));
    if (api !== client) return;
    element("memory-draft").value = "";
    element("memory-add-dialog").close();
    clearMemorySearch();
    if (await loadMemory()) element("memory-status").textContent = "已记住一条。";
    element("memory-add").focus();
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      element("memory-add-dialog").close();
      expireConnection();
      return;
    }
    if (error instanceof RequestError && (error.status === 409 || error.status === 422)) {
      status.textContent = "这条内容没有被接受。可以修改后再试。";
    } else {
      status.textContent = "暂时没有记住。内容还在，可以再试一次。";
    }
  } finally {
    memoryBusy = false;
    updateMemoryControls();
  }
}

function openMemoryForget(row) {
  if (!client || memoryBusy || !Number.isInteger(row.revision)) return;
  memoryForget = row;
  element("memory-delete-content").textContent = row.content;
  element("memory-delete-status").textContent = "";
  updateMemoryControls();
  element("memory-delete-dialog").showModal();
  element("memory-delete-cancel").focus();
}

function closeMemoryForget() {
  if (memoryBusy) return;
  memoryForget = null;
  if (element("memory-delete-dialog").open) element("memory-delete-dialog").close();
}

async function confirmMemoryForget() {
  const api = client;
  const target = memoryForget;
  if (!api || !target || memoryBusy) return;
  const status = element("memory-delete-status");
  memoryBusy = true;
  updateMemoryControls();
  status.textContent = "正在忘记…";
  try {
    await api.forgetMemory(target.id, target.revision, AbortSignal.timeout(12000));
    if (api !== client) return;
    memoryForget = null;
    element("memory-delete-dialog").close();
    clearMemorySearch();
    if (await loadMemory()) element("memory-status").textContent = "已忘记这条。";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      element("memory-delete-dialog").close();
      expireConnection();
      return;
    }
    if (error instanceof RequestError && (error.status === 409 || error.status === 404)) {
      memoryForget = null;
      element("memory-delete-dialog").close();
      clearMemorySearch();
      if (await loadMemory()) {
        element("memory-status").textContent = "记忆已经变化，已重新读取。";
      }
      return;
    }
    status.textContent = "暂时无法忘记。可以关闭后再试。";
  } finally {
    memoryBusy = false;
    updateMemoryControls();
  }
}

const memorySourceKinds = [
  ["messageId", "消息"],
  ["actionId", "动作"],
  ["objectId", "对象"],
  ["documentRevisionId", "资料修订"],
  ["manualAuditId", "人工登记"],
];

/** 打开一条事实的来源与修订：修订历史按服务端游标分页；遗忘后正文与来源如实显示为已清除。 */
async function openMemorySource(row) {
  const api = client;
  if (!api || !Number.isInteger(row.revision)) return;
  const token = ++memorySourceToken;
  memorySource = row;
  memorySourceRows = [];
  memorySourceCursor = null;
  element("memory-source-title").textContent = "来源与修订";
  element("memory-source-meta").textContent = "正在读取…";
  element("memory-source-note").hidden = true;
  element("memory-source-note").textContent = "";
  element("memory-source-history").replaceChildren();
  element("memory-source-more").hidden = true;
  element("memory-source-status").textContent = "";
  element("memory-source-dialog").showModal();
  element("memory-source-title").focus();
  try {
    const page = await api.memoryRevisionsPage(row.id, null, AbortSignal.timeout(10000));
    if (token !== memorySourceToken) return;
    memorySourceRows = page.items;
    memorySourceCursor = page.nextAfter;
    renderMemorySourceHistory();
    updateMemorySourceMore();
    element("memory-source-meta").textContent = "已载入 " + memorySourceRows.length + " 条修订记录。";
    if (memorySourceCursor) {
      element("memory-source-note").hidden = false;
      element("memory-source-note").textContent = "已显示较早的修订，后续修订可继续加载。";
    }
  } catch (error) {
    if (token !== memorySourceToken) return;
    if (error instanceof RequestError && error.status === 401) {
      element("memory-source-dialog").close();
      expireConnection();
      return;
    }
    element("memory-source-meta").textContent = "";
    element("memory-source-status").textContent = "暂时无法读取来源与修订。可以关闭后再试。";
  }
}

/** 只用打开时选中的那条事实；换对象、断连或重连后状态整体重建。 */
function clearMemorySourceState() {
  memorySourceToken += 1;
  memorySource = null;
  memorySourceRows = [];
  memorySourceCursor = null;
  element("memory-source-note").hidden = true;
  element("memory-source-note").textContent = "";
  element("memory-source-history").replaceChildren();
  element("memory-source-more").hidden = true;
  if (element("memory-source-dialog").open) element("memory-source-dialog").close();
}

function renderMemorySourceHistory() {
  const list = element("memory-source-history");
  list.replaceChildren(...[...memorySourceRows].sort((left, right) => right.revision - left.revision)
    .map((row) => {
      const item = child("li", "", "memory-source-item");
      const erased = row.erased || !row.content;
      item.append(child("p", "修订 " + row.revision + (erased ? " · 正文已清除" : ""), "memory-meta"));
      if (!erased) item.append(child("p", row.content, "memory-content"));
      if (erased) {
        item.append(child("p", "遗忘时正文与来源已一并清除，不再显示原文。", "memory-meta"));
        return item;
      }
      if (!row.sources.length) {
        item.append(child("p", "这一修订没有保留来源记录。", "memory-meta"));
        return item;
      }
      for (const entry of row.sources) {
        const kind = memorySourceKinds.find(([key]) => entry[key]);
        if (!kind) continue;
        const label = "来源 · " + kind[1] + " " + entry[kind[0]].slice(0, 8);
        const quote = entry.quote
          ? (entry.quote.length > 80 ? entry.quote.slice(0, 80) + "…" : entry.quote)
          : "";
        item.append(child("p", label + (quote ? "：" + quote : ""), "memory-quote"));
      }
      return item;
    }));
}

function updateMemorySourceMore() {
  const more = element("memory-source-more");
  more.hidden = !memorySourceCursor;
  more.disabled = false;
}

async function loadMoreMemorySource() {
  const api = client;
  const target = memorySource;
  if (!api || !target || !memorySourceCursor) return;
  const token = memorySourceToken;
  element("memory-source-more").disabled = true;
  try {
    const page = await api.memoryRevisionsPage(target.id, memorySourceCursor, AbortSignal.timeout(10000));
    if (token !== memorySourceToken) return;
    memorySourceRows = memorySourceRows.concat(page.items);
    memorySourceCursor = page.nextAfter;
    renderMemorySourceHistory();
    element("memory-source-meta").textContent = "已载入 " + memorySourceRows.length + " 条修订记录。";
    if (!memorySourceCursor) element("memory-source-note").hidden = true;
  } catch (error) {
    if (token !== memorySourceToken) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    element("memory-source-status").textContent = "暂时无法读取后续修订。可以稍后再试。";
  } finally {
    updateMemorySourceMore();
  }
}

/** 重读始终回到第一页并替换现有列表；已删除（404）时如实提示，不保留旧内容。 */
async function reloadMemorySource() {
  const api = client;
  const target = memorySource;
  if (!api || !target) return;
  const token = ++memorySourceToken;
  element("memory-source-status").textContent = "正在重读…";
  try {
    const page = await api.memoryRevisionsPage(target.id, null, AbortSignal.timeout(10000));
    if (token !== memorySourceToken) return;
    memorySourceRows = page.items;
    memorySourceCursor = page.nextAfter;
    renderMemorySourceHistory();
    updateMemorySourceMore();
    element("memory-source-meta").textContent = "已载入 " + memorySourceRows.length + " 条修订记录。";
    element("memory-source-status").textContent = "";
    element("memory-source-note").hidden = !memorySourceCursor;
    if (memorySourceCursor) {
      element("memory-source-note").textContent = "已显示较早的修订，后续修订可继续加载。";
    }
  } catch (error) {
    if (token !== memorySourceToken) return;
    if (error instanceof RequestError && error.status === 401) {
      element("memory-source-dialog").close();
      expireConnection();
      return;
    }
    if (error instanceof RequestError && error.status === 404) {
      memorySourceRows = [];
      memorySourceCursor = null;
      renderMemorySourceHistory();
      updateMemorySourceMore();
      element("memory-source-note").hidden = true;
      element("memory-source-meta").textContent = "";
      element("memory-source-status").textContent = "这条记忆已不存在，或已被忘记。";
      return;
    }
    element("memory-source-status").textContent = "暂时无法重读来源与修订。可以稍后再试。";
  }
}

/** 资料列表按服务端游标分页载入；more=true 时在现有列表后追加一页。 */
async function loadDocuments(more = false) {
  const api = client;
  if (!api || page !== "files") return false;
  const status = element("documents-status");
  const list = element("document-list");
  if (!more) {
    documentCursor = null;
    documentTotal = 0;
    status.textContent = "正在读取资料…";
  }
  element("document-empty").hidden = true;
  try {
    const pageSize = await api.documentsPage(documentCursor, AbortSignal.timeout(10000));
    if (api !== client || page !== "files") return false;
    if (more) for (const row of pageSize.items) list.append(documentRecord(row));
    else list.replaceChildren(...pageSize.items.map(documentRecord));
    documentTotal += pageSize.items.length;
    documentCursor = pageSize.nextAfter;
    const capped = Boolean(documentCursor) && documentTotal >= DOCUMENT_LOAD_CAP;
    element("document-more").hidden = !documentCursor || capped;
    element("document-more").disabled = false;
    element("document-empty").hidden = documentTotal > 0;
    status.textContent = documentCursor ?
      (capped ?
        "已载入 " + documentTotal + " 份资料；达到单次载入上限，其余请用搜索查找。" :
        "已载入 " + documentTotal + " 份资料，还有更多未显示。") :
      "已载入全部 " + documentTotal + " 份资料。";
    return true;
  } catch (error) {
    if (api !== client) return false;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return false;
    }
    status.textContent = "暂时无法读取来源资料。可以重新打开这个页面再试。";
    return false;
  }
}

function documentRecord(row) {
  const item = child("li", "");
  const body = child("div", "");
  body.append(child("strong", row.title, "document-title"));
  const meta = ["第 " + (row.revision ?? 1) + " 版", formatDate(row.at, timeFormat)].filter(Boolean).join(" · ");
  body.append(child("p", meta, "memory-meta"));
  const actions = child("div", "", "document-actions");
  const open = child("button", "打开", "work-action");
  open.type = "button";
  open.addEventListener("click", () => void openDocumentRead(row));
  const remove = child("button", "删除", "work-action");
  remove.type = "button";
  remove.addEventListener("click", () => openDocumentForget(row));
  actions.append(open, remove);
  item.append(body, actions);
  return item;
}

function updateDocumentControls() {
  for (const id of ["document-import", "document-import-file", "document-save", "document-cancel", "close-document",
    "document-delete-confirm", "document-delete-cancel", "close-document-delete",
    "document-read-edit", "document-rebuild-index", "document-more", "document-history-more"]) {
    element(id).disabled = documentBusy;
  }
  element("document-name").readOnly = documentBusy;
  element("document-content").readOnly = documentBusy;
}

function openDocumentForm(doc = null) {
  if (!client || documentBusy) return;
  documentEdit = doc;
  element("document-dialog-title").textContent = doc ? "编辑资料" : "新建资料";
  element("document-dialog-copy").textContent = doc ?
    "保存会生成新版本；已有引用与记忆保持原样。" :
    "资料会作为来源保存，之后的检索与引用可以使用它。";
  element("document-name").value = doc?.title || "";
  element("document-content").value = doc?.content || "";
  element("document-form-status").textContent = "";
  updateDocumentControls();
  element("document-dialog").showModal();
  element("document-name").focus();
}

function closeDocumentForm() {
  if (documentBusy) return;
  if (element("document-dialog").open) element("document-dialog").close();
}

async function submitDocument() {
  const api = client;
  if (!api || documentBusy) return;
  const title = element("document-name").value.trim();
  const content = element("document-content").value.trim();
  const status = element("document-form-status");
  if (!title || !content) {
    status.textContent = "标题和正文都要有。";
    element(!title ? "document-name" : "document-content").focus();
    return;
  }
  const target = documentEdit;
  documentBusy = true;
  updateDocumentControls();
  status.textContent = "正在保存…";
  try {
    await api.saveDocument(
      { id: target?.id, title, content, revision: target?.revision ?? 0 },
      AbortSignal.timeout(15000),
    );
    if (api !== client) return;
    element("document-dialog").close();
    clearDocumentSearch();
    if (await loadDocuments()) {
      element("documents-status").textContent = target ? "资料已更新。" : "资料已保存。";
    }
    element("document-add").focus();
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      element("document-dialog").close();
      expireConnection();
      return;
    }
    if (error instanceof RequestError && error.status === 409) {
      element("document-dialog").close();
      clearDocumentSearch();
      if (await loadDocuments()) element("documents-status").textContent = "资料已经变化，已重新读取。";
      return;
    }
    if (error instanceof RequestError && error.status === 422) {
      status.textContent = "标题或正文不符合要求。可以修改后再试。";
    } else {
      status.textContent = "暂时没有保存。内容还在，可以再试一次。";
    }
  } finally {
    documentBusy = false;
    updateDocumentControls();
  }
}

function renderDocumentHistory(rows, latestRevision) {
  const wrap = element("document-history-wrap");
  const list = element("document-history");
  wrap.hidden = rows.length === 0;
  list.replaceChildren(...[...rows].sort((left, right) => right.revision - left.revision).map((row) => {
    const item = child("li", "");
    const date = formatDate(row.at, timeFormat);
    item.append(child("span", "第 " + row.revision + " 版" + (date ? " · " + date : "")));
    if (row.revision === latestRevision) {
      item.append(child("span", "当前", "state-pill"));
    } else {
      const view = child("button", "查看第 " + row.revision + " 版", "work-action");
      view.type = "button";
      view.addEventListener("click", () => void showDocumentVersion(row));
      item.append(view);
    }
    return item;
  }));
}

function renderDocumentIndex() {
  const status = element("document-index-status");
  const vector = element("document-index-vector");
  const rebuild = element("document-rebuild-index");
  const latest = documentReadLatest;
  if (!documentIndexData) {
    status.textContent = "索引状态未读取。";
    vector.textContent = "";
    rebuild.hidden = true;
    return;
  }
  const full = documentIndexData.fullText;
  status.textContent = !full ? "全文索引尚未建立" :
    full.state === "ready" ?
      "全文索引已就绪" + (full.version ? " · " + full.version : "") :
      "全文索引状态：" + (full.state || "未知");
  const lines = [];
  if (documentIndexData.vectorAvailable) {
    lines.push(documentIndexData.vectorState === "configured_unverified" ?
      "本地向量模型已配置，首次重建语义索引时核验并加载；保存不会自动计算。" :
      "本地向量组件可用；保存不会自动计算语义索引。");
  } else {
    lines.push("语义索引暂不可用" + (documentIndexData.vectorReason ?
      "（" + documentIndexData.vectorReason + "）" : "") + "，搜索使用全文检索。");
  }
  for (const build of documentIndexData.builds || []) {
    if (build.kind === "full_text" && build.state === "ready" && !build.errorCode) continue;
    lines.push("索引任务 " + build.kind + " · " + (build.state || "未知") +
      (build.errorCode ? " · " + build.errorCode : ""));
  }
  if (documentIndexData.erasureJob && documentIndexData.erasureJob.state &&
    documentIndexData.erasureJob.state !== "done") {
    lines.push("来源清理请求 " + documentIndexData.erasureJob.state + "；完成前派生内容仍在清理。");
  }
  vector.textContent = lines.join("\n");
  vector.title = documentIndexData.vectorReason || "";
  rebuild.hidden = !latest || documentReading?.revision !== latest.revision;
  rebuild.disabled = documentBusy;
}

async function rebuildDocumentIndex() {
  const api = client;
  const latest = documentReadLatest;
  if (!api || !latest || documentBusy) return;
  const status = element("document-index-status");
  documentBusy = true;
  updateDocumentControls();
  status.textContent = "正在重建全文索引…";
  try {
    await api.rebuildDocumentIndex(latest.id, AbortSignal.timeout(15000));
    if (api !== client) return;
    documentIndexData = await api.documentIndexes(latest.id, AbortSignal.timeout(10000))
      .catch(() => documentIndexData);
    renderDocumentIndex();
    status.textContent = "全文索引已重建。";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    status.textContent = "暂时无法重建索引。可以稍后再试。";
  } finally {
    documentBusy = false;
    updateDocumentControls();
  }
}

function downloadDocument() {  const doc = documentReading;
  if (!doc || typeof doc.content !== "string") return;
  const base = String(doc.title || "资料").replace(/[\\/:*?"<>|]+/g, "-").slice(0, 80) || "资料";
  const blob = new Blob([doc.content], { type: "text/plain;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = /\.(txt|md|markdown)$/i.test(base) ? base : base + ".txt";
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  element("document-read-status").textContent = "已开始下载「" + (doc.title || "资料") + "」。";
}

async function compareDocument() {
  const api = client;
  const doc = documentReading;
  const latest = documentReadLatest;
  if (!api || !doc || !latest || doc.revision === latest.revision) return;
  const status = element("document-compare-status");
  element("document-compare-old-title").textContent = "第 " + (doc.revision ?? 1) + " 版";
  element("document-compare-old").textContent = doc.content;
  element("document-compare-new-title").textContent = "第 " + latest.revision + " 版（最新）";
  element("document-compare-new").textContent = "";
  status.textContent = "正在读取最新版…";
  element("document-compare-dialog").showModal();
  element("document-compare-done").focus();
  try {
    const latestDoc = await api.document(latest.id, AbortSignal.timeout(10000));
    if (api !== client) return;
    element("document-compare-new").textContent = latestDoc.content;
    status.textContent = "";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      element("document-compare-dialog").close();
      expireConnection();
      return;
    }
    status.textContent = "暂时无法读取最新版。可以关闭后再试。";
  }
}

function closeDocumentCompare() {
  if (element("document-compare-dialog").open) element("document-compare-dialog").close();
}

function renderDocumentRead(doc) {
  const latest = documentReadLatest;
  const isLatest = !latest || doc.revision === latest.revision;
  element("document-read-title").textContent = doc.title;
  element("document-read-meta").textContent = "第 " + (doc.revision ?? 1) + " 版" +
    (formatDate(doc.at, timeFormat) ? " · " + formatDate(doc.at, timeFormat) : "");
  element("document-read-content").textContent = doc.content;
  element("document-read-note").hidden = isLatest;
  element("document-read-note").textContent = isLatest ? "" : "正在查看第 " + doc.revision + " 版，只读。";
  element("document-read-edit").hidden = !isLatest;
  element("document-read-compare").hidden = isLatest;
  element("document-read-latest").hidden = isLatest;
  element("document-read-edit").disabled = documentBusy;
  element("document-read-compare").disabled = documentBusy;
  renderDocumentHistory(documentHistoryRows, latest?.revision ?? doc.revision);
  updateDocumentHistoryMore();
  renderDocumentIndex();
}

async function showDocumentVersion(row) {
  const api = client;
  const latest = documentReadLatest;
  if (!api || !latest) return;
  const token = documentReadToken;
  element("document-read-status").textContent = "正在读取第 " + row.revision + " 版…";
  try {
    const doc = await api.document(latest.id, AbortSignal.timeout(10000), row.revisionId);
    if (token !== documentReadToken) return;
    documentReading = doc;
    renderDocumentRead(doc);
    element("document-read-status").textContent = "";
  } catch (error) {
    if (token !== documentReadToken) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    element("document-read-status").textContent = "暂时无法读取这个版本。";
  }
}

async function openDocumentRead(row) {
  if (!client || documentBusy) return;
  documentReading = row;
  documentReadLatest = null;
  documentHistoryRows = [];
  documentHistoryCursor = null;
  documentIndexData = null;
  const token = ++documentReadToken;
  element("document-read-title").textContent = row.title;
  element("document-read-meta").textContent = "正在读取…";
  element("document-read-content").textContent = "";
  element("document-read-note").hidden = true;
  element("document-read-note").textContent = "";
  element("document-history-wrap").hidden = true;
  element("document-history-more").hidden = true;
  element("document-index-status").textContent = "正在读取索引…";
  element("document-index-vector").textContent = "";
  element("document-rebuild-index").hidden = true;
  element("document-read-status").textContent = "";
  element("document-read-edit").hidden = false;
  element("document-read-edit").disabled = true;
  element("document-read-latest").hidden = true;
  element("document-read-dialog").showModal();
  try {
    const [doc, history, indexes] = await Promise.all([
      client.document(row.id, AbortSignal.timeout(10000)),
      client.documentHistoryPage(row.id, null, AbortSignal.timeout(10000)).catch(() => null),
      client.documentIndexes(row.id, AbortSignal.timeout(10000)).catch(() => null),
    ]);
    if (token !== documentReadToken) return;
    documentReadLatest = doc;
    documentReading = doc;
    documentHistoryRows = history ? history.items : [];
    documentHistoryCursor = history ? history.nextAfter : null;
    documentIndexData = indexes;
    renderDocumentRead(doc);
  } catch (error) {
    if (token !== documentReadToken) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    element("document-read-meta").textContent = "";
    element("document-read-status").textContent = "暂时无法读取这份资料。可以关闭后再试。";
    element("document-index-status").textContent = "索引状态未读取。";
  }
}

function closeDocumentRead() {
  documentReadToken += 1;
  documentReading = null;
  documentReadLatest = null;
  documentHistoryRows = [];
  documentHistoryCursor = null;
  documentIndexData = null;
  element("document-read-note").hidden = true;
  element("document-history-wrap").hidden = true;
  element("document-history-more").hidden = true;
  element("document-rebuild-index").hidden = true;
  if (element("document-read-dialog").open) element("document-read-dialog").close();
}

/** 修订历史有下一页时显示「加载更早修订」。 */
function updateDocumentHistoryMore() {
  const more = element("document-history-more");
  more.hidden = !documentHistoryCursor;
  more.disabled = false;
}

async function loadMoreDocumentHistory() {
  const api = client;
  const latest = documentReadLatest;
  if (!api || !latest || !documentHistoryCursor || documentBusy) return;
  const token = documentReadToken;
  element("document-history-more").disabled = true;
  try {
    const page = await api.documentHistoryPage(latest.id, documentHistoryCursor, AbortSignal.timeout(10000));
    if (token !== documentReadToken) return;
    documentHistoryRows = documentHistoryRows.concat(page.items);
    documentHistoryCursor = page.nextAfter;
    renderDocumentHistory(documentHistoryRows, latest.revision);
    updateDocumentHistoryMore();
    element("document-read-status").textContent = "已载入 " + documentHistoryRows.length + " 条修订记录。";
  } catch (error) {
    if (token !== documentReadToken) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    element("document-read-status").textContent = "暂时无法读取更早修订。可以稍后再试。";
  } finally {
    if (token === documentReadToken) updateDocumentHistoryMore();
  }
}

function openDocumentForget(row) {
  if (!client || documentBusy) return;
  documentForget = row;
  element("document-delete-name").textContent = row.title;
  element("document-delete-status").textContent = "";
  updateDocumentControls();
  element("document-delete-dialog").showModal();
  element("document-delete-cancel").focus();
}

function closeDocumentForget() {
  if (documentBusy) return;
  documentForget = null;
  if (element("document-delete-dialog").open) element("document-delete-dialog").close();
}

async function confirmDocumentForget() {
  const api = client;
  const target = documentForget;
  if (!api || !target || documentBusy) return;
  const status = element("document-delete-status");
  documentBusy = true;
  updateDocumentControls();
  status.textContent = "正在删除…";
  try {
    await api.forgetDocument(target.id, target.revision, AbortSignal.timeout(12000));
    if (api !== client) return;
    documentForget = null;
    element("document-delete-dialog").close();
    clearDocumentSearch();
    if (await loadDocuments()) element("documents-status").textContent = "已删除这份资料。";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      element("document-delete-dialog").close();
      expireConnection();
      return;
    }
    if (error instanceof RequestError && (error.status === 409 || error.status === 404)) {
      documentForget = null;
      element("document-delete-dialog").close();
      clearDocumentSearch();
      if (await loadDocuments()) element("documents-status").textContent = "资料已经变化，已重新读取。";
      return;
    }
    status.textContent = "暂时无法删除。可以关闭后再试。";
  } finally {
    documentBusy = false;
    updateDocumentControls();
  }
}

async function importDocumentFile(event) {
  const api = client;
  const file = event.target.files?.[0];
  event.target.value = "";
  if (!api || !file) return;
  const status = element("documents-status");
  if (file.size > 200_000) {
    status.textContent = "文件超过 200 KB，暂时只能导入更小的文本。";
    return;
  }
  const extension = (file.name.split(".").pop() || "").toLowerCase();
  const media = file.type || (extension === "md" || extension === "markdown" ? "text/markdown" : "text/plain");
  const textExtensions = ["txt", "md", "markdown", "json", "csv", "log", "yaml", "yml", "py", "js", "html", "css"];
  if (!(media.startsWith("text/") || textExtensions.includes(extension))) {
    status.textContent = "只支持文本文件。";
    return;
  }
  documentBusy = true;
  updateDocumentControls();
  status.textContent = "正在导入…";
  try {
    const content = await file.text();
    if (!content.trim()) {
      status.textContent = "这个文件是空的。";
      return;
    }
    const title = file.name.replace(/\.[^.]+$/, "").trim().slice(0, 200) || "导入资料";
    const objectId = await api.uploadObject(content, media, AbortSignal.timeout(15000));
    await api.importDocument(title, objectId, AbortSignal.timeout(15000));
    if (api !== client) return;
    clearDocumentSearch();
    if (await loadDocuments()) status.textContent = "已导入「" + title + "」。";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    if (error instanceof RequestError && error.status === 413) {
      status.textContent = "文件太大，实例没有接受。";
    } else if (error instanceof RequestError && (error.status === 409 || error.status === 422)) {
      status.textContent = "实例没有接受这个文件。可以换一个文本文件再试。";
    } else {
      status.textContent = "暂时无法导入。可以再试一次。";
    }
  } finally {
    documentBusy = false;
    updateDocumentControls();
  }
}

function documentResult(row) {
  const item = child("li", "");
  const body = child("div", "");
  body.append(child("strong", row.title, "document-title"));
  const snippet = row.content.length > 220 ? row.content.slice(0, 220) + "…" : row.content;
  body.append(child("p", snippet, "document-result-snippet"));
  const actions = child("div", "", "document-actions");
  const open = child("button", "打开", "work-action");
  open.type = "button";
  open.addEventListener("click", () => void openDocumentRead({
    id: row.documentId, title: row.title, revision: row.revision,
  }));
  actions.append(open);
  item.append(body, actions);
  return item;
}

function clearDocumentSearch() {
  documentSearchToken += 1;
  element("document-search").value = "";
  element("document-results").replaceChildren();
  element("document-results").hidden = true;
  element("document-list").hidden = false;
  element("document-search-status").textContent = "";
  element("document-search-clear").hidden = true;
  element("document-empty").hidden = element("document-list").children.length > 0;
}

async function searchDocuments(event) {
  event?.preventDefault();
  const api = client;
  const query = element("document-search").value.trim();
  if (!api) return;
  if (!query) {
    clearDocumentSearch();
    return;
  }
  const token = ++documentSearchToken;
  const status = element("document-search-status");
  element("document-results").hidden = true;
  element("document-list").hidden = true;
  element("document-empty").hidden = true;
  element("document-search-clear").hidden = false;
  status.textContent = "正在搜索…";
  try {
    const result = await api.searchDocuments(query, AbortSignal.timeout(10000));
    if (token !== documentSearchToken || api !== client) return;
    const results = element("document-results");
    results.replaceChildren(...result.items.map(documentResult));
    results.hidden = false;
    element("document-list").hidden = true;
    element("document-empty").hidden = true;
    const shown = query.length > 40 ? query.slice(0, 40) + "…" : query;
    const degraded = result.degradedReason ? " · 语义检索暂不可用，使用全文检索" : "";
    const rebuildNote = result.unindexedDocuments ?
      " · " + result.unindexedDocuments + " 份资料全文索引需重建" : "";
    const limitedNote = result.vectorCandidatesLimited ? " · 向量候选达到上限" : "";
    status.textContent = result.items.length ?
      "“" + shown + "” 找到 " + result.items.length + " 条" + degraded + rebuildNote + limitedNote :
      "没有找到与“" + shown + "” 匹配的资料。";
  } catch (error) {
    if (token !== documentSearchToken) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    status.textContent = "暂时无法搜索资料。可以再试一次。";
    element("document-list").hidden = false;
    element("document-empty").hidden = element("document-list").children.length > 0;
  }
}

function refreshWork(name) {
  if (!isReady() && name !== "offline") {
    if (name === "directory") showDirectoryPage();
    return;
  }
  const current = selection;
  const api = client;
  const revision = ++workRevision;
  const decisionAgent = connection.agentId;
  const active = () => current === selection && revision === workRevision && page === name;
  const files = name === "files" && Boolean(client);
  element("files-media-entry").hidden = !files;
  element("memory-section").hidden = !files;
  element("document-section").hidden = !files;
  element("people-section").hidden = !files;
  element("growth-section").hidden = !files;
  element("reflection-section").hidden = !files;
  element("batch-section").hidden = !files;
  element("skill-section").hidden = !files;
  element("extension-section").hidden = !files;
  element("mcp-section").hidden = !files;
  element("integration-section").hidden = !files;
  element("objects-section").hidden = !files;
  element("media-section").hidden = name !== "media" || !client;
  element("delivery-section").hidden = name !== "deliveries" || !client;
  for (const panel of ownerPanels.names) element(panel + "-section").hidden = name !== panel || !client;
  element("offline-section").hidden = name !== "offline";
  element("schedule-section").hidden = !files;
  if (!files) proactiveRules.reset();
  element("channel-section").hidden = !files;
  element("configuration-section").hidden = name !== "configurations";
  element("ticket-section").hidden = name !== "tickets";
  element("review-section").hidden = name !== "reviews";
  if (name === "tickets") {
    clearWorkerDetail();
    element("work-title").textContent = workTitles.tickets;
    element("work-description").textContent = "选择本会话的协作目标，核对归属、当前目标版本和公开任务状态。";
    element("work-list").replaceChildren(); element("work-more").replaceChildren();
    element("work-empty").hidden = true; element("work-status").textContent = "";
    void ticketPage.show();
    return;
  }
  if (name === "reviews") {
    clearWorkerDetail();
    element("work-title").textContent = workTitles.reviews;
    element("work-description").textContent = "核查结果未知的写动作，登记独立的人工结论并回读核查历史。";
    element("work-list").replaceChildren(); element("work-more").replaceChildren();
    element("work-empty").hidden = true; element("work-status").textContent = "";
    void reviewPage.show();
    return;
  }
  if (name === "configurations") {
    element("work-title").textContent = workTitles.configurations;
    element("work-description").textContent = "管理当前空间的配置档案与运行设置。";
    element("work-list").replaceChildren(); element("work-more").replaceChildren();
    element("work-empty").hidden = true; element("work-status").textContent = "";
    void configurationPage.show();
    return;
  }
  if (name === "media") {
    element("work-title").textContent = workTitles.media;
    element("work-description").textContent = "登记音视频，读取转写、字幕或抽帧结果。";
    element("work-list").replaceChildren(); element("work-more").replaceChildren();
    element("work-empty").hidden = true; element("work-status").textContent = "";
    mediaPage.show();
    return;
  }
  if (name === "deliveries") {
    element("work-title").textContent = workTitles.deliveries;
    element("work-description").textContent = "";
    element("work-list").replaceChildren(); element("work-more").replaceChildren();
    element("work-empty").hidden = true; element("work-status").textContent = "";
    deliveryPage.show();
    return;
  }
  if (ownerPanels.has(name)) {
    element("work-title").textContent = workTitles[name];
    element("work-description").textContent = client ? "" : "连接实例后可以管理这个通道。";
    element("work-list").replaceChildren(); element("work-more").replaceChildren();
    element("work-empty").hidden = true; element("work-status").textContent = "";
    if (client) ownerPanels.show(name);
    return;
  }
  if (name === "offline") {
    element("work-title").textContent = workTitles.offline;
    element("work-description").textContent = "";
    element("work-list").replaceChildren(); element("work-more").replaceChildren();
    element("work-empty").hidden = true; element("work-status").textContent = "";
    return;
  }
  if (files) {
    clearDocumentSearch();
    clearMemorySearch();
    clearSemanticState();
    clearOrganizationState();
    resetPeopleView();
    void loadPeople();
    void loadPersonaGrowth();
    void loadReflections();
    void loadReviewBatches();
    void loadSkills();
    void loadExtensions();
    void loadMcpServers();
    void loadObjects();
    void loadMemory();
    void loadDocuments();
    void loadSemanticBatches();
    void loadOrganizationBatches();
    void loadDecayState();
    void loadIntegration();
    void loadSchedules();
    void loadChannels();
  }
  void showWorkPage(name, current, client, active, async (artifact, trigger) => {
    const loaded = await showArtifact(current, artifact, false, true);
    if (loaded && active()) openReport(trigger, artifact);
  }, () => {
    if (api === client && selection) void loadConversation(selection);
  }, confirmApproval, {
    state: (request) => decisionInfo("approval", request, decisionAgent),
    submit: (request, allowed, trigger) => decideApproval(request, allowed, api, trigger),
  });
}

function showPage(name) {
  if (!isReady() && name !== "directory" && name !== "conversation" && name !== "offline") return;
  const previous = page;
  if (name !== previous) ownerPanels.leave(previous);
  if (previous === "tickets" && name !== previous) ticketPage.suspend();
  element("ticket-section").hidden = name !== "tickets";
  if (previous === "configurations" && name !== previous) configurationPage.suspend();
  element("configuration-section").hidden = name !== "configurations";
  if (previous === "reviews" && name !== previous) reviewPage.suspend();
  element("review-section").hidden = name !== "reviews";
  if (previous === "conversation" && name !== "conversation") {
    rememberReadingPosition();
    rememberConversationFocus();
  }
  if (previous === "workers" && name === "conversation") clearWorkerDetail();
  if (previous === "directory" && name !== "directory") setFeatureFragment("", { replace: true });
  page = name;
  element("view-location").textContent = workTitles[name] || "主会话";
  renderSessionHead();
  element("session-head").hidden = !isReady() || name !== "conversation";
  element("conversation-view").hidden = !isReady() || name !== "conversation";
  element("work-view").hidden = name === "conversation";
  element("connection-view").hidden = name === "directory" || name === "offline" || isReady();
  element("directory-section").hidden = name !== "directory";
  for (const control of document.querySelectorAll("[data-page]")) {
    if (control.dataset.page === name) control.setAttribute("aria-current", "page");
    else control.removeAttribute("aria-current");
  }
  if (name === "conversation") {
    restoreReadingPosition();
    // 从任何工作页返回主会话都恢复离开时的焦点；恢复不了（元素已断连或
    // 禁用）就让焦点自然留在触发返回的导航按钮上。
    pendingFocus = previous !== "conversation" && restoreConversationFocus() ? conversationFocus : null;
  } else {
    pendingFocus = null;
    refreshWork(name);
  }
  syncJumpLatest();
}

function formatDate(value, format) {
  const date = Date.parse(value);
  return Number.isFinite(date) ? format.format(date) : "";
}

function renderSessions(keepFocus = false) {
  const list = element("session-list");
  const query = element("session-search").value.trim().toLowerCase();
  const filtered = workspace.sessions.filter(({ title }) => title.toLowerCase().includes(query));
  list.replaceChildren(...(isReady() ? filtered : []).map((session) => {
    const item = buttonRow(session.title, () => {
      openSession(session);
      if (!narrow.matches) renderSessions(true);
    }, session.id === selection?.id);
    const control = item.firstElementChild;
    control.setAttribute("aria-label", session.title);
    const name = child("strong", session.title, "session-name");
    name.title = session.title;
    const meta = child("span", "", "session-meta");
    meta.append(sessionIcon("#i-clock"));
    const when = client ? relTime(session.at) : session.at;
    if (when) {
      const stamp = child("span", when, "session-when");
      if (client) stamp.title = formatDate(session.at, dateFormat) + " " + formatDate(session.at, timeFormat);
      meta.append(stamp);
    }
    if (Number.isInteger(session.seq)) meta.append(child("span", "#" + session.seq, "session-seq"));
    control.replaceChildren(name, meta);
    if (session.note) control.append(child("span", session.note, "session-note"));
    const more = child("button", "", "session-more");
    more.type = "button";
    more.title = "会话操作：" + session.title;
    more.setAttribute("aria-label", "会话操作");
    more.setAttribute("aria-haspopup", "menu");
    more.setAttribute("aria-expanded", "false");
    const glyph = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    glyph.setAttribute("class", "pane-icon");
    glyph.setAttribute("aria-hidden", "true");
    const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
    use.setAttribute("href", "#i-more");
    glyph.append(use);
    more.append(glyph);
    more.addEventListener("click", (event) => {
      event.stopPropagation();
      toggleSessionMenu(session, more);
    });
    item.append(more);
    return item;
  }));
  const empty = element("session-empty");
  if (!isReady()) {
    empty.hidden = true;
  } else if (!workspace.sessions.length) {
    empty.hidden = false;
    empty.textContent = workspace.workflow?.enabled === true && !workspace.mainId ?
      "绑定主会话后即可开始。" : "还没有会话。发送第一条消息即可创建。";
  } else {
    empty.hidden = filtered.length > 0;
    empty.textContent = "没有找到相符的会话，换一个词试试。";
  }
  if (keepFocus) list.querySelector('[aria-pressed="true"]')?.focus({ preventScroll: true });
}

let sessionMenuTrigger = null;

function closeSessionMenu(restoreFocus = false) {
  const menu = element("session-menu");
  if (menu.hidden) return;
  menu.hidden = true;
  menu.replaceChildren();
  if (sessionMenuTrigger) {
    sessionMenuTrigger.setAttribute("aria-expanded", "false");
    if (restoreFocus && sessionMenuTrigger.isConnected) sessionMenuTrigger.focus({ preventScroll: true });
  }
  sessionMenuTrigger = null;
}

function toggleSessionMenu(session, trigger) {
  const menu = element("session-menu");
  if (sessionMenuTrigger === trigger && !menu.hidden) {
    closeSessionMenu();
    return;
  }
  closeSessionMenu();
  sessionMenuTrigger = trigger;
  trigger.setAttribute("aria-expanded", "true");
  const exportItem = child("button", "导出会话消息", "session-menu-item");
  exportItem.type = "button";
  exportItem.setAttribute("role", "menuitem");
  exportItem.addEventListener("click", () => {
    closeSessionMenu();
    void exportSessionTranscript(session);
  });
  menu.append(exportItem);
  const renameItem = child("button", "重命名", "session-menu-item");
  renameItem.type = "button";
  renameItem.setAttribute("role", "menuitem");
  renameItem.addEventListener("click", () => {
    closeSessionMenu();
    beginSessionRename(session);
  });
  menu.append(renameItem);
  menu.hidden = false;
  const box = trigger.getBoundingClientRect();
  const width = menu.offsetWidth;
  const height = menu.offsetHeight;
  const left = Math.max(8, Math.min(box.right - width, window.innerWidth - width - 8));
  const top = box.bottom + 4 + height <= window.innerHeight - 8 ? box.bottom + 4 : Math.max(8, box.top - height - 4);
  menu.style.left = left + "px";
  menu.style.top = top + "px";
  exportItem.focus({ preventScroll: true });
}

document.addEventListener("click", (event) => {
  const menu = element("session-menu");
  if (menu.hidden || menu.contains(event.target) || sessionMenuTrigger?.contains(event.target)) return;
  closeSessionMenu();
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") closeSessionMenu(true);
});
window.addEventListener("resize", () => closeSessionMenu());
element("session-list").addEventListener("scroll", () => closeSessionMenu(), { passive: true });

function beginSessionRename(session) {
  const list = element("session-list");
  const control = [...list.querySelectorAll("button:first-child")]
    .find((node) => node.getAttribute("aria-label") === session.title);
  const nameNode = control?.querySelector(".session-name");
  if (!nameNode) return;
  const input = child("input", "", "session-rename");
  input.type = "text";
  input.maxLength = 80;
  input.value = session.title;
  input.setAttribute("aria-label", "重命名会话");
  let done = false;
  const finish = () => {
    if (done) return;
    done = true;
    input.replaceWith(nameNode);
  };
  const commit = async () => {
    if (done) return;
    const title = input.value.trim();
    if (!title || title === session.title) {
      finish();
      return;
    }
    if (!client) {
      session.title = title;
      finish();
      renderSessions(true);
      return;
    }
    input.disabled = true;
    try {
      const row = await client.renameSession(session.id, title, AbortSignal.timeout(10000));
      session.title = row.title;
      if (selection?.id === session.id) {
        sessionHeadText = row.title;
        renderSessionHead();
      }
      finish();
      renderSessions(true);
    } catch (error) {
      if (error instanceof RequestError && error.status === 401) expireConnection();
      element("composer-status").textContent =
        error instanceof RequestError && (error.status === 404 || error.status === 405)
          ? "当前实例还没有重命名接口，请重启实例加载最新后端后再试。"
          : error instanceof RequestError && error.status === 422
            ? "标题需为 1–80 个可打印字符，请修改后再试。"
            : "重命名没有保存，稍后再试。";
      finish();
    }
  };
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      void commit();
    } else if (event.key === "Escape") {
      event.stopPropagation();
      finish();
      control.focus({ preventScroll: true });
    }
  });
  input.addEventListener("blur", () => void commit());
  nameNode.replaceWith(input);
  input.focus({ preventScroll: true });
  input.select();
}

function isFollowingMessages() {
  return messages.scrollHeight - messages.scrollTop - messages.clientHeight < 36;
}

function conversationVisible() {
  return page === "conversation" && !element("conversation-view").hidden;
}

function rememberReadingPosition() {
  if (!selection?.id || !selection.loaded || !conversationVisible() || messages.clientHeight === 0) return;
  positions.set(selection.id, { top: Math.max(0, messages.scrollTop), following: isFollowingMessages() });
}

function restoreReadingPosition() {
  if (!selection?.id || !selection.loaded) return;
  const saved = positions.get(selection.id) ?? { top: 0, following: Boolean(client) };
  messages.scrollTop = saved.following ? messages.scrollHeight : saved.top;
  rememberReadingPosition();
}

function syncJumpLatest() {
  const control = element("jump-latest");
  const long = threadLog.scrollHeight > messages.clientHeight + 1;
  control.hidden = !selection?.loaded || !conversationVisible() || !long || isFollowingMessages();
  // 运行凸显：滚离底部读历史时，按钮先回答「正在处理」，再提供回到最新的路；
  // 回到底部后按钮隐藏，live 气泡本身就在视野里。
  const working = Boolean(selection?.runs?.some((row) => !terminalRuns.has(row.state)));
  control.dataset.working = String(working);
  control.textContent = working ? "正在处理 · 回到最新" : "回到最新";
}

function followLatestMessages() {
  messages.scrollTop = messages.scrollHeight;
  rememberReadingPosition();
  syncJumpLatest();
}

function jumpToLatest() {
  followLatestMessages();
  messages.focus({ preventScroll: true });
}

function appendInlineMarkdown(parent, line) {
  const pattern = /(\*\*[^*]+\*\*|`[^`]+`)/g;
  let last = 0;
  for (const match of line.matchAll(pattern)) {
    if (match.index > last) parent.append(document.createTextNode(line.slice(last, match.index)));
    const token = match[0];
    if (token.startsWith("**")) parent.append(child("strong", token.slice(2, -2)));
    else parent.append(child("code", token.slice(1, -1)));
    last = match.index + token.length;
  }
  if (last < line.length) parent.append(document.createTextNode(line.slice(last)));
}

function renderRichMessage(text) {
  const container = child("div", "", "message-text rich");
  const lines = String(text).split("\n");
  let list = null;
  let code = null;
  const closeList = () => {
    list = null;
  };
  const closeCode = () => {
    if (code) container.append(code);
    code = null;
  };
  for (const line of lines) {
    if (line.startsWith("```")) {
      if (code) closeCode();
      else {
        closeList();
        code = child("pre", "", "message-code");
        code.append(child("code"));
      }
      continue;
    }
    if (code) {
      const body = code.firstChild;
      body.textContent += (body.textContent ? "\n" : "") + line;
      continue;
    }
    if (!line.trim()) {
      closeList();
      continue;
    }
    const heading = line.match(/^(#{1,3})\s+(.+)$/);
    if (heading) {
      closeList();
      container.append(child(heading[1].length === 1 ? "h3" : "h4", heading[2], "message-heading"));
      continue;
    }
    const bullet = line.match(/^\s*[-*]\s+(.+)$/);
    if (bullet) {
      if (!list || list.tagName !== "UL") {
        list = child("ul", "", "message-list");
        container.append(list);
      }
      const item = child("li");
      appendInlineMarkdown(item, bullet[1]);
      list.append(item);
      continue;
    }
    const ordered = line.match(/^\s*\d+[.)]\s+(.+)$/);
    if (ordered) {
      if (!list || list.tagName !== "OL") {
        list = child("ol", "", "message-list");
        container.append(list);
      }
      const item = child("li");
      appendInlineMarkdown(item, ordered[1]);
      list.append(item);
      continue;
    }
    closeList();
    const paragraph = child("p");
    appendInlineMarkdown(paragraph, line);
    container.append(paragraph);
  }
  closeCode();
  return container;
}

function messageText(text, isUser) {
  if (isUser) return child("p", text, "message-text");
  return renderRichMessage(text);
}

const modelRateLimitNotice = ["模型暂时限流", "请稍后重发，或切换到可用模型。"];
const modelCallFailureNotice = ["模型调用失败", "请检查模型服务。可展开调用过程查看已记录的步骤。"];
const modelFailureNotices = new Map([
  ["model_quota_exhausted", ["模型额度已用完", "请到供应商查看额度重置时间，或切换到可用模型。"]],
  ["model_billing_required", ["模型计费受限", "请检查供应商余额、账单或订阅状态，也可以切换到可用模型。"]],
  ["model_rate_limited", modelRateLimitNotice],
  ["model_provider_rate_limited", modelRateLimitNotice],
  ["model_provider_unauthorized", ["模型认证失败", "请检查模型凭据，更新后再发送。"]],
  ["model_provider_forbidden", ["模型访问受限", "请检查供应商的模型权限或订阅，也可以切换模型。"]],
  ["credential_missing", ["模型凭据缺失", "请配置模型凭据后再发送。"]],
  ["model_not_configured", ["当前会话缺少可用模型", "请选择可用模型后再发送。"]],
  ["model_call_failed", modelCallFailureNotice],
  ["model_stream_failed", modelCallFailureNotice],
  ["model_stream_incomplete", ["模型回复中断", "请检查模型服务，再重新发送。"]],
]);
const runFailureNotices = new Map([
  ["approval_expired", ["审批已超时", "待审批的操作未执行。可展开调用过程核对进度，重新发送后请在会话上方确认审批。"]],
  ["budget_exceeded", ["今日模型预算不足", "可等每日预算重置后继续。"]],
  ["context_budget_exceeded", ["会话内容超出模型容量", "可以缩短输入或在新会话里重新发送。"]],
  ["token_budget_exceeded", ["请求超出模型容量", "可以缩短输入或切换到容量更大的模型。"]],
]);

let nextChainId = 0;
const chainModeLabels = { chat: "聊天", retrieval: "检索", agent: "完整" };
const toolOutcomes = {
  ok: { label: "已完成", state: "ok", icon: "#i-check" },
  error: { label: "执行失败", state: "failed", icon: "#i-close" },
  denied: { label: "已拒绝", state: "attention", icon: "#i-close" },
  cancelled: { label: "已停止", state: "attention", icon: "#i-close" },
  unknown: { label: "结果待核查", state: "attention", icon: "#i-activity" },
  approval_expired: { label: "审批超时 · 未执行", state: "attention", icon: "#i-close" },
};

function chainIcon(href, className) {
  const icon = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  icon.classList.add("pane-icon");
  if (className) icon.classList.add(className);
  icon.setAttribute("aria-hidden", "true");
  const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
  use.setAttribute("href", href);
  icon.append(use);
  return icon;
}

function chainNumber(value) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function chainDuration(ms, start, end) {
  const elapsed = chainNumber(ms) ?? (Date.parse(end) - Date.parse(start));
  if (!Number.isFinite(elapsed) || elapsed < 0) return "";
  return elapsed >= 1000 ? (elapsed / 1000).toFixed(1) + "s" : Math.round(elapsed) + "ms";
}

function chainSteps(events, finished) {
  const completed = new Map();
  const executing = new Map();
  for (const event of events) {
    const id = event.data.action_id;
    if (!id) continue;
    if (event.kind === "action.completed") completed.set(id, event);
    if (event.kind === "action.executing") executing.set(id, event);
  }

  const steps = [];
  const models = new Map();
  const rejectedModels = new Set(events.filter((event) => event.kind === "model.rejected").map((event) => event.data.call_id));
  const approvalExpired = events.some((event) => (event.kind === "run.interrupted" || event.kind === "run.failed") &&
    event.data.error_code === "approval_expired");
  const modelFailed = events.some((event) =>
    event.kind === "run.failed" && modelFailureNotices.has(event.data.error_code));
  const failedModel = modelFailed && events.findLast((event) =>
    event.kind === "model.started" || event.kind === "model.completed");
  for (const event of events) {
    const data = event.data;
    if (event.kind === "model.started" || event.kind === "model.completed") {
      const key = data.call_id || "model-" + steps.length;
      const done = event.kind === "model.completed";
      const previous = models.get(key);
      if (previous && !done) continue;
      const mode = Object.hasOwn(chainModeLabels, data.mode) ? chainModeLabels[data.mode] : data.mode;
      const ordinal = chainNumber(data.step) ?? previous?.ordinal ?? models.size + 1;
      const input = chainNumber(data.input_tokens);
      const output = chainNumber(data.output_tokens);
      const tokens = input !== null || output !== null ? ` · 入 ${input ?? "?"} / 出 ${output ?? "?"} token` : "";
      const chars = chainNumber(data.text_chars);
      const rejected = rejectedModels.has(data.call_id);
      const returned = !rejected && done && (data.state !== "unknown" || chars > 0 || data.tool_calls?.length > 0);
      const failed = rejected || (!returned && event === failedModel);
      const summary = returned ? (chars === null ? "已返回" : `返回 ${chars} 字`) :
        failed ? "调用失败" : done || finished ? "调用结果待确认" : "调用中…";
      const row = {
        key,
        kind: "model",
        state: returned ? "ok" : failed ? "failed" : done || finished ? "attention" : "running",
        icon: "#i-model",
        label: `模型调用第 ${ordinal} 步`,
        args: summary + (mode ? " · " + mode : "") + tokens,
        duration: done ? chainDuration(null, previous?.start, event.at) : "",
      };
      if (previous) steps[previous.index] = row;
      else steps.push(row);
      models.set(key, { index: previous?.index ?? steps.length - 1, ordinal, start: previous?.start ?? event.at });
      continue;
    }
    if (event.kind !== "action.prepared") continue;
    const id = data.action_id;
    const start = executing.get(id);
    const done = completed.get(id);
    const outcome = done?.data;
    const status = outcome?.status;
    const missedApproval = approvalExpired && data.requires_approval && !start && !outcome;
    const result = missedApproval ? toolOutcomes.approval_expired : outcome || finished ?
      (Object.hasOwn(toolOutcomes, status) ? toolOutcomes[status] : toolOutcomes.unknown) :
      {
        label: start ? "正在执行…" : data.requires_approval ? "等待确认" : "等待执行",
        state: "running",
        icon: "#i-activity",
      };
    const args = typeof data.args_excerpt === "string" ? data.args_excerpt : "";
    const detail = [
      result.label,
      outcome?.effect ? `副作用 ${outcome.effect}` : "",
      args ? `入参 ${args}` : "",
      outcome?.excerpt ? `结果 ${outcome.excerpt}` : "",
      outcome?.error_code ? `错误码 ${outcome.error_code}` : "",
      data.arguments_sha256 ? `参数指纹 sha256:${data.arguments_sha256}` : "",
    ].filter(Boolean).join("\n");
    steps.push({
      key: id || "tool-" + steps.length,
      kind: "tool",
      missedApproval,
      state: result.state,
      icon: result.icon,
      label: typeof data.tool === "string" && data.tool ? data.tool : "工具",
      args: result.state === "ok" && args ? args : result.label + (args ? " · " + args : ""),
      duration: chainDuration(outcome?.elapsed_ms, (start ?? event).at, done?.at),
      detail,
    });
  }
  return steps;
}

function chainRowNode(step, detailId, expanded, onToggle) {
  const item = child("li", "", "chain-step");
  item.dataset.stepKey = step.key;
  const row = child("div", "", "chain-row");
  item.append(row);
  row.dataset.state = step.state;
  row.append(chainIcon(step.icon, "chain-glyph"));
  const label = child("span", step.label, step.kind === "tool" ? "chain-tool" : "chain-label");
  row.append(label);
  row.append(child("span", step.args, "chain-args"));
  if (step.duration) row.append(child("span", step.duration, "chain-dur"));
  if (!step.detail) return item;
  label.title = step.label;
  const toggle = child("button", "", "chain-row-toggle");
  toggle.type = "button";
  toggle.setAttribute("aria-expanded", String(expanded));
  toggle.setAttribute("aria-controls", detailId);
  toggle.setAttribute("aria-label", `查看 ${step.label} 的执行详情`);
  toggle.append(chainIcon("#i-chevron", "chain-chev"));
  const detail = child("pre", step.detail, "chain-detail");
  detail.id = detailId;
  detail.hidden = !expanded;
  row.classList.toggle("open", expanded);
  toggle.addEventListener("click", () => {
    const open = detail.hidden;
    row.classList.toggle("open", open);
    detail.hidden = !open;
    toggle.setAttribute("aria-expanded", String(open));
    onToggle(step.key, open);
    syncJumpLatest();
  });
  row.append(toggle);
  item.append(detail);
  return item;
}

function chainNode(current, { runId, events, live }) {
  const box = child("div", "", "chain");
  const toggle = child("button", "", "chain-toggle");
  toggle.type = "button";
  toggle.append(chainIcon("#i-chain"));
  toggle.append(child("strong", "调用过程", ""));
  const meta = child("span", "", "chain-meta");
  toggle.append(meta, chainIcon("#i-chevron", "chain-chev"));
  const body = child("div", "", "chain-body");
  body.id = "run-chain-" + ++nextChainId;
  toggle.setAttribute("aria-controls", body.id);
  const summary = child("p", "", "chain-summary");
  summary.hidden = true;
  const list = child("ol", "", "chain-steps");
  const status = child("p", "", "chain-empty");
  const retry = child("button", "重试读取", "text-button chain-retry");
  retry.type = "button";
  retry.hidden = true;
  body.append(summary, list, status, retry);
  box.append(toggle, body);

  const expandedRows = new Set();
  let userToggled = false;
  let hasReply = !live;
  let settled = Boolean(events);
  let loading = false;
  let painted = "";
  const setOpen = (open) => {
    box.classList.toggle("open", open);
    body.hidden = !open;
    toggle.setAttribute("aria-expanded", String(open));
  };
  setOpen(Boolean(live));

  const paint = (rows) => {
    const steps = chainSteps(rows, settled);
    const tools = steps.filter((step) => step.kind === "tool");
    const expired = tools.filter((step) => step.missedApproval).length;
    const toolCount = tools.length - expired;
    meta.textContent = steps.length ?
      `· ${steps.length} 步${toolCount ? ` · ${toolCount} 次工具调用` : ""}${expired ? ` · ${expired} 项未执行` : ""}` : "";
    status.textContent = steps.length ? "" : settled ? "这次运行没有可显示的调用记录。" : "等待调用记录…";
    const next = JSON.stringify(steps);
    if (next === painted) return;
    painted = next;
    const focused = document.activeElement?.closest(".chain-step");
    const focusedKey = list.contains(focused) ? focused.dataset.stepKey : null;
    const items = steps.map((step, index) => chainRowNode(step, body.id + "-" + index, expandedRows.has(step.key),
      (key, open) => {
        userToggled = true;
        if (open) expandedRows.add(key);
        else expandedRows.delete(key);
      }));
    list.replaceChildren(...items);
    if (focusedKey) {
      const control = items.find((item) => item.dataset.stepKey === focusedKey)?.querySelector("button");
      (control ?? toggle).focus({ preventScroll: true });
    }
  };
  if (events) paint(events);

  const paintSummary = (report) => {
    const route = report?.route;
    if (!route?.recorded) {
      summary.hidden = true;
      summary.replaceChildren();
      return;
    }
    const label = (value) => value === "auto" ? "自动" :
      Object.hasOwn(chainModeLabels, value) ? chainModeLabels[value] : (value || "跟随设置");
    const sum = (key) => {
      let total = 0;
      let seen = false;
      for (const call of Array.isArray(report.calls) ? report.calls : []) {
        const value = chainNumber(call?.[key]);
        if (value !== null) {
          total += value;
          seen = true;
        }
      }
      return seen ? total : null;
    };
    const input = sum("input_tokens");
    const output = sum("output_tokens");
    const text = `档位 ${label(route.mode)}（请求 ${label(route.requested_mode)}）` +
      (route.promoted ? " · 已升档" : "") +
      ` · 输入 ${input === null ? "未知" : input + " token（上报）"}` +
      ` · 输出 ${output === null ? "未知" : output + " token（上报）"}`;
    summary.replaceChildren(chainIcon("#i-tune", "chain-glyph"), child("span", text, "chain-summary-text"));
    summary.hidden = false;
  };

  const runFinished = () => hasReply || terminalRuns.has(current.runs.find((run) => run.id === runId)?.state);
  const refresh = async () => {
    const api = client;
    if (!api || !runId || current !== selection || !box.isConnected ||
        body.hidden || settled || loading || !retry.hidden) return;
    const finalRead = runFinished();
    loading = true;
    if (!painted) status.textContent = "正在读取调用记录…";
    try {
      const signal = AbortSignal.any([current.controller.signal, AbortSignal.timeout(10000)]);
      const [rows, report] = await Promise.all([
        api.events(runId, signal, { all: true }),
        api.routingReport(runId, signal).catch(() => null),
      ]);
      if (current !== selection || api !== client) return;
      paintSummary(report);
      settled = finalRead || rows.some((event) =>
        event.kind.startsWith("run.") && terminalRuns.has(event.kind.slice(4)));
      const follow = !settled && conversationVisible() && isFollowingMessages() && !box.contains(document.activeElement);
      paint(rows);
      if (follow) followLatestMessages();
      else syncJumpLatest();
    } catch (error) {
      if (current !== selection || api !== client) return;
      if (error instanceof RequestError && error.status === 401) {
        expireConnection();
        return;
      }
      status.textContent = "暂时无法读取调用记录。";
      retry.hidden = false;
    } finally {
      loading = false;
    }
    // 进行中的读取可能在回复落库后才返回，终态需要一份更新的快照。
    if (!settled && runFinished()) void refresh();
  };

  toggle.addEventListener("click", () => {
    userToggled = true;
    const wasFollowing = isFollowingMessages();
    const opening = body.hidden;
    setOpen(opening);
    // 收起后内容变短：原本在底部就保持回底，不让「回到最新」凭空出现；
    // 读历史时收起则保留阅读位置。
    if (!opening && wasFollowing) followLatestMessages();
    void refresh();
    syncJumpLatest();
  });
  retry.addEventListener("click", () => {
    toggle.focus({ preventScroll: true });
    retry.hidden = true;
    void refresh();
  });
  return {
    node: box,
    refresh,
    showReply() {
      if (hasReply) return;
      hasReply = true;
      if (!userToggled && !box.contains(document.activeElement)) setOpen(false);
    },
  };
}

function messageChain(current, source) {
  const key = source.runId || source.events;
  let chain = current.chains.get(key);
  if (!chain) {
    chain = chainNode(current, source);
    current.chains.set(key, chain);
  }
  if (!source.live) chain.showReply();
  return chain.node;
}

/** 会话消息携带的图片：缩略图（对象内容按需拉取）加尺寸说明，不显示原始字节。 */
function messageImages(parts) {
  const wrap = child("div", "", "message-images");
  for (const part of parts.slice(0, 4)) {
    if (!part || typeof part !== "object") continue;
    const objectId = typeof part.object_id === "string" ? part.object_id : "";
    const width = Number(part.width) || 0;
    const height = Number(part.height) || 0;
    const figure = child("figure", "", "message-image");
    if (objectId && client) {
      const img = document.createElement("img");
      img.alt = "会话图片" + (width && height ? ` ${width} × ${height}` : "");
      img.loading = "lazy";
      img.decoding = "async";
      img.classList.add("message-image-thumb");
      const api = client;
      void (async () => {
        try {
          const blob = await api.objectBlob(objectId, AbortSignal.timeout(15000));
          const source = await imagePreview(blob, typeof part.media_type === "string" ? part.media_type : blob.type);
          if (api === client && img.isConnected) img.src = source;
        } catch {
          img.remove();
        }
      })();
      figure.append(img);
    }
    figure.append(child("figcaption",
      `图片 ${width || "?"} × ${height || "?"}`,
      "message-image-caption"));
    wrap.append(figure);
  }
  return wrap;
}

function hasRunFailureNotice(run) {
  return run.state === "failed" || (run.state === "interrupted" && run.errorCode === "approval_expired");
}

function renderRunFailure(pending, run) {
  const previous = pending.querySelector(".message-run-failure");
  if (!hasRunFailureNotice(run)) {
    previous?.remove();
    return;
  }
  const code = run.errorCode || "";
  if (previous?.dataset.errorCode === code) return;
  const modelNotice = modelFailureNotices.get(code);
  const [title, guidance] = modelNotice || runFailureNotices.get(code) ||
    ["本轮执行失败", "可展开调用过程查看已记录的步骤。"];
  const notice = child("div", "", "message-run-failure");
  notice.dataset.errorCode = code;
  const copy = child("div");
  copy.append(child("strong", title), child("p", guidance));
  notice.append(copy);
  if (modelNotice) {
    const button = child("button", "打开模型设置", "text-button");
    button.type = "button";
    button.addEventListener("click", () => {
      openConnectionDialog({ trigger: button });
      element("new-model").focus();
    });
    notice.append(button);
  }
  if (previous) previous.replaceWith(notice);
  else pending.querySelector(".message-byline").after(notice);
}

function renderRunFeedback(current) {
  const last = current.rows.at(-1);
  const lastRun = last?.role === "user" && current.runs.find((row) =>
    last.runId ? row.id === last.runId : last.id && row.inputId === last.id);
  const existing = new Map(Array.from(threadLog.querySelectorAll(".message-live"), (node) => [node.dataset.runId, node]));
  const inputs = new Map(Array.from(threadLog.querySelectorAll(".message-user[data-message-id]"),
    (node) => [node.dataset.messageId, node]));
  const waiting = new Set(scopedClarifications(current).map((request) => request.runId));
  const replies = new Set(current.rows.filter((row) => row.role === "assistant").map((row) => row.runId));
  for (const run of current.runs) {
    const input = inputs.get(run.inputId);
    if (run !== lastRun && (!hasRunFailureNotice(run) || !input)) continue;
    const status = run.state === "failed" ? "已失败" :
      waiting.has(run.id) ? "等待回答" : runLabels[run.state] || "状态待确认";
    let pending = existing.get(run.id);
    if (pending) {
      const label = pending.querySelector(".message-role");
      if (label.textContent !== status) label.textContent = status;
      existing.delete(run.id);
    } else {
      pending = child("article", "", "message message-assistant message-live");
      pending.dataset.role = "assistant";
      pending.dataset.runId = run.id;
      const column = child("div", "", "message-column");
      const byline = child("header", "", "message-byline");
      byline.append(messageAvatar(), child("strong", workspace.name || "OmniOperator", "message-author"),
        child("span", status, "message-role"));
      column.append(byline);
      if (!replies.has(run.id)) {
        column.append(messageChain(current, { runId: run.id, live: !terminalRuns.has(run.state) }));
      }
      pending.append(column);
      if (input) input.after(pending);
      else threadLog.append(pending);
    }
    renderRunFailure(pending, run);
  }
  for (const pending of existing.values()) pending.remove();
}

function refreshVisibleChains(current) {
  if (conversationVisible()) {
    for (const chain of current.chains.values()) {
      void chain.refresh();
    }
  }
}

function messageAvatar() {
  const avatar = child("span", "", "message-avatar");
  avatar.setAttribute("aria-hidden", "true");
  avatar.append(chainIcon("#i-agent"));
  return avatar;
}

function copyButton(text, source) {
  const button = child("button", "", "message-copy");
  button.type = "button";
  button.title = "复制这条消息";
  button.setAttribute("aria-label", "复制这条消息");
  const icon = (href) => {
    button.replaceChildren();
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", "pane-icon");
    svg.setAttribute("aria-hidden", "true");
    const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
    use.setAttribute("href", href);
    svg.append(use);
    button.append(svg);
  };
  icon("#i-copy");
  button.addEventListener("click", async () => {
    const flash = (href, tip) => {
      icon(href);
      button.title = tip;
      setTimeout(() => {
        icon("#i-copy");
        button.title = "复制这条消息";
      }, 1600);
    };
    try {
      if (!navigator.clipboard?.writeText) throw new Error("clipboard_unavailable");
      await navigator.clipboard.writeText(String(text || ""));
      flash("#i-check", "已复制到剪贴板");
    } catch {
      const range = document.createRange();
      range.selectNodeContents(source);
      const sel = window.getSelection();
      sel?.removeAllRanges();
      sel?.addRange(range);
      flash("#i-copy", "剪贴板不可用，已选中文本，请按 Ctrl+C 复制");
    }
  });
  return button;
}

/** 遗忘入口：删除这条原文会连带清除关联记忆与摘要并停用已有历史上下文，必须先确认。 */
function eraseButton(row) {
  const button = child("button", "遗忘", "text-button message-erase");
  button.type = "button";
  button.title = "遗忘这条消息与派生内容";
  button.setAttribute("aria-label", "遗忘这条消息与派生内容");
  button.addEventListener("click", () => {
    if (!client || !row?.id) return;
    eraseTarget = row;
    const excerpt = String(row.text || "").trim().replace(/\s+/g, " ").slice(0, 60);
    element("erase-copy").textContent = excerpt ?
      "将删除这条已载入的原文：" + excerpt + "。" :
      "将删除这条已载入的消息。";
    element("erase-status").textContent = "";
    element("erase-dialog").showModal();
    element("erase-title").focus();
  });
  return button;
}

function renderMessages(rows, follow, position) {
  const top = messages.scrollTop;
  const current = selection;
  const focused = threadLog.contains(document.activeElement) ? document.activeElement : null;
  const shownRuns = new Set();
  threadLog.replaceChildren(messageEmpty, ...rows.map((row) => {
    const article = child("article", "", "message message-" + row.role);
    article.dataset.role = row.role;
    const isUser = row.role === "user";
    const formatted = client ? formatDate(row.at, timeFormat) : row.at;
    const stamp = (className) => {
      if (!formatted) return null;
      const time = child("time", formatted, className);
      time.dateTime = row.at;
      return time;
    };
    if (isUser) {
      if (row.id) article.dataset.messageId = row.id;
      const column = child("div", "", "message-column");
      const parts = Array.isArray(row.images) ? row.images : [];
      if (parts.length) column.append(messageImages(parts));
      const bubble = child("div", "", "message-bubble");
      bubble.append(messageText(row.text, true));
      column.append(bubble);
      const foot = child("div", "", "message-foot");
      const time = stamp("message-time");
      if (time) foot.append(time);
      foot.append(copyButton(row.text, bubble));
      foot.append(eraseButton(row));
      column.append(foot);
      article.append(column);
      return article;
    }
    const column = child("div", "", "message-column");
    const byline = child("header", "", "message-byline");
    byline.append(messageAvatar(), child("strong", workspace.name || "OmniOperator", "message-author"));
    const time = stamp("message-time");
    if (time) byline.append(time);
    column.append(byline);
    if (row.events || (row.runId && !shownRuns.has(row.runId))) {
      column.append(messageChain(current, row));
      if (row.runId) shownRuns.add(row.runId);
    }
    const parts = Array.isArray(row.images) ? row.images : [];
    if (parts.length) column.append(messageImages(parts));
    const bubble = child("div", "", "message-bubble");
    bubble.append(messageText(row.text, false));
    column.append(bubble);
    const foot = child("div", "", "message-foot");
    foot.append(copyButton(row.text, bubble));
    if (client && current?.id && row.id && row.runId) {
      const delivery = child("button", "准备投递", "text-button");
      delivery.type = "button";
      delivery.addEventListener("click", () => {
        if (current !== selection || !client) return;
        deliveryPage.fromMessage(current.id, row.id);
        openWorkPage("deliveries");
      });
      foot.append(delivery);
      const publish = child("button", "准备 B 站发布", "text-button");
      publish.type = "button";
      publish.addEventListener("click", () => {
        if (current !== selection || !client) return;
        ownerPanels.prepare("bilibili", (panel) => {
          panel.useMessage(row.id);
          element("bili-compose").open = true;
        });
        openWorkPage("bilibili");
      });
      foot.append(publish);
    }
    foot.append(eraseButton(row));
    column.append(foot);
    article.append(column);
    return article;
  }));
  if (client && rows.length) {
    renderRunFeedback(current);
    refreshVisibleChains(current);
  }
  messageEmpty.hidden = rows.length > 0;
  if (focused?.isConnected) focused.focus({ preventScroll: true });
  messages.scrollTop = follow ? messages.scrollHeight : (position ?? top);
}

function renderActivitySummary(current) {
  const follow = isFollowingMessages();
  if (client && current.loaded && current === selection) {
    renderRunFeedback(current);
    refreshVisibleChains(current);
  }
  setSendState();
  if (client && follow && current === selection && conversationVisible() && current.loaded) followLatestMessages();
  else syncJumpLatest();
}

function decisionKey(kind, request, agentId = connection.agentId) {
  return agentId + "/" + kind + "/" + request.id;
}

function decisionInfo(kind, request, agentId = connection.agentId) {
  const op = request && decisionOperations.get(decisionKey(kind, request, agentId));
  return { state: op?.state, blocked: Boolean(op && ["confirming", "submitting", "acknowledged", "uncertain", "stale"].includes(op.state)),
    message: op?.message || "", tone: op && (["uncertain", "stale", "rejected"].includes(op.state) || op.message.includes("回读未完成")) ? "warning" : "muted" };
}

function resetDecisionSession() {
  decisionGeneration += 1;
  decisionOperations.clear(); clarificationDrafts.clear();
  element("decision-refresh-status").textContent = "";
  if (approvalDialog.open) approvalDialog.close();
}

function renderDecisionTools(current) {
  if (!current) { element("decision-tools").hidden = true; return; }
  if (current !== selection) return;
  const ids = new Set((current.runs || []).map((run) => run.id));
  element("decision-tools").hidden = !client || !(page === "approvals" || scopedClarifications(current).length ||
    (current.approvals || []).some((row) => ids.has(row.runId)) ||
    (current.runs || []).some((run) => run.state === "waiting_approval") ||
    [...decisionOperations.values()].some((op) => op.agentId === connection.agentId && ids.has(op.request.runId) &&
      (op.state !== "acknowledged" || op.message.includes("回读未完成"))));
}

function reconcileDecisions(kind, rows, agentId) {
  if (!Array.isArray(rows)) return;
  for (const [key, op] of decisionOperations) {
    if (op.agentId !== agentId || op.kind !== kind || !["uncertain", "stale"].includes(op.state)) continue;
    if (rows.some((row) => row.id === op.request.id)) decisionOperations.delete(key);
    else { op.state = "acknowledged"; op.message = "该请求已不在待决定列表，请核对原回合进度。"; }
  }
}

function renderApprovalSummary(current) {
  if (!current) return;
  const follow = isFollowingMessages();
  const waiting = current.approvals || [];
  const runIds = new Set(current.runs.map((run) => run.id));
  const scoped = client ? waiting.filter((request) => runIds.has(request.runId)) : waiting;
  const badge = element("approval-count");
  badge.hidden = !waiting.length;
  badge.textContent = waiting.length;
  const link = element("session-approval-link");
  link.hidden = !scoped.length;
  link.textContent = scoped.length + " 项待审批";
  link.dataset.state = "waiting_approval";
  const panel = element("session-approval");
  const request = scoped[0];
  const resolved = !client && demoApprovalResolved;
  panel.hidden = !request || resolved;
  if (request && !resolved) {
    const target = request.arguments?.文件 ?? request.arguments?.path;
    element("session-approval-description").textContent = approvalLabel(request) +
      (typeof target === "string" ? " · " + target : "");
    const expires = request.expiresAt ? formatDate(request.expiresAt, timeFormat) : "";
    element("session-approval-scope").textContent = "只执行这一次" +
      (expires ? " · " + expires + " 前有效" : "") +
      (scoped.length > 1 ? " · 本会话还有 " + (scoped.length - 1) + " 项" : "");
    const info = decisionInfo("approval", request);
    const busy = info.blocked;
    element("session-approval-status").textContent = info.message;
    element("session-approval-status").dataset.tone = info.tone;
    const allow = element("approval-allow");
    const deny = element("approval-deny");
    allow.disabled = busy;
    deny.disabled = busy;
    const progress = info.state === "confirming" ? "等待确认" : info.state === "submitting" ? "正在提交…" :
      info.state === "acknowledged" ? "已记录" : "请先核对状态";
    allow.textContent = busy ? progress : "允许一次";
    deny.textContent = busy ? progress : "拒绝";
  }
  renderDecisionTools(current);
  if (current === selection && client && follow && conversationVisible() && current.loaded) {
    followLatestMessages();
  } else {
    syncJumpLatest();
  }
}

async function refreshApprovalSummary(current, { recheck = false } = {}) {
  if (!current) return;
  if (!recheck && current.decisionRecheck) return false;
  const api = client, agentId = connection.agentId, generation = decisionGeneration;
  const revision = ++current.approvalRevision;
  try {
    const signal = current.controller.signal;
    const [approvals, clarifications] = await Promise.all([
      readApprovals(current, api),
      api ? api.clarifications(signal).catch((error) => {
        if (error instanceof RequestError && error.status === 401) throw error;
        return null;
      }) : [],
    ]);
    if (api !== client || current !== selection || generation !== decisionGeneration || revision !== current.approvalRevision) return false;
    if (recheck) {
      reconcileDecisions("approval", approvals, agentId);
      reconcileDecisions("clarification", clarifications, agentId);
    }
    current.approvals = approvals;
    current.clarifications = clarifications;
    renderApprovalSummary(current);
    renderClarificationSummary(current);
    if (current === selection) setSendState();
    if (!client) renderActivitySummary(current);
    return clarifications !== null;
  } catch (error) {
    if (current !== selection || revision !== current.approvalRevision) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    current.approvals = null;
    current.clarifications = null;
    renderApprovalSummary(current);
    renderClarificationSummary(current);
    return false;
  }
}

function notifySession(message, tone = "muted") {
  const notice = element("session-notice");
  notice.textContent = message || "";
  notice.dataset.tone = tone;
  notice.hidden = !notice.textContent;
}

function scopedClarifications(current) {
  const waiting = current.clarifications || [];
  if (!client) return waiting;
  const runIds = new Set(current.runs.map((run) => run.id));
  return waiting.filter((request) => runIds.has(request.runId));
}

function currentClarification() {
  return selection ? scopedClarifications(selection)[0] : undefined;
}

function clarificationName(question, index) {
  return question.qid || "q" + index;
}

function clarificationFields(question, index) {
  return [...element("clarification-questions").querySelectorAll(`[data-question-index="${index}"] [data-clarification-answer]`)];
}

function clarificationDraftKey(request, agentId = connection.agentId) {
  return JSON.stringify([agentId, request.id, request.revision, request.policyRevision, request.questions]);
}

function rememberClarificationDraft() {
  const request = renderedClarificationRequest;
  if (!request) return;
  if (decisionOperations.get(decisionKey("clarification", request, renderedClarificationAgent))?.state === "acknowledged") return;
  const values = request.questions.map((question, index) => ({
    skipped: Boolean(element("clarification-questions").querySelector(`[data-skip-question="${index}"]`)?.checked),
    fields: clarificationFields(question, index).map((field) => ({ value: field.value, checked: field.checked })),
  }));
  const key = clarificationDraftKey(request, renderedClarificationAgent);
  if (!clarificationDrafts.has(key) && clarificationDrafts.size >= 64) clarificationDrafts.delete(clarificationDrafts.keys().next().value);
  clarificationDrafts.set(key, values);
}

function renderClarificationQuestions(request) {
  const container = element("clarification-questions");
  const saved = clarificationDrafts.get(clarificationDraftKey(request));
  container.replaceChildren(...request.questions.map((question, index) => {
    const fieldset = child("fieldset", "", "clarification-question");
    fieldset.dataset.questionIndex = String(index);
    fieldset.append(child("legend", question.question || "请补充信息"));
    if (question.choices?.length) {
      const type = question.multiSelect ? "checkbox" : "radio";
      for (const choice of question.choices) {
        const label = child("label", "", "clarification-choice");
        const input = document.createElement("input");
        input.type = type;
        input.name = clarificationName(question, index);
        input.dataset.clarificationAnswer = "";
        input.value = choice;
        label.append(input, child("span", choice));
        fieldset.append(label);
      }
    } else {
      const input = document.createElement("textarea");
      input.name = clarificationName(question, index);
      input.dataset.clarificationAnswer = "";
      input.rows = 2;
      input.setAttribute("aria-label", question.question || "回答");
      fieldset.append(input);
    }
    const skipLabel = child("label", "", "clarification-choice clarification-skip-question");
    const skip = document.createElement("input"); skip.type = "checkbox"; skip.dataset.skipQuestion = String(index);
    skipLabel.append(skip, child("span", "跳过此题")); fieldset.append(skipLabel);
    const fields = [...fieldset.querySelectorAll("[data-clarification-answer]")];
    for (const [position, field] of fields.entries()) {
      const remembered = saved?.[index]?.fields[position];
      if (remembered) { field.value = remembered.value; field.checked = Boolean(remembered.checked); }
    }
    skip.checked = Boolean(saved?.[index]?.skipped);
    for (const field of fields) field.disabled = skip.checked;
    return fieldset;
  }));
}

function clarificationHasAnswer() {
  const request = renderedClarificationRequest;
  if (!request) return false;
  return request.questions.some((question, index) => {
    if (element("clarification-questions").querySelector(`[data-skip-question="${index}"]`)?.checked) return true;
    const fields = clarificationFields(question, index);
    return question.choices?.length ?
      fields.some((field) => field.checked) : fields.some((field) => field.value.trim());
  });
}

function updateClarificationSubmit() {
  const request = renderedClarificationRequest;
  const blocked = decisionInfo("clarification", request).blocked;
  for (const fieldset of element("clarification-questions").querySelectorAll("fieldset")) {
    fieldset.disabled = blocked;
    const skipped = fieldset.querySelector("[data-skip-question]")?.checked;
    for (const field of fieldset.querySelectorAll("[data-clarification-answer]")) field.disabled = Boolean(skipped);
  }
  element("clarification-submit").disabled = blocked || !clarificationHasAnswer();
  if (!blocked) rememberClarificationDraft();
}

function collectClarificationAnswers(request) {
  const answers = {};
  request.questions.forEach((question, index) => {
    const name = clarificationName(question, index);
    const fields = clarificationFields(question, index);
    if (element("clarification-questions").querySelector(`[data-skip-question="${index}"]`)?.checked) answers[name] = "";
    else if (!question.choices?.length) {
      const value = fields[0]?.value.trim();
      if (value) answers[name] = value;
    } else if (question.multiSelect) {
      const values = fields.filter((field) => field.checked).map((field) => field.value);
      if (values.length) answers[name] = JSON.stringify(values);
    } else {
      const selected = fields.find((field) => field.checked);
      if (selected) answers[name] = selected.value;
    }
  });
  return answers;
}

function renderClarificationSummary(current) {
  if (!current) return;
  const follow = isFollowingMessages();
  const panel = element("session-clarification");
  const scoped = scopedClarifications(current);
  const request = scoped[0];
  if (!request) {
    rememberClarificationDraft();
    panel.hidden = true;
    renderedClarification = "";
    renderedClarificationRequest = null;
    element("clarification-questions").replaceChildren();
    element("clarification-status").textContent = "";
    renderDecisionTools(current);
    syncJumpLatest();
    return;
  }
  panel.hidden = false;
  const expires = request.expiresAt ? formatDate(request.expiresAt, timeFormat) : "";
  element("session-clarification-scope").textContent = "请回答后继续" +
    (expires ? " · " + expires + " 前有效" : "") +
    (scoped.length > 1 ? " · 本会话还有 " + (scoped.length - 1) + " 项" : "");
  const key = clarificationDraftKey(request);
  if (key !== renderedClarification) {
    rememberClarificationDraft();
    renderedClarification = key;
    renderedClarificationRequest = request;
    renderedClarificationAgent = connection.agentId;
    renderClarificationQuestions(request);
    element("session-decisions").scrollTop = 0;
    element("clarification-status").textContent = "";
  }
  const info = decisionInfo("clarification", request);
  element("clarification-status").textContent = info.message;
  element("clarification-status").dataset.tone = info.tone;
  element("clarification-skip").disabled = info.blocked;
  element("clarification-submit").textContent = info.blocked ? "等待本次请求核对" : "提交回答";
  updateClarificationSubmit();
  renderDecisionTools(current);
  if (current === selection && client && follow && conversationVisible() && current.loaded) {
    followLatestMessages();
  } else {
    syncJumpLatest();
  }
}

async function submitClarification() {
  const request = currentClarification();
  if (!request || !client || decisionInfo("clarification", request).blocked) return;
  if (clarificationDraftKey(request) !== renderedClarification) {
    renderClarificationSummary(selection); return;
  }
  const answers = collectClarificationAnswers(request);
  if (!Object.keys(answers).length) {
    element("clarification-status").textContent = "请先回答或明确跳过至少一个问题。";
    return;
  }
  rememberClarificationDraft();
  await performDecision("clarification", request,
    (op) => op.api.respondClarification(op.request, answers, AbortSignal.timeout(15000)), "回答已提交。");
}

async function skipClarification() {
  const request = currentClarification();
  if (!request || !client || decisionInfo("clarification", request).blocked) return;
  rememberClarificationDraft();
  await performDecision("clarification", request,
    (op) => op.api.cancelClarification(op.request, "用户跳过了这次提问", AbortSignal.timeout(15000)), "已跳过这次提问。");
}

function currentApprovalRequest() {
  const waiting = selection?.approvals || [];
  if (!client) return waiting[0];
  const runIds = new Set((selection?.runs || []).map((run) => run.id));
  return waiting.find((request) => runIds.has(request.runId));
}

function confirmApproval(request, trigger = document.activeElement) {
  if (approvalDialog.open || approvalConfirm) return Promise.resolve(false);
  const label = approvalLabel(request);
  element("approval-dialog-summary").textContent = "将执行 " + label + "，只会这一次。";
  element("approval-dialog-scope").textContent = "空间：" + workspace.name + " · 运行：" + (request.runId || "未上报");
  element("approval-dialog-tool").textContent = label + (label === request.tool ? "" : " · " + request.tool);
  const payload = JSON.stringify(request.arguments ?? {}, null, 2);
  element("approval-dialog-arguments").textContent = payload.length > 4000 ? payload.slice(0, 4000) + "…" : payload;
  element("approval-dialog-error").textContent = "";
  element("approval-confirm").disabled = false;
  element("approval-cancel").disabled = false;
  return new Promise((resolve) => {
    approvalConfirm = resolve;
    showDialog(approvalDialog, trigger);
    element("approval-cancel").focus();
  });
}

function liveDecision(op) {
  return op.generation === decisionGeneration && decisionOperations.get(op.key) === op;
}

function decisionScopeCurrent(op) {
  return liveDecision(op) && op.api === client && op.sender === selection && op.agentId === connection.agentId;
}

function updateDecisionViews(op, refreshList = false) {
  if (!liveDecision(op) || op.agentId !== connection.agentId) return;
  if (selection) { renderApprovalSummary(selection); renderClarificationSummary(selection); }
  if (refreshList && page === "approvals") refreshWork("approvals");
}

async function settleRunAfterDecision(op) {
  const deadline = performance.now() + 20000;
  let state = "waiting_approval";
  while (decisionScopeCurrent(op) && performance.now() < deadline) {
    await new Promise((resolve) => setTimeout(resolve, 300));
    try {
      state = await op.api.run(op.request.runId, AbortSignal.timeout(8000));
    } catch {
      return "unavailable";
    }
    if (!decisionScopeCurrent(op)) return "unavailable";
    if (terminalRuns.has(state)) return state;
    if (state === "waiting_approval") {
      await refreshApprovalSummary(op.sender);
      if (!decisionScopeCurrent(op)) return "unavailable";
      const rows = op.kind === "approval" ? op.sender.approvals : op.sender.clarifications;
      if (Array.isArray(rows) && !rows.some((row) => row.id === op.request.id)) return state;
    }
  }
  return state;
}

async function performDecision(kind, request, submit, receipt, { confirm = false, api = client, trigger = document.activeElement } = {}) {
  if (!request || !api || api !== client || decisionInfo(kind, request).blocked) return { resolved: false };
  if (decisionOperations.size >= 256) {
    for (const [key, record] of decisionOperations) if (["acknowledged", "rejected"].includes(record.state)) decisionOperations.delete(key);
    if (decisionOperations.size >= 256) { notifySession("待核对的请求较多，请先核对既有决定状态。"); return { resolved: false }; }
  }
  const op = { key: decisionKey(kind, request), kind, request: structuredClone(request), api,
    sender: selection, agentId: connection.agentId, generation: decisionGeneration,
    trigger,
    state: confirm ? "confirming" : "submitting", message: confirm ? "请核对这一次审批。" : "正在提交本次决定…" };
  decisionOperations.set(op.key, op); updateDecisionViews(op);
  if (confirm && !(await confirmApproval(op.request, op.trigger))) {
    if (liveDecision(op)) { decisionOperations.delete(op.key); if (selection) renderApprovalSummary(selection); }
    requestAnimationFrame(() => {
      if (op.generation === decisionGeneration && op.api === client && op.sender === selection && op.trigger?.isConnected && !op.trigger.disabled) op.trigger.focus();
    });
    return { resolved: false };
  }
  if (!decisionScopeCurrent(op)) {
    if (liveDecision(op)) decisionOperations.delete(op.key);
    return { resolved: false };
  }
  op.state = "submitting"; op.message = "正在提交本次决定…"; updateDecisionViews(op);
  try {
    await submit(op);
  } catch (error) {
    if (!liveDecision(op)) return { resolved: false };
    if (error instanceof RequestError && error.status === 401 && op.api === client) {
      expireConnection(); return { resolved: false };
    }
    const code = error instanceof RequestError ? error.status : 0;
    op.state = [403, 404, 409, 410].includes(code) ? "stale" : code === 422 ? "rejected" : "uncertain";
    op.message = op.state === "stale" ? "请求或权限已变化，原提交不会重放。请核对待决定状态后重新审阅。" :
      op.state === "rejected" ? "输入未被接受，请核对字段后再提交；草稿仍保留。" :
      "本次提交结果未确认，已阻止再次提交。请先核对待决定状态；不会自动重发。";
    if (decisionScopeCurrent(op)) {
      if (op.sender?.runs.some((run) => run.id === op.request.runId)) notifySession(op.message, "warning");
      if (op.state === "stale") await refreshApprovalSummary(op.sender);
    }
    updateDecisionViews(op, true);
    return { resolved: false, message: op.message };
  }
  if (!liveDecision(op)) return { resolved: true, message: receipt };
  op.state = "acknowledged"; op.message = receipt;
  if (kind === "clarification") clarificationDrafts.delete(clarificationDraftKey(op.request, op.agentId));
  updateDecisionViews(op);
  const belongs = op.sender?.runs.some((run) => run.id === op.request.runId);
  if (decisionScopeCurrent(op) && belongs) notifySession(receipt);
  if (decisionScopeCurrent(op)) {
    try {
      const state = await settleRunAfterDecision(op);
      if (decisionScopeCurrent(op)) {
        if (belongs) await loadConversation(op.sender);
        const read = await refreshApprovalSummary(op.sender);
        if (state === "unavailable" || read === false) {
          op.message = receipt + " 后续回读未完成，请核对进度；不会再次提交。";
          if (belongs) notifySession(op.message, "warning");
        }
      }
    } catch (error) {
      if (decisionScopeCurrent(op)) {
        if (error instanceof RequestError && error.status === 401) expireConnection();
        else { op.message = receipt + " 后续回读未完成，请核对进度。"; if (belongs) notifySession(op.message, "warning"); }
      }
    }
  }
  updateDecisionViews(op, true);
  return { resolved: true, message: op.message };
}

async function recheckDecisions() {
  const sender = selection, api = client;
  if (!sender || !api) return;
  if (sender.decisionRecheck) return;
  sender.decisionRecheck = true;
  element("decision-recheck").disabled = true;
  element("decision-refresh-status").textContent = "正在核对待决定状态…";
  try {
    const read = await refreshApprovalSummary(sender, { recheck: true });
    if (sender !== selection || api !== client) return;
    const message = read ? "已核对待决定列表。仍待决定的请求可审阅后显式提交；已消失的请求请查看原回合进度。" :
      "暂时无法完整核对，原提交状态保留，请稍后重读。";
    element("decision-refresh-status").textContent = message;
    notifySession(message, read ? "muted" : "warning");
    if (page === "approvals") refreshWork("approvals");
    await refreshActivitySummary(sender).catch(() => {});
  } finally {
    sender.decisionRecheck = false;
    if (sender === selection && api === client) element("decision-recheck").disabled = false;
  }
}

async function decideApproval(request, allowed, api = client, trigger = document.activeElement) {
  if (!request) return { resolved: false };
  if (!client) {
    demoApprovalResolved = true;
    notifySession(allowed ? "演示中已记录这次允许。" : "演示中已记录这次拒绝。");
    renderApprovalSummary(selection);
    return { resolved: true };
  }
  return performDecision("approval", request, (op) => op.api.decide(op.request, allowed, AbortSignal.timeout(15000)),
    allowed ? "已记录这次允许。" : "已记录这次拒绝。", { confirm: allowed, api, trigger });
}

const activeRunStates = new Set(["queued", "running", "waiting_approval", "cancelling"]);

function activeRun(current = selection) {
  if (!current?.runs) return undefined;
  return [...current.runs].reverse().find((run) => activeRunStates.has(run.state));
}

function renderStopControl() {
  const button = element("stop");
  const run = activeRun();
  const stopping = Boolean(run && stoppingRun === run.id);
  button.hidden = !run || !client;
  button.disabled = !run || !client || stopping || run.state === "cancelling";
  button.textContent = stopping || run?.state === "cancelling" ? "正在停止…" : "停止";
  button.setAttribute("aria-label", run ? "停止这次运行" : "停止");
}

async function stopRun() {
  const current = selection;
  const run = activeRun(current);
  const api = client;
  if (!api || !run || stoppingRun) return;
  stoppingRun = run.id;
  renderStopControl();
  setSendState("正在停止…");
  let state = run.state;
  try {
    await api.cancel(run.id, AbortSignal.timeout(12000));
    const deadline = performance.now() + 15000;
    while (api === client && current === selection && !terminalRuns.has(state) && performance.now() < deadline) {
      await new Promise((resolve) => setTimeout(resolve, 350));
      state = await api.run(run.id, AbortSignal.timeout(8000));
      if (api !== client || current !== selection) return;
      setSendState(terminalRuns.has(state) ? "" : (runLabels[state] || "正在停止…"));
    }
    if (api !== client || current !== selection) return;
    notifySession(terminalRuns.has(state) ? "已停止。" : "停止请求已提交，稍后确认终态。");
    setSendState("");
    if (current === selection) {
      try {
        await loadConversation(current);
      } catch (error) {
        if (error instanceof RequestError && error.status === 401) expireConnection();
      }
    }
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    await refreshActivitySummary(current).catch(() => {});
    notifySession("停止请求没有完成。已重新读取运行状态。");
    if (current === selection) setSendState("");
  } finally {
    stoppingRun = null;
    renderStopControl();
  }
}

function renderReviseButton() {
  const button = element("revise-goal");
  const ticket = selection?.ticket;
  button.hidden = !(client && ticket?.id && selection?.id === workspace.mainId &&
    !selection.ticketActive && !sending && !reviseBusy);
}

function renderCoordination(snapshot) {
  const ticket = snapshot?.ticket;
  if (selection) {
    selection.ticket = ticket?.id ? ticket : null;
    const ticketTasks = Array.isArray(snapshot?.workers) ? snapshot.workers : [];
    selection.ticketActive = ticketTasks.some((worker) => worker.kind === "ticket" &&
      ["queued", "running", "waiting_peer", "waiting_approval", "cancelling"].includes(worker.state));
  }
  const label = element("session-ticket");
  label.textContent = ticket?.id ? "Ticket " + ticket.id.slice(0, 8) +
    (Number.isInteger(ticket.version) ? " · 目标 v" + ticket.version : "") : "";
  const workers = element("worker-total");
  const tasks = element("task-total");
  workers.hidden = !snapshot?.workers?.length;
  tasks.hidden = !snapshot?.tasks?.length;
  if (!workers.hidden) workers.textContent = snapshot.workers.length + " 个 Worker";
  if (!tasks.hidden) tasks.textContent = snapshot.tasks.length + " 项任务";
  element("session-work-meta").hidden = workers.hidden && tasks.hidden;
  renderReviseButton();
}

function stopTicketPoll() {
  clearTimeout(ticketTimer);
  ticketTimer = undefined;
  ticketPollUntil = 0;
  ticketTailUntil = 0;
}

function scheduleTicketPoll(current, coordination) {
  if (!client || !coordination || !workspace.workflow?.enabled || current.id !== workspace.mainId) {
    stopTicketPoll();
    return;
  }
  if (ticketPollUntil === -1) return;
  const tasks = Array.isArray(coordination.workers) ?
    coordination.workers.filter((worker) => worker.kind === "ticket") : [];
  const active = tasks.some((task) =>
    ["queued", "running", "waiting_peer", "waiting_approval", "cancelling"].includes(task.state)) ||
    (Boolean(coordination.ticket) && tasks.length === 0);
  if (!active) {
    const version = Number.isInteger(coordination.ticket?.version) ? coordination.ticket.version : null;
    const delivered = version !== null && Number.isInteger(current.deliveryVersion) &&
      current.deliveryVersion >= version;
    if (version !== null && !delivered) {
      if (!ticketTailUntil) ticketTailUntil = performance.now() + 12000;
      if (performance.now() >= ticketTailUntil) {
        ticketTailUntil = 0;
        ticketPollUntil = 0;
        return;
      }
      if (ticketTimer) return;
      ticketTimer = setTimeout(() => {
        ticketTimer = undefined;
        if (client && current === selection) void loadConversation(current);
        else stopTicketPoll();
      }, 800);
      return;
    }
    ticketTailUntil = 0;
    if (ticketTimer) return;
    ticketPollUntil = 0;
    return;
  }
  ticketTailUntil = 0;
  if (ticketTimer) return;
  if (!ticketPollUntil) ticketPollUntil = performance.now() + 120000;
  if (performance.now() >= ticketPollUntil) {
    ticketPollUntil = -1;
    return;
  }
  ticketTimer = setTimeout(() => {
    ticketTimer = undefined;
    if (client && current === selection) void loadConversation(current);
    else stopTicketPoll();
  }, 2000);
}

async function refreshActivitySummary(current) {
  if (!current) return;
  const revision = ++current.activityRevision;
  const api = client;
  const isExample = current.id === demoWorkspace.mainId;
  let rows;
  try {
    rows = api ? await api.runs(current.id, current.controller.signal) : isExample ? demoWork.activity : [];
  } catch (error) {
    if (error instanceof RequestError && error.status === 401) expireConnection();
    throw error;
  }
  if (current !== selection || revision !== current.activityRevision) return;
  current.runs = rows;
  renderApprovalSummary(current);
  renderClarificationSummary(current);
  renderActivitySummary(current);
  let coordination = null;
  if (api) {
    try {
      coordination = await api.coordination(current.id, rows.at(-1), current.controller.signal);
    } catch (error) {
      if (error instanceof RequestError && error.status === 401) expireConnection();
      coordination = null;
    }
  } else if (isExample) {
    coordination = demoWork;
  }
  if (current === selection && revision === current.activityRevision) {
    renderCoordination(coordination);
    scheduleTicketPoll(current, coordination);
  }
}

function renderArtifactChoices(current) {
  element("artifact-list").replaceChildren(...current.artifacts.map((artifact) =>
    buttonRow(artifact.name, () => void showArtifact(current, artifact, true, true), current.artifactId === artifact.id)));
  element("artifact-empty").hidden = current.artifacts.length > 0;
}

function artifactKey(current, artifact) {
  return current.id + "\u0000" + artifact.id + "\u0000" + String(artifact.version ?? "");
}

function focusArtifactChoice() {
  element("artifact-list").querySelector('[aria-pressed="true"]')?.focus({ preventScroll: true });
}

function showArtifact(current, artifact, keepFocus = false, retry = false) {
  if (current !== selection) return Promise.resolve(false);
  const key = artifactKey(current, artifact);
  const version = artifact.version ?? null;
  if (current.artifactId === artifact.id && current.artifactVersion === version &&
      current.content !== null) {
    artifactSelections.set(current.id, artifact.id);
    if (keepFocus) focusArtifactChoice();
    return Promise.resolve(true);
  }
  if (!retry && current.artifactFailure === key) return Promise.resolve(false);
  if (artifactRequest?.current === current && artifactRequest.key === key &&
      !artifactRequest.controller.signal.aborted) {
    if (keepFocus) focusArtifactChoice();
    return artifactRequest.promise;
  }
  artifactRequest?.controller.abort();
  const request = { current, key, controller: new AbortController() };
  artifactRequest = request;
  current.artifactId = artifact.id;
  current.artifactVersion = version;
  current.content = null;
  current.artifactFailure = null;
  artifactSelections.set(current.id, artifact.id);
  renderArtifactChoices(current);
  if (keepFocus) focusArtifactChoice();
  element("artifact-preview").hidden = true;
  element("artifacts-status").textContent = "正在打开产物…";
  request.promise = (async () => {
    try {
      const content = client ? await client.artifact(current.id, artifact.id, request.controller.signal) :
        demoContents[artifact.id];
      if (current !== selection || request !== artifactRequest || request.controller.signal.aborted) return false;
      current.content = content;
      element("artifact-title").textContent = artifact.name;
      element("artifact-meta").textContent = artifact.version ? "版本 " + artifact.version : "";
      element("artifact-meta").hidden = !element("artifact-meta").textContent;
      element("artifact-body").textContent = content.length > 920 ? content.slice(0, 920) + "…" : content;
      element("artifact-preview").hidden = false;
      element("revoke-artifact").hidden = !client;
      void refreshArtifactShares();
      element("artifacts-status").textContent = "";
      return true;
    } catch (error) {
      if (current === selection && request === artifactRequest && !request.controller.signal.aborted) {
        if (error instanceof RequestError && error.status === 401) {
          expireConnection();
          return false;
        }
        current.artifactFailure = key;
        element("artifacts-status").textContent = "暂时打不开这份产物。可以再选一次试试。";
      }
      return false;
    } finally {
      if (artifactRequest === request) artifactRequest = undefined;
    }
  })();
  return request.promise;
}

async function exportSessionTranscript(session) {
  const api = client;
  const status = element("composer-status");
  let complete = !api;
  let rows = demoThreads[session.id] ?? [];
  if (api) {
    const pages = [];
    let before = null;
    let erasureCount = null;
    status.textContent = "正在读取会话历史…";
    try {
      do {
        const page = await api.messagePage(session.id, { before, erasureCount }, AbortSignal.timeout(15000));
        if (api !== client) return;
        if (page.nextBefore !== null && before !== null && page.nextBefore >= before) {
          throw new ProtocolError("message_cursor");
        }
        before = page.nextBefore;
        erasureCount = page.erasureCount;
        pages.push(page.items);
      } while (before !== null);
      complete = Number.isInteger(erasureCount);
      rows = pages.reverse().flat();
    } catch (error) {
      if (api !== client) return;
      if (error instanceof RequestError && error.status === 401) expireConnection();
      else status.textContent = error instanceof RequestError && error.status === 409
        ? "导出期间会话记录有擦除，请重新导出。"
        : "暂时读不到这段会话，稍后再试导出。";
      return;
    }
  }
  if (!rows.length) {
    element("composer-status").textContent = "还没有可导出的对话。";
    return;
  }
  const title = (session.title || "").trim() || "对话";
  const scope = complete ? "导出全部 " + rows.length + " 条可读取消息。" :
    "导出当前实例返回的 " + rows.length + " 条消息。当前实例没有提供完整历史读取。";
  const lines = ["# " + title, "", scope, ""];
  for (const row of rows) {
    const when = row.at ? formatDate(row.at, timeFormat) : "";
    const who = row.role === "user" ? (ownerDisplayName || "你") : "Agent";
    lines.push("## " + who + (when ? " · " + when : ""), "", row.text || "", "");
  }
  const base = title.replace(/[\\/:*?"<>|]+/g, "-").slice(0, 80) || "对话";
  const blob = new Blob([lines.join("\n")], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = base + ".md";
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  status.textContent = "已开始导出。" + scope;
}

function syncMessageHistory(current, notice) {
  const button = element("thread-history-more");
  const status = element("thread-history-status");
  if (notice !== undefined) status.textContent = notice;
  button.hidden = !current?.historyBefore;
  button.disabled = Boolean(current?.historyBusy);
  element("thread-history").hidden = button.hidden && !status.textContent;
}

async function loadEarlierMessages() {
  const current = selection;
  const api = client;
  const before = current?.historyBefore;
  if (!api || !before || current.historyBusy) return;
  current.historyBusy = true;
  syncMessageHistory(current, "正在读取更早消息…");
  try {
    const page = await api.messagePage(current.id, {
      before, erasureCount: current.historyErasureCount,
    }, current.controller.signal);
    if (current !== selection || api !== client || before !== current.historyBefore) return;
    current.olderRows = [...page.items, ...current.olderRows];
    current.historyBefore = page.nextBefore;
    current.historyLoaded = true;
    current.rows = [...current.olderRows, ...current.latestRows];
    const previousHeight = messages.scrollHeight;
    const previousTop = messages.scrollTop;
    renderMessages(current.rows, false);
    messages.scrollTop = previousTop + messages.scrollHeight - previousHeight;
    syncMessageHistory(current, page.nextBefore ? "" : "已读到会话开头。");
  } catch (error) {
    if (current !== selection || api !== client) return;
    if (error instanceof RequestError && error.status === 401) expireConnection();
    else if (error instanceof RequestError && error.status === 409) {
      current.olderRows = [];
      current.latestRows = [];
      current.rows = [];
      current.historyLoaded = false;
      current.historyBefore = null;
      renderMessages([], false);
      syncMessageHistory(current, "历史有擦除，正在重新读取。");
      await loadConversation(current).catch(() => syncMessageHistory(current, "暂时读不到会话历史。"));
    } else syncMessageHistory(current, "暂时无法读取更早记录。");
  } finally {
    current.historyBusy = false;
    if (current === selection) syncMessageHistory(current);
  }
}
element("thread-history-more").addEventListener("click", () => void loadEarlierMessages());

async function loadConversation(current, follow = false) {
  const revision = ++current.loadRevision;
  const api = client;
  const latest = api ? await api.messagePage(current.id, {}, current.controller.signal) :
    { items: demoThreads[current.id] ?? [], nextBefore: null, erasureCount: null };
  if (current !== selection || api !== client || revision !== current.loadRevision) return;
  const newBoundary = latest.items[0]?.sequence;
  const priorEnd = current.latestRows.at(-1)?.sequence;
  const sameHistory = latest.erasureCount === current.historyErasureCount;
  if (current.historyLoaded && sameHistory && Number.isInteger(newBoundary) && priorEnd >= newBoundary) {
    current.olderRows.push(...current.latestRows.filter((row) => row.sequence < newBoundary));
  } else {
    current.olderRows = [];
    current.historyLoaded = false;
    current.historyBefore = latest.nextBefore;
  }
  current.latestRows = latest.items;
  current.historyErasureCount = latest.erasureCount;
  syncMessageHistory(current, !sameHistory || latest.nextBefore ? "" : undefined);
  const rows = [...current.olderRows, ...current.latestRows];
  messages.removeAttribute("aria-busy");
  const firstLoad = !current.loaded;
  const visible = conversationVisible();
  const saved = firstLoad && visible ? positions.get(current.id) : undefined;
  const nearEnd = isFollowingMessages();
  const changed = !current.rows || rows.length !== current.rows.length ||
    rows.some((row, index) => {
      const previous = current.rows[index];
      return row.id !== previous.id || row.role !== previous.role || row.text !== previous.text ||
        row.at !== previous.at || row.runId !== previous.runId;
    });
  current.rows = rows;
  current.loaded = true;
  if (changed) {
    const followNow = visible && (saved?.following ?? (Boolean(client) && (follow || (!firstLoad && nearEnd))));
    renderMessages(rows, followNow, saved?.top);
  }
  rememberReadingPosition();
  syncJumpLatest();
  void refreshApprovalSummary(current);
  void refreshActivitySummary(current).catch(() => {
    // The conversation remains readable when its supplemental work history is unavailable.
  });
  let reports;
  const deliveries = client ? current.latestRows.filter((row) => row.delivery) : [];
  if (client) {
    // The latest OmniWeave delivery owns the session's artifact set. A newer
    // goal version can drop or revoke an artifact; old deliveries must not keep
    // its body on screen.
    current.deliveryVersion = deliveries.length ? deliveries.at(-1).deliveryVersion ?? null : null;
    if (revisionAwaiting && revisionAwaiting.sessionId === current.id &&
        Number.isInteger(current.deliveryVersion) && current.deliveryVersion >= revisionAwaiting.version) {
      const delivered = current.deliveryVersion;
      revisionAwaiting = null;
      if (current === selection) notifySession("第 " + delivered + " 版已交付。");
    }
    reports = deliveries.length ? [...deliveries.at(-1).artifacts] : [];
  } else {
    const latest = new Map();
    for (const row of [...rows].reverse()) {
      for (const report of row.artifacts) {
        if (!latest.has(report.id)) latest.set(report.id, report);
      }
    }
    reports = [...latest.values()];
  }
  if (reports.length !== current.artifacts.length ||
      reports.some((report, index) => report.id !== current.artifacts[index].id ||
        report.version !== current.artifacts[index].version || report.name !== current.artifacts[index].name)) {
    current.artifacts = reports;
    renderArtifactChoices(current);
    if (page === "files") refreshWork(page);
  }
  element("artifact-empty").hidden = reports.length > 0;
  const preferred = reports.find((report) => report.id === current.artifactId) ?? reports[0];
  if (!preferred) {
    artifactRequest?.controller.abort();
    artifactRequest = undefined;
    current.content = null;
    current.artifactVersion = null;
    current.artifactFailure = null;
    artifactSelections.delete(current.id);
    element("artifact-preview").hidden = true;
    element("artifact-title").textContent = "";
    element("artifact-meta").textContent = "";
    element("artifact-body").textContent = "";
    element("artifacts-status").textContent = "";
  } else if (preferred.id !== current.artifactId ||
      (preferred.version ?? null) !== current.artifactVersion || current.content === null) {
    void showArtifact(current, preferred);
  }
}

function renderWorkflowBanner() {
  const enabled = isReady() && Boolean(client) && workspace.workflow?.enabled === true && !workspace.mainId;
  element("workflow-banner").hidden = !enabled;
  if (!enabled) return;
  const button = element("bind-main-session");
  button.textContent = selection?.id ? "把当前会话设为主会话" : "新建主会话并绑定";
  button.disabled = bindingBusy;
}

async function bindCurrentSession() {
  const api = client;
  if (!api || bindingBusy) return;
  const current = selection;
  const requested = current?.id || null;
  const button = element("bind-main-session");
  const previousLabel = button.textContent;
  bindingBusy = true;
  button.textContent = "正在绑定…";
  renderWorkflowBanner();
  try {
    const bound = await api.bindMainSession(requested, AbortSignal.timeout(15000));
    if (api !== client) return;
    workspace = { ...workspace, mainId: bound, canStart: false, workflow: { enabled: true, bound: true } };
    if (current?.id === bound) {
      renderSessions();
      void loadConversation(current);
      setSendState();
    } else {
      let sessions = workspace.sessions;
      try {
        const fresh = await api.sessions(AbortSignal.timeout(8000));
        if (api === client) sessions = fresh;
      } catch {
        // The binding response is authoritative; the list catches up on the next read.
      }
      if (api !== client) return;
      if (!sessions.some((session) => session.id === bound)) {
        sessions = [{ id: bound, title: "主会话", at: "" }, ...sessions];
      }
      workspace = { ...workspace, sessions };
      openSession(sessions.find((session) => session.id === bound));
    }
    notifySession("已绑定主会话。");
    renderWorkflowBanner();
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    if (error instanceof RequestError && error.status === 409) {
      notifySession("实例没有开启协作模式，暂时不能绑定主会话。");
    } else if (error instanceof RequestError && (error.status === 403 || error.status === 404)) {
      notifySession("这个会话不能作为主会话。可以换一个会话再试。");
    } else {
      notifySession("主会话没有绑定。可以再试一次。");
    }
  } finally {
    bindingBusy = false;
    button.textContent = previousLabel;
    renderWorkflowBanner();
  }
}

function renderModelBanner() {
  const ready = isReady() && Boolean(client);
  element("model-banner").hidden = !(ready && connection.model?.ready === false);
  renderWorkflowBanner();
}

/** The dock's per-turn picks travel with the turn, not with the session. */
function turnPicks() {
  const mode = element("chat-mode").value;
  const skillIds = [...element("skill-turn").selectedOptions].map((option) => option.value).filter(Boolean);
  const imageIds = (imageDrafts.get(selection ? selection.id : "") || [])
    .map((image) => image.objectId).filter(Boolean);
  return { mode: mode || null, skillIds, imageIds };
}

const imageByteFormat = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 0 });

/** 渲染「更多」面板里的待附加图片 chips：只显示尺寸与字节数，不显示内容。 */
function renderImageDrafts() {
  const host = element("image-drafts");
  if (!host) return;
  const rows = imageDrafts.get(selection ? selection.id : "") || [];
  host.replaceChildren(...rows.map((image, index) => {
    const item = child("span", "", "image-draft");
    item.setAttribute("role", "listitem");
    item.append(child("span",
      `图片 ${image.width || "?"} × ${image.height || "?"} · ${imageByteFormat.format(image.bytes || 0)} 字节 · 已登记，待附加`,
      "image-draft-text"));
    const remove = child("button", "移除", "text-button image-draft-remove");
    remove.type = "button";
    remove.setAttribute("aria-label", "移除待附加图片");
    remove.addEventListener("click", () => {
      const current = imageDrafts.get(selection ? selection.id : "") || [];
      current.splice(index, 1);
      renderImageDrafts();
    });
    item.append(remove);
    return item;
  }));
  host.hidden = rows.length === 0;
}

const IMAGE_LIMIT = 4;
const IMAGE_MAX_BYTES = 16 * 1024 * 1024;
const IMAGE_LIMIT_MESSAGE = "每条消息最多 4 张图片，先发送或移除再附加。";

function storeImageDraft(key, image) {
  const rows = imageDrafts.get(key) || [];
  if (rows.some((row) => row.objectId === image.objectId)) return "duplicate";
  if (rows.length >= IMAGE_LIMIT) return "full";
  imageDrafts.set(key, [...rows, image]);
  renderImageDrafts();
  return "added";
}

function queueKey() {
  return selection ? selection.id : "";
}

/** 网络类失败时把这条消息存进本地队列：原文本、原档位、原图片、原幂等键。 */
function enqueueSend(senderId, pending) {
  const items = sendQueue.get(senderId) || [];
  if (items.length >= QUEUE_LIMIT) {
    element("composer-status").textContent =
      "本地队列已满（20 条），先发送或移除部分再试。";
    return;
  }
  const picks = pending.picks || {};
  items.push({
    id: crypto.randomUUID(),
    text: String(pending.text || "").slice(0, QUEUE_TEXT_LIMIT),
    mode: picks.mode || null,
    imageIds: Array.isArray(picks.imageIds) ? picks.imageIds.slice(0, IMAGE_LIMIT) : [],
    key: pending.key,
    state: "pending",
    error: "",
  });
  sendQueue.set(senderId, items);
  renderQueue();
}

/** 幂等键已确认提交（无论手动还是队列重发）：清掉队列里同键条目，避免同一条消息挂两处。 */
function settleSentKey(senderId, key) {
  if (!key) return;
  const items = sendQueue.get(senderId) || [];
  const kept = items.filter((row) => row.key !== key);
  if (kept.length !== items.length) {
    sendQueue.set(senderId, kept);
    renderQueue();
  }
}

function renderQueue() {
  const strip = element("queue-strip");
  if (!strip) return;
  const items = sendQueue.get(queueKey()) || [];
  strip.hidden = items.length === 0;
  element("queue-count").textContent =
    `输入队列 · ${items.length} 条（本地草稿，未提交）`;
  const head = items[0];
  const blocked = head?.state === "failed";
  const send = element("queue-send");
  send.textContent = blocked ? "队列已阻塞" : queueSending ? "发送中…" : "发送下一条";
  send.disabled = !client || queueSending || blocked || (sending && sendingSelection === selection);
  send.title = !client ? "尚未连接实例；重连后再发送队列里的内容" :
    send.disabled && !blocked ?
    "当前运行尚未结束；结束后再发送下一条（输入已保存在本地队列）" : "";
  const list = element("queue-list");
  list.replaceChildren(...items.map((item, index) => {
    const row = child("div", "", "queue-item");
    row.dataset.state = item.state;
    row.append(child("span", String(index + 1), "queue-order"));
    const preview = item.text.length > 80 ? item.text.slice(0, 77) + "…" : item.text;
    const attached = item.imageIds?.length ? ` · 附 ${item.imageIds.length} 图` : "";
    row.append(child("span", (index === 0 && blocked ? "（阻塞）" : "") + preview + attached, "queue-text"));
    row.append(child("span",
      item.state === "failed" ? "发送失败" : item.state === "sending" ? "发送中" : "待发送",
      "queue-state"));
    const acts = child("span", "", "queue-acts");
    if (item.state === "failed") {
      const retry = child("button", "重试", "text-button");
      retry.type = "button";
      retry.addEventListener("click", () => {
        item.state = "pending";
        item.error = "";
        renderQueue();
        void sendQueuedHead();
      });
      acts.append(retry);
    }
    const edit = child("button", "放回输入框", "text-button");
    edit.type = "button";
    edit.addEventListener("click", () => {
      const current = sendQueue.get(queueKey()) || [];
      const node = current.find((row) => row.id === item.id);
      if (node) draft.value = node.text;
      sendQueue.set(queueKey(), current.filter((row) => row.id !== item.id));
      renderQueue();
      setSendState();
      draft.focus();
    });
    const remove = child("button", "移除", "text-button");
    remove.type = "button";
    remove.addEventListener("click", () => {
      sendQueue.set(queueKey(), (sendQueue.get(queueKey()) || []).filter((row) => row.id !== item.id));
      renderQueue();
      setSendState();
    });
    acts.append(edit, remove);
    row.append(acts);
    if (item.error) row.append(child("p", item.error, "queue-error"));
    return row;
  }));
}

/** 显式发送队首：复用原幂等键与原图片；成功移除，失败由 transmitTurn 标回队列。 */
async function sendQueuedHead() {
  const items = sendQueue.get(queueKey()) || [];
  const head = items[0];
  if (!client || !head || queueSending || (sending && sendingSelection === selection)) return;
  queueSending = true;
  head.state = "sending";
  renderQueue();
  const senderId = queueKey();
  const sender = selection;
  const pending = {
    id: senderId,
    text: head.text,
    key: head.key,
    goalUpdate: null,
    picks: { mode: head.mode || null, skillIds: [], imageIds: head.imageIds || [] },
    queuedId: head.id,
  };
  try {
    await transmitTurn(client, sender, pending, { clearDraft: false });
    if (selection && queueKey() === senderId) {
      sendQueue.set(senderId, (sendQueue.get(senderId) || []).filter((row) => row.id !== head.id));
      // 随这条消息提交过的图片从附件草稿区移除；入队后新附加的图片保留原处。
      if (head.imageIds?.length) {
        const rows = (imageDrafts.get(senderId) || [])
          .filter((image) => !head.imageIds.includes(image.objectId));
        imageDrafts.set(senderId, rows);
        renderImageDrafts();
      }
    }
  } catch {
    // transmitTurn 已更新队列条目状态与提示；这里不再重复处理。
  } finally {
    queueSending = false;
    renderQueue();
    setSendState();
  }
}

async function addImageDraft(file) {
  const api = client;
  const key = selection?.id || "";
  if (!api) return;
  if ((imageDrafts.get(key) || []).length >= IMAGE_LIMIT) {
    element("composer-status").textContent = IMAGE_LIMIT_MESSAGE;
    return;
  }
  if (file.size > IMAGE_MAX_BYTES) {
    element("composer-status").textContent = "图片超过 16 MiB 上限，压缩后再试。";
    return;
  }
  element("composer-status").textContent = "正在校验并登记图片…";
  try {
    const record = await api.uploadImage(file, AbortSignal.timeout(35000));
    if (api !== client) return;
    const objectId = typeof record.object_id === "string" && record.object_id ? record.object_id
      : typeof record.id === "string" ? record.id : "";
    if (!objectId) throw new Error("image_record");
    const target = key || workspace.mainId || "";
    const result = storeImageDraft(target, {
      objectId,
      width: Number(record.width) || 0,
      height: Number(record.height) || 0,
      bytes: Number(record.bytes) || file.size,
    });
    if (target === (selection?.id || "")) {
      element("composer-status").textContent = result === "full" ? IMAGE_LIMIT_MESSAGE
        : result === "duplicate" ? "这张图片已经在草稿里。" : "图片已登记，随下一条消息附加。";
    }
  } catch (error) {
    if (api !== client || (key || workspace.mainId || "") !== (selection?.id || "")) return;
    const status = error instanceof RequestError ? error.status : 0;
    element("composer-status").textContent =
      status === 413 ? "图片超过实例的 16 MiB 上限。"
        : status === 408 ? "图片登记超时，请重试。"
          : status === 503 ? "实例暂不接受图片上传（上传位已满或能力未启用）。"
            : "图片没有登记成功，请重试。";
  }
}

let skillLoadToken = 0;

async function loadTurnSkills() {
  const select = element("skill-turn");
  const status = element("skill-turn-status");
  const token = ++skillLoadToken;
  if (!client) {
    select.replaceChildren();
    status.textContent = "连接实例后可选本轮技能。";
    return;
  }
  status.textContent = "正在读取技能…";
  const api = client;
  try {
    const rows = await api.availableSkills(AbortSignal.timeout(10000));
    if (token !== skillLoadToken || api !== client) return;
    const chosen = new Set([...select.selectedOptions].map((option) => option.value));
    select.replaceChildren(...rows.map((row) => {
      const option = child("option", row.name);
      option.value = row.id;
      option.title = row.description || row.name;
      option.selected = chosen.has(row.id);
      return option;
    }));
    status.textContent = rows.length ? "最多选 4 个；不选则按空间设置。" : "这个空间还没有启用的技能。";
  } catch (error) {
    if (token !== skillLoadToken || api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    select.replaceChildren();
    status.textContent = "暂时读不到技能，可稍后再展开。";
  }
}

function setSendState(status) {
  const current = selection;
  const ready = isReady();
  const model = Boolean(client) && connection.model?.ready === false;
  const unbound = Boolean(client) && workspace.workflow?.enabled === true && !workspace.mainId;
  const historical = Boolean(current) &&
    (current.id !== workspace.mainId || (!current.id && !workspace.canStart));
  const busy = Boolean(current) && sending && sendingSelection === current;
  draft.disabled = !ready || !current || historical || busy || unbound;
  send.disabled = !ready || !current || historical || busy || !draft.value.trim() || model || unbound;
  element("chat-mode").disabled = draft.disabled;
  element("image-file").disabled = draft.disabled;
  element("skill-turn").disabled = draft.disabled || !client;
  element("skill-turn-clear").disabled = element("skill-turn").disabled;
  element("dock-more").disabled = !ready;
  element("dock-tools").disabled = !ready;
  element("send-label").textContent = client ? "发送" : "保存草稿";
  let message = status ?? "";
  if (!message) {
    const run = activeRun(current);
    const awaiting = Boolean(client) && Boolean(current) && scopedClarifications(current).length > 0;
    if (!ready) message = "";
    else if (busy) message = "正在发送…";
    else if (unbound) message = "协作模式已开启，但还没有绑定主会话。";
    else if (model) message = "";
    else if (awaiting) message = "正在等待你的回答。";
    else if (run?.state === "waiting_approval") message = "正在等待你的决定。";
    else if (stoppingRun || run?.state === "cancelling") message = "正在停止…";
    else if (run) message = "正在处理，可继续输入或停止。";
    else if (historical) message = workspace.mainId ? "你可以在主会话里继续交谈。" : "请先在实例中选定主会话。";
    else if (!client) message = "草稿保留在此页";
    // 入队反馈由当前会话的队列状态推导：迟到的会话/活动回读重渲染后仍然如实保留，
    // 只有队列清空或另有明确状态时才消失。
    else if (current && (sendQueue.get(current.id) || []).length) message = "发送结果待确认。已存入本地队列，恢复后可显式重发。";
  }
  element("composer-status").textContent = message;
  renderModelBanner();
  renderStopControl();
  renderReviseButton();
}

function openSession(session) {
  element("decision-refresh-status").textContent = "";
  element("decision-recheck").disabled = false;
  if (!isReady()) return;
  closeRuntimeTools();
  stopTicketPoll();
  if (element("revise-dialog").open) element("revise-dialog").close();
  notifySession("");
  demoApprovalResolved = false;
  rememberClarificationDraft();
  if (approvalDialog.open) approvalDialog.close();
  renderedClarification = "";
  renderedClarificationRequest = null;
  element("session-clarification").hidden = true;
  element("clarification-questions").replaceChildren();
  element("clarification-status").textContent = "";
  if (selection) {
    drafts.set(selection.id, draft.value);
    rememberReadingPosition();
    selection.controller.abort();
  }
  artifactRequest?.controller.abort();
  artifactRequest = undefined;
  messageEmpty.textContent = "在下方写一条消息，开始会话。";
  messages.removeAttribute("aria-busy");
  if (session?.id && (session.id === workspace.mainId || !workspace.mainId)) {
    // 主会话：发送前排在临时键（会话还没创建）下的条目与附件草稿归到当前主会话名下。
    const stranded = sendQueue.get("") || [];
    if (stranded.length) {
      sendQueue.set(session.id, [...(sendQueue.get(session.id) || []), ...stranded]);
      sendQueue.delete("");
    }
    const images = imageDrafts.get("") || [];
    if (images.length) {
      imageDrafts.set(session.id, [...(imageDrafts.get(session.id) || []), ...images]);
      imageDrafts.delete("");
    }
  }
  const requested = selection = {
    id: session?.id || "",
    controller: new AbortController(),
    artifactId: artifactSelections.get(session?.id || "") || "",
    artifactVersion: null,
    artifactFailure: null,
    artifacts: [],
    content: null,
    loaded: false,
    latestRows: [],
    olderRows: [],
    historyBefore: null,
    historyErasureCount: null,
    historyLoaded: false,
    historyBusy: false,
    activityRevision: 0,
    approvalRevision: 0,
    runs: [],
    chains: new Map(),
    approvals: null,
    clarifications: null,
    ticket: null,
    ticketActive: false,
    deliveryVersion: null,
    loadRevision: 0,
  };
  sessionHeadText = session?.title || "和 " + (workspace.name || "Agent") + " 聊聊";
  renderSessionHead();
  renderApprovalSummary(requested);
  renderCoordination(null);
  draft.value = drafts.get(requested.id) || "";
  renderImageDrafts();
  renderQueue();
  element("artifact-preview").hidden = true;
  element("artifacts-status").textContent = client && requested.id ? "正在查看产物…" : "";
  renderArtifactChoices(requested);
  syncMessageHistory(requested, "");
  renderMessages([], false);
  if (client && requested.id) {
    element("artifact-empty").hidden = true;
    messageEmpty.hidden = true;
    messages.setAttribute("aria-busy", "true");
  }
  renderSessions();
  showPage("conversation");
  setSendState();
  if (openedPane) {
    closePane(false);
    element("workspace").focus();
  }
  void loadConversation(requested, true).catch((error) => {
    if (requested !== selection) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    messages.removeAttribute("aria-busy");
    messageEmpty.hidden = false;
    messageEmpty.textContent = "会话暂时无法读取。可以重新选择会话。";
    element("artifacts-status").textContent = "暂时无法查看这段会话的产物。";
  });
}

function openWorkPage(name) {
  if (!isReady()) return;
  showPage(name);
  closePane(false);
  element("work-title").focus();
}

/* ── 全部功能目录 ───────────────────────────────────────────────────────
 * The directory is the public catalogue of V2 features. The fragment is the
 * only thing that travels in the address: a feature id or the page itself.
 * No instance object, token or user text ever goes into the URL. */

let directoryReturnPage = "conversation";
let pendingFocus = null;

function featureIdFromFragment() {
  const match = /^#feature=([^&]+)$/.exec(location.hash || "");
  if (!match) return "";
  try {
    return decodeURIComponent(match[1]);
  } catch {
    return "";
  }
}

function setFeatureFragment(fragment, { replace = false } = {}) {
  const target = fragment || location.pathname + location.search;
  history[replace ? "replaceState" : "pushState"]({ fragment }, "", target);
}

/**
 * Go to the panel that owns a feature and focus the control the directory
 * promised. The focus lands on the panel title first, then on the control
 * itself when it is on screen, so a keyboard user lands somewhere readable.
 */
function goToFeaturePanel(panel, focus, featureId = "", compose = null) {
  if (panel === "offline") {
    showPage(panel);
    offlineGuide.choose({ "local.backup": "restore", "protocol.drain": "release" }[featureId] || "instance");
    element("offline-command").focus();
    return;
  }
  // W22：动态工具的「进入面板」直接打开同一份发送前可用工具面板。
  if (featureId === "runtime_tools") {
    openRuntimeTools();
    return;
  }
  if (!panel) return;
  if (panel === "configurations") {
    configurationPage.prepareFeature(featureId);
    if (page === panel) refreshWork(panel);
  }
  if (page !== panel) {
    showPage(panel);
    directoryReturnPage = panel;
  }
  if (featureId === "models.template" && client) {
    void openModelDialog({ focusProvider: true });
    return;
  }
  if (featureId === "workspace.create" || featureId === "workspace.rename") {
    openAgentNameDialog(featureId === "workspace.create" ? "create" : "rename");
    return;
  }
  if (focus === "skill-turn" && element("dock-extra").hidden) element("dock-more").click();
  const scheduleKind = {
    "schedules.create_once": "once", "schedules.create_interval": "interval", "schedules.create_cron": "cron",
  }[featureId];
  if (scheduleKind && client) {
    openScheduleForm(null, scheduleKind);
    return;
  }
  if (compose && compose.template) {
    // 带参数会话入口：先把当前草稿存回所属会话，再预填模板（不自动发送）。
    if (selection && draft.value.trim()) drafts.set(selection.id, draft.value);
    let text = compose.template;
    const values = compose.values || [];
    values.forEach((value, index) => {
      text = text.split("{" + index + "}").join(value);
    });
    draft.value = text;
    setSendState();
  }
  const title = element("work-title");
  if (panel !== "conversation" && title) title.focus({ preventScroll: true });
  if (!focus) return;
  const target = element(focus);
  if (target?.closest("#settings-dialog")) openConnectionDialog();
  if (!target || target.hidden) return;
  if (target.closest("[hidden]")) return;
  if (target.tabIndex < 0 && !target.hasAttribute("tabindex")) target.tabIndex = -1;
  target.focus({ preventScroll: true });
  if (panel === "configurations" || panel === "tickets") element("work-view").scrollTop = 0;
  else target.scrollIntoView({ block: "nearest" });
}

const runtimeToolsModeLabels = {
  chat: "聊天", retrieval: "检索", agent: "完整", auto: "自动", default: "跟随设置",
};

function runtimeToolsQuery() {
  return {
    api: client,
    agentId: connection.agentId || "",
    sessionId: selection?.id || "",
    mode: element("chat-mode").value || "default",
  };
}

function runtimeToolsScopeKey(scope) {
  const kind = scope.session_kind === "readonly" ? "只读会话"
    : scope.session_kind === "new" ? "新会话（发送后创建）" : "当前会话";
  const channel = scope.channel === "qq" ? " · QQ 通道" : "";
  const requested = runtimeToolsModeLabels[scope.mode_requested] || scope.mode_requested || "跟随设置";
  const defaultMode = runtimeToolsModeLabels[scope.default_mode] || scope.default_mode || "自动";
  const effective = scope.mode_effective ?
    (runtimeToolsModeLabels[scope.mode_effective] || scope.mode_effective) : "发送后按内容选择";
  return `作用域：${kind}${channel} · 请求档位：${requested} · 默认档位：${defaultMode} · 实际档位：${effective}`;
}

function clearRuntimeToolsView() {
  element("runtime-tools-list").replaceChildren();
  element("runtime-tools-notes").textContent = "";
  element("runtime-tools-status").textContent = "";
  element("runtime-tools-scope").textContent = "";
  element("runtime-tools-more").hidden = true;
}

function invalidateRuntimeToolsList() {
  runtimeToolsState.token += 1;
  runtimeToolsState.controller?.abort();
  runtimeToolsState.controller = undefined;
  runtimeToolsState.busy = false;
  runtimeToolsState.items = [];
  runtimeToolsState.nextCursor = null;
  runtimeToolsState.listVersion = null;
  runtimeToolsState.reloads = 0;
  element("runtime-tools-list").replaceChildren();
  element("runtime-tools-more").hidden = true;
  element("runtime-tools-more").disabled = true;
  element("runtime-tools-status").textContent = "正在搜索可用工具…";
}

function closeRuntimeTools() {
  runtimeToolsState.token += 1;
  runtimeToolsState.controller?.abort();
  runtimeToolsState.controller = undefined;
  runtimeToolsState.items = [];
  runtimeToolsState.nextCursor = null;
  runtimeToolsState.busy = false;
  runtimeToolsState.scope = "";
  runtimeToolsState.listVersion = null;
  closeRuntimeToolForm();
  const dialog = element("runtime-tools-dialog");
  if (dialog?.open) dialog.close();
  element("runtime-tools-search").value = "";
  clearRuntimeToolsView();
}

function runtimeToolsButton(label, action, className = "quiet-button") {
  const control = child("button", label, className);
  control.type = "button";
  control.addEventListener("click", action);
  return control;
}

function renderRuntimeTools(payload) {
  const scope = payload.scope && typeof payload.scope === "object" && !Array.isArray(payload.scope) ? payload.scope : {};
  const notes = Array.isArray(payload.notes) ? payload.notes.map((note) => String(note)) : [];
  const items = runtimeToolsState.items;
  const total = Number.isInteger(payload.total) ? payload.total : items.length;
  element("runtime-tools-scope").textContent = runtimeToolsScopeKey(scope) +
    ` · 共 ${total} 个` + (Number.isInteger(payload.total) && items.length ? `，已载入 ${items.length} 个` : "");
  element("runtime-tools-notes").textContent = notes.join(" ");
  const list = element("runtime-tools-list");
  list.replaceChildren();
  if (scope.available === false) {
    element("runtime-tools-status").textContent = "该会话只读，不能生成草稿；可用工具仅供了解。";
    element("runtime-tools-more").hidden = true;
    return;
  }
  if (!items.length) {
    element("runtime-tools-status").textContent = "当前作用域没有可用工具。";
    element("runtime-tools-more").hidden = true;
    return;
  }
  for (const item of items) {
    const row = child("li", "", "runtime-tools-row");
    const head = child("div", "", "runtime-tools-head");
    head.append(child("strong", item.name, "runtime-tools-name"));
    head.append(child("span", item.source_label, "runtime-tools-tag"));
    head.append(child("span", item.writes ? "写操作" : "只读", item.writes ? "runtime-tools-tag runtime-tools-write" : "runtime-tools-tag"));
    for (const mode of Array.isArray(item.modes) ? item.modes : []) {
      head.append(child("span", runtimeToolsModeLabels[mode] || mode, "runtime-tools-tag"));
    }
    row.append(head);
    if (item.condition) row.append(child("p", item.condition, "runtime-tools-meta"));
    if (item.description) row.append(child("p", item.description, "runtime-tools-meta"));
    const parameters = Array.isArray(item.parameters) ? item.parameters : [];
    if (parameters.length) {
      row.append(child("p", "公开参数：", "runtime-tools-label"));
      const params = child("ul", "", "runtime-tools-params");
      for (const parameter of parameters) {
        params.append(child("li", parameter.name + (parameter.required ? "（必填）" : "") +
          " · " + parameter.type + (parameter.description ? " · " + parameter.description : "")));
      }
      row.append(params);
    } else {
      row.append(child("p", "没有公开参数。", "runtime-tools-meta"));
    }
    const actions = child("div", "", "runtime-tools-actions");
    const featureId = TOOL_PREFILL[item.name];
    const draft = item.draft && typeof item.draft === "object" && !Array.isArray(item.draft) ? item.draft : null;
    if (item.prefill && featureId) {
      actions.append(runtimeToolsButton("打开预填表单", () => {
        void prefillRuntimeTool(item.name, featureId);
      }, "primary-button"));
    } else if (draft?.available === true) {
      actions.append(runtimeToolsButton("填写参数", () => openRuntimeToolForm(item), "primary-button"));
    } else {
      if (draft && typeof draft.reason === "string" && draft.reason) {
        row.append(child("p", "参数草稿不可用：" + draft.reason, "runtime-tools-meta"));
      }
      if (item.source === "extension") {
        actions.append(runtimeToolsButton("去插件面板", () => {
          closeRuntimeTools();
          goToFeaturePanel("files", "extension-section", "extensions.authorize");
        }));
      } else if (item.source === "mcp") {
        actions.append(runtimeToolsButton("去 MCP 面板", () => {
          closeRuntimeTools();
          goToFeaturePanel("files", "mcp-section", "mcp.authorize_tool");
        }));
      }
    }
    if (actions.childElementCount) row.append(actions);
    list.append(row);
  }
  element("runtime-tools-status").textContent = "";
  element("runtime-tools-more").hidden = runtimeToolsState.nextCursor === null;
}

async function loadRuntimeTools({ append = false } = {}) {
  const dialog = element("runtime-tools-dialog");
  if (!dialog.open) return;
  const query = runtimeToolsQuery();
  const search = element("runtime-tools-search").value.trim();
  if (!query.api) {
    clearRuntimeToolsView();
    element("runtime-tools-status").textContent = "还没有连接实例。连接后可读取可用工具。";
    return;
  }
  const token = ++runtimeToolsState.token;
  runtimeToolsState.controller?.abort();
  const controller = new AbortController();
  runtimeToolsState.controller = controller;
  runtimeToolsState.busy = true;
  element("runtime-tools-more").disabled = true;
  if (!append) {
    runtimeToolsState.items = [];
    runtimeToolsState.nextCursor = null;
    runtimeToolsState.listVersion = null;
    clearRuntimeToolsView();
    element("runtime-tools-status").textContent = "正在读取可用工具…";
  }
  try {
    const payload = await query.api.runtimeTools(
      query.sessionId, query.mode, search, append ? runtimeToolsState.nextCursor : 0, controller.signal,
    );
    if (token !== runtimeToolsState.token || query.api !== client || !dialog.open) return;
    const now = runtimeToolsQuery();
    if (now.agentId !== query.agentId || now.sessionId !== query.sessionId || now.mode !== query.mode) return;
    if (element("runtime-tools-search").value.trim() !== search) return;
    const rows = Array.isArray(payload.items) ? payload.items : [];
    const version = typeof payload.list_version === "string" ? payload.list_version : "";
    if (append && runtimeToolsState.listVersion && version !== runtimeToolsState.listVersion) {
      // W24：分页期间授权、定义或工具集合变了。撤下已拼接的旧页，按同一搜索从起点重新读取。
      runtimeToolsState.items = [];
      runtimeToolsState.nextCursor = null;
      runtimeToolsState.listVersion = null;
      runtimeToolsState.reloads += 1;
      element("runtime-tools-list").replaceChildren();
      element("runtime-tools-status").textContent = "工具授权或集合已变化，已撤回旧页并按新结果重新读取。";
      if (runtimeToolsState.reloads <= 2) void loadRuntimeTools();
      else runtimeToolsState.reloads = 0;
      return;
    }
    runtimeToolsState.items = append ? [...runtimeToolsState.items, ...rows] : rows;
    runtimeToolsState.nextCursor = Number.isInteger(payload.next_cursor) ? payload.next_cursor : null;
    runtimeToolsState.listVersion = version;
    runtimeToolsState.reloads = 0;
    renderRuntimeTools(payload);
  } catch (error) {
    if (token !== runtimeToolsState.token || query.api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    runtimeToolsState.items = [];
    runtimeToolsState.nextCursor = null;
    runtimeToolsState.listVersion = null;
    clearRuntimeToolsView();
    element("runtime-tools-status").textContent = error instanceof RequestError && error.status === 404 ?
      "会话或作用域已变化，请重新打开可用工具面板。" : "暂时无法读取可用工具。可以稍后重试。";
  } finally {
    if (token === runtimeToolsState.token) {
      runtimeToolsState.busy = false;
      element("runtime-tools-more").disabled = false;
    }
  }
}

async function prefillRuntimeTool(name, featureId) {
  const query = runtimeToolsQuery();
  if (!query.api) return;
  const token = ++runtimeToolsState.token;
  runtimeToolsState.controller?.abort();
  const controller = new AbortController();
  runtimeToolsState.controller = controller;
  const current = runtimeToolsState;
  current.busy = true;
  element("runtime-tools-status").textContent = "正在核对这项工具的当前授权…";
  try {
    const payload = await query.api.runtimeTools(
      query.sessionId, query.mode, name, 0, AbortSignal.timeout(15000),
    );
    if (token !== runtimeToolsState.token || query.api !== client) return;
    const still = (Array.isArray(payload.items) ? payload.items : []).find((item) => item.name === name);
    if (!still || still.prefill !== true) {
      current.items = Array.isArray(payload.items) ? payload.items : [];
      current.nextCursor = Number.isInteger(payload.next_cursor) ? payload.next_cursor : null;
      renderRuntimeTools(payload);
      element("runtime-tools-status").textContent = "该工具当前已不可预填（授权或档位已变化）；列表已刷新，请核对后再试。";
      return;
    }
    closeRuntimeTools();
    openDirectory(featureId);
  } catch (error) {
    if (token !== runtimeToolsState.token || query.api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    element("runtime-tools-status").textContent = "暂时无法核对工具授权。可以刷新后重试。";
  } finally {
    if (token === runtimeToolsState.token) current.busy = false;
  }
}

function closeRuntimeToolForm() {
  runtimeToolForm.token += 1;
  runtimeToolForm.controller?.abort();
  runtimeToolForm.controller = undefined;
  runtimeToolForm.binding = null;
  runtimeToolForm.fields = [];
  runtimeToolForm.snapshot = null;
  runtimeToolForm.busy = false;
  const dialog = element("runtime-tool-form-dialog");
  if (dialog?.open) dialog.close();
  element("runtime-tool-form-fields").replaceChildren();
  element("runtime-tool-form-scope").textContent = "";
  element("runtime-tool-form-snapshot").replaceChildren();
  element("runtime-tool-form-status").textContent = "";
  element("runtime-tool-form-submit").disabled = false;
}

function runtimeToolFormScopeText(binding) {
  const source = binding.source === "mcp" ? "MCP 服务器" : "插件";
  const session = binding.query.sessionId ? "当前会话" : "新会话（发送后创建）";
  const mode = runtimeToolsModeLabels[binding.query.mode] || binding.query.mode;
  return `工具：${binding.name} · ${source} ${binding.sourceLabel || ""} · 档位：${mode} · ${session}`;
}

function renderRuntimeToolFields(fields) {
  const host = element("runtime-tool-form-fields");
  host.replaceChildren();
  runtimeToolForm.fields = [];
  for (const field of fields) {
    if (!field || typeof field !== "object" || typeof field.name !== "string") continue;
    const group = child("div", "", "runtime-tool-field");
    const head = child("label", "", "runtime-tool-field-label");
    let include = null;
    if (field.required !== true) {
      include = document.createElement("input");
      include.type = "checkbox";
      include.className = "runtime-tool-include";
      include.setAttribute("aria-label", "填写 " + field.name);
      head.append(include);
    }
    head.append(document.createTextNode(field.name + (field.required === true ? "（必填）" : "（可选）")));
    group.append(head);
    let control;
    if (field.control === "select" || field.control === "checkbox") {
      control = document.createElement("select");
      if (field.required !== true) control.append(child("option", "不填写"));
      if (field.control === "select") {
        const choices = Array.isArray(field.choices) ? field.choices : [];
        choices.forEach((choice, index) => {
          const option = child("option", String(choice));
          option.value = String(index);
          control.append(option);
        });
      } else {
        const yes = child("option", "是");
        yes.value = "true";
        const no = child("option", "否");
        no.value = "false";
        control.append(yes, no);
      }
      control.className = "runtime-tool-control";
    } else {
      control = document.createElement("input");
      control.type = "text";
      control.className = "runtime-tool-control";
      control.autocomplete = "off";
      if (field.control === "integer" || field.control === "number") control.inputMode = "decimal";
    }
    if (field.description) control.title = String(field.description);
    group.append(control);
    const hints = [];
    if (field.control === "integer") hints.push("整数");
    if (field.control === "number") hints.push("数值");
    if (Number.isInteger(field.minLength) && field.minLength > 0) hints.push("至少 " + field.minLength + " 个字符");
    if (Number.isInteger(field.maxLength)) hints.push("最多 " + field.maxLength + " 个字符");
    if (field.minimum !== undefined || field.maximum !== undefined) {
      hints.push("范围 " + (field.minimum ?? "…") + " ～ " + (field.maximum ?? "…"));
    }
    if (hints.length) group.append(child("p", hints.join(" · "), "runtime-tool-field-hint"));
    if (field.description) group.append(child("p", String(field.description), "runtime-tool-field-hint"));
    if (include) {
      control.disabled = true;
      include.addEventListener("change", () => {
        control.disabled = !include.checked;
        if (include.checked) control.focus();
      });
    }
    host.append(group);
    runtimeToolForm.fields.push({ field, include, control });
  }
}

function openRuntimeToolForm(item) {
  const draft = item?.draft && typeof item.draft === "object" && !Array.isArray(item.draft) ? item.draft : null;
  if (!draft || draft.available !== true || !Array.isArray(draft.fields)) return;
  runtimeToolForm.token += 1;
  runtimeToolForm.controller?.abort();
  runtimeToolForm.controller = undefined;
  runtimeToolForm.binding = {
    query: runtimeToolsQuery(),
    name: String(item.name),
    source: String(item.source),
    sourceLabel: String(item.source_label || ""),
    definition: String(item.definition || ""),
    fields: draft.fields,
    snapshot: null,
  };
  runtimeToolForm.busy = false;
  element("runtime-tool-form-scope").textContent = runtimeToolFormScopeText(runtimeToolForm.binding);
  element("runtime-tool-form-status").textContent = "";
  renderRuntimeToolFields(draft.fields);
  const snapshot = element("runtime-tool-form-snapshot");
  if (runtimeToolForm.binding.source === "extension") {
    snapshot.textContent = "正在核对所选修订的插件快照…";
  } else {
    snapshot.textContent = "该来源不需要本地插件快照核对；发送后 Run 会重新校验授权与参数。";
  }
  element("runtime-tool-form-submit").disabled = false;
  const dialog = element("runtime-tool-form-dialog");
  if (!dialog.open) dialog.showModal();
  if (runtimeToolForm.binding.source === "extension") void checkRuntimeToolSnapshot();
  const first = element("runtime-tool-form-fields").querySelector(".runtime-tool-control");
  (first || element("runtime-tool-form-title")).focus();
}

async function checkRuntimeToolSnapshot() {
  const binding = runtimeToolForm.binding;
  if (!binding || binding.source !== "extension") return;
  const token = ++runtimeToolForm.token;
  runtimeToolForm.controller?.abort();
  const controller = new AbortController();
  runtimeToolForm.controller = controller;
  const note = element("runtime-tool-form-snapshot");
  note.replaceChildren(document.createTextNode("正在核对所选修订的插件快照…"));
  element("runtime-tool-form-submit").disabled = true;
  try {
    const payload = await binding.query.api.runtimeTools(
      binding.query.sessionId, binding.query.mode, "", 0,
      AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]),
      { lookup: binding.name, snapshot: true },
    );
    if (token !== runtimeToolForm.token || runtimeToolForm.binding !== binding || binding.query.api !== client) return;
    const item = (Array.isArray(payload.items) ? payload.items : []).find((row) => row.name === binding.name);
    const snapshot = item?.snapshot || payload.snapshot || { state: "unavailable" };
    binding.snapshot = snapshot;
    const state = String(snapshot.state || "unavailable");
    const reason = String(snapshot.reason || "");
    note.replaceChildren(document.createTextNode(
      (state === "verified" ? "插件快照已核对：" : state === "cache_missing" ? "插件缓存未就绪："
        : state === "drift_confirmed" ? "已确认快照漂移：" : "暂时无法核对插件快照：") + reason,
    ));
    if (state === "drift_confirmed" || state === "not_authorized") {
      element("runtime-tool-form-submit").disabled = true;
      note.append(" ", runtimeToolsButton("打开可信插件面板", () => {
        closeRuntimeToolForm();
        closeRuntimeTools();
        goToFeaturePanel("files", "extension-section", "extensions.authorize");
      }));
    } else {
      element("runtime-tool-form-submit").disabled = false;
    }
  } catch (error) {
    if (token !== runtimeToolForm.token || runtimeToolForm.binding !== binding || binding.query.api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    binding.snapshot = { state: "unavailable" };
    note.textContent = "暂时无法核对插件快照；发送后 Run 仍会检查。";
    element("runtime-tool-form-submit").disabled = false;
  }
}

function runtimeToolArguments() {
  const args = {};
  const errors = [];
  for (const { field, include, control } of runtimeToolForm.fields) {
    if (field.required !== true && !(include && include.checked)) continue;
    if (field.control === "select") {
      if (control.value === "") {
        if (field.required === true) errors.push("请选择 " + field.name);
        continue;
      }
      args[field.name] = (Array.isArray(field.choices) ? field.choices : [])[Number(control.value)];
    } else if (field.control === "checkbox") {
      args[field.name] = control.value === "true";
    } else if (field.control === "integer" || field.control === "number") {
      const text = control.value.trim();
      if (!text) {
        errors.push("请填写数值：" + field.name);
        continue;
      }
      const value = field.control === "integer" ?
        (/^-?\d+$/.test(text) ? Number(text) : NaN) : Number(text);
      if (!Number.isFinite(value)) {
        errors.push("数值格式不正确：" + field.name);
        continue;
      }
      if (field.minimum !== undefined && value < Number(field.minimum)) errors.push(field.name + " 小于允许范围");
      if (field.maximum !== undefined && value > Number(field.maximum)) errors.push(field.name + " 超过允许范围");
      args[field.name] = value;
    } else {
      const value = control.value;
      if (Number.isInteger(field.minLength) && value.length < field.minLength) {
        errors.push(field.name + " 至少需要 " + field.minLength + " 个字符");
      }
      if (Number.isInteger(field.maxLength) && value.length > field.maxLength) {
        errors.push(field.name + " 最多允许 " + field.maxLength + " 个字符");
      }
      args[field.name] = value;
    }
  }
  return { args, errors };
}

async function submitRuntimeToolDraft() {
  const binding = runtimeToolForm.binding;
  if (!binding || runtimeToolForm.busy) return;
  const checked = runtimeToolArguments();
  const status = element("runtime-tool-form-status");
  if (checked.errors.length) {
    status.textContent = checked.errors[0];
    return;
  }
  const token = ++runtimeToolForm.token;
  runtimeToolForm.controller?.abort();
  const controller = new AbortController();
  runtimeToolForm.controller = controller;
  runtimeToolForm.busy = true;
  element("runtime-tool-form-submit").disabled = true;
  status.textContent = "正在核对当前授权、工具定义与作用域…";
  try {
    const payload = await binding.query.api.runtimeTools(
      binding.query.sessionId, binding.query.mode, "", 0,
      AbortSignal.any([controller.signal, AbortSignal.timeout(20000)]),
      { lookup: binding.name, snapshot: binding.source === "extension" },
    );
    if (token !== runtimeToolForm.token || runtimeToolForm.binding !== binding || binding.query.api !== client) return;
    const now = runtimeToolsQuery();
    if (now.agentId !== binding.query.agentId || now.sessionId !== binding.query.sessionId
      || now.mode !== binding.query.mode) {
      closeRuntimeToolForm();
      element("composer-status").textContent = "作用域已变化，本次没有生成草稿。";
      return;
    }
    const item = (Array.isArray(payload.items) ? payload.items : []).find((row) => row.name === binding.name);
    const available = item?.draft && item.draft.available === true && Array.isArray(item.draft.fields);
    if (!item || item.definition !== binding.definition || !available) {
      if (item && available) {
        // 定义或字段变了：刷新表单并让用户重新核对，不写草稿。
        binding.definition = String(item.definition || "");
        binding.fields = item.draft.fields;
        renderRuntimeToolFields(binding.fields);
        status.textContent = "工具授权或定义已变化，表单已刷新；请核对参数后再次确认。";
        runtimeToolForm.busy = false;
        element("runtime-tool-form-submit").disabled = false;
        return;
      }
      closeRuntimeToolForm();
      closeRuntimeTools();
      element("composer-status").textContent = "该工具当前不可预填（授权或档位已变化），没有生成草稿。";
      return;
    }
    if (binding.source === "extension") {
      const snapshot = item.snapshot || { state: "unavailable" };
      const state = String(snapshot.state || "unavailable");
      if (state === "drift_confirmed" || state === "not_authorized") {
        binding.snapshot = snapshot;
        element("runtime-tool-form-snapshot").textContent =
          (state === "drift_confirmed" ? "已确认快照漂移：" : "授权已变化：") + String(snapshot.reason || "");
        status.textContent = "这项插件工具当前不能生成草稿；请先处理快照或重新授权。";
        runtimeToolForm.busy = false;
        element("runtime-tool-form-submit").disabled = true;
        return;
      }
    }
    const text = "请调用工具 " + binding.name + "（" + (binding.source === "mcp" ? "MCP 服务器" : "插件")
      + "：" + binding.sourceLabel + "），参数如下：\n```json\n" + JSON.stringify(checked.args, null, 2)
      + "\n```\n请按当前授权和参数校验执行；如果该工具不可用或参数不合法，请说明原因，不要改用其他工具。";
    closeRuntimeToolForm();
    closeRuntimeTools();
    goToFeaturePanel("conversation", "draft", "runtime_tools.draft", { template: text, values: [] });
    element("composer-status").textContent = "已生成可编辑工具草稿；检查后点「发送」。";
    element("draft").focus();
  } catch (error) {
    if (token !== runtimeToolForm.token || binding.query.api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    status.textContent = "暂时无法核对工具授权，本次没有生成草稿。可以刷新后重试。";
    runtimeToolForm.busy = false;
    element("runtime-tool-form-submit").disabled = false;
  }
}

function openRuntimeTools() {
  const dialog = element("runtime-tools-dialog");
  if (!dialog) return;
  if (!dialog.open) dialog.showModal();
  element("runtime-tools-search").value = "";
  clearRuntimeToolsView();
  void loadRuntimeTools();
  element("runtime-tools-search").focus();
}

function openDirectory(id, { push = true } = {}) {
  const feature = id ? featureById(id) : undefined;
  const entering = page !== "directory";
  if (entering) directoryReturnPage = page;
  if (entering) showPage("directory");
  renderDirectoryNotice();
  selectDirectoryFeature(feature ? feature.id : "", goToFeaturePanel);
  if (feature) {
    element("directory-detail-title").focus({ preventScroll: true });
    revealDirectoryDetail();
  } else if (entering) {
    element("work-title").focus();
  }
  if (push) setFeatureFragment(feature ? `#feature=${encodeURIComponent(feature.id)}` : "#directory");
}

function revealDirectoryDetail() {
  const panel = element("directory-detail");
  if (panel.hidden) return;
  const box = panel.getBoundingClientRect();
  if (box.top < 0 || box.bottom > window.innerHeight) panel.scrollIntoView({ block: "nearest" });
}

function directoryNotice() {
  switch (connection.phase) {
    case "boot":
    case "connecting":
      return "正在连接本机实例。下面是全部功能目录，连接后可以直接操作。";
    case "disconnected":
      return "还没有连接实例。下面是全部功能目录；连接后才能真正操作。";
    case "needs_agent":
      return "实例里还没有 Agent 空间。下面是全部功能目录；先创建空间再回来。";
    case "failed":
      return "实例暂时连不上。下面是全部功能目录；连接恢复后就能直接操作。";
    default:
      return "";
  }
}

function renderDirectoryNotice() {
  const notice = element("directory-notice");
  const text = directoryNotice();
  notice.hidden = !text;
  element("directory-notice-text").textContent = text;
  const action = element("directory-notice-action");
  action.textContent = connection.phase === "needs_agent" ? "新建空间" : "连接实例";
  action.hidden = !text;
}

function syncFeatureFragment() {
  const fragment = location.hash || "";
  if (fragment === "#directory") {
    openDirectory("", { push: false });
    return;
  }
  const id = featureIdFromFragment();
  if (!id) {
    if (page === "directory") {
      showPage(directoryReturnPage);
      selectDirectoryFeature("", goToFeaturePanel);
      applyPendingFocus();
    }
    return;
  }
  if (!featureById(id)) return;
  openDirectory(id, { push: false });
}

function applyFeatureFragment() {
  const url = new URL(location.href);
  const hash = new URLSearchParams(url.hash.slice(1));
  const bookmark = url.searchParams.get("page") ?? hash.get("page");
  if (bookmark !== null) {
    url.searchParams.delete("page");
    const feature = featureForBookmark(bookmark);
    if (hash.has("page") || !url.hash) {
      url.hash = feature ? "feature=" + encodeURIComponent(feature) : "";
    }
    history.replaceState(null, "", url);
  }
  syncFeatureFragment();
}

// W20.2：本轮工具 → 对应功能已公开的会话预填表单（沿用 W11.2 的目录详情与草稿流程）。
document.addEventListener("workweb:compose-tool", (event) => {
  const featureId = event.detail?.featureId;
  if (!featureId || !featureById(featureId) || !isReady()) return;
  openDirectory(featureId);
});

function rememberConversationFocus() {
  preserveDraft();
}

function restoreConversationFocus() {
  const target = conversationFocus;
  if (!target || !target.isConnected || target.disabled) return false;
  if (!element("conversation-view").contains(target)) return false;
  target.focus({ preventScroll: true });
  return true;
}

function applyPendingFocus() {
  if (!pendingFocus) return;
  const target = pendingFocus;
  pendingFocus = null;
  target.focus({ preventScroll: true });
}

element("open-directory").addEventListener("click", () => openDirectory(""));
element("dock-tools").addEventListener("click", () => openRuntimeTools());
element("runtime-tools-close").addEventListener("click", () => closeRuntimeTools());
element("runtime-tools-done").addEventListener("click", () => closeRuntimeTools());
element("runtime-tools-refresh").addEventListener("click", () => void loadRuntimeTools());
element("runtime-tools-more").addEventListener("click", () => void loadRuntimeTools({ append: true }));
let runtimeToolsSearchTimer;
element("runtime-tools-search").addEventListener("input", () => {
  clearTimeout(runtimeToolsSearchTimer);
  // W24：用户一改搜索词就撤下旧请求、游标和按钮，旧响应不得回填；去抖只控制发请求的时机。
  invalidateRuntimeToolsList();
  runtimeToolsSearchTimer = setTimeout(() => {
    if (element("runtime-tools-dialog").open) void loadRuntimeTools();
  }, 250);
});
element("runtime-tools-dialog").addEventListener("close", () => closeRuntimeTools());
element("runtime-tool-form-dialog").addEventListener("close", () => closeRuntimeToolForm());
element("runtime-tool-form-close").addEventListener("click", () => closeRuntimeToolForm());
element("runtime-tool-form-cancel").addEventListener("click", () => closeRuntimeToolForm());
element("runtime-tool-form-submit").addEventListener("click", () => void submitRuntimeToolDraft());
element("chat-mode").addEventListener("change", () => {
  if (element("runtime-tool-form-dialog").open) closeRuntimeToolForm();
  if (element("runtime-tools-dialog").open) void loadRuntimeTools();
});
element("probe-readiness").addEventListener("click", async () => {
  const api = client;
  const button = element("probe-readiness");
  const status = element("probe-readiness-status");
  button.disabled = true;
  status.textContent = "正在探测实例…";
  try {
    const ready = await readReadiness(AbortSignal.timeout(10000));
    if (client === api) status.textContent = ready ? "实例存活，服务已就绪。" : "实例存活，服务尚未就绪。";
  } catch {
    if (client === api) status.textContent = "暂时无法取得存活与就绪回执。";
  } finally {
    button.disabled = false;
  }
});
element("directory-notice-action").addEventListener("click", runConnectionPrimary);
element("workspace").addEventListener("focusin", (event) => {
  if (page !== "conversation") return;
  if (event.target instanceof HTMLElement) conversationFocus = event.target;
});
element("directory-groups").addEventListener("click", (event) => {
  const control = event.target instanceof Element ? event.target.closest("[data-feature]") : null;
  if (!control) return;
  openDirectory(control.dataset.feature);
});
window.addEventListener("popstate", applyFeatureFragment);
window.addEventListener("hashchange", applyFeatureFragment);
element("open-tools").addEventListener("click", () => openWorkPage("files"));
element("open-configurations").addEventListener("click", () => {
  if (!isReady()) return;
  settings.close();
  openWorkPage("configurations");
});

for (const shortcut of document.querySelectorAll("[data-open-page]")) {
  shortcut.addEventListener("click", () => openWorkPage(shortcut.dataset.openPage));
}

async function watchReply(api, receipt, check) {
  let state = "queued";
  while (!terminalRuns.has(state) && !check.signal.aborted) {
    const previous = state;
    state = await api.run(receipt.runId, check.signal);
    if (check.signal.aborted || api !== client) return;
    if (selection?.id === receipt.sessionId) {
      if (previous !== state) {
        if (!terminalRuns.has(state)) setSendState(runLabels[state] || "正在确认处理进度");
        await loadConversation(selection);
        if (terminalRuns.has(state) && selection?.id === receipt.sessionId) {
          setSendState();
          void showImageRunReceipt(api, receipt.runId);
        }
      } else if (conversationVisible()) {
        void selection.chains.get(receipt.runId)?.refresh();
      }
    }
    if (terminalRuns.has(state) || !Object.hasOwn(runLabels, state)) return;
    await new Promise((resolve) => setTimeout(resolve, state === "waiting_approval" ? 2000 : 900));
  }
}

/** 运行结束后读图片回执：预算用量与附加状态，免责句对齐旧工作台。 */
async function showImageRunReceipt(api, runId) {
  const session = selection;
  try {
    const report = await api.runImages(runId, AbortSignal.timeout(10000));
    if (api !== client || session !== selection || !session?.id) return;
    const states = {
      prepared: "已预留待附加", dispatched: "已附加到派发请求",
      attached: "已附加到完成的请求", not_sent: "确定未发送",
      unknown: "已派发，结果未知",
    };
    const counts = Object.entries(states)
      .map(([key, label]) => {
        const n = (Array.isArray(report.requests) ? report.requests : [])
          .filter((row) => row && row.state === key).length;
        return n ? `${label} ${n} 次` : "";
      })
      .filter(Boolean);
    const touched = (Array.isArray(report.registered) && report.registered.length) ||
      (Array.isArray(report.requests) && report.requests.length);
    const text = touched ?
      `图片请求次数 ${report.used}/${report.budget}；${counts.join("；") || "尚未附加"}。这不代表模型已理解图片。` :
      "";
    if (text) element("composer-status").textContent = text;
  } catch {
    // 回执读不到不打断主流程；下次运行还会再读。
  }
}

async function acceptReceipt(api, sender, receipt, pending) {
  const targetId = receipt.sessionId;
  let sessions = workspace.sessions;
  try {
    const fresh = await api.sessions(AbortSignal.timeout(8000));
    if (api === client) sessions = fresh;
  } catch {
    // The receipt is authoritative; the session list catches up on the next read.
  }
  if (api !== client) return;
  if (!sessions.some((session) => session.id === targetId)) {
    sessions = [{
      id: targetId,
      title: pending.text.split("\n", 1)[0].slice(0, 56) || "新会话",
      at: "",
    }, ...sessions];
  }
  workspace = { ...workspace, sessions, mainId: workspace.mainId || targetId };
  const server = sessions.find((session) => session.id === targetId);
  const sameConversation = selection === sender || selection?.id === targetId;
  if (!sameConversation) {
    renderSessions();
    return;
  }
  if (!pending.goalUpdate) {
    draft.value = "";
    drafts.delete(targetId);
  }
  if (sender.id !== targetId && selection === sender) {
    openSession(server);
  } else if (selection?.id === targetId) {
    renderSessions();
    void loadConversation(selection);
    setSendState("消息已送出。");
  }
}

const connectionForm = element("connection-form");
const connectButton = element("connect");
const password = element("owner-token");

function beginManualConnect() {
  if (mode !== "instance") return;
  manualStarted = true;
  if (connectionAttempt) {
    connectionAttempt.abort();
    connectionAttempt = undefined;
  }
}

for (const type of ["input", "pointerdown"]) {
  password.addEventListener(type, beginManualConnect);
}

connectionForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (mode === "preview") return;
  const token = password.value.trim();
  if (!token) {
    element("connection-error").textContent = "请填入所有者令牌。";
    password.focus();
    return;
  }
  beginManualConnect();
  const hadWorkspace = isReady();
  connectButton.disabled = true;
  element("connection-error").textContent = "正在连接…";
  const connected = await connectWith(token);
  if (connected) {
    element("connection-error").textContent = "";
    settings.close();
    element("workspace").focus({ preventScroll: true });
  } else if (!isReady() || hadWorkspace) {
    if (!element("connection-error").textContent) {
      element("connection-error").textContent = "暂时无法连接实例。";
    }
  }
  password.value = "";
});

element("save-owner-name").addEventListener("click", saveOwnerName);
element("save-persona").addEventListener("click", () => void savePersona());

element("routing-fields").addEventListener("input", markRoutingDirty);
element("routing-fields").addEventListener("change", markRoutingDirty);
element("routing-save").addEventListener("click", () => void submitRouting());
element("routing-reload").addEventListener("click", () => {
  if (routingBusy) return;
  const agentId = connection.agentId;
  if (agentId) routingDrafts.delete(agentId);
  void loadRouting();
});

element("credential-more").addEventListener("click", () => void loadCredentialList({ more: true }));
for (const kind of ["operations", "reviews"]) {
  element("credential-" + kind + "-more").addEventListener("click", () => void loadMoreCredentialHistory(kind));
}
element("credential-delete-confirm").addEventListener("click", () => void confirmCredentialDelete());
element("credential-delete-cancel").addEventListener("click", closeCredentialDelete);
element("credential-delete-dialog").addEventListener("cancel", closeCredentialDelete);
element("credential-delete-dialog").addEventListener("close", () => { credentialDeleteTarget = null; });
element("credential-refresh").addEventListener("click", () => void loadCredentialList());
element("credential-select").addEventListener("change", () => {
  credentialSelected = element("credential-select").value;
  clearCredentialDetail();
  element("credential-ref-input").value = "";
  element("credential-secret").value = "";
  element("credential-status").textContent = "";
  renderCredentialList();
  void loadCredentialDetail();
});
element("credential-register").addEventListener("click", () => void registerCredential());
element("credential-save").addEventListener("click", () => void saveCredential());
element("credential-delete").addEventListener("click", () => void deleteCredential());
element("credential-review-submit").addEventListener("click", () => void submitCredentialReview());
element("new-model").addEventListener("click", () => void openModelDialog());
element("edit-model").addEventListener("click", () => void openModelEdit());
element("disable-model").addEventListener("click", openModelDisable);
element("probe-model").addEventListener("click", () => void probeSelectedModel());
element("model-disable-confirm").addEventListener("click", () => void confirmModelDisable());
element("model-disable-cancel").addEventListener("click", closeModelDisable);
element("close-model-disable").addEventListener("click", closeModelDisable);
element("model-disable-dialog").addEventListener("cancel", (event) => {
  if (modelDisableBusy) event.preventDefault();
});
element("model-disable-dialog").addEventListener("close", () => {
  if (!modelDisableBusy) {
    element("model-disable-status").textContent = "";
    modelDisableTarget = null;
  }
});
element("model-create").addEventListener("click", () => void submitNewModel());
element("model-dialog-cancel").addEventListener("click", closeModelDialog);
element("close-model-dialog").addEventListener("click", closeModelDialog);
element("model-dialog").addEventListener("cancel", (event) => {
  if (modelCreateBusy) event.preventDefault();
});
element("model-dialog").addEventListener("close", () => {
  if (!modelCreateBusy) {
    element("model-dialog-status").textContent = "";
    modelEditTarget = null;
  }
});
element("switch-model").addEventListener("click", () => void switchSelectedModel());
element("model-select").addEventListener("change", () => {
  if (!modelChoices.length) return;
  element("model-status").textContent = "";
});
element("owner-name").addEventListener("keydown", (event) => {
  if (event.key !== "Enter") return;
  event.preventDefault();
  saveOwnerName();
});
element("connection-status").addEventListener("click", (event) => {
  openConnectionDialog({ focusToken: mode === "instance" && !isReady(), trigger: event.currentTarget });
});
element("open-settings").addEventListener("click", (event) => {
  openConnectionDialog({ focusToken: mode === "instance" && !isReady(), trigger: event.currentTarget });
});
element("model-settings-link").addEventListener("click", (event) => {
  openConnectionDialog({ trigger: event.currentTarget });
  element("new-model").focus();
});
element("connection-action").addEventListener("click", runConnectionPrimary);
element("connection-retry").addEventListener("click", retryConnection);
element("close-settings").addEventListener("click", () => settings.close());
element("preview-close").addEventListener("click", () => settings.close());
element("agent-select").addEventListener("change", () => void switchAgent(element("agent-select").value));
element("disconnect").addEventListener("click", disconnect);

settings.addEventListener("close", () => {
  element("credential-secret").value = "";
  closeCredentialDelete();
  const interrupted = Boolean(connectionAttempt);
  if (interrupted && mode !== "preview") {
    connectionAttempt.abort();
    connectionAttempt = undefined;
  }
  connectButton.disabled = false;
  password.value = "";
  element("connection-error").textContent = "";
  if (interrupted && !isReady() && connection.phase === "connecting") {
    setPhase("disconnected");
  }
});

async function transmitTurn(api, sender, pending, { clearDraft = true } = {}) {
  sending = true;
  sendingSelection = sender;
  setSendState("正在发送…");
  try {
    const receipt = await api.send(
      pending.id, pending.text, pending.key, AbortSignal.timeout(15000), pending.goalUpdate,
      pending.picks,
    );
    if (api !== client) return null;
    uncertainSends.delete(sender.id);
    settleSentKey(sender.id, pending.key);
    sending = false;
    sendingSelection = undefined;
    if (clearDraft) drafts.delete(sender.id);
    if (clearDraft && pending.picks?.imageIds?.length) {
      const remaining = (imageDrafts.get(sender.id) || [])
        .filter((image) => !pending.picks.imageIds.includes(image.objectId));
      imageDrafts.set(sender.id, remaining);
      renderImageDrafts();
    }
    await acceptReceipt(api, sender, receipt, pending);
    receiptCheck?.abort();
    const check = receiptCheck = new AbortController();
    void watchReply(api, receipt, check).catch((error) => {
      if (check.signal.aborted) return;
      if (error instanceof RequestError && error.status === 401) {
        expireConnection();
        return;
      }
      if (client === api && selection?.id === receipt.sessionId) {
        setSendState("消息已送出，暂时无法读取进度。");
      }
    });
    return receipt;
  } catch (error) {
    if (api !== client) return null;
    sending = false;
    sendingSelection = undefined;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      throw error;
    }
    // 408 超时与 429 限流是暂时性错误，与网络失败同路：保留原幂等键入队重试；
    // 其余 4xx 是业务拒绝（409 冲突重审、422 校验不过），不给重试键。
    const rejected = error instanceof RequestError && error.status >= 400 && error.status < 500
      && error.status !== 408 && error.status !== 429;
    if (rejected) uncertainSends.delete(sender.id);
    else uncertainSends.set(sender.id, pending);
    if (!rejected && pending.queuedId) {
      // 队列重发失败：标回失败并阻塞后续，不产生新条目。
      const items = sendQueue.get(sender.id) || [];
      const node = items.find((row) => row.id === pending.queuedId);
      if (node) {
        node.state = "failed";
        node.error = `发送失败：${error instanceof Error ? error.message : error?.code || "未知错误"}；后续条目保持阻塞。`;
        sendQueue.set(sender.id, items);
        renderQueue();
      }
    } else if (!rejected && !pending.queuedId && !pending.goalUpdate) {
      // 手动发送遇到网络类失败：入队保留原幂等键，重试不重复提交。
      // 队列条目接管重试路径：这个 pending 不再挂在待确认表里，
      // 同一会话可以继续排队后面的消息；再次手动发送视为新消息（新键）。
      uncertainSends.delete(sender.id);
      enqueueSend(sender.id, pending);
      if (selection === sender) {
        setSendState("发送结果待确认。已存入本地队列，恢复后可显式重发。");
        return;
      }
    }
    if (selection === sender) {
      setSendState(rejected ? "这条消息未被接受，草稿已保留。" : "发送结果待确认。可以用原内容再试一次。");
    }
    throw error;
  }
}

function updateReviseControls() {
  element("revise-submit").disabled = reviseBusy;
  element("revise-cancel").disabled = reviseBusy;
  element("close-revise").disabled = reviseBusy;
  element("revise-draft").readOnly = reviseBusy;
}

function openReviseDialog() {
  if (!client || !selection?.ticket?.id || selection.ticketActive || sending) return;
  reviseBusy = false;
  element("revise-status").textContent = "";
  element("revise-draft").value = "";
  updateReviseControls();
  element("revise-dialog").showModal();
  element("revise-draft").focus();
}

function closeReviseDialog() {
  if (reviseBusy) return;
  if (element("revise-dialog").open) element("revise-dialog").close();
}

async function submitRevision() {
  const api = client;
  const sender = selection;
  const ticket = sender?.ticket;
  if (!api || !ticket?.id || reviseBusy) return;
  const text = element("revise-draft").value.trim();
  const status = element("revise-status");
  if (!text) {
    status.textContent = "先写一句要改什么。";
    element("revise-draft").focus();
    return;
  }
  if (!Number.isInteger(ticket.version)) {
    status.textContent = "还没有读到 Ticket 版本，请稍后再试。";
    return;
  }
  const previous = uncertainSends.get(sender.id);
  if (previous && (previous.text !== text || !previous.goalUpdate)) {
    status.textContent = previous.goalUpdate ?
      "上一条修订仍待确认，请稍后再试。" : "上一条发送仍待确认，请稍后再试。";
    return;
  }
  const pending = previous ?? {
    id: sender.id,
    text,
    key: crypto.randomUUID(),
    goalUpdate: { ticketId: ticket.id, version: ticket.version },
  };
  reviseBusy = true;
  updateReviseControls();
  status.textContent = "正在提交修订…";
  try {
    const receipt = await transmitTurn(api, sender, pending, { clearDraft: false });
    if (!receipt || api !== client) return;
    element("revise-draft").value = "";
    status.textContent = "";
    element("revise-dialog").close();
    revisionAwaiting = { sessionId: sender.id, version: ticket.version + 1 };
    notifySession("目标修订已提交，等待第 " + (ticket.version + 1) + " 版。");
    void refreshActivitySummary(sender);
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      element("revise-dialog").close();
      return;
    }
    if (error instanceof RequestError && error.status === 409) {
      status.textContent = "目标已经变化，已重新读取 Ticket；确认版本后再提交。";
      void refreshActivitySummary(sender);
    } else if (error instanceof RequestError && error.status >= 400 && error.status < 500) {
      status.textContent = "这次修订未被接受，内容仍在。";
    } else {
      status.textContent = "修订结果待确认；可以用同一内容重试，不会重复执行。";
    }
  } finally {
    reviseBusy = false;
    updateReviseControls();
    renderReviseButton();
  }
}

element("composer").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (send.disabled || !isReady()) return;
  if (!client) {
    drafts.set(selection.id, draft.value);
    setSendState("草稿已保留在当前体验中。");
    return;
  }
  const body = draft.value.trim();
  if (!body) return;
  notifySession("");
  const api = client;
  const sender = selection;
  const previous = uncertainSends.get(sender.id);
  if (previous && (previous.text !== body || previous.goalUpdate)) {
    setSendState(previous.goalUpdate ?
      "上一条目标修订仍待确认，请稍后再试。" : "上一条发送仍待确认，请用原内容再试一次。");
    return;
  }
  const pending = previous ?? {
    id: sender.id, text: body, key: crypto.randomUUID(), goalUpdate: null, picks: turnPicks(),
  };
  try {
    await transmitTurn(api, sender, pending);
  } catch {
    // transmitTurn reports the status and keeps the pending key for a safe retry.
  }
});

for (const action of document.querySelectorAll("[data-page]")) {
  if (action.id === "open-configurations") continue;
  action.addEventListener("click", () => {
    if (!isReady()) return;
    if (action.dataset.page !== "conversation") {
      openWorkPage(action.dataset.page);
      return;
    }
    showPage("conversation");
    if (openedPane) {
      closePane(false);
      element("workspace").focus();
    }
    applyPendingFocus();
  });
}
for (const name of ["sessions", "artifacts"]) {
  const trigger = element("open-" + name);
  trigger.addEventListener("click", () => openPane(name, trigger));
  element("close-" + name).addEventListener("click", () => {
    if (openedPane) closePane();
    else if (name === "artifacts") {
      document.body.classList.add("artifacts-collapsed");
      syncPaneVisibility();
      trigger.focus();
    }
  });
}
element("session-search").addEventListener("input", () => renderSessions());
async function refreshArtifactShares() {
  const api = client;
  const current = selection;
  const node = element("artifact-shares");
  if (!api || !current?.artifactId) {
    node.textContent = "";
    return;
  }
  node.textContent = "正在读取分享…";
  try {
    const readers = await api.artifactShares(current.id, current.artifactId, AbortSignal.timeout(10000));
    if (api !== client || current !== selection) return;
    node.textContent = readers.length ? "分享给：" + readers.join("、") : "未分享给其他读者";
  } catch (error) {
    if (api !== client || current !== selection) return;
    if (error instanceof RequestError && error.status === 401) {
      node.textContent = "";
      return;
    }
    node.textContent = "分享状态暂时不可用";
  }
}

async function openArtifactRevoke() {
  const api = client;
  const current = selection;
  if (!api || !current?.artifactId) return;
  const status = element("artifact-revoke-status");
  const select = element("artifact-revoke-reader");
  select.replaceChildren();
  status.textContent = "正在读取分享读者…";
  element("artifact-revoke-confirm").disabled = true;
  element("artifact-revoke-dialog").showModal();
  element("artifact-revoke-cancel").focus();
  try {
    const readers = await api.artifactShares(current.id, current.artifactId, AbortSignal.timeout(10000));
    if (api !== client) return;
    select.replaceChildren(...readers.map((reader) => new Option(reader, reader)));
    status.textContent = readers.length ? "" : "没有仍在生效的分享读者。";
    element("artifact-revoke-confirm").disabled = readers.length === 0;
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      element("artifact-revoke-dialog").close();
      expireConnection();
      return;
    }
    status.textContent = "暂时无法读取分享读者。可以关闭后再试。";
  }
}

function closeArtifactRevoke() {
  if (element("artifact-revoke-dialog").open) element("artifact-revoke-dialog").close();
}

async function confirmArtifactRevoke() {
  const api = client;
  const current = selection;
  const reader = element("artifact-revoke-reader").value;
  if (!api || !current?.artifactId || !reader) return;
  const status = element("artifact-revoke-status");
  element("artifact-revoke-confirm").disabled = true;
  status.dataset.tone = "muted";
  status.textContent = "正在撤销…";
  try {
    await api.revokeArtifactShare(current.id, current.artifactId, reader, AbortSignal.timeout(10000));
    if (api !== client) return;
    element("artifact-revoke-dialog").close();
    element("artifacts-status").textContent = "已撤销对「" + reader + "」的分享。";
    void refreshArtifactShares();
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      element("artifact-revoke-dialog").close();
      expireConnection();
      return;
    }
    delete status.dataset.tone;
    status.textContent = error instanceof RequestError && error.status === 404 ?
      "这个读者已经不在分享范围内。" : "暂时无法撤销分享。可以再试一次。";
    element("artifact-revoke-confirm").disabled = false;
  }
}

async function copyArtifact() {
  if (!selection || typeof selection.content !== "string") return;
  const title = element("artifact-title").textContent.trim() || "产物";
  try {
    await navigator.clipboard.writeText(selection.content);
    element("artifacts-status").textContent = "已复制「" + title + "」正文。";
  } catch {
    element("artifacts-status").textContent = "浏览器没有允许复制到剪贴板。";
  }
}

function downloadArtifact() {
  if (!selection || typeof selection.content !== "string") return;
  const title = element("artifact-title").textContent.trim() || "artifact";
  const base = title.replace(/[\\/:*?"<>|]+/g, "-").slice(0, 80) || "artifact";
  const blob = new Blob([selection.content], { type: "text/plain;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = /\.(txt|md|markdown)$/i.test(base) ? base : base + ".txt";
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  element("artifacts-status").textContent = "已开始下载「" + title + "」。";
}

function openReport(trigger, artifact) {
  if (selection.content === null) return;
  if (artifact && (selection.artifactId !== artifact.id ||
      selection.artifactVersion !== (artifact.version ?? null))) return;
  element("detail-artifact-title").textContent = element("artifact-title").textContent;
  element("detail-artifact-body").textContent = selection.content;
  showDialog(detail, trigger);
}

element("open-artifact").addEventListener("click", (event) => openReport(event.currentTarget));
element("download-artifact").addEventListener("click", downloadArtifact);
element("copy-artifact").addEventListener("click", () => void copyArtifact());
element("revoke-artifact").addEventListener("click", () => void openArtifactRevoke());
element("artifact-revoke-confirm").addEventListener("click", () => void confirmArtifactRevoke());
element("artifact-revoke-cancel").addEventListener("click", closeArtifactRevoke);
element("close-artifact-revoke").addEventListener("click", closeArtifactRevoke);
element("close-artifact").addEventListener("click", () => detail.close());
element("approval-allow").addEventListener("click", () => {
  const request = currentApprovalRequest();
  if (request) void decideApproval(request, true);
});
element("approval-deny").addEventListener("click", () => {
  const request = currentApprovalRequest();
  if (request) void decideApproval(request, false);
});
element("stop").addEventListener("click", () => void stopRun());
element("bind-main-session").addEventListener("click", () => void bindCurrentSession());
element("revise-goal").addEventListener("click", openReviseDialog);
element("close-revise").addEventListener("click", closeReviseDialog);
element("revise-cancel").addEventListener("click", closeReviseDialog);
element("revise-submit").addEventListener("click", () => void submitRevision());
element("revise-dialog").addEventListener("cancel", (event) => {
  if (reviseBusy) {
    event.preventDefault();
    return;
  }
  element("revise-draft").value = "";
});
element("revise-dialog").addEventListener("close", () => {
  if (!reviseBusy) element("revise-draft").value = "";
});
element("memory-add").addEventListener("click", openMemoryAdd);
element("memory-search-form").addEventListener("submit", (event) => void searchMemories(event));
element("memory-search").addEventListener("input", () => {
  const value = element("memory-search").value;
  element("memory-search-clear").hidden = !value;
  if (!value) clearMemorySearch(true);
});
element("memory-search-clear").addEventListener("click", () => clearMemorySearch(true));
element("semantic-refresh").addEventListener("click", () => void loadSemanticBatches());
element("semantic-more").addEventListener("click", () => void loadSemanticBatches(true));
element("semantic-batches").addEventListener("change", () => void refreshSemanticDetail());
element("semantic-detail-refresh").addEventListener("click", () => void refreshSemanticDetail());
element("semantic-index").addEventListener("click", () => void buildSemanticIndex());
element("semantic-propose").addEventListener("click", () => void proposeSemantic());
element("semantic-decide-confirm").addEventListener("click", () => void submitSemanticDecide());
element("semantic-decide-cancel").addEventListener("click", closeSemanticDecide);
element("close-semantic-decide").addEventListener("click", closeSemanticDecide);
element("semantic-decide-dialog").addEventListener("cancel", (event) => {
  if (semanticBusy) event.preventDefault();
});
element("semantic-decide-dialog").addEventListener("close", () => {
  const trigger = element("semantic-detail").querySelector("button:not([disabled])");
  trigger?.focus();
});
element("organization-refresh").addEventListener("click", () => void loadOrganizationBatches());
element("organization-more").addEventListener("click", () => void loadOrganizationBatches(true));
element("organization-batches").addEventListener("change", () => void refreshOrganizationDetail());
element("organization-detail-refresh").addEventListener("click", () => void refreshOrganizationDetail());
element("organization-propose").addEventListener("click", () => void proposeOrganizationBatch());
element("organization-decide-confirm").addEventListener("click", () => void submitOrganizationDecide());
element("organization-decide-cancel").addEventListener("click", closeOrganizationDecide);
element("close-organization-decide").addEventListener("click", closeOrganizationDecide);
element("organization-cancel").addEventListener("click", openOrganizationCancel);
element("organization-cancel-confirm").addEventListener("click", () => void submitOrganizationCancel());
element("organization-cancel-keep").addEventListener("click", closeOrganizationCancel);
element("close-organization-cancel").addEventListener("click", closeOrganizationCancel);
element("organization-decide-dialog").addEventListener("cancel", (event) => {
  if (organizationBusy) event.preventDefault();
});
element("organization-decide-dialog").addEventListener("close", () => {
  const trigger = element("organization-detail").querySelector("button:not([disabled])");
  trigger?.focus();
});
element("organization-cancel-dialog").addEventListener("cancel", (event) => {
  if (organizationBusy) event.preventDefault();
});
element("organization-cancel-dialog").addEventListener("close", () => {
  if (!organizationBusy) organizationCancelTarget = null;
});
element("decay-run").addEventListener("click", () => void runDecayPass(false));
element("decay-force").addEventListener("click", () => void runDecayPass(true));
element("schedule-add").addEventListener("click", () => openScheduleForm(null));
element("schedule-kind").addEventListener("change", updateScheduleControls);
element("schedule-execution").addEventListener("change", (event) => {
  if (event.target.dataset.scheduleField) scheduleOptions?.edited.add(event.target.dataset.scheduleField);
});
element("schedule-create").addEventListener("click", () => void submitSchedule());
element("schedule-dialog-cancel").addEventListener("click", closeScheduleAdd);
element("close-schedule-dialog").addEventListener("click", closeScheduleAdd);
element("schedule-dialog").addEventListener("cancel", (event) => {
  if (scheduleBusy) event.preventDefault();
});
element("schedule-dialog").addEventListener("close", () => {
  if (!scheduleBusy) {
    element("schedule-dialog-status").textContent = "";
    scheduleEditTarget = null;
  }
});
element("schedule-toggle-confirm").addEventListener("click", () => void confirmScheduleToggle());
element("schedule-toggle-cancel").addEventListener("click", closeScheduleToggle);
element("close-schedule-toggle").addEventListener("click", closeScheduleToggle);
element("schedule-toggle-dialog").addEventListener("cancel", (event) => {
  if (scheduleToggleBusy) event.preventDefault();
});
element("schedule-toggle-dialog").addEventListener("close", () => {
  if (!scheduleToggleBusy) {
    element("schedule-toggle-status").textContent = "";
    scheduleToggleTarget = null;
  }
});
element("schedule-delete-confirm").addEventListener("click", () => void confirmScheduleDelete());
element("schedule-delete-cancel").addEventListener("click", closeScheduleDelete);
element("close-schedule-delete").addEventListener("click", closeScheduleDelete);
element("schedule-delete-dialog").addEventListener("cancel", (event) => {
  if (scheduleDeleteBusy) event.preventDefault();
});
element("schedule-delete-dialog").addEventListener("close", () => {
  if (!scheduleDeleteBusy) {
    element("schedule-delete-status").textContent = "";
    scheduleDeleteTarget = null;
  }
});
element("schedule-archived").addEventListener("change", () => void loadSchedules());
element("schedule-more").addEventListener("click", () => void loadSchedules(true));
element("memory-add-submit").addEventListener("click", () => void submitMemory());
element("memory-add-cancel").addEventListener("click", closeMemoryAdd);
element("close-memory-add").addEventListener("click", closeMemoryAdd);
element("memory-delete-confirm").addEventListener("click", () => void confirmMemoryForget());
element("memory-delete-cancel").addEventListener("click", closeMemoryForget);
element("close-memory-delete").addEventListener("click", closeMemoryForget);
element("memory-add-dialog").addEventListener("cancel", (event) => {
  if (memoryBusy) event.preventDefault();
});
element("memory-add-dialog").addEventListener("close", () => {
  if (!memoryBusy) element("memory-draft").value = "";
});
element("memory-delete-dialog").addEventListener("cancel", (event) => {
  if (memoryBusy) event.preventDefault();
});
element("memory-delete-dialog").addEventListener("close", () => {
  if (!memoryBusy) memoryForget = null;
});
element("memory-source-refresh").addEventListener("click", () => void reloadMemorySource());
element("memory-source-more").addEventListener("click", () => void loadMoreMemorySource());
element("memory-source-close").addEventListener("click", clearMemorySourceState);
element("close-memory-source").addEventListener("click", clearMemorySourceState);
element("memory-source-dialog").addEventListener("cancel", (event) => {
  event.preventDefault();
  clearMemorySourceState();
});
element("memory-source-dialog").addEventListener("close", () => clearMemorySourceState());
element("people-add").addEventListener("click", openPeopleAdd);
element("people-add-submit").addEventListener("click", () => void submitPeopleAdd());
element("people-add-cancel").addEventListener("click", closePeopleAdd);
element("close-people-add").addEventListener("click", closePeopleAdd);
element("people-add-dialog").addEventListener("cancel", (event) => {
  if (peopleBusy) event.preventDefault();
});
element("people-add-dialog").addEventListener("close", () => {
  if (!peopleBusy) element("people-add-name").value = "";
});
element("people-refresh").addEventListener("click", () => void loadPeople());
element("people-owner").addEventListener("click", () => void showOwnerPerson());
element("people-more").addEventListener("click", () => void loadPeople(true));
element("people-select").addEventListener("change", onPeopleSelectChange);
element("person-rename").addEventListener("submit", (event) => void submitPersonRename(event));
element("person-rename-name").addEventListener("input", onPersonRenameInput);
element("person-rename-discard").addEventListener("click", discardPersonRename);
element("account-bind").addEventListener("submit", (event) => void submitAccountBind(event));
element("accounts-more").addEventListener("click", () => void loadMoreAccounts());
element("account-unbind-confirm").addEventListener("click", () => void confirmAccountUnbind());
element("account-unbind-cancel").addEventListener("click", closeAccountUnbind);
element("close-account-unbind").addEventListener("click", closeAccountUnbind);
element("account-unbind-dialog").addEventListener("cancel", (event) => {
  if (peopleBusy) event.preventDefault();
});
element("account-unbind-dialog").addEventListener("close", () => {
  if (!peopleBusy) accountBindTarget = null;
});
element("doc-profile-save").addEventListener("click", () => void savePersonDoc("profile"));
element("doc-resident-save").addEventListener("click", () => void savePersonDoc("resident"));
element("doc-profile-discard").addEventListener("click", () => discardPersonDoc("profile"));
element("doc-resident-discard").addEventListener("click", () => discardPersonDoc("resident"));
element("doc-profile-history").addEventListener("click", () => openPersonDocHistory("profile"));
element("doc-resident-history").addEventListener("click", () => openPersonDocHistory("resident"));
element("doc-profile-content").addEventListener("input", () => onPersonDocInput("profile"));
element("doc-resident-content").addEventListener("input", () => onPersonDocInput("resident"));
element("person-doc-import").addEventListener("submit", (event) => void submitPersonDocImport(event));
element("person-erase-consent").addEventListener("change", updatePeopleEraseControls);
element("person-erase").addEventListener("click", openPersonErase);
element("person-erase-confirm").addEventListener("click", () => void confirmPersonErase());
element("person-erase-cancel").addEventListener("click", closePersonErase);
element("close-person-erase").addEventListener("click", closePersonErase);
element("person-erase-dialog").addEventListener("cancel", (event) => {
  if (peopleBusy) event.preventDefault();
});
element("person-erase-dialog").addEventListener("close", () => {
  if (!peopleBusy) personEraseTarget = null;
});
element("growth-refresh").addEventListener("click", () => void loadPersonaGrowth());
element("growth-rebuild").addEventListener("click", () => void rebuildPersonaGrowthNow());
element("batch-refresh").addEventListener("click", () => void loadReviewBatches());
element("batch-select").addEventListener("change", () => onBatchSelectChange());
element("batch-more").addEventListener("click", () => void loadMoreReviewBatches());
element("batch-submit").addEventListener("click", () => void submitReviewBatch());
element("batch-cancel").addEventListener("click", () => openBatchCancel());
element("batch-cancel-confirm").addEventListener("click", () => void confirmBatchCancel());
element("batch-cancel-cancel").addEventListener("click", () => element("batch-cancel-dialog").close());
element("close-batch-cancel").addEventListener("click", () => element("batch-cancel-dialog").close());
element("batch-cancel-dialog").addEventListener("close", () => {
  if (!batchBusy) batchCancelTarget = null;
});
element("batch-run-id").addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    event.preventDefault();
    void submitReviewBatch();
  }
});
element("batch-candidates").addEventListener("click", (event) => {
  const button = event.target.closest("button[data-candidate]");
  if (button) void decideReviewCandidate(button.dataset.candidate, button.dataset.decision);
});
element("skill-refresh").addEventListener("click", () => void loadSkills());
element("skill-new").addEventListener("click", () => {
  if (skillBusy) return;
  if (skillDirty) {
    skillSwitchTarget = "";
    element("skill-switch-copy").textContent = "重新开始新技能会放弃当前未保存的草稿。";
    element("skill-switch-dialog").showModal();
    element("skill-switch-title").focus();
    return;
  }
  newSkillDraft();
});
element("skill-more").addEventListener("click", () => void loadSkills({ more: true }));
element("skill-list").addEventListener("change", () => onSkillSelectChange());
element("skill-content").addEventListener("input", () => onSkillContentInput());
element("skill-save").addEventListener("click", () => void saveSkillDraft());
element("skill-discard").addEventListener("click", () => discardSkillDraft());
function cancelSkillSwitch() {
  // Revert synchronously: the native `close` event is asynchronous, and a stale
  // one can otherwise clobber a newer pending switch (macOS Chromium race).
  skillSwitchTarget = "";
  element("skill-switch-dialog").close();
  revertSkillSelection();
}
element("skill-switch-confirm").addEventListener("click", () => {
  const target = skillSwitchTarget;
  skillSwitchTarget = "";
  element("skill-switch-dialog").close();
  applySkillSwitch(target);
});
element("skill-switch-cancel").addEventListener("click", cancelSkillSwitch);
element("close-skill-switch").addEventListener("click", cancelSkillSwitch);
element("skill-switch-dialog").addEventListener("cancel", (event) => {
  // Esc: keep the current selection and clear the pending target synchronously.
  event.preventDefault();
  cancelSkillSwitch();
});
element("skill-history-more").addEventListener("click", () => void loadSkillHistory(true));
element("skill-enable").addEventListener("click", () => confirmSkillState("enabled", "审阅启用"));
element("skill-disable").addEventListener("click", () => confirmSkillState("disabled", "停用"));
element("skill-archive").addEventListener("click", () => confirmSkillState("archived", "归档"));
element("skill-restore").addEventListener("click", () => confirmSkillState("disabled", "恢复为停用"));
element("skill-export").addEventListener("click", () => void exportSkillZip());
element("skill-rollback").addEventListener("click", () => confirmSkillRollback());
element("skill-import-form").addEventListener("submit", (event) => void submitSkillImport(event));
element("skill-action-confirm").addEventListener("click", () => {
  const payload = skillConfirm;
  skillConfirmDone = true;
  element("skill-action-dialog").close();
  skillConfirmDone = false;
  skillConfirm = null;
  if (payload) void runSkillConfirm(payload);
});
element("skill-action-cancel").addEventListener("click", () => element("skill-action-dialog").close());
element("close-skill-action").addEventListener("click", () => element("skill-action-dialog").close());
element("skill-action-dialog").addEventListener("close", () => {
  if (!skillConfirmDone) skillConfirm = null;
});
element("extension-refresh").addEventListener("click", () => void loadExtensions());
element("extension-more").addEventListener("click", () => void loadExtensions({ more: true }));
element("extension-select").addEventListener("change", () => {
  const target = element("extension-select").value;
  if (target && target !== extSelected) void openExtensionDetail(target);
});
element("extension-market-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const source = element("extension-market-source").value.trim();
  if (source) void scanExtensionMarket(source);
});
element("extension-install-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const source = element("extension-source").value.trim();
  if (!source || extBusy) {
    element("extension-install-status").textContent = source ?
      "" : "请输入插件来源目录的绝对路径（内含 extension.json）。";
    return;
  }
  openExtensionConfirm("登记插件",
    "来源 " + source + "。登记只读取包快照、不执行任何代码；换包指纹后原授权失效，工具须重新逐个授权。",
    "登记插件", { source: source, extensionId: null, revision: 0 });
});
element("extension-candidates").addEventListener("click", (event) => {
  const button = event.target.closest("button[data-source]");
  if (button) confirmExtensionInstall(button);
});
element("extension-tools").addEventListener("change", () => syncExtensionControls());
element("extension-actions-refresh").addEventListener("click", () => void loadExtensionActions());
element("extension-actions-more").addEventListener("click", () => void loadExtensionActions(true));
element("mcp-work-refresh").addEventListener("click", () => void loadMcpServers());
element("mcp-server-select").addEventListener("change", () => {
  const target = element("mcp-server-select").value;
  if (target && target !== mcpWorkSelected) void openMcpServerDetail(target);
});
element("mcp-work-connect").addEventListener("click", () => void connectMcpServer());
element("mcp-catalog-refresh").addEventListener("click", () => void loadMcpCatalog());
element("mcp-catalog-more").addEventListener("click", () => void loadMcpCatalog(true));
element("mcp-authorization-batch").addEventListener("click", confirmMcpBatch);
element("mcp-calls-refresh").addEventListener("click", () => void loadMcpCalls());
element("mcp-calls-more").addEventListener("click", () => void loadMcpCalls(true));
element("mcp-oauth-start").addEventListener("click", () => void startMcpOAuth());
element("objects-refresh").addEventListener("click", () => void loadObjects());
element("objects-more").addEventListener("click", () => void loadObjects(true));
element("objects-download").addEventListener("click", () => void downloadSelectedObject());
element("objects-pin").addEventListener("click", () => void pinSelectedObject());
element("objects-attach").addEventListener("click", () => void attachSelectedImage());

/** 视觉来源：把选中对象经 prepare 校验登记为图像，加入当前会话的图片草稿。 */
async function attachSelectedImage() {
  const api = client;
  const row = objectsDetailRow;
  if (!api || objectsBusy || !row) return;
  const key = selection?.id || "";
  if ((imageDrafts.get(key) || []).length >= IMAGE_LIMIT) {
    element("objects-status").textContent = IMAGE_LIMIT_MESSAGE;
    return;
  }
  objectsBusy = true;
  syncObjectsControls();
  try {
    const record = await api.prepareImage(row.id, AbortSignal.timeout(15000));
    if (api !== client) return;
    const result = storeImageDraft(key || workspace.mainId || "", {
      objectId: row.id,
      width: Number(record.width) || 0,
      height: Number(record.height) || 0,
      bytes: Number(record.bytes) || Number(row.bytes) || 0,
    });
    element("objects-status").textContent = result === "full" ? IMAGE_LIMIT_MESSAGE
      : result === "duplicate" ? "这张图片已在校验列表里，随下一条消息附加。"
        : "图片已校验登记，切回主会话随下一条消息附加。这不代表模型已理解图片。";
  } catch (error) {
    if (api !== client) return;
    const status = error instanceof RequestError ? error.status : 0;
    element("objects-status").textContent =
      status === 404 ? "对象不存在或不在实例作用域，无法登记为图像。"
        : status === 422 ? "对象内容不是可校验的图像，无法附加。"
          : status === 503 ? "实例暂时无法校验图片，请稍后再试。"
            : "图片没有登记成功，请重试。";
  } finally {
    if (api === client) {
      objectsBusy = false;
      syncObjectsControls();
    }
  }
}
element("objects-list").addEventListener("click", (event) => {
  const button = event.target.closest("button[data-open]");
  if (button) void openObjectDetail(button.dataset.open);
});
element("mcp-catalog").addEventListener("click", (event) => {
  const button = event.target.closest("button[data-decide]");
  if (button) void decideMcpTool(button.dataset.toolId, button.dataset.decide === "grant");
});
element("mcp-work-disconnect").addEventListener("click", () => {
  const row = mcpWorkDetailRow;
  if (!row || mcpWorkBusy) return;
  openMcpConfirm("断开 MCP 服务器",
    row.name + "；停止传输并回到未连接状态。已授权的工具保持授权，重新连接后仍受原授权约束。",
    "断开", { kind: "disconnect" });
});
element("mcp-work-reset").addEventListener("click", () => {
  const row = mcpWorkDetailRow;
  if (!row || mcpWorkBusy) return;
  openMcpConfirm("重置 MCP 服务器状态",
    row.name + "；回到未连接状态并清除最近错误码。已是未连接时重复提交不会产生新状态。",
    "重置", { kind: "reset" });
});
element("mcp-action-confirm").addEventListener("click", () => {
  const payload = mcpActionConfirm;
  mcpActionConfirm = null;
  element("mcp-action-dialog").close();
  if (payload?.kind === "batch") void saveMcpBatch(payload);
  else if (payload) void runMcpLifecycle(payload.kind);
});
element("mcp-action-cancel").addEventListener("click", () => element("mcp-action-dialog").close());
element("close-mcp-action").addEventListener("click", () => element("mcp-action-dialog").close());
element("mcp-action-dialog").addEventListener("close", () => { mcpActionConfirm = null; });
element("extension-authorize").addEventListener("click", () => {
  const row = extDetailRow;
  const tools = selectedExtensionTools();
  if (!row || !tools.length || extBusy) return;
  openExtensionConfirm("授权所选工具",
    row.name + (row.version ? " " + row.version : "") + "；工具 " + tools.join("、") +
    "。授权即信任所选工具并停用旧授权；已排队的调用会被取消，换包指纹后须重新授权。",
    "授权并启用", { type: "authorize", tools: tools });
});
element("extension-disable").addEventListener("click", () => {
  const row = extDetailRow;
  if (!row || extBusy) return;
  openExtensionConfirm("停用插件",
    row.name + (row.version ? " " + row.version : "") +
    "；停用即撤销全部工具授权并取消已排队的调用。已是停用状态时重复提交不会产生新修订。",
    "停用并撤销授权", { type: "disable" });
});
element("extension-action-confirm").addEventListener("click", () => {
  const payload = extConfirm;
  extConfirmDone = true;
  element("extension-action-dialog").close();
  extConfirmDone = false;
  extConfirm = null;
  if (payload && payload.type === "authorize") void runExtensionAuthorize(payload);
  else if (payload && payload.type === "disable") void runExtensionDisable();
  else if (payload) void registerExtensionFlow(payload);
});
element("extension-action-cancel").addEventListener("click", () => element("extension-action-dialog").close());
element("close-extension-action").addEventListener("click", () => element("extension-action-dialog").close());
element("extension-action-dialog").addEventListener("close", () => {
  if (!extConfirmDone) extConfirm = null;
});
element("reflection-refresh").addEventListener("click", () => void loadReflections());
element("reflection-pending").addEventListener("change", () => onReflectionPickerChange("pending"));
element("reflection-approved").addEventListener("change", () => onReflectionPickerChange("approved"));
element("reflection-approve").addEventListener("click", () => void decideReflection("approve"));
element("reflection-reject").addEventListener("click", () => void decideReflection("reject"));
element("reflection-retract").addEventListener("click", () => void decideReflection("retract"));
element("reflection-edit").addEventListener("click", () => openReflectionEdit());
element("reflection-retract-confirm").addEventListener("click", () => void confirmRetraction());
element("reflection-retract-cancel").addEventListener("click", () => element("reflection-retract-dialog").close());
element("close-reflection-retract").addEventListener("click", () => element("reflection-retract-dialog").close());
element("reflection-retract-dialog").addEventListener("close", () => {
  if (!reflectionBusy) reflectionRetractTarget = null;
});
element("reflection-edit-save").addEventListener("click", () => void saveReflectionEdit());
element("reflection-edit-cancel").addEventListener("click", () => discardReflectionEdit());
element("close-reflection-edit").addEventListener("click", () => element("reflection-edit-dialog").close());
element("reflection-edit-dialog").addEventListener("close", () => {
  if (!reflectionBusy) {
    reflectionEditTarget = null;
    reflectionEditDraft = null;
  }
});
for (const field of EDIT_FIELD_IDS) {
  element("edit-" + field).addEventListener("input", () => onReflectionEditInput());
}
element("document-add").addEventListener("click", () => openDocumentForm());
element("document-import").addEventListener("click", () => element("document-import-file").click());
element("document-import-file").addEventListener("change", (event) => void importDocumentFile(event));
element("document-save").addEventListener("click", () => void submitDocument());
element("document-cancel").addEventListener("click", closeDocumentForm);
element("close-document").addEventListener("click", closeDocumentForm);
element("document-read-close").addEventListener("click", closeDocumentRead);
element("close-document-read").addEventListener("click", closeDocumentRead);
element("document-read-download").addEventListener("click", downloadDocument);
element("document-read-compare").addEventListener("click", () => void compareDocument());
element("document-compare-done").addEventListener("click", closeDocumentCompare);
element("close-document-compare").addEventListener("click", closeDocumentCompare);
element("document-read-edit").addEventListener("click", () => {
  const doc = documentReading;
  const latest = documentReadLatest;
  if (!doc || documentBusy || (latest && doc.revision !== latest.revision)) return;
  closeDocumentRead();
  openDocumentForm(doc);
});
element("document-read-latest").addEventListener("click", () => {
  if (!documentReadLatest) return;
  documentReading = documentReadLatest;
  renderDocumentRead(documentReadLatest);
  element("document-read-status").textContent = "";
});
element("document-rebuild-index").addEventListener("click", () => void rebuildDocumentIndex());
element("document-more").addEventListener("click", () => void loadDocuments(true));
element("document-history-more").addEventListener("click", () => void loadMoreDocumentHistory());
element("document-search-form").addEventListener("submit", (event) => void searchDocuments(event));
element("document-search").addEventListener("input", () => {
  const value = element("document-search").value;
  element("document-search-clear").hidden = !value;
  if (!value) clearDocumentSearch();
});
element("document-search-clear").addEventListener("click", clearDocumentSearch);
element("document-delete-confirm").addEventListener("click", () => void confirmDocumentForget());
element("document-delete-cancel").addEventListener("click", closeDocumentForget);
element("close-document-delete").addEventListener("click", closeDocumentForget);
element("document-dialog").addEventListener("cancel", (event) => {
  if (documentBusy) event.preventDefault();
});
element("document-dialog").addEventListener("close", () => {
  if (!documentBusy) documentEdit = null;
});
element("document-read-dialog").addEventListener("cancel", (event) => {
  event.preventDefault();
  closeDocumentRead();
});
element("document-delete-dialog").addEventListener("cancel", (event) => {
  if (documentBusy) event.preventDefault();
});
element("document-delete-dialog").addEventListener("close", () => {
  if (!documentBusy) documentForget = null;
});
element("clarification-form").addEventListener("submit", (event) => {
  event.preventDefault();
  void submitClarification();
});
element("clarification-skip").addEventListener("click", () => void skipClarification());
element("decision-recheck").addEventListener("click", () => void recheckDecisions());
element("clarification-questions").addEventListener("input", updateClarificationSubmit);
element("clarification-questions").addEventListener("change", updateClarificationSubmit);
element("close-approval").addEventListener("click", () => approvalDialog.close());
element("approval-cancel").addEventListener("click", () => approvalDialog.close());
element("approval-confirm").addEventListener("click", () => {
  const resolve = approvalConfirm;
  approvalConfirm = null;
  approvalDialog.close();
  resolve?.(true);
});
approvalDialog.addEventListener("close", () => {
  element("approval-dialog-error").textContent = "";
  const resolve = approvalConfirm;
  approvalConfirm = null;
  resolve?.(false);
});
draft.addEventListener("input", () => setSendState());
draft.addEventListener("keydown", (event) => {
  if (event.key !== "Enter" || event.shiftKey || event.isComposing || event.altKey ||
    event.ctrlKey || event.metaKey) return;
  event.preventDefault();
  if (!send.disabled) element("composer").requestSubmit();
});
element("dock-more").addEventListener("click", () => {
  const extra = element("dock-extra");
  const open = extra.hidden;
  extra.hidden = !open;
  element("dock-more").setAttribute("aria-expanded", String(open));
  if (open) void loadTurnSkills();
});
element("skill-turn-clear").addEventListener("click", () => {
  for (const option of element("skill-turn").options) option.selected = false;
  element("skill-turn-status").textContent = "已清空本轮技能选择。";
});
element("skill-turn").addEventListener("change", () => {
  const select = element("skill-turn");
  const chosen = [...select.selectedOptions];
  if (chosen.length > 4) {
    chosen.slice(4).forEach((option) => {
      option.selected = false;
    });
    element("skill-turn-status").textContent = "本轮最多 4 个技能，已保留前 4 个。";
    return;
  }
  element("skill-turn-status").textContent = chosen.length ?
    "本轮使用 " + chosen.length + " 个技能。" : "最多选 4 个；不选则按空间设置。";
});
element("image-file").addEventListener("change", () => {
  const file = element("image-file").files[0];
  element("image-file").value = "";
  if (file) void addImageDraft(file);
});
messages.addEventListener("scroll", () => {
  rememberReadingPosition();
  syncJumpLatest();
}, { passive: true });
element("jump-latest").addEventListener("click", jumpToLatest);
element("queue-send").addEventListener("click", () => void sendQueuedHead());

/** 空间名称表单：空实例新建 / 已有空间重命名共用一个对话框；409 后保留本地草稿等待核对。 */
let agentNameMode = "create";
let agentNameRevision = 0;
let agentNameBusy = false;
const agentNameDrafts = new Map();
let newAgentDraft = "";

function agentNameMessage(error) {
  if (error instanceof RequestError) {
    if (error.status === 409) return "空间已在其他地方更新。关闭后重新打开，核对最新名称再保存。";
    if (error.status === 401) return "凭据未通过验证。请检查后再试。";
    if (error.status === 403) return "这个令牌没有访问该实例的权限。";
    if (error.status === 404) return "这个空间已经不存在。请重新连接后核对空间列表。";
    if (error.status === 422) return "实例拒绝了这次修改。请检查名称（1 到 100 个字符）后重试。";
    return "实例拒绝了这次修改，请稍后重试。";
  }
  if (error instanceof TransportError || error?.name === "TimeoutError") {
    return "暂时无法连接实例。确认实例已启动后再试。";
  }
  return "空间变更结果尚未确认；请重新连接并核对空间列表，再决定是否重试。";
}

async function loadAgentName() {
  if (!client || !connection.agentId || agentNameMode !== "rename") return;
  const current = { agent: connection.agentId };
  try {
    const record = await client.agent(connection.agentId);
    if (current.agent !== connection.agentId || agentNameMode !== "rename") return;
    agentNameRevision = record.revision;
    element("agent-name-copy").textContent =
      "当前名称：" + record.name + "。只修改显示名称，会话、配置和权限保持原归属。";
    const input = element("agent-name-input");
    if (!input.value) input.value = record.name;
  } catch (error) {
    if (current.agent !== connection.agentId || agentNameMode !== "rename") return;
    element("agent-name-status").textContent = agentNameMessage(error);
  }
}

function openAgentNameDialog(nextMode) {
  if (agentNameBusy) return;
  agentNameMode = nextMode;
  agentNameRevision = 0;
  const title = element("agent-name-title");
  const copy = element("agent-name-copy");
  const input = element("agent-name-input");
  const confirm = element("agent-name-confirm");
  element("agent-name-status").textContent = "";
  if (nextMode === "create") {
    title.textContent = "新建 Agent 空间";
    copy.textContent = "创建并切换到独立空间，使用新的默认配置，不复制当前空间的消息、记忆、模型凭据或权限。";
    confirm.textContent = "创建并切换";
    input.value = newAgentDraft;
  } else {
    title.textContent = "重命名空间";
    copy.textContent = "正在读取空间当前名称…";
    confirm.textContent = "保存名称";
    input.value = agentNameDrafts.get(connection.agentId) ?? "";
    void loadAgentName();
  }
  element("agent-name-dialog").showModal();
  title.focus();
  input.select();
}

async function submitAgentName() {
  if (agentNameBusy) return;
  const input = element("agent-name-input");
  const status = element("agent-name-status");
  const name = input.value.trim();
  if (!name) {
    status.textContent = "空间名称不能为空。";
    input.focus();
    return;
  }
  if (agentNameMode === "rename" && !agentNameRevision) {
    status.textContent = "还没读到空间当前版本，稍候片刻或关闭后重新打开。";
    return;
  }
  // 空实例新建时全局 client 还不存在（首连停在 needs_agent）：用内存里的令牌临时建一个。
  const api = client ?? (lastToken ? new WorkbenchClient(lastToken) : null);
  if (!api) {
    status.textContent = "还没有连接实例。";
    return;
  }
  agentNameBusy = true;
  element("agent-name-confirm").disabled = true;
  try {
    if (agentNameMode === "create") {
      const created = await api.createAgent(name);
      newAgentDraft = "";
      connection.agentId = created.id;
      element("agent-name-dialog").close();
      // 直接以新空间为选定目标重走连接流程；adoptWorkspace 会载入主会话。
      void connectWith(lastToken);
      return;
    }
    const updated = await api.renameAgent(connection.agentId, name, agentNameRevision);
    agentNameDrafts.delete(updated.id);
    const entry = connection.agents.find((item) => item.id === updated.id);
    if (entry) entry.name = updated.name;
    if (connection.agentId === updated.id) {
      workspace = { ...workspace, name: updated.name };
      element("workspace-persona").textContent = updated.name;
      if (selection?.rows) renderMessages(selection.rows, isFollowingMessages());
    }
    renderSettings();
    element("agent-name-dialog").close();
  } catch (error) {
    // 失败一律保留本地草稿：新建草稿供下次打开还原，重命名草稿等 409 核对后继续。
    if (agentNameMode === "create") newAgentDraft = input.value;
    else agentNameDrafts.set(connection.agentId, input.value);
    status.textContent = agentNameMessage(error);
  } finally {
    agentNameBusy = false;
    element("agent-name-confirm").disabled = false;
  }
}

element("agent-name-cancel").addEventListener("click", () => element("agent-name-dialog").close());
element("agent-name-close").addEventListener("click", () => element("agent-name-dialog").close());
element("agent-name-confirm").addEventListener("click", () => void submitAgentName());
element("rename-space").addEventListener("click", () => openAgentNameDialog("rename"));

element("erase-cancel").addEventListener("click", () => element("erase-dialog").close());
element("close-erase").addEventListener("click", () => element("erase-dialog").close());
element("erase-confirm").addEventListener("click", async () => {
  const target = eraseTarget;
  const session = selection;
  const api = client;
  if (!target?.id || !api) return;
  const confirm = element("erase-confirm");
  confirm.disabled = true;
  element("erase-status").textContent = "正在遗忘…";
  try {
    await api.forgetMessage(target.id, AbortSignal.timeout(10000));
    if (api !== client) return;
    element("erase-dialog").close();
    if (session && selection?.id === session.id) {
      await loadConversation(selection);
      notifySession("已遗忘。此前历史已退出后续上下文，新消息将建立新的上下文范围。");
    }
  } catch (error) {
    if (error instanceof RequestError && error.status === 401) {
      element("erase-dialog").close();
      expireConnection();
      return;
    }
    element("erase-status").textContent =
      error instanceof RequestError && error.status >= 400 && error.status < 500 ?
        "这条消息未能遗忘，请稍后再试或核查权限。" :
        "遗忘结果待确认；重开这段会话核对它是否已消失。";
  } finally {
    confirm.disabled = false;
  }
});
window.addEventListener("resize", syncJumpLatest);
document.addEventListener("keydown", (event) => {
  if (!openedPane || document.querySelector("dialog[open]")) return;
  if (event.key === "Escape") {
    event.preventDefault();
    closePane();
  }
  if (event.key === "Tab") {
    const pane = element(openedPane + "-pane");
    const choices = [...pane.querySelectorAll("button:not(:disabled), input:not(:disabled)")]
      .filter((control) => !control.closest("[hidden]"));
    const first = choices[0];
    const last = choices.at(-1);
    if (!pane.contains(document.activeElement) || document.activeElement === (event.shiftKey ? first : last)) {
      event.preventDefault();
      (event.shiftKey ? last : first)?.focus();
    }
  }
});
narrow.addEventListener("change", () => {
  closePane(false);
  syncPaneVisibility();
});
/**
 * 记录最近一次输入方式，让焦点环只服务键盘导航。
 * 浏览器原生 :focus-visible 会把鼠标点出的焦点在按修饰键后改判为键盘焦点，
 * 导致点过的会话项、按钮凭空出现描边；这里用显式标记覆盖该判定。
 */
function bindInputModality() {
  const root = document.documentElement;
  const NAVIGATION_KEYS = new Set([
    "Tab", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Home", "End", "PageUp", "PageDown",
  ]);
  const isTyping = (target) => target instanceof Element &&
    Boolean(target.closest("input, textarea, select, [contenteditable]"));
  const mark = (value) => root.setAttribute("data-input", value);
  mark("keyboard");
  document.addEventListener("pointerdown", () => mark("pointer"), { capture: true, passive: true });
  document.addEventListener("keydown", (event) => {
    if (!isTyping(event.target) && NAVIGATION_KEYS.has(event.key)) mark("keyboard");
  }, { capture: true, passive: true });
  // 浏览器在修饰键 keydown 的默认动作里才把焦点改判成键盘态，keydown 阶段打标会被覆盖。
  // keyup 时复核：没有文本输入也没有导航键，就还原为指针输入。
  document.addEventListener("keyup", (event) => {
    if (!isTyping(event.target) && !NAVIGATION_KEYS.has(event.key)) mark("pointer");
  }, { capture: true, passive: true });
  // 焦点落入控件时再复核一次：修饰键的默认动作可能刚把指针焦点改判成键盘态。
  document.addEventListener("focusin", (event) => {
    if (!isTyping(event.target) && root.getAttribute("data-input") === "pointer") mark("pointer");
  }, { capture: true, passive: true });
  window.addEventListener("blur", () => mark("keyboard"));
}

syncPaneVisibility();
bindInputModality();
bindThemeControls();
renderConnection();
if (mode === "preview") {
  adoptWorkspace(undefined, demoWorkspace);
} else {
  applyFeatureFragment();
  void bootInstance();
}
