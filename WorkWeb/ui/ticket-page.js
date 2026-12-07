import { ProtocolError, RequestError } from "./api.js?v=20261207w23r1";

const $ = (id) => document.getElementById(id);
const names = {
  queued: "排队中", running: "执行中", succeeded: "已完成", failed: "失败",
  interrupted: "已中断", cancelled: "已取消", cancelling: "取消收尾中",
  waiting_approval: "等待审批", waiting_peer: "等待同伴", waiting_external: "等待外部作业",
  blocked: "被阻塞", unknown: "状态未知",
};
const profiles = { research: "资料", coding: "实现", verification: "核验", documentation: "文档" };
const jobPhases = {
  waiting: "排队等待", executing: "正在执行", cleaning_up: "取消收尾中",
  needs_review: "待核查", cancelled: "已取消", succeeded: "已完成",
  failed: "未完成", interrupted: "已中断",
};
const jobLiveStates = new Set(["queued", "running", "cancelling"]);
const outcomes = { completed: "已完成交付", partial: "部分交付", failed: "交付未完成" };
const publishLiveStates = new Set(["queued", "running", "waiting_approval", "waiting_peer", "waiting_external"]);
const text = (value) => typeof value === "string" ? value : "";
const label = (value) => Object.hasOwn(names, value) ? names[value] : value || "未上报";
const phaseLabel = (value) => Object.hasOwn(jobPhases, value) ? jobPhases[value] : value || "未上报";
const node = (tag, value, className) => {
  const element = document.createElement(tag);
  if (value !== undefined) element.textContent = value;
  if (className) element.className = className;
  return element;
};

/** Read only the selected conversation's public Ticket projection. */
export function mountTicketPage({ getContext, onUnauthorized }) {
  const remembered = new Map();
  let generation = 0, detailVersion = 0, controller, detailController;
  let phase = "idle", mode = "ticket", chosen = "", options = [], runs = [];
  let currentDetail = null;
  const jobViews = new Map();
  const openJobs = new Set();
  const jobControllers = new Set();
  const scopeKey = (context) => context.agentId + "/" + context.selection?.id;
  const capture = () => ({ ...getContext(), generation });
  const active = (target) => {
    const context = getContext();
    return target.generation === generation && target.api === context.api && target.agentId === context.agentId &&
      target.selection === context.selection && !$('ticket-section').hidden;
  };
  const signal = (local) => AbortSignal.any([local.signal, AbortSignal.timeout(15000)]);
  const status = (message, tone = "muted") => {
    $('ticket-status').textContent = message;
    $('ticket-status').dataset.tone = tone;
  };
  const clearDetail = () => {
    currentDetail = null;
    jobViews.clear();
    openJobs.clear();
    for (const item of jobControllers) item.abort();
    jobControllers.clear();
    $('ticket-detail').replaceChildren();
  };
  const choices = () => mode === "ticket" ? options.map((row) => ({ id: row.ticket_id,
    label: (row.title || "未命名目标") + " · 目标 v" + row.goal_version + " · " + row.ticket_id.slice(0, 8) })) :
    runs.map((row) => ({ id: row.id, label: (row.label || "会话回合") + " · " + label(row.state) + " · " + row.id.slice(0, 8) }));

  function controls() {
    const context = getContext();
    const loading = phase === "loading-options";
    $('ticket-source').disabled = loading || !context.api || !context.selection?.id || (!options.length && !runs.length);
    $('ticket-select').disabled = loading || !choices().length;
    $('ticket-refresh').disabled = !context.api;
    $('ticket-section').setAttribute("aria-busy", String(loading || phase === "loading-detail"));
  }
  function populate() {
    $('ticket-source').value = mode;
    $('ticket-select-label').textContent = mode === "ticket" ? "选择 Ticket 目标" : "选择当前会话回合";
    $('ticket-select').replaceChildren(new Option("请选择目标", ""), ...choices().map((row) => new Option(row.label, row.id)));
    $('ticket-select').value = chosen;
    controls();
  }
  function suspend({ clearSelections = false } = {}) {
    generation += 1; detailVersion += 1;
    controller?.abort(); detailController?.abort();
    controller = detailController = undefined;
    phase = "idle"; options = []; runs = []; chosen = "";
    if (clearSelections) remembered.clear();
    clearDetail(); populate(); status(""); $('ticket-owner').textContent = "";
  }
  function remember() {
    const key = scopeKey(getContext());
    const item = remembered.get(key) || {};
    item.mode = mode; item[mode] = chosen;
    if (!remembered.has(key) && remembered.size >= 64) remembered.delete(remembered.keys().next().value);
    remembered.set(key, item);
  }
  function unavailable(message) {
    options = []; runs = []; chosen = ""; phase = "empty";
    clearDetail(); populate(); status(message, "warning");
  }
  function fail(error, target, detail = false) {
    if (!active(target)) return;
    clearDetail(); phase = "error";
    if (error instanceof RequestError && error.status === 401) { onUnauthorized(); return; }
    if (error instanceof RequestError && [403, 404, 410].includes(error.status)) {
      if (!detail || error.status !== 404) { options = []; runs = []; chosen = ""; }
      else {
        if (mode === "ticket") options = options.filter((row) => row.ticket_id !== chosen);
        else runs = runs.filter((row) => row.id !== chosen);
        chosen = "";
      }
      populate();
      status("该目标已不可见、已移除，或此回合没有可选 Ticket。旧详情已清除，请刷新列表或改选其他目标。", "warning");
    } else status(error instanceof ProtocolError ? "实例返回的 Ticket 数据不符合预期，旧详情已清除。请刷新核对。" :
      "暂时无法读取 Ticket，旧详情已清除。请刷新重试。", "warning");
    controls();
  }
  function pair(host, name, value, id) {
    const term = node("dt", name), description = node("dd", value);
    if (id) description.id = id;
    host.append(term, description);
  }
  /** Acceptance, worker publication and final delivery are accounted separately. */
  function publishStage(tasks) {
    const rows = Array.isArray(tasks) ? tasks.filter((task) => task && typeof task === "object") : [];
    if (!rows.length) return "尚无公开任务";
    const state = (task) => text(task.state);
    const done = rows.filter((task) => state(task) === "succeeded").length;
    const reused = rows.filter((task) => Number.isInteger(task.reused_from_version)).length;
    const live = rows.filter((task) => publishLiveStates.has(state(task))).length;
    const stopped = rows.length - done - live;
    const review = rows.some((task) => state(task) === "unknown" || task.unknown_effect === true ||
      Number(task.unknown_model_calls) > 0);
    let line = "共 " + rows.length + " 项 · 已完成 " + done +
      (reused ? "（含复用旧版本 " + reused + " 项）" : "") +
      (live ? " · 进行或等待 " + live : "") +
      (stopped ? " · 未完成或被阻塞 " + stopped : "");
    if (review) line += " · 含待核查结果";
    if (rows.some((task) => state(task) === "waiting_external")) line += " · 外部作业回执与最终交付分别记账";
    return line;
  }
  function renderDeliveryStages(row, host) {
    host.append(node("h4", "交付阶段"));
    const stages = node("dl", undefined, "ticket-metadata");
    stages.id = "ticket-delivery-stages";
    pair(stages, "受理", row.plan_submitted ?
      "已受理（计划已提交）" + (row.cancel_requested ? " · 已请求取消，后续阶段以服务端为准" : "") :
      "尚未提交计划", "ticket-stage-accepted");
    pair(stages, "Worker 发布", publishStage(row.tasks), "ticket-stage-publish");
    const outcome = row.delivery && typeof row.delivery === "object" ? text(row.delivery.outcome) : "";
    pair(stages, "最终交付", Object.hasOwn(outcomes, outcome) ? outcomes[outcome] : "尚未登记最终交付",
      "ticket-stage-delivery");
    host.append(stages);
    if (Object.hasOwn(outcomes, outcome) && outcome !== "completed") {
      host.append(node("p", outcome === "partial" ?
        "部分任务未通过核验；已交付内容以服务端交付消息为准，不把部分交付记为完成。" :
        "最终交付未完成，没有可验收结果；以服务端交付回执为准。", "ticket-warning"));
    } else if (!outcome) {
      host.append(node("p", "任务完成或外部作业回执不等于最终交付完成；最终交付以服务端交付回执为准。", "ticket-warning"));
    }
  }
  function renderJobView(view, host) {
    host.replaceChildren();
    const metadata = node("dl", undefined, "ticket-metadata");
    pair(metadata, "作业编号", text(view.job_id), "ticket-job-id");
    pair(metadata, "作业状态", label(text(view.state)) + " · 阶段 " + phaseLabel(text(view.phase)));
    if (text(view.tool)) pair(metadata, "工具", view.tool);
    if (Number.isInteger(view.goal_version)) {
      pair(metadata, "授权目标", "v" + view.goal_version +
        (Number.isInteger(view.current_goal_version) ? "（当前 v" + view.current_goal_version + "）" : ""));
    }
    if (Number.isInteger(view.resumes) && view.resumes > 0) pair(metadata, "续跑次数", String(view.resumes));
    if (view.receipt && typeof view.receipt === "object") {
      pair(metadata, "回执", (text(view.receipt.outcome) || "已登记") +
        (text(view.receipt.error_code) ? " · " + view.receipt.error_code : ""));
    } else if (text(view.error_code)) pair(metadata, "错误标识", view.error_code);
    if (view.cancel_requested === true) pair(metadata, "取消请求", "服务端已登记");
    host.append(metadata);
    if (view.goal_superseded === true) {
      host.append(node("p", "该作业记录在目标 v" + view.goal_version + "，当前目标已到 v" +
        view.current_goal_version + "。产物与结果以当前版本公开投影为准，旧版本正文不再展示。", "ticket-warning"));
    }
    if (view.phase === "needs_review") {
      host.append(node("p", "作业写入结果未知，需要先在「动作核查」里核对；核查完成前不会重放或改写该作业。", "ticket-warning"));
    }
  }
  async function loadJob(jobId, viewHost, toggle) {
    const api = getContext().api;
    if (!api) return;
    if (openJobs.has(jobId) && viewHost.childElementCount) {
      openJobs.delete(jobId);
      viewHost.replaceChildren();
      if (toggle) toggle.textContent = "作业详情";
      return;
    }
    const local = new AbortController();
    jobControllers.add(local);
    try {
      if (toggle) toggle.disabled = true;
      viewHost.replaceChildren(node("p", "正在读取作业详情…", "work-detail"));
      let view = jobViews.get(jobId);
      if (!view) {
        view = await api.jobDetail(jobId, AbortSignal.any([local.signal, AbortSignal.timeout(15000)]));
        jobViews.set(jobId, view);
      }
      openJobs.add(jobId);
      if (!viewHost.isConnected) return;
      renderJobView(view, viewHost);
      if (toggle) {
        toggle.textContent = "收起作业详情";
        toggle.disabled = false;
      }
    } catch (error) {
      if (!viewHost.isConnected) return;
      openJobs.delete(jobId);
      viewHost.replaceChildren(node("p", error instanceof RequestError && [403, 404, 410].includes(error.status) ?
        "该作业已不在当前空间可见，或已随目标更替撤下。" :
        error instanceof ProtocolError ? "实例返回的作业数据不符合预期，请刷新后重试。" :
        "暂时无法读取作业详情，请稍后重试。", "ticket-warning"));
      if (toggle) toggle.disabled = false;
    } finally {
      jobControllers.delete(local);
    }
  }
  async function requestCancel(jobId) {
    const api = getContext().api;
    if (!api) return;
    const target = capture();
    const local = new AbortController();
    jobControllers.add(local);
    try {
      status("正在请求取消该作业…");
      const view = await api.cancelJob(jobId, AbortSignal.any([local.signal, AbortSignal.timeout(15000)]));
      if (!active(target)) return;
      jobViews.set(jobId, view);
      syncTaskJob(jobId, view);
      status("已登记取消请求，服务端回执阶段「" + phaseLabel(text(view.phase)) + "」。最终结果以服务端状态为准。", "success");
    } catch (error) {
      if (!active(target)) return;
      if (error instanceof RequestError && error.status === 401) { onUnauthorized(); return; }
      status(error instanceof ProtocolError ? "实例返回的取消回执不符合预期，请刷新后重试。" :
        "暂时无法取消该作业，请稍后重试。", "warning");
    } finally {
      jobControllers.delete(local);
    }
  }
  function syncTaskJob(jobId, view) {
    if (!currentDetail) return;
    for (const task of currentDetail.tasks) {
      if (task?.job && text(task.job.job_id) === jobId) {
        task.job = { ...task.job, state: view.state, cancel_requested: view.cancel_requested === true };
      }
    }
    render(currentDetail);
  }
  function jobBlock(task) {
    const job = task.job;
    const jobId = text(job.job_id);
    const block = node("div", "", "ticket-job");
    block.append(node("p", "外部作业：" + label(text(job.state)) +
      (job.cancel_requested ? " · 已请求取消" : ""), "work-detail"));
    const actions = node("div", "", "work-actions ticket-job-actions");
    const detailButton = node("button", "作业详情", "inline-button");
    detailButton.type = "button";
    const cancelButton = node("button", "请求取消", "inline-button");
    cancelButton.type = "button";
    if (job.cancel_requested === true || !jobLiveStates.has(text(job.state)) || !getContext().api) {
      cancelButton.disabled = true;
    }
    const viewHost = node("div", "", "ticket-job-detail");
    actions.append(detailButton, cancelButton);
    block.append(actions, viewHost);
    detailButton.addEventListener("click", () => void loadJob(jobId, viewHost, detailButton));
    cancelButton.addEventListener("click", () => void requestCancel(jobId));
    if (openJobs.has(jobId)) void loadJob(jobId, viewHost, detailButton);
    return block;
  }
  function render(row) {
    currentDetail = row;
    const host = $('ticket-detail'); host.replaceChildren();
    const selected = options.find((item) => item.ticket_id === row.ticket_id);
    host.append(node("h3", selected?.title || "所选 Ticket", "ticket-heading"));
    const metadata = node("dl", undefined, "ticket-metadata");
    pair(metadata, "Ticket", row.ticket_id, "ticket-current-id");
    pair(metadata, "当前目标版本", "v" + row.goal_version, "ticket-goal-version");
    pair(metadata, "当前目标根 Run", row.run_id, "ticket-root-run");
    if (mode === "run") pair(metadata, "选择的会话回合", chosen, "ticket-selected-run");
    pair(metadata, "取消请求", row.cancel_requested ? "服务端已登记；仍需查看实际任务状态" : "未请求取消");
    host.append(metadata);
    if (row.prior_work) host.append(node("p", row.prior_work === "draining" ?
      "旧目标仍在收尾，当前目标等待原资源释放。" : "旧目标存在待核查结果，当前目标尚受其阻塞。", "ticket-warning"));
    renderDeliveryStages(row, host);
    host.append(node("h4", "公开任务状态"));
    const tasks = node("ul", undefined, "ticket-list"); tasks.id = "ticket-tasks";
    for (const task of row.tasks) {
      if (!task || typeof task !== "object") continue;
      const item = node("li");
      item.append(node("strong", text(task.key) || "未命名任务"), node("span", label(text(task.state)), "ticket-state"));
      if (task.profile) item.append(node("p", (Object.hasOwn(profiles, task.profile) ? profiles[task.profile] : text(task.profile)) +
        (Number.isInteger(task.profile_version) ? " · 档案 v" + task.profile_version : ""), "work-detail"));
      if (Number.isInteger(task.goal_version)) item.append(node("p", "授权目标 v" + task.goal_version, "work-detail"));
      if (Number.isInteger(task.reused_from_version)) item.append(node("p", "复用自目标 v" + task.reused_from_version, "work-detail"));
      if (task.unknown_effect || Number(task.unknown_model_calls) > 0) item.append(node("p",
        (task.unknown_effect ? "副作用结果待核查。" : "") + (Number(task.unknown_model_calls) > 0 ? "存在结果未知的模型调用。" : ""), "ticket-warning"));
      if (text(task.error_code)) item.append(node("p", "错误标识：" + task.error_code, "work-detail"));
      if (task.job && typeof task.job === "object" && text(task.job.job_id)) item.append(jobBlock(task));
      tasks.append(item);
    }
    host.append(tasks);
    if (!tasks.children.length) host.append(node("p", "当前目标尚无公开任务。", "work-detail"));
    host.append(node("h4", "当前可见产物"));
    const artifacts = node("ul", undefined, "ticket-list"); artifacts.id = "ticket-artifacts";
    for (const artifact of row.artifacts) {
      if (!artifact || typeof artifact !== "object") continue;
      const item = node("li");
      item.append(node("strong", text(artifact.name) || "未命名产物"), node("span", "版本 " + artifact.version, "ticket-state"));
      const readers = Array.isArray(artifact.readers) ? artifact.readers.filter((reader) => typeof reader === "string") : [];
      item.append(node("p", "当前读者：" + (readers.join("、") || "无已授权的任务读者"), "work-detail"));
      if (Number.isInteger(artifact.goal_version)) item.append(node("p", "目标 v" + artifact.goal_version, "work-detail"));
      artifacts.append(item);
    }
    host.append(artifacts);
    if (!artifacts.children.length) host.append(node("p", "当前没有获准显示的产物。", "work-detail"));
    const changed = selected && selected.goal_version !== row.goal_version;
    if (changed) { selected.goal_version = row.goal_version; populate(); }
    status((changed ? "目标版本已变化，已按本次回读更新。" : "") + "已读取当前空间／会话的公开 Ticket，目标 v" + row.goal_version + "。", "success");
  }

  async function loadDetail() {
    detailController?.abort(); detailController = new AbortController();
    const local = detailController, version = ++detailVersion, target = capture();
    const identity = chosen, source = mode;
    clearDetail();
    if (!identity) { phase = "empty"; status("请选择一个目标后读取详情。"); controls(); return; }
    phase = "loading-detail"; status("正在核对归属并读取所选 Ticket…"); controls();
    const valid = () => active(target) && version === detailVersion && identity === chosen && source === mode;
    try {
      const bound = await target.api.mainSession(signal(local));
      if (!valid()) return;
      if (bound.enabled !== true || bound.session_id !== target.selection.id) {
        unavailable("当前会话已不是协作主会话。旧详情已清除，请切换到当前主会话后重读。"); return;
      }
      const row = await target.api.publicTicket(target.selection.id, source === "ticket" ? { ticketId: identity } : { runId: identity }, signal(local));
      if (!valid()) return;
      if (!options.some((item) => item.ticket_id === row.ticket_id)) throw new RequestError(404);
      phase = "ready"; render(row);
    } catch (error) { if (valid()) fail(error, target, true); }
    finally { if (valid()) controls(); }
  }

  async function show() {
    suspend(); const target = capture();
    $('ticket-owner').textContent = target.api && target.selection?.id ?
      "空间：" + target.agentName + " · 会话：" + target.sessionTitle : "";
    if (!target.api) { status("连接实例后可查看真实 Ticket 历史；演示不会读取私有数据。"); return; }
    if (!target.selection?.id) { status("先选择或建立一段会话，再查看其 Ticket 历史。"); return; }
    controller = new AbortController(); const local = controller;
    phase = "loading-options"; status("正在读取当前会话可见的 Ticket…"); controls();
    try {
      const bound = await target.api.mainSession(signal(local));
      if (!active(target)) return;
      if (bound.enabled !== true) { unavailable("当前实例未启用协作派发，没有可选的 Ticket 历史。"); return; }
      if (bound.session_id !== target.selection.id) { unavailable("当前选择不是协作主会话。请选择本空间的协作主会话后查看历史。"); return; }
      const ticketRows = await target.api.ticketOptions(target.selection.id, signal(local));
      if (!active(target)) return;
      const runRows = await target.api.runs(target.selection.id, signal(local));
      if (!active(target)) return;
      options = ticketRows; runs = runRows;
      const saved = remembered.get(scopeKey(target));
      mode = saved?.mode || "ticket";
      const candidate = saved?.[mode];
      const available = choices();
      chosen = candidate && available.some((item) => item.id === candidate) ? candidate :
        saved ? "" : available[0]?.id || "";
      phase = "empty"; populate();
      if (candidate && !chosen) { status("之前选择的目标已不在当前可见范围，旧详情已清除。请重新选择。", "warning"); return; }
      if (!chosen) { status("当前会话没有可选的 Ticket。协作目标建立后可在此刷新查看。"); return; }
      remember(); await loadDetail();
    } catch (error) { fail(error, target); }
    finally { if (active(target)) controls(); }
  }
  $('ticket-source').addEventListener("change", () => {
    mode = $('ticket-source').value;
    const saved = remembered.get(scopeKey(getContext()));
    const rows = choices();
    // A conversation also contains delivery/ordinary Runs with no selectable
    // Ticket. Preserve the currently displayed target when changing selectors.
    const sameTarget = mode === "run" ? currentDetail?.run_id : currentDetail?.ticket_id;
    chosen = rows.some((row) => row.id === sameTarget) ? sameTarget :
      rows.some((row) => row.id === saved?.[mode]) ? saved[mode] : "";
    remember(); populate(); void loadDetail();
  });
  $('ticket-select').addEventListener("change", () => { chosen = $('ticket-select').value; remember(); void loadDetail(); });
  $('ticket-refresh').addEventListener("click", () => void show());
  document.addEventListener("visibilitychange", () => {
    if ($('ticket-section').hidden) return;
    if (document.hidden) suspend(); else void show();
  });
  return { show, suspend, reset: suspend };
}
