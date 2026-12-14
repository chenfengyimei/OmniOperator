import { ProtocolError, RequestError } from "./api.js?v=20261207w23r1";

const $ = (id) => document.getElementById(id);
const copy = (value) => structuredClone(value);
const kinds = { channel: "渠道", mcp: "MCP", preset: "文本预设", model: "模型" };
const bounded = (maxLength) => ({ maxLength });
const number = (min, max) => ({ type: "number", min, max, step: 1, required: true });
const reference = { maxLength: 200, pattern: "[A-Za-z0-9_.:\\/\\-]*" };
const schemas = {
  channel: [
    ["driver", "渠道驱动", { options: [["qq", "QQ"], ["bilibili", "B 站"], ["android", "Android"]] }],
    ["endpoint", "服务地址（HTTPS/WSS，环回可用 HTTP/WS）", bounded(2000)],
    ["account", "账号标识", bounded(200)],
    ["credential_ref", "凭据引用（填写引用名，不填密钥）", reference],
  ],
  mcp: [
    ["transport", "传输方式", { options: [["stdio", "本机进程 stdio"], ["streamable_http", "远端 Streamable HTTP"]] }],
    ["command", "本机程序命令", bounded(4000)],
    ["arguments", "程序参数（每个输入框为一个公开参数，可保留空参数）", { collection: "array", max: 32 }],
    ["endpoint", "远端服务地址（HTTPS，环回可用 HTTP）", bounded(2000)],
    ["auth_mode", "远端认证方式", { options: [["none", "无需认证"], ["bearer", "凭据引用 Bearer"], ["oauth", "OAuth（需另行显式授权）"]] }],
    ["credential_ref", "凭据引用（填写引用名，不填密钥）", reference],
  ],
  preset: [["content", "预设正文", { type: "textarea", maxLength: 50000, rows: 8 }]],
  model: [
    ["model", "模型 ID", bounded(200)], ["base_url", "模型服务地址", bounded(2000)],
    ["credential_ref", "模型凭据引用", reference],
    ["context_tokens", "声明上下文上限（token）", number(1024, 2000000)],
    ["output_tokens", "单次输出上限（token）", number(1, 100000)],
    ["summary_tokens", "摘要输出预留（token）", number(1, 16000)],
    ["margin_tokens", "安全余量（token）", number(128, 16000)],
    ["counter_mode", "计数模式", { options: [["utf8_upper_bound", "保守 UTF-8 包络"], ["required", "必须存在指定计数器"]] }],
    ["counter_ref", "计数器标识", { maxLength: 100, required: true }],
    ["extra_headers", "公开附加请求头（禁止认证、Cookie 和路由请求头）", { collection: "map", max: 20 }],
  ],
};
const imageSchema = [
  ["protocol", "图像协议", { options: [["disabled", "不附加图像"], ["openai_low", "OpenAI 低细节图像协议"]] }],
  ["per_call_limit", "单次最多附图", number(1, 4)],
  ["run_budget", "每次运行图像请求预算", number(1, 64)],
];
const settingsSchema = [
  ["persona", "人物设定", { type: "textarea", maxLength: 50000, rows: 6 }],
  ["workspace", "工作目录（实例所在设备的现有绝对路径，留空用默认）", bounded(4000)],
  ["daily_budget_micro", "每日预算（微美元，0 表示不设每日上限）", number(0, 1000000000000)],
  ["call_reservation_micro", "单次调用预留（微美元）", number(1, 1000000000000)],
  ["max_steps", "每次运行最多步骤", number(1, 32)],
  ["approval_mode", "审批档位（写操作）", { options: [
    ["manual", "逐次人工审批"],
    ["auto", "自动审批（保留 3 分钟授权窗口）"],
    ["full", "完全访问（授权不过期）"],
  ] }],
  ["disabled_tools", "停用工具（每行一个工具名，修改后立即核验）", { type: "textarea", rows: 4, toolNames: true }],
];
const approvalModes = { manual: "逐次人工审批", auto: "自动审批", full: "完全访问" };

function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  if (className) element.className = className;
  return element;
}

/** Scoped owner forms. Templates/imports remain drafts; no adapter is started here. */
export function mountConfigurationPage({ getContext, onUnauthorized, onSettingsSaved }) {
  const drafts = new Map();
  const preferences = new Map();
  const selections = new Map();
  // Agent switches replace the API client. Keep ownership until the original
  // action settles, even when its view is unmounted and later opened again.
  const pendingActions = new Map();
  let session = 0, epoch = 0, listVersion = 0, detailVersion = 0;
  let kind = "channel", selected = "", rows = [], nextAfter = "";
  let draft = null, prefs = null, models = [], operation = null;
  let loadingList = false, loadingDetail = false;
  let historyRows = [], historyAfter = 0, runtimeHistoryRows = [], runtimeHistoryAfter = 0;
  let confirmation = null, returnFocus = null;
  const key = (identity = selected, category = kind, agent = getContext().agentId) => agent + "/" + category + "/" + (identity || "new");
  const capture = () => ({ ...getContext(), session, epoch, kind, selected, key: key() });
  const scopeCurrent = (target) => {
    const context = getContext();
    return target.api && target.api === context.api && target.agentId === context.agentId && target.session === session;
  };
  const current = (target) => scopeCurrent(target) && target.epoch === epoch && !$('configuration-section').hidden;
  const status = (id, message, tone = "muted") => {
    $(id).textContent = message;
    $(id).dataset.tone = tone;
  };
  const timeout = () => AbortSignal.timeout(15000);
  const actionKey = (agent = getContext().agentId, generation = session) => generation + "/" + agent;

  function cache(map, identity, value) {
    if (!map.has(identity) && map.size >= 64) {
      for (const [name, item] of map) if (!item.dirty && !item.uncertain) map.delete(name);
      if (map.size >= 64) throw new Error("未保存草稿较多，请先保存或放弃部分草稿。");
    }
    map.set(identity, value);
    return value;
  }

  function controls() {
    const busy = Boolean(operation) || pendingActions.has(actionKey()) || loadingList || loadingDetail;
    $('configuration-fields').disabled = busy || !draft || Boolean(draft.archived);
    $('runtime-fields').disabled = busy || !prefs;
    for (const id of ["configuration-kind", "configuration-select", "configuration-new", "configuration-refresh",
      "configuration-more", "configuration-import", "configuration-reload", "runtime-reload", "configuration-tab", "runtime-tab"]) $(id).disabled = busy;
    $('configuration-save').disabled = busy || !draft || Boolean(draft.archived || draft.conflict || draft.uncertain);
    $('runtime-save').disabled = busy || !prefs || Boolean(prefs.conflict || prefs.uncertain);
    for (const id of ["configuration-diagnose", "configuration-export"]) {
      $(id).disabled = busy || !draft?.id || Boolean(draft.archived);
    }
    $('configuration-archive').disabled = busy || !draft?.id || Boolean(draft.archived || draft.conflict || draft.uncertain);
    $('configuration-preview').disabled = busy || !draft;
    $('configuration-export-draft').disabled = busy || !draft;
    $('configuration-history-button').disabled = busy || !draft?.id;
    $('configuration-history-more').disabled = busy;
    $('runtime-history-button').disabled = busy || !prefs;
    $('runtime-history-more').disabled = busy;
    $('configuration-probe').hidden = kind !== "model";
    $('configuration-probe').disabled = busy || !draft?.id || Boolean(draft.dirty || draft.archived);
    $('configuration-apply-preset').hidden = kind !== "preset";
    $('configuration-apply-preset').disabled = busy || !draft?.id || !draft.enabled || Boolean(draft.dirty || draft.archived);
    $('configuration-more').hidden = !nextAfter;
    $('configuration-history-more').hidden = !historyAfter;
    $('runtime-history-more').hidden = !runtimeHistoryAfter;
    if (kind === "mcp" && draft?.kind === "mcp" && !busy && !draft.archived) {
      const remote = draft.value.transport === "streamable_http";
      for (const field of ["command", "arguments"]) $('cfg-mcp-' + field).closest('.configuration-field').hidden = remote;
      for (const field of ["endpoint", "auth_mode"]) $('cfg-mcp-' + field).closest('.configuration-field').hidden = !remote;
    }
  }

  function closeConfirmation(answer = false) {
    const pending = confirmation;
    confirmation = null;
    if ($('configuration-confirm-dialog').open) $('configuration-confirm-dialog').close();
    if (pending) returnFocus = { trigger: pending.trigger, target: pending.target };
    pending?.resolve(answer);
    if (pending?.trigger?.isConnected && !pending.trigger.disabled && current(pending.target)) pending.trigger.focus();
  }

  function ask(title, message, trigger) {
    closeConfirmation();
    $('configuration-confirm-title').textContent = title;
    $('configuration-confirm-copy').textContent = message;
    $('configuration-confirm-dialog').showModal();
    $('configuration-confirm-cancel').focus();
    return new Promise((resolve) => { confirmation = { resolve, trigger, target: capture() }; });
  }

  function reset({ clearDrafts = false } = {}) {
    epoch += 1; listVersion += 1; detailVersion += 1;
    if (clearDrafts) { session += 1; drafts.clear(); preferences.clear(); selections.clear(); pendingActions.clear(); }
    closeConfirmation();
    returnFocus = null;
    operation = null; loadingList = loadingDetail = false;
    draft = prefs = null; rows = []; nextAfter = "";
    historyRows = []; historyAfter = runtimeHistoryAfter = 0; runtimeHistoryRows = [];
    for (const id of ["configuration-values", "runtime-values", "configuration-history", "runtime-history"]) $(id).replaceChildren();
    for (const id of ["configuration-status", "runtime-status", "configuration-diagnosis"]) $(id).textContent = "";
    $('configuration-name').value = "";
    $('configuration-select').replaceChildren();
    $('configuration-file').value = "";
    controls();
  }

  function edited(runtime = false) {
    if (operation || loadingDetail || loadingList) return;
    const item = runtime ? prefs : draft;
    if (!item) return;
    item.dirty = true;
    status(runtime ? "runtime-status" : "configuration-status",
      item.uncertain ? "上次保存结果未确认；草稿保留，请先核对服务端记录并显式重读，不能直接再次保存。" :
      "草稿尚未保存，基于修订 " + (item.revision || 0) + (item.conflict ? "；请先核对冲突。" : "。"));
    controls();
  }

  function collection(parent, id, title, spec, value, changed) {
    const wrapper = node("div", undefined, "configuration-field");
    wrapper.append(node("h4", title));
    const host = node("div", undefined, "configuration-collection"); host.id = id;
    let values = spec.collection === "map" ? Object.entries(value || {}) : [...(value || [])];
    const render = () => {
      host.replaceChildren();
      values.forEach((entry, index) => {
        const row = node("div", undefined, "configuration-collection-row");
        const parts = spec.collection === "map" ? entry : [entry];
        parts.forEach((part, column) => {
          const input = node("input"); input.type = "text"; input.value = part;
          input.maxLength = spec.collection === "map" ? (column ? 2000 : 100) : 1000;
          input.setAttribute("aria-label", title + " " + (index + 1) + (spec.collection === "map" ? column ? " 值" : " 名称" : ""));
          input.addEventListener("input", () => {
            if (operation) return;
            if (spec.collection === "map") values[index][column] = input.value;
            else values[index] = input.value;
            commit();
          }); row.append(input);
        });
        const remove = node("button", "移除", "inline-button"); remove.type = "button";
        remove.setAttribute("aria-label", "移除" + title + " " + (index + 1));
        remove.addEventListener("click", () => { values.splice(index, 1); render(); commit(); add.focus(); });
        row.append(remove); host.append(row);
      });
      add.disabled = values.length >= spec.max;
    };
    const commit = () => {
      // Duplicate header names must be refused rather than silently dropping a row.
      if (spec.collection === "map") {
        host.dataset.duplicate = String(new Set(values.map(([name]) => name)).size !== values.length);
        changed(Object.fromEntries(values));
      } else changed([...values]);
    };
    const add = node("button", spec.collection === "map" ? "添加公开请求头" : "添加参数", "inline-button"); add.type = "button";
    add.addEventListener("click", () => {
      values.push(spec.collection === "map" ? ["", ""] : ""); render(); commit();
      host.lastElementChild?.querySelector("input")?.focus();
    });
    wrapper.append(host, add); parent.append(wrapper); render();
  }

  function field(parent, id, title, spec, value, changed) {
    if (spec.collection) return collection(parent, id, title, spec, value, changed);
    const wrapper = node("div", undefined, "configuration-field");
    const label = node("label", title); label.htmlFor = id;
    const input = node(spec.options ? "select" : spec.type === "textarea" ? "textarea" : "input"); input.id = id;
    if (spec.options) for (const [name, description] of spec.options) input.append(new Option(description, name));
    else if (spec.type !== "textarea") input.type = spec.type || "text";
    for (const attr of ["min", "max", "step", "maxLength", "rows", "required", "pattern"]) if (attr in spec) input[attr] = spec[attr];
    input.value = spec.toolNames ? (value || []).join("\n") : value ?? "";
    input.addEventListener(spec.options ? "change" : "input", () => {
      if (operation) return;
      changed(spec.type === "number" ? Number(input.value) : spec.toolNames ? input.value.split(/\r?\n/).map((name) => name.trim()).filter(Boolean) : input.value);
    });
    wrapper.append(label, input); parent.append(wrapper);
  }

  function renderEditor() {
    $('configuration-name').value = draft.name;
    $('configuration-enabled').checked = draft.enabled;
    const host = $('configuration-values'); host.replaceChildren();
    for (const [name, title, spec] of schemas[kind]) field(host, "cfg-" + kind + "-" + name, title, spec, draft.value[name], (value) => {
      draft.value[name] = value;
      if (kind === "mcp" && name === "transport") {
        if (value === "stdio") { draft.value.endpoint = ""; draft.value.auth_mode = "none"; }
        else { draft.value.command = ""; draft.value.arguments = []; }
        renderEditor();
      }
      edited();
    });
    if (kind === "model") {
      draft.image_policy ||= { protocol: "disabled", per_call_limit: 4, run_budget: 12 };
      for (const [name, title, spec] of imageSchema) field(host, "cfg-image-" + name, title, spec, draft.image_policy[name], (value) => {
        draft.image_policy[name] = value; edited();
      });
    }
    status("configuration-status", draft.archived ? "这条配置已归档，修订历史仍可读取。" : draft.uncertain ?
      "上次保存结果未确认；草稿保留，请先核对列表和修订，再显式重读，不会自动再次提交。" : draft.conflict ?
      "配置在别处已更新。草稿保留，基于修订 " + draft.revision + "；请导出草稿或放弃后重读。" :
      (draft.dirty ? "草稿保留，基于修订 " : draft.id ? "已载入配置修订 " : "新配置模板，尚未保存；修订 ") + draft.revision + "。");
    controls();
  }

  function renderPreferences() {
    const host = $('runtime-values'); host.replaceChildren();
    const options = models.map((model) => [model.id, model.name + (model.enabled ? "" : "（停用）")]);
    if (!models.some((model) => model.id === prefs.value.model_profile_id)) options.push([prefs.value.model_profile_id, "当前模型不可用，请重新选择"]);
    field(host, "runtime-model_profile_id", "当前默认模型", { options }, prefs.value.model_profile_id, (value) => { prefs.value.model_profile_id = value; edited(true); });
    for (const option of $('runtime-model_profile_id').options) option.disabled = models.some((row) => row.id === option.value && !row.enabled);
    for (const [name, title, spec] of settingsSchema) field(host, "runtime-" + name, title, spec, prefs.value[name], (value) => { prefs.value[name] = value; edited(true); });
    status("runtime-status", prefs.uncertain ? "上次运行设置保存结果未确认；草稿保留，请先核对历史并显式重读，不会自动再次提交。" :
      (prefs.dirty ? "运行设置草稿保留，基于修订 " : "运行设置已载入修订 ") + prefs.revision + (prefs.conflict ? "；存在并发冲突，请重新审阅。" : "。"));
    controls();
  }

  function choices() {
    const map = new Map(rows.map((row) => [row.id, row]));
    const prefix = getContext().agentId + "/" + kind + "/";
    for (const [identity, item] of drafts) if (identity.startsWith(prefix) && item.archived) map.set(item.id, item);
    if (selected && draft?.id === selected) map.set(selected, draft);
    $('configuration-select').replaceChildren(new Option("新配置草稿", ""), ...[...map.values()].map((row) =>
      new Option(row.name + " · 修订 " + row.revision + (row.archived ? " · 已归档" : row.enabled ? " · 启用" : " · 停用"), row.id)));
    $('configuration-select').value = selected;
    controls();
  }

  async function failure(error, target, runtime = false) {
    if (!current(target)) return;
    if (error instanceof RequestError && error.status === 401) { onUnauthorized(); return; }
    const messages = { 403: "没有权限读取或修改该配置。", 404: "对象不存在或不属于当前空间，请刷新列表。", 409: "对象状态或修订已变化，请重新载入后核对；没有覆盖他人的修改。", 410: "对象已归档，可读取既有修订历史。", 422: "字段不符合配置合同，请核对地址、凭据引用、参数、工作目录和容量边界；尚未保存。" };
    status(runtime ? "runtime-status" : "configuration-status", messages[error.status] || error.userMessage || "操作没有确认完成。请刷新核对对象及历史后再决定下一步。", "warning");
  }

  async function loadSelected() {
    const target = capture(); const version = ++detailVersion;
    draft = null; loadingDetail = true;
    $('configuration-values').replaceChildren(); $('configuration-name').value = "";
    $('configuration-history').replaceChildren(); $('configuration-diagnosis').textContent = "";
    historyRows = []; historyAfter = 0;
    status("configuration-status", "正在读取配置…"); controls();
    try {
      const remembered = drafts.get(target.key);
      let row;
      try { row = target.selected ? await target.api.configuration(target.selected, timeout()) : await target.api.configurationTemplate(target.kind, timeout()); }
      catch (error) {
        if (!(error instanceof RequestError && error.status === 410 && remembered)) throw error;
        row = { ...remembered, archived: true };
      }
      if (!current(target) || version !== detailVersion) return false;
      if (!row || row.kind !== kind || !row.value || typeof row.value !== "object") throw new ProtocolError("configuration");
      draft = remembered?.dirty || remembered?.uncertain ? remembered : cache(drafts, target.key,
        { ...copy(row), id: row.id || null, revision: row.revision || 0, dirty: false, baseValue: copy(row.value) });
      if (row.archived) draft.archived = true;
      if (draft.dirty && row.id && row.revision !== draft.revision) draft.conflict = true;
      renderEditor(); choices();
      return true;
    } catch (error) { await failure(error, target); return false; }
    finally { if (current(target) && version === detailVersion) { loadingDetail = false; controls(); } }
  }

  async function loadList(more = false) {
    const target = capture(); const version = ++listVersion;
    const after = more ? nextAfter : "";
    loadingList = true; controls();
    try {
      const result = await target.api.configurationsPage(kind, after, timeout());
      if (!current(target) || version !== listVersion) return false;
      if (result.nextAfter && result.nextAfter === after) throw new ProtocolError("configuration_cursor");
      rows = [...new Map([...(more ? rows : []), ...result.items].map((row) => [row.id, row])).values()];
      nextAfter = result.nextAfter; choices();
      return true;
    } catch (error) { await failure(error, target); return false; }
    finally { if (current(target) && version === listVersion) { loadingList = false; controls(); } }
  }

  async function show() {
    const context = getContext();
    if (!context.api || !context.agentId) return;
    epoch += 1; closeConfirmation(); loadingDetail = true; controls();
    const target = capture();
    try {
      const [settings, modelRows] = await Promise.all([context.api.settings(timeout()), context.api.allModels(timeout())]);
      if (!current(target)) return;
      models = modelRows;
      const remembered = preferences.get(context.agentId);
      prefs = remembered?.dirty || remembered?.uncertain ? remembered : cache(preferences, context.agentId,
        { ...copy(settings), dirty: false, baseValue: copy(settings.value) });
      if (prefs.dirty && prefs.revision !== settings.revision) prefs.conflict = true;
      renderPreferences();
      selected = selections.get(context.agentId + "/" + kind) || "";
      await loadList();
      if (current(target)) await loadSelected();
    } catch (error) { await failure(error, target); }
    finally { if (current(target)) { loadingDetail = false; controls(); } }
  }

  function documentOf(item = draft) {
    if (!item) throw new Error("没有可操作的配置。");
    const result = { schema: 1, kind: item.kind || kind, name: item.name, enabled: item.enabled, value: copy(item.value) };
    if (result.kind === "model") result.image_policy = Object.fromEntries(imageSchema.map(([name]) => [name, item.image_policy[name]]));
    return result;
  }

  function download(document, name) {
    const url = URL.createObjectURL(new Blob([JSON.stringify(document, null, 2)], { type: "application/json" }));
    const link = node("a"); link.href = url; link.download = name; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  async function action(work) {
    if (operation || pendingActions.has(actionKey()) || loadingList || loadingDetail || !getContext().api) return;
    const target = capture(); const token = {}; const owner = actionKey();
    operation = token; pendingActions.set(owner, token); controls();
    try { await work(target); }
    catch (error) { await failure(error, target, !$('runtime-pane').hidden); }
    finally {
      if (pendingActions.get(owner) === token) pendingActions.delete(owner);
      if (operation === token) operation = null;
      controls();
      // The trigger is disabled until this action releases ownership. Native
      // dialog focus restoration cannot focus a disabled control on Escape.
      if (returnFocus && current(returnFocus.target)) {
        if (returnFocus.trigger?.isConnected && !returnFocus.trigger.disabled) returnFocus.trigger.focus();
        returnFocus = null;
      }
      if (target.refreshOnReturn && session === target.session && getContext().agentId === target.agentId && !$('configuration-section').hidden) void show();
    }
  }

  async function save(target) {
    if (!draft || draft.archived || draft.conflict || draft.uncertain) return;
    if ($('cfg-model-extra_headers')?.dataset.duplicate === "true") {
      status("configuration-status", "请求头名称不能重复，请逐行核对。", "warning"); return;
    }
    const origin = draft; const item = copy(origin); const document = documentOf(item);
    const { schema, kind: category, ...body } = document;
    let saved = null;
    status("configuration-status", "正在保存配置…");
    try {
      saved = await target.api.saveConfiguration(item.id, item.id ? { ...body, revision: item.revision } : { kind: category, ...body }, timeout());
      if (session !== target.session) return;
      if (!item.id) drafts.delete(target.key);
      cache(drafts, key(saved.id, target.kind, target.agentId), { ...copy(saved), dirty: false, baseValue: copy(saved.value) });
      selections.set(target.agentId + "/" + target.kind, saved.id);
      if (!current(target)) { target.refreshOnReturn = true; return; }
      selected = saved.id;
      const refreshed = await loadList();
      const loaded = await loadSelected();
      if (!current(target)) { target.refreshOnReturn = true; return; }
      status("configuration-status", "配置已保存，修订 " + saved.revision + (loaded && refreshed ? "；已按原对象回读。" : "；回读未完成，请核对列表及修订。"), "success");
      if (kind === "model") void onSettingsSaved?.();
    } catch (error) {
      if (session !== target.session) return;
      if (!saved) {
        if (item.id && error instanceof RequestError && error.status === 409) origin.conflict = true;
        else if (!(error instanceof RequestError) || error.status >= 500) origin.uncertain = true;
      }
      if (!current(target)) { target.refreshOnReturn = true; return; }
      if (saved) { status("configuration-status", "配置已保存，但回读未完成，请刷新核对。", "warning"); return; }
      if (error instanceof RequestError && error.status === 409) {
        if (!item.id) {
          status("configuration-status", "新配置未创建，名称可能已被使用或当前状态不允许创建。草稿仍保留，请修改名称或核对列表后显式保存。", "warning");
          return;
        }
        draft.conflict = true;
        status("configuration-status", "配置在别处已更新。草稿仍保留，基于原修订 " + item.revision + "；导出草稿或放弃后重读，不会覆盖他人的修改。", "warning");
      } else if (!(error instanceof RequestError) || error.status >= 500) {
        draft.uncertain = true;
        status("configuration-status", "保存结果未确认，草稿已保留。请先刷新列表和修订核对；不会自动再次提交。", "warning");
      } else await failure(error, target);
    }
  }

  async function history(runtime = false, more = false) {
    const target = capture();
    const after = more ? runtime ? runtimeHistoryAfter : historyAfter : 0;
    const result = runtime ? await target.api.settingsHistory(after, timeout()) : await target.api.configurationHistory(selected, after, timeout());
    if (!current(target)) return;
    const next = Number(result.next_after || 0);
    if (next && next === after) throw new ProtocolError("configuration_revision_cursor");
    const merged = [...new Map([...(more ? runtime ? runtimeHistoryRows : historyRows : []), ...result.items].map((row) => [row.revision, row])).values()];
    if (runtime) { runtimeHistoryRows = merged; runtimeHistoryAfter = next; }
    else { historyRows = merged; historyAfter = next; }
    const host = $(runtime ? "runtime-history" : "configuration-history"); host.replaceChildren();
    for (const row of merged) {
      const article = node("article"); article.append(node("h4", "修订 " + row.revision + (row.name ? " · " + row.name : "")),
        node("pre", JSON.stringify({ value: row.value, ...(row.image_policy ? { image_policy: row.image_policy } : {}) }, null, 2)));
      host.append(article);
    }
    if (!merged.length) host.append(node("p", "尚无修订记录。", "work-detail"));
    controls();
  }

  async function reload(runtime = false) {
    const target = capture(); const item = runtime ? prefs : draft;
    if ((item?.dirty || item?.uncertain) && !(await ask("放弃未保存草稿", "将重新读取当前对象，未保存的草稿会被放弃。可先取消并导出配置草稿。", $(runtime ? "runtime-reload" : "configuration-reload")))) return;
    if (!current(target)) return;
    if (runtime) { preferences.delete(target.agentId); await show(); }
    else { drafts.delete(target.key); await loadList(); if (current(target)) await loadSelected(); }
  }

  $('configuration-name').addEventListener("input", () => { if (draft && !operation) { draft.name = $('configuration-name').value; edited(); } });
  $('configuration-enabled').addEventListener("change", () => { if (draft && !operation) { draft.enabled = $('configuration-enabled').checked; edited(); } });
  $('configuration-form').addEventListener("submit", (event) => { event.preventDefault(); if ($('configuration-form').reportValidity()) void action(save); });
  $('configuration-preview').addEventListener("click", () => { if (!$('configuration-form').reportValidity()) return; void action(async (target) => {
    const result = await target.api.previewConfiguration(documentOf(), timeout());
    if (current(target)) status("configuration-status", "草稿校验通过；尚未保存、应用或连接。类型：" + kinds[result.kind] +
      (draft.uncertain ? "。上次保存结果仍未确认，请先核对历史并显式重读。" : ""), "success");
  }); });
  $('configuration-kind').addEventListener("change", () => {
    if (operation) return;
    selections.set(getContext().agentId + "/" + kind, selected);
    kind = $('configuration-kind').value; epoch += 1; closeConfirmation();
    draft = null; loadingDetail = true;
    selected = selections.get(getContext().agentId + "/" + kind) || "";
    const target = capture();
    void loadList().then(() => { if (current(target)) return loadSelected(); });
  });
  $('configuration-select').addEventListener("change", () => {
    if (operation) return;
    selected = $('configuration-select').value; epoch += 1; closeConfirmation();
    selections.set(getContext().agentId + "/" + kind, selected); void loadSelected();
  });
  $('configuration-new').addEventListener("click", () => void action(async (target) => {
    const remembered = drafts.get(key(""));
    if (remembered?.dirty && !(await ask("替换新配置草稿", "已有未保存的新配置，替换后无法恢复。", $('configuration-new')))) return;
    if (!current(target)) return;
    drafts.delete(key("")); selected = ""; selections.set(target.agentId + "/" + kind, "");
    await loadSelected(); if (current(target)) $('configuration-name').focus();
  }));
  $('configuration-refresh').addEventListener("click", () => void action(async (target) => { await loadList(); if (current(target)) await loadSelected(); }));
  $('configuration-more').addEventListener("click", () => void action(() => loadList(true)));
  $('configuration-reload').addEventListener("click", () => void action(() => reload()));
  $('runtime-reload').addEventListener("click", () => void action(() => reload(true)));
  $('configuration-probe').addEventListener("click", () => void action(async (target) => {
    try {
      const result = await target.api.probeModel(selected, timeout());
      if (current(target)) $('configuration-diagnosis').textContent = "探测返回：" + (result.content || "没有文本回执");
    } catch (error) {
      if (error instanceof RequestError && error.status === 409 && current(target)) {
        status("configuration-status", "探测被拒绝，请核对配置启用、模型与凭据授权状态。", "warning");
      } else throw error;
    }
  }));
  $('configuration-diagnose').addEventListener("click", () => void action(async (target) => {
    const result = await target.api.configurationDiagnosis(selected, timeout());
    if (current(target)) $('configuration-diagnosis').textContent = "配置" + (result.configuration_enabled ? "已启用" : "未启用") + "；诊断：" + result.state +
      (result.available ? "。此诊断不证明实际模型、凭据或账号有效。" : "。保存配置不代表适配器已连接。") +
      (result.credential_authorization_only ? " 凭据检查仅表示授权状态。" : "");
  }));
  $('configuration-history-button').addEventListener("click", () => void action(() => history()));
  $('configuration-history-more').addEventListener("click", () => void action(() => history(false, true)));
  $('runtime-history-button').addEventListener("click", () => void action(() => history(true)));
  $('runtime-history-more').addEventListener("click", () => void action(() => history(true, true)));
  $('configuration-export').addEventListener("click", () => void action(async (target) => {
    const row = await target.api.configuration(selected, timeout());
    if (current(target)) download(documentOf(row), "configuration-" + row.id + ".json");
  }));
  $('configuration-export-draft').addEventListener("click", () => { if (draft) download(documentOf(), "configuration-draft.json"); });
  $('configuration-import').addEventListener("click", () => void action(async (target) => {
    const file = $('configuration-file').files[0];
    if (!file || file.size > 262144) { status("configuration-status", "请选择不超过 256 KiB 的 UTF-8 JSON 文件。", "warning"); return; }
    let document;
    try { document = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer())); }
    catch { status("configuration-status", "文件不是有效的 UTF-8 JSON；尚未保存。", "warning"); return; }
    const result = await target.api.previewConfiguration(document, timeout());
    if (!current(target)) return;
    const remembered = drafts.get(key("", result.kind));
    if (remembered?.dirty && !(await ask("替换新配置草稿", "导入将替换该类型未保存的新配置，尚未写入服务端。", $('configuration-import')))) return;
    if (!current(target)) return;
    kind = result.kind; selected = ""; $('configuration-kind').value = kind;
    cache(drafts, key(), { ...result, id: null, revision: 0, dirty: true });
    selections.set(target.agentId + "/" + kind, "");
    await loadList(); if (current(target)) await loadSelected();
    if (current(target)) status("configuration-status", "导入校验通过，仅生成草稿；尚未保存、应用或连接。", "success");
    if (current(target)) $('configuration-file').value = "";
  }));
  $('configuration-archive').addEventListener("click", () => void action(async (target) => {
    const item = copy(draft);
    if (!(await ask("归档配置", "将归档「" + item.name + "」，撤销后续使用，保留修订历史。未保存的该对象草稿会被放弃。", $('configuration-archive')))) return;
    if (!current(target) || draft.id !== item.id) return;
    try { await target.api.archiveConfiguration(item.id, item.revision, timeout()); }
    catch (error) {
      if (session === target.session) {
        const origin = drafts.get(target.key);
        if (origin && error instanceof RequestError && error.status === 409) origin.conflict = true;
        else if (origin && (!(error instanceof RequestError) || error.status >= 500)) origin.uncertain = true;
        if (!current(target)) target.refreshOnReturn = true;
      }
      throw error;
    }
    if (session !== target.session) return;
    const archived = cache(drafts, target.key, { ...item, archived: true, dirty: false });
    if (!current(target)) { target.refreshOnReturn = true; return; }
    draft = archived; await loadList();
    if (!current(target)) { target.refreshOnReturn = true; return; }
    renderEditor(); choices();
    status("configuration-status", "配置已归档，后续使用已撤销；可继续查看修订历史。", "success");
  }));
  $('configuration-apply-preset').addEventListener("click", () => void action(async (target) => {
    const result = await target.api.preset(selected, timeout());
    if (!current(target)) return;
    if (result.revision_id !== draft.revision_id) { status("configuration-status", "预设在别处已更新，请重新载入后核对。", "warning"); return; }
    if (prefs.dirty && !(await ask("替换人物设定草稿", "仅替换运行设置中的人物设定草稿，其他字段保留。保存运行设置后才会生效。", $('configuration-apply-preset')))) return;
    if (!current(target)) return;
    if (!prefs.dirty) {
      const fresh = await target.api.settings(timeout());
      if (!current(target)) return;
      prefs = cache(preferences, target.agentId, { ...fresh, dirty: false, baseValue: copy(fresh.value) });
    }
    prefs.value.persona = result.value.content; prefs.dirty = true;
    renderPreferences(); setTab(true);
    status("runtime-status", "预设仅填入人物设定草稿；保存运行设置后才会生效。", "success");
    $('runtime-persona').focus();
  }));
  $('runtime-form').addEventListener("submit", (event) => { event.preventDefault(); if (!$('runtime-form').reportValidity()) return; void action(async (target) => {
    if (!prefs || prefs.conflict || prefs.uncertain) return;
    const origin = prefs; const item = copy(origin);
    const boundary = JSON.stringify(item.value.disabled_tools) !== JSON.stringify(item.baseValue.disabled_tools) ||
      item.value.workspace !== item.baseValue.workspace;
    const modeChanged = item.value.approval_mode !== item.baseValue.approval_mode;
    if ((boundary || modeChanged) &&
      !(await ask("修改运行权限边界", "工具开关或工作目录变化会更新权限修订，并立即核验后续工具执行。" +
        "审批档位变更对新准备的动作生效，不追溯已批准的动作。工作目录：" + (item.value.workspace || "实例默认目录") +
        "；停用工具：" + (item.value.disabled_tools.join("、") || "空列表") +
        (modeChanged ? "；审批档位：" + (approvalModes[item.value.approval_mode] || item.value.approval_mode) : "") +
        "。其他设置用于新运行。", $('runtime-save')))) return;
    if (!current(target)) return;
    let saved = null;
    try {
      saved = await target.api.replaceSettings(item.value, item.revision, timeout());
      if (session !== target.session) return;
      const acknowledged = cache(preferences, target.agentId, { ...copy(saved), dirty: false, baseValue: copy(saved.value) });
      if (!current(target)) { target.refreshOnReturn = true; return; }
      prefs = acknowledged; renderPreferences();
      const readback = await target.api.settings(timeout());
      if (!current(target)) { target.refreshOnReturn = true; return; }
      prefs = cache(preferences, target.agentId, { ...readback, dirty: false, baseValue: copy(readback.value) });
      renderPreferences(); status("runtime-status", "运行设置已保存并回读，当前修订 " + readback.revision + "。", "success");
      void onSettingsSaved?.();
    } catch (error) {
      if (session !== target.session) return;
      if (!saved) {
        if (error instanceof RequestError && error.status === 409) origin.conflict = true;
        else if (!(error instanceof RequestError) || error.status >= 500) origin.uncertain = true;
      }
      if (!current(target)) { target.refreshOnReturn = true; return; }
      if (saved) status("runtime-status", "运行设置已保存，但回读未完成，请重新载入核对。", "warning");
      else if (error instanceof RequestError && error.status === 409) {
        prefs.conflict = true; status("runtime-status", "运行设置在别处已更新。草稿及原修订保留，请重新审阅后修改。", "warning");
      } else if (!(error instanceof RequestError) || error.status >= 500) {
        prefs.uncertain = true; status("runtime-status", "运行设置保存结果未确认，请先重读核对；不会自动再次提交。", "warning");
      } else await failure(error, target, true);
    }
  }); });

  function setTab(runtime) {
    $('runtime-pane').hidden = !runtime; $('configuration-pane').hidden = runtime;
    $('configuration-tab').setAttribute("aria-pressed", String(!runtime));
    $('runtime-tab').setAttribute("aria-pressed", String(runtime));
  }
  $('configuration-tab').addEventListener("click", () => setTab(false));
  $('runtime-tab').addEventListener("click", () => setTab(true));
  $('configuration-confirm-cancel').addEventListener("click", () => closeConfirmation());
  $('configuration-confirm-accept').addEventListener("click", () => closeConfirmation(true));
  $('configuration-confirm-dialog').addEventListener("cancel", () => closeConfirmation());
  $('configuration-confirm-dialog').addEventListener("close", () => { if (confirmation) closeConfirmation(); });
  function prepareFeature(featureId) {
    const categories = { "settings.channels": "channel", "settings.mcp_configuration": "mcp",
      "settings.presets": "preset", "models.template": "model", "models.probe": "model" };
    if (categories[featureId]) { kind = categories[featureId]; $('configuration-kind').value = kind; }
    setTab(featureId === "settings.runtime");
  }
  return { show, reset, prepareFeature, suspend: () => { epoch += 1; closeConfirmation(); }, setTab };
}
