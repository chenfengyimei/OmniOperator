import { ask } from "/assets/ui/dialog.js?v=20261103v7";
import { mountAuditHistory, mountOperations } from "/assets/ui/v2/operations.js?v=20261205w16";

const el = (id) => document.getElementById(id);

function jsonDownload(value, filename) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2)], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function mountLogs(context) {
  const { api, wrap, getAgent, getGeneration } = context;
  const operations = mountOperations(context);
  let read = 0;
  let cursor = "";
  let rows = [];
  let liveTimer;
  let job = null;
  let draft = null;
  let writing = false;
  let jobRead = 0;

  function render() {
    const keyword = el("log-keyword").value.trim().toLowerCase();
    const visible = rows.filter((row) => JSON.stringify(row).toLowerCase().includes(keyword));
    el("log-list").textContent = visible.map((row) => JSON.stringify(row)).join("\n");
    el("log-visible-count").textContent = visible.length + " 条已载入记录匹配当前筛选。";
    el("more-logs").disabled = !cursor;
    el("copy-logs").disabled = !visible.length;
    return visible;
  }

  async function query(more = false) {
    const stamp = ++read;
    const generation = getGeneration();
    const filters = new URLSearchParams({ limit: "100" });
    for (const [control, key] of [
      ["level", "level"], ["component", "component"], ["run", "run_id"], ["since", "since"], ["until", "until"],
    ]) {
      const value = el("log-" + control).value.trim();
      if (value) filters.set(key, ["since", "until"].includes(key) ? new Date(value).toISOString() : value);
    }
    if (more && cursor) filters.set("cursor", cursor);
    el("log-status").textContent = "正在读取实例日志…";
    try {
      const result = await api("/system/logs?" + filters);
      if (stamp !== read || generation !== getGeneration()) return;
      cursor = result.next_cursor || "";
      rows = [...(more ? rows : []), ...result.items].slice(-500);
      render();
      el("log-status").textContent = cursor ? "可以继续读取。" : "已读到当前末尾。";
    } catch (error) {
      if (stamp === read && generation === getGeneration()) {
        el("log-status").textContent = "读取失败，保留已载入记录。";
        throw error;
      }
    }
  }

  function stopLive() {
    clearInterval(liveTimer);
    liveTimer = null;
    el("live-logs").checked = false;
  }

  const reportRequestError = wrap((event) => query(event?.currentTarget?.id === "more-logs"));
  el("log-filter").addEventListener("submit", reportRequestError);
  el("more-logs").addEventListener("click", reportRequestError);
  el("log-keyword").addEventListener("input", render);
  el("copy-logs").addEventListener("click", wrap(() => navigator.clipboard.writeText(JSON.stringify(render(), null, 2))));
  el("clear-logs").addEventListener("click", wrap(() => {
    el("log-filter").reset();
    return query();
  }));
  el("live-logs").addEventListener("change", () => {
    clearInterval(liveTimer);
    liveTimer = el("live-logs").checked ? setInterval(() => {
      if (!document.hidden) void query().catch(() => {});
    }, 5000) : null;
  });

  function maintenanceFields() {
    const rebuild = el("maintenance-kind").value === "document_index_rebuild";
    el("maintenance-index-fields").hidden = !rebuild;
    el("maintenance-erasure-fields").hidden = rebuild;
    el("maintenance-doc").disabled = el("maintenance-revision").disabled = !rebuild;
    el("maintenance-erasure").disabled = rebuild;
  }

  async function readJob(identity) {
    const generation = getGeneration();
    const stamp = ++jobRead;
    const row = await api("/agents/" + getAgent() + "/maintenance/" + encodeURIComponent(identity));
    if (stamp !== jobRead || generation !== getGeneration()) return;
    job = row;
    el("maintenance-receipt").textContent = JSON.stringify(row, null, 2);
    el("maintenance-read-receipt").disabled = false;
  }

  el("maintenance-kind").addEventListener("change", maintenanceFields);
  el("maintenance-read-receipt").addEventListener("click", wrap(() => job ? readJob(job.id) : undefined));
  el("maintenance-form").addEventListener("submit", wrap(async () => {
    if (writing) return;
    const kind = el("maintenance-kind").value;
    const rebuild = kind === "document_index_rebuild";
    const input = rebuild ? {
      kind, document_id: el("maintenance-doc").value.trim(), revision: el("maintenance-revision").valueAsNumber,
    } : { kind, erasure_job_id: el("maintenance-erasure").value.trim() };
    const title = rebuild ? "提交全文索引重建？" : "续跑已确认的资料擦除？";
    const generation = getGeneration();
    const target = input.document_id || input.erasure_job_id;
    if (!await ask({ title, message: "目标 " + target, confirmLabel: "登记维护任务" })) return;
    if (generation !== getGeneration() || writing) return;
    writing = true;
    el("maintenance-submit").disabled = true;
    const fingerprint = JSON.stringify(input);
    if (draft?.fingerprint !== fingerprint) draft = { fingerprint, key: crypto.randomUUID() };
    try {
      const submitted = await api("/agents/" + getAgent() + "/maintenance", {
        method: "POST", body: { ...input, key: draft.key },
      });
      if (generation !== getGeneration()) return;
      await Promise.all([readJob(submitted.id), operations.load()]);
    } finally {
      writing = false;
      el("maintenance-submit").disabled = false;
    }
  }));
  maintenanceFields();

  function reset() {
    read += 1;
    jobRead += 1;
    stopLive();
    operations.reset();
    rows = [];
    cursor = "";
    job = draft = null;
    el("log-filter").reset();
    el("maintenance-form").reset();
    maintenanceFields();
    el("log-status").textContent = el("maintenance-receipt").textContent = "";
    el("maintenance-read-receipt").disabled = true;
    render();
  }

  return { load: () => Promise.all([query(), operations.load()]), reset, deactivate: stopLive };
}

export function mountAudit(context) {
  const { api, wrap, getAgent, getGeneration } = context;
  let rows = [];
  let pin = null;
  let pinRead = 0;
  const auditPath = () => el("audit-scope").value === "instance" ? "/system/audit" : "/agents/" + getAgent() + "/audit";

  function filter(row) {
    const value = row.data?.result ?? row.data?.outcome ?? row.data?.status ?? row.data?.state;
    const outcome = /^(succeeded|accepted|ok|allowed|applied|success)$/.test(value) ? "ok" :
      /^(failed|denied|rejected|error)$/.test(value) ? "error" : "unknown";
    const selection = el("audit-filter-result").value;
    return (!selection || outcome === selection) &&
      JSON.stringify(row).toLowerCase().includes(el("audit-search").value.trim().toLowerCase());
  }

  function render(items = rows) {
    rows = items;
    const filtered = rows.filter(filter);
    const select = el("audit-events");
    const previous = select.value;
    select.replaceChildren(...filtered.map((row) => new Option(
      [row.created_at, row.kind, row.operation_id].filter(Boolean).join(" · "), row.id,
    )));
    if (filtered.some((row) => row.id === previous)) select.value = previous;
    const value = filtered.find((row) => row.id === select.value);
    el("audit-detail").textContent = value ? JSON.stringify(value, null, 2) : "";
    el("audit-export").disabled = !filtered.length;
  }

  const audit = mountAuditHistory({
    ...context, path: auditPath, listId: "audit-list", statusId: "audit-status",
    refreshId: "refresh-audit", moreId: "more-audit", empty: "暂无审计记录。",
    renderNode: (items) => render(items),
  });
  function load() {
    render([]);
    return audit.load();
  }

  el("audit-scope").addEventListener("change", wrap(load));
  el("refresh-audit").addEventListener("click", () => render([]), { capture: true });
  for (const id of ["audit-filter-result", "audit-events"]) el(id).addEventListener("change", () => render());
  el("audit-search").addEventListener("input", () => render());
  el("audit-export").addEventListener("click", () => jsonDownload(rows.filter(filter), "omni-audit.json"));

  function showPin(row) {
    pin = row;
    el("retention-status").textContent = row ? row.body_pruned_at ? "执行正文已裁剪。" :
      row.retention_pinned ? "已固定保留。" : "当前未固定保留。" : "";
    el("pin-run").disabled = !row || Boolean(row.body_pruned_at);
    el("pin-run").textContent = row?.retention_pinned ? "取消固定本次运行" : "固定本次运行";
  }

  el("retention-run").addEventListener("input", () => { pinRead += 1; showPin(null); });
  el("retention-run-form").addEventListener("submit", wrap(async () => {
    const id = el("retention-run").value.trim();
    const stamp = ++pinRead;
    const generation = getGeneration();
    const row = await api("/agents/" + getAgent() + "/runs/" + encodeURIComponent(id) + "/retention");
    if (stamp === pinRead && generation === getGeneration()) showPin(row);
  }));
  el("pin-run").addEventListener("click", wrap(async () => {
    const row = pin;
    const id = el("retention-run").value.trim();
    const generation = getGeneration();
    if (!row || !await ask({
      title: el("pin-run").textContent + "？", message: "运行 " + id, confirmLabel: "提交保留决定",
    })) return;
    if (row !== pin || generation !== getGeneration()) return;
    el("pin-run").disabled = true;
    try {
      const updated = await api("/agents/" + getAgent() + "/runs/" + encodeURIComponent(id) + "/retention-pin", {
        method: "PUT", body: { pinned: !row.retention_pinned, revision: row.retention_revision },
      });
      if (row === pin && generation === getGeneration()) showPin(updated);
    } finally {
      if (row === pin && generation === getGeneration()) el("pin-run").disabled = false;
    }
  }));

  function reset() {
    pinRead += 1;
    audit.reset();
    render([]);
    el("audit-scope").value = "agent";
    el("audit-search").value = "";
    el("audit-filter-result").value = "";
    el("retention-run-form").reset();
    showPin(null);
  }
  return { load, reset };
}
