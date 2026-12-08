import { RequestError } from "./api.js?v=20261207w23r1";

const el = (id) => document.getElementById(id);
const occurrenceStates = {
  pending: "等待", enqueued: "已排队", blocked: "阻塞", cancelled: "已取消", legacy: "旧记录",
};
const runStates = {
  queued: "排队中", running: "运行中", waiting_approval: "等待审批", cancelling: "正在取消",
  succeeded: "已完成", failed: "失败", cancelled: "已取消", interrupted: "已中断",
};
const cancellableRuns = new Set(["queued", "running", "waiting_approval", "cancelling"]);
const blockers = {
  restored_schedule_paused: "实例已恢复，请核对外部结果和预算后重新保存计划。",
  previous_outcome_unknown: "上一轮有未知结果，计划等待人工核查。",
  timezone_data_changed: "时区数据版本已变，请核对时间并重新保存计划。",
  queue_full: "执行队列已满，实例会等待空位。",
};

export function mountScheduleHistory({ getClient, showDialog, onUnauthorized, formatSchedule }) {
  const dialog = el("schedule-history-dialog");
  const confirmation = el("schedule-occurrence-confirm");
  const section = {
    history: { action: "scheduleHistory", empty: "还没有修订记录。" },
    occurrence: { action: "scheduleOccurrences", empty: "还没有运行记录。" },
  };
  let view = null;
  let decision = null;

  function current(state) {
    return state && view === state && state.api === getClient() && dialog.open;
  }

  function row(label, detail) {
    const item = document.createElement("li");
    item.className = "schedule-row";
    const heading = document.createElement("strong");
    heading.textContent = label;
    const note = document.createElement("span");
    note.className = "work-detail";
    note.textContent = detail;
    item.append(heading, note);
    return item;
  }

  function cancelAvailable(value) {
    return (!value.run_id && ["pending", "blocked"].includes(value.state)) ||
      cancellableRuns.has(value.run_state) || value.delivery_pending === true;
  }

  function occurrenceRow(value, state) {
    const detail = [
      value.local_time || value.scheduled_at || "时间未知",
      occurrenceStates[value.state] || value.state,
      value.run_state ? "运行 " + (runStates[value.run_state] || value.run_state) : "",
      value.definition_revision ? "计划修订 " + value.definition_revision : "",
      value.run_error_code || value.error_code,
      value.coalesced_from ? "错过周期合并自 " + value.coalesced_from : "",
    ].filter(Boolean).join(" · ");
    const item = row("第 " + value.sequence + " 次", detail);
    if (value.id && cancelAvailable(value)) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "quiet-button schedule-occurrence-cancel";
      button.disabled = state.refreshing || state.busy;
      button.textContent = "取消本次";
      button.addEventListener("click", () => ask(state, "cancel", value, button));
      item.append(button);
    }
    return item;
  }

  function refused(error) {
    if (error instanceof RequestError && error.status === 401) {
      reset();
      onUnauthorized();
      return true;
    }
    return false;
  }

  async function load(state, part, more = false) {
    if (!current(state) || state.loading.has(part)) return;
    const cursor = state.cursors[part];
    if (more && !cursor) return;
    const prefix = "schedule-" + part;
    const button = el(prefix + "-more");
    const message = el(prefix + "-status");
    const list = el(prefix + "-list");
    state.loading.add(part);
    button.disabled = true;
    message.textContent = "正在读取…";
    try {
      const info = section[part];
      const result = await state.api[info.action](state.id, more ? cursor : 0, AbortSignal.timeout(10000));
      if (!current(state)) return;
      const nodes = result.items.map((value) => part === "history" ? row(
        "修订 " + value.revision,
        [value.name, value.deleted_at ? "已归档" : value.enabled ? "已启用" : "未启用",
          formatSchedule(value.value || value)].join(" · "),
      ) : occurrenceRow(value, state));
      if (more) list.append(...nodes);
      else list.replaceChildren(...nodes);
      state.cursors[part] = result.next_after;
      button.hidden = !result.next_after;
      message.textContent = list.childElementCount ? "" : info.empty;
    } catch (error) {
      if (current(state) && !refused(error)) message.textContent = "暂时无法读取，可以刷新后重试。";
    } finally {
      state.loading.delete(part);
      if (current(state)) button.disabled = false;
    }
  }

  async function loadDefinition(state) {
    try {
      const result = await state.api.schedule(state.id, AbortSignal.timeout(10000));
      if (!current(state)) return;
      const progress = result.progress || {};
      state.blocker = result.blocker?.reason === "unknown" ? result.blocker : null;
      el("schedule-progress").textContent = [
        progress.next_at ? "下次执行 UTC " + progress.next_at : "",
        blockers[progress.error_code] || progress.error_code,
        state.blocker?.run_id ? "待核查运行 " + state.blocker.run_id : "",
      ].filter(Boolean).join(" · ");
      el("schedule-review").hidden = !state.blocker?.fingerprint;
    } catch (error) {
      if (!current(state) || refused(error)) return;
      state.blocker = null;
      el("schedule-review").hidden = true;
      el("schedule-progress").textContent = "暂时无法读取计划状态。";
    }
  }

  function refresh(state) {
    if (!current(state) || state.refreshing) return;
    state.refreshing = true;
    updateActions(state);
    return Promise.all([load(state, "occurrence"), loadDefinition(state)]).finally(() => {
      state.refreshing = false;
      updateActions(state);
    });
  }

  function updateActions(state) {
    if (!current(state)) return;
    const busy = state.refreshing || state.busy;
    for (const button of dialog.querySelectorAll(
      "#schedule-review, #schedule-occurrence-refresh, .schedule-occurrence-cancel"
    )) button.disabled = busy;
  }

  function open(schedule, trigger) {
    const api = getClient();
    if (!api || dialog.open) return;
    const state = view = {
      api, id: schedule.id, loading: new Set(), cursors: {}, blocker: null, busy: false, refreshing: false,
    };
    el("schedule-history-copy").textContent = schedule.name;
    for (const part of Object.keys(section)) {
      el("schedule-" + part + "-list").replaceChildren();
      el("schedule-" + part + "-more").hidden = true;
    }
    el("schedule-progress").textContent = "";
    el("schedule-occurrence-action-status").textContent = "";
    el("schedule-review").hidden = true;
    showDialog(dialog, trigger);
    el("schedule-history-done").focus();
    void load(state, "history");
    void refresh(state);
  }

  function ask(state, kind, target, trigger) {
    if (!current(state) || state.busy || state.refreshing || confirmation.open || !target?.id) return;
    const review = kind === "review";
    decision = { state, kind, target };
    el("schedule-occurrence-confirm-title").textContent = review ? "允许后续调度？" : "取消本次到期？";
    el("schedule-occurrence-confirm-copy").textContent = review
      ? "请核对运行 " + (target.run_id || "未知") + " 的费用、动作和投递。确认只允许未来调度，已有未知结果会保留。"
      : "将请求取消第 " + target.sequence + " 次到期及关联运行。已派发动作仍由它的回执确定结果。";
    el("schedule-occurrence-confirm-apply").textContent = review ? "已核查，允许后续调度" : "确认取消";
    confirmation.returnValue = "";
    showDialog(confirmation, trigger);
  }

  async function apply(snapshot) {
    const { state, kind, target } = snapshot;
    if (!current(state) || state.busy) return;
    const status = el("schedule-occurrence-action-status");
    if (kind === "review" && state.blocker?.fingerprint !== target.fingerprint) {
      status.textContent = "待核查记录已变化，请刷新后核对。";
      return;
    }
    state.busy = true;
    updateActions(state);
    status.textContent = "正在提交…";
    try {
      const signal = AbortSignal.timeout(15000);
      const receipt = kind === "review"
        ? await state.api.reviewScheduleOccurrence(state.id, target, signal)
        : await state.api.cancelScheduleOccurrence(state.id, target.id, signal);
      if (!current(state)) return;
      status.textContent = receipt.reviewed ? "已记录核查，旧结果继续保留。" :
        receipt.accepted ? "取消请求已受理。请核对运行记录。" : "结果待核对。";
    } catch (error) {
      if (!current(state) || refused(error)) return;
      status.textContent = error instanceof RequestError && [404, 409, 422].includes(error.status)
        ? "记录可能已变化，请按最新状态核对。"
        : "提交结果待核对，请先查看最新运行记录。";
    } finally {
      if (current(state)) {
        await refresh(state);
        state.busy = false;
        updateActions(state);
      }
    }
  }

  function reset() {
    view = decision = null;
    if (confirmation.open) confirmation.close();
    if (dialog.open) dialog.close();
  }

  confirmation.addEventListener("close", () => {
    const snapshot = decision;
    decision = null;
    if (snapshot && confirmation.returnValue === "apply") void apply(snapshot);
  });
  dialog.addEventListener("close", () => { view = null; });
  el("schedule-history-done").addEventListener("click", reset);
  el("close-schedule-history").addEventListener("click", reset);
  el("schedule-history-more").addEventListener("click", () => void load(view, "history", true));
  el("schedule-occurrence-more").addEventListener("click", () => void load(view, "occurrence", true));
  el("schedule-occurrence-refresh").addEventListener("click", () => void refresh(view));
  el("schedule-review").addEventListener("click", (event) => ask(view, "review", view?.blocker, event.currentTarget));

  return { open, reset };
}
