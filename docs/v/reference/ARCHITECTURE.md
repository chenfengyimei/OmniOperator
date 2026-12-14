# OmniOperator 架构权威

本文规定当前职责、依赖和组装边界；当前进度见 [HANDOFF](../HANDOFF.md)，目录规则见 [仓库结构](REPOSITORY_STRUCTURE.md)。

## OWA 在 V2 中的装配

OmniWeave Architecture（OWA）将主会话 Router、Worker、Ticket 与交付作为 V2 功能装配。领域层定义角色、计划与授权合同，应用层编排与归约状态，持久化适配器在同一 `omni.db` 保存任务、邮箱、产物和回执。WorkWeb 通过实例的所有者接口查看进度、发起审批和读取交付。任务领取、预算结算、取消与未知结果核查继续使用统一内核。

[OWA 运行合同](OMNIWEAVE.md) · [功能安装器](../../../agent/src/omni/composition/features/omniweave.py) · [应用服务](../../../agent/src/omni/application/omniweave.py)

## 1. V2 四层

| 层 | 职责 | 允许依赖 |
|---|---|---|
| domain | 纯领域规则、合同、状态与校验 | domain；不执行 I/O |
| application | 用例、端口、审批、预算、任务与生命周期编排 | domain、application |
| adapters | 持久化、HTTP、模型、平台和受管 worker 适配 | 前述三层 |
| composition | 实例、CLI/Web 组装与关闭 | 四层 |

V2 不导入 V1 运行时；数据库访问只在 `adapters/persistence`。组装根在 composition，HTTP 通过应用用例访问业务，不自行组装另一套内核。

### 开发者从哪里开始

从[功能地图](../index/FEATURES.md)按需求选入口。一个简单用例可以只有一个 `application/<feature>.py`。有独立的业务规则时放进 `domain/`，增加外部系统或数据库时按需接入相应适配器，由 `composition/instance.py` 或对应命令的组装根注入资源。拆包跟随实际职责与调用方。

| 在哪里改 | 改什么 | 同批核对 |
|---|---|---|
| `adapters/http.py` | 应用创建、认证、请求大小、错误映射和路由装配 | 真实 OpenAPI、认证、错误回执 |
| `adapters/http_routes/<feature>.py` | 功能专用 HTTP 输入与处理函数。QQ、B 站与桌面各自维护入口 | 使用同一所有者鉴权路由。固定路径先于同方法的动态路径，核对静态路由与工作台 |
| `adapters/persistence/`、`adapters/platform/`、`adapters/workers/` | 事务与迁移、平台实现、受管进程和协议 | 检查资源归属、调用方和关闭路径 |
| `adapters/extensions/` | 读取包、校验指纹与运行已授权代码 | 版本升级、旧授权失效与宿主回收 |
| `application/capabilities.py`、`composition/capabilities.py` | 能力插件合同、工具快照及内建提供者组装 | 插件与工具名、所有者入口、回合权限和关闭归属 |
| `composition/model_providers.py`、`composition/channel_providers.py`、`composition/platform_providers.py` | 模型、渠道和平台的类型端口绑定与资源登记 | 合同兼容、注入优先级、部分启动失败回收 |
| `composition/features/catalog.py`、`composition/features/<feature>.py` | 登记功能安装器、工具和 HTTP。调度与 QQ 在内核准备后启动后台任务 | 服务只有一份实例，资源有明确关闭方。核对启动顺序、鉴权和调用方 |
| `composition/commands/<feature>.py`、`composition/cli.py` | 将离线 CLI 参数与执行回调登记到同一命令目录 | 核对原有帮助、审批参数、退出码和平台业务回执 |
| `WorkWeb/ui/`、`agent/tests/v2/` | 按功能维护 WorkWeb 页面，在现有测试分组验证 | 同一批更新功能导航、对应接口和测试 |

把稳定的入口登记在 [features.json](../features.json)。共享大文件用 `路径#类.方法`、`路径#函数.内部函数` 或唯一的组装绑定，由 AST 生成行号。模块或文件改名时同时更新导入、严格类型清单、测试和导航，再生成索引。业务登记规则见 [业务功能登记与启动顺序](CAPABILITY_PLUGINS.md#业务功能登记与启动顺序)，迁移范围见 [业务插件化迁移](../PLUGIN_MIGRATION.md)。V1、V2 与共享文件的明细见 [源码地图](../index/MODULES.md)。新增技能或工具的授权流程见 [扩展手册](EXTENDING.md)。

## 2. 业务与平台约束

- 内核统一负责执行、授权、预算、持久状态和恢复。外围能力通过可信代码登记到已有类型端口。工具层包括实例随附的插件和按回合授权绑定的提供者。[能力插件组装](CAPABILITY_PLUGINS.md)
- 单一 `omni.db` 与共享事务、来源/授权、审批、预算和恢复链是业务真值；目录整理不增建状态库或迁移数据。
- 写动作绑定观察和逐次许可；许可按 Agent 审批档位执行（manual 逐次人工批准，auto 自动批准且保留有界授权窗口，full 常驻自动批准）。可能已派发而后验不明时保持 unknown，不自动重发；独立样例状态不改写生产回执。
- 取消等待不丢弃实际任务、辅助进程、描述符、锁或释放义务；实际清理完成前不释放归属。
- 原生代码留固定 worker 资源位置，辅助程序不打开业务库。构建和部署身份覆盖全部规定的源码；更换路径后需重新生成候选，旧证据仅属于原版本。
- 平台 Python 实现分 desktop、services、releases、runtime，Linux 桌面实现位于 desktop/linux；包导入不探测平台、申请权限或启动进程。
- WorkWeb 是唯一工作台，页面和业务面板归 `WorkWeb/ui/`，公共设计令牌归 `web/ui/tokens.css`。发行包收录 WorkWeb 与显式登记的共享资源。V1/V2 界面源码归 `web/archive/`，历史书签转入 WorkWeb。 [归档记录](../WORKWEB_ARCHIVE.md)

领域细节按 [V2 合同与平台导航](../HANDOFF.md)读取，历史实现过程见 [整理前架构快照](https://gitee.com/chenfengloveyuri/OmniOperator/blob/3f6594ebd307dfd3d7f64be7b21c83a36b938fb5/docs/history/pre-layout-2026-11-18/ARCHITECTURE.md)。

## 3. V1 兼容规则

`core/channels/tools/memory/llm/safety/plugins/system` 与 `bootstrap.py` 继续支持历史数据和非 Web 兼容命令。旧浏览器启动器的 Python 入口转发至 WorkWeb。V1 的分层和组装约束见 [V1 详细架构](https://gitee.com/chenfengloveyuri/OmniOperator/blob/3f6594ebd307dfd3d7f64be7b21c83a36b938fb5/docs/v1/ARCHITECTURE.md)。

## 4. 守卫与新增能力

V2 依赖方向由 `test_v2_architecture.py` 守卫，V1 由 `test_arch.py` 守卫。按职责层实现新能力，接现有用例、持久化与组装链，补相关回归；平台实测与离线注入分别记录。

代码、测试或文档移动同步修正导入、资源路径、CI、类型覆盖、构建白名单、目录索引和交接。开发中运行受影响专项，整个 V2 开发冻结后统一全量。
