import { demoWork, demoWorkspace } from "./demo.js?v=5";
import { featureById, groupedFeatures, reachLabel, searchFeatures } from "./feature-directory.js?v=40";
import { hideBoard, isBoardPage, showBoard } from "./work-board.js?v=4";

/**
 * W20.2：已有公开会话预填入口的工具名 → 目录功能 ID。
 * 只登记已有业务字段的六个 W11.2 入口；其余工具只读展示或在各自面板授权。
 */
export const TOOL_PREFILL = {
  files_read: "file_tools.read",
  files_write: "file_tools.write",
  files_search: "file_tools.search",
  browser_navigate: "browser.navigate",
  browser_click: "browser.act",
  browser_fill: "browser.act",
  browser_read: "browser.act",
  browser_dialog: "browser.act",
  visual_subagent: "vision.subagent",
};

export const workTitles = {
  activity: "工作进展",
  workers: "Worker 协作",
  tasks: "任务",
  approvals: "审批",
  files: "工具与文件",
  media: "媒体",
  deliveries: "投递",
  qq: "QQ 通道",
  bilibili: "B 站",
  android: "安卓设备",
  desktop: "桌面能力",
  terminals: "所有者终端",
  capabilities: "能力报告",
  tokens: "所有者会话",
  logs: "指标与诊断",
  audit: "审计",
  offline: "离线操作",
  context: "会话上下文",
  directory: "全部功能",
  configurations: "配置与运行设置",
  tickets: "Ticket 历史",
  reviews: "动作核查",
  hooks: "Hooks 生命周期与回执",
};

export const runLabels = {
  queued: "正在等待开始",
  running: "正在处理",
  waiting_approval: "等待确认",
  cancelling: "正在停止",
  succeeded: "已完成",
  failed: "暂未完成",
  cancelled: "已停止",
  interrupted: "处理已中断",
};

const labels = {
  ...runLabels,
  pending: "待处理",
  in_progress: "正在处理",
  completed: "已完成",
  waiting_peer: "等待协作结果",
  ready: "可用",
  available: "可用",
  attention: "需要留意",
  unavailable: "暂不可用",
};

const descriptions = {
  activity: "当前会话中的工作记录。",
  workers: "查看协作分工和处理状态。",
  tasks: "当前会话中 Agent 已建立的事项。",
  approvals: "当前 Agent 中需要你决定的请求。",
  files: "当前会话的产物和实例提供的能力。",
  context: "当前会话的窗口估算、保留历史、回合快照、供应商缓存与持久摘要（只读，数字来自已落库事实）。",
  directory: "按任务分组浏览 V2 的全部功能。搜索只是快捷方式。",
  hooks: "查看、编辑、启停、回滚与试运行 Hook 订阅，并读取修订历史与最近回执。",
};

const emptyLabels = {
  activity: "这段会话还没有工作记录。",
  workers: "这段会话还没有协作分工。",
  tasks: "这段会话还没有任务。",
  approvals: "当前没有等待你决定的请求。",
  files: "这段会话还没有可查看的产物。",
  context: "先发一条消息建立会话，这里就会显示上下文概览。",
};

const toolNames = {
  calendar_add: "添加日历安排", calendar_list: "查看日程",
  files_list: "列出文件", files_read: "读取文件", files_write: "写入文件",
  email_search: "搜索邮件", email_send: "发送邮件", qq_send: "发送消息",
  memory_remember: "保存记忆", memory_forget: "遗忘记忆", memory_search: "查找记忆",
};
const workerTimeFormat = new Intl.DateTimeFormat("zh-CN", { hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
const element = (id) => document.getElementById(id);
let exampleResolved = false;

const detailTabs = [
  ["conversation", "对话"],
  ["events", "执行记录"],
  ["tools", "能力"],
];

const eventLabels = {
  "delegation.created": "委派已创建",
  "action.completed": "动作已完成",
  "action.denied": "工具被拒绝",
  "action.executing": "正在执行工具",
  "action.prepared": "准备执行工具",
  "run.cancelled": "已停止",
  "run.failed": "未完成",
  "run.interrupted": "已中断",
  "run.queued": "已受理",
  "run.running": "开始处理",
  "run.succeeded": "已完成",
  "run.waiting_approval": "等待你的决定",
  "model.completed": "模型回复完成",
  "model.started": "正在调用模型",
  "routing.selected": "已选择工作方式",
  started: "开始处理",
  running: "正在处理",
  completed: "已完成",
  succeeded: "已完成",
  failed: "未完成",
  waiting_peer: "等待协作结果",
  cancelled: "已停止",
  interrupted: "已中断",
  tool_call: "调用工具",
};

const detailState = {
  controller: undefined,
  revision: 0,
  tab: "conversation",
  trigger: undefined,
  worker: undefined,
  detail: undefined,
};

export function approvalLabel(request) {
  return Object.hasOwn(toolNames, request.tool) ? toolNames[request.tool] : request.tool || "需要确认的操作";
}

export function readApprovals(current, api) {
  if (api) return api.approvals(current.controller.signal);
  return current.id === demoWorkspace.mainId && !exampleResolved ? demoWork.approvals : [];
}

function node(tag, content, className) {
  const item = document.createElement(tag);
  item.textContent = content;
  if (className) item.className = className;
  return item;
}

function button(label, handler, className = "work-action") {
  const control = node("button", label, className);
  control.type = "button";
  control.addEventListener("click", handler);
  return control;
}

function stateLabel(value) {
  return Object.hasOwn(labels, value) ? labels[value] : "状态待确认";
}

function record(row) {
  const item = node("li", "");
  const status = node("span", stateLabel(row.state), "state-pill");
  if (Object.hasOwn(labels, row.state)) status.dataset.state = row.state;
  item.append(node("strong", row.label), status);
  if (row.detail) item.append(node("p", row.detail, "work-detail"));
  return item;
}

function activityRecord(row, current, api, active) {
  const input = row.inputId ? current.rows.find((message) => message.id === row.inputId)?.text.trim() : "";
  const label = row.label || (input && input.split("\n", 1)[0].slice(0, 96)) || "会话中的工作";
  const item = record({ ...row, label });
  item.boardLabel = label;
  item.boardInput = input;
  if (!api || !row.id) return item;
  const details = node("details", "", "activity-events");
  const body = node("div", "", "activity-events-body");
  details.append(node("summary", "查看执行记录"), body);
  let loaded = false;
  details.addEventListener("toggle", () => {
    if (!details.open || loaded) return;
    loaded = true;
    body.replaceChildren(node("p", "正在读取执行记录…", "work-detail"));
    api.events(row.id, AbortSignal.timeout(10000)).then((events) => {
      if (!active()) return;
      if (!events.length) {
        body.replaceChildren(node("p", "这次运行没有执行记录。", "work-detail"));
        return;
      }
      const list = node("ul", "", "activity-list");
      for (const event of events) {
        const entry = node("li", "");
        entry.append(node("strong", Object.hasOwn(eventLabels, event.kind) ? eventLabels[event.kind] : "执行更新"));
        const parsed = Date.parse(event.at);
        if (Number.isFinite(parsed)) entry.append(node("time", workerTimeFormat.format(parsed), "activity-time"));
        list.append(entry);
      }
      body.replaceChildren(list);
    }).catch(() => {
      if (active()) body.replaceChildren(node("p", "暂时无法读取执行记录。", "work-detail"));
    });
  });
  const snapshot = runSnapshot(row.id, current, api, active);
  item.append(details, snapshot);
  item.boardExpand = [details, snapshot];
  return item;
}

function runSnapshot(runId, current, api, active) {
  const details = node("details", "", "activity-events");
  const body = node("div", "", "activity-events-body");
  details.append(node("summary", "查看配置与技能快照"), body);
  let request;
  details.addEventListener("toggle", async () => {
    request?.abort();
    if (!details.open) return;
    const controller = new AbortController();
    request = controller;
    body.replaceChildren(node("p", "正在读取本次运行的快照…", "work-detail"));
    const signal = AbortSignal.any([controller.signal, current.controller.signal, AbortSignal.timeout(10000)]);
    const [configuration, skills, routing, runDetail] = await Promise.allSettled([
      api.runConfiguration(runId, signal), api.runSkills(runId, signal), api.routingReport(runId, signal),
      api.runRecord(runId, signal),
    ]);
    if (!active() || !details.open || request !== controller || controller.signal.aborted) return;

    const config = configuration.value;
    let summary = "暂时无法读取配置快照。";
    if (config) {
      const model = config.model || (config.execution_kind === "owner" ? "所有者操作" : "模型未登记");
      const fields = [model];
      if (config.model_revision_id) fields.push("模型修订 " + config.model_revision_id);
      if (Number.isInteger(config.context_tokens)) fields.push("上下文上限 " + config.context_tokens + " tokens");
      if (Number.isInteger(config.output_tokens)) fields.push("输出上限 " + config.output_tokens + " tokens");
      summary = fields.join(" · ");
    }
    body.replaceChildren(node("strong", "运行配置"), node("p", summary, "work-detail"));
    body.append(node("strong", "本轮技能"));
    const report = skills.value;
    if (report?.captured && Array.isArray(report.items) && report.items.length) {
      const list = node("ul", "", "activity-list");
      for (const skill of report.items) {
        const line = [skill.name || "未命名技能", skill.active ? "本轮已用" : "本轮未用",
          skill.available ? "授权有效" : "当前不可用"];
        if (skill.revision_id) line.push("修订 " + skill.revision_id);
        list.append(node("li", line.join(" · ")));
      }
      body.append(list);
    } else {
      const message = !report ? "暂时无法读取技能快照。" : report.captured ? "本轮快照没有技能条目。" : "本轮未登记技能快照。";
      body.append(node("p", message, "work-detail"));
    }
    // W20.1：本次运行实际提供给模型调用的工具清单（来自路由报告，只读）。读取失败不影响上面的配置与技能。
    body.append(node("strong", "本轮工具"));
    const route = routing.value;
    if (routing.status !== "fulfilled" || !route) {
      body.append(node("p", "暂时无法读取工具快照。", "work-detail"));
    } else {
      const calls = Array.isArray(route.calls) ? route.calls : [];
      if (!calls.length) {
        body.append(node("p", route.route && route.route.recorded === false ?
          "这次运行没有登记工具快照（较早的运行或所有者操作）。" : "这次运行没有可读的工具记录。", "work-detail"));
      } else {
        const list = node("ul", "", "activity-list tools-list");
        const unmapped = new Set();
        calls.forEach((call, index) => {
          const names = (Array.isArray(call?.tools) ? call.tools : [])
            .map((tool) => String(tool?.name || "")).filter(Boolean);
          const sequence = Number.isInteger(call?.ordinal) ? call.ordinal : index + 1;
          const item = node("li", "第 " + sequence + " 次调用");
          if (!names.length) {
            item.append(" · 没有工具记录");
            list.append(item);
            return;
          }
          item.append(" · 工具 " + names.length + " 个：");
          names.forEach((name, nameIndex) => {
            if (nameIndex) item.append("、");
            const featureId = TOOL_PREFILL[name];
            if (!featureId) {
              unmapped.add(name);
              item.append(name);
              return;
            }
            const control = node("button", name, "text-button");
            control.type = "button";
            control.title = "打开「全部功能」中该工具的会话预填表单";
            control.addEventListener("click", () => {
              document.dispatchEvent(new CustomEvent("workweb:compose-tool", {
                detail: { featureId, tool: name },
              }));
            });
            item.append(control);
          });
          list.append(item);
        });
        body.append(list);
        const hints = [];
        if ([...unmapped].some((name) => name.startsWith("mcp__"))) {
          hints.push("MCP 工具在「MCP 服务器」面板逐项授权后随回合提供。");
        }
        if ([...unmapped].some((name) => name.startsWith("ext__"))) {
          hints.push("扩展工具在「可信插件」面板逐项授权后随回合提供。");
        }
        if ([...unmapped].some((name) => !name.startsWith("mcp__") && !name.startsWith("ext__"))) {
          hints.push("没有公开会话参数合同的工具这里只展示名称。");
        }
        if (hints.length) body.append(node("p", hints.join(" "), "work-detail"));
        if (route.has_more) {
          body.append(node("p", "报告只列出前 64 次调用；更早的调用未在这里展示。", "work-detail"));
        }
        if (Number.isInteger(route.unrecorded_turn_calls) && route.unrecorded_turn_calls > 0) {
          body.append(node("p", "另有 " + route.unrecorded_turn_calls + " 次回合调用未被报告登记。", "work-detail"));
        }
      }
    }
    // DEV-01：工程交付摘要（服务端动作回执派生）。普通对话运行没有 engineering 回执时整块省略。
    const run = runDetail.status === "fulfilled" ? runDetail.value : null;
    const delivery = run && typeof run === "object" ? run.delivery : null;
    if (delivery && typeof delivery === "object") {
      const stateLabels = { verified: "已验证", partial: "部分验证", needs_review: "待核查" };
      const reasons = {
        check_failed: "复跑仍未通过", check_unbound: "命令未绑定文件版本",
        check_scope_miss: "复跑未覆盖改动文件", check_not_accepted: "复跑与交付版本不对应",
        file_changed_after_check: "检查后文件又被改写",
      };
      const kinds = {
        file_readback: "文件读回", command_exit_and_file_version: "检查命令与文件版本", command_exit: "仅命令退出码",
      };
      const counts = delivery.counts && typeof delivery.counts === "object" ? delivery.counts : {};
      body.append(node("strong", "工程交付"));
      body.append(node("p",
        (stateLabels[delivery.state] || "状态待确认") +
        " · 文件 " + (counts.verified_files ?? 0) + "/" + (counts.files ?? 0) + " 已验证" +
        " · 检查 " + (counts.accepted_checks ?? 0) + "/" + (counts.checks ?? 0) + " 已采信", "work-detail"));
      if (delivery.target && delivery.target.text) {
        body.append(node("p", "目标：" + delivery.target.text, "work-detail"));
      }
      if (delivery.baseline) {
        body.append(node("p", "仓库基线：" + String(delivery.baseline).slice(0, 12), "work-detail"));
      }
      const patches = Array.isArray(delivery.patches) ? delivery.patches : [];
      if (patches.length) {
        body.append(node("strong", "补丁"));
        const list = node("ul", "", "activity-list");
        for (const patch of patches) {
          const names = (Array.isArray(patch.files) ? patch.files : []).map((name) => String(name));
          list.append(node("li",
            (patch.kind === "apply" ? "已应用" : "差异") + " · " +
            (names.length ? names.slice(0, 6).join("、") : "没有登记文件") + " · " +
            (patch.baseline ? "基线 " + String(patch.baseline).slice(0, 12) : "基线未知")));
        }
        body.append(list);
      }
      const files = Array.isArray(delivery.files) ? delivery.files : [];
      if (files.length) {
        body.append(node("strong", "变更文件"));
        const list = node("ul", "", "activity-list");
        for (const file of files) {
          const verified = file && file.verified_by && typeof file.verified_by === "object" ? file.verified_by : null;
          list.append(node("li",
            String(file.path || "未知路径") + " · 版本 " + String(file.version || "未知").slice(0, 12) + " · " +
            (verified ? "已核验：" + (kinds[verified.kind] || "结构化回执") : "未核验")));
        }
        body.append(list);
      }
      const checks = Array.isArray(delivery.checks) ? delivery.checks : [];
      if (checks.length) {
        body.append(node("strong", "检查"));
        const list = node("ul", "", "activity-list");
        for (const check of checks) {
          const attempts = (Array.isArray(check.attempts) ? check.attempts : []).map((attempt) =>
            attempt && attempt.passed
              ? "通过（退出码 " + attempt.exit_code + "）"
              : "失败（退出码 " + (attempt && attempt.exit_code != null ? attempt.exit_code : "未知") + "）").join(" → ");
          const verdict = check.accepted
            ? check.scope === "command_exit" ? "命令成功（未绑定文件版本）" : "已采信"
            : "未采信" + (reasons[check.reason] ? "：" + reasons[check.reason] : "");
          list.append(node("li", String(check.command || "（命令未登记）") + " · " + (attempts || "无尝试") + " · " + verdict));
        }
        body.append(list);
      }
      const pending = Array.isArray(delivery.pending) ? delivery.pending : [];
      if (pending.length) {
        body.append(node("strong", "仍缺证据"));
        const list = node("ul", "", "activity-list");
        for (const item of pending) {
          const where = item && item.path ? " · " + item.path : item && item.command ? " · " + item.command : "";
          list.append(node("li", String((item && (item.detail || item.code)) || "未登记原因") + where));
        }
        body.append(list);
      }
    }
  });
  return details;
}

const profileLabels = {
  research: "资料",
  coding: "实现",
  verification: "核验",
  documentation: "文档",
};

async function renderDevQueue(page, more, api, current, active) {
  if (page !== "activity" || !api || !current?.id) return;
  try {
    const queue = await api.devQueue(current.controller.signal);
    if (!active()) return;
    const metrics = queue.metrics || {};
    const rate = typeof metrics.delivery_rate === "number"
      ? " · 交付率 " + Math.round(metrics.delivery_rate * 100) + "%" : "";
    more.append(node("p",
      "开发队列：交付 " + (metrics.delivered || 0) + " · 等待 " + (queue.waiting_count || 0) +
      " · 运行 " + (queue.active_count || 0) + (queue.accepting ? "" : " · 已暂停接收") +
      " · 计划内审批 " + (metrics.planned_approvals || 0) + rate, "work-detail"));
    if (queue.next_ready?.title) {
      more.append(node("p", "下一项可开始：" + queue.next_ready.title, "work-detail"));
    }
    const actions = Array.isArray(queue.owner_actions) ? queue.owner_actions : [];
    if (actions.length) {
      more.append(node("strong", "需要你决定或等待"));
      const list = node("ul", "", "activity-list");
      const labels = { approve: "待审批", review: "待核查", wait_remote: "等待远端" };
      for (const item of actions.slice(0, 6)) {
        const label = labels[item.action] || item.action || "待处理";
        list.append(node("li", label + " · 运行 " + String(item.run_id || "").slice(0, 8) +
          (item.detail ? " · " + item.detail : "")));
      }
      more.append(list);
    }
    if (metrics.unexpected_takeovers) {
      const reasons = (metrics.unexpected_reasons || [])
        .map((row) => row.reason_code || row.error_code).filter(Boolean).join("、");
      more.append(node("p",
        "意外接管 " + metrics.unexpected_takeovers + " 项" + (reasons ? "：" + reasons : ""), "work-detail"));
    }
  } catch {
    if (active()) more.append(node("p", "开发队列暂时读取失败。", "work-detail"));
  }
}

function workerLabel(worker) {
  const raw = typeof worker.profile === "string" && worker.profile ? worker.profile : worker.label;
  return Object.hasOwn(profileLabels, raw) ? profileLabels[raw] : raw || "协作角色";
}

function workerRecord(row, open) {
  const item = node("li", "");
  const status = node("span", stateLabel(row.state), "state-pill");
  if (Object.hasOwn(labels, row.state)) status.dataset.state = row.state;
  item.append(node("strong", workerLabel(row)), status);
  if (row.detail) item.append(node("p", row.detail, "work-detail"));
  const actions = node("div", "", "work-actions");
  const control = button("查看详情", () => open(control));
  control.dataset.workerDetail = row.id || "";
  actions.append(control);
  item.append(actions);
  return item;
}

function detailTime(value) {
  if (typeof value !== "string" || !value) return "";
  if (/^\d{2}:\d{2}$/.test(value)) return value;
  const at = Date.parse(value);
  return Number.isFinite(at) ? workerTimeFormat.format(at) : "";
}

function detailNote(content) {
  return node("p", content, "work-detail");
}

function workerMeta(worker) {
  const parts = [];
  if (worker.kind !== "delegation") {
    const key = worker.id || worker.detail;
    if (key) parts.push("任务键 " + key);
  }
  if (worker.profile) {
    parts.push("角色 " + (Object.hasOwn(profileLabels, worker.profile) ? profileLabels[worker.profile] : worker.profile) +
      (Number.isInteger(worker.profileVersion) ? " v" + worker.profileVersion : ""));
  }
  if (Number.isInteger(worker.goalVersion)) parts.push("目标 v" + worker.goalVersion);
  if (Number.isInteger(worker.reusedFromVersion)) parts.push("复用 v" + worker.reusedFromVersion);
  if (worker.errorCode) parts.push("错误码 " + worker.errorCode);
  if (worker.unknownEffect === true) parts.push("执行结果未知");
  if (worker.unknownModelCalls === true) parts.push("模型调用情况未知");
  else if (Number.isInteger(worker.unknownModelCalls) && worker.unknownModelCalls > 0) {
    parts.push("有 " + worker.unknownModelCalls + " 次模型调用情况未知");
  }
  if (worker.summaryRedacted) {
    parts.push("摘要已脱敏");
  } else if (worker.summary) {
    let summary = worker.summary;
    if (worker.summaryTruncated) summary += "（摘要已截断）";
    parts.push(summary);
  } else if (worker.summaryRedacted) {
    parts.push("摘要已脱敏");
  }
  if (worker.demo) parts.push("本地演示数据");
  return parts.join(" · ");
}

function detailMode(worker) {
  if (worker.kind !== "delegation") return "ticket";
  if (worker.summaryRedacted === true || !worker.id || !worker.parentId) return "restricted";
  return "detail";
}

function snapshotState(value) {
  if (value === null || typeof value !== "object" || Array.isArray(value)) return { status: "unavailable" };
  return {
    status: "ready",
    messages: Array.isArray(value.messages) ? value.messages : null,
    events: Array.isArray(value.events) ? value.events : null,
    tools: Array.isArray(value.tools) ? value.tools : null,
  };
}

function conversationPanel(worker, rows) {
  const articles = [];
  for (const row of rows) {
    if (!row || (row.role !== "user" && row.role !== "assistant")) continue;
    const isUser = row.role === "user";
    const article = node("article", "", "message message-" + row.role);
    article.dataset.role = row.role;
    if (isUser) article.append(node("strong", "委派指令", "message-sender"));
    const bubble = node("div", "", "message-bubble");
    const metadata = node("header", "", "message-meta");
    if (!isUser) {
      metadata.append(node("strong", worker.label || "Worker", "message-author"), node("span", "Worker", "message-role"));
    }
    const at = detailTime(row.at);
    if (at) {
      const time = node("time", at, "message-time");
      if (typeof row.at === "string") time.dateTime = row.at;
      metadata.append(time);
    }
    bubble.append(metadata, node("p", typeof row.text === "string" ? row.text : "", "message-text"));
    article.append(bubble);
    articles.push(article);
  }
  return articles;
}

function eventsPanel(rows) {
  const list = node("ul", "", "activity-list");
  let count = 0;
  for (const row of rows) {
    if (!row) continue;
    const kind = typeof row.kind === "string" ? row.kind : "";
    const item = node("li", "");
    item.append(node("strong", Object.hasOwn(eventLabels, kind) ? eventLabels[kind] : kind || "执行更新"));
    const at = detailTime(row.at);
    if (at) {
      const time = node("time", at, "activity-time");
      time.dateTime = row.at;
      item.append(time);
    }
    list.append(item);
    count += 1;
  }
  return count ? list : null;
}

function toolsPanel(rows) {
  const list = node("ul", "", "activity-list");
  const seen = new Set();
  let count = 0;
  for (const name of rows) {
    if (typeof name !== "string" || !name || seen.has(name)) continue;
    seen.add(name);
    const item = node("li", "");
    const label = Object.hasOwn(toolNames, name) ? toolNames[name] : name;
    item.append(node("strong", label));
    if (label !== name) item.append(node("code", name));
    list.append(item);
    count += 1;
  }
  return count ? list : null;
}

function renderDetailBody() {
  const body = element("worker-detail-body");
  const worker = detailState.worker;
  if (!body || !worker) return;
  const detail = detailState.detail || { status: "loading" };
  const tab = detailState.tab;
  if (detail.status === "loading") {
    body.replaceChildren(detailNote("正在读取 Worker 详情…"));
    return;
  }
  if (detail.status === "unavailable") {
    body.replaceChildren(detailNote("暂时无法读取这个 Worker 的详情。可以返回列表后再试。"));
    return;
  }
  if (detail.status === "restricted") {
    const target = tab === "conversation" ? "Worker 对话" : tab === "events" ? "执行记录" : "工具调用";
    body.replaceChildren(detailNote(detail.reason === "ticket" ?
      "Ticket 的安全投影不包含 " + target + "。" :
      "这次委派只提供安全投影，" + target + "没有开放。"));
    return;
  }
  const key = tab === "conversation" ? "messages" : tab;
  const rows = detail[key];
  if (!Array.isArray(rows)) {
    const name = tab === "conversation" ? "对话" : tab === "events" ? "执行记录" : "能力记录";
    body.replaceChildren(detailNote("暂时无法读取这个 Worker 的" + name + "。"));
    return;
  }
  if (!rows.length) {
    body.replaceChildren(detailNote(tab === "conversation" ? "这次协作没有留下对话。" :
      tab === "events" ? "这次协作没有执行记录。" : "这次协作暂无可查看的工具快照。"));
    return;
  }
  const panel = tab === "conversation" ? conversationPanel(worker, rows) :
    tab === "events" ? eventsPanel(rows) : toolsPanel(rows);
  if (Array.isArray(panel)) {
    if (panel.length) body.replaceChildren(...panel);
    else body.replaceChildren(detailNote("这次协作没有留下对话。"));
  } else if (panel) {
    if (tab === "tools") body.replaceChildren(detailNote("该 Worker 执行时可用的工具"), panel);
    else body.replaceChildren(panel);
  } else {
    body.replaceChildren(detailNote(tab === "events" ? "这次协作没有执行记录。" : "这次协作暂无可查看的工具快照。"));
  }
}

function selectDetailTab(key) {
  detailState.tab = key;
  for (const control of element("worker-detail-tabs").children) {
    control.setAttribute("aria-pressed", String(control.dataset.workerTab === key));
  }
  renderDetailBody();
}

function buildDetailTabs() {
  const tabs = detailTabs.map(([key, label]) => {
    const control = button(label, () => {
      if (detailState.tab !== key) selectDetailTab(key);
    }, "");
    control.dataset.workerTab = key;
    control.setAttribute("aria-pressed", String(detailState.tab === key));
    control.setAttribute("aria-controls", "worker-detail-body");
    return control;
  });
  element("worker-detail-tabs").replaceChildren(...tabs);
}

export function clearWorkerDetail() {
  detailState.controller?.abort();
  detailState.controller = undefined;
  detailState.revision += 1;
  detailState.tab = "conversation";
  detailState.trigger = undefined;
  detailState.worker = undefined;
  detailState.detail = undefined;
  const detail = element("worker-detail");
  if (detail) detail.hidden = true;
  const name = element("worker-detail-name");
  if (name) name.textContent = "";
  const state = element("worker-detail-state");
  if (state) {
    state.textContent = "";
    state.removeAttribute("data-state");
  }
  const meta = element("worker-detail-meta");
  if (meta) meta.textContent = "";
  element("worker-detail-body")?.replaceChildren();
  element("worker-detail-tabs")?.replaceChildren();
  const list = element("work-list");
  if (list) list.hidden = false;
  const empty = element("work-empty");
  if (empty) empty.hidden = list ? list.children.length > 0 : true;
  const more = element("work-more");
  if (more) more.hidden = false;
  const status = element("work-status");
  if (status) status.hidden = false;
}

function bindWorkerDetail() {
  const back = element("worker-detail-back");
  if (!back || back.dataset.workerDetailBound === "true") return;
  back.dataset.workerDetailBound = "true";
  back.addEventListener("click", () => {
    const trigger = detailState.trigger;
    clearWorkerDetail();
    if (trigger?.isConnected) trigger.focus({ preventScroll: true });
    else element("work-title")?.focus({ preventScroll: true });
  });
}

function openWorkerDetail(worker, trigger, current, api, active) {
  const detail = element("worker-detail");
  if (!detail) return;
  detailState.controller?.abort();
  detailState.revision += 1;
  const revision = detailState.revision;
  const controller = detailState.controller = new AbortController();
  detailState.tab = "conversation";
  detailState.trigger = trigger;
  detailState.worker = worker;
  const mode = detailMode(worker);
  detailState.detail = mode === "detail" ? { status: "loading" } : {
    status: "restricted",
    reason: mode === "ticket" ? "ticket" : "restricted",
  };

  const name = element("worker-detail-name");
  name.textContent = workerLabel(worker);
  const status = element("worker-detail-state");
  const known = Object.hasOwn(labels, worker.state);
  status.textContent = stateLabel(worker.state);
  status.dataset.state = known ? worker.state : "";
  element("worker-detail-meta").textContent = workerMeta(worker);
  buildDetailTabs();
  renderDetailBody();

  element("work-list").hidden = true;
  element("work-empty").hidden = true;
  element("work-more").hidden = true;
  element("work-status").hidden = true;
  detail.hidden = false;
  name.focus({ preventScroll: true });

  if (mode === "detail" && worker.snapshot) {
    detailState.detail = snapshotState(worker.snapshot);
    renderDetailBody();
    return;
  }
  if (mode !== "detail") return;
  if (!api || typeof api.workerDetail !== "function") {
    detailState.detail = { status: "unavailable" };
    renderDetailBody();
    return;
  }
  const signal = AbortSignal.any([current.controller.signal, controller.signal]);
  void api.workerDetail(worker, signal).then((snapshot) => {
    if (revision !== detailState.revision || signal.aborted || !active()) return;
    detailState.detail = snapshotState(snapshot);
    renderDetailBody();
  }).catch(() => {
    if (revision !== detailState.revision || signal.aborted || !active()) return;
    detailState.detail = { status: "unavailable" };
    renderDetailBody();
  });
}

function approvalRow(request, api, active, finish, onApprovalDecided, confirm, decisions) {
  const item = node("li", "");
  const status = node("span", "待决定", "state-pill");
  status.dataset.state = "waiting_approval";
  item.append(node("strong", approvalLabel(request)), status);
  if (request.runId) item.append(node("p", "所属运行：" + request.runId, "work-detail"));
  if (request.arguments && Object.keys(request.arguments).length) {
    const details = node("details", "");
    details.append(node("summary", "查看请求详情"), node("pre", JSON.stringify(request.arguments, null, 2)));
    item.append(details);
  }
  const actions = node("div", "", "work-actions approval-actions");
  const feedback = node("p", "", "work-detail");
  feedback.setAttribute("role", "status");
  let pending = false;
  const render = () => {
    const info = api && decisions ? decisions.state(request) : {};
    for (const control of actions.querySelectorAll("button")) control.disabled = pending || Boolean(info.blocked);
    if (info.message) feedback.textContent = info.message;
    feedback.dataset.tone = info.tone || "muted";
  };
  const decide = async (allowed) => {
    if (!active() || pending || (api && decisions?.state(request).blocked)) return;
    const trigger = document.activeElement;
    pending = true; render();
    if (api && decisions) {
      try {
        const result = await decisions.submit(request, allowed, trigger);
        if (!active()) return;
        if (result?.resolved) finish(item, result.message);
        else feedback.textContent = result?.message || "未提交决定。";
      } finally { pending = false; if (active()) render(); }
      return;
    }
    if (allowed && confirm && !(await confirm(request))) { pending = false; render(); return; }
    if (!active()) return;
    for (const control of actions.querySelectorAll("button")) control.disabled = true;
    feedback.textContent = "正在提交决定…";
    try {
      if (api) await api.decide(request, allowed, AbortSignal.timeout(12000));
      else exampleResolved = true;
      onApprovalDecided();
      if (active()) finish(item, allowed ? "已记录这次允许。" : "已记录这次拒绝。");
    } catch (error) {
      if (!active()) return;
      const statusCode = Number(error?.status);
      if (statusCode === 409 || statusCode === 404) {
        onApprovalDecided();
        feedback.textContent = statusCode === 409 ?
          "审批的策略已更新，已重新读取当前请求。" : "这项审批已经处理过，已重新读取当前列表。";
        return;
      }
      feedback.textContent = "暂时无法确认决定。请重新打开审批核对状态。";
    }
  };
  actions.append(button("拒绝", () => void decide(false)), button("允许一次", () => void decide(true)));
  render();
  item.append(actions, feedback);
  return item;
}

async function rowsFor(page, current, api) {
  if (page === "approvals") return readApprovals(current, api);
  if (!api) {
    if (current.id !== demoWorkspace.mainId) return [];
    return demoWork[page];
  }
  const signal = current.controller.signal;
  if (page === "activity") return api.runs(current.id, signal);
  if (page === "workers") return api.workers(current.id, signal);
  return api.tasks(current.id, signal);
}

const groupNames = new Map(groupedFeatures().map((group) => [group.id, group.name]));
const directory = { selected: "", bound: false };

function directoryRow(feature) {
  const item = node("li", "", "directory-item");
  const control = node("button", "", "directory-button");
  control.type = "button";
  control.dataset.feature = feature.id;
  control.setAttribute("aria-current", "false");
  control.append(node("span", feature.name, "directory-name"));
  const reach = node("span", reachLabel(feature.reach), "directory-reach");
  reach.dataset.reach = feature.reach;
  control.append(reach);
  control.append(node("span", directoryTarget(feature), "directory-target"));
  item.append(control);
  return item;
}

/** The destination without the group prefix the heading already shows. */
function directoryTarget(feature) {
  const group = groupNames.get(feature.group) || feature.group;
  const prefix = `${group} → `;
  return feature.target.startsWith(prefix) ? feature.target.slice(prefix.length) : feature.target;
}

function markDirectorySelection() {
  for (const control of element("directory-groups").querySelectorAll("[data-feature]")) {
    control.setAttribute("aria-current", String(control.dataset.feature === directory.selected));
  }
}

function renderDirectoryGroups() {
  const query = element("directory-search").value;
  const trimmed = query.trim();
  const matched = searchFeatures(trimmed);
  const host = element("directory-groups");
  const jumps = element("directory-jumps");
  host.replaceChildren();
  jumps.replaceChildren();
  let shown = 0;
  for (const group of groupedFeatures()) {
    const rows = matched.filter((feature) => feature.group === group.id);
    if (!rows.length) continue;
    shown += rows.length;
    const section = node("section", "", "directory-group");
    const heading = node("h3", `${group.name}（${rows.length} 项）`, "directory-group-title");
    heading.id = `directory-group-${group.id}`;
    heading.tabIndex = -1;
    const jump = node("button", group.name, "quiet-button");
    jump.type = "button";
    jump.setAttribute("aria-controls", heading.id);
    jump.addEventListener("click", () => {
      heading.scrollIntoView({ block: "start" });
      heading.focus({ preventScroll: true });
    });
    jumps.append(jump);
    section.setAttribute("aria-labelledby", heading.id);
    const list = node("ul", "", "directory-list");
    for (const feature of rows) list.append(directoryRow(feature));
    section.append(heading, list);
    host.append(section);
  }
  jumps.hidden = !shown;
  element("directory-status").textContent = !trimmed
    ? `共 ${shown} 项功能。`
    : shown
      ? `找到 ${shown} 项与“${trimmed}”匹配的功能。`
      : `没有找到与“${trimmed}”匹配的功能，换一个词试试。`;
  markDirectorySelection();
  return shown;
}

/**
 * The action that actually reaches the feature. Each destination kind has a
 * different way to get there, so the detail panel shows the control that
 * matches instead of a line of prose.
 */
function directoryDestination(feature, goToPanel) {
  const destination = feature.destination;
  if (!destination) return null;
  const box = node("div", "", "directory-destination");
  switch (destination.kind) {
    case "native":
    case "readonly": {
      const control = node("button", "进入面板", "primary-button");
      control.type = "button";
      control.dataset.goPanel = destination.panel;
      control.dataset.goFocus = destination.focus;
      control.addEventListener("click", () => goToPanel(destination.panel, destination.focus, feature.id));
      box.append(control, node("p", destination.hint, "directory-hint"));
      return box;
    }
    case "legacy": {
      const link = node("a", `在现有 V2 工作台打开「${destination.page_label}」`, "primary-button");
      link.href = `/v2/?page=${encodeURIComponent(destination.page)}`;
      link.target = "_blank";
      link.rel = "noopener";
      link.dataset.legacyPage = destination.page;
      box.append(link, node("p", destination.hint, "directory-hint"));
      return box;
    }
    case "offline": {
      const list = node("ul", "", "directory-steps");
      list.append(node("li", "操作条件：" + destination.conditions));
      list.append(node("li", "结果核对：" + destination.verify));
      list.append(node("li", "命令：" + destination.command));
      box.append(list);
      const open = node("button", "查看本机命令参数", "primary-button");
      open.type = "button";
      open.addEventListener("click", () => goToPanel("offline", "offline-command", feature.id));
      box.append(open);
      return box;
    }
    case "pending":
    case "gap": {
      const list = node("ul", "", "directory-steps");
      list.append(node("li", "原因：" + destination.reason));
      if (destination.parent) list.append(node("li", "父任务：" + destination.parent));
      list.append(node("li", "可用下一步：" + destination.next));
      box.append(list);
      return box;
    }
    case "compose": {
      /* 带参数会话入口：合同只有回合内工具调用，没有 HTTP 路由。
         表单只预填主会话草稿，不自动发送——用户确认后才真正发起。 */
      const list = node("ul", "", "directory-steps");
      list.append(node("li", "执行方式：" + destination.how));
      const form = node("div", "", "directory-compose");
      const inputs = [];
      for (const field of destination.fields || []) {
        const label = node("label", field.label, "compose-label");
        const input = document.createElement(field.multiline ? "textarea" : "input");
        input.className = "compose-input";
        if (!field.multiline) input.type = "text";
        input.placeholder = field.placeholder || "";
        if (field.empty) input.dataset.empty = field.empty;
        label.append(input);
        form.append(label);
        inputs.push([field, input]);
      }
      const status = node("p", "", "directory-hint");
      status.setAttribute("role", "status");
      const button = node("button", "在主会话发起", "primary-button");
      button.type = "button";
      button.addEventListener("click", () => {
        const values = [];
        for (const [field, input] of inputs) {
          const text = input.value.trim();
          if (!text && !input.dataset.empty) {
            status.textContent = "请先填写：" + field.label;
            input.focus();
            return;
          }
          values.push(text || input.dataset.empty || "");
        }
        goToPanel("conversation", "draft", feature.id, {
          template: destination.template,
          values,
        });
      });
      form.append(button, status);
      box.append(list, form, node("p", destination.readback, "directory-hint"));
      return box;
    }
    default:
      return null;
  }
}

function renderDirectoryDetail(feature, goToPanel) {
  const panel = element("directory-detail");
  const title = element("directory-detail-title");
  const body = element("directory-detail-body");
  if (!feature) {
    panel.hidden = true;
    title.textContent = "";
    body.replaceChildren();
    return;
  }
  panel.hidden = false;
  title.textContent = feature.name;
  const rows = [
    ["所属分组", groupNames.get(feature.group) || feature.group],
    ["当前可用性", reachLabel(feature.reach)],
    ["下一步", feature.target],
    ["可用条件", feature.availability],
    ["搜索别名", feature.aliases.join("、")],
    ["开发卡", feature.card],
  ];
  const terms = [];
  for (const [term, value] of rows) {
    terms.push(node("dt", term, "directory-term"), node("dd", value, "directory-value"));
  }
  const actions = node("ul", "", "directory-actions");
  for (const action of feature.actions) actions.append(node("li", action.name));
  const actionValue = node("dd", "", "directory-value");
  actionValue.append(actions);
  const parts = [...terms, node("dt", "可以做的动作", "directory-term"), actionValue];
  const destination = directoryDestination(feature, goToPanel);
  if (destination) {
    parts.push(node("dt", "怎么抵达", "directory-term"));
    const value = node("dd", "", "directory-value");
    value.append(destination);
    parts.push(value);
  }
  body.replaceChildren(...parts);
}

function bindDirectorySearch() {
  if (directory.bound) return;
  directory.bound = true;
  element("directory-search").addEventListener("input", () => {
    renderDirectoryGroups();
  });
}

/** Render the catalogue page. It never needs a live instance. */
export function showDirectoryPage() {
  bindDirectorySearch();
  element("directory-section").hidden = false;
  element("work-title").textContent = workTitles.directory;
  element("work-description").textContent = descriptions.directory;
  element("work-status").textContent = "";
  renderDirectoryGroups();
}

/**
 * Select one feature row and show what it is and where it leads.
 * @param {string} id
 * @param {(panel: string, focus: string) => void} [goToPanel]
 */
export function selectDirectoryFeature(id, goToPanel) {
  const feature = id ? featureById(id) : undefined;
  directory.selected = feature ? feature.id : "";
  markDirectorySelection();
  renderDirectoryDetail(feature, goToPanel);
  return feature;
}

export async function showWorkPage(page, current, api, active, openReport, onApprovalDecided, confirm, decisions) {
  bindWorkerDetail();
  clearWorkerDetail();
  const list = element("work-list");
  const more = element("work-more");
  const empty = element("work-empty");
  const note = element("work-status");
  element("work-title").textContent = workTitles[page];
  element("work-description").textContent = descriptions[page];
  hideBoard();
  list.replaceChildren();
  more.replaceChildren();
  empty.hidden = true;
  note.textContent = "正在读取…";

  if (page === "directory") {
    showDirectoryPage();
    return;
  }

  if (page === "files") {
    for (const report of current.artifacts) {
      const entry = node("li", "");
      entry.append(node("strong", report.name), button("打开", (event) => openReport(report, event.currentTarget)));
      list.append(entry);
    }
    empty.textContent = emptyLabels.files;
    empty.hidden = list.children.length > 0;
    note.textContent = "";
    if (api) {
      try {
        const capabilities = await api.capabilities(current.controller.signal);
        if (active() && capabilities.length) {
          const capabilityList = node("ul", "", "activity-list");
          capabilityList.append(...capabilities.map(record));
          const attention = capabilities.filter((row) => row.state === "attention").length;
          const details = node("details", "", "work-capabilities");
          details.append(
            node("summary", "实例能力 · " + capabilities.length + " 项" +
              (attention ? "，" + attention + " 项需要留意" : "")),
            capabilityList,
          );
          more.append(details);
        }
      } catch {
        if (active()) more.append(node("p", "暂时无法读取实例能力。", "work-detail"));
      }
    }
    return;
  }

  if (page === "context") {
    if (!api || !current?.id) {
      empty.textContent = emptyLabels.context;
      empty.hidden = false;
      note.textContent = "";
      return;
    }
    let overview, constants;
    try {
      [overview, constants] = await Promise.all([
        api.contextOverview(current.id, current.controller.signal),
        api.contextConstants(current.controller.signal).catch(() => null),
      ]);
    } catch {
      if (active()) note.textContent = "暂时读不到上下文概览，稍后再试。";
      return;
    }
    if (!active()) return;
    note.textContent = "";
    const cache = overview.cache || {};
    const summary = overview.summary;
    list.append(
      record({
        label: "保留历史", state: "ready",
        detail: (overview.history_count != null ? overview.history_count + " 条进入上下文；" : "") +
          "共 " + overview.message_count + " 条消息（序列到 " + overview.next_seq + "）。",
      }),
      record({
        label: "窗口估算", state: "ready",
        detail: overview.used_tokens != null ?
          "最近运行约 " + overview.used_tokens + " tokens" +
          (overview.max_tokens != null ? "；模型声明上限 " + overview.max_tokens + " tokens。" : "。") :
          "尚未登记；下一次运行结束后由实例上报。",
      }),
      record({
        label: "回合快照", state: "ready",
        detail: overview.snapshot_count + " 个快照" +
          (overview.omitted_count != null ? "；登记时省略 " + overview.omitted_count + " 条。" : "。"),
      }),
      record({
        label: "供应商缓存", state: cache.sample_count ? "ready" : "pending",
        detail: cache.sample_count ?
          "最近 " + cache.sample_count + " 次主调用样本" +
          (cache.hit_percent != null ? "，命中 " + cache.hit_percent + "%" : "") +
          (cache.cached_tokens != null ? "；复用 " + cache.cached_tokens + " tokens" : "") +
          (cache.creation_tokens != null ? "，新建 " + cache.creation_tokens + " tokens。" : "。") :
          "还没有已上报的主调用样本。",
      }),
      record({
        label: "持久摘要", state: summary ? "ready" : "pending",
        detail: summary ?
          "覆盖 " + summary.first_seq + "–" + summary.last_seq +
          "（" + summary.covered_count + " 条 · " + summary.chars + " 字）· 修订 " + summary.revision + "。" :
          "暂无就绪摘要；擦除消息后旧摘要会失效，并在新回合重建。",
      }),
    );
    if (Number.isInteger(constants?.summary_trigger_messages) && Number.isInteger(constants?.summary_calls_per_turn)) {
      list.append(record({
        label: "摘要策略", state: "ready",
        detail: "消息数达到 " + constants.summary_trigger_messages +
          " 时检查摘要条件，每回合最多 " + constants.summary_calls_per_turn + " 次摘要调用。",
      }));
    }
    if (overview.run_id) {
      const output = node("pre", "", "reflection-detail");
      const check = node("button", "查看当前输出", "quiet-button");
      check.type = "button";
      check.addEventListener("click", async () => {
        check.disabled = true;
        output.textContent = "正在读取…";
        try {
          const receipt = await api.runLiveOutput(overview.run_id, current.controller.signal);
          if (!active()) return;
          output.textContent = receipt.run_id === overview.run_id && receipt.state === "streaming"
            ? String(receipt.text || "当前没有输出。")
            : "当前没有可读取的临时输出。";
        } catch {
          if (active()) output.textContent = "暂时读不到输出。";
        } finally {
          check.disabled = false;
        }
      });
      const preview = node("li", "", "context-live-output");
      preview.append(check, output);
      list.append(preview);
    }
    // 摘要正文：最近运行的上下文登记里找最新摘要引用，读回执显示内容或失效原因。
    try {
      if (!overview.run_id) return;
      const report = await api.runContext(overview.run_id, current.controller.signal);
      if (!active()) return;
      const snapshots = Array.isArray(report.snapshots) ? report.snapshots : [];
      const last = snapshots.length ? snapshots[snapshots.length - 1] : null;
      const summaryRef = last && Array.isArray(last.summaries) && last.summaries.length ?
        last.summaries[last.summaries.length - 1] : null;
      if (!summaryRef?.id) return;
      const receipt = await api.summary(summaryRef.id, current.controller.signal);
      if (!active()) return;
      const item = node("li", "", "context-summary");
      if (receipt.state === "ready") {
        item.append(node("strong", "摘要正文 · 修订 " + receipt.revision +
          " · 已覆盖 " + receipt.covered_count + " 条消息"));
        item.append(node("p", String(receipt.content || ""), "work-detail"));
      } else {
        item.append(node("strong", "摘要已失效或未完成"));
        item.append(node("p",
          "状态 " + receipt.state + (receipt.error_code ? " · " + receipt.error_code : "") +
          "；来源被擦除或会话变化后，摘要会在新回合重建。", "work-detail"));
      }
      list.append(item);
    } catch {
      if (active()) more.append(node("p", "摘要回执暂时读不到；上面的计数仍然有效。", "work-detail"));
    }
    return;
  }

  try {
    const rows = await rowsFor(page, current, api);
    if (!active()) return;
    note.textContent = "";
    if (isBoardPage(page)) {
      const items = rows.map((row) => page === "activity" ?
        activityRecord(row, current, api, active) :
        record({ ...row, label: row.label || "会话中的工作" }));
      list.append(...items);
      empty.textContent = emptyLabels[page];
      empty.hidden = rows.length > 0;
      showBoard(page, items.map((item, index) => ({
        label: item.boardLabel || rows[index].label || "会话中的工作",
        state: rows[index].state,
        at: rows[index].at || "",
        kind: page === "activity" ? "run" : rows[index].kind || "todo",
        detail: rows[index].detail || "",
        input: item.boardInput || "",
        expand: item.boardExpand || null,
      })));
      void renderDevQueue(page, more, api, current, active);
      return;
    }
    empty.textContent = emptyLabels[page];
    empty.hidden = rows.length > 0;
    const finish = (item, receipt) => {
      item.remove();
      empty.hidden = list.children.length > 0;
      note.textContent = receipt;
      element("work-title").focus({ preventScroll: true });
    };
    list.append(...rows.map((row) => {
      if (page === "approvals") return approvalRow(row, api, active, finish, onApprovalDecided, confirm, decisions);
      if (page === "workers") {
        return workerRecord(row, (control) => openWorkerDetail(row, control, current, api, active));
      }
      if (page === "activity") return activityRecord(row, current, api, active);
      return record({ ...row, label: row.label || "会话中的工作" });
    }));
  } catch {
    if (active()) note.textContent = "暂时无法读取。可以重新打开这页试试。";
  }
}
