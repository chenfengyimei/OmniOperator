# WorkWeb 内核与扩展接口

适用范围是 WorkWeb 对 V2 的接入。后端行为以本工作树实际路由、OpenAPI 与所属功能合同为准。下面分别列出当前已存在的 API、前端预留和扩展通过的条件。后续接手者应在使用接口前核对服务器版本和授权范围。[架构](ARCHITECTURE.md) · [内核](KERNEL.md) · [能力插件](CAPABILITY_PLUGINS.md) · [OmniWeave](OMNIWEAVE.md) · [测试纪律](TESTING.md)

## 依赖方向和文件职责

~~~text
界面与交互 → app.js / work-pages.js → api.js（同源所有者 HTTP）
                                        ↓
        composition 组装现有 V2 实例 → HTTP adapters → application → domain
                                        ↑                 ↓
                已登记的功能路由和扩展     adapters（持久化、工具、模型和平台）
~~~

- [WorkWeb/ui/api.js](../../../WorkWeb/ui/api.js) 持有当前页面内存中的认证信息，集中做同源请求、路径编码、状态分类和投影转换。现有 `WorkbenchClient` 是接入点。视图消费正规化对象，业务字段变化尽量在此收口。
- [WorkWeb/ui/app.js](../../../WorkWeb/ui/app.js) 持有工作区、Agent、会话与视图选择，管理发送、草稿、读位置和请求生命周期。[WorkWeb/ui/work-pages.js](../../../WorkWeb/ui/work-pages.js) 消费同一工作区上下文，负责工作进展、Worker、任务、审批及工具与文件的展现和操作入口。
- [WorkWeb/ui/demo.js](../../../WorkWeb/ui/demo.js) 提供显式演示的本地数据。联调和生产分别使用真实适配路径。网络、认证或模型失效时呈现对应失败状态，禁止用示例数据填补。
- 服务端决定会话和运行归属、任务调度、能力、审批、预算、幂等、回滚与恢复。输入和结果都经现有用例与协议。浏览器仅保存呈现所需的信息，不直接访问数据库、实例文件、Worker 私有工作区、工具进程或模型密钥。

本次基线中每个 HTTP 方法、实际处理函数和所属开发卡见[逐接口对照](../WORKWEB_API_MAP.md)。用户入口、输入和待接差额见[功能覆盖](../WORKWEB_COVERAGE.md)。

## 已存在的 API 与接入位置

表中全局路径以 `/api/v1` 为前缀。Agent 相对路径接在 `/api/v1/agents/{agent_id}` 后面。括号内是当前 WorkWeb 使用情况。

| 能力 | HTTP 路径与数据 | 接入要求 |
| --- | --- | --- |
| 本机启动认证 | 全局 `GET /owner-token/local`（同源 WorkWeb 已接） | 页面探测 OpenAPI 后走现有本机引导和回环／同源闸门。设置提供手动令牌后备，凭据只留页面内存 |
| 实例与 Agent | 全局 `GET /agents`、`GET /capabilities`和 `GET /version`（已读） | 连接时核对 API 版本，默认选择可见 Agent。多个 Agent 时可从设置显式切换。实例能力报告和 Worker 工具快照各有自己的作用域 |
| 主会话 | `GET /omniweave/main-session`（已读）；`PUT /omniweave/main-session`（已接） | 读 `enabled`、`session_id`。确实开启且未绑定时，从当前会话或新建会话绑定并回读。写入带 `session_id` 或 `null`，按现有合同新建，409/404 保持未绑定并给出下一步。已绑定的主会话作为协作发令入口 |
| 模型 | `GET /configurations`（kind=model）、`GET /configurations/{id}`、`POST /configurations`、`PUT /configurations/{id}`、`DELETE /configurations/{id}?revision=`、`GET /settings`、`PUT /settings`（已接） | 只列已启用模型。切换只改 `model_profile_id`，提交完整 settings value 与 revision；成功后重新读取 readiness 与当前模型名，409 重新读取。新建以当前模型 value 克隆，名称／模型 ID／Base URL 由用户填写，不展示或复制凭据值；成功后刷新下拉，不自动切换。编辑读取该模型完整 value/revision，只改名称／模型 ID／Base URL，其余字段与凭据引用沿用；成功后刷新，不自动切换；409/404 重新读取。停用需显式选择非当前模型并在原生确认后按 revision 删除；当前模型拒绝 |
| 人物设定 | `GET /settings`、`PUT /settings`（已接） | 读取 settings 的 `persona`，编辑只改该字段并提交完整 value 与 revision；成功后保留，409 重新读取。不覆盖模型、预算与工具设置；更细的人物档案、来源与评审另列切片 |
| 历史会话与消息 | `GET /sessions`、`GET /sessions/{session_id}/messages`（已读） | 使用服务端 ID、名称、时间和公开消息。普通模式空历史允许首次发送；已绑定协作模式的可见历史用于回看。当前消息合同默认返回最近 50 条，完整历史与导出按 W04.4 跟进 |
| 发送 | `POST /turns`（已写），body 为 `session_id`、`key`、`message`，可选 `goal_update: {ticket_id, expected_goal_version}` | `202` 表示受理，使用 `session_id` 与 `run_id` 关联后续状态。目标修订由会话头原生对话框提交，复用同一请求键重试；成功后回读 Ticket 目标版本、第 N 版交付和产物集合，输入框草稿保留。需要图片或技能时按现行 `TurnInput` 单独接入和验证 |
| 执行进度 | `GET /runs`、`GET /runs/{run_id}`（已读）；`GET /runs/{run_id}/events`（工作页按 Run 已读）；`GET /runs/{run_id}/live-output`、`GET /events/stream`（待扩展） | 当前对已受理 Run 轮询，工作进展按需展开公开执行事件。后续采用事件流时使用当前认证、事件游标和补读语义，去重并处理断流。确认推送中间产物和最终落库的关系 |
| 停止和待澄清 | `POST /runs/{run_id}/cancel`（已接），`GET /clarifications`、`POST /clarifications/{id}/respond`、`POST /clarifications/{id}/cancel`（已接） | 操作绑定公开对象。回答带 `answers`、`revision`、`policy_revision`，跳过带 `revision`、`notice`；提交后按服务端状态确认终态并回读。取消提交后按服务端状态确认终态，保留草稿与阅读位置。内核自动接续与用户手动「恢复」分别核对合同和适用范围 |
| 目标修订 | `POST /turns` 的 `goal_update`，绑定当前 Ticket id 与 `expected_goal_version`；Ticket 公开投影读目标版本 | 只在当前主会话且 Ticket 完成后开放。提交复用同一请求键；409 版本变化重新读取后确认再提交。成功后右栏按最新交付重置并提示第 N 版已交付，不覆盖输入框草稿 |
| 进展与任务 | `GET /sessions/{session_id}/todos`（真实待办已验）、`GET /omniweave/sessions/{session_id}/tickets`（已读） | 会话待办与 Ticket 任务保留独立归属，带 Ticket 目标版本。主会话未绑定、功能关闭、没有 Ticket、拒绝访问均有各自状态 |
| 长期记忆 | `GET /memory`、`GET /memory?q=`、`POST /memory`、`DELETE /memory/{memory_id}?revision=`（已接） | 列表只显示内容、类型、时间、置顶与 revision；搜索按服务端返回结果替换列表，清除恢复全量；新增用原生对话框，删除按 revision 并二次确认、默认聚焦保留；409／404 重新读取。记忆语义整理与人物关联另列切片 |
| 扩展与 MCP | `GET /extensions`、`GET /mcp/servers`（已接） | 只读投影：扩展显示名称/版本/启用；MCP 显示服务器状态、工具数与运行时会话/等待/上限。空列表与端点不可用分别有状态；安装、连接、工具授权仍属实例设置，不在 WorkWeb 内扩大权限 |
| 计划 | `GET /schedules`、`POST /schedules`、`PUT /schedules/{id}`、`DELETE /schedules/{id}?revision=`、`GET /schedules/{id}/history`（已接） | 显示名称、启用状态与周期：cron 显示表达式与时区，interval 显示分钟，once 显示时间。新建每天固定时间的提醒，POST 为未启用 cron，时区取浏览器；创建后列表回读。编辑只改名称/每天时间/提醒内容，保留 enabled 与其他 value 字段；启用/停用与删除走原生确认；PUT/DELETE 带 revision。修订历史只读显示每次保存；occurrences 运行记录只读显示第 N 次、计划时间、状态与运行状态，空列表有状态。运行详情/重试仍属实例设置 |
| 渠道 | `GET /deliveries/channels`（已接） | 只读显示名称、driver 与 available/error_code；不可用时显示「不可用」，不把配置存在当成可用。空列表指向实例设置。不触发发送、不修改配置；渠道发送/回执/审批仍走现有交付队列 |
| 来源资料 | `GET /documents`、`POST /documents`、`GET /documents/{document_id}`、`GET /documents/{document_id}?revision_id=`、`GET /documents/{document_id}/revisions`、`GET /documents/{document_id}/indexes`、`POST /documents/{document_id}/indexes`、`PUT /documents/{document_id}`、`DELETE /documents/{document_id}?revision=`、`GET /documents/search?q=`、`POST /objects` + `POST /documents/import`（已接） | 列表取标题、版本与时间；正文只在打开时按 id 读取。新建与编辑用 title／content／revision，删除带 revision 并二次确认；版本历史只读查看旧版并可回到最新版，旧版不显示编辑；全文索引状态随打开读取，可显式重建，语义索引不可用时如实显示并降级到全文。全文搜索显示标题与匹配片段，`mode`／`degraded_reason` 如实显示，无结果与降级为独立状态。文本文件导入限制 200 KB 与文本类型，标题取文件名，对象上传与导入都有独立回执；409／404 重新读取。旧版可与最新版并排比较。其他导入类型按现有文档合同逐类验收 |
| 普通 Worker | 父 Run 的 `GET /runs/{parent_run_id}/delegations`，核对子 Run 后读其公开详情、消息、events、routing（真实父／子 Run 已验） | 必须由公开委派 ID 进入详情。读回子 Run 校验 `id`、`parent_id` 后才能用授权的 `session_id`，`summary_redacted` 时只读公开摘要 |
| OmniWeave Worker | 同一会话的 Ticket 公开任务投影（真实 dispatch 已验） | 投影提供任务 key／状态／角色／版本及公开错误信息。任务 key 是业务标识。WorkWeb 显示角色、任务键与状态，详情只给公开安全投影。保留其与普通委派的类型差异 |
| 审批 | `GET /approvals`、`POST /approvals/{approval_id}`（会话内与审批页已接） | POST 带 `allowed` 和 `policy_revision`。允许经原生确认对话框并默认聚焦安全动作，提交期间锁定同项，成功后回读服务端结果；409 策略变更和 404 已处理都重新读取。主会话过滤到属于该会话且可见的 Run，审批页承载当前 Agent 授权列表 |
| 产物 | 消息投影 `omniweave_delivery.artifacts`，`GET /omniweave/sessions/{session_id}/artifacts/{artifact_id}/content`，同一产物的 `GET /shares` 和 `DELETE /shares/{reader_key}`（真实交付 v1 已验） | 以最新交付消息的产物集合为准；新目标版本不再交付该产物时撤下旧正文并回到空态。隔离 dispatch 已验同名新产物替换与读者撤权对话框。真实供应商记录有发布及撤权，最终 delivery 仍待。扩展到更多版本、读者、内容类型时逐项验权。通用文件走自身受权渠道 |
| 工作区文件、配置与扩展管理 | 已有 V2 能力各有对应路由、Web 入口和授权流程（WorkWeb 当前已接能力摘要） | 按 [功能地图](../index/FEATURES.md) 逐项接入。优先复用现有业务入口、配置修订和对象管理合同 |

可在 [HTTP 主路由](../../../agent/src/omni/adapters/http.py)、[OmniWeave 路由](../../../agent/src/omni/adapters/http_routes/omniweave.py) 和 [功能登记](../../../agent/src/omni/composition/features/catalog.py) 查找实际所有者。错误处理首先判断 HTTP 与业务错误类别。UI 使用可安全展示的文案，保留必要的无敏感诊断标识。

## 身份、请求与状态合同

| 对象 | 键与有效范围 | 数据变化与并发 |
| --- | --- | --- |
| 工作区、Agent | 当前同源实例和显式 Agent，用户显示名为可选 | 身份变更时终止旧读取并清理旧授权数据。两个真实 Agent 各留待回答时，切换只显示所选 Agent 的会话、消息与问题。恢复连接时重新读取可见性。 |
| 本地显示名 | 浏览器 `workweb.ownerName`，不进入 API | 只影响用户消息署名，缺省「你」，清除恢复默认；令牌与凭据不写入浏览器存储 |
| 主会话绑定 | 当前 Agent 的 main session id；写入当前会话或新建会话 | 绑定后只从该会话发令；未绑定可回看其他会话但不可发令。切换 Agent 清空绑定状态；409/404 保持未绑定并重新读取 |
| 会话、消息与 Run | `agent_id` 下的 `session_id`、权威消息 ID、`run_id` | 发送临时行以原请求键关联。与审定消息和回执合并去重，服务端时间和排序规则为准 |
| 提交 | 原始会话、正文和可选附件随同一 `key` 保存该次意图 | 网络断开或结果未知时核验原回执，安全重试复用同键同请求；明确新意图才产生新键。服务端拒绝同键异载荷 |
| Worker | 普通委派带父／子 Run ID。OmniWeave 任务带 Ticket、目标版本和 task key | 详情按选中对象取回，`null` 表示没有可见投影，空数组表示成功返回但无可列数据。Auth、网络错误与加载状态独立表达 |
| 审批 | 当前 Agent 的审批 ID 与策略修订，关联 Run | 退回或修订冲突让原决定失效并回读。重连或刷新不可重复提交审批 |
| 待澄清 | 当前 Agent 的 clarification ID、revision 与策略修订，关联 Run | 问题集合或 revision 变化时旧表单失效并回读。回答或跳过绑定具体请求；Run 取消同时结束待澄清，不重复提交 |
| 产物 | Agent、会话、产物 ID、版本 | 同键共用进行中的读取。迟到结果仅在选择、授权和版本仍匹配时写入界面。失去授权或版本已变即撤下旧预览 |

所有跨视图读取都携带 `AbortSignal` 并校验选择版本或对象标识。撤销浏览器请求与取消后端执行是不同操作。发送、允许、拒绝、取消、删除和配置保存按其各自回执确认。未知执行效果保留待核查，执行错误、请求认证失败、内容加载失败均提供对应的下一步。

普通 Worker 的能力来源是子 Run 的 `routing.calls[].tools` 快照。历史提供的工具名称用于说明当时的可用能力，实际调用结果由事件或回执提供。OmniWeave 私有会话、工具参数、授权快照与原始日志只经明确获准的服务端投影公开。跨 Agent、跨会话和跨父 Run 的路径也要由服务端拒绝，并在前端保持选择隔离。

所有非可信内容使用文本节点，或在有明确格式要求时通过可审计的安全转换。链接使用允许的协议与受权入口。凭据、私有日志、原始工具参数、文件绝对路径不得写入页面持久存储、URL、外部遥测或证据。可持久化项限定在主题等非敏感偏好。

## 扩展接入与兼容原则

| 扩展 | 复用入口 | WorkWeb 预留 |
| --- | --- | --- |
| 内核运行、队列、接续与核查 | 应用层运行用例、公开 Run 读模型及 [内核合同](KERNEL.md) | 由真实状态、对象标识与允许动作驱动按钮。动作缺失时保持可读，后续接入新状态时补同源映射与回归 |
| 源码内的功能 | `FeaturePlugin` 与 `composition/features/catalog.py`，功能安装器和 owner 路由工厂 | 在工具与文件页增加与能力关联的入口。在主会话按实际回执呈现相关事件或产物。右栏复用产物界面 |
| 源码内的工具、可执行插件、MCP | `CapabilityPlugin`、`RunCapabilityProvider`、各自的 Extension／MCP 注册和授权 | 使用稳定后端 ID、安装或配置状态、已授予范围和运行可用性。由相应管理页和审批面接收用户操作。不从插件包载入任意前端脚本 |
| 模型、渠道与设备 | `composition/*_providers.py` 与现有业务配置路由，复用已有配置修订 | 工具与文件或设置进入对应功能，只读状态与编辑动作使用同一来源。密钥仍通过既有机密入口写入 |
| 个性化与用户姓名 | 现有 Agent 配置提供 Agent 名称。真实所有者显示名的存储接口待定 | `workspace.ownerDisplayName` 已有消费位。新增真实 owner 配置后在 `workspace()` 归一化，与 Agent 名称独立，无值用「你」 |
| 新产物类别 | 已授权的交付投影、内容路由、已登记的 MIME 类型 | 列表适配稳定 ID、名称、版本和来源。只有定义了访问合同的类型才开放相应的预览、打开、下载动作 |

新增扩展时先提交一张覆盖端到端的对照表。列明功能 ID、现有路由及作用域、授权和修订、入口及空态、用户可操作动作、回执和专项测试。前端初始仅用现有适配和导航。等第二个同类接入证实可复用，再抽取公共视图或登记机制。

服务器新字段优先采用可选、向后兼容的投影。缺字段、关闭能力或返回新枚举时，保持已知部分可用。确有接口缺口时在台账写明最低公开字段、来源、鉴权、缓存失效、适用旧调用方和契约测试，按 [架构权威](ARCHITECTURE.md) 在已有功能层处理。任何新增 Worker 可见性均先验证 owner、Agent、父任务、子运行和投影范围。
