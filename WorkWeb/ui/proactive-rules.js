import { RequestError } from "./api.js?v=20261207w23r1";

const modeLabels = { off: "关闭", observe: "仅观察", auto: "自动派发（按来源限权）" };

export function mountProactiveRules(getClient, expireConnection) {
  const element = (id) => document.getElementById(id);
  const section = element("proactive-rules");
  const form = element("proactive-rules-form");
  const select = element("proactive-rule-select");
  const status = element("proactive-rules-status");
  const source = element("proactive-rule-source");
  const key = element("proactive-rule-key");
  const mode = element("proactive-rule-mode");
  const thread = element("proactive-rule-thread");
  const dialog = element("proactive-rule-confirm");
  let rules = [];
  let proposal = null;
  let generation = 0;
  let busy = false;

  function setBusy(value) {
    busy = value;
    for (const field of form.elements) field.disabled = value;
    element("proactive-rules-refresh").disabled = value;
  }

  function choose(row) {
    source.value = row?.source || "schedule";
    key.value = row?.source_key || "";
    mode.value = row?.mode || "off";
    thread.value = row?.external_thread_key || "";
    status.textContent = row ? `当前修订 ${row.revision}。` : "";
  }

  function populate(rows, selected = select.value) {
    rules = rows;
    select.replaceChildren(new Option("新建规则", ""), ...rules.map((row) =>
      new Option(`${row.source_key} · ${modeLabels[row.mode] || row.mode}`, row.id)));
    select.value = rules.some((row) => row.id === selected) ? selected : "";
    choose(rules.find((row) => row.id === select.value));
  }

  function reset() {
    generation++;
    proposal = null;
    if (dialog.open) dialog.close();
    section.open = false;
    populate([], "");
    setBusy(false);
  }

  async function refresh(scheduleKey = "") {
    const api = getClient();
    if (!api || !section.open || busy) return;
    const loaded = ++generation;
    setBusy(true);
    status.textContent = "正在读取主动规则…";
    try {
      const rows = await api.proactiveRules(AbortSignal.timeout(10000));
      if (loaded !== generation || api !== getClient() || !section.open) return;
      const rule = scheduleKey && rows.find((row) => row.source === "schedule" && row.source_key === scheduleKey);
      populate(rows, scheduleKey ? rule?.id || "" : select.value);
      if (scheduleKey && !rule) key.value = scheduleKey;
      if (!rows.length && !scheduleKey) status.textContent = "暂无主动规则。";
    } catch (error) {
      if (loaded !== generation || api !== getClient() || !section.open) return;
      if (error instanceof RequestError && error.status === 401) expireConnection();
      else status.textContent = "暂时无法读取主动规则。";
    } finally {
      if (loaded === generation) setBusy(false);
    }
  }

  section.addEventListener("toggle", () => {
    if (section.open) void refresh();
  });
  function openSchedule(id) {
    section.open = true;
    element("proactive-rules-entry").focus();
    void refresh("schedule:" + id);
  }

  element("proactive-rules-refresh").addEventListener("click", () => void refresh());
  select.addEventListener("change", () => choose(rules.find((row) => row.id === select.value)));
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const api = getClient();
    const scopeKey = key.value.trim();
    if (!api || busy || !section.open || !scopeKey) return;
    if (!scopeKey.startsWith(source.value + ":") || scopeKey === source.value + ":") {
      status.textContent = "来源标识须以 " + source.value + ": 开头，并包含具体账号或计划 ID。";
      key.focus();
      return;
    }
    proposal = { api, generation, body: {
      source: source.value, source_key: scopeKey, mode: mode.value, external_thread_key: thread.value.trim() || null,
    } };
    element("proactive-rule-confirm-copy").textContent = `${scopeKey} 的接入方式将设为「${modeLabels[mode.value]}」。`;
    dialog.showModal();
    element("proactive-rule-cancel").focus();
  });

  element("proactive-rule-cancel").addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", () => { proposal = null; });
  element("proactive-rule-apply").addEventListener("click", async () => {
    const accepted = proposal;
    proposal = null;
    dialog.close();
    if (!accepted || busy || accepted.generation !== generation || accepted.api !== getClient()) return;
    const savedIn = ++generation;
    const current = () => savedIn === generation && accepted.api === getClient() && section.open;
    setBusy(true);
    status.textContent = "正在保存规则…";
    let receipt;
    try {
      receipt = await accepted.api.setProactiveRule(accepted.body, AbortSignal.timeout(15000));
      if (!current()) return;
      const rows = await accepted.api.proactiveRules(AbortSignal.timeout(10000));
      if (!current()) return;
      populate(rows, receipt.rule_id);
      const readback = rows.find((row) => row.id === receipt.rule_id);
      status.textContent = readback?.revision === receipt.revision
        ? `已保存并回读规则修订 ${receipt.revision}。` : "保存已返回，当前规则请以列表为准。";
    } catch (error) {
      if (!current()) return;
      if (error instanceof RequestError && error.status === 401) expireConnection();
      else status.textContent = receipt ? "保存已返回，暂时无法重新读取规则。" : "规则结果待核对，请刷新后重试。";
    } finally {
      if (savedIn === generation) setBusy(false);
    }
  });

  return { openSchedule, reset };
}
