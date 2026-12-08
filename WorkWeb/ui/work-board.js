/**
 * 进展 / 任务看板视图：状态四列卡片、分段进度、相对时间、搜索与状态筛选。
 * 只读既有 API 投影，不新增写接口；卡片展开仍复用执行记录与配置快照。
 */
const element = (id) => document.getElementById(id);

const runLabels = {
  queued: "正在等待开始",
  running: "正在处理",
  waiting_approval: "等待确认",
  cancelling: "正在停止",
  succeeded: "已完成",
  failed: "暂未完成",
  cancelled: "已停止",
  interrupted: "处理已中断",
};

const todoLabels = { pending: "待处理", in_progress: "正在处理", completed: "已完成" };

const COLUMNS = [
  { id: "todo", title: "待办", tone: "teal", states: ["pending", "queued"] },
  { id: "doing", title: "进行中", tone: "amber", states: ["in_progress", "running", "cancelling"] },
  { id: "attention", title: "待确认", tone: "review", states: ["waiting_approval", "waiting_peer", "interrupted"] },
  { id: "done", title: "已完成", tone: "ok", states: ["completed", "succeeded"] },
  { id: "stopped", title: "已停止", tone: "danger", states: ["cancelled", "failed"] },
];

const FILTERS = [
  ["all", "全部"], ["todo", "待办"], ["doing", "进行中"],
  ["attention", "待确认"], ["done", "已完成"], ["stopped", "已停止"],
];

const state = { page: "", rows: [], query: "", filter: "all" };
let bound = false;

function node(tag, content, className) {
  const item = document.createElement(tag);
  if (content) item.textContent = content;
  if (className) item.className = className;
  return item;
}

function columnOf(rowState) {
  return COLUMNS.find((column) => column.states.includes(rowState)) || COLUMNS[2];
}

function stateText(rowState) {
  if (Object.hasOwn(todoLabels, rowState)) return todoLabels[rowState];
  if (Object.hasOwn(runLabels, rowState)) return runLabels[rowState];
  return "待确认";
}

function relTime(at) {
  const parsed = Date.parse(at || "");
  if (!Number.isFinite(parsed)) return "";
  const diff = Date.now() - parsed;
  if (diff < 60000) return "刚刚";
  if (diff < 3600000) return Math.floor(diff / 60000) + " 分钟前";
  if (diff < 86400000) return Math.floor(diff / 3600000) + " 小时前";
  if (diff < 7 * 86400000) return Math.floor(diff / 86400000) + " 天前";
  return new Intl.DateTimeFormat("zh-CN", { month: "long", day: "numeric" }).format(parsed);
}

/** 无服务端进度字段时按状态推导：完成/停止满格，待确认半程，其余空。 */
function progressOf(rowState) {
  if (["completed", "succeeded", "cancelled", "failed"].includes(rowState)) return 100;
  if (["waiting_approval", "waiting_peer", "interrupted"].includes(rowState)) return 50;
  return 0;
}

function bindControls() {
  if (bound) return;
  bound = true;
  element("board-search").addEventListener("input", () => {
    state.query = element("board-search").value.trim().toLowerCase();
    paint();
  });
  element("board-filters").addEventListener("click", (event) => {
    const control = event.target.closest("button[data-filter]");
    if (!control) return;
    state.filter = control.dataset.filter;
    paint();
  });
}

export function showBoard(page, rows) {
  state.page = page;
  state.rows = Array.isArray(rows) ? rows : [];
  state.query = "";
  state.filter = "all";
  bindControls();
  element("board-search").value = "";
  element("board-search").placeholder = page === "tasks" ? "搜索任务" : "搜索进展";
  const filters = element("board-filters");
  filters.replaceChildren(...FILTERS.map(([id, label]) => {
    const control = node("button", label, "");
    control.type = "button";
    control.dataset.filter = id;
    return control;
  }));
  element("work-board-controls").hidden = false;
  element("work-board").hidden = false;
  element("work-list").hidden = true;
  paint();
}

export function hideBoard() {
  state.page = "";
  state.rows = [];
  element("work-board-controls").hidden = true;
  element("board-summary").textContent = "";
  element("work-board").hidden = true;
  element("work-list").hidden = false;
}

export function isBoardPage(page) {
  return page === "activity" || page === "tasks";
}

function paint() {
  for (const control of element("board-filters").querySelectorAll("button[data-filter]")) {
    control.setAttribute("aria-pressed", String(control.dataset.filter === state.filter));
  }
  const matched = state.rows.filter((row) => {
    if (state.filter !== "all" && columnOf(row.state).id !== state.filter) return false;
    if (!state.query) return true;
    return [row.label, row.detail, row.input].some((value) => String(value || "").toLowerCase().includes(state.query));
  });
  const board = element("work-board");
  board.replaceChildren();
  board.dataset.page = state.page;
  const visible = COLUMNS.filter((column) => state.filter === "all" || column.id === state.filter);
  const stoppedEmpty = columnOf("cancelled").id === "stopped" &&
    !matched.some((row) => columnOf(row.state).id === "stopped");
  for (const column of visible) {
    if (column.id === "stopped" && stoppedEmpty && state.filter === "all") continue;
    const items = matched.filter((row) => columnOf(row.state).id === column.id);
    const section = node("section", "", "board-column");
    section.dataset.tone = column.tone;
    const head = node("header", "", "board-column-head");
    head.append(node("span", "", "board-dot"), node("h3", column.title, ""),
      node("span", String(items.length), "board-count"));
    const list = node("ul", "", "board-cards");
    for (const row of items) list.append(card(row, column));
    if (!items.length) list.append(node("li", "这一列暂时没有内容。", "board-column-empty"));
    section.append(head, list);
    board.append(section);
  }
  const doing = matched.filter((row) => columnOf(row.state).id === "doing").length;
  const attention = matched.filter((row) => columnOf(row.state).id === "attention").length;
  element("board-summary").textContent = matched.length
    ? `共 ${matched.length} 项 · ${doing} 个进行中 · ${attention} 个待确认`
    : state.rows.length ? "没有符合筛选的内容，换一个条件试试。" : "";
}

function card(row, column) {
  const item = node("li", "", "board-card");
  const chips = node("div", "", "board-chips");
  const kind = node("span", row.kind === "ticket" ? "# 协作分工" : "# 会话事项", "board-chip");
  if (state.page === "activity") kind.textContent = "# 运行";
  kind.dataset.tone = column.tone;
  chips.append(kind);
  if (state.page === "tasks") {
    const source = node("span", row.kind === "ticket" ? "来自协作" : "来自会话", "board-chip board-chip-quiet");
    chips.append(source);
  }
  item.append(chips);
  item.append(node("strong", row.label || "会话中的工作", "board-card-title"));
  const detail = row.detail || row.input || "";
  if (detail) item.append(node("p", detail, "board-card-detail"));
  const progress = progressOf(row.state);
  const progressHead = node("div", "", "board-progress-head");
  progressHead.append(node("span", "进度", ""), node("strong", progress + "%", ""));
  const segments = node("div", "", "board-progress");
  segments.dataset.tone = column.tone;
  segments.setAttribute("role", "img");
  segments.setAttribute("aria-label", "进度 " + progress + "%");
  for (let index = 0; index < 10; index += 1) {
    segments.append(node("span", "", index < Math.round(progress / 10) ? "is-on" : ""));
  }
  item.append(progressHead, segments);
  const foot = node("div", "", "board-card-foot");
  const meta = node("span", "", "board-card-meta");
  meta.append(node("span", stateText(row.state), "board-state"));
  const when = relTime(row.at);
  if (when) {
    const time = node("time", when, "board-time");
    const parsed = Date.parse(row.at || "");
    if (Number.isFinite(parsed)) time.title = new Date(parsed).toLocaleString("zh-CN");
    meta.append(time);
  }
  foot.append(meta);
  if (row.expand) {
    const toggle = node("button", "▶", "board-toggle");
    toggle.type = "button";
    toggle.title = "展开执行记录与快照";
    toggle.setAttribute("aria-label", "展开执行记录与快照");
    toggle.setAttribute("aria-expanded", "false");
    toggle.addEventListener("click", () => {
      const open = item.classList.toggle("is-open");
      toggle.setAttribute("aria-expanded", String(open));
      toggle.textContent = open ? "▼" : "▶";
    });
    foot.append(toggle);
    const extra = node("div", "", "board-card-extra");
    extra.append(...row.expand);
    item.append(foot, extra);
  } else {
    item.append(foot);
  }
  return item;
}