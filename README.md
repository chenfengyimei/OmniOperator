# OmniOperator · 小鱼

**运行在本机的常驻个人 Agent，支持可追溯的多 Agent 协作与受控设备操作。**

[![License](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.12%2B-3776AB)](https://www.python.org/)
[![Status](https://img.shields.io/badge/status-alpha-orange)](docs/v/reference/ACCEPTANCE.md)

在 WorkWeb 发起任务、补充要求、审批操作并查收结果。小鱼通过同一个 V2 内核使用记忆、模型和本机能力，处理即时请求与定时任务。

[项目介绍](docs/README.md) · [快速开始](#快速开始) · [功能地图](docs/v/index/FEATURES.md) · [English](README.en.md)

## OmniWeave Architecture（OWA）

**OWA（全域智能体编织架构）是 OmniOperator 的持久多 Agent 协作架构。** 所有者在同一个主会话中提出目标、追加要求、查看进度和接收交付。Router 按任务关系组织 Worker，后台执行状态由 Ticket 保存，主会话仍可接收新输入。

| 组成 | 在一次任务中负责什么 |
| --- | --- |
| **主会话与 Router** | 理解目标、规划依赖、分派 Worker，汇总仍待确认的事项与最终结果。 |
| **Ticket 与 Worker** | Ticket 记录目标版本、任务关系和交付状态。研究、编码、核验、文档 Worker 在独立会话和工作区内推进，可并行或等待依赖。 |
| **持久邮箱与版本化产物** | Worker 在授权范围内定向问答、传阅产物及回执。任务和等待关系持久保存，重启后可按账本状态续接。 |
| **数字身体与执行授权** | Worker 按角色、执行授权（Mandate）和资源范围调用受管终端、浏览器、桌面或安卓。写操作走统一审批与回执，结果未知的动作进入核查。 |

例如，一项代码任务可以由不同 Worker 调研、生成补丁和独立核验。WorkWeb 在原会话回显工作进度、交付产物以及需要所有者决定的冲突。OWA 复用 V2 的队列、预算、审批和 `omni.db`，启用后对显式绑定的私有 Web 主会话编排。

[OWA 启用步骤](docs/README.md#启用-owa) · [现行实现](docs/v/reference/OMNIWEAVE.md) · [架构规格](docs/v/architecture/OMNIWEAVE-ARCHITECTURE-SPEC-V1.0.md)

## WorkWeb 与统一接口

WorkWeb 是当前唯一工作台，浏览器入口为 `/workweb/`。会话、Ticket、审批、运行事件、工程交付、开发队列、文件与媒体、技能、调度和设备都在同一工作台查看。WorkWeb 使用同源所有者 API `/api/v1`，`/openapi.json` 提供接口规范，运行事件流支持按游标续读。

WorkWeb 源码位于 `WorkWeb/ui/`。旧 V1/V2 界面存于 `web/archive/`，历史书签会转入 WorkWeb。 [功能目录](WorkWeb/ui/feature-directory.json) · [接口映射](docs/v/WORKWEB_API_MAP.md) · [界面归档记录](docs/v/WORKWEB_ARCHIVE.md)

## 快速开始

准备 [uv](https://docs.astral.sh/uv/) 与 Python 3.12+ 环境。首次从源码安装时按仓库锁文件准备依赖。

```sh
git clone --branch master https://gitee.com/chenfengloveyuri/OmniOperator.git
cd OmniOperator
uv sync --frozen
uv run --no-sync python -m omni serve --open-browser
```

Windows 完成依赖安装后也可双击 `start.bat`。访问 [本机 WorkWeb](http://127.0.0.1:8766/workweb/)，在设置中登记所用的模型及凭据。发行包使用 `omni-web --open-browser`。

按需启用浏览器能力可运行 `uv run --no-sync python -m playwright install chromium`。安卓、QQ 和其他能力的依赖与授权见[项目介绍](docs/README.md#能力与使用场景)。实例数据位于所选 `--home` 下的 `data/omni.db`。

[安装与恢复](docs/v/reference/V2_PACKAGING.md) · [版本与更新](docs/v/reference/UPDATES.md) · [运维与诊断](docs/v/reference/OPERATIONS.md)

## 平台与验收范围

项目处于 Alpha 阶段。冻结 Windows 候选通过了分段离线闸门，并有 Windows 用户服务、包内 WorkWeb 和升级恢复回执。macOS arm64 的原生专项、TCC 授权和 LaunchAgent 有独立回执。完整的原生 Linux 桌面、容器引擎、真实模型与渠道账号及设备、正式签名等验收按对应环境和发布候选记录。

[Windows 验收回执](docs/v/evidence/windows-final-followup-2026-12-11.json) · [macOS 验收回执](docs/v/MAC-MINI-FINAL-DELIVERY-2026-12-10.md) · [开发状态](docs/v/STATUS.md) · [发布验收标准](docs/v/reference/ACCEPTANCE.md)

## 开发与文档

`master` 是主分支，`v2` 用于日常开发集成。Gitee 是主仓，GitHub 同步同名分支。Python 产品和测试位于 `agent/`，V2 的领域、应用、适配器与组装层共用一个内核；WorkWeb、CLI 和已配置的通道在各自入口复用实例能力。

- **了解实现**　[V2 架构](docs/v/reference/ARCHITECTURE.md) · [Agent 内核](docs/v/reference/KERNEL.md) · [源码地图](docs/v/index/MODULES.md) · [API 索引](docs/v/index/API.md)
- **接手开发**　[开发交接](docs/v/HANDOFF.md) · [仓库结构](docs/v/reference/REPOSITORY_STRUCTURE.md) · [测试纪律](docs/v/reference/TESTING.md) · [贡献指南](CONTRIBUTING.md)
- **项目记录**　[变更日志](CHANGELOG.md) · [安全策略](SECURITY.md) · [行为准则](CODE_OF_CONDUCT.md)

## 许可与使用边界

项目采用 [Apache-2.0](LICENSE) 许可证。模型请求按供应商和本机实例设置发送，设备和账号权限由所有者配置。请遵守当地法律与所接入平台的服务条款。安全漏洞请通过[安全策略](SECURITY.md)所列渠道报告。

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
