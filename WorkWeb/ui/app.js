import {
  BootstrapError,
  ProtocolError,
  RequestError,
  TransportError,
  WorkbenchClient,
  bootstrapLocalToken,
} from "./api.js?v=c2a215c2";
import { approvalLabel, clearWorkerDetail, readApprovals, runLabels, selectDirectoryFeature, showDirectoryPage, showWorkPage, workTitles } from "./work-pages.js?v=16";
import { demoContents, demoThreads, demoWork, demoWorkspace } from "./demo.js?v=5";
import { featureById } from "./feature-directory.js?v=3";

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
const drafts = new Map();
/** 每个会话待附加的图片记录（object_id/width/height/bytes），只留在内存里。 */
const imageDrafts = new Map();
/** 当前会话消息缩略图用的 objectURL，切会话或重渲染时回收。 */
let imageUrls = [];
/** 每个会话的本地发送队列（网络失败时入队，显式重发复用原幂等键），只留在内存里。 */
const sendQueue = new Map();
let queueSending = false;
let eraseTarget = null;
/** 实时事件流的唯一连接：失效通知驱动链路与运行摘要刷新，内容仍走常规查询。 */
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
      void loadConversation(current);
      void refreshActivitySummary(current);
    }
    return;
  }
  const runIds = Array.isArray(data?.run_ids) ?
    data.run_ids.filter((runId) => typeof runId === "string" && runId) : [];
  if (!current || !runIds.length) return;
  for (const runId of runIds) {
    const chain = current.chains.get(runId);
    if (chain) void chain.refresh();
  }
  void refreshActivitySummary(current);
}

const QUEUE_LIMIT = 20;
const QUEUE_TEXT_LIMIT = 4000;
// 服务端单次返回最近 50 条消息（repository.messages 默认 limit=50），
// 响应没有总量或 has_more 提示——是否被截断只能按条数达到上限来推测，
// 翻页/完整导出合同登记为独立后端依赖（见台账 W04.4）。
const MESSAGE_PAGE_CAP = 50;
const positions = new Map();
let conversationFocus = null;
const artifactSelections = new Map();
const uncertainSends = new Map();

const terminalRuns = new Set(["succeeded", "failed", "cancelled", "interrupted"]);
const dateFormat = new Intl.DateTimeFormat("zh-CN", { month: "short", day: "numeric" });
const timeFormat = new Intl.DateTimeFormat("zh-CN", { hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
// The same-origin development entry is mounted under /workweb/. Any other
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
let currentModelId = "";
let modelCreateBusy = false;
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
let workRevision = 0;
/** 页头 h1 在主会话里显示的文案：会话标题，或者连接前的「主会话」。 */
let sessionHeadText = "主会话";
/**
 * 页头 h1 的唯一真源。主会话显示会话欢迎语，工具页换成业务标题——
 * 从目录或侧栏进入工作页时，页头先回答「这里是什么」。
 */
function renderSessionHead() {
  element("session-title").textContent =
    page === "conversation" ? sessionHeadText : (workTitles[page] || "主会话");
}
let approvalDecision = null;
let approvalConfirm = null;
let clarificationBusy = false;
let renderedClarification = "";
let renderedClarificationRequest = null;
let bindingBusy = false;
let reviseBusy = false;
let revisionAwaiting = null;
let memoryBusy = false;
let memoryForget = null;
let memorySearchToken = 0;
let scheduleBusy = false;
let scheduleRows = [];
let scheduleToggleBusy = false;
let scheduleToggleTarget = null;
let scheduleDeleteBusy = false;
let scheduleDeleteTarget = null;
let scheduleEditTarget = null;
let documentBusy = false;
let documentEdit = null;
let documentReading = null;
let documentForget = null;
let documentReadToken = 0;
let documentReadLatest = null;
let documentHistoryRows = [];
let documentIndexData = null;
let documentSearchToken = 0;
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
  const render = (pref) => {
    for (const option of options) {
      const selected = option.dataset.themeChoice === pref;
      option.setAttribute("aria-checked", String(selected));
      option.tabIndex = selected ? 0 : -1;
    }
  };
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
        admin: true,
      };
    case "failed":
      return {
        ...(failures[connection.problem] || failures.startup),
        admin: false,
      };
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
  document.body.dataset.runtime = runtime;
  document.body.dataset.connection = connection.phase;
  element("workspace").dataset.ready = String(ready);
  const capsule = element("connection-status");
  capsule.textContent = connectionLabel();
  capsule.dataset.state = connectionTone();
  element("connection-view").hidden = ready || directoryOpen;
  element("session-head").hidden = !ready;
  element("conversation-view").hidden = !ready || page !== "conversation";
  element("work-view").hidden = (!ready && !directoryOpen) || page === "conversation";
  for (const control of document.querySelectorAll("[data-page]")) control.disabled = !ready;
  element("session-search").disabled = !ready;
  element("workspace-persona").textContent = ready ? workspace.name : "本机实例";
  element("session-footer").textContent = ready ? "草稿仅保留在当前页面" : "连接后可读取会话";
  const empty = element("artifact-empty");
  empty.querySelector("p").textContent = ready ? "这段会话还没有产物。" : "还没有连接实例。";
  empty.querySelector("span").textContent = ready ?
    "完成的清单、文档或其他交付物会显示在这里。" : "连接后可以读取这个实例的产物。";
  if (!ready && !directoryOpen) {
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
  element("connection-admin").hidden = !copy.admin;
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
  approvalDecision = null;
  clarificationBusy = false;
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
  element("session-context").textContent = "";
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
  messageEmpty.textContent = "让人物在数字具身中真实地生活。";
  imageDrafts.clear();
  renderImageDrafts();
  renderMessages([], false);
  renderSessions();
}

function adoptWorkspace(api, nextWorkspace, { keepDrafts = false } = {}) {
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
  }
  applyFeatureFragment();
}

function preserveDraft() {
  if (selection && draft.value.trim()) drafts.set(selection.id, draft.value);
}

function expireConnection() {
  if (mode !== "instance" || !isReady()) return;
  preserveDraft();
  restoreDrafts = true;
  receiptCheck?.abort();
  receiptCheck = undefined;
  selection?.controller.abort();
  artifactRequest?.controller.abort();
  artifactRequest = undefined;
  client = undefined;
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
  await connectWith(token);
}

function connectionMessage(error) {
  if (error instanceof RequestError && error.status === 401) return "凭据未通过验证。请检查后再试。";
  if (error instanceof RequestError && error.status === 403) return "这个令牌没有访问该实例的权限。";
  if (error instanceof TransportError) return "暂时无法连接实例。确认实例已启动后再试。";
  if (error?.name === "TimeoutError") return "实例响应超时。确认实例已启动后再试。";
  if (error instanceof ProtocolError) return "实例返回了无法读取的响应。刷新或重试后再看。";
  return "暂时无法连接实例。";
}

async function connectWith(token) {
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
      // 空实例时连接对话框留着没有意义：关掉它，露出连接视图上的「新建空间」入口。
      settings.close();
      setPhase("needs_agent");
      return false;
    }
    const chosen = agents.find((agent) => agent.id === connection.agentId) ?? agents[0];
    api.select(chosen);
    const meta = await api.workspace(signal());
    if (attempt.signal.aborted) return false;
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
  client = undefined;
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
let credentialDeleteArmed = false;
let credentialDeleteTimer = 0;
const CREDENTIAL_STATES = {
  ready: "允许尝试使用",
  changing: "修改执行中",
  unknown: "待人工核查",
  revoked: "已撤销使用",
};

function credentialBusyControls() {
  for (const id of ["credential-refresh", "credential-register", "credential-save",
    "credential-delete", "credential-review-submit"]) {
    element(id).disabled = credentialBusy;
  }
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
  element("credential-delete").hidden = !credentialDetail;
}

async function loadCredentialList() {
  const api = client;
  if (!api || !isReady()) {
    element("credential-section").hidden = true;
    return;
  }
  element("credential-section").hidden = false;
  const status = element("credential-status");
  status.dataset.tone = "muted";
  status.textContent = "正在读取凭据引用…";
  credentialBusy = true;
  credentialBusyControls();
  try {
    const result = await api.credentialsPage("", AbortSignal.timeout(10000));
    if (api !== client) return;
    credentialRows = result.items.slice(0, 200);
    credentialNextAfter = result.items.length === 100 ? result.nextAfter : "";
    status.textContent = credentialRows.length ? "" : "还没有凭据引用。登记后可写入密钥并核查授权。";
    status.dataset.tone = "muted";
    if (credentialSelected && !credentialRows.some((row) => row.id === credentialSelected)) {
      credentialSelected = "";
      credentialDetail = null;
    }
    renderCredentialList();
    if (credentialSelected) await loadCredentialDetail();
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    delete status.dataset.tone;
    status.textContent = "暂时无法读取凭据引用。";
  } finally {
    credentialBusy = false;
    credentialBusyControls();
  }
}

async function loadCredentialDetail() {
  const api = client;
  if (!api || !credentialSelected) return;
  const status = element("credential-status");
  const state = element("credential-state");
  const tech = element("credential-tech");
  try {
    const detail = await api.credential(credentialSelected, AbortSignal.timeout(10000));
    if (api !== client) return;
    credentialDetail = detail;
    state.textContent = (CREDENTIAL_STATES[detail.state] || detail.state || "未知状态") +
      "。此状态只代表所有者授权，不证明密钥或账号有效。";
    tech.textContent = "修订 " + (detail.revision ?? "?") + " · 授权代次 " + (detail.authorityEpoch ?? "?") +
      " · 引用指纹 " + (detail.fingerprint ? detail.fingerprint.slice(0, 16) + "…" : "—");
    // 核查表单平时收起；结果未知（唯一需要它的场景）自动展开。
    element("credential-review-wrap").open = detail.state === "unknown";
    renderCredentialList();
    const [operations, reviews] = await Promise.all([
      api.credentialHistory(detail.id, false, AbortSignal.timeout(10000)),
      api.credentialHistory(detail.id, true, AbortSignal.timeout(10000)),
    ]);
    if (api !== client) return;
    const lines = [];
    for (const row of operations) {
      lines.push("操作 " + (row.operation || "?") + " → " + (row.state || "?") +
        (row.errorCode ? "（" + row.errorCode + "）" : "") + (row.at ? " · " + row.at : ""));
    }
    for (const row of reviews) {
      lines.push("核查 " + (row.decision === "revoke" ? "撤销未来使用" : "允许未来尝试使用") +
        (row.evidence ? " · " + row.evidence : "") + (row.at ? " · " + row.at : ""));
    }
    status.dataset.tone = "muted";
    status.textContent = lines.length ? lines.join("\n") : "这条引用还没有操作或核查记录。";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    delete status.dataset.tone;
    status.textContent = "暂时无法读取这条凭据的详情。";
  }
}

async function registerCredential() {
  const api = client;
  if (!api || credentialBusy) return;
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
    await api.registerCredential(reference, AbortSignal.timeout(15000));
    if (api !== client) return;
    element("credential-secret").value = "";
    element("credential-ref-input").value = "";
    credentialSelected = "";
    await loadCredentialList();
    // 列表刷新会重写状态行：成功文案放在最后，避免被覆盖。
    status.dataset.tone = "success";
    status.textContent = "已登记「" + reference + "」：允许未来尝试使用，尚未写入密钥值。";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    delete status.dataset.tone;
    if (error instanceof RequestError && error.status === 422) {
      status.textContent = "引用名称不符合要求：只允许字母数字与 . _ : / -。";
    } else {
      status.textContent = "暂时无法登记引用。可以再试一次。";
    }
  } finally {
    credentialBusy = false;
    credentialBusyControls();
  }
}

async function saveCredential() {
  const api = client;
  if (!api) return;
  const status = element("credential-status");
  if (credentialBusy) {
    status.textContent = "正在处理另一个凭据操作，请稍候再试。";
    return;
  }
  // 引用名优先手填，其次详情，最后从列表选中项解析：列表选中即可写入，不必等详情载完。
  const selected = credentialRows.find((row) => row.id === credentialSelected);
  const reference = element("credential-ref-input").value.trim() ||
    (credentialDetail ? credentialDetail.reference : "") ||
    (selected ? selected.reference : "");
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
  // 先清空输入：无论成败，密钥都不应留在页面上。
  element("credential-secret").value = "";
  try {
    await api.saveCredential(reference, value, AbortSignal.timeout(15000));
    if (api !== client) return;
    if (credentialSelected && credentialDetail && credentialDetail.reference === reference) {
      await loadCredentialDetail();
    } else {
      await loadCredentialList();
    }
    // 刷新会重写状态行：确认文案放最后。
    status.dataset.tone = "success";
    status.textContent = "凭据修改已完成并记录；密钥值已从页面清空。";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    delete status.dataset.tone;
    if (error instanceof RequestError && error.status === 409) {
      status.textContent = "这条引用正在修改执行中（changing），等当前操作结束或核查后再试。";
    } else if (error instanceof RequestError && error.status === 503) {
      status.textContent = "凭据存储暂时不可用，结果未知；等待人工核查后才能继续。";
      await loadCredentialList();
    } else {
      status.textContent = "凭据修改没有确认完成；请核对实例审计后再决定是否重试。";
    }
  } finally {
    credentialBusy = false;
    credentialBusyControls();
  }
}

async function deleteCredential() {
  const api = client;
  if (!api || credentialBusy) return;
  const reference = credentialDetail ? credentialDetail.reference : element("credential-ref-input").value.trim();
  const status = element("credential-status");
  if (!reference) {
    status.textContent = "先从列表选择凭据或填写引用名称。";
    return;
  }
  // 二次确认：第一次点击只武装按钮，5 秒内再点才执行。
  if (!credentialDeleteArmed) {
    credentialDeleteArmed = true;
    element("credential-delete").textContent = "确认删除？再点一次";
    clearTimeout(credentialDeleteTimer);
    credentialDeleteTimer = setTimeout(() => {
      credentialDeleteArmed = false;
      element("credential-delete").textContent = "删除凭据";
    }, 5000);
    status.dataset.tone = "muted";
    status.textContent = "将删除引用 " + reference + " 的密钥并撤销未来使用（投递授权也会撤销）；再点一次确认。";
    return;
  }
  credentialDeleteArmed = false;
  clearTimeout(credentialDeleteTimer);
  element("credential-delete").textContent = "删除凭据";
  credentialBusy = true;
  credentialBusyControls();
  status.dataset.tone = "muted";
  status.textContent = "正在删除凭据…";
  try {
    await api.deleteCredential(reference, AbortSignal.timeout(15000));
    if (api !== client) return;
    credentialSelected = "";
    credentialDetail = null;
    await loadCredentialList();
    // 列表刷新会重写状态行：确认文案放最后。
    status.dataset.tone = "success";
    status.textContent = "凭据已删除，未来使用已撤销。";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    delete status.dataset.tone;
    status.textContent = "删除没有确认完成；请核对实例审计后再决定是否重试。";
  } finally {
    credentialBusy = false;
    credentialBusyControls();
  }
}

async function submitCredentialReview() {
  const api = client;
  if (!api || credentialBusy) return;
  const target = credentialDetail;
  if (!target || target.state !== "unknown") {
    element("credential-status").textContent = "只有结果未知的凭据需要人工核查。";
    return;
  }
  const decision = element("credential-decision").value;
  const evidence = element("credential-evidence").value.trim();
  const status = element("credential-status");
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
      revision: target.revision,
      authority_epoch: target.authorityEpoch,
      fingerprint: target.fingerprint,
      policy: target.policy,
      decision,
      evidence,
    }, AbortSignal.timeout(15000));
    if (api !== client) return;
    element("credential-evidence").value = "";
    await loadCredentialList();
    // 列表与详情刷新会重写状态行：核查结论放最后。
    status.dataset.tone = "success";
    status.textContent = decision === "revoke" ?
      "已撤销未来使用；历史未知操作仍保留，投递需要重新审批。" :
      "核查完成：允许未来尝试使用。";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    delete status.dataset.tone;
    if (error instanceof RequestError && error.status === 409) {
      status.textContent = "凭据还有未完成的实际操作；等待回收结束后再核查。";
    } else if (error instanceof RequestError && (error.status === 409 || error.status === 422)) {
      status.textContent = "核查已被拒绝：引用可能已变化，刷新后按最新状态重新填写。";
    } else {
      status.textContent = "暂时无法提交核查。可以再试一次。";
    }
  } finally {
    credentialBusy = false;
    credentialBusyControls();
  }
}

function updateModelDialogControls() {
  for (const id of ["model-name", "model-identifier", "model-base-url",
    "model-create", "model-dialog-cancel", "close-model-dialog"]) {
    element(id).disabled = modelCreateBusy;
  }
}

async function openModelDialog() {
  const api = client;
  if (!api || !isReady()) return;
  modelEditTarget = null;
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
    modelCreateBusy = false;
    updateModelDialogControls();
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

async function switchSelectedModel() {  const api = client;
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
}

function openScheduleAdd() {
  if (!client || page !== "files") return;
  scheduleEditTarget = null;
  element("schedule-dialog-title").textContent = "新建计划";
  element("schedule-dialog-copy").textContent = "创建一个每天固定时间的提醒；默认未启用，启用后才会运行。";
  element("schedule-create").textContent = "创建";
  element("schedule-dialog-note").textContent = "创建后默认未启用；启用后才会运行。";
  element("schedule-name").value = "";
  element("schedule-time").value = "09:00";
  element("schedule-prompt").value = "";
  element("schedule-dialog-status").textContent = "";
  scheduleBusy = false;
  updateScheduleControls();
  element("schedule-dialog").showModal();
  element("schedule-name").focus();
}

function openScheduleEdit(row) {
  if (!client || page !== "files" || !row) return;
  const match = /^(\d{1,2}) (\d{1,2}) \* \* \*$/.exec(String(row.value.expression || ""));
  if (row.value.kind !== "cron" || !match) {
    element("schedule-status").textContent = "这条计划的周期不是每天固定时间，暂不能在这里编辑。";
    return;
  }
  const hour = Number(match[2]);
  const minute = Number(match[1]);
  if (hour > 23 || minute > 59) {
    element("schedule-status").textContent = "这条计划的时间格式暂不支持编辑。";
    return;
  }
  scheduleEditTarget = row;
  element("schedule-dialog-title").textContent = "编辑计划";
  element("schedule-dialog-copy").textContent = "修改名称、每天时间与提醒内容；启用状态与周期类型不变。";
  element("schedule-create").textContent = "保存";
  element("schedule-dialog-note").textContent = "保存不会改变启用状态；启用后才会运行。";
  element("schedule-name").value = row.name;
  element("schedule-time").value = String(hour).padStart(2, "0") + ":" + String(minute).padStart(2, "0");
  element("schedule-prompt").value = String(row.value.prompt || "");
  element("schedule-dialog-status").textContent = "";
  scheduleBusy = false;
  updateScheduleControls();
  element("schedule-dialog").showModal();
  element("schedule-name").focus();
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
  const time = element("schedule-time").value;
  const status = element("schedule-dialog-status");
  if (!name || !prompt || !time) {
    status.textContent = "名称、时间和提醒内容都要有。";
    element(!name ? "schedule-name" : !time ? "schedule-time" : "schedule-prompt").focus();
    return;
  }
  const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  scheduleBusy = true;
  updateScheduleControls();
  status.dataset.tone = "muted";
  status.textContent = target ? "正在保存…" : "正在创建…";
  try {
    let savedName = name;
    if (target) {
      const [hour, minute] = time.split(":").map((value) => Number(value));
      const value = { ...target.value, expression: `${minute} ${hour} * * *`, prompt };
      const saved = await api.saveSchedule(
        { ...target, name, value }, target.enabled, AbortSignal.timeout(15000),
      );
      savedName = String(saved.name || name);
    } else {
      await api.createSchedule({ name, prompt, time, timezone }, AbortSignal.timeout(15000));
    }
    if (api !== client) return;
    element("schedule-dialog").close();
    await loadSchedules();
    element("schedule-status").textContent = (target ? "已保存「" : "已创建「") + savedName +
      "」" + (target ? "。" : "，每天 " + time + "，默认未启用。");
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      element("schedule-dialog").close();
      expireConnection();
      return;
    }
    if (target && error instanceof RequestError && (error.status === 409 || error.status === 404)) {
      element("schedule-dialog").close();
      await loadSchedules();
      element("schedule-status").textContent = "计划已经变化，已重新读取。";
      return;
    }
    delete status.dataset.tone;
    status.textContent = error instanceof RequestError && error.status === 422 ?
      "名称、时间或提醒内容不符合要求。" : "暂时无法保存计划。可以再试一次。";
  } finally {
    scheduleBusy = false;
    scheduleEditTarget = null;
    updateScheduleControls();
  }
}

function formatMoment(value) {
  const date = new Date(String(value || ""));
  if (Number.isNaN(date.getTime())) return String(value || "");
  return date.toLocaleString("zh-CN", {
    hour12: false, month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
  });
}

function schedulePattern(value) {
  if (value.kind === "interval" && Number.isInteger(value.interval_seconds)) {
    return "每 " + Math.max(1, Math.round(value.interval_seconds / 60)) + " 分钟";
  }
  if (value.kind === "once" && value.start_at) return "一次 · " + formatMoment(value.start_at);
  const expression = String(value.expression || "");
  return expression + (value.timezone ? " · " + String(value.timezone) : "");
}

async function loadSchedules() {
  const api = client;
  if (!api) return;
  const status = element("schedule-status");
  status.textContent = "正在读取…";
  try {
    const rows = await api.schedules(AbortSignal.timeout(10000));
    if (api !== client) return;
    scheduleRows = rows;
    element("schedule-list").replaceChildren(...rows.map((row) => {
      const item = document.createElement("li");
      item.className = "schedule-row";
      const name = document.createElement("strong");
      name.textContent = row.name;
      const side = document.createElement("div");
      side.className = "schedule-side";
      const detail = document.createElement("span");
      detail.className = "work-detail";
      detail.textContent = (row.enabled ? "已启用" : "未启用") + " · " + schedulePattern(row.value);
      const toggle = document.createElement("button");
      toggle.type = "button";
      toggle.className = "inline-button";
      toggle.textContent = row.enabled ? "停用" : "启用";
      toggle.addEventListener("click", () => openScheduleToggle(row));
      const edit = document.createElement("button");
      edit.type = "button";
      edit.className = "inline-button";
      edit.textContent = "编辑";
      edit.addEventListener("click", () => openScheduleEdit(row));
      const history = document.createElement("button");
      history.type = "button";
      history.className = "inline-button";
      history.textContent = "历史";
      history.addEventListener("click", () => void openScheduleHistory(row));
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "inline-button danger-text";
      remove.textContent = "删除";
      remove.addEventListener("click", () => openScheduleDelete(row));
      side.append(detail, edit, history, toggle, remove);
      item.append(name, side);
      return item;
    }));
    element("schedule-empty").hidden = rows.length > 0;
    status.textContent = "";
  } catch (error) {
    if (api !== client) return;
    if (error instanceof RequestError && error.status === 401) {
      expireConnection();
      return;
    }
    status.textContent = "暂时无法读取计划。可以稍后刷新。";
  }
}

async function openScheduleHistory(row) {
  const api = client;
  if (!api || !row) return;
  element("schedule-history-list").replaceChildren();
  element("schedule-occurrence-list").replaceChildren();
  element("schedule-history-status").textContent = "正在读取…";
  element("schedule-occurrence-status").textContent = "正在读取…";
  element("schedule-history-dialog").showModal();
  element("schedule-history-done").focus();
  const [historyResult, occurrenceResult] = await Promise.allSettled([
    api.scheduleHistory(row.id, AbortSignal.timeout(10000)),
    api.scheduleOccurrences(row.id, AbortSignal.timeout(10000)),
  ]);
  if (api !== client) return;
  for (const result of [historyResult, occurrenceResult]) {
    if (result.status === "rejected" && result.reason instanceof RequestError && result.reason.status === 401) {
      element("schedule-history-dialog").close();
      expireConnection();
      return;
    }
  }
  if (historyResult.status === "fulfilled") {
    const revisions = [...historyResult.value].sort((left, right) => right.revision - left.revision);
    element("schedule-history-list").replaceChildren(...revisions.map((revision) => {
      const item = document.createElement("li");
      item.className = "schedule-row";
      const label = document.createElement("strong");
      label.textContent = "修订 " + revision.revision;
      const detail = document.createElement("span");
      detail.className = "work-detail";
      detail.textContent = revision.name + " · " + (revision.enabled ? "已启用" : "未启用") +
        " · " + schedulePattern(revision.value);
      item.append(label, detail);
      return item;
    }));
    element("schedule-history-status").textContent = revisions.length ? "" : "还没有修订记录。";
  } else {
    element("schedule-history-status").textContent = "暂时无法读取修订历史。可以稍后重试。";
  }
  if (occurrenceResult.status === "fulfilled") {
    const occurrences = occurrenceResult.value;
    element("schedule-occurrence-list").replaceChildren(...occurrences.map((occurrence) => {
      const item = document.createElement("li");
      item.className = "schedule-row";
      const label = document.createElement("strong");
      label.textContent = "第 " + occurrence.sequence + " 次";
      const detail = document.createElement("span");
      detail.className = "work-detail";
      const states = {
        pending: "等待", enqueued: "已排队", blocked: "阻塞", cancelled: "已取消", legacy: "旧记录",
      };
      const runStates = {
        queued: "排队中", running: "运行中", succeeded: "已完成", failed: "失败", cancelled: "已取消",
      };
      detail.textContent = (occurrence.localTime ? formatMoment(occurrence.localTime) : "时间未知") + " · " +
        (states[occurrence.state] || occurrence.state) +
        (occurrence.runState ? " · 运行 " + (runStates[occurrence.runState] || occurrence.runState) : "");
      item.append(label, detail);
      return item;
    }));
    element("schedule-occurrence-status").textContent = occurrences.length ? "" : "还没有运行记录。";
  } else {
    element("schedule-occurrence-status").textContent = "暂时无法读取运行记录。可以稍后重试。";
  }
}

function closeScheduleHistory() {
  if (element("schedule-history-dialog").open) element("schedule-history-dialog").close();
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
  const body = child("div", "");
  body.append(child("p", row.content, "memory-content"));
  const kinds = { fact: "事实", preference: "偏好", event: "事件", relationship: "关系", identity: "身份" };
  const meta = [kinds[row.kind] || row.kind, row.pinned ? "置顶" : "", formatDate(row.at, timeFormat)]
    .filter(Boolean).join(" · ");
  if (meta) body.append(child("p", meta, "memory-meta"));
  const forget = child("button", "忘记", "work-action");
  forget.type = "button";
  forget.addEventListener("click", () => openMemoryForget(row));
  item.append(body, forget);
  return item;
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
    const rows = await api.searchMemories(query, AbortSignal.timeout(10000));
    if (token !== memorySearchToken || api !== client) return;
    renderMemoryRows(rows);
    element("memory-empty").hidden = true;
    element("memory-status").textContent = "";
    const shown = query.length > 40 ? query.slice(0, 40) + "…" : query;
    status.textContent = rows.length ?
      "“" + shown + "” 找到 " + rows.length + " 条" :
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

async function loadDocuments() {
  const api = client;
  if (!api || page !== "files") return false;
  const status = element("documents-status");
  status.textContent = "正在读取资料…";
  element("document-empty").hidden = true;
  try {
    const rows = await api.documents(AbortSignal.timeout(10000));
    if (api !== client || page !== "files") return false;
    element("document-list").replaceChildren(...rows.map(documentRecord));
    element("document-empty").hidden = rows.length > 0;
    status.textContent = "";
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
    "document-read-edit", "document-rebuild-index"]) {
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
  status.textContent = full ?
    "全文索引已就绪" + (full.version ? " · " + full.version : "") : "全文索引尚未建立";
  vector.textContent = documentIndexData.vectorAvailable ? "" : "语义索引暂不可用，搜索使用全文检索。";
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
  documentIndexData = null;
  const token = ++documentReadToken;
  element("document-read-title").textContent = row.title;
  element("document-read-meta").textContent = "正在读取…";
  element("document-read-content").textContent = "";
  element("document-read-note").hidden = true;
  element("document-read-note").textContent = "";
  element("document-history-wrap").hidden = true;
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
      client.documentHistory(row.id, AbortSignal.timeout(10000)).catch(() => []),
      client.documentIndexes(row.id, AbortSignal.timeout(10000)).catch(() => null),
    ]);
    if (token !== documentReadToken) return;
    documentReadLatest = doc;
    documentReading = doc;
    documentHistoryRows = history;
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
  documentIndexData = null;
  element("document-read-note").hidden = true;
  element("document-history-wrap").hidden = true;
  element("document-rebuild-index").hidden = true;
  if (element("document-read-dialog").open) element("document-read-dialog").close();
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
    status.textContent = result.items.length ?
      "“" + shown + "” 找到 " + result.items.length + " 条" + degraded :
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
  if (!isReady()) {
    if (name === "directory") showDirectoryPage();
    return;
  }
  const current = selection;
  const api = client;
  const revision = ++workRevision;
  const active = () => current === selection && revision === workRevision && page === name;
  const files = name === "files" && Boolean(client);
  element("memory-section").hidden = !files;
  element("document-section").hidden = !files;
  element("integration-section").hidden = !files;
  element("schedule-section").hidden = !files;
  element("channel-section").hidden = !files;
  if (files) {
    clearDocumentSearch();
    clearMemorySearch();
    void loadMemory();
    void loadDocuments();
    void loadIntegration();
    void loadSchedules();
    void loadChannels();
  }
  void showWorkPage(name, current, client, active, async (artifact, trigger) => {
    const loaded = await showArtifact(current, artifact, false, true);
    if (loaded && active()) openReport(trigger, artifact);
  }, () => {
    if (api === client && selection) void loadConversation(selection);
  }, confirmApproval);
}

function showPage(name) {
  if (!isReady() && name !== "directory" && name !== "conversation") return;
  const previous = page;
  if (previous === "conversation" && name !== "conversation") {
    rememberReadingPosition();
    rememberConversationFocus();
  }
  if (previous === "workers" && name === "conversation") clearWorkerDetail();
  if (previous === "directory" && name !== "directory") setFeatureFragment("", { replace: true });
  page = name;
  element("view-location").textContent = workTitles[name] || "主会话";
  renderSessionHead();
  element("conversation-view").hidden = !isReady() || name !== "conversation";
  element("work-view").hidden = name === "conversation";
  element("connection-view").hidden = name === "directory" || isReady();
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
  const exportItem = child("button", "导出已载入消息", "session-menu-item");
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

let nextChainId = 0;
const chainModeLabels = { chat: "聊天", retrieval: "检索", agent: "完整" };
const toolOutcomes = {
  ok: { label: "已完成", state: "ok", icon: "#i-check" },
  error: { label: "执行失败", state: "failed", icon: "#i-close" },
  denied: { label: "已拒绝", state: "attention", icon: "#i-close" },
  cancelled: { label: "已停止", state: "attention", icon: "#i-close" },
  unknown: { label: "结果待核查", state: "attention", icon: "#i-activity" },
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
      const returned = done && (data.state !== "unknown" || chars > 0 || data.tool_calls?.length > 0);
      const summary = returned ? (chars === null ? "已返回" : `返回 ${chars} 字`) :
        done || finished ? "调用结果待确认" : "调用中…";
      const row = {
        key,
        kind: "model",
        state: returned ? "ok" : done || finished ? "attention" : "running",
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
    const result = outcome || finished ?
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
    const toolCount = steps.filter((step) => step.kind === "tool").length;
    meta.textContent = steps.length ?
      `· ${steps.length} 步${toolCount ? ` · ${toolCount} 次工具调用` : ""}` : "";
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
    setOpen(body.hidden);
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
          if (api !== client) return;
          const url = URL.createObjectURL(blob);
          imageUrls.push(url);
          img.src = url;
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

function renderPendingRun(current) {
  const last = current.rows.at(-1);
  const run = last?.role === "user" && current.runs.find((row) =>
    last.runId ? row.id === last.runId : last.id && row.inputId === last.id);
  const existing = threadLog.querySelector(".message-live");
  if (!run) {
    existing?.remove();
    return;
  }
  const waiting = scopedClarifications(current).some((request) => request.runId === run.id);
  const status = waiting ? "等待回答" : runLabels[run.state] || "状态待确认";
  if (existing?.dataset.runId === run.id) {
    const label = existing.querySelector(".message-role");
    if (label.textContent !== status) label.textContent = status;
    return;
  }
  existing?.remove();
  const pending = child("article", "", "message message-assistant message-live");
  pending.dataset.role = "assistant";
  pending.dataset.runId = run.id;
  pending.append(messageAvatar());
  const column = child("div", "", "message-column");
  const byline = child("header", "", "message-byline");
  byline.append(child("strong", workspace.name || "OmniOperator", "message-author"),
    child("span", status, "message-role"));
  column.append(byline, messageChain(current, { runId: run.id, live: !terminalRuns.has(run.state) }));
  pending.append(column);
  threadLog.append(pending);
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
  for (const url of imageUrls) URL.revokeObjectURL(url);
  imageUrls = [];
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
    article.append(messageAvatar());
    const column = child("div", "", "message-column");
    const byline = child("header", "", "message-byline");
    byline.append(child("strong", workspace.name || "OmniOperator", "message-author"));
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
    foot.append(eraseButton(row));
    column.append(foot);
    article.append(column);
    return article;
  }));
  if (client && rows.length) {
    renderPendingRun(current);
    refreshVisibleChains(current);
  }
  messageEmpty.hidden = rows.length > 0;
  if (focused?.isConnected) focused.focus({ preventScroll: true });
  messages.scrollTop = follow ? messages.scrollHeight : (position ?? top);
}

function renderActivitySummary(current) {
  const follow = isFollowingMessages();
  if (client && current.loaded && current === selection) {
    renderPendingRun(current);
    refreshVisibleChains(current);
  }
  setSendState();
  if (client && follow && current === selection && conversationVisible() && current.loaded) followLatestMessages();
  else syncJumpLatest();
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
    const busy = approvalDecision === request.id;
    const allow = element("approval-allow");
    const deny = element("approval-deny");
    allow.disabled = busy;
    deny.disabled = busy;
    allow.textContent = busy ? "正在提交…" : "允许一次";
    deny.textContent = busy ? "正在提交…" : "拒绝";
  }
  if (current === selection && client && follow && conversationVisible() && current.loaded) {
    followLatestMessages();
  } else {
    syncJumpLatest();
  }
}

async function refreshApprovalSummary(current) {
  if (!current) return;
  const revision = ++current.approvalRevision;
  try {
    const signal = current.controller.signal;
    const [approvals, clarifications] = await Promise.all([
      readApprovals(current, client),
      client ? client.clarifications(signal).catch((error) => {
        if (error instanceof RequestError && error.status === 401) throw error;
        return null;
      }) : [],
    ]);
    if (current !== selection || revision !== current.approvalRevision) return;
    current.approvals = approvals;
    current.clarifications = clarifications;
    renderApprovalSummary(current);
    renderClarificationSummary(current);
    if (current === selection) setSendState();
    if (!client) renderActivitySummary(current);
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
  }
}

function notifySession(message) {
  const notice = element("session-notice");
  notice.textContent = message || "";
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
  return [...element("clarification-questions").querySelectorAll(`[name="${clarificationName(question, index)}"]`)];
}

function renderClarificationQuestions(request) {
  const container = element("clarification-questions");
  container.replaceChildren(...request.questions.map((question, index) => {
    const fieldset = child("fieldset", "", "clarification-question");
    fieldset.append(child("legend", question.question || "请补充信息"));
    if (question.choices?.length) {
      const type = question.multiSelect ? "checkbox" : "radio";
      for (const choice of question.choices) {
        const label = child("label", "", "clarification-choice");
        const input = document.createElement("input");
        input.type = type;
        input.name = clarificationName(question, index);
        input.value = choice;
        label.append(input, child("span", choice));
        fieldset.append(label);
      }
    } else {
      const input = document.createElement("textarea");
      input.name = clarificationName(question, index);
      input.rows = 2;
      input.setAttribute("aria-label", question.question || "回答");
      fieldset.append(input);
    }
    return fieldset;
  }));
}

function clarificationHasAnswer() {
  const request = renderedClarificationRequest;
  if (!request) return false;
  return request.questions.some((question, index) => {
    const fields = clarificationFields(question, index);
    return question.choices?.length ?
      fields.some((field) => field.checked) : fields.some((field) => field.value.trim());
  });
}

function updateClarificationSubmit() {
  element("clarification-submit").disabled = clarificationBusy || !clarificationHasAnswer();
}

function collectClarificationAnswers(request) {
  const answers = {};
  request.questions.forEach((question, index) => {
    const name = clarificationName(question, index);
    const fields = clarificationFields(question, index);
    if (!question.choices?.length) {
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
    panel.hidden = true;
    renderedClarification = "";
    renderedClarificationRequest = null;
    element("clarification-questions").replaceChildren();
    element("clarification-status").textContent = "";
    syncJumpLatest();
    return;
  }
  panel.hidden = false;
  const expires = request.expiresAt ? formatDate(request.expiresAt, timeFormat) : "";
  element("session-clarification-scope").textContent = "请回答后继续" +
    (expires ? " · " + expires + " 前有效" : "") +
    (scoped.length > 1 ? " · 本会话还有 " + (scoped.length - 1) + " 项" : "");
  const key = request.id + ":" + request.revision;
  if (key !== renderedClarification) {
    renderedClarification = key;
    renderedClarificationRequest = request;
    renderClarificationQuestions(request);
    element("clarification-status").textContent = "";
  }
  element("clarification-skip").disabled = clarificationBusy;
  element("clarification-submit").textContent = clarificationBusy ? "正在提交…" : "提交回答";
  updateClarificationSubmit();
  if (current === selection && client && follow && conversationVisible() && current.loaded) {
    followLatestMessages();
  } else {
    syncJumpLatest();
  }
}

function handleClarificationFailure(api, error, fallback) {
  if (api !== client) return;
  if (error instanceof RequestError && error.status === 401) {
    expireConnection();
    return;
  }
  if (error instanceof RequestError && (error.status === 409 || error.status === 404)) {
    notifySession("这次提问已经更新，已重新读取。");
    if (selection) {
      void refreshApprovalSummary(selection);
      void refreshActivitySummary(selection).catch(() => {});
    }
    return;
  }
  notifySession(fallback + "。可以再试一次。");
}

async function settleClarification(api, request, receipt) {
  const state = await settleRunAfterDecision(api, request.runId);
  if (api !== client) return;
  notifySession(receipt);
  if (state === "unavailable") notifySession(receipt + " 暂时无法读取后续进度。");
  if (!selection) return;
  try {
    await loadConversation(selection);
    await refreshApprovalSummary(selection);
  } catch (error) {
    if (error instanceof RequestError && error.status === 401) expireConnection();
  }
}

async function submitClarification() {
  const request = currentClarification();
  if (!request || !client || clarificationBusy) return;
  const answers = collectClarificationAnswers(request);
  if (!Object.keys(answers).length) {
    element("clarification-status").textContent = "请先回答至少一个问题。";
    return;
  }
  const api = client;
  clarificationBusy = true;
  element("clarification-status").textContent = "正在提交回答…";
  renderClarificationSummary(selection);
  try {
    await api.respondClarification(request, answers, AbortSignal.timeout(15000));
    await settleClarification(api, request, "回答已提交。");
  } catch (error) {
    handleClarificationFailure(api, error, "回答没有提交");
  } finally {
    clarificationBusy = false;
    if (selection) renderClarificationSummary(selection);
  }
}

async function skipClarification() {
  const request = currentClarification();
  if (!request || !client || clarificationBusy) return;
  const api = client;
  clarificationBusy = true;
  element("clarification-status").textContent = "正在跳过…";
  renderClarificationSummary(selection);
  try {
    await api.cancelClarification(request, "用户跳过了这次提问", AbortSignal.timeout(15000));
    await settleClarification(api, request, "已跳过这次提问。");
  } catch (error) {
    handleClarificationFailure(api, error, "这次提问没有跳过");
  } finally {
    clarificationBusy = false;
    if (selection) renderClarificationSummary(selection);
  }
}

function currentApprovalRequest() {
  const waiting = selection?.approvals || [];
  if (!client) return waiting[0];
  const runIds = new Set((selection?.runs || []).map((run) => run.id));
  return waiting.find((request) => runIds.has(request.runId));
}

function confirmApproval(request) {
  if (approvalDialog.open) approvalDialog.close();
  const label = approvalLabel(request);
  element("approval-dialog-summary").textContent = "将执行 " + label + "，只会这一次。";
  element("approval-dialog-tool").textContent = label + (label === request.tool ? "" : " · " + request.tool);
  const payload = JSON.stringify(request.arguments ?? {}, null, 2);
  element("approval-dialog-arguments").textContent = payload.length > 4000 ? payload.slice(0, 4000) + "…" : payload;
  element("approval-dialog-error").textContent = "";
  element("approval-confirm").disabled = false;
  element("approval-cancel").disabled = false;
  return new Promise((resolve) => {
    approvalConfirm = resolve;
    showDialog(approvalDialog, document.activeElement);
    element("approval-cancel").focus();
  });
}

async function settleRunAfterDecision(api, runId) {
  const deadline = performance.now() + 20000;
  let state = "waiting_approval";
  let leftWaiting = false;
  while (api === client && performance.now() < deadline) {
    await new Promise((resolve) => setTimeout(resolve, 300));
    try {
      state = await api.run(runId, AbortSignal.timeout(8000));
    } catch {
      return "unavailable";
    }
    if (api !== client) return "unavailable";
    if (terminalRuns.has(state)) return state;
    if (state !== "waiting_approval") leftWaiting = true;
    else if (leftWaiting) return "waiting_approval";
  }
  return state;
}

async function decideApproval(request, allowed) {
  if (!request || approvalDecision) return;
  if (!client) {
    demoApprovalResolved = true;
    notifySession(allowed ? "演示中已记录这次允许。" : "演示中已记录这次拒绝。");
    renderApprovalSummary(selection);
    return;
  }
  if (allowed && !(await confirmApproval(request))) return;
  const api = client;
  approvalDecision = request.id;
  renderApprovalSummary(selection);
  try {
    await api.decide(request, allowed, AbortSignal.timeout(15000));
    const state = await settleRunAfterDecision(api, request.runId);
    if (api !== client) return;
    notifySession(allowed ? "已记录这次允许。" : "已记录这次拒绝。");
    if (state === "unavailable") notifySession("决定已提交，暂时无法读取后续进度。");
    if (selection) {
      try {
        await loadConversation(selection);
        await refreshApprovalSummary(selection);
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
    if (error instanceof RequestError && (error.status === 409 || error.status === 404)) {
      notifySession(error.status === 409 ? "审批的策略已更新，已重新读取当前请求。" : "这项审批已经处理过，已重新读取。");
      if (selection) {
        await refreshApprovalSummary(selection);
        await refreshActivitySummary(selection).catch(() => {});
      }
    } else {
      notifySession("暂时无法确认决定。可以再试一次；同一请求不会重复执行。");
    }
  } finally {
    approvalDecision = null;
    if (selection) renderApprovalSummary(selection);
  }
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
  let rows = session === selection ? selection.rows : undefined;
  if (!Array.isArray(rows)) {
    if (!client) rows = demoThreads[session.id] ?? [];
    else {
      try {
        rows = await client.messages(session.id, AbortSignal.timeout(10000));
      } catch (error) {
        if (error instanceof RequestError && error.status === 401) expireConnection();
        element("composer-status").textContent = "暂时读不到这段会话，稍后再试导出。";
        return;
      }
    }
  }
  if (!rows.length) {
    element("composer-status").textContent = "还没有可导出的对话。";
    return;
  }
  const title = (session.title || "").trim() || "对话";
  const capped = rows.length >= MESSAGE_PAGE_CAP;
  const scope = "导出范围：仅包含已载入的 " + rows.length + " 条消息。" +
    (capped ? "会话可能更长，更早的记录暂无法读取，不在此文件内。" : "");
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
  element("composer-status").textContent = capped ?
    "已开始导出：仅含已载入的 " + rows.length + " 条消息，会话可能更长，更早记录暂无法读取。" :
    "已开始导出：包含已载入的全部 " + rows.length + " 条消息。";
}

async function loadConversation(current, follow = false) {
  const revision = ++current.loadRevision;
  const rows = client ? await client.messages(current.id, current.controller.signal) : demoThreads[current.id] ?? [];
  if (current !== selection || revision !== current.loadRevision) return;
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
  const deliveries = client ? rows.filter((row) => row.delivery) : [];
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

async function addImageDraft(file) {
  const key = selection ? selection.id : "";
  if (!client) return;
  const rows = imageDrafts.get(key) || [];
  if (rows.length >= IMAGE_LIMIT) {
    element("composer-status").textContent = "每条消息最多 4 张图片，先发送或移除再附加。";
    return;
  }
  if (file.size > IMAGE_MAX_BYTES) {
    element("composer-status").textContent = "图片超过 16 MiB 上限，压缩后再试。";
    return;
  }
  const api = client;
  element("composer-status").textContent = "正在校验并登记图片…";
  try {
    const record = await api.uploadImage(file, AbortSignal.timeout(35000));
    if (api !== client || selection?.id !== key) return;
    const objectId = typeof record.object_id === "string" && record.object_id ? record.object_id
      : typeof record.id === "string" ? record.id : "";
    if (!objectId) throw new Error("image_record");
    const current = imageDrafts.get(key) || [];
    if (current.some((row) => row.objectId === objectId)) return;
    current.push({
      objectId,
      width: Number(record.width) || 0,
      height: Number(record.height) || 0,
      bytes: Number(record.bytes) || file.size,
    });
    imageDrafts.set(key, current);
    element("composer-status").textContent = "图片已登记，随下一条消息附加。";
    renderImageDrafts();
  } catch (error) {
    if (api !== client) return;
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
  }
  element("composer-status").textContent = message;
  renderModelBanner();
  renderStopControl();
  renderReviseButton();
}

function openSession(session) {
  if (!isReady()) return;
  stopTicketPoll();
  if (element("revise-dialog").open) element("revise-dialog").close();
  notifySession("");
  demoApprovalResolved = false;
  clarificationBusy = false;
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
  messageEmpty.textContent = "让人物在数字具身中真实地生活。";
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
  const unbound = Boolean(client) && workspace.workflow?.enabled === true && !workspace.mainId;
  const context = !requested.id ?
    (client ? (unbound ? "先绑定主会话，才能在这里发令" : "发送第一条消息后由实例创建") : "演示会话 · " + workspace.name) :
    "";
  element("session-context").textContent = client ? context : "演示会话 · " + workspace.name;
  renderApprovalSummary(requested);
  renderCoordination(null);
  draft.value = drafts.get(requested.id) || "";
  renderImageDrafts();
  renderQueue();
  element("artifact-preview").hidden = true;
  element("artifacts-status").textContent = client && requested.id ? "正在查看产物…" : "";
  renderArtifactChoices(requested);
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
function goToFeaturePanel(panel, focus) {
  if (!panel) return;
  if (page !== panel) {
    showPage(panel);
    directoryReturnPage = panel;
  }
  const title = element("work-title");
  if (panel !== "conversation" && title) title.focus({ preventScroll: true });
  if (!focus) return;
  const target = element(focus);
  if (!target || target.hidden) return;
  if (target.closest("[hidden]")) return;
  target.focus({ preventScroll: true });
  target.scrollIntoView({ block: "nearest" });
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
  const fragment = location.hash || "";
  if (fragment === "#directory") {
    openDirectory("", { push: false });
    return;
  }
  const id = featureIdFromFragment();
  if (id && featureById(id)) openDirectory(id, { push: false });
}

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
window.addEventListener("popstate", syncFeatureFragment);
window.addEventListener("hashchange", syncFeatureFragment);
element("open-tools").addEventListener("click", () => openWorkPage("files"));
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
  try {
    const report = await api.runImages(runId, AbortSignal.timeout(10000));
    if (api !== client || !selection?.id) return;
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

element("credential-refresh").addEventListener("click", () => void loadCredentialList());
element("credential-select").addEventListener("change", () => {
  credentialSelected = element("credential-select").value;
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
element("connection-action").addEventListener("click", runConnectionPrimary);
element("connection-retry").addEventListener("click", retryConnection);
element("close-settings").addEventListener("click", () => settings.close());
element("preview-close").addEventListener("click", () => settings.close());
element("agent-select").addEventListener("change", () => void switchAgent(element("agent-select").value));
element("disconnect").addEventListener("click", disconnect);

settings.addEventListener("close", () => {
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
    if (clearDraft) {
      imageDrafts.delete(sender.id);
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
element("schedule-add").addEventListener("click", openScheduleAdd);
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
element("schedule-history-done").addEventListener("click", closeScheduleHistory);
element("close-schedule-history").addEventListener("click", closeScheduleHistory);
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
  window.addEventListener("blur", () => mark("keyboard"));
}

syncPaneVisibility();
bindInputModality();
bindThemeControls();
renderConnection();
if (mode === "preview") {
  adoptWorkspace(undefined, demoWorkspace);
} else {
  void bootInstance();
}
