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

完成[源代码安装](../README.md#快速开始)后，可使用独立实例体验编排。在下面的示例中，实例目录为 `./temp/owa-demo`，WorkWeb 端口为 `8767`。

```sh
uv run --no-sync python -m omni --home ./temp/owa-demo serve --port 8767 --omniweave-mode enabled --open-browser
```

在 WorkWeb 配置模型后，打开一个私有 Web 会话，在编排条点击 **把当前会话设为主会话**。普通启动的默认模式为 `off`，`observe` 记录受理并继续普通 V2 回合，`enabled` 对显式选定的私有主会话启用 Router。 [运行模式与接口](v/reference/OMNIWEAVE.md)

## WorkWeb 工作台

WorkWeb 将主会话、Ticket、Worker 进度、待办、审批、运行详情、交付和开发队列放到同一工作区。文件管理、技能编辑、模型配置、Hooks、MCP、设备与运维面板通过同源的所有者 API 复用实例能力。`/openapi.json` 给出当前 HTTP 合同，`/api/v1` 提供业务路由和可续读的运行事件。

当前入口为 `/workweb/`，源码位于 `WorkWeb/ui/`，共享设计令牌位于 `web/ui/tokens.css`。发行包包含 WorkWeb，旧 V1/V2 界面归档到 `web/archive/`，旧书签统一转入现行工作台。

[功能目录](../WorkWeb/ui/feature-directory.json) · [前端与 API 映射](v/WORKWEB_API_MAP.md) · [WorkWeb 接入合同](v/reference/WORKWEB_INTEGRATION.md) · [入口与历史界面](v/WORKWEB_ARCHIVE.md)

## 能力与使用场景

| 能力域 | 当前可操作的内容 |
| --- | --- |
| **Agent 运行** | 回合与工具循环、能力路由、上下文快照、流式事件、批准与取消、模型用量及预算、交付与未知动作核查。 [Agent 内核](v/reference/KERNEL.md) |
| **记忆与技能** | 会话历史、人设与档案、事实与知识检索、上下文管理、技能历史与回滚。 [检索](v/reference/RETRIEVAL.md) · [上下文设置](v/reference/CONTEXT_SETTINGS.md) · [扩展手册](v/reference/EXTENDING.md) |
| **工程与本机工具** | 文件工作区和有界修改、Git 副本与补丁核验、受管命令与终端、Playwright 浏览器和公开网页读取。 [WorkWeb 功能地图](v/index/FEATURES.md) · [终端](v/reference/TERMINAL.md) |
| **设备与媒体** | 平台桌面观察与受控动作、ADB 安卓观察与交互、视频转写和分镜。 [桌面](v/reference/DESKTOP.md) · [安卓](v/reference/ANDROID.md) · [视频理解](v/reference/VIDEO_UNDERSTANDING.md) |
| **主动任务与通道** | 周期及一次性任务、审批与投递回执、QQ 通道和 B 站阅读及草稿。 [QQ 配置](v/reference/QQ_SETUP.md) · [B 站写操作](v/reference/BILIBILI_WRITING.md) |
| **能力扩展与运维** | MCP（stdio、Streamable HTTP）与插件、诊断、备份和恢复、独立安装及服务生命周期。 [MCP](v/reference/MCP.md) · [插件](v/reference/CAPABILITY_PLUGINS.md) · [安装与维护](v/reference/V2_PACKAGING.md) |

可用能力取决于运行平台、组件、实例范围和授权。浏览器使用 Playwright Chromium，安卓需要 ADB 和已授权设备，QQ 通道需按部署手册配套 NapCat，模型可配置本机服务或云端供应商。

## Agent 内核与数据

OWA 通过能力安装器挂载到 V2 实例。领域层定义状态和合同，应用层编排回合与工作，适配器处理 HTTP、数据库和平台 I/O，组装层负责装配与关闭。实例用一个 `omni.db` 保存会话、Run、队列、租约、审批、用量和交付回执。受管动作使用同一授权与回执链，工具调用可在 WorkWeb 回读。

[分层与组装](v/reference/ARCHITECTURE.md) · [数据模型](v/reference/DATA_MODEL.md) · [能力安装器](v/reference/CAPABILITY_PLUGINS.md)

## 当前验证范围

项目处于 **Alpha** 阶段。Windows 冻结候选通过分段离线闸门，已有独立安装、升级恢复和用户服务生命周期回执。macOS arm64 原生专项、TCC 授权与 LaunchAgent 运行记录对应 Mac 候选。原生 Linux 桌面、容器、真实模型与业务账号及设备、正式签名按对应环境继续取证。发布和平台结论以具体候选的回执为准。

[Windows 验收回执](v/evidence/windows-final-followup-2026-12-11.json) · [macOS 验收回执](v/MAC-MINI-FINAL-DELIVERY-2026-12-10.md) · [状态台账](v/STATUS.md) · [验收标准](v/reference/ACCEPTANCE.md)

## 代码与开发入口

`master` 是项目主分支，`v2` 用于日常开发集成。Python 产品在 `agent/`，工作台在 `WorkWeb/ui/`，安装与检查入口在 `scripts/` 和 `agent/scripts/`。新贡献从开发交接和功能索引查找对应实现、接口及测试。

[开发交接](v/HANDOFF.md) · [功能地图](v/index/FEATURES.md) · [源码地图](v/index/MODULES.md) · [API 索引](v/index/API.md) · [贡献指南](../CONTRIBUTING.md)
