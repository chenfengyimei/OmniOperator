# OmniOperator 项目介绍

OmniOperator（小鱼）是常驻本地的个人数字具身 Agent。它用 **OmniWeave Architecture（OWA，全域智能体编织架构）** 组织持续任务，通过 **WorkWeb** 统一会话、审批和交付，并在所有者授权的范围内使用记忆、文件、浏览器、终端、桌面和安卓设备。

[仓库 README 与快速开始](../README.md) · [English](../README.en.md) · [当前交接](v/HANDOFF.md)

## OWA 如何完成一项任务

用户从 WorkWeb 的私有主会话提出目标。Router 负责规划、分工与汇总，Worker 按依赖异步推进。原会话汇集可见进度、需要审批的动作和最终结果，执行细节可从 Ticket 追溯。

```text
主会话输入 → Thread / Ticket → Router 规划依赖
                                  ↓
            授权工作区与受管设备 ← Worker 执行
                                  ↕
                        持久邮箱与版本化产物
                                  ↓
                    核验回执 → 原主会话交付
```

- **Thread、Trigger 与 Ticket**　Thread 关联 Agent 与主会话，Trigger 记录受理来源，Ticket 持久保存目标版本与任务状态。所有者可以在原会话补充要求或取消执行。已验收的证据在满足授权与版本条件时可以复用。
- **Router 与独立 Worker**　Router 可编排研究、编码、核验和文档任务。Worker 有独立会话、工作区、角色与工具范围，按计划声明的依赖、预算、期限和权限运行。后台推进期间，所有者可继续在主会话输入和处理审批。
- **邮箱、产物与恢复**　授权 Worker 通过定向邮箱问答，发布、订阅和读取版本化产物。等待状态、回执和任务轮次持久保存。重启后根据租约与账本决定续接或核查，已知结果可从原回执读取。
- **受管能力与人工核查**　终端、浏览器、桌面和安卓通过统一的数字身体运行时（BodyRuntime）接入。执行前复核角色、Mandate、资源授权与观测，写动作按策略审批。结果未知时保留核查记录，避免重复执行。
- **工程任务与交付**　编码 Worker 可从授权仓库的固定基线创建隔离工作树并提交补丁候选。核验 Worker 在独立副本检查候选，交付列出变更文件、核验依据、冲突和待所有者决定项。最终交付回到原主会话。

[OWA 现行合同](v/reference/OMNIWEAVE.md) · [技术规格](v/architecture/OMNIWEAVE-ARCHITECTURE-SPEC-V1.0.md) · [工程协作场景测试](../agent/tests/v2/http/test_v2_omniweave_engineering_split.py)

### 启用 OWA

完成[源代码安装](../README.md#六环境要求与安装)后，可使用独立实例体验编排。在下面的示例中，实例目录为 `./temp/owa-demo`，WorkWeb 端口为 `8767`。

```sh
uv run --no-sync python -m omni --home ./temp/owa-demo serve --port 8767 --omniweave-mode enabled --open-browser
```

在 WorkWeb 配置模型后，打开一个私有 Web 会话，在编排条点击 **把当前会话设为主会话**。普通启动的默认模式为 `off`，`observe` 记录受理并继续普通 V2 回合，`enabled` 对显式选定的私有主会话启用 Router。 [运行模式与接口](v/reference/OMNIWEAVE.md)

## WorkWeb 工作台

WorkWeb 将主会话、Ticket、Worker 进度、待办、审批、运行详情、交付和开发队列放到同一工作区。文件管理、技能编辑、模型配置、Hooks、MCP、设备与运维面板通过同源的所有者 API 复用实例能力。`/openapi.json` 给出当前 HTTP 合同，`/api/v1` 提供业务路由和可续读的运行事件。

当前入口为 `/workweb/`，源码位于 `WorkWeb/ui/`，共享设计令牌位于 `web/ui/tokens.css`。发行包包含 WorkWeb，旧 V1/V2 界面归档到 `web/archive/`，旧书签统一转入现行工作台。

[功能目录](../WorkWeb/ui/feature-directory.json) · [前端与 API 映射](v/WORKWEB_API_MAP.md) · [WorkWeb 接入合同](v/reference/WORKWEB_INTEGRATION.md) · [入口与历史界面](v/WORKWEB_ARCHIVE.md)

## 能力与使用场景

当前 WorkWeb 功能目录 v38 登记 8 组、174 项。`reach` 记录实际入口类型，`availability` 记录平台、组件、账号和授权条件。内核工具、CLI 维护和平台适配从源码功能索引查看。 [全量功能目录](../WorkWeb/ui/feature-directory.json) · [源码功能索引](v/index/FEATURES.md)

| WorkWeb 功能组 | 登记数 | 主要入口和能力 |
|---|---:|---|
| **会话与协作** | 29 | 持久消息与流式运行，历史搜索、会话摘要、上下文和队列，主会话绑定、图片输入、澄清、目标修订、Ticket、委派、取消、产物与工程交付回读。 |
| **知识与人物** | 27 | 长期记忆与修订、遗忘与降权、语义相关性、来源文档、文本片段、派生索引、反思候选、人物账号、常驻文档、事件与人格成长。 |
| **文件与媒体** | 18 | 临时附件、附件固定和回读、媒体登记与作业、转写和字幕、分镜与抽帧、工作区文件工具、受管浏览器与视觉能力登记。 |
| **工具与扩展** | 24 | 技能创建、修订、停用与回滚，插件目录、导入授权和运行记录，MCP 服务与工具目录、授权、OAuth、健康状态及 Hooks。 |
| **渠道与自动化** | 24 | 周期与一次性计划、cron、历史、取消、QQ 和 B 站、投递渠道与结果、取消、重投、未知状态核查、OWA 主动规则。 |
| **设备与终端** | 16 | 安卓探测、观察、截图、手势、Unicode 输入、设备授权及恢复，桌面窗口、控件和观察，受管终端会话、输入审批、输出及关闭。 |
| **空间与设置** | 18 | Agent 空间、模型档案与预设、凭据核查、路由与档位、目录、人设、向量预设、提示词和上下文。 |
| **运维** | 18 | 实例健康、令牌轮换、所有者会话、日志与审计、用量、保留策略、维护作业、帮助、包安装、备份恢复、服务排空及权限探测。 |

V2 将模型和 HTTP 适配、平台资源、SQLite 持久化、能力提供者、运行审计、构建与部署装配进同一实例。工作区读写、受管浏览器和视觉子代理按具体工具合同提供。离线维护使用 `omni` 的 `doctor`、`installation`、`release`、`service`、`backup`、`restore`、`objects`、`indexes` 等子命令。V1 兼容运行时、社区插件和独立 QQ 命令从源码索引查阅。

浏览器需要 Playwright Chromium。安卓需要 ADB 和已授权设备，QQ 通道有配套 NapCat。图像、外部模型、浏览器、终端和账户可用范围取决于实例配置、平台与授权。 [安卓与设备](v/reference/ANDROID.md) · [桌面](v/reference/DESKTOP.md) · [媒体](v/reference/VIDEO_UNDERSTANDING.md) · [QQ 配置](v/reference/QQ_SETUP.md) · [B 站写操作](v/reference/BILIBILI_WRITING.md) · [MCP](v/reference/MCP.md) · [安装与维护](v/reference/V2_PACKAGING.md)

### 工程协作与长程运行

| 能力 | 已接入工程路径 |
|---|---|
| **交付证据（DEV-01）** | 从 Run 回读原始失败、后续检查、最终文件版本、核验范围与未决事项。 |
| **本地仓库工具（DEV-02）** | 确认 Git 基线和差异，使用隔离工作树、有界补丁和受管检查。 |
| **规划与恢复（DEV-03）** | 持久待办、目标修订、作业等待、可证的检查点续接和未知动作核查。 |
| **项目上下文（DEV-04）** | 记录目标、基线、文件、来源、检查与未决项，供后续会话按权限读取。 |
| **多 Agent 协作（DEV-05）** | OWA 分配研究、编码、核验和文档。核验副本复查对应补丁，相交路径进入候选与冲突列表。 |
| **扩展与 Hooks（DEV-06）** | 生命周期事件、工具授权、插件或 MCP 调用回执接入现有宿主。 |
| **执行隔离（DEV-07）** | 按运行合同选择和探测执行环境，保存实际范围与审计。 |
| **配对执行器（DEV-08）** | 经所有者配对后派发经授权的工程任务，记录目标执行器、状态与结果。 |
| **开发队列（DEV-09）** | 从工作区查看可执行、等待、需核查、已交付及待所有者接手的事项。 |

[工程任务范围](v/AGENT_ENGINEERING_PLAN.md) · [相应验证记录](v/evidence/dev-final-integration-2026-12-08.json) · [WorkWeb 交付与 Hooks 恢复记录](v/WORKWEB_ARCHIVE.md)

## Agent 内核与数据

OWA 通过能力安装器挂载到 V2 实例。普通回合与 Worker 都遵循统一的运行生命周期。

| 层 | 职责 |
|---|---|
| **domain** | 定义配置、Run 状态、工具、模型、动作、审批及 Ticket 与 Mandate 的领域合同。 |
| **application** | 受理、上下文装配、工具循环、自动调度、OWA 编排、预算、取消、恢复和交付。 |
| **adapters** | 实现所有者 HTTP 与 SSE、模型及通道传输，持久化、浏览器、终端和平台 I/O。 |
| **composition** | 组装实例与 CLI／Web 入口，安装类型化提供者，管理启动、排空、资源回收和关闭。 |

一次请求先登记消息、Run、队列和来源，再捕获模型、工具范围与上下文。工具执行时检查审批、租约和资源，核验阶段按真实回执记录完成范围。实例以一个 `omni.db` 保存会话、队列、租约、授权、用量和交付，WorkWeb 提供顺着会话、运行和动作回读的入口。

[分层与组装](v/reference/ARCHITECTURE.md) · [Agent 内核](v/reference/KERNEL.md) · [数据模型](v/reference/DATA_MODEL.md) · [能力安装器](v/reference/CAPABILITY_PLUGINS.md)

## 当前验证范围

项目处于 **Alpha** 阶段。Windows 冻结候选通过分段离线闸门，已有独立安装、升级恢复和用户服务生命周期回执。macOS arm64 原生专项、TCC 授权与 LaunchAgent 运行记录对应 Mac 候选。原生 Linux 桌面、容器、真实模型与业务账号及设备、正式签名按对应环境继续取证。发布和平台结论以具体候选的回执为准。

[Windows 验收回执](v/evidence/windows-final-followup-2026-12-11.json) · [macOS 验收回执](v/MAC-MINI-FINAL-DELIVERY-2026-12-10.md) · [状态台账](v/STATUS.md) · [验收标准](v/reference/ACCEPTANCE.md)

## 代码与开发入口

`master` 是项目主分支，`v2` 用于日常开发集成。Python 产品在 `agent/`，工作台在 `WorkWeb/ui/`，安装与检查入口在 `scripts/` 和 `agent/scripts/`。新贡献从开发交接和功能索引查找对应实现、接口及测试。

[开发交接](v/HANDOFF.md) · [功能地图](v/index/FEATURES.md) · [源码地图](v/index/MODULES.md) · [API 索引](v/index/API.md) · [贡献指南](../CONTRIBUTING.md)
