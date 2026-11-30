# WorkWeb 从预览到真实工作台

任务 `UI-V3`。本页保留自 2026-11-28 起从预览接入真实实例的运行方法、历史批次和证据。2026-11-30 起按[长期 UI 开发计划](WORKWEB_UI_ROADMAP.md)、[当前覆盖与缺口](WORKWEB_COVERAGE.md)和[接续提示词](WORKWEB_HANDOFF_PROMPT.md)取新任务。接手前先读[交接入口](HANDOFF.md)、[项目架构](reference/ARCHITECTURE.md)和[贡献指南](../../CONTRIBUTING.md)。[界面标准](design/WORKWEB_UI_STANDARD.md) · [接口合同](reference/WORKWEB_INTEGRATION.md)

## 1. 接手位置

最新 A 方案位于同一个 OmniOperator 仓库的 `WorkWeb/`。原型于 `f7e41be2` 集成进主线；第一批从 detached 工作树 `d56edbd1` 接续，把同源 `/workweb/` 接成本机真实入口：静态预览固定在独立静态路径下的 `/ui/`，只使用 `demo.js`；同源入口经 V2 的本机引导端点自动连接，引导不可用时保留手动令牌和各自的真实状态。父目录工作区有其他开发改动。接手要核对分支、HEAD 和未提交内容，保留既有修改。早期 UI-V3 开发分支名为 `ui-v3-workweb`。本轮接续分支和源码位置以交接入口及当前工作树为准，设计文档位于 `docs/v/design/`，其中 `docs/v/design/workweb/` 保存产品、架构与设计方向。早期选型留在 `WorkWeb/comparison/`，有效迭代起点是 `WorkWeb/ui/`。

## 2. 本地运行和证据分级

从仓库根目录运行。Windows 本机可复用主仓库已有的虚拟环境，同时令 Python 加载本仓库的 V2 源码。其他机器将环境路径改为自身已安装的工作环境。

~~~powershell
$env:UV_PROJECT_ENVIRONMENT = 'D:\xm\OmniOperator\.venv'
$env:PYTHONPATH = (Resolve-Path agent/src).Path

# 静态设计复核，浏览 http://127.0.0.1:8773/ui/?theme=light
uv run --no-sync python WorkWeb/preview.py --port 8773
~~~

这个地址是静态预览：只使用 `demo.js`，设置里也不提供令牌连接，页面不会发出任何实例请求。预览服务把 `/assets/ui/tokens.css` 映射到仓库公共真源 `web/ui/tokens.css`，与实例入口读到同一份 WorkWeb 色板；直接用 `python -m http.server --directory WorkWeb` 会缺这个映射，主题色板将回退失败。真实联调必须从下文的实例同源入口打开。

需要接入真实 V2 实例时，在另一终端设置相同环境，创建或选用隔离的开发实例。先确认目标端口空闲，启动前也核对实例目录没有被其他实例占用。

~~~powershell
$env:UV_PROJECT_ENVIRONMENT = 'D:\xm\OmniOperator\.venv'
$env:PYTHONPATH = (Resolve-Path agent/src).Path
$workwebDevHome = Join-Path $env:LOCALAPPDATA 'OmniOperator-WorkWeb-Dev'
uv run --no-sync python -m omni --home $workwebDevHome init
uv run --no-sync python WorkWeb/dev.py --home $workwebDevHome --port 8774
~~~

若指定目录已有隔离实例，直接调用 `dev.py`。浏览 `http://127.0.0.1:8774/workweb/`，页面会先探测 `/openapi.json` 和 V2 的本机引导端点，成功后直接进入真实工作区；引导不可用、401 或服务不可达时停在对应的真实状态，设置里仍可手动填入该开发实例的所有者令牌（启动后由实例的 control 目录生成 `owner.token`）。当前 WorkWeb 只把令牌保存在页面内存中。使用正常配置入口为该隔离实例启用自己有权使用的模型档案。开发默认使用本地注入模型的测试路径，真实模型验收另记使用范围。

| 证据 | 能证明的范围 |
| --- | --- |
| 8773 静态 HTTP 和 `demo.js` | 布局、主题、会话与产物等前端状态展示 |
| Playwright 路由替身 | 可控的授权、失败和迟到响应，证明前端契约 |
| `mount_workweb(http_app(...))` 加临时库和注入模型 | 真 HTTP、鉴权、落库、回执与真实内核运行 |
| 独立实例加用户授权模型／插件／设备 | 对应真实提供者、运行环境与实际能力体验 |

### 当前可验证状态

| 功能 | 当前源码和证据 | 下一步 |
| --- | --- | --- |
| 入口与连接 | 静态预览固定在独立静态路径的 `/ui/`，只使用 `demo.js` 且零实例请求；同源 `/workweb/` 经 V2 本机引导自动进入真实实例，设置保留手动令牌、重新连接和显式断开。凭据只留页面内存。启动失败、401、服务不可达、无 Agent 和无模型各有真实状态与下一步 | 第二批沿用同一入口，不新增连接旁路；真实模型供应商另做范围验收 |
| 主会话 | 自动加载身份、Agent、会话和消息。无会话时可直接发送。202 回执后读取实例会话和 Run，将调用过程放在对应回复上方。展开读取模型步骤、工具、参数摘录、结果与耗时。刷新后重新引导并回读历史 | 真实最终交付与发布验收 |
| Agent 与协作 | 多 Agent 一次只选一个，切换时终止请求并清空草稿、滚动与产物选择。读取主会话绑定；未绑定且协作模式开启时，可从当前会话或新建会话写入 `PUT /omniweave/main-session` 并回读。真实 dispatch 验证新建会话绑定及 409/404 失败状态。两个真实 Agent 各留待回答时，切换只显示所选 Agent 的会话与问题 | 版本更新与撤权后的交付回读；跨 Run 对象的进一步拒绝用例 |
| OmniWeave 协作 | 隔离 dispatch 实例：主会话绑定后由 `owa_plan` 生成 Ticket 和 2 个任务；主会话收到交付消息，右栏读取 `report v1` 正文；Worker 页按角色显示任务键与状态，详情保持公开安全投影。真实浏览器验收通过 | `goal_update` 第二版、版本更新与撤权老正文退出、审批型 Worker、更多角色 |
| 目标修订 | Ticket 完成后会话头出现「修订目标」；原生对话框输入，提交带 `goal_update` 的回合，复用同一请求键重试；成功后第 2 版交付、Ticket 目标版本与产物集合一起回读，输入框草稿保留；失败保留对话框内容 | 409 版本冲突的专项；并发修订与跨目标对照 |
| 工作进展、任务、审批、停止 | 从运行、Ticket、待办和审批端点读取；审批按修订提交，会话内卡片经原生确认对话框后回读，策略变更（409）与已处理（404）重新读取；运行中可停止并轮询终态；工作进展按 Run 展开真实执行事件；任务页读取 `todo_list` 写入的真实会话待办。真实隔离 V2 覆盖 memory 审批、取消、事件与真实待办 | 接待澄清的组合场景与更多审批工具；保留越权过滤与公开 Run 测试 |
| 待澄清 | `GET /clarifications`、respond、cancel 已接；会话内显示问题、选项或开放输入、到期与一次性范围；回答或跳过均按 revision／policy 提交并回读，真实隔离 V2 覆盖回答（模型收到 Alpha）与跳过后 Run 恢复；两个真实会话各有一条待回答时，切换只显示所选会话的问题 | 补多选、开放输入与同 Run 审批组合的专项；跨 Agent 可见性对照 |
| Worker | 普通委派有授权详情读取；真实隔离 V2 的父／子 Run 已验证 Worker 对话、执行事件与只读详情。OmniWeave Ticket 任务的 2 个角色已由真实 dispatch 验证：Worker 页显示角色、任务键与状态，详情只给公开安全投影 | 补脱敏与跨父 Run 拒绝；更多 Worker 角色与审批型任务 |
| 产物 | 有交付消息引用、按会话请求的正文预览、版本去重及选择恢复；右栏可打开完整预览、复制正文、下载（使用完整 content，不截断 920 字），显示「分享给：…」并可撤销对某个读者的分享；会话头可把当前真实消息导出为 Markdown。真实 dispatch 的主会话交付消息带 `report v1`，右栏读取正文；`goal_update` 第二版未再交付产物时，右栏撤下旧正文并按最新交付重置；第二版若发布同名新产物，右栏显示新正文并替换旧正文。生产 Worker prompt 现已公开 task key、artifact readers 与上一版 artifact 引用（name/key/version），真实模型可据此发布同名产物；撤权对话框读取当前仍生效的 reader key，确认后按 reader 撤销 | 同键产物 v2 正文更新、撤权后正文退出与其他产物类别 |
| 工具与文件、设置、人格 | 工具与文件包含当前会话产物、可展开的实例能力摘要（可用／需要留意）、长期记忆与来源资料；设置已有主题、实例身份、Agent 切换和连接管理 | 继续接文件导入、模型与偏好、内核设置、人格与 Extension／MCP，维护原功能入口并验收 |
| 长期记忆 | `GET /memory`、`GET /memory?q=`、`POST /memory`、`DELETE /memory/{id}?revision=` 已接；列表显示事实、时间与置顶，支持按内容搜索并清除恢复；新增走原生对话框，删除走确认对话框并默认聚焦保留；409／404 重新读取，刷新后回读 | 记忆语义搜索／整理、人物与来源证据、更多记忆类型 |
| 扩展与 MCP | `GET /extensions`、`GET /mcp/servers` 已接；工具页只读显示已安装扩展、MCP 服务器状态与运行时计数；空列表显示「没有安装扩展／没有配置 MCP 服务器」和实例设置指引，不在 WorkWeb 内安装或连接 | 扩展安装/停用、MCP 添加/连接/工具授权 |
| 计划 | `GET /schedules`、`POST /schedules`、`PUT /schedules/{id}`、`DELETE /schedules/{id}?revision=`、`GET /schedules/{id}/history`、`GET /schedules/{id}/occurrences` 已接；工具页显示计划名称/启用/周期，可新建每日未启用提醒、编辑名称/时间/内容、确认后启用/停用、确认后删除，并只读查看修订历史与运行记录；更新按 revision 提交完整 value，编辑保留 enabled 与其他字段 | 计划运行详情/重试 |
| 渠道 | `GET /deliveries/channels` 已接；工具页只读显示渠道名称、driver 与可用状态（available/error_code）；空列表显示「还没有配置渠道」和实例设置指引；不发送、不修改渠道 | 渠道配置/发送/回执管理 |
| 资料 | `GET /documents`、`POST /documents`、`GET /documents/{id}`、`GET /documents/{id}?revision_id=`、`GET /documents/{id}/revisions`、`GET /documents/{id}/indexes`、`POST /documents/{id}/indexes`、`PUT /documents/{id}`、`DELETE /documents/{id}?revision=`、`GET /documents/search?q=` 已接；列表显示标题、版本与时间，新建与编辑共用原生对话框，阅读对话框查看正文、版本历史、只读旧版与全文索引状态，可重建全文索引、下载当前/旧版正文，并在旧版上并排比较最新版；文本文件通过对象上传与 `/documents/import` 导入；全文搜索显示标题和匹配片段并可打开原资料，语义检索不可用时明确提示使用全文检索；409／404 重新读取 | 对象导入的更多类型、旧版比较、语义检索与来源证据 |
| 你的显示名 | 设置中的本地显示偏好，保存在浏览器 `workweb.ownerName`，只影响用户消息署名，不进入 API；默认「你」，清除恢复默认，刷新与重开页面保留 | 多设备同步或实例侧称呼需要新的合同 |
| 模型切换 | 设置中读取 `GET /configurations`（kind=model）与 `GET /settings`，列出已启用模型；切换只改 `model_profile_id` 并提交完整 settings value 与 revision，成功后更新当前模型、可用性提示与之后回合；409 重新读取 | 模型编辑、凭据与预算管理 |
| 模型新建 | 设置中「新建」打开原生对话框，输入名称、模型 ID 与可选 Base URL；克隆当前模型 value（不复制凭据值）后 `POST /configurations`，成功后刷新下拉并提示，不自动切换；409/422/401 有状态 | 凭据管理与模板校验 |
| 模型编辑 | 设置中选择模型 →「编辑模型」打开同一原生对话框，读取该模型当前 value/revision，预填名称、模型 ID 与 Base URL；保存 `PUT /configurations/{id}` 完整 value，其余参数与凭据引用沿用；成功后刷新下拉并提示，不自动切换；409/404 重新读取 | 凭据轮换、配置历史对比 |
| 模型停用 | 设置中选择非当前模型 →「停用模型」→ 原生确认 → `DELETE /configurations/{id}?revision=`；当前模型拒绝，409/404 重新读取，成功后刷新下拉并提示 | 模型编辑、删除历史与凭据管理 |
| 人物设定 | 设置中读取当前 `persona`，编辑后只改该字段并带完整 value／revision 提交；成功后提示并保留，409 重新读取；不覆盖模型、预算与工具设置 | 更细的人物档案、来源与评审流程 |
| 发布 | `dev.py` 开发挂载。当前 WorkWeb 运行于现有 V2 实例之上 | 一套正式静态资源来源、现有发布方式上的安装／更新／回退，保留已受支持的旧功能 |

2026-11-29 WorkWeb 浏览器专项复跑 61 项（含前批回归），251.74 秒；OWA/delegation 后端 89 项通过（691.99 秒），撤权契约用例 18.87 秒通过。设置中新增本地显示名、模型新建/切换/停用与人物设定：隔离实例从当前模型克隆新建「本地测试模型」，下拉出现后切换并发送真实回合；另建「待编辑模型」改名保存后下拉回读，另建「待停用模型」从设置停用后下拉回到 1 个且当前模型不变；人物设定保存后 settings 与之后回合回读；来源资料支持新建、文本导入、打开、编辑、版本历史、只读旧版、全文索引重建、删除与全文搜索；真实隔离 V2 里导入「导入手记.md」后列表与正文回读，搜索「旧书店」返回匹配片段，重建索引后状态如实更新；长期记忆覆盖新增、搜索、删除与持久化；工具页读取扩展与 MCP 空状态及运行时，并用真实 cron 计划验证只读列表、新建未启用计划、编辑、启用/停用、删除、修订历史/运行记录与渠道空状态；真实 once 计划到点后运行记录显示第 1 次、本地时间与运行状态；真实 dispatch 交付产物可下载完整正文；能力摘要可展开并显示「可用／需要留意」。前三批已覆盖真实 dispatch 绑定、2 个 Worker 的 Ticket、`report v1` 交付、会话内目标修订与第 2 版旧正文退出、两个真实 Agent 的待回答隔离，以及待澄清、真实任务、审批/停止、父子 Worker、静态预览零 API、入口、发送、刷新与重连。另以临时实例实测 `init` 和 `dev.py` 启动，成功读取同源页面并完成真实回合。仓库全量、真实模型供应商、同键产物 v2 与撤权、模型编辑/禁用、人格档案与 Extension／MCP 仍待验收。[浏览器专项](../../agent/tests/v2/ui/test_workweb_ui.py)

### Windows master 历史验证（2026-11-29）

`ui-v3-workweb` 已以 fast-forward 合并到 `master`，两端同一 HEAD。

- WorkWeb 专项：45 passed。
- 文档、任务状态、社区规范与项目目录调用方专项：31 passed。
- 非 UI 全量：**8568 passed、0 failed、11 skipped（32:25）**。isolated-venv 子进程剥离 `PYTHONPATH`/`PYTHONHOME` 后验证真正隔离；新增 artifact shares 路由后 feature navigation 清单从 226 更新到 227。
- 既有 V2 UI 全量在当前机器不绿：并行时大量 UI 用例失败；串行复跑 `test_workbench_chat_memory_and_theme[light-760]` 也在 **master 7467bb44 基线**上失败。已定位到 760 宽时 `#sessions-panel` 以 `data-open="true"` 覆盖发送按钮，点击被拦截；该文件与 `web/ui` 均未被本分支修改。
- 全量 UI 串行 **311 passed，38:20**（所有 `agent/tests/v2/ui` 文件）。窄屏 summary/delivery/bilibili 用例在检查器自动展开后先关闭抽屉或按可见坐标点击，未改产品行为或断言。\n- 全量 UI 已绿（311 passed；新增 Markdown 用例后 WorkWeb 61，全量未重跑）；非 UI 全量 8568 passed、0 failed、11 skipped。真实 OpenCode Go 已验收回合/Worker 发布/撤权；真实最终 delivery 与发布收尾仍待。
- 上述回执属于 Windows master 的历史提交。V2 集成候选的专项、全量及发布闸门见 [任务台账](STATUS.md)。

## 3. 实施顺序与退出条件

每批从首个未完成退出条件接续。各批按现有接口进行前端接入，接口缺口另记归属和合同。维持运行入口、布局、交互和测试基线。

| 批次 | 可合入的切片 | 退出条件 |
| --- | --- | --- |
| 1 · 真实入口与对话 | 显式区分静态演示及同源联调入口。参考现有 V2 本机引导，保留手动连接，接真实身份、会话、空态、受理、回复和发送失败 | 静态页始终无 API 请求，真实页打开后从本机实例加载，连接失败停留在真实状态。首次发送、刷新恢复、切会话和失败重连由隔离 V2 HTTP 证明 |
| 2 · 真实工作过程 | 使用同一 Run 串起主会话活动、任务、普通 Worker、等待澄清、待审批、取消。增量刷新沿用现有轮询，需实时流时另行接入 | 有服务器生成的父／子 Run、对话和执行事件。审批或取消由视图提交并回读真实结果。多会话及越权对照保持隔离 |
| 3 · OmniWeave 与产物 | 开发入口显式接现有 `omniweave_mode`，默认沿用 V2。隔离实例采用 `dispatch` 验证主会话绑定、Ticket、任务依赖、多个 Worker、交付 | WorkWeb 可追踪同一个 Ticket 及其真实公开任务，从原主会话打开已发布产物。版本更新或撤权后老正文退出。普通委派和 OmniWeave 两种详情分别验收 |
| 4 · 常用产品功能 | 按用户路径接文件与交付、人格与记忆、模型与偏好、内建能力、Extension、MCP、渠道和计划等。每项复用 V2 所有者入口或接其受权 API | 每个入口有功能、可用性或明确的配置指引。留存现行 V2 功能去向及替代证据，用户能完成对应任务 |
| 5 · 集成发布 | 在现有 Git `v2` 集成下确定正式静态资源位置、打包和启动方式，走现有安装／更新／回退 | 满足生产资源唯一、用户数据可回退、登录与插件生命周期、跨平台范围、全量离线与本地验证；更新现有发行合同和用户入口 |

第二批的退出条件已满足。第三批已接：隔离实例开启 dispatch，从 UI 绑定主会话、生成 Ticket 与 2 个任务、自动刷新交付消息并在右栏读取产物；Ticket 完成后可从会话头「修订目标」，`goal_update` 第二版交付后右栏撤下旧正文并提示「第 2 版已交付」；Worker 详情保持公开投影；两个真实 Agent 的待回答与会话已验隔离。第四批已开始：工具与文件接入长期记忆、来源资料的导入／新建／阅读／编辑／版本历史／索引重建／全文搜索／删除，能力摘要改为可展开并显示可用状态；设置新增只存本地的用户显示名、模型新建/切换与人物设定。剩余：同键产物 v2 正文更新与撤权、模型编辑/禁用、更多导入类型与旧版比较、人格档案与 Extension／MCP、合并分支与仓库全量、真实模型供应商。

当前 `WorkWeb/dev.py` 只传 `home` 给 `http_app`，合成入口默认为 OmniWeave `off`，因此只走普通回合。第三批接现有模式参数即可开启测试环境，不把模式或 Worker 能力写死在前端。真实实例所需的主会话选择、Worker 授权和模型能力都从服务端取得。

### 现有业务的承接位置

| 用户要完成的事 | 从哪里进入 | 验证真实功能时看什么 |
| --- | --- | --- |
| 继续交流，选择模式、技能，加入图片 | 主会话输入区，具体配置进入设置或工具与文件 | 已获准的模式／技能 ID、上传回执、同一回合的消息、用到的能力与结果 |
| 查看 Agent 如何持续记住人物和来源 | 工具与文件的文档、人物、记忆、技能、人格及反思入口 | 可见的记录、来源证据和真实保存或撤回状态 |
| 查找资料、文件和媒体 | 工具与文件中的资料入口；该会话交付的成果呈现在右栏 | 授权对象、导入／读取／下载和删除的业务回执，交付物正确关联会话 |
| 配置技能、Extension、MCP 或模型 | 工具与文件的能力入口与设置中的模型／实例管理 | 显示真实安装、启用、授权和运行可用性，校验修订、断开、撤回及错误 |
| 使用 QQ、B 站、Android、桌面或终端 | 工具与文件中对应的既有产品入口 | 连接或设备可用性、独立授权、所有者决定及执行回执 |
| 交给 Agent 长期处理 | 工作进展、任务和设置中的计划／投递入口 | 真实时区、任务状态、投递对象、失败、重试与撤销 |
| 核对安全和运行健康 | 审批入口与设置中的动作核查、诊断、审计、令牌、能力和上下文 | 作用域、可查回执，令牌轮换和必要的恢复路径 |

发行前沿现有 [业务清单](reference/V2_BUSINESS_INVENTORY.md) 逐行核对。每个功能记录“当前 V2 路由与测试、WorkWeb 放置位置、接入方式、所需授权、验证结果”。发行前可从工具与文件或设置链接保留的同源产品入口。开发期间以 `WorkWeb/` 为唯一最新设计实现，现行 `web/` 负责已有发行。发布阶段按照 [架构权威](reference/ARCHITECTURE.md) 把最终静态资源收敛为正式单一来源并修订构建、导航和回退验证。

## 4. 每批验证和交接

~~~powershell
uv run --no-sync pytest -q -n 0 agent/tests/v2/ui/test_workweb_ui.py
uv run --no-sync python scripts/task_status.py
uv run --no-sync python scripts/project_index.py
~~~

- 小步骤指定受影响测试 nodeid。新增 Worker／交付或功能路由时，覆盖 UI 的同时跑当前功能的 HTTP／用例测试。真实 HTTP 的 Playwright 用例使用 `ui_browser`、独立 BrowserContext、临时实例与离线模型。多模块发行收尾执行仓库离线全量并记录实际覆盖源码。
- 每批登记工作树／分支与提交、功能入口、验证命令和实际通过情况、证据类别、未覆盖范围与下一项。视觉变更还要按 [界面标准](design/WORKWEB_UI_STANDARD.md#可交付的界面验收) 验收，截图只存本机。
- 若接口缺失，列出现有业务路由、最小公开投影及跨作用域拒绝测试。标记该功能的真实当前状态，把完成条件留给具备接口改动范围的开发批次。每批不清空其他会话的修改，不使用用户常驻实例或真实私有内容做测试。

下一会话的任务边界与第一批提示词见 [可直接复制的交接提示词](WORKWEB_HANDOFF_PROMPT.md)。进度使用 [UI-V3 任务行](tasks.json)。
## 真实提供者验收（OpenCode Go，2026-11-29）

- 提供者：OpenCode Go `https://opencode.ai/zen/go/v1`，模型 `openai/deepseek-v4.1-flash`；凭据读取本机 OS keyring 的 `opencode-go` 引用，未写入仓库、日志或截图。
- WorkWeb 真实回合：页面发送后 run `succeeded`，回复为真实模型生成；本机截图 `temp/real-provider-round53/real-workweb-markdown-1440-light.png`。
- 真实 OmniWeave：owner run `succeeded`，Ticket `plan_submitted=true`；`report` 任务 `succeeded`，artifact `report v1`（204 bytes，readers `["check"]`）；`check` 任务 `cancelled`（`owa_dependency_blocked`），因此本轮没有最终 delivery 消息。
- 真实撤权：`GET .../shares` 返回 `["check"]`，`DELETE .../shares/check` 返回 204，复查为空。
- 验收发现并修正：真实回复带 Markdown（粗体、列表）。WorkWeb 现在用 DOM 构建安全富文本子集（标题、粗体、行内代码、列表、代码块），不使用 `innerHTML`；真实回复的列表与粗体已按界面显示。
- 未覆盖：真实模型规划出的 `check` 依赖被取消，未产生最终 delivery；WorkWeb 的撤权对话框本身由注入 dispatch 用例覆盖。

## 主会话调用过程（Windows，2026-11-30）

- 验收源码为 `master` 上的 `c9418573` 加本次工作区改动。调用过程按 Run 放到对应回复上方，历史默认折叠。运行中的事件快照在终态回读，工具事件可跨页读取。工作轨切页后焦点进入标题，窄屏会收起会话抽屉。
- `uv run --no-sync pytest -q -n 0 agent/tests/v2/ui/test_workweb_ui.py` 共 61 项通过，耗时 289.06 秒。隔离实例覆盖纯模型回复、首个调用快照为空、分页读取真实工具事件、审批后回读参数和耗时，以及停止、会话切换、工作进展和 Worker 详情。当前源码的验证范围为 WorkWeb 专项。
- Edge 对比 1440×900、1024×768、760×900、390×844 的深浅主题，覆盖主会话、工作进展和 Worker 协作。检查了键盘展开、抽屉 Esc、加载、错误和重试。另以 720×450 CSS 视口和 2 倍像素比验证等效 200% 布局与减少动态效果。截图本机目录为 `output/playwright/workweb-conversation-2026-11-30/`。
