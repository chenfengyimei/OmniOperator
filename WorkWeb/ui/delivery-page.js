import { RequestError } from "./api.js?v=20261208dev09";

const el = (id) => document.getElementById(id);
const states = {
  awaiting_approval: "等待审批", approved: "已批准，等待派发", claimed: "已领取", sending: "正在发送",
  retry_wait: "确定未发送，等待重试", sent: "服务方已接收", unknown: "结果未知，需核查",
  cancelled: "已取消", rejected: "已拒绝", blocked: "已阻塞，需处理",
};
const resolutions = {
  confirmed_sent: "已确认送达", confirmed_not_sent: "已确认未发送", allow_future: "仅允许后续操作",
};
const inFlight = new Set(["awaiting_approval", "approved", "claimed", "sending", "retry_wait"]);
const cancellable = new Set([...inFlight, "blocked"]);
const statusLabel = (state) => states[state] || state;
const excerpt = (value) => String(value || "").replace(/\s+/g, " ").slice(0, 180);
const freshDraft = (sessionId = "", messageId = "") => ({
  sessionId, messageId, configId: "", target: "", key: crypto.randomUUID(), parentId: null, acknowledge: false,
});

export function mountDeliveryPage({ getClient, showDialog, onUnauthorized }) {
  const confirmation = el("delivery-confirm");
  let view = null;
  let planned = null;
  const status = (message) => { el("delivery-status").textContent = message; };
  const current = (state) => state && view === state && getClient() === state.api;

  function options(id, rows, placeholder, selected, label) {
    const select = el(id);
    select.replaceChildren(new Option(placeholder, ""), ...rows.map((row) => new Option(label(row), row.id)));
    select.value = selected || "";
  }

  function sync(state) {
    const busy = !current(state) || state.busy;
    const record = state?.record;
    const unknown = record?.state === "unknown" && !record.review_valid;
    el("delivery-refresh").disabled = busy;
    el("delivery-fields").disabled = busy || !state.channels.size;
    el("delivery-create").disabled = busy || !state.eligible;
    for (const id of ["delivery-list", "delivery-archived", "delivery-more", "delivery-attempts-more", "delivery-channels-more"]) {
      el(id).disabled = busy;
    }
    el("delivery-more").hidden = !state?.cursor;
    el("delivery-channels-more").hidden = !state?.channelCursor;
    el("delivery-attempts-more").hidden = !state?.attemptCursor;
    el("delivery-details").hidden = !record;
    el("delivery-approve").disabled = el("delivery-reject").disabled = busy || record?.state !== "awaiting_approval";
    el("delivery-cancel").disabled = busy || !cancellable.has(record?.state);
    el("delivery-archive").disabled = busy || !record || Boolean(record.archived_at);
    el("delivery-copy").disabled = busy || !record || inFlight.has(record.state) || unknown || Boolean(record.source_error);
    el("delivery-review").hidden = !unknown;
    el("delivery-review-submit").disabled = busy || !record?.review_fingerprint;
    el("delivery-evidence").disabled = busy;
    el("delivery-resolution").disabled = busy;
  }

  function renderDraft(state) {
    const draft = state.draft;
    options("delivery-session", state.sessions, "选择会话", draft.sessionId, (row) => row.title);
    options("delivery-message", state.messages, "选择助手回复", draft.messageId, (row) => excerpt(row.text));
    options("delivery-channel", [...state.channels.values()], "选择已启用的渠道", draft.configId,
      (row) => [row.name, row.account_key].filter(Boolean).join(" · "));
    el("delivery-target").value = draft.target;
    el("delivery-parent").textContent = draft.parentId ? "从投递 " + draft.parentId + " 建立，保存后仍需批准。" : "";
    const message = state.messages.find((item) => item.id === draft.messageId);
    const preview = el("delivery-message-preview");
    preview.hidden = !message;
    preview.textContent = message
      ? (state.eligible ? "拟发送内容 " : "回复尚未验证为可发送 ") + excerpt(message.text) : "";
  }

  function renderRecord(state) {
    const row = state.record;
    const rows = [...state.records.values()];
    if (row && !state.records.has(row.id)) rows.unshift(row);
    options("delivery-list", rows, "选择投递记录", row?.id,
      (item) => [String(item.queue_sequence), statusLabel(item.state), item.target,
        item.archived_at ? "已归档" : ""].filter(Boolean).join(" · "));
    el("delivery-detail").textContent = row ? [
      [statusLabel(row.state), "修订 " + row.revision, row.archived_at ? "已归档" : ""].filter(Boolean).join(" · "),
      "账号 " + (row.account_key || "未核验"),
      "目标 " + (row.publication?.target || row.target),
      row.publication ? "发布类型 " + row.publication.kind + " · 页面规则修订 " + row.publication.profile_revision_id : "",
      row.publication?.mentions?.length ? "提及 " + JSON.stringify(row.publication.mentions) : "",
      row.config_revision_id ? "配置修订 " + row.config_revision_id : "",
      "正文 SHA-256 " + row.body_hash,
      row.error_code,
      row.last_review ? "核查 " + (resolutions[row.last_review.decision] || row.last_review.decision) +
        " · " + row.last_review.evidence + (row.review_valid ? "" : " · 证据已变化") : "",
      row.source_error ? "原始消息不可用 " + row.source_error : row.text,
    ].filter(Boolean).join("\n") : "";
  }

  function clearAttempts(state) {
    state.attemptCursor = null;
    el("delivery-attempts").replaceChildren();
    el("delivery-attempts-status").textContent = "";
  }

  function reset() {
    view = planned = null;
    if (confirmation.open) confirmation.close();
    el("delivery-archived").checked = false;
    el("delivery-evidence").value = "";
    el("delivery-resolution").value = "confirmed_sent";
    status("");
    el("delivery-capabilities").textContent = "";
    const empty = { draft: { configId: "", target: "" }, sessions: [], channels: new Map(), messages: [], records: new Map() };
    renderDraft(empty);
    renderRecord(empty);
    clearAttempts(empty);
    sync(null);
  }

  function scope() {
    const api = getClient();
    if (!api) return null;
    if (!current(view)) {
      reset();
      view = {
        api, busy: false, draft: freshDraft(), sessions: [], messages: [], eligible: false, record: null,
        records: new Map(), channels: new Map(), cursor: null, attemptCursor: null, channelCursor: null,
      };
    }
    return view;
  }

  async function run(state, message, action) {
    if (!current(state) || state.busy) return;
    state.busy = true;
    sync(state);
    status(message);
    try {
      await action(AbortSignal.timeout(15000));
    } catch (error) {
      if (!current(state)) return;
      if (error instanceof RequestError && error.status === 401) onUnauthorized();
      else if (error instanceof RequestError && [404, 409, 422].includes(error.status)) {
        status("实例未接受请求。请刷新核对来源、目标或记录当前状态。草稿仍在。");
      } else {
        status("暂时无法确认处理结果。请先刷新投递记录再决定是否重试。");
      }
    } finally {
      if (current(state)) {
        state.busy = false;
        sync(state);
        if (state.showRequested) show();
      }
    }
  }

  async function attempts(state, signal, more = false) {
    const id = state.record?.id;
    if (!id) return;
    const result = await state.api.deliveryAttempts(id, more ? state.attemptCursor : 0, signal);
    if (!current(state) || state.record?.id !== id) return;
    const entries = result.items.map((attempt) => {
      const item = document.createElement("li");
      item.className = "schedule-row";
      item.textContent = [
        "第 " + attempt.seq + " 次 · " + statusLabel(attempt.state),
        ...(attempt.results || []).map((receipt) => [
          statusLabel(receipt.status), receipt.receipt_id, receipt.error_code,
          receipt.late ? "迟到回执，原始结果保留" : "",
        ].filter(Boolean).join(" · ")),
      ].join(" · ");
      return item;
    });
    const list = el("delivery-attempts");
    if (more) list.append(...entries);
    else list.replaceChildren(...entries);
    state.attemptCursor = result.next_after;
    el("delivery-attempts-status").textContent = list.childElementCount ? "" : "尚未登记派发尝试。";
  }

  async function selectRecord(state, id, signal, keepEvidence = false) {
    if (!current(state)) return;
    state.record = null;
    clearAttempts(state);
    if (!keepEvidence) el("delivery-evidence").value = "";
    renderRecord(state);
    if (!id) return;
    const row = await state.api.delivery(id, signal);
    if (!current(state)) return;
    if (row.archived_at && !el("delivery-archived").checked) state.records.delete(row.id);
    else {
      state.records.set(row.id, row);
      state.record = row;
    }
    renderRecord(state);
    await attempts(state, signal);
  }

  async function queue(state, signal, more = false) {
    const result = await state.api.deliveries(more ? state.cursor : 0, el("delivery-archived").checked, signal);
    if (!current(state)) return;
    if (!more) state.records.clear();
    for (const item of result.items) state.records.set(item.id, item);
    state.cursor = result.next_after;
    renderRecord(state);
  }

  async function channels(state, signal, more = false) {
    const result = await state.api.deliveryChannels(more ? state.channelCursor : null, signal);
    if (!current(state)) return;
    if (!more) state.channels.clear();
    for (const row of result.items) if (row.available) state.channels.set(row.id, row);
    state.channelCursor = result.next_after;
    renderDraft(state);
  }

  async function verifyReply(state, signal) {
    const message = state.messages.find((item) => item.id === state.draft.messageId);
    state.eligible = false;
    if (message) {
      const result = await state.api.run(message.runId, signal);
      if (!current(state)) return;
      state.eligible = result === "succeeded";
    }
    renderDraft(state);
  }

  async function messages(state, signal) {
    state.eligible = false;
    const result = await state.api.messages(state.draft.sessionId, signal);
    if (!current(state)) return;
    state.messages = result.filter((row) => row.role === "assistant" && row.runId && row.text);
    await verifyReply(state, signal);
  }

  function show() {
    const state = scope();
    if (!state) return;
    if (state.busy) {
      state.showRequested = true;
      return;
    }
    state.showRequested = false;
    if (state.nextDraft) {
      state.draft = state.nextDraft;
      state.nextDraft = null;
      state.eligible = false;
      state.messages = [];
    }
    const openId = state.openId;
    state.openId = "";
    void run(state, "正在读取投递…", async (signal) => {
      const [sessions, capabilities] = await Promise.all([state.api.sessions(signal), state.api.deliveryCapabilities(signal)]);
      if (!current(state)) return;
      state.sessions = sessions;
      await Promise.all([queue(state, signal), channels(state, signal)]);
      if (!current(state)) return;
      const id = openId || state.record?.id;
      await selectRecord(state, id, signal, true);
      if (!current(state)) return;
      await messages(state, signal);
      if (!current(state)) return;
      el("delivery-capabilities").textContent = state.channels.size
        ? "每条外发都需要单独批准。" : capabilities.items.length
          ? "没有已启用的发送渠道。可在配置与运行设置中添加。" : "当前实例没有安装发送适配器，仍可查看历史投递。";
      status(state.records.size ? "" : "还没有投递记录。");
    });
  }

  function fromMessage(sessionId, messageId) {
    const state = scope();
    if (!state) return;
    if (state.draft.sessionId !== sessionId || state.draft.messageId !== messageId) {
      state.nextDraft = freshDraft(sessionId, messageId);
    }
  }

  function fromBinding(sessionId, row) {
    const state = scope();
    if (!state) return;
    state.nextDraft = {
      ...freshDraft(sessionId), configId: row.config_id, target: row.scene + ":" + row.peer_id,
    };
  }

  function openRecord(id) {
    const state = scope();
    if (state) state.openId = id;
  }

  function bind(id, event, action) {
    el(id).addEventListener(event, (input) => {
      if (!current(view) || view.busy) return;
      action(view, input);
    });
  }

  bind("delivery-session", "change", (state, event) => {
    state.draft = { ...freshDraft(event.currentTarget.value), configId: state.draft.configId, target: state.draft.target };
    void run(state, "正在读取会话回复…", async (signal) => {
      await messages(state, signal);
      if (current(state)) status(state.messages.length ? "" : "该会话的已载入范围没有可选的助手回复。");
    });
  });
  bind("delivery-message", "change", (state, event) => {
    if (state.draft.messageId !== event.currentTarget.value) {
      state.draft = { ...freshDraft(state.draft.sessionId, event.currentTarget.value),
        configId: state.draft.configId, target: state.draft.target };
    }
    void run(state, "正在核对回复状态…", async (signal) => {
      await verifyReply(state, signal);
      if (current(state)) status(state.eligible || !state.draft.messageId ? "" : "请等回复完成后再建立投递。");
    });
  });
  bind("delivery-channel", "change", (state, event) => { state.draft.configId = event.currentTarget.value; });
  bind("delivery-target", "input", (state, event) => { state.draft.target = event.currentTarget.value; });
  bind("delivery-new", "click", (state) => {
    state.draft = freshDraft();
    state.messages = [];
    state.eligible = false;
    renderDraft(state);
    sync(state);
  });
  el("delivery-form").addEventListener("submit", (event) => {
    event.preventDefault();
    const state = view;
    if (!current(state) || !state.eligible) return;
    const draft = state.draft;
    const target = draft.target.trim();
    if (!target || !state.channels.has(draft.configId)) {
      status("请填写收件目标并选择可用渠道。");
      return;
    }
    void run(state, "正在登记待批准投递…", async (signal) => {
      const created = await state.api.createDelivery({
        message_id: draft.messageId, config_id: draft.configId, target, key: draft.key,
        parent_id: draft.parentId, acknowledge_duplicate: draft.acknowledge,
      }, signal);
      if (!current(state)) return;
      state.draft = freshDraft();
      state.eligible = false;
      state.messages = [];
      renderDraft(state);
      await queue(state, signal);
      if (!current(state)) return;
      await selectRecord(state, created.id, signal);
      if (current(state)) status("投递已登记，请核对后再作决定。");
    });
  });

  bind("delivery-refresh", "click", show);
  bind("delivery-list", "change", (state, event) => {
    const id = event.currentTarget.value;
    void run(state, "正在读取所选投递…", async (signal) => {
      await selectRecord(state, id, signal);
      if (current(state)) status("");
    });
  });
  bind("delivery-archived", "change", (state) => {
    void run(state, "正在读取投递列表…", async (signal) => {
      await queue(state, signal);
      if (!current(state)) return;
      await selectRecord(state, state.record?.id, signal, true);
      if (current(state)) status("");
    });
  });
  for (const [id, read] of [
    ["delivery-more", queue], ["delivery-attempts-more", attempts], ["delivery-channels-more", channels],
  ]) {
    bind(id, "click", (state) => void run(state, "正在加载更多…", async (signal) => {
      await read(state, signal, true);
      if (current(state)) status("");
    }));
  }

  function ask(state, kind, trigger, fields = {}) {
    const row = state.record;
    if (!current(state) || !row || confirmation.open) return;
    const titles = {
      approve: "批准本次外发？", reject: "拒绝本次外发？", cancel: "取消投递？",
      archive: "归档投递记录？", review: "登记人工核查？", copy: "复制为新草稿？",
    };
    const detail = {
      approve: [row.text], reject: [row.text],
      cancel: ["撤销尚未派发的授权，已派发消息需要核对外部结果。"],
      archive: ["归档只影响列表显示，投递状态和核查历史会保留。"],
      review: [resolutions[fields.resolution], fields.evidence, "原始未知回执会保留。"],
      copy: ["原投递可能已经到达。新草稿需要重新核对和批准。"],
    };
    el("delivery-confirm-title").textContent = titles[kind];
    el("delivery-confirm-copy").textContent = [
      "账号 " + (row.account_key || "未核验"), "目标 " + (row.publication?.target || row.target),
      row.publication ? "发布类型 " + row.publication.kind + " · 页面规则修订 " + row.publication.profile_revision_id : "",
      row.publication?.mentions?.length ? "提及 " + JSON.stringify(row.publication.mentions) : "",
      "正文 SHA-256 " + row.body_hash, ...detail[kind],
    ].filter(Boolean).join("\n");
    el("delivery-confirm-apply").textContent = {
      approve: "批准外发", reject: "拒绝外发", cancel: "确认取消", archive: "确认归档",
      review: "登记核查", copy: "理解风险并建立草稿",
    }[kind];
    planned = { state, row, kind, fields };
    confirmation.returnValue = "";
    showDialog(confirmation, trigger);
  }

  async function cloneDraft(state, row, acknowledge, signal) {
    const source = await state.api.runRecord(row.run_id, signal);
    if (!current(state)) return;
    state.draft = {
      ...freshDraft(source.session_id, row.message_id),
      configId: row.config_id, target: row.target, parentId: row.id, acknowledge,
    };
    await messages(state, signal);
    if (current(state)) status("已建立新草稿，保存后仍需重新批准。");
  }

  function apply(snapshot) {
    const { state, row, kind, fields } = snapshot;
    if (!current(state) || state.record !== row) return;
    return run(state, "正在提交决定…", async (signal) => {
      if (kind === "copy") return cloneDraft(state, row, true, signal);
      if (kind === "archive") await state.api.archiveDelivery(row, signal);
      else if (kind === "cancel") await state.api.cancelDelivery(row.id, signal);
      else if (kind === "review") await state.api.reviewDelivery(row, fields.resolution, fields.evidence, signal);
      else await state.api.decideDelivery(row, kind === "approve", signal);
      if (!current(state)) return;
      await queue(state, signal);
      if (!current(state)) return;
      await selectRecord(state, row.id, signal);
      if (current(state)) status(kind === "archive" ? "已归档。" : "决定已登记，请核对当前状态与回执。");
    });
  }

  for (const kind of ["approve", "reject", "cancel", "archive"]) {
    bind("delivery-" + kind, "click", (state, event) => ask(state, kind, event.currentTarget));
  }
  bind("delivery-copy", "click", (state, event) => {
    const row = state.record;
    if (!row) return;
    const risk = row.state === "sent" || (row.state === "unknown" && row.resolution !== "confirmed_not_sent");
    if (risk) ask(state, "copy", event.currentTarget);
    else void run(state, "正在读取原回复…", (signal) => cloneDraft(state, row, false, signal));
  });
  el("delivery-review").addEventListener("submit", (event) => {
    event.preventDefault();
    const evidence = el("delivery-evidence").value.trim();
    if (evidence) ask(view, "review", el("delivery-review-submit"),
      { evidence, resolution: el("delivery-resolution").value });
  });
  confirmation.addEventListener("close", () => {
    const snapshot = planned;
    planned = null;
    if (snapshot && confirmation.returnValue === "apply") void apply(snapshot);
  });

  return { show, fromMessage, fromBinding, openRecord, reset };
}
