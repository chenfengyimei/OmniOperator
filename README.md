<h1 align="center">OmniOperator · 小鱼</h1>

<div align="center">

**常驻本地、具有自主能动性的数字具身智能体**

一个具备感知、记忆、行动能力和执行边界的本地 Agent。通过 **OmniWeave Architecture（OWA）**，小鱼可以在一个主会话里组织多个 Worker 完成长期任务。

[![License](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.12%2B-3776AB)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-0078D6)](#五环境要求与安装)
[![tests](https://img.shields.io/badge/tests-offline-blue)](docs/v/STATUS.md)
[![Status](https://img.shields.io/badge/status-alpha-orange)](docs/v/reference/ACCEPTANCE.md)

</div>

Windows 安装依赖后双击 `start.bat` 可打开 WorkWeb。在工作台发起任务、处理审批、查看运行过程并核对交付结果。

[项目介绍](docs/README.md) · [OWA 架构](#omniweave-architectureowa) · [能力矩阵](#四能力矩阵) · [环境与安装](#五环境要求与安装) · [English](README.en.md)

---

## OmniWeave Architecture（OWA）

**OmniWeave（全域智能体编织架构）是 OmniOperator 的持久多 Agent 协作架构。** 在 WorkWeb 的一个私有主会话中，所有者可以下达目标、补充要求、审批、取消并接收交付。Router 把目标拆为带依赖的任务。Worker 在后台按依赖执行，领取、等待和结果通过 Ticket 回到主会话。

```text
WorkWeb 主会话 → Thread / Ticket / Mandate → Router 规划
                         ↓
研究、编码、核验、文档 Worker → 授权工作区 / BodyRuntime
                         ↕
                  持久邮箱与版本化产物
                         ↓
                 核验回执 → 原主会话交付
```

| 核心组件 | 负责什么 |
|---|---|
| **Trigger、Thread、Ticket** | 记录输入来源、所属主会话、目标版本、依赖、运行状态和交付。外部触发按配置核对来源与去重，待处理任务和回执持久保存。 |
| **Router 与任务依赖** | 在主会话理解目标、规划 Worker、处理澄清与追加、汇总证据。并行度受实例容量与队列约束，独立任务可继续推进。 |
| **Worker Profile 与 Mandate** | 研究、编码、核验和文档角色各自受工具范围约束。Worker 使用独立会话与工作区，执行授权绑定目标版本、预算、期限和资源。 |
| **持久邮箱与版本化产物** | 同一 Ticket 中获准的 Worker 可定向请求、回复、订阅与读取产物。版本、来源、读取回执和撤回记录保存在实例账本。 |
| **BodyRuntime 与 Watchdog** | 在授权下调用受管终端、浏览器、桌面、安卓和长作业。领取与派发复核租约、授权与观测，恢复按持久记录决定重排、续接或进入人工核查。 |
| **目标修订与原位交付** | 所有者在原会话补充目标。重新规划受影响的工作，复用仍符合条件的已验收结果。交付显示产物、核验回执、冲突和待决定事项。 |

以一个仓库修复为例，研究 Worker 整理需求与依据，编码 Worker 在固定 Git 基线的隔离工作树中生成补丁，核验 Worker 在独立副本应用并检查补丁，文档 Worker 整理说明。相交补丁作为独立候选展示。主会话可查源 Run、变更路径、检查回执和补丁指纹。

### 这套架构为什么撑得住

多 Agent 的难点从来不是「让几个模型互相说话」，而是**在真实副作用、真实故障和真实权限下把协作管住**。OWA 把这几件事写进运行时：

- **主会话永不失联。** Router 提交计划后立即让出执行位；实例容量为四时为控制回合保留一个执行位。三个 Worker 满载时，你依然可以追加需求、读取状态、取消任务；容量降到一时串行轮转，状态读取仍然可用。内部会话、Worker 正文与私有报告在公开列表、详情和搜索中一律不可见。
- **权限是交集，不是提示词。** 模型的计划提案不产生任何权限：

  ```text
  可派发范围 = 当前 Agent 策略
             ∩ 根 Mandate 与执行 Mandate（不可变、版本化的授权快照）
             ∩ Worker Profile 与本轮能力捕获
             ∩ 目标数字身体与物理资源租约
  ```

  在计划准入、Run 捕获、模型调用前、工具派发前与数据读取时逐次复核。Mandate 固定主会话、所有者、目标摘要、策略与历史代次、工具规格与读写风险、预算与期限；**授权到期后，连已经批准的动作也会被拦下**，权限缩小立即禁止新派发而安全清理继续。
- **隔离是结构性的。** Worker 有独立内部会话与私有工作区，默认不注入所有者的全局私有记忆与技能提示，不继承扩展、MCP 与技能目录，也不能再向下委派。花费、调用次数、逐次批准、动作回执与资源清理全部沿用内核账本。
- **协作有范围、有因果约束。** 定向请求只达同一根 Ticket 中被授权的对端，只有实际收到原请求的对端可以回复；计划依赖与阻塞请求合并查环；请求带期限，到期产生**可接续**的超时结果而不是永久挂死；未关闭的请求会让下游保持未就绪。产物不可变、版本化、按读者授权，所有者可撤回某个读者对某个版本的访问，来源擦除即退出全部投影。
- **一个物理资源，只有一个写者。** 两个 Worker 争抢同一部手机或同一个桌面输入时只有一个有效持有人。回执丢失会形成未决动作，账本门拦下第二个已批准的写者（fail-closed，零设备效果），直到独立核查决议后才以新观测恢复派发。
- **冲突交人裁决，交付一次且可核验。** 同基线上路径相交的补丁候选不自动合并、不覆盖，保留为独立候选并列入冲突与待决定项。每个目标版本只有一个最终交付回执，按真实动作、计费、投递账本与核验读取回执归约为**完成 / 部分完成 / 未完成**；未知结果零自动重放，失败与缺口明确呈现。

这些上限在运行时独立于模型输出强制执行：每根 Ticket 至多 8 个任务、3 个同时活动 Worker、根期限默认 24 小时、同一任务至多 64 个连续目标版本。崩溃恢复覆盖受理、入队、领取、派发、报告与邮箱确认各边界——尚未派发的领取可重新排队，已结算的外部动作从原回执续接而不重复执行，过期代次不能结算新分配。

OWA 通过功能安装器接入 V2，复用 `omni.db`、模型账本、执行队列和审批。默认 `off` 运行普通 V2 回合。`observe` 记录受理信息。`enabled` 对显式绑定的私有主会话启用 Router 和 Worker。

[OWA 启用步骤](docs/README.md#启用-owa) · [现行运行合同](docs/v/reference/OMNIWEAVE.md) · [架构规格](docs/v/architecture/OMNIWEAVE-ARCHITECTURE-SPEC-V1.0.md) · [工程协作场景测试](agent/tests/v2/http/test_v2_omniweave_engineering_split.py)

---

## 一、什么是「数字具身智能」

OmniOperator 把观察、记忆、定时与行动放进同一个常驻实例。在已授权的范围内，小鱼可以查看页面或设备、完成操作、保留过程，并在合适的时间继续任务。所有者可以在 WorkWeb 配置人设、模型、记忆和能力权限。

| 维度 | OmniOperator 数字具身 | 可以做什么 |
|---|---|---|
| **身体**（效应器） | Windows UIAutomation、其他平台桌面适配器、ADB、受管 Playwright 与终端 | 在获准的桌面窗口、安卓设备、浏览器或工作区内采取行动。 |
| **感官**（观察） | 截图、UI 树、MJPEG 预览、网页正文、终端输出、视频转写与分镜 | 先查看设备和页面状态，再按特定观察结果复核动作目标。 |
| **记忆**（连续性） | 原始会话、运行账本、摘要、人物档案、常驻条目与事实知识 | 从历史与授权来源检索上下文，保留人物、任务和证据之间的关联。 |
| **节律**（主动性） | 一次性与周期安排、时区、依赖、持久投递和后台整理 | 发起定时任务、等待上游结果，在获授权的通道记录和回读投递。 |
| **边界**（可信） | 风险与工具策略、租约、逐次审批、预算和动作回执 | 对写入生效范围与目标做运行时检查，在 WorkWeb 查看是否需要再核对。 |

例如，在同一实例里读取获授权的 B 站公开内容、将摘要保存为事实，再安排定时提醒。会话、任务运行、费用和投递分别有回执，可回到工作台查看。QQ 助手和定时任务也按其配置的账号、会话范围及规则运行。

---

## 二、为什么"具身"是真问题：观察-决策-执行-复核闭环

点按前的页面可能刷新，两个设备的坐标可能相同，发送过程中断后也可能留下尚未确认的外部结果。对支持观察绑定的场景，OmniOperator 把**目标、观测和授权**一起纳入动作合同。

```text
观察  截图 / UI 树 / 设备树 → 当前窗口或设备的观察标识
  ↓
决策  从观察中选择元素、坐标或语义动作
  ↓
执行  复核目标、观察有效期、租约与审批后派发
  ↓
复核  保存动作效果、读回证据或待核查状态
```

安卓控制区分只读实时预览和可用于操作的锁帧。切换设备时重取观察，元素动作绑定设备和当前观察。桌面按窗口和会话归属检查执行范围。浏览器持有对应会话的所有权。遇到目标变化重新观察，已派发而效果未知的动作留待核查。

[安卓观察与动作](docs/v/reference/ANDROID.md) · [桌面观察与动作](docs/v/reference/DESKTOP.md) · [统一执行合同](docs/v/reference/ARCHITECTURE.md)

![安卓应用控制台：观察令牌、锁帧坐标、元素与手势、白名单应用、UI 树预览](docs/v/assets/android-control.png)

*仓库演示图。画面中的设备处于未连接状态，展示观察与操作区布局。现行安卓面板由 WorkWeb 提供。*

---

## 三、六大核心机制

### 1. 确定性安全内核：不信模型，只信代码

工具准入、审批、预算、路径和设备范围由运行时校验。模型提出行动建议，内核依据当时捕获的权限与参数执行。网页、记忆、文件和 Worker 产物按所授予的来源和范围读取。

| 机制 | 适用范围 | 硬约束 |
|---|---|---|
| **风险分级与逐次批准** | 工具规格、写动作、发布与服务操作 | 读取与写入按工具合同分类。需要同意的动作绑定本人审批、参数指纹和目标，派发时复核修订与授权。 |
| **命令与工作区限制** | 文件、shell、受管终端、仓库工具 | 核对允许根、命令规格、审计范围和执行环境。灾难级命令受固定策略拒绝。 |
| **无人值守与渠道授权** | 定时任务、QQ、主动规则 | 缺少权限时关闭写路径。QQ 白名单与场景决定可用会话和记忆范围。 |
| **执行授权与租约** | Worker、设备、长作业及配对执行 | 审批之后仍复核目标版本、观测、租约代次、资源归属与有效期。 |
| **未知效果核查** | 写入、投递、模型费用 | 已派发且结果无法确定时保留 `unknown`、原回执和待核查原因，避免重复执行。 |
| **图像、秘密与来源保护** | 截图、模型请求、凭据、诊断附件 | 图像发送按模型和图像授权决定。凭据受专门存储管理，日志与诊断按规则脱敏，Worker 只能读取授权来源。 |

V1 兼容工具仍保有 `SAFE`、`CONFIRM`、`DANGEROUS` 风险声明。当前 V2 的所有者接口、内核及业务适配器按各自合同执行鉴权和逐次复核。 [现行架构](docs/v/reference/ARCHITECTURE.md) · [内核核验与恢复](docs/v/reference/KERNEL.md)

### 2. 六层记忆：像人一样遗忘与回忆

项目的记忆设计把原始记录、整理笔记、人物记忆和检索分工。早期六层设计用 M1 至 M6 表达这些职责，当前 V2 在同一 `omni.db` 中维护会话、摘要、事实、来源、修订和权限。

| 层 | 记忆单元 | 记录内容 | 当前读取与治理 |
|---|---|---|---|
| **M1** | 原始对话 | 用户和助手消息、附件关系 | 按会话搜索及分页，回合按预算读取有权访问的历史。 |
| **M2** | 完整会话与过程 | Run、工具调用、结果、审批、回执 | 通过会话与运行 ID 回溯过程，原始对象可按需回读。 |
| **M3–M5** | 分层整理 | 早期日／周／月笔记与持续整理思路 | V2 提供会话摘要、跨会话接手摘要、持久来源与后台整理和复盘候选。 |
| **M6** | 核心人物 | 所有者与人物档案、常驻记忆、事件 | 支持人物账号绑定、人格成长、常驻文档和独立 Agent 的数据范围。 |
| **知识语料** | 事实、材料与派生索引 | 来源文档、摘录、事实候选、关系、修订 | 查阅来源、审批、撤销、降权、遗忘和索引传播。 |
| **上下文注入** | 当轮快照 | 固定提示前缀、获准工具、关键目标和最近工具组 | 按模型窗口压缩与保留，根据授权抓取需要的历史和引用。 |

V2 的来源文档提供全文索引与可配置的本地 ONNX 向量索引，派生结果绑定源修订、模型包和索引版本。早期兼容检索使用 FTS5 与 sqlite-vec，可通过 Ollama 或配置的 embedding 接口构建向量并做 RRF 融合。 [V2 数据模型](docs/v/reference/DATA_MODEL.md) · [提示词与上下文](docs/v/reference/PROMPT_CONTEXT.md) · [检索手册](docs/v/reference/RETRIEVAL.md)

### 3. 跨进程账本：至多一次，不算错账

WorkWeb、内核、渠道与调度从同一实例读取队列和账本。V2 按 `domain → application → adapters → composition` 分工，由组装层管理实例资源和有界关闭。

- **受理与去重**　入站、消息、Run 和工作项事务登记。同请求键及载荷复用已有回执，冲突留在可审计的错误链。
- **领取、并行与恢复**　持久队列和会话租约约束任务领取。同会话按依赖推进，使用代次隔离迟到执行者。支持有条件的安全接续、长作业回收与结果核查。
- **预留与结算**　模型调用记录实际模型、档位、用量和授权版本。费用使用整数微美元，按输入估算与输出上界预留，使用供应商用量结算。未知用量或费用保留独立状态。
- **完成核验**　运行成功、检查通过与最终文件版本各有证据。动作回执、工具结果、补丁与内容指纹可从同一 Run 回查。
- **存储与迁移**　状态、来源、授权、审批、费用、投递持久保存在 V2 单库。备份同时核对相关对象，健康库的忙／锁定状态和实际损坏分别报告。

[内核运行与核验](docs/v/reference/KERNEL.md) · [单库数据模型](docs/v/reference/DATA_MODEL.md) · [V2 架构](docs/v/reference/ARCHITECTURE.md)

### 4. 自主节律：你不叫它，它也在做事

- **定时运行**　每日、每周、一次性与自定义 cron 计划，显式时区、运行历史、启停、取消及到期处理。
- **任务链**　`context_from` 从满足条件的上游成功运行取回上下文。异常或过期记录进入可见的等待或终止路径。
- **可控触发**　支持基于来源和作用域的 OWA 规则、受控通知、取消和续接。注册规则与派发结果写入持久回执，自动调度使用规则授予的只读能力。
- **持久投递**　投递条目可查渠道、结果、租约、取消、重投保护和未知状态核查。恢复后按回执处理尚未完成的工作。
- **后台整理**　回合结束后可排队整理记忆、提出反思和技能候选，由所有者审批和管理来源。长程开发队列可以查看等待、核查与接管事项。

[主动规则与任务交接](docs/v/HANDOFF.md) · [场景与投递](docs/v/reference/QQ_SCENARIOS.md) · [后台学习](docs/v/reference/KERNEL.md#后台学习)

### 5. 可扩展边界：插件与外部能力都不能越权

- **文本技能**　支持新建、版本比较、修订冲突检查、导出、停用、归档和回滚。外来文本技能包按规范验证后由所有者启用。
- **可信插件**　先检查 manifest、包指纹与注册范围，再按所有者授权启停、卸载和调用。能力提供者经组装层登记，工具快照关联具体配置修订。
- **MCP**　支持 stdio 与 Streamable HTTP，提供连接、目录发现和复核、工具授权及撤权。远程 OAuth 由所有者显式发起，目录变化后的权限按新指纹核对。
- **Hooks**　使用生命周期事件、已登记能力与审计回执。WorkWeb 可查看 Hook 状态和运行记录。
- **生态和兼容**　历史 V1 的插件社区客户端和参考分发服务仍可查阅，现行 V2 的能力、提供者和公开接口以当前目录为准。

[扩展手册](docs/v/reference/EXTENDING.md) · [插件与类型端口](docs/v/reference/CAPABILITY_PLUGINS.md) · [MCP 配置](docs/v/reference/MCP.md)

### 6. WorkWeb 与实例内核

```text
  WorkWeb ─→ /api/v1 ─┐
     CLI ─────────────┼─→ composition 实例组装
    通道 ─────────────┘            ↓
                  会话、OWA、回合、审批、任务和恢复
                                   ↓
                     工具、模型、持久化和平台适配器
```

**WorkWeb 是现行唯一工作台。** 主会话、Worker 与 Ticket、输入队列、待办、审批、工程交付、开发队列、设备、文件和运维使用同源所有者 API。`/openapi.json` 公布接口规范，运行事件使用 SSE 并支持按游标续读。

页面和面板位于 `WorkWeb/ui/`，共享设计令牌位于 `web/ui/tokens.css`。旧 V1/V2 界面归档在 `web/archive/`，历史书签转入 `/workweb/`。直接 wheel 与 sdist 转 wheel 都校验包内界面资源。

内核提供 `chat`、`retrieval`、`agent` 能力档位，可按配置选择模型与可用工具。回合按上下文、费用、工具和权限的上限运行，持久状态通过同一组装入口复用。

[WorkWeb 功能目录](WorkWeb/ui/feature-directory.json) · [接口映射](docs/v/WORKWEB_API_MAP.md) · [接入合同](docs/v/reference/WORKWEB_INTEGRATION.md) · [入口与历史界面](docs/v/WORKWEB_ARCHIVE.md)

<p align="center">
  <img src="docs/v/assets/workbench.png" alt="OmniOperator 工作台演示，显示会话、工具调用过程和侧边能力面板" width="100%">
</p>

*仓库工作台演示图，展示会话和工具调用记录。当前安装入口为 WorkWeb。*

---

## 四、能力矩阵

当前 WorkWeb 功能目录按八组登记全部入口：`reach` 记录实际入口类型（原生控件、只读视图、离线维护或待公开合同），`availability` 记录平台、组件、账号和授权条件。文件工具、受管浏览器和视觉子代理也有各自的内核入口及授权合同。 [完整 WorkWeb 功能目录](WorkWeb/ui/feature-directory.json) · [完整源码功能索引](docs/v/index/FEATURES.md)

| 能力域 | 具体实现 |
|---|---|
| **主会话与 OWA** | 消息、澄清、输入队列、目标追加、Thread／Ticket、依赖分工、Worker 私有会话、定向邮箱、产物订阅、长作业与原主会话交付。 [OmniWeave](docs/v/reference/OMNIWEAVE.md) |
| **Agent 内核** | 工具循环、待办、运行账本、流式事件、受限委派、取消、检查点、有界恢复、结束前核验和后台学习。 [内核](docs/v/reference/KERNEL.md) |
| **模型、上下文与预算** | 模型档案与切换、端点探测、流式传输、能力路由、工具发现、缓存／窗口统计、压缩、费用预留结算、配置与授权快照。 [上下文设置](docs/v/reference/CONTEXT_SETTINGS.md) |
| **记忆、来源与人物** | 长期记忆、常驻条目、事实来源和修订、人物档案／账号、人设与人格成长、遗忘和降权、反思候选、可重建全文与向量索引。 [数据模型](docs/v/reference/DATA_MODEL.md) |
| **来源文档与知识检索** | 登记资料、文本片段和历史修订，按来源引用、索引和检索。支持 V2 本地向量派生索引。 [检索](docs/v/reference/RETRIEVAL.md) |
| **文件、对象与产物** | Agent 空间、目录范围、临时附件、文件上传下载、读取、搜索、差异、按版本写入、对象指纹、固定与维护。 [存储与工作区](docs/v/reference/STORAGE.md) |
| **工程开发与核验** | Git 基线与状态、隔离 worktree、补丁候选、按范围检查、目标版本绑定、独立核验、接手摘要、工程交付和开发队列。 [工程任务与入口](docs/README.md#工程协作与长程运行) |
| **受管终端与执行器** | 所有者终端会话、输出与订阅、窗口尺寸和关闭、受审批的命令输入、执行环境探测与有界日志。支持已配对执行器，按配置与授权派发。 [终端](docs/v/reference/TERMINAL.md) · [工程执行](docs/v/AGENT_ENGINEERING_PLAN.md) |
| **浏览器与公开网页** | Playwright 受管导航、页面读取、表单和交互、会话所有权、观测及写审批。公开网页工具受目标网络、重定向和正文大小限制。 [工单与能力接入](docs/v/reference/WORKWEB_INTEGRATION.md) |
| **桌面与安卓** | 桌面窗口、UI 树、截图、观察绑定和租约；安卓 ADB 探测授权、设备树、锁帧、手势、Unicode 输入与 MJPEG。 [桌面](docs/v/reference/DESKTOP.md) · [安卓](docs/v/reference/ANDROID.md) |
| **媒体与视觉** | 本地素材登记、处理作业、转写与字幕、抽帧／分镜、图像对象与引用、视觉授权和受管视觉子代理。 [视频理解](docs/v/reference/VIDEO_UNDERSTANDING.md) |
| **调度与主动规则** | 一次性与周期任务、cron／时区、成功运行依赖、运行记录、取消、订阅和 OWA 规则准入。 [开发交接](docs/v/HANDOFF.md) |
| **QQ 与持久投递** | 已配置的 NapCat／OneBot 通道、白名单、会话场景、已授权的投递、重投保护、未知结果核查与历史回执。 [QQ 部署](docs/v/reference/QQ_SETUP.md) · [会话场景](docs/v/reference/QQ_SCENARIOS.md) |
| **B 站** | 读取资料、视频与评论等信息，配置账号与权限，管理草稿，并通过受控流程处理发布与待核查结果。 [B 站读写合同](docs/v/reference/BILIBILI_WRITING.md) |
| **技能、插件、Hooks、MCP** | 技能编辑、历史及回滚、可信插件导入／授权、候选工具、生命周期 Hooks、MCP 服务与工具目录。 [扩展](docs/v/reference/EXTENDING.md) · [MCP](docs/v/reference/MCP.md) |
| **身份、凭据与动作核查** | 所有者令牌与轮换、Agent 空间、工具授权、审批记录、凭据版本、活动会话、外部动作核验及审计。 [WorkWeb 身份与请求合同](docs/v/reference/WORKWEB_INTEGRATION.md) |
| **日志、运维与审计** | 实例就绪和关闭、指标、日志与诊断导出、审计查询、保留策略、用量和对象维护。 [运维](docs/v/reference/OPERATIONS.md) |
| **数据库、安装与服务** | 单库迁移、隔离安装、备份／恢复、版本切换与跨 schema 回滚护栏、Windows 用户任务和 macOS LaunchAgent。平台支持按各自候选回执。 [打包与维护](docs/v/reference/V2_PACKAGING.md) |
| **项目索引与交付验证** | 源码与接口索引、功能与测试映射、架构守卫、包资源验证、Windows 分段闸门和平台回执。 [开发地图](docs/v/index/FEATURES.md) · [验收](docs/v/reference/ACCEPTANCE.md) |
| **历史兼容** | 保留 V1 兼容运行时、旧 CLI、社区插件与独立 `omni-qq` 命令。旧 Web 入口转入现行 WorkWeb。 [兼容规则](docs/v/reference/ARCHITECTURE.md#3-v1-兼容规则) |

在 WorkWeb 使用「全部功能」浏览可用入口。历史交互 CLI 的 `/new`、`/list`、`/use <id>`、`/switch <model>`、`/model`、`/mode`、`/doctor`、`/help`、`/quit` 属于兼容客户端。现行 V2 命令可从 `python -m omni --help` 查看。

![设置中心「小鱼大脑」：人设编辑与预设（仓库演示数据截图）](docs/v/assets/hub.png)

*仓库设置中心演示图，展示小鱼的人设与预设。当前 WorkWeb 的设置入口以现行功能目录为准。*

---

## 五、环境要求与安装

### 环境要求

| 项 | 要求或验证范围 | 说明 |
|---|---|---|
| **Windows x64** | 主集成平台 | 已有冻结候选分段闸门、WorkWeb、安装升级和 Windows 用户服务回执。 |
| **macOS arm64** | 原生专项平台 | 已记录 helper、TCC 和 LaunchAgent 回执。正式签名、公证与干净机 Gatekeeper 按发布轮次验证。 |
| **Linux** | 已接入平台适配 | 有 WSL2 平台补证和 WSLg X11／Wayland 样例。原生桌面会话、portal 和用户服务有独立验收入口。 |
| **Python 与依赖** | Python 3.12+、[uv](https://docs.astral.sh/uv/) | 仓库使用 uv 工作区和锁文件管理依赖。安装也支持锁定的本地 wheel 包。 |
| **模型** | 按需配置本机模型服务或云端供应商 | 启动 WorkWeb、查看设置和离线维护可先完成。真实模型运行取决于已启用模型、凭据、端点和预算。 |

| 可选能力 | 需要的组件 |
|---|---|
| **浏览器** | Playwright Chromium。 |
| **安卓控制** | ADB、已授权安卓设备和按需配置的输入法。 [安卓手册](docs/v/reference/ANDROID.md) |
| **QQ 通道** | 已配置的 NapCat／OneBot、账号授权和白名单。 [QQ 部署](docs/v/reference/QQ_SETUP.md) |
| **向量及媒体处理** | 按需求安装本地向量模型包或媒体运行组件。 [检索](docs/v/reference/RETRIEVAL.md) · [视频理解](docs/v/reference/VIDEO_UNDERSTANDING.md) |

### 从源码安装（四步）

**① 安装 uv**

Windows 可使用 `winget install --id=astral-sh.uv -e`，其他系统按 [uv 安装说明](https://docs.astral.sh/uv/) 准备。

**② 克隆主分支并安装依赖**

```sh
git clone --branch master https://gitee.com/chenfengloveyuri/OmniOperator.git
cd OmniOperator
uv sync --frozen
```

`uv sync --frozen` 用于准备新检出的环境。已有环境日常运行用 `--no-sync`，服务运行期间保留其正在使用的环境。

**③ 启动 WorkWeb 并配置模型**

从终端启动，或在 Windows 双击 `start.bat`。打开 WorkWeb 后，在设置里登记模型、端点与凭据。

**④ 按需安装浏览器内核**

```sh
uv run --no-sync python -m playwright install chromium
```

### 启动

```sh
uv run --no-sync python -m omni serve --open-browser
```

默认入口是 [本机 WorkWeb](http://127.0.0.1:8766/workweb/)。Windows 可用 `start.bat` 或仓库根下的 `scripts/start.ps1`。发行包提供 `omni-web --open-browser`。使用 `--home` 选择实例目录，实例数据位于该目录的 `data/omni.db`。

如要体验 OWA，可以用独立的 `--home ./temp/owa-demo` 和不同端口启动 `serve --omniweave-mode enabled`，再在 WorkWeb 的编排条将私有 Web 会话设为主会话。 [完整启用命令](docs/README.md#启用-owa)

### 装完先自检

以下命令使用独立的自检目录。V2 `doctor` 可在实例处于离线状态时核对库结构和实例数据。

```sh
uv run --no-sync python -m omni --home ./temp/omni-check init
uv run --no-sync python -m omni --home ./temp/omni-check doctor
```

需要备份时，从离线实例执行 `python -m omni --home <实例目录> backup <新备份目录>`。恢复使用经过校验的备份与新目录。 [备份、恢复与安装流程](docs/v/reference/V2_PACKAGING.md)

### 常见问题

| 现象 | 怎么核对 |
|---|---|
| Windows 启动后浏览器未打开 | 查看 `http://127.0.0.1:8766/workweb/`、实例日志和端口。 |
| 模型无响应、额度或鉴权错误 | 在设置探测端点，核对当前模型、凭据范围与预算。 |
| QQ 收不到请求 | 检查 NapCat、账号会话、白名单、目标场景和投递记录。 |
| 安卓读不到设备 | 检查 `adb devices`、USB 调试授权、目标设备和输入法。 |
| 数据库报告忙 | 查看实例占用与锁诊断，待占用释放后再运行离线维护。 |

### 配置要点

- **模型与人设**　在 WorkWeb 的「空间与设置」维护模型档案、密钥、路由、人设预设和上下文策略。
- **设备与通道**　按设备授权、桌面权限、QQ 白名单和 B 站账号范围配置。 [安卓](docs/v/reference/ANDROID.md) · [桌面](docs/v/reference/DESKTOP.md) · [QQ](docs/v/reference/QQ_SETUP.md) · [B 站](docs/v/reference/BILIBILI_WRITING.md)
- **工具与数据**　在 Agent 空间配置目录、工具、技能、MCP 服务和插件授权。用对应实例路径管理数据、备份和迁移。 [MCP](docs/v/reference/MCP.md) · [Agent 存储](docs/v/reference/AGENT_STORAGE.md)

---

## 六、开发者入口

1. 从 [HANDOFF](docs/v/HANDOFF.md)、[架构权威](docs/v/reference/ARCHITECTURE.md) 和 [功能开发地图](docs/v/index/FEATURES.md) 找到功能用例、适配器、界面与测试。
2. 从 [模块索引](docs/v/index/MODULES.md) 和 [API 索引](docs/v/index/API.md) 查看职责与规范接口。新能力通过现有类型端口和功能安装器接入。 [扩展手册](docs/v/reference/EXTENDING.md)
3. WorkWeb 使用原生 ES 模块，共享令牌，按 [组件规范](docs/v/design/WORKWEB_UI_COMPONENTS.md) 及 [内核接入合同](docs/v/reference/WORKWEB_INTEGRATION.md) 开发。
4. 测试使用隔离实例与默认离线的测试配置。开发中运行受影响专项，冻结候选时按发布矩阵补全。新增或删除仓库文件后再生索引。 [测试纪律](docs/v/reference/TESTING.md) · [进度台账](docs/v/STATUS.md)
5. `master` 是主分支，`v2` 用于集成开发。Gitee 为主仓，GitHub 同步同名分支。 [贡献指南](CONTRIBUTING.md) · [行为准则](CODE_OF_CONDUCT.md)

工程约束由守卫而非自觉保证：V2 四层依赖方向与唯一组装根、DDL 单一声明源、重复定义守卫、路径安全与摘要算法全仓单实现、已发布迁移逐字节不变。类型检查范围由脚本锁定，测试默认离线并对数据、设备与服务隔离注入。开发中运行受影响模块及调用方专项，冻结候选时按发布矩阵补全同源全量、包与原生环境回执，证据按源码、依赖、平台和产物归档。

[架构守卫](agent/tests/v2/core/test_v2_architecture.py) · [类型检查](docs/v/reference/TYPE_CHECKING.md) · [测试纪律](docs/v/reference/TESTING.md) · [打包合同](docs/v/reference/V2_PACKAGING.md) · [数据模型](docs/v/reference/DATA_MODEL.md) · [发布验收](docs/v/reference/ACCEPTANCE.md) · [CLI 与维护](deploy/v2/README.md)

![项目索引：职责模块、源码文件、API 与工具跳转（仓库历史演示）](docs/v/assets/project-index.png)

*截图展示项目索引的浏览方式。索引由 AST 扫描生成，可用 `uv run --no-sync python scripts/project_index.py --check` 核对当前结果。*

**核心文档导航**

- **用户手册**　[项目介绍](docs/README.md) · [QQ 部署](docs/v/reference/QQ_SETUP.md) · [B 站写入](docs/v/reference/BILIBILI_WRITING.md) · [安卓](docs/v/reference/ANDROID.md) · [桌面](docs/v/reference/DESKTOP.md) · [MCP](docs/v/reference/MCP.md) · [终端](docs/v/reference/TERMINAL.md)
- **设计合同**　[OWA](docs/v/reference/OMNIWEAVE.md) · [Agent 内核](docs/v/reference/KERNEL.md) · [数据模型](docs/v/reference/DATA_MODEL.md) · [上下文](docs/v/reference/PROMPT_CONTEXT.md) · [插件](docs/v/reference/CAPABILITY_PLUGINS.md) · [版本与更新](docs/v/reference/UPDATES.md)
- **工程与验收**　[运维](docs/v/reference/OPERATIONS.md) · [重构记录](docs/v/reference/V2_REFACTOR.md) · [验收](docs/v/reference/ACCEPTANCE.md) · [变更日志](CHANGELOG.md) · [安全策略](SECURITY.md)

---

## 七、如实边界（请务必阅读）

项目处于 **Alpha**。下列事实绑定各自候选、平台与范围。

- **Windows**　冻结候选的分段离线闸门通过，已验 Windows 用户服务的注册、启动、停止、重启、注销与保留数据。 [Windows 验收回执](docs/v/evidence/windows-final-followup-2026-12-11.json)
- **macOS arm64**　独立候选有原生 helper、TCC 授权闭环与 LaunchAgent 生命周期回执。公证、正式签名及干净机 Gatekeeper 仍待相应条件。 [Mac mini 回执](docs/v/MAC-MINI-FINAL-DELIVERY-2026-12-10.md)
- **Linux、容器和真实业务**　完成平台跳过补证与 WSLg 传输样例。正式原生 Linux 桌面／portal、容器运行、真实模型／账号／设备和生产签名按对应环境取证。 [剩余验证项](docs/v/evidence/windows-final-followup-2026-12-11.json)
- **稳定性**　本轮常驻稳定性已获所有者签收，原始采样、健康阈值与最终报告随证据归档。后续独立发布轮次采用连续 **24 小时**标准。 [所有者签收](docs/v/evidence/soak-owner-acceptance-2026-12-09.json) · [验收标准](docs/v/reference/ACCEPTANCE.md)

### 使用边界

- 模型流量由实例所选供应商、端点和授权决定。发送图像受单独的图像策略限制。
- QQ、B 站及其他第三方服务按其账户权限和平台条款使用。设备写入、发布、发送和其他高影响动作走受控审批与结果核查。
- 漏洞通过 [安全策略](SECURITY.md) 所列渠道报告。

---

## 八、许可与目录

项目以 [Apache-2.0](LICENSE) 许可证发布。

| 位置 | 职责 |
|---|---|
| [Python 产品](agent/README.md) | V2 领域、应用、适配器、组装、测试、依赖和产品脚本。 |
| [WorkWeb 功能目录](WorkWeb/ui/feature-directory.json) | `WorkWeb/ui/` 的工作台功能、页面和请求契约。 |
| [文档入口](docs/README.md) | 项目介绍、架构、交接、证据与开发参考。 |
| [安装与维护入口](deploy/v2/README.md) | 启动、独立安装、服务、升级和备份恢复。 |

详细目录规则见 [仓库结构](docs/v/reference/REPOSITORY_STRUCTURE.md)。

---

## 模块地图

版本检查、源码升级与故障恢复的使用说明见 [版本与更新](docs/v/reference/UPDATES.md)。

以职责模块为单位（与 `agent/src/omni/system/catalog/schema.py` 分类一致，由 `agent/tests/test_community_docs.py` 守卫防漂移）。
功能、源码和接口的可搜索索引见 [开发地图](docs/v/index/FEATURES.md) 与 [模块索引](docs/v/index/MODULES.md)。

### 平台与数据

| 模块 | 职责 | 文档 |
|---|---|---|
| `v2-adapters` | **V2 数据与平台适配** — 单库事务、迁移、平台 I/O 与受管 Worker | [架构](docs/v/reference/ARCHITECTURE.md) |
| `agent-directories` | **项目存储与 Agent 目录** — 全局与独立空间目录解析、CAS 配置、运维路径解析与用途索引 | [STORAGE, AGENT_STORAGE](docs/v/reference/STORAGE.md) |
| `updates` | **版本与升级事务** — Gitee 固定提交检查、源码预检、安装级维护与独立恢复 | [UPDATES](docs/v/reference/UPDATES.md) |
| `config` | **配置与路径契约** — 配置模型、加载与 RuntimePaths | [ARCHITECTURE](docs/v/reference/ARCHITECTURE.md) |
| `storage` | **记忆与运行账本兼容** — V1 历史存储与账本，V2 实例使用单一 `omni.db` | [OPERATIONS, RETRIEVAL](docs/v/reference/OPERATIONS.md) |
| `command-contracts` | **历史状态库与命令账本声明** — V1 `state.db` 表结构与迁移 | [TERMINAL](docs/v/reference/TERMINAL.md) |
| `platform` | **平台基础设施** — 服务、进程身份、配置写回、锁/原子文件、日志、doctor、备份与验收 | [OPERATIONS, ACCEPTANCE](docs/v/reference/OPERATIONS.md) |

### Web 接口

| 模块 | 职责 | 文档 |
|---|---|---|
| `v2-workbench` | **WorkWeb 工作台** — 主会话、Ticket、运行、审批、交付与设备面板 | [WorkWeb 组件规范](docs/v/design/WORKWEB_UI_COMPONENTS.md) |
| `http-storage` | **项目目录与文件管理** — 全局与 Agent 目录设置、运行与待重启路径、用途索引及当前空间公开文件区的有界浏览和人工上传 | [STORAGE, AGENT_STORAGE](docs/v/reference/STORAGE.md) |
| `http-updates` | **关于与更新 API** — 版本、通道、人工安装确认和持久进度 | [UPDATES](docs/v/reference/UPDATES.md) |
| `http-context` | **上下文设置与统计** — 设置中心的只读窗口统计、供应商缓存样本和带版本检查的配置保存 | [CONTEXT_SETTINGS, PROMPT_CONTEXT](docs/v/reference/CONTEXT_SETTINGS.md) |
| `http-sessions` | **会话与待办 API** — 会话选择、历史、状态和待办 | [PROJECT_INDEX](docs/v/reference/PROJECT_INDEX.md) |
| `http-conversation` | **对话与流式 API** — 普通/流式对话、显式运行入口 | [PROJECT_INDEX](docs/v/reference/PROJECT_INDEX.md) |
| `http-runs` | **运行与用量 API** — 运行查询、事件续读、协作取消和费用视图 | [PROJECT_INDEX](docs/v/reference/PROJECT_INDEX.md) |
| `http-memory` | **记忆与档案 API** — 事实、档案、常驻、review 和检索状态 | [PROJECT_INDEX](docs/v/reference/PROJECT_INDEX.md) |
| `http-skills` | **技能与审阅 API** — 技能编辑/修订/差异/回滚和待审阅状态，保留静态路由优先级 | [PROJECT_INDEX](docs/v/reference/PROJECT_INDEX.md) |
| `http-artifacts` | **产物 API** — 产物列表、指纹验证读取和清理，统一领域错误映射 | [PROJECT_INDEX](docs/v/reference/PROJECT_INDEX.md) |
| `http-approvals` | **审批 API** — 待批准事项和人工决定 | [ARCHITECTURE](docs/v/reference/ARCHITECTURE.md) |
| `http-mcp` | **MCP 管理 API** — 只读状态、显式发现、目录复核和重连 | [MCP](docs/v/reference/MCP.md) |
| `http-operations` | **服务与诊断 API** — 系统概览、doctor、备份、服务启停和日志 | [OPERATIONS](docs/v/reference/OPERATIONS.md) |
| `http-automation` | **调度与投递 API** — 任务创建/编辑/启停、历史和 outbox 人工处理 | [PROJECT_INDEX](docs/v/reference/PROJECT_INDEX.md) |
| `http-publications` | **发布草稿 API** — 草稿查询、乐观编辑和未知结果核查，不直接发布 | [BILIBILI_WRITING](docs/v/reference/BILIBILI_WRITING.md) |
| `http-capabilities` | **能力与诊断面板** — 被动诊断和能力汇总 | [OPERATIONS](docs/v/reference/OPERATIONS.md) |
| `http-android` | **安卓设备 API 与面板** — 按设备固定目标、配对归属的观察与受控应用操作 | [ANDROID](docs/v/reference/ANDROID.md) |
| `http-devices` | **桌面与安卓 API** — 窗口观察、设备树/锁帧、受观察约束的手动动作和 MJPEG | [ANDROID, DESKTOP](docs/v/reference/ANDROID.md) |
| `http-contracts` | **HTTP 请求契约** — 公共请求模型 | [PROJECT_INDEX](docs/v/reference/PROJECT_INDEX.md) |
| `http-market` | **市场 API（人设与插件）** — 社区源配置、人设卡与插件索引代理，以及插件的安装/激活/启停/卸载 | [PLUGIN_SYSTEM](docs/v/reference/PLUGIN_SYSTEM.md) |
| `http-routing` | **HTTP 路由装配** — 聚合注入 Runtime 的领域路由，由应用入口统一挂载 | [PROJECT_INDEX, REFACTORING](docs/v/reference/PROJECT_INDEX.md) |

### 内核与模型

| 模块 | 职责 | 文档 |
|---|---|---|
| `v2-domain` | **V2 领域合同** — 状态机、用例规则和 OWA 任务及授权合同 | [架构](docs/v/reference/ARCHITECTURE.md) |
| `v2-application` | **V2 应用服务** — 回合、持久队列、审批、取消与 OWA 编排 | [Agent 内核](docs/v/reference/KERNEL.md) |
| `v2-composition` | **V2 实例组装** — 同一实例的 CLI、WorkWeb 与功能安装器 | [能力插件](docs/v/reference/CAPABILITY_PLUGINS.md) |
| `assembly` | **运行时组装** — 唯一组装根，构造依赖并暴露 Runtime 门面 | [ARCHITECTURE, REPOSITORY_STRUCTURE](docs/v/reference/ARCHITECTURE.md) |
| `prompt-context` | **提示词与上下文** — 稳定系统前缀、回合上下文快照渲染与保留当前请求的摘要边界 | [PROMPT_CONTEXT, ARCHITECTURE](docs/v/reference/PROMPT_CONTEXT.md) |
| `engine` | **Agent 内核** — 回合、上下文、工具循环、取消、委派约束、review 与调度 | [ARCHITECTURE](docs/v/reference/ARCHITECTURE.md) |
| `models` | **模型网关与 embedding** — 模型路由、能力、重试、流式、预算与 embedding 传输 | [RETRIEVAL](docs/v/reference/RETRIEVAL.md) |
| `safety` | **审批与权限** — 风险分级、人工审批与无人值守拒绝 | [ARCHITECTURE](docs/v/reference/ARCHITECTURE.md) |

### 交互与终端

| 模块 | 职责 | 文档 |
|---|---|---|
| `terminal` | **内置终端** — ConPTY 后端、会话、会话池、WebSocket 四层 | [ARCHITECTURE, TERMINAL](docs/v/reference/ARCHITECTURE.md) |
| `workbench` | **项目与能力工作台** — 项目索引、API、已注册工具和扩展状态的只读 HTTP 适配 | [PROJECT_INDEX](docs/v/reference/PROJECT_INDEX.md) |
| `ui-shared` | **界面公共交互** — 统一导航、移动区域切换、有界请求、反馈和确认框 | [UI_QA](docs/v/reference/UI_QA.md) |
| `web-ui` | **Web 界面与身份** — 所有者鉴权、路由与 WorkWeb 静态资源 | [WorkWeb 接入](docs/v/reference/WORKWEB_INTEGRATION.md) |
| `cli` | **CLI 入口** — 终端对话命令与 Runtime 适配 | [HANDOFF](docs/v/HANDOFF.md) |
| `qq-channel` | **QQ 入口** — QQ 场景队列、事件去重和消息收发适配 | [QQ_SCENARIOS](docs/v/reference/QQ_SCENARIOS.md) |
| `heartbeat` | **心跳入口** — 定时领取、执行、投递与周期清理 | [OPERATIONS](docs/v/reference/OPERATIONS.md) |
| `channels` | **入口公共适配** — 入口生命周期和只读诊断/检索评测命令 | [OPERATIONS](docs/v/reference/OPERATIONS.md) |

### 工具能力

| 模块 | 职责 | 文档 |
|---|---|---|
| `command-jobs` | **后台命令任务** — 审批后的独立命令任务、状态仓储、有限日志、会话隔离与取消 | [TERMINAL](docs/v/reference/TERMINAL.md) |
| `personal` | **个人记忆工具** — 时钟、事实、档案、常驻、todo、摘要与手动整理各自独立 | [ARCHITECTURE](docs/v/reference/ARCHITECTURE.md) |
| `scheduling` | **调度工具** — 周期/一次性任务、编辑、依赖和执行查询 | [HANDOFF](docs/v/HANDOFF.md) |
| `delegation` | **委派工具** — 受父预算/权限/取消约束的子任务注册入口 | [ARCHITECTURE](docs/v/reference/ARCHITECTURE.md) |
| `system-tools` | **系统服务工具** — 状态查询和受审批的服务操作适配 | [OPERATIONS](docs/v/reference/OPERATIONS.md) |
| `shell` | **Agent shell 工具** — 只读命令语法、执行器、硬黑名单与人工确认命令 | [ARCHITECTURE](docs/v/reference/ARCHITECTURE.md) |
| `files` | **文件工具** — 允许根内的列表/搜索/读取/差异与受控写入回滚 | [ARCHITECTURE](docs/v/reference/ARCHITECTURE.md) |
| `web-fetch` | **网页读取工具** — 公开网页的目标网络、重定向、体积限制与正文提取 | [ARCHITECTURE](docs/v/reference/ARCHITECTURE.md) |
| `browser` | **浏览器工具** — Playwright 所有权、表单协议、观察与写预算 | [BILIBILI_WRITING](docs/v/reference/BILIBILI_WRITING.md) |
| `android` | **安卓工具** — ADB、防护、UI 树、观察令牌、锁帧和输入法 | [ANDROID](docs/v/reference/ANDROID.md) |
| `desktop` | **桌面工具** — Windows UIAutomation、窗口观察、租约与受控语义动作 | [DESKTOP](docs/v/reference/DESKTOP.md) |
| `bilibili` | **B站工具** — 读 API/转写及注入浏览器协议的草稿与受控写 | [BILIBILI_WRITING](docs/v/reference/BILIBILI_WRITING.md) |
| `storyboard` | **视频理解与分镜** — 切点检测、局部剪辑率格位分配、最锐帧、宫格与可寻址索引 | [VIDEO_UNDERSTANDING](docs/v/reference/VIDEO_UNDERSTANDING.md) |
| `qq-tools` | **QQ 工具** — OneBot 客户端与白名单内主动消息 | [QQ_SCENARIOS](docs/v/reference/QQ_SCENARIOS.md) |
| `toolkit` | **工具公共协议与兼容层** — Registry、ToolResult、SessionRef/RunRef、路径策略、截图协议及旧 import 薄转发 | [ARCHITECTURE](docs/v/reference/ARCHITECTURE.md) |

### 插件与扩展

| 模块 | 职责 | 文档 |
|---|---|---|
| `skills` | **技能工具** — 技能查询/创建/编辑/回滚与外来技能隔离安装入口 | [ARCHITECTURE](docs/v/reference/ARCHITECTURE.md) |
| `mcp` | **MCP 扩展适配** — stdio 与 Streamable HTTP 工具发现、授权、目录漂移复核与连接生命周期 | [MCP](docs/v/reference/MCP.md) |
| `community` | **插件社区** — 社区客户端、工具适配与独立分发服务器 | [PLUGIN_SYSTEM](docs/v/reference/PLUGIN_SYSTEM.md) |
| `plugins` | **插件宿主** — manifest、隔离校验、人工激活、插件注册与生命周期 | [PLUGIN_SYSTEM](docs/v/reference/PLUGIN_SYSTEM.md) |

### 开发与验证

| 模块 | 职责 | 文档 |
|---|---|---|
| `catalog` | **项目索引基础设施** — 只读 AST 扫描、分类和确定性文档生成 | [PROJECT_INDEX](docs/v/reference/PROJECT_INDEX.md) |
| `package` | **Python 包入口** — 安装包标识 | — |

---

<div align="center">

**在你的机器上感知、记忆和持续工作。**

欢迎 Star、试用和提交 Issue，尤其欢迎不同平台和设备环境下的使用反馈。

</div>
