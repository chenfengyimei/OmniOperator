import { RequestError } from "./api.js?v=20261208dev09";

const element = (id) => document.getElementById(id);

function terminalAsset(file) {
  return new Promise((resolve, reject) => {
    const url = "/assets/vendor/" + file + "?v=20261121v173";
    const style = file.endsWith(".css");
    const asset = document.createElement(style ? "link" : "script");
    if (style) {
      asset.rel = "stylesheet";
      asset.href = url;
    } else asset.src = url;
    asset.addEventListener("load", resolve, { once: true });
    asset.addEventListener("error", () => {
      asset.remove();
      reject(new Error("终端资源加载失败，请重新打开终端面板。"));
    }, { once: true });
    document.head.append(asset);
  });
}

async function terminalPanel() {
  const module = await import("/assets/ui/v2/terminals.js?v=20261205w17r4");
  if (!document.querySelector('link[href*="/vendor/xterm.min.css"]')) await terminalAsset("xterm.min.css");
  if (!window.Terminal) await terminalAsset("xterm.js");
  if (!window.FitAddon) await terminalAsset("xterm-addon-fit.js");
  return module.mountTerminals;
}

const definitions = {
  qq: () => import("/assets/ui/v2/qq.js?v=20261205w13b").then((module) => module.mountQQ),
  bilibili: () => import("/assets/ui/v2/bilibili.js?v=20261205w13b").then((module) => module.mountBilibili),
  android: () => import("/assets/ui/v2/android.js?v=20261205w14a").then((module) => module.mountAndroid),
  desktop: () => import("/assets/ui/v2/desktop.js?v=20261205w17r3").then((module) => module.mountDesktop),
  terminals: terminalPanel,
  capabilities: () => import("/assets/ui/v2/capabilities.js?v=20261128merge1").then((module) => module.mountCapabilities),
  tokens: () => import("/assets/ui/v2/tokens.js?v=20261205w16").then((module) => module.mountTokens),
  hooks: () => import("/assets/ui/v2/hooks.js?v=20261208hooks1").then((module) => module.mountHooks),
  logs: () => import("./administration-pages.js?v=1").then((module) => module.mountLogs),
  audit: () => import("./administration-pages.js?v=1").then((module) => module.mountAudit),
};

export function mountOwnerPanels({ getContext, onUnauthorized, openQqDelivery, openPublicationDelivery, onRotated }) {
  const installed = new Map();
  const panels = new Map();
  const openings = new Map();
  let generation = 0;

  function showMessage(name, message) {
    element(name + "-panel-status").textContent = message;
  }

  async function act(name, operation) {
    const stamp = generation;
    const api = getContext().api;
    try {
      return await operation();
    } catch (error) {
      if (stamp !== generation || api !== getContext().api) return;
      if (error instanceof RequestError && error.status === 401) onUnauthorized();
      else if (error.name !== "AbortError") showMessage(name, error.message || "暂时无法确认结果。");
    }
  }

  function context(name) {
    return {
      async api(path, options) {
        const { api } = getContext();
        if (!api) throw new Error("请先连接实例。");
        return api.ownerPanelRequest(path, options);
      },
      getAgent: () => getContext().agentId || "",
      getSession: () => getContext().sessionId || "",
      getGeneration: () => generation,
      wrap(operation) {
        return (event) => {
          event.preventDefault();
          showMessage(name, "");
          void act(name, () => operation(event));
        };
      },
    };
  }

  async function install(name) {
    let pending = installed.get(name);
    if (pending) return pending;
    pending = definitions[name]().then((mount) => {
      const options = {
        qq: { openDelivery: openQqDelivery },
        bilibili: { openDelivery: openPublicationDelivery, workweb: true },
        android: { workweb: true },
        terminals: { workweb: true },
        tokens: { onRotated, visible: () => getContext().page === "tokens" },
      }[name];
      const instance = mount({ ...context(name), ...options });
      panels.set(name, instance);
      return instance;
    }).catch((error) => {
      installed.delete(name);
      throw error;
    });
    installed.set(name, pending);
    return pending;
  }

  function show(name) {
    const stamp = generation;
    showMessage(name, "正在读取…");
    void act(name, async () => {
      const panel = await install(name);
      if (stamp !== generation || getContext().page !== name) return;
      const prepare = openings.get(name);
      openings.delete(name);
      if (prepare) prepare(panel);
      await panel.load();
      if (stamp === generation) showMessage(name, "");
    });
  }

  function reset() {
    generation += 1;
    openings.clear();
    for (const [name, panel] of panels) {
      showMessage(name, "");
      panel.reset({ clearDrafts: true });
    }
  }

  return {
    names: Object.keys(definitions),
    has: (name) => Object.hasOwn(definitions, name),
    prepare: (name, open) => openings.set(name, open),
    leave: (name) => panels.get(name)?.deactivate?.(),
    show,
    reset,
  };
}
