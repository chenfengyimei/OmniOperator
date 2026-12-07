const element = (id) => document.getElementById(id);

export function mountBilibiliRisk({ getContext, showDialog, onUnauthorized }) {
  const account = element("bili-config");
  const resume = element("bili-risk-resume");
  const status = element("bili-risk-status");
  const dialog = element("bili-risk-confirm");
  let read = 0;
  let pause = null;
  let captured = null;

  function target() {
    const { api, agentId } = getContext();
    const id = account.value.trim();
    if (!api || !/^[a-f0-9-]{36}$/i.test(id)) return null;
    const path = "/agents/" + agentId + "/bilibili/risk/" + encodeURIComponent(id);
    return { api, id, path, resumePath: path + "/resume" };
  }

  function current(value, stamp) {
    return stamp === read && value.api === getContext().api && value.id === account.value.trim();
  }

  function reset() {
    read += 1;
    captured = pause = null;
    resume.disabled = true;
    status.textContent = "";
    if (dialog.open) dialog.close();
  }

  function render(result, value, stamp) {
    pause = result.paused ? { ...value, stamp, record: result.pause } : null;
    resume.disabled = !pause;
    const time = result.pause?.paused_at;
    status.textContent = pause ? "已暂停 · 风险码 " + result.pause.code + " · " + time
      : result.pause?.resumed_at ? "已恢复 · " + result.pause.resumed_at : "账户目前没有风险暂停。";
  }

  async function run(value, operation) {
    const stamp = ++read;
    pause = null;
    resume.disabled = true;
    status.textContent = "正在核对风险状态…";
    try {
      await operation(stamp);
    } catch (error) {
      if (!current(value, stamp)) return;
      if (error.status === 401) onUnauthorized();
      else status.textContent = "暂时无法确认风险状态。请刷新核对。";
    }
  }

  async function refresh() {
    const value = target();
    if (!value) {
      reset();
      status.textContent = "请选择已配置的 B 站通道。";
      return;
    }
    await run(value, async (stamp) => {
      const result = await value.api.ownerPanelRequest(value.path);
      if (current(value, stamp)) render(result, value, stamp);
    });
  }

  account.addEventListener("input", reset);
  element("bili-risk-read").addEventListener("click", refresh);
  resume.addEventListener("click", () => {
    if (!pause || !current(pause, pause.stamp)) return;
    captured = pause;
    element("bili-risk-confirm-copy").textContent =
      "通道 " + pause.id + " 的风险暂停记录为 " + pause.record.code + "。确认已人工核对账号，再恢复后续操作。";
    dialog.returnValue = "";
    showDialog(dialog, resume);
  });
  dialog.addEventListener("close", () => {
    const value = captured;
    captured = null;
    if (!value || dialog.returnValue !== "resume" || !current(value, value.stamp)) return;
    void run(value, async (stamp) => {
      const live = await value.api.ownerPanelRequest(value.path);
      if (!current(value, stamp)) return;
      if (!live.paused || live.pause?.paused_at !== value.record.paused_at || live.pause?.code !== value.record.code) {
        render(live, value, stamp);
        status.textContent += " 暂停记录已变化，请重新核对。";
        return;
      }
      await value.api.ownerPanelRequest(value.resumePath, { method: "POST" });
      const result = await value.api.ownerPanelRequest(value.path);
      if (current(value, stamp)) render(result, value, stamp);
    });
  });

  return { reset };
}
