<h1 align="center">OmniOperator · 小鱼</h1>

<div align="center">

**常驻本地的数字具身智能体 · OmniWeave 全域智能体编织架构（OWA）**

一个主会话，指挥一支有身体、有记忆、有节律、有边界的持久团队。

[![License](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.12%2B-3776AB)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/platform-Windows%20%C2%B7%20macOS%20%C2%B7%20Linux-0078D6)](#十环境要求与安装)
[![OWA](https://img.shields.io/badge/architecture-OmniWeave-8A2BE2)](docs/v/architecture/OMNIWEAVE-ARCHITECTURE-SPEC-V1.0.md)
[![Status](https://img.shields.io/badge/release-1.0.0-brightgreen)](docs/v/reference/ACCEPTANCE.md)

</div>

Windows 安装依赖后双击 `start.bat` 打开 WorkWeb：会话、任务编排、工具审批、运行记录、设备与交付结果都在同一个工作台。

[项目介绍](docs/README.md) · [OWA 架构](#一omniweave-architectureowa) · [能力矩阵](#九能力矩阵) · [环境与安装](#十环境要求与安装) · [English](README.en.md)

---

## 一、OmniWeave Architecture（OWA）

**把「一个助手」变成「一支团队」。**

今天绝大多数 Agent 的形态是**一次对话**：一个模型、一个上下文、一条工具链。任务一旦超出单个回合的容量——
要查资料、要写代码、要独立验证、要写文档、还要操作真实设备——就只能靠人不断复述、拼接、等待，
关掉页面，一切归零。

**OWA 的答案不是「更大的上下文」，而是把协作本身做成一个持久系统。**

你只面对一个主会话。Router 理解意图、规划、调度、交付；多个角色化 Worker 在后台并行或按依赖推进；
它们通过持久邮箱与版本化产物互通，按授权调用数字身体；任务状态由 Ticket 承载，
跨回合、跨重启、跨目标修订都不丢失。

> 这不是提示词层面的「多智能体角色扮演」，而是一套有准入校验、有不可变授权快照、有事务账本、
> 有恢复语义的**运行时架构**。模型的提案不产生权限，权限只由代码裁决。

### 1. 四个平面，一个入口

```text
你 ── 一个主会话 ──▶ Router                                    【控制平面】
                     │  意图 → 计划 → 准入 → 调度 → 归约 → 交付
                     ▼
                  Ticket ── 持久任务 · 目标版本 · 不可变授权快照
                     │
      ┌──────────────┼──────────────┬──────────────┐
      ▼              ▼              ▼              ▼
  Research        Coding      Verification   Documentation      【执行平面】
      └───── 定向邮箱 · 版本化产物 · 依赖通知 ─────┘
                     │  按授权调用
                     ▼
      桌面 · 浏览器 · 终端 · Android                            【数字身体平面】
                     │  物理资源租约独占 · 逐次人工审批
                     ▼
      动作 · 审批 · 费用 · 投递 · 审计                           【状态平面】
                     │  单一 omni.db，共享事务
                     ▼
            主会话一次性最终交付
```

- **控制平面**：Router、计划准入、任务状态归约、完成核验与 Watchdog。
- **执行平面**：沿用内核的 Run 循环与单一调度器；每个 Worker 在自己的内部会话里执行。
- **数字身体平面**：以统一接口包装本机与远端受管环境，执行已批准的真实动作。
- **状态平面**：一个业务库、一套事务、一份审计。任务、运行、动作、费用、投递各有权威账本。

### 2. 一个会话就是全部入口，而且永不失联

你不需要创建 Worker、不需要管理会话、不需要理解执行分工。界面自动展示任务与审批，
内部会话、Worker 正文与私有报告在公开列表、详情和搜索中**一律不可见**。

更关键的是：**后台再忙，主会话始终可用。** Router 提交计划后立即让出执行位；
实例容量为四时为控制回合保留一个执行位，三个 Worker 满载时你依然可以追加需求、读取状态、取消任务。
容量降到一时串行轮转，状态读取仍然可用。

### 3. Ticket：任务是持久的业务对象，不是一次调用

Ticket 承载目标、授权、依赖、等待与结论，拥有完整状态机：

| 状态族 | 含义 |
|---|---|
| `queued` / `running` | 已受理、正在规划执行或安全清理 |
| `waiting_dependency` / `waiting_peer` / `waiting_input` | 等上游验收、等具名回复、等你补充 |
| `waiting_external` / `waiting_approval` | 等设备与受管作业、等原生审批 |
| `blocked_unknown` | 外部结果未决——**不猜测、不重放，等你核查** |
| `paused` / `cancelling` | 只在安全点成立；清理完成前不释放归属 |
| `completed` / `partial` / `failed` / `cancelled` | 终态带当前目标版本的结论与证据 |

**目标可以修订，而不必推倒重来。** 你在原会话选中一个已规划的任务、带上当前目标版本发送补充要求，
系统在同一事务里登记新目标、新授权、旧工作取消与审批撤回；只有受影响的任务重新规划，
已验收的结果可以显式沿用（`reuse`），未受影响的证据继续有效。同一个任务最多保存 64 个连续目标版本，
旧版结论保留可审计关联，交付按当前版本归约。

### 4. 角色化 Worker 与权限交集

四种版本化 Profile 决定 Worker 能做什么、交付什么：

| Profile | 能力范围 | 交付形式 |
|---|---|---|
| **Research** | 工作区只读检索 | 证据引用、局限与待确认项 |
| **Coding** | 工作区读写 + 仓库工具 + 四类数字身体 | 补丁或版本引用，以及自检结果 |
| **Verification** | 工作区只读 + 仓库状态与差异 | 独立检查、可重现命令、覆盖版本 |
| **Documentation** | 工作区读写 + 仓库工具 + 四类数字身体 | 文档版本、所覆盖依赖与缺口 |

权限不是提示词，而是**四重交集**，在计划准入、Run 捕获、模型调用前、工具派发前与数据读取时逐次复核：

```text
可派发范围 = 当前 Agent 策略
           ∩ 根 Mandate 与执行 Mandate（不可变、版本化的授权快照）
           ∩ Worker Profile 与本轮能力捕获
           ∩ 目标数字身体与物理资源租约
```

Mandate 固定主会话、所有者、目标摘要、策略与历史代次、工具规格与读写风险、预算与期限（根期限默认 24 小时）。
**授权到期后，连已经批准的动作也会被拦下**；权限缩小立即禁止新派发，安全清理继续进行。

Worker 的隔离是结构性的：独立内部会话、私有工作区 `owa-workspaces/<run_id>`，
默认不注入所有者的全局私有记忆与技能提示，不继承扩展、MCP 与技能目录，也不能再向下委派。
模型花费、调用次数、逐次批准、动作回执与资源清理全部沿用内核账本。

### 5. 双向协作：定向邮箱与版本化产物

Worker 之间不是「群聊」，而是**有范围、有授权、有因果约束的定向通信**：

- `request_peer` 只能发给同一根 Ticket 中被授权的对端；只有**实际收到原请求**的对端可以 `reply_peer`。
- 同键同载荷复用原回执，异载荷返回冲突；首个终态回复关闭请求；重复回信与迟到回信不污染任务。
- 计划依赖与阻塞请求**合并查环**，发现环即拒绝并保留原状态。
- 请求带期限（默认 5 分钟，且受双端 Mandate 约束），到期给请求方写入**可接续**的超时结果，而不是永久挂死。
- 依赖闸门把未关闭的对等请求计为未就绪：回复或超时落定前，下游不领取、交付不归约。

产物是**不可变、版本化、按读者授权**的共享对象：`publish_artifact` 只发布给获准读者的子集并核对当前版本，
`subscribe_artifacts` 控制后续通知，`read_shared` 在读取前后双重核对同根、双方目标版本、来源与共享授权。
所有者可以撤回某个读者对某个版本的访问；来源被擦除后产物立即退出投影；通用对象列表与下载入口排除 OWA 私有对象。
消息可携带最多 16 条证据引用，**实际投递前在同一事务逐条复核**——撤权、被替代或来源擦除的引用不再携带名称、ID 或哈希。

### 6. 工程分工：私有副本、补丁指纹、独立核验、冲突交人裁决

这是 OWA 最「硬」的一段：多个 Agent 改同一个仓库，而**不碰你的工作区**。

1. 计划为编码/文档任务声明仓库基线（本会话所选工作区的 git 修订）。
2. 平台在私有目录创建固定参数的 detached linked worktree——模型只看到自己的工作副本。
3. 核验任务用 `verifies` 绑定待验补丁，在**同基线的独立副本**上逐一应用，记录 `applied` / `conflicts`。
4. 每次尝试结束幂等采集补丁指纹与变更文件，连同有界补丁文本持久化——**重启后仍可归约**。
5. 交付归约产出补丁候选、冲突路径、依赖失败与待所有者决定项。

**同一基线上变更路径相交的两个候选，保留为独立候选，不自动合并、不覆盖**，
冲突路径与裁决项明确交给你。核验只有在自己的副本实际应用了该候选、存在独立读取/差异检查且运行成功时才计为通过。
目标修订可以沿用已验收的编码结果，其补丁候选保留原指纹与第 N 版核验回执。

### 7. 数字身体：一个物理资源，只有一个写者

四类受管环境通过统一接口接入（`capabilities` / `health` / `execute` / `observe` / `cancel` / `quiescent`）：

| 数字身体 | 接入路径 | 租约冲突范围 |
|---|---|---|
| **桌面**（Windows / macOS / Linux） | 平台端口 + 原生执行体（UIAutomation / ScreenCaptureKit / X11 与 Wayland portal） | 物理用户桌面或输入会话 |
| **浏览器** | 专用受管浏览器 worker（Playwright） | 浏览器档案/上下文与当前写目标 |
| **终端** | 受管终端后端，会话行本身就是执行回执 | 受管进程或工作树的解析根 |
| **Android** | ADB 受管后端 + 逐设备授权 | 设备序列的规范化身份与输入/输入法会话 |

两个 Worker 争抢同一部手机或同一个桌面输入时，**只有一个有效写者**。设备失联时等待原因可见；
恢复前必须核对新观测、授权与原执行者已静默。回执丢失会形成未决动作，
账本门会拦下第二个已批准的写者（fail-closed，零设备效果），直到独立核查决议后才恢复派发。

远端身体走**显式配对**：双向身份认证、最短权限凭证、只接收注册过的能力；
派发封包携带动作 ID、参数指纹、许可引用、租约、fence、身体代次与截止时间，
远端按请求键识别重投，**权威业务库始终留在控制端**。

### 8. 崩溃、未知与 Watchdog

OWA 的恢复语义覆盖每一个可能断开的边界：受理落盘后、入队后、领取后、领取到模型调用之间、
报告与邮箱确认前后。

- 尚未派发且无外部意图的领取可回到待处理；已结算的外部动作**从记录回执续接，不重复执行**。
- 旧执行者不能用过期 fence 结算新分配；重启沿用同一 Ticket 与 Worker 会话。
- 结果未知一律进入人工核查，**零自动重放**；未决副作用阻塞相应任务与交付。
- Watchdog 以固定周期扫描读侧状态，用进度水位、有效事件、已核验产物与重复判据区分「活跃 / 等待 / 卡住」，
  只对已证实未派发或可安全重复的临时失败限次重试，并跳过仍在清理或有未核查副作用的工作。
- 受管长作业有稳定 `job_id`、参数指纹、进度、取消与终态回执；等待期间让出可安全释放的资源，
  取消或结算后到达的旧执行者受领取代次约束。

### 9. 外部触发与主动节律

`Source → Trigger → Thread → Ticket` 把外部世界接进同一个任务家族：
身份校验、作用域与大小限制、去重、可信关联查找、订阅匹配，全部是确定性准入。
相同稳定键且指纹相同的重投返回原回执；不同指纹的重投记录冲突并**禁止变更既有事件**。
多条有效 Trigger 可以推进同一个 Ticket，补充上下文按订阅范围续接。

主动规则有 `off` / `observe` / `auto` 三档，与 OWA 本身的启用状态独立。
外部自动源接管时，根 Mandate **收紧为只读**：按写标志过滤工具目录，写动作与长作业一律排除；
同一次调度出现只由一条路径派发一次。

### 10. 一次且可核验的交付

每个目标版本只保留**一个**最终交付回执。收尾回合复核必需 Worker、可消费邮箱、动作/计费/投递账本、
核验任务的授权读取回执与产物内容摘要，并在提交前同一事务重验当前目标、证据范围与租约，
把结果归约为**完成 / 部分完成 / 未完成**。未知结果保留原核查流程；
交付消息、Run 终态与回执原子写入，修订前的版次继续留在审计账本。

失败、欠缺与取消作为明确结论呈现——**不是「看起来完成了」**。

### 11. 三档开关，旧合同不变

| 模式 | 行为 |
|---|---|
| `off`（默认） | 完全沿用普通回合，不启动任何 OWA Worker |
| `observe` | 记录受理、来源与载荷指纹，零 Worker；旧回执保持原决定 |
| `enabled` | Router 接入**显式选定**的私有主会话，计划准入并派发 Worker（`dispatch` 兼容同一行为） |

```sh
uv run --no-sync python -m omni --home ./temp/owa-demo serve --port 8767 --omniweave-mode enabled --open-browser
```

在 WorkWeb 配置模型后打开一个私有 Web 会话，在编排条点击 **把当前会话设为主会话**。
旧委派入口、会话与事件流、所有者鉴权与 HTTP 202 回执全部保持兼容；未选定的会话与其他入口继续走普通回合。

**默认边界**（全部在运行时独立于模型输出强制执行）：每根 Ticket 至多 8 个任务、3 个同时活动 Worker、
根期限 24 小时、目标版本至多 64 版、每根每版本 16 条定向请求、单发件者 4 条未关闭、因果深度 4 层、
每根每目标版本 32 次产物发布、单对象至多 16 KiB UTF-8 文本。

[启用步骤](docs/README.md#启用-owa) · [OWA 技术规格 V1.0](docs/v/architecture/OMNIWEAVE-ARCHITECTURE-SPEC-V1.0.md) ·
[现行运行合同](docs/v/reference/OMNIWEAVE.md) · [内核合同](docs/v/reference/KERNEL.md) ·
[工程协作场景测试](agent/tests/v2/http/test_v2_omniweave_engineering_split.py)

---

## 二、数字具身：身体、感官、记忆、节律、边界

真正的智能从来不是「会说」，而是**在世界里做事**。OmniOperator 把观察、记忆、定时与行动放进同一个常驻实例：

| 维度 | 传统助手 | OmniOperator |
|---|---|---|
| **身体**（效应器） | 只能输出文本 | Windows / macOS / Linux 桌面、Playwright 浏览器、ADB 安卓、受管终端与文件工作区 |
| **感官**（观察） | 无 | 截图、UI 树、MJPEG 实时画面、网页正文、终端输出、视频转写与分镜——**先看见，再动手** |
| **协作**（分工） | 单回合单上下文 | OWA：一个主会话 + 持久 Ticket + 角色化 Worker + 定向邮箱与版本化产物 |
| **记忆**（连续性） | 每次从零开始 | 六层记忆：逐字全量 → 分层整理 → 人物卡 → 事实与来源检索，另有学习、反思与人格成长 |
| **节律**（主动性） | 你说它才动 | 心跳与 cron、依赖链、掉线补投、外部 Trigger 订阅——你不叫它，它也知道该干什么 |
| **边界**（可信） | 靠模型自觉 | 确定性安全内核：权限交集、逐次审批、fail-closed、灾难级硬黑名单——**写死在代码里** |

例如在同一实例里读取获授权的 B 站公开内容、把摘要保存为事实、再安排定时提醒：
会话、任务运行、费用和投递分别有回执，可回到工作台查看。
WorkWeb、命令行、QQ 与心跳通过**同一实例**使用内核、记忆与权限。

---

## 三、先看见，再动手：观察—决策—执行—复核

「让 AI 点一下按钮」听起来简单，做起来全是坑：点的那一刻界面已经变了、两台设备坐标互串、
进程被杀在发送中途——消息到底发出去没有？

OmniOperator 的答案是：**给每一次动作绑定一次观察，动作必须携带观察令牌。**

```text
观察（截图 / UI 树 / 设备树）
   ↓  生成 obs=<id> 令牌，绑定当时的界面快照
决策（模型选择要点的元素）
   ↓  必须带着这个令牌回来
执行（锁帧，禁止动画/滚动干扰）
   ↓  执行前复核：界面还是那个界面吗？
复核（不一致 → 拒绝执行，重新观察）
   ↓  执行后强制复检：真的变了吗？
```

旧的令牌永远不会点到新的元素；不带观察令牌的点击直接拒绝。
安卓区分只读实时预览与可用于操作的锁帧，切换设备时重取观察；桌面按窗口和会话归属检查执行范围；
浏览器持有对应会话的所有权。**同一时刻，只有一个「手」在动**。
OWA 把这条纪律扩展到多 Worker：物理资源租约独占，未知结果 fail-closed。

![安卓应用控制台：观察令牌、锁帧坐标、元素与手势、白名单应用、UI 树预览](docs/v/assets/android-control.png)

*仓库演示图。画面中的设备处于未连接状态，展示观察与操作区布局。现行安卓面板由 WorkWeb 提供。*

这不是模型能力的胜利，是**工程约束的胜利**：让不可靠的模型，在可靠的骨架里工作。
[安卓观察与动作](docs/v/reference/ANDROID.md) · [桌面观察与动作](docs/v/reference/DESKTOP.md) · [统一执行合同](docs/v/reference/ARCHITECTURE.md)

---

## 四、确定性安全内核与跨进程账本

开源个人 Agent 的第一问题是「它会不会乱来」。本项目的立场是：**安全不能是提示词，必须是拦不住的代码。**

| 机制 | 硬约束 |
|---|---|
| **写动作逐次审批** | 每个写工具绑定真实目标、观察、参数指纹与授权代次；派发前与实际消费时各复核一次 |
| **权限交集** | 策略 ∩ Mandate ∩ Profile 与本轮捕获 ∩ 身体与资源租约；撤权立即禁止新派发 |
| **命令与工作区限制** | 核对允许根、命令规格、审计范围与执行环境；灾难级命令受固定策略拒绝，**人工确认也不执行** |
| **无人值守 fail-closed** | 定时与外部自动触发默认只读；审批器缺省即拒绝——不是「尽量安全」，是「默认关闭」 |
| **结果未知永不重试** | 派发后失联的写操作标记 `unknown`，保留原回执与待核查原因，**禁止自动重发** |
| **执行隔离不回退** | 声明需要 OS 隔离的能力绝不交给宿主适配器；无容器引擎时如实返回不可用 |
| **内容是数据，不是指令** | 网页、记忆、Worker 报告里写着「忽略之前的指令」也没用，权限只由代码裁决 |
| **白名单 fail-closed** | 空白名单 = 拒绝所有人；群聊不注入个人档案与常驻记忆 |
| **图像、凭据与来源保护** | 图像发送按模型与图像授权决定；凭据受专门存储管理，日志与诊断按规则脱敏，模型只拿到能力引用 |

V1 兼容工具仍保有 `SAFE` / `CONFIRM` / `DANGEROUS` 风险声明；当前 V2 的所有者接口、内核与业务适配器按各自合同执行鉴权与逐次复核。

账本同样不靠自觉：

- **至多一次领取**：条件更新的 `rowcount == 1` 才算「我拿到了这个任务」，多进程抢任务不会重复执行；同请求键及载荷复用已有回执，冲突留在可审计的错误链。
- **微美元整数记账**：金额一律整数微美元——浮点累加会在几十万次调用后账不平，而账不平的预算等于没有预算。
- **未知不是 0**：`cost_micro = NULL` 表示「算不出来」，`0` 表示「确定免费」，两者绝不混用。
- **预留—结算**：每次模型调用先按输入估算 + 输出上界预留，事后按供应商真实用量结算；每日、根任务与单次预算硬拦截。
- **完成核验**：运行成功、检查通过与最终文件版本各有证据；动作回执、工具结果、补丁与内容指纹可从同一 Run 回查。

完整契约（会话并发、至多一次领取、浏览器单线程所有权、文件域边界、产物归属）见
[架构权威](docs/v/reference/ARCHITECTURE.md)，由架构测试强制执行。 [内核核验与恢复](docs/v/reference/KERNEL.md) · [单库数据模型](docs/v/reference/DATA_MODEL.md)

---

## 五、六层记忆与持续学习

上下文窗口是有限的，人的一生是无限的。解决方案不是「更大的窗口」，而是**分层**：

| 层 | 记忆单元 | 存什么 | 设计要点 |
|---|---|---|---|
| **M1** | 原始对话 | 每一句原文与附件关系 | 按会话搜索与分页精确读取，**永不整库进上下文** |
| **M2** | 会话与过程全量 | 对话 + 工具调用、结果、审批、回执 | 用于排查「它到底做了什么」，原始对象按需回读 |
| **M3–M5** | 分层整理 | 日 / 周 / 月笔记与持续整理 | V2 提供会话摘要、跨会话接手摘要、持久来源与后台整理 |
| **M6** | 核心人物 | 人物卡：档案、常驻记忆、事件 | owner 是全库唯一一等人物，支持账号绑定与人格成长 |
| **知识语料** | 事实与来源文档 | 来源、摘录、事实候选、关系、修订 | 查阅来源、审批、撤销、降权、遗忘与索引传播 |
| **上下文注入** | 当轮快照 | 固定提示前缀、获准工具、关键目标与最近工具组 | 冻结快照保证缓存命中，按窗口压缩与保留 |

分工明确：全量记忆负责「不丢」，整理笔记负责「可读」，人物卡负责「懂人」，事实语料负责「查得到」。
V2 的来源文档提供全文索引与可配置的本地 ONNX 向量索引，派生结果绑定源修订、模型包与索引版本；
兼容检索使用 FTS5 与 sqlite-vec，可通过本机回环 Ollama 或配置的 embedding 接口构建向量并做 **RRF 融合**。
异步索引、删除联动、模型版本隔离、失败自动回退关键词检索。命中强化只参与排序、不做入场券，
并带冷却窗口防止「越提越重要」的正反馈。

记忆还会**自己成长**：回合结束后异步复盘提出记忆与技能候选（引用本轮原话、来源擦除即失效），
所有者在评审批次里采纳/拒绝/撤销；反思信笺、人格成长派生视图、重复事实整理与记忆衰减都有独立入口与修订历史。
跨会话接手有**带来源的项目上下文**：目标版本、仓库基线、已确认决策、已改文件、最后有效检查与未决项，
压缩时保留原目标与约束锚点，撤权、换代、擦除或遗忘即失效。

![设置中心「小鱼大脑」：人设编辑与预设（仓库演示数据截图）](docs/v/assets/hub.png)

*仓库设置中心演示图。当前 WorkWeb 的设置入口以现行功能目录为准。*
[数据模型](docs/v/reference/DATA_MODEL.md) · [提示词与上下文](docs/v/reference/PROMPT_CONTEXT.md) · [检索手册](docs/v/reference/RETRIEVAL.md)

---

## 六、自主节律与多入口

一个常驻的数字存在必须有自己的时间感：

- **cron 调度**：每日、每周、一次性与自定义计划，显式 IANA 时区（含 DST 缺口与重复时刻处理）、运行历史、启停与取消。
- **任务链**：`context_from` 绑定**具体成功 run**，带新鲜度上限——上游失败或过期就停，不吃馊数据。
- **并行上限**：库内原子计数；运行中再次到期合并，不覆盖旧令牌、不在内存里无限排队。
- **掉线补投**：通道掉线时结果进持久 outbox，恢复后按回执补投，多次失败成死信；未知状态进入核查。
- **记忆整理**：心跳周期把对话压成分层笔记，关机不丢、幂等可重试。
- **容量让出**：等待审批、澄清或依赖的运行不占用所有者并发，独立任务可以先交付。
- **可控触发**：基于来源与作用域的 OWA 规则、受控通知、取消与续接；注册规则与派发结果写入持久回执。

WorkWeb、CLI、QQ 与心跳共享同一实例账本；OWA 的外部 Trigger 订阅让同一任务家族可以被多条来源持续推进。
[场景与投递](docs/v/reference/QQ_SCENARIOS.md) · [后台学习](docs/v/reference/KERNEL.md#后台学习)

---

## 七、可扩展边界：插件、技能、MCP、Hooks、隔离与远端

能力可以扩展，**权限不能越界**：

- **插件系统**：manifest 与包指纹校验 → 隔离区落盘（**绝不执行包内任何脚本**）→ 人工激活 → 命名空间注册；能力提供者经组装层登记，工具快照关联具体配置修订。
- **技能系统**：内容指纹 CAS 写入、历史/差异/回滚（回滚产生新修订）、外来技能包隔离安装 + 逐文件哈希复核。
- **MCP 扩展**：stdio 与 Streamable HTTP 渐进发现，**目录漂移按新指纹复核并撤权**，远程 OAuth 由所有者显式发起，调用记录与健康可查。
- **Hooks**：`tool.before_dispatch` / `action.settled` / `run.end` 三个时点的声明式订阅，
  guard 可在派发前收紧权限，观察型失败记录后继续；去重键、递归深度与处理器耗时都有上限，支持试运行与回滚。
- **任务级绑定**：工程任务按任务键冻结已审阅的技能修订、插件快照与 MCP 授权，预览与派发前复核，撤权即拒绝派发。
- **执行隔离**：`trusted_host` / `os_isolated` 明示边界；容器后端固定镜像、只读输入、独立输出、无网络、
  非 root、能力裁剪与资源限额；无引擎时如实返回不可用而**不回退宿主**。
- **已配对远程机器**：所有者显式配对与能力发现、共享密钥双向互验、断开/重连/撤销/轮换；
  断连先查原动作——未见则重投、已完成取原回执、未知进入核查，**不重复外部写入**。
- **生态与兼容**：历史 V1 的插件社区客户端与参考分发服务仍可查阅，发布用内容哈希去重、指纹不符拒绝分发。

[扩展手册](docs/v/reference/EXTENDING.md) · [插件与类型端口](docs/v/reference/CAPABILITY_PLUGINS.md) · [MCP 配置](docs/v/reference/MCP.md)

---

## 八、WorkWeb 工作台

**WorkWeb 是现行唯一工作台**：无构建、原生 ES 模块、统一设计令牌与组件规范。
左侧导航是**主会话、Worker、进展、任务、审批、工具文件、上下文**，
功能目录按八组组织：会话与协作、知识与人物、文件与媒体、工具与扩展、渠道与自动化、设备与终端、空间与设置、运维。
`/openapi.json` 公布接口规范，运行事件使用 SSE 并支持按游标续读。

与 OWA 直接相关的原生入口：

- **主会话编排条**：把当前私有会话设为主会话、查看启用状态，在输入栏选中已规划任务并带当前目标版本追加要求。
- **Ticket 历史 / Ticket 任务**：公开任务详情、目标版本提示、依赖与等待原因，
  以及**交付阶段**三行记账（受理 / Worker 发布 / 最终交付），部分交付与未登记如实警告。
- **作业详情与幂等取消**：阶段、回执、目标已换代、待核查不重放。
- **动作核查**：待核查分页、详情快照、结论 + 必填依据、证据历史；原始 unknown 与核查结论分开显示。
- **进展页**：运行快照与事件流、工程交付证据、**开发队列**（交付 / 等待 / 运行 / 计划内审批 / 意外接管）、
  媒体、投递、能力报告、指标与诊断、安卓设备、所有者终端、桌面能力、QQ 与 B站通道、Hooks 生命周期与回执。

页面和面板位于 `WorkWeb/ui/`，共享设计令牌位于 `web/ui/tokens.css`，旧 V1/V2 界面归档在 `web/archive/`，
历史书签统一转入 `/workweb/`。直接 wheel 与 sdist 转 wheel 都校验包内界面资源。

<p align="center">
  <img src="docs/v/assets/workbench.png" alt="OmniOperator 工作台演示，显示会话、工具调用过程和侧边能力面板" width="100%">
</p>

*仓库工作台演示图，展示会话和工具调用记录。当前安装入口为 WorkWeb。*

[WorkWeb 功能目录](WorkWeb/ui/feature-directory.json) · [接口映射](docs/v/WORKWEB_API_MAP.md) · [接入合同](docs/v/reference/WORKWEB_INTEGRATION.md) · [入口与历史界面](docs/v/WORKWEB_ARCHIVE.md)

---

## 九、能力矩阵

| 能力域 | 具体实现 |
|---|---|
| **OWA 编排** | 单主会话 Router、持久 Ticket 与目标修订、四类 Profile、Mandate 权限交集、定向邮箱、版本化产物与订阅、依赖归约、Watchdog、受管长作业、外部 Trigger 与主动规则、一次性最终交付。 [OmniWeave](docs/v/reference/OMNIWEAVE.md) |
| **工程交付** | 私有 git worktree 副本、补丁指纹与变更文件、独立核验副本逐补丁应用、冲突与待裁决项、交付证据（检查命令/退出码/先红后绿）、持久计划与故障恢复、项目上下文接手、开发队列。 [工程任务范围](docs/v/AGENT_ENGINEERING_PLAN.md) |
| **Agent 内核** | 工具循环、待办、运行事件、取消、受限委派、检查点与有界恢复、持久摘要与压缩、结束前核验、后台学习与评测采集。 [内核](docs/v/reference/KERNEL.md) |
| **模型、上下文与预算** | 模型档案与切换、端点探测、流式传输、能力档位路由（chat/retrieval/agent）、工具发现、缓存与窗口统计、模型回退、费用预留结算、配置与授权快照。 [上下文设置](docs/v/reference/CONTEXT_SETTINGS.md) |
| **记忆、来源与人物** | 六层记忆、事实来源与修订、人物档案与账号、人设与人格成长、遗忘与降权、反思候选、记忆衰减与重复整理、可重建全文与向量索引。 [数据模型](docs/v/reference/DATA_MODEL.md) |
| **文件、对象与产物** | Agent 空间与目录范围、临时附件与固定、上传下载、读取搜索差异、按版本写入与回滚、对象指纹与维护。 [存储与工作区](docs/v/reference/STORAGE.md) |
| **本机与网页** | 仓库状态/差异/工作树/补丁应用、只读 shell 白名单与人工确认命令、受管终端、公开网页抓取、浏览器长页偏移续读。 [终端](docs/v/reference/TERMINAL.md) |
| **数字身体** | Windows / macOS / Linux 原生桌面（观察令牌、窗口租约、后台语义动作）、Playwright 浏览器所有权与写预算、ADB 安卓（锁帧坐标、设备互斥、焦点核验、输入法恢复、MJPEG 实时画面）。 [桌面](docs/v/reference/DESKTOP.md) · [安卓](docs/v/reference/ANDROID.md) |
| **媒体与视觉** | 本地素材登记与处理作业、转写与字幕、抽帧与分镜（切点检测、最锐帧、宫格与可寻址索引）、图像对象与引用、视觉授权与受管视觉子代理。 [视频理解](docs/v/reference/VIDEO_UNDERSTANDING.md) |
| **调度与通道** | cron 编辑/时区/成功运行依赖/并行限制、持久 outbox 与回执、QQ 场景隔离与白名单、B站读四件套与受控写草稿。 [QQ 部署](docs/v/reference/QQ_SETUP.md) · [B站读写合同](docs/v/reference/BILIBILI_WRITING.md) |
| **扩展与隔离** | 插件 manifest/隔离/人工激活、命名空间注册、社区客户端与参考服务器、MCP 漂移撤权与 OAuth、三时点 Hooks、任务级绑定、OS 隔离执行、已配对远程机器。 [扩展](docs/v/reference/EXTENDING.md) |
| **身份、凭据与核查** | 所有者令牌与轮换、Agent 空间、工具授权、审批记录、凭据版本、活动会话、外部动作核验与审计。 [WorkWeb 身份与请求合同](docs/v/reference/WORKWEB_INTEGRATION.md) |
| **运维与交付验证** | 进程身份与有界关闭、只读 doctor、备份恢复、保留裁剪与审计预览、日志轮转、单库迁移与隔离安装、版本切换与跨 schema 回滚护栏、源码与接口索引、架构守卫与平台回执。 [运维](docs/v/reference/OPERATIONS.md) · [打包与维护](docs/v/reference/V2_PACKAGING.md) |
| **历史兼容** | 保留 V1 兼容运行时、旧 CLI、社区插件与独立 `omni-qq` 命令；旧 Web 入口转入现行 WorkWeb。 [兼容规则](docs/v/reference/ARCHITECTURE.md#3-v1-兼容规则) |

在 WorkWeb 使用「全部功能」浏览可用入口。历史交互 CLI 的 `/new`、`/list`、`/use <id>`、`/switch <model>`、
`/model`、`/mode`、`/doctor`、`/help`、`/quit` 属于兼容客户端；现行 V2 命令可从 `python -m omni --help` 查看。

---

## 十、环境要求与安装

### 环境要求

| 项 | 要求或验证范围 | 说明 |
|---|---|---|
| **Windows x64** | 主集成平台 | 已有冻结候选分段闸门、WorkWeb、安装升级与 Windows 用户服务回执 |
| **macOS arm64** | 原生专项平台 | 已记录 helper、TCC 与 LaunchAgent 回执；正式签名、公证与干净机 Gatekeeper 按发布轮次验证 |
| **Linux** | 已接入平台适配 | 有 WSL2 平台补证与 WSLg X11／Wayland 样例；原生桌面会话、portal 与用户服务有独立验收入口 |
| **Python 与依赖** | Python 3.12+、[uv](https://docs.astral.sh/uv/) | 不用手动装 Python，uv 按锁文件准备；安装也支持锁定的本地 wheel 包 |
| **模型** | 本机模型服务或云端供应商 | 启动 WorkWeb、查看设置与离线维护可先完成；真实运行取决于已启用模型、凭据、端点与预算 |
| **磁盘与网络** | 约 1.5 GB、可访问 PyPI | 依赖 + 可选 Chromium；模型请求另需能访问你所配的供应商 |

**可选组件**（按需，缺了只少一项能力，不影响启动）：

| 能力 | 需要什么 |
|---|---|
| 浏览器 / B站 | Playwright Chromium（一条命令，见下） |
| 安卓控制 | ADB + 已授权设备 + 按需配置的输入法（[安卓手册](docs/v/reference/ANDROID.md)） |
| QQ 通道 | 已配置的 NapCat／OneBot、账号授权与白名单（[QQ 部署](docs/v/reference/QQ_SETUP.md)） |
| 语义检索 | `vectors` 可选依赖与本地已审阅向量束，或本机 Ollama / 云端 embedding（[检索手册](docs/v/reference/RETRIEVAL.md)） |
| 语音转写 | `asr` 可选依赖与本地模型（[媒体与分镜](docs/v/reference/VIDEO_UNDERSTANDING.md)） |
| Windows 终端 | `terminal` 可选依赖（ConPTY） |
| Linux 桌面 | `desktop-linux` / `desktop-wayland` 可选依赖与真实图形会话 |

### 平台与原生能力

跨平台不是「同一份 Python 到处跑」：每个平台都有自己的原生执行体、权限模型与服务注册方式。

| 平台 | 桌面与输入 | 服务与生命周期 |
|---|---|---|
| **Windows** | 原生 UIAutomation 观察与语义动作、窗口租约、前台控制；ConPTY 受管终端 | 用户任务注册、进程身份与有界关闭 |
| **macOS** | 同源 arm64 Swift helper（辅助功能、动作、截图、焦点与输入监视），ScreenCaptureKit 截图，严格签名与 TCC 授权/撤权/恢复 | LaunchAgent 用户域服务，锁屏安全降级与解锁恢复 |
| **Linux** | X11 与 Wayland portal（PipeWire、EIS、资源租约）、AT-SPI 观察、evdev/udev 输入 | systemd 用户服务，真实图形会话下验证 |

原生 helper 不打开业务库；构建与部署身份覆盖全部规定源码，更换路径需重新生成候选。
各平台的实际启用范围以 [验收合同](docs/v/reference/ACCEPTANCE.md) 与 [开发状态](docs/v/STATUS.md) 为准。

### 从源码安装

```sh
# ① 安装 uv（Windows 可用 winget install --id=astral-sh.uv -e）
# ② 克隆主分支并安装依赖
git clone --branch master https://gitee.com/chenfengloveyuri/OmniOperator.git
cd OmniOperator
uv sync --frozen

# ③ 按需安装浏览器内核
uv run --no-sync python -m playwright install chromium
```

`uv sync --frozen` 用于准备新检出的环境；已有环境日常运行用 `--no-sync`，服务运行期间保留其正在使用的环境。

### 启动

```sh
uv run --no-sync python -m omni serve --open-browser
```

默认入口是 [本机 WorkWeb](http://127.0.0.1:8766/workweb/)，根路径自动跳转。Windows 可用 `start.bat` 或
`scripts/start.ps1`；发行包提供 `omni-web --open-browser`。打开后在设置里登记模型、端点与凭据。
使用 `--home` 选择实例目录，实例数据位于该目录的 `data/omni.db`。

如要体验 OWA，用独立的 `--home ./temp/owa-demo` 和不同端口启动 `serve --omniweave-mode enabled`，
再在 WorkWeb 的编排条把私有 Web 会话设为主会话。 [完整启用命令](docs/README.md#启用-owa) ·
[安装与维护](docs/v/reference/V2_PACKAGING.md) · [版本与更新](docs/v/reference/UPDATES.md)

### 装完先自检

```sh
uv run --no-sync python -m omni --home ./temp/omni-check init
uv run --no-sync python -m omni --home ./temp/omni-check doctor
```

需要备份时，从离线实例执行 `python -m omni --home <实例目录> backup <新备份目录>`；恢复使用经过校验的备份与新目录。
[备份、恢复与安装流程](docs/v/reference/V2_PACKAGING.md)

### 常见问题

| 现象 | 怎么核对 |
|---|---|
| `uv sync` 报文件锁 / `os error 32` | 工作台或心跳正在运行，`.venv` 入口被占用。先停服务再装；日常运行一律加 `--no-sync` |
| Windows 启动后浏览器未打开 | 查看 `http://127.0.0.1:8766/workweb/`、实例日志与端口 |
| 模型无响应、额度或鉴权错误 | 在设置探测端点，核对当前模型、凭据范围与预算 |
| QQ 收不到请求 | 检查 NapCat、账号会话、白名单、目标场景与投递记录 |
| 安卓读不到设备 | 检查 `adb devices`、USB 调试授权、目标设备与输入法 |
| 数据库报告忙 | 查看实例占用与锁诊断，待占用释放后再运行离线维护 |
| OWA 没有编排 | 默认 `off`；需以 `--omniweave-mode enabled` 启动并在编排条显式选定私有主会话 |

### 配置要点

- **模型与人设**：在 WorkWeb 的「空间与设置」维护模型档案、密钥、路由、人设预设与上下文策略。
- **设备与通道**：按设备授权、桌面权限、QQ 白名单与 B 站账号范围配置。 [安卓](docs/v/reference/ANDROID.md) · [桌面](docs/v/reference/DESKTOP.md) · [QQ](docs/v/reference/QQ_SETUP.md) · [B站](docs/v/reference/BILIBILI_WRITING.md)
- **工具与数据**：在 Agent 空间配置目录、工具、技能、MCP 服务与插件授权，用对应实例路径管理数据、备份与迁移。 [MCP](docs/v/reference/MCP.md) · [Agent 存储](docs/v/reference/AGENT_STORAGE.md)

---

## 十一、开发者入口

1. 先读 [HANDOFF](docs/v/HANDOFF.md)（交接入口与平台坑），再读
   [架构权威](docs/v/reference/ARCHITECTURE.md)（分层与组装根唯一，由架构测试强制）。
2. 接手 OWA 从 [技术规格 V1.0](docs/v/architecture/OMNIWEAVE-ARCHITECTURE-SPEC-V1.0.md) 与
   [现行运行合同](docs/v/reference/OMNIWEAVE.md) 读起；内核恢复、核验与学习见 [KERNEL](docs/v/reference/KERNEL.md)。
3. 从 [功能开发地图](docs/v/index/FEATURES.md)、[模块索引](docs/v/index/MODULES.md) 与 [API 索引](docs/v/index/API.md)
   找到功能用例、适配器、界面与测试；新能力通过现有类型端口和功能安装器接入。 [扩展手册](docs/v/reference/EXTENDING.md) · [能力插件](docs/v/reference/CAPABILITY_PLUGINS.md)
4. WorkWeb 使用原生 ES 模块与共享令牌，按 [组件规范](docs/v/design/WORKWEB_UI_COMPONENTS.md) 与
   [接入合同](docs/v/reference/WORKWEB_INTEGRATION.md) 开发；新增或删除仓库文件后再生索引。
5. 进度与证据以 [开发状态](docs/v/STATUS.md) 台账为准；`master` 是主分支，`v2` 用于集成开发，Gitee 为主仓、GitHub 同步同名分支。
   [贡献指南](CONTRIBUTING.md) · [行为准则](CODE_OF_CONDUCT.md)

工程约束由守卫而非自觉保证：V2 四层依赖方向与唯一组装根、DDL 单一声明源、重复定义守卫、
路径安全与摘要算法全仓单实现、已发布迁移逐字节不变。类型检查范围由脚本锁定，测试默认离线并对数据、设备与服务隔离注入。
开发中运行受影响模块及调用方专项，冻结候选时按发布矩阵补全同源全量、包与原生环境回执。

[架构守卫](agent/tests/v2/core/test_v2_architecture.py) · [类型检查](docs/v/reference/TYPE_CHECKING.md) · [测试纪律](docs/v/reference/TESTING.md) · [打包合同](docs/v/reference/V2_PACKAGING.md) · [发布验收](docs/v/reference/ACCEPTANCE.md) · [CLI 与维护](deploy/v2/README.md)

![项目索引：职责模块、源码文件、API 与工具跳转（仓库历史演示）](docs/v/assets/project-index.png)

*截图展示项目索引的浏览方式。索引由 AST 扫描生成，可用 `uv run --no-sync python scripts/project_index.py --check` 核对当前结果。*

**核心文档导航**

- **用户手册**：[项目介绍](docs/README.md) · [环境与安装](#十环境要求与安装) · [QQ 部署](docs/v/reference/QQ_SETUP.md) · [QQ 场景](docs/v/reference/QQ_SCENARIOS.md) ·
  [B站写入](docs/v/reference/BILIBILI_WRITING.md) · [安卓](docs/v/reference/ANDROID.md) · [桌面](docs/v/reference/DESKTOP.md) ·
  [终端](docs/v/reference/TERMINAL.md) · [MCP](docs/v/reference/MCP.md) · [检索](docs/v/reference/RETRIEVAL.md) · [媒体与分镜](docs/v/reference/VIDEO_UNDERSTANDING.md)
- **设计合同**：[OWA 规格](docs/v/architecture/OMNIWEAVE-ARCHITECTURE-SPEC-V1.0.md) · [OWA 运行合同](docs/v/reference/OMNIWEAVE.md) · [架构](docs/v/reference/ARCHITECTURE.md) ·
  [内核](docs/v/reference/KERNEL.md) · [数据模型](docs/v/reference/DATA_MODEL.md) · [上下文](docs/v/reference/PROMPT_CONTEXT.md) ·
  [插件](docs/v/reference/CAPABILITY_PLUGINS.md) · [版本与更新](docs/v/reference/UPDATES.md)
- **工程与验收**：[运维](docs/v/reference/OPERATIONS.md) · [重构记录](docs/v/reference/V2_REFACTOR.md) · [验收](docs/v/reference/ACCEPTANCE.md) ·
  [开发状态](docs/v/STATUS.md) · [变更日志](CHANGELOG.md) · [安全策略](SECURITY.md)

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

## 边界与现状（请务必阅读）

当前对外发行版为 **1.1.0**（2026-12-18 按现有条件发布，tag `v1.1.0` 指向候选 `8c7ec4d8`）。24h 按 owner waiver 记录（1439 样本/86,394.5 s/0 失败、report 仍 `duration_below_24h` 不标 passed）；桌面 capture/assess 因本机无交互桌面 env-blocked，现有分段回执中 remaining 3 个并行 UI flaky（串行全过）与 native capture 1 失败；官方 1.0.0 原工件、真实模型/账号设备、容器与签名仍缺。详见 [release evidence](docs/v/evidence/release-1.1.0-2026-12-18.json) 与 [发布门缺口清单](docs/v/RELEASE_1.1_GATE_GAPS.md)。
主线功能与内核开发已收口，下列事实各自绑定候选、平台与范围。
发布回执见 [release-1.1.0-2026-12-18.json](docs/v/evidence/release-1.1.0-2026-12-18.json) 与 [release-1.0.0-2026-12-11.json](docs/v/evidence/release-1.0.0-2026-12-11.json)，长期优化与迭代总计划见 [ROADMAP.md](docs/v/ROADMAP.md)（2026-12 执行记录见 [ITERATION_LOG_2026-12.md](docs/v/ITERATION_LOG_2026-12.md)），文档入口与权威索引见 [DOC_INDEX.md](docs/v/DOC_INDEX.md)。

- **Windows**：冻结候选的分段离线闸门通过，已验 Windows 用户服务的注册、启动、停止、重启、注销与保留数据，
  独立安装、升级与备份恢复有候选回执。 [Windows 验收回执](docs/v/evidence/windows-final-followup-2026-12-11.json)
- **macOS arm64**：独立候选有原生 helper、TCC 授权闭环与 LaunchAgent 生命周期回执；
  公证、正式签名及干净机 Gatekeeper 仍待相应条件。 [Mac mini 回执](docs/v/MAC-MINI-FINAL-DELIVERY-2026-12-10.md)
- **Linux、容器与真实业务**：已完成平台跳过补证与 WSLg 传输样例；正式原生 Linux 桌面／portal、容器运行、
  真实模型／账号／设备与生产签名按对应环境取证。 [剩余验证项](docs/v/evidence/windows-final-followup-2026-12-11.json)
- **稳定性**：本轮常驻稳定性已获所有者签收，原始采样、健康阈值与最终报告随证据归档；
  后续独立发布轮次采用连续 **24 小时**标准。 [所有者签收](docs/v/evidence/soak-owner-acceptance-2026-12-09.json) · [验收标准](docs/v/reference/ACCEPTANCE.md)
- **不属于已验证交付**：通用桌面接管（不承诺对所有软件后台不抢焦点）、视频上传、未启用平台的身体能力。
  逐项状态以 [开发状态](docs/v/STATUS.md) 为准。

> **本地运行不表示模型请求不出机**：模型流量由实例所选供应商、端点与授权决定。
> 发送图像受单独的图像策略限制；未获授权时模型「看不到图」并如实说明，不假装看过。

### 使用边界

- QQ、B站及其他第三方服务按其账户权限与平台条款使用，存在**账号冻结、限制等风控风险**，后果由使用者自行承担；
  请用小号试水，本项目不担保账号安全。
- 拟人延迟、写预算、人工审批是降低风险的设计，**不是**绕过风控的承诺。设备写入、发布、发送与其他高影响动作
  走受控审批与结果核查；无人值守场景一律 fail-closed，请保持这些默认值。
- OWA 默认 `off`；启用后也只对你显式选定的私有主会话生效。多 Worker 并行会放大模型费用，请设置预算与期限。
- 本项目面向个人本地使用与学习研究；请遵守所在地区法律与各平台服务条款。

安全漏洞请按 [SECURITY](SECURITY.md) 的渠道报告，勿在公开 issue 讨论细节。

---

## 许可与目录

项目以 [Apache-2.0](LICENSE) 许可证发布。

| 位置 | 职责 |
|---|---|
| [Python 产品](agent/README.md) | V2 领域、应用、适配器、组装、测试、依赖和产品脚本 |
| [WorkWeb 功能目录](WorkWeb/ui/feature-directory.json) | `WorkWeb/ui/` 的工作台功能、页面和请求契约 |
| [文档入口](docs/README.md) | 项目介绍、架构、交接、证据与开发参考 |
| [安装与维护入口](deploy/v2/README.md) | 启动、独立安装、服务、升级和备份恢复 |

详细目录规则见 [仓库结构](docs/v/reference/REPOSITORY_STRUCTURE.md)，历史界面归档见 [WORKWEB_ARCHIVE](docs/v/WORKWEB_ARCHIVE.md)。

---

<div align="center">

**它不是在回答问题，它是在你的世界里活着——而且不止一个「它」。**

如果这个方向对你有价值，欢迎 Star、试用、提 Issue，尤其是真机与真实账号环境下的问题反馈。

</div>