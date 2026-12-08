/* Hooks 生命周期与回执：所有者可在工作台查看订阅、启停、回滚、试运行并读取回执。
 * 所有文本都经 textContent 渲染；写入一律使用观察到的 revision，冲突时保留草稿。 */

export function mountHooks({ api, wrap, getAgent, getGeneration }) {
  const $ = (id) => document.getElementById(id);
  const EVENTS = ["tool.before_dispatch", "action.settled", "run.end"];
  let read = 0;
  let rows = [];
  let handlers = [];
  let selected = "";
  let revision = 0;

  function status(text, tone) {
    const node = $("hooks-status");
    node.textContent = text;
    if (tone) node.dataset.tone = tone;
    else delete node.dataset.tone;
  }

  function reset() {
    read += 1;
    rows = [];
    handlers = [];
    selected = "";
    revision = 0;
    $("hooks-list").replaceChildren();
    $("hooks-receipts").textContent = "";
    $("hooks-detail").textContent = "";
    status("");
    $("hooks-form").reset();
  }

  function clearEditor() {
    selected = "";
    revision = 0;
    $("hooks-form").reset();
    $("hooks-detail").textContent = "";
    status("已清空草稿；从列表选择一个订阅可编辑。");
    for (const row of $("hooks-list").querySelectorAll("button[data-hook]")) row.dataset.selected = "false";
  }

  function fillEditor(row) {
    selected = row.id;
    revision = row.revision;
    $("hooks-name").value = row.name || "";
    $("hooks-event").value = row.event || EVENTS[0];
    if (![...$("hooks-handler").options].some((option) => option.value === row.handler_id)) {
      const option = new Option(row.handler_id || "未知处理器", row.handler_id || "");
      $("hooks-handler").append(option);
    }
    $("hooks-handler").value = row.handler_id || "";
    $("hooks-task").value = row.task_key || "";
    $("hooks-detail").textContent =
      `订阅 ${row.id}\n名称 ${row.name} · 事件 ${row.event} · 角色 ${row.role}\n` +
      `处理器 ${row.handler_id} v${row.handler_revision} · 修订 ${row.revision} · ` +
      (row.enabled ? "已启用" : "已停用") + `\n指纹 ${row.sha256}`;
    status("已载入订阅 " + row.name + " 的当前修订；保存使用该修订。");
  }

  function renderList() {
    const host = $("hooks-list");
    host.replaceChildren();
    if (!rows.length) {
      const empty = document.createElement("p");
      empty.className = "muted";
      empty.textContent = "还没有 Hook 订阅。用上方表单新建一个观察或拦截订阅。";
      host.append(empty);
      return;
    }
    for (const row of rows) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "directory-card";
      button.dataset.hook = row.id;
      button.dataset.selected = String(row.id === selected);
      const title = document.createElement("strong");
      title.textContent = row.name + (row.enabled ? " · 已启用" : " · 已停用");
      const meta = document.createElement("span");
      meta.className = "muted";
      meta.textContent = `${row.event} · ${row.handler_id} · 修订 ${row.revision}`;
      button.append(title, meta);
      button.addEventListener("click", () => fillEditor(row));
      host.append(button);
    }
  }

  async function load() {
    const stamp = ++read;
    const generation = getGeneration();
    status("正在读取 Hook 订阅与处理器…");
    try {
      const [page, handlerPage] = await Promise.all([
        api(`/agents/${getAgent()}/extensions/hooks?limit=20`),
        api(`/agents/${getAgent()}/extensions/hooks/handlers`),
      ]);
      if (stamp !== read || generation !== getGeneration()) return;
      rows = Array.isArray(page.items) ? page.items : [];
      handlers = Array.isArray(handlerPage.items) ? handlerPage.items : [];
      const select = $("hooks-handler");
      select.replaceChildren();
      for (const handler of handlers) {
        const option = new Option(
          `${handler.id} · v${handler.revision} · ${handler.role} · ${(handler.events || []).join("/")}`,
          handler.id,
        );
        select.append(option);
      }
      if (!handlers.length) {
        const option = new Option("没有已注册处理器；先启用一个扩展处理器", "");
        select.append(option);
      }
      renderList();
      status(rows.length ? "已读取 " + rows.length + " 个订阅。" : "目前没有 Hook 订阅。");
    } catch (error) {
      if (stamp === read) status("暂时无法读取 Hook 订阅：" + (error.message || "未知错误"), "danger");
      throw error;
    }
  }

  async function write(operation, success) {
    status("正在提交…");
    try {
      const result = await operation();
      await load();
      if (selected) {
        const current = rows.find((row) => row.id === selected);
        if (current) fillEditor(current);
        else clearEditor();
      }
      status(success(result), "success");
    } catch (error) {
      status("提交未完成：" + (error.message || "请核对当前修订后重试。"), "danger");
      throw error;
    }
  }

  function subscriptionBody(extra = {}) {
    const handler = $("hooks-handler").value;
    if (!handler) throw new Error("请选择一个已注册处理器。");
    return {
      name: $("hooks-name").value.trim(),
      event: $("hooks-event").value,
      handler_id: handler,
      task_key: $("hooks-task").value.trim(),
      scope: {},
      ...extra,
    };
  }

  function currentRow() {
    const row = rows.find((item) => item.id === selected);
    if (!row) throw new Error("请先在列表中选择一个订阅。");
    return row;
  }

  $("hooks-refresh").addEventListener("click", wrap(() => load()));

  $("hooks-form").addEventListener("submit", wrap(async (event) => {
    event.preventDefault();
    const body = subscriptionBody(selected ? { revision } : {});
    if (!body.name) throw new Error("订阅名称必须填写。");
    if (selected) {
      await write(() => api(`/agents/${getAgent()}/extensions/hooks/${selected}`, { method: "PUT", body }),
        (row) => "订阅已更新到修订 " + row.revision + "；列表已回读。");
    } else {
      await write(() => api(`/agents/${getAgent()}/extensions/hooks`, { method: "POST", body }),
        (row) => "订阅已创建，修订 " + row.revision + "；默认停用，确认后显式启用。");
    }
  }));

  $("hooks-clear").addEventListener("click", () => clearEditor());

  $("hooks-toggle").addEventListener("click", wrap(async () => {
    const row = currentRow();
    await write(
      () => api(`/agents/${getAgent()}/extensions/hooks/${row.id}/state`, {
        method: "POST",
        body: { revision: row.revision, enabled: !row.enabled },
      }),
      (saved) => (saved.enabled ? "订阅已启用；后续动作会按事件记录回执。" : "订阅已停用；不再记录回执。"),
    );
  }));

  $("hooks-rollback").addEventListener("click", wrap(async () => {
    const row = currentRow();
    const target = row.revision - 1;
    if (target < 1) throw new Error("当前没有可回滚的较早修订。");
    await write(
      () => api(`/agents/${getAgent()}/extensions/hooks/${row.id}/rollback`, {
        method: "POST",
        body: { revision: row.revision, target_revision: target },
      }),
      (saved) => "已回滚到修订 " + target + "；新修订 " + saved.revision + "。",
    );
  }));

  $("hooks-history").addEventListener("click", wrap(async () => {
    const row = currentRow();
    const page = await api(`/agents/${getAgent()}/extensions/hooks/${row.id}/history?limit=20`);
    const lines = (page.items || []).map(
      (item) => `v${item.revision} · ${item.created_at} · ${item.enabled ? "启用" : "停用"} · ${item.sha256}`,
    );
    $("hooks-receipts").textContent = lines.join("\n") || "没有修订历史。";
    status("已读取 " + lines.length + " 条修订历史。");
  }));

  $("hooks-invocations").addEventListener("click", wrap(async () => {
    const row = currentRow();
    const page = await api(`/agents/${getAgent()}/extensions/hooks/${row.id}/invocations?limit=20`);
    const lines = (page.items || []).map(
      (item) =>
        `${item.created_at} · ${item.event} · ${item.state}${item.error_code ? " · " + item.error_code : ""} · ` +
        `${item.duration_ms}ms · run ${String(item.run_id || "").slice(0, 8)}`,
    );
    $("hooks-receipts").textContent = lines.join("\n") || "还没有回执。";
    status("已读取 " + lines.length + " 条回执。");
  }));

  $("hooks-dry-form").addEventListener("submit", wrap(async (event) => {
    event.preventDefault();
    const row = currentRow();
    let argumentsValue = {};
    const raw = $("hooks-dry-arguments").value.trim();
    if (raw) {
      try {
        argumentsValue = JSON.parse(raw);
      } catch {
        throw new Error("dry-run 参数必须是 JSON 对象。");
      }
    }
    if (argumentsValue === null || typeof argumentsValue !== "object" || Array.isArray(argumentsValue)) {
      throw new Error("dry-run 参数必须是 JSON 对象。");
    }
    const result = await api(`/agents/${getAgent()}/extensions/hooks/${row.id}/dry-run`, {
      method: "POST",
      body: {
        tool: $("hooks-dry-tool").value.trim(),
        writes: $("hooks-dry-writes").checked,
        arguments: argumentsValue,
        task_key: row.task_key || "",
      },
    });
    $("hooks-receipts").textContent = [
      "选中：" + (result.selected ? "是" : "否"),
      "会阻止：" + (result.would_block ? "是" : "否"),
      "允许效果：" + (result.effects_allowed ? "是" : "否"),
      "原因：" + (result.reason || "无"),
      "摘要：" + JSON.stringify(result.summary),
    ].join("\n");
    status(result.selected ? "试运行完成（只读，不产生回执或副作用）。" : "试运行未选中该订阅：" + result.reason);
  }));

  return { load, reset, deactivate: () => { read += 1; } };
}
