import { ProtocolError, RequestError } from "./api.js?v=20261208dev09";

// W06.3 动作核查与证据历史。核查只登记所有者对一次未知写动作的独立人工
// 观察：原始执行状态与副作用保持原样，不执行、重试或批准原工具。提交绑定
// 所选动作详情快照（revision/history_epoch/fingerprint/policy），review_id
// 是本次核查生成的唯一提交标识；结果未知时先只读核对，再显式重放同一请求，
// 不换标识重发。

const $ = (id) => document.getElementById(id);
const decisions = {
  applied: "已核实已产生副作用",
  not_applied: "已核实未产生副作用",
  still_unknown: "核查后仍无法确定",
};
const reasons = {
  action_not_unknown: "原始动作不是未知结果",
  action_not_write: "此动作不是写动作",
  action_still_active: "动作仍在执行或等待处理",
  action_not_ended: "动作尚未登记结束时间",
  run_not_terminal: "运行尚未结束",
  action_review_source_changed: "核查依据已变化，旧依据不再可用",
  action_review_observation_too_large: "观察结果过大，需要离线核查",
  source_erased: "来源已遗忘，旧正文不再显示",
  history_epoch_changed: "恢复后的核查代次已变化",
};
const POLICY = "action-review-1";
const ROW_LIMIT = 200;
const MAP_LIMIT = 64;

const decisionLabel = (value) => Object.hasOwn(decisions, value) ? decisions[value] : value || "";
const node = (tag, value, className) => {
  const element = document.createElement(tag);
  if (value !== undefined && value !== null) element.textContent = value;
  if (className) element.className = className;
  return element;
};

/** Read only the connected agent's unknown write actions and their reviews. */
export function mountReviewPage({ getContext, onUnauthorized }) {
  let generation = 0;          // agent scope + section visibility
  let detailVersion = 0;
  let historyVersion = 0;
  let listController, detailController, historyController;
  let rows = [];               // list summaries, bounded
  let after = 0;               // list cursor
  let selected = "";
  let detail = null;
  let historyRows = [];
  let historyAfter = 0;
  let lastAgent = "";
  let listBusy = false, detailBusy = false, historyBusy = false, submitting = false;
  const drafts = new Map();    // agent/action -> { decision, evidence, version }
  const pending = new Map();   // agent/action -> { request, replayable }
  const remembered = new Map();// agent -> action id

  const context = () => getContext();
  const capture = () => ({ ...context(), generation });
  const keyOf = (agentId, actionId) => agentId + "/" + actionId;
  const currentKey = () => keyOf(context().agentId || "", selected);
  const active = (target) => target.generation === generation && target.agentId === (context().agentId || "") &&
    !$("review-section").hidden;
  const draft = (identity = currentKey()) => drafts.get(identity) || { decision: "", evidence: "", version: 0 };
  const unresolved = () => pending.get(currentKey());
  const status = (message, tone = "muted") => {
    $("review-status").textContent = message;
    $("review-status").dataset.tone = tone;
  };
  const listStatus = (message, tone = "muted") => {
    $("review-list-status").textContent = message;
    $("review-list-status").dataset.tone = tone;
  };

  function eligible() {
    return Boolean(detail && detail.eligible && detail.policy === POLICY && detail.proof?.writes === true &&
      !unresolved() && (detail.state === "unknown" || detail.effect === "unknown"));
  }

  function controls() {
    const pendingEntry = unresolved();
    const ready = eligible() && !detailBusy && !submitting;
    const note = draft();
    $("review-select").disabled = submitting || listBusy;
    $("review-refresh").disabled = listBusy || submitting;
    $("review-more").disabled = listBusy || submitting;
    $("review-more").hidden = !after || rows.length >= ROW_LIMIT;
    $("review-refresh-detail").disabled = !selected || detailBusy || submitting;
    $("review-decision").disabled = !ready;
    $("review-evidence").disabled = !ready;
    $("review-clear").disabled = submitting || Boolean(pendingEntry) || !drafts.has(currentKey());
    $("review-recheck").hidden = !pendingEntry;
    $("review-recheck").disabled = submitting || detailBusy;
    $("review-replay").hidden = !pendingEntry || pendingEntry.replayable !== true;
    $("review-replay").disabled = submitting || detailBusy;
    $("review-submit").disabled = !ready || !decisions[note.decision] || !note.evidence.trim();
    $("review-more-history").disabled = historyBusy || detailBusy || submitting;
    $("review-more-history").hidden = !historyAfter || historyRows.length >= ROW_LIMIT;
    $("review-section").setAttribute("aria-busy", String(listBusy || detailBusy));
  }

  function restoreDraft() {
    const note = draft();
    $("review-decision").value = note.decision;
    $("review-evidence").value = note.evidence;
    controls();
  }

  function rememberDraft() {
    const identity = currentKey();
    if (!drafts.has(identity) && drafts.size >= MAP_LIMIT) drafts.delete(drafts.keys().next().value);
    drafts.set(identity, {
      decision: $("review-decision").value,
      evidence: $("review-evidence").value,
      version: draft(identity).version + 1,
    });
    controls();
  }

  function renderList() {
    $("review-select").replaceChildren(
      new Option("选择待核查动作", ""),
      ...rows.map((row) => {
        const settled = row.reviewValid && row.resolution ? decisionLabel(row.resolution) : "";
        return new Option(row.tool + " · " + row.actionId + (settled ? " · " + settled : " · 待核查"), row.actionId);
      }),
    );
    $("review-select").value = selected;
  }

  function recordCard(row) {
    const card = node("article", "", "review-record");
    card.dataset.reviewId = row.id;
    card.append(node("strong", decisionLabel(row.decision) || row.decision || "核查记录", "review-record-title"));
    const meta = [];
    if (row.createdAt) meta.push(row.createdAt);
    if (row.revision != null) meta.push("核查修订 " + row.revision);
    meta.push("记录 " + row.id);
    if (row.evidenceSha256) meta.push("依据指纹 " + row.evidenceSha256);
    card.append(node("p", meta.join(" · "), "work-detail"));
    if (row.evidenceAvailable && typeof row.evidence === "string" && row.evidence) {
      card.append(node("p", row.evidence, "review-evidence-body"));
    } else {
      card.append(node("p", "核查依据正文已清除或不可用，不显示旧内容。", "review-evidence-missing"));
    }
    return card;
  }

  function renderHistory() {
    $("review-history").replaceChildren(...historyRows.map(recordCard));
    controls();
  }

  function clearDetailDom() {
    $("review-detail").replaceChildren();
    $("review-history").replaceChildren();
  }

  function clearDetail() {
    detail = null;
    historyRows = [];
    historyAfter = 0;
    detailVersion++;
    historyVersion++;
    detailController?.abort(); detailController = undefined;
    historyController?.abort(); historyController = undefined;
    detailBusy = historyBusy = false;
    clearDetailDom();
    controls();
  }

  function proofLines(value) {
    const proof = value.proof;
    if (!proof) return ["核查依据不可用；旧详情与正文不再显示。"];
    const lines = [];
    const source = proof.source && typeof proof.source === "object" ? proof.source : {};
    lines.push("依据来源类型 " + (typeof source.kind === "string" && source.kind ? source.kind : "未提供"));
    if (typeof source.package_sha256 === "string" && source.package_sha256) {
      lines.push("插件包 SHA-256 " + source.package_sha256);
    }
    if (typeof proof.arguments_sha256 === "string") lines.push("参数 SHA-256 " + proof.arguments_sha256);
    if (typeof proof.result_sha256 === "string") lines.push("结果 SHA-256 " + proof.result_sha256);
    lines.push("当前仅展示固定身份与核查元数据，不读取动作参数或结果原文。");
    return lines;
  }

  function rememberListRow(value) {
    rows = rows.filter((item) => item.actionId !== value.actionId);
    rows.push({
      actionId: value.actionId,
      tool: value.tool,
      state: value.state,
      effect: value.effect,
      revision: value.revision,
      eligible: value.eligible,
      reviewValid: value.reviewValid,
      resolution: value.resolution,
    });
    if (rows.length > ROW_LIMIT) rows = rows.slice(rows.length - ROW_LIMIT);
  }

  function renderDetail(value) {
    detail = value;
    detailVersion++;
    historyVersion++;
    detailBusy = historyBusy = false;
    const box = node("div", "", "review-detail");
    box.append(node("h3", "工具 " + value.tool, "review-heading"));
    const metadata = node("dl", "", "review-metadata");
    const pair = (term, description, id) => {
      const value = node("dd", description);
      if (id) value.id = id;
      metadata.append(node("dt", term), value);
    };
    pair("动作", value.actionId);
    pair("运行", value.runId + " · " + value.runState);
    pair("原始执行状态", value.state, "review-original-state");
    pair("原始副作用", value.effect, "review-original-effect");
    pair("结束时间", value.endedAt || "尚未登记");
    pair("核查修订", String(value.revision));
    pair("核查代次", value.historyEpoch);
    pair("固定核查指纹", value.fingerprint);
    box.append(metadata);
    if (value.lastReview) {
      box.append(node("p", "独立核查结论：" + decisionLabel(value.lastReview.decision) +
        (value.reviewValid ? "" : "（依据已变化，当前结论不生效）"), "review-conclusion"));
    } else {
      box.append(node("p", "尚无独立人工核查结论。", "review-conclusion"));
    }
    for (const line of proofLines(value)) box.append(node("p", line, "work-detail"));
    if (value.protectedReasons.length) {
      box.append(node("p", "当前限制：" +
        value.protectedReasons.map((reason) => Object.hasOwn(reasons, reason) ? reasons[reason] : reason).join("；"),
        "review-warning"));
    }
    if (value.policy !== POLICY) box.append(node("p", "核查策略不匹配，请核对前后端版本。", "review-warning"));
    box.append(node("p",
      "核查不改写原始 unknown，不执行或重试旧动作；费用与投递另行核查。确认已生效或未生效会解除本动作对启用计划未来到期调度的阻塞。",
      "work-detail"));
    $("review-detail").replaceChildren(box);
    historyRows = value.history.slice(0, ROW_LIMIT);
    historyAfter = value.historyAfter || 0;
    renderHistory();
    rememberListRow(value);
    renderList();
  }

  function resetView() {
    rows = [];
    after = 0;
    selected = "";
    clearDetail();
    renderList();
    listStatus("");
    status("");
  }

  function suspend() {
    generation++;
    listController?.abort(); listController = undefined;
    listBusy = false;
    // 切换空间或离开本页时释放提交占位：原请求仍按「空间/动作」保留在
    // pending 里，返回后以未确认状态恢复；在途回执不会写入新对象。
    submitting = false;
    clearDetail();
    renderList();
    status("");
  }

  function reset({ clearDrafts = false } = {}) {
    suspend();
    if (clearDrafts) {
      drafts.clear();
      pending.clear();
      remembered.clear();
    }
    lastAgent = "";
  }

  async function loadList(more = false) {
    const api = context().api;
    if (!api || listBusy) return;
    const target = capture();
    listController?.abort();
    listController = new AbortController();
    const local = listController;
    listBusy = true;
    if (!more) {
      after = 0;
      rows = [];
      renderList();
    }
    controls();
    listStatus(more ? "正在读取更多待核查动作…" : "正在读取当前空间的待核查动作…");
    try {
      const page = await api.actionReviews(more ? after : 0,
        AbortSignal.any([local.signal, AbortSignal.timeout(15000)]));
      if (!active(target) || local.signal.aborted) return;
      const known = new Set(rows.map((row) => row.actionId));
      for (const row of page.rows) if (!known.has(row.actionId)) rows.push(row);
      rows = rows.slice(0, ROW_LIMIT);
      after = page.after || 0;
      renderList();
      listStatus("当前显示 " + rows.length + " 个动作，最多 " + ROW_LIMIT + " 个。" +
        (after ? "还有记录可继续读取。" : "已读到当前末尾。原始未知结果与独立核查结论分别保留。"));
    } catch (error) {
      if (!active(target) || local.signal.aborted) return;
      if (error instanceof RequestError && error.status === 401) { onUnauthorized(); return; }
      listStatus("待核查动作读取失败，请显式刷新。已显示的内容保持不变。", "warning");
    } finally {
      if (active(target) && !local.signal.aborted) {
        listBusy = false;
        controls();
      }
    }
  }

  async function loadDetail({ quiet = false } = {}) {
    const api = context().api;
    if (!api || !selected) return;
    const target = capture();
    const identity = selected;
    detailController?.abort();
    detailController = new AbortController();
    const local = detailController;
    const version = ++detailVersion;
    detailBusy = true;
    clearDetailDom();
    controls();
    if (!quiet) status("正在核对动作原始状态、固定依据与实际工作是否结束…");
    try {
      const value = await api.actionReview(identity, AbortSignal.any([local.signal, AbortSignal.timeout(15000)]));
      if (!active(target) || local.signal.aborted || version !== detailVersion || identity !== selected) return;
      renderDetail(value);
      if (unresolved()) {
        status("上次登记结果尚未确认。原请求与核查意图已保留；请用「核对上次登记结果」只读核对后决定是否重放相同请求。", "warning");
      } else if (value.eligible && value.policy === POLICY) {
        status("可登记独立核查结论；请先在目标应用核实，登记不会执行动作。");
      } else {
        status("当前只读：实际工作、状态或依据尚不满足核查条件，请处理限制后显式刷新。");
      }
    } catch (error) {
      if (!active(target) || local.signal.aborted || version !== detailVersion || identity !== selected) return;
      clearDetail();
      if (error instanceof RequestError && error.status === 401) { onUnauthorized(); return; }
      if (error instanceof RequestError && [403, 404, 409, 410].includes(error.status)) {
        status("详情已不可用或核查代次已变化，旧详情与依据已清空；核查草稿保留，请刷新或改选其他动作。", "warning");
        return;
      }
      status("暂时无法读取动作详情，旧详情已清空。请刷新重试。", "warning");
    } finally {
      if (active(target) && !local.signal.aborted && version === detailVersion) {
        detailBusy = false;
        controls();
      }
    }
  }

  async function moreHistory() {
    const api = context().api;
    if (!api || !selected || !detail || !historyAfter || historyBusy) return;
    const target = capture();
    const identity = selected;
    historyController?.abort();
    historyController = new AbortController();
    const local = historyController;
    const version = ++historyVersion;
    historyBusy = true;
    controls();
    try {
      const page = await api.actionReviewHistory(identity, historyAfter,
        AbortSignal.any([local.signal, AbortSignal.timeout(15000)]));
      if (!active(target) || local.signal.aborted || version !== historyVersion || identity !== selected) return;
      const known = new Set(historyRows.map((row) => row.id));
      for (const row of page.rows) if (!known.has(row.id) && historyRows.length < ROW_LIMIT) historyRows.push(row);
      historyAfter = page.after || 0;
      renderHistory();
    } catch (error) {
      if (!active(target) || local.signal.aborted || version !== historyVersion) return;
      clearDetail();
      status("核查记录读取失败或已变化，旧详情和记录已清空；核查草稿保留，请刷新所选动作。", "warning");
    } finally {
      if (active(target) && !local.signal.aborted && version === historyVersion) {
        historyBusy = false;
        controls();
      }
    }
  }

  function matchesSnapshot(value, request) {
    return Boolean(value && value.eligible && value.policy === POLICY &&
      value.revision === request.revision && value.historyEpoch === request.history_epoch &&
      value.fingerprint === request.fingerprint);
  }

  /** Confirm dialog; default focus stays on cancel, Esc returns to the trigger. */
  function confirmSubmission(request) {
    return new Promise((resolve) => {
      const dialog = $("review-confirm-dialog");
      if (dialog.open) { resolve(false); return; }
      let decided = false;
      const close = (value) => { decided = value; dialog.close(); };
      dialog.addEventListener("close", () => {
        const trigger = document.activeElement;
        if (trigger?.isConnected && !trigger.disabled) trigger.focus();
        resolve(decided);
      }, { once: true });
      $("review-confirm-scope").textContent = "空间：" + (context().agentName || context().agentId) +
        "；动作 " + selected + "；运行 " + (detail?.runId || "");
      $("review-confirm-summary").textContent = "结论：" + decisionLabel(request.decision) +
        "。依据：" + request.evidence;
      $("review-confirm-decision").textContent = "修订 " + request.revision + "；核查代次 " + request.history_epoch +
        "；指纹 " + request.fingerprint.slice(0, 16) + "…。登记标识 " + request.review_id;
      $("review-confirm-error").textContent = "";
      $("review-confirm-ok").onclick = () => close(true);
      $("review-confirm-cancel").onclick = () => close(false);
      $("review-confirm-close").onclick = () => close(false);
      dialog.showModal();
      $("review-confirm-cancel").focus();
    });
  }

  function snapshotRequest(note) {
    return {
      review_id: crypto.randomUUID(),
      revision: detail.revision,
      history_epoch: detail.historyEpoch,
      fingerprint: detail.fingerprint,
      policy: detail.policy,
      decision: note.decision,
      evidence: note.evidence.trim(),
    };
  }

  async function submit(replay = false) {
    const api = context().api;
    const identity = currentKey();
    const entry = replay ? unresolved() : null;
    if (!api || !selected || submitting) return;
    if (replay && (!entry || entry.replayable !== true)) return;
    const note = replay
      ? { decision: entry.request.decision, evidence: entry.request.evidence, version: draft(identity).version }
      : draft();
    if (!replay && (!eligible() || unresolved() || !decisions[note.decision] || !note.evidence.trim())) return;
    const captured = detail;
    const versionAtSubmit = note.version;
    const target = capture();
    const request = replay ? entry.request : snapshotRequest(note);
    if (!replay && (!captured || captured.policy !== POLICY)) return;
    if (!(await confirmSubmission(request))) return;
    if (!active(target) || submitting || identity !== currentKey() || (!replay && detail !== captured)) return;
    if (!replay && pending.size >= MAP_LIMIT) {
      status("尚未核清的核查登记较多，请先核对已有请求。", "warning");
      return;
    }
    const pendingEntry = replay ? entry : { request, replayable: false };
    if (!replay) pending.set(identity, pendingEntry);
    submitting = true;
    controls();
    try {
      const value = await api.submitActionReview(selected, request, AbortSignal.timeout(20000));
      if (pending.get(identity) === pendingEntry) pending.delete(identity);
      const latest = draft(identity);
      if (!replay && drafts.has(identity) && latest.version === versionAtSubmit &&
        latest.decision === request.decision && latest.evidence.trim() === request.evidence) {
        drafts.delete(identity);
      }
      if (!active(target) || identity !== currentKey()) return;
      renderDetail(value);
      restoreDraft();
      status("独立核查已登记" + (value.replayed === true ? "（重放相同请求，服务端幂等回执）" : "") +
        "。原始 unknown 与副作用保持原样；没有执行或重试动作。", "success");
    } catch (error) {
      if (!active(target) || identity !== currentKey()) return;
      if (error instanceof RequestError && error.status === 401) { onUnauthorized(); return; }
      const code = error instanceof RequestError ? error.status : 0;
      if (code === 403 || code === 404) {
        if (pending.get(identity) === pendingEntry) pending.delete(identity);
        status("登记没有送达：实例没有这个核查入口或动作已不可见；请刷新列表后重新核对。", "warning");
        return;
      }
      if (code === 409 || code === 410) {
        if (pending.get(identity) === pendingEntry) pending.delete(identity);
        clearDetail();
        status("动作、修订或核查代次已变化，登记未受理；旧详情已清空，当前核查草稿保留，请刷新后重新核对。", "warning");
        return;
      }
      if (code === 422) {
        if (pending.get(identity) === pendingEntry) pending.delete(identity);
        status("提交未接受：结论或依据不符合要求（依据需 1–2000 个非空白字符）。请修改草稿后重新提交。", "warning");
        return;
      }
      if (error instanceof ProtocolError) {
        if (pending.get(identity) === pendingEntry) pending.delete(identity);
        clearDetail();
        status("实例返回的核查数据不符合预期，旧详情已清空；请刷新核对。", "warning");
        return;
      }
      // 503、网络异常等：请求可能已受理，结果未知。保留原请求与标识，
      // 只能显式只读核对后重放相同请求，不自动换标识重发。
      pendingEntry.replayable = false;
      status("登记结果尚未确认。原请求身份与依据已保留；请用「核对上次登记结果」只读核对，确认后才能重放相同请求。", "warning");
    } finally {
      submitting = false;
      controls();
    }
  }

  /** Explicit read-only reconciliation of an unresolved submission. */
  async function recheck() {
    const entry = unresolved();
    if (!entry || submitting) return;
    await loadDetail({ quiet: true });
    const identity = currentKey();
    if (!detail) return;
    if (pending.get(identity) !== entry) return;
    if (historyRows.some((row) => row.id === entry.request.review_id) ||
      detail.lastReview?.id === entry.request.review_id) {
      pending.delete(identity);
      status("上次登记已确认生效：结论「" + decisionLabel(entry.request.decision) +
        "」。原始 unknown 与副作用保持原样。", "success");
      restoreDraft();
      return;
    }
    if (matchesSnapshot(detail, entry.request)) {
      entry.replayable = true;
      status("原请求与当前详情快照一致；可显式重放完全相同的登记请求（服务端幂等），或改选其他动作。不会自动重发。");
      controls();
      return;
    }
    pending.delete(identity);
    status("当前核查代次、指纹或资格已变化，原请求不能重放；请基于最新详情重新填写核查。草稿保留。", "warning");
    restoreDraft();
  }

  function select(actionId) {
    if (submitting) return;
    selected = actionId;
    if (context().agentId) remembered.set(context().agentId, selected);
    clearDetail();
    restoreDraft();
    if (unresolved()) status("上次登记结果尚未确认；已恢复原动作的核查状态，请先核对后再操作。", "warning");
    void loadDetail();
  }

  $("review-form").addEventListener("submit", (event) => {
    event.preventDefault();
    void submit(false);
  });
  $("review-recheck").addEventListener("click", () => void recheck());
  $("review-replay").addEventListener("click", () => void submit(true));
  $("review-clear").addEventListener("click", () => {
    if (submitting || unresolved()) return;
    drafts.delete(currentKey());
    restoreDraft();
  });
  for (const id of ["review-decision", "review-evidence"]) {
    $(id).addEventListener("input", () => {
      if (submitting || unresolved()) { restoreDraft(); return; }
      rememberDraft();
    });
  }
  $("review-select").addEventListener("change", () => select($("review-select").value));
  $("review-refresh").addEventListener("click", () => void loadList(false));
  $("review-more").addEventListener("click", () => void loadList(true));
  $("review-refresh-detail").addEventListener("click", () => void loadDetail());
  $("review-more-history").addEventListener("click", () => void moreHistory());

  return {
    show: async () => {
      generation++;
      const target = capture();
      const api = target.api;
      $("review-owner").textContent = api ? "空间：" + (target.agentName || target.agentId) : "";
      if (!api) {
        resetView();
        status("连接实例后可核查真实动作；演示不会读取私有数据。");
        return;
      }
      if (lastAgent !== target.agentId) {
        lastAgent = target.agentId;
        resetView();
        selected = remembered.get(target.agentId) || "";
        renderList();
        restoreDraft();
      }
      await loadList(false);
      if (!active(target) || !selected) return;
      await loadDetail();
    },
    suspend,
    reset,
  };
}
