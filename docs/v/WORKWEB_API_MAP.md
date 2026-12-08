# WorkWeb 的 V2 HTTP 逐项对照

2026-12-01 Windows，基线 `master 74b12be1` 加未提交共享工作区。默认 V2 OpenAPI 的 222 条路径、273 个方法与路径组合属于既有服务端合同；本批没有修改后端。W05.5 补配置生命周期六条调用；W06.1 再接 Ticket 选项以及按 ticket_id／run_id 选择的当前公开详情，见[历史Ticket交付](WORKWEB_W061_2026-12-01.md)。W06.2复用澄清／审批既有五条调用，补提交锁、同Run回读与显式核对，不新增后端路由，见[最新交付](WORKWEB_W062_2026-12-01.md)。W06.3 接动作核查四条路由：列表分页、详情快照、提交登记（review_id 由客户端生成，重放幂等）与历史分页，见[最新交付](WORKWEB_W063_2026-12-02.md)。W06.4 接受管作业两条路由：按公开作业号读取详情（阶段、回执、目标已换代）与幂等取消，入口在 Ticket 历史的公开任务卡，见[最新交付](WORKWEB_W064_2026-12-02.md)。下表只登记前端调用关系，已有调用标记包含历史批次，不能用其比例计算用户功能完成度。[字段去向](WORKWEB_COVERAGE.md) · [验收计划](WORKWEB_UI_ROADMAP.md)

按卡号、路径或处理函数搜索，只阅读本次动作的几行。每个方法单独一行，保留实例与 Agent 的完整前缀。「已调用」只证明至少一条前端路径，例如 `POST /api/v1/agents/{agent_id}/turns` 已用到文本和目标修订，模式、技能、图片仍需单独验收。「待映射」要求接手者落实用户入口或已核实的消费者。只读摘要、导入时的间接上传不能代表所有操作。

查询与正文列来自当前 OpenAPI、处理函数、应用或领域校验，以及原 V2 表单。手动读取正文的路径也列出字段。部分字段会随配置或动作类型变化，按行末的处理函数追到对应校验，再与真实表单复核。路径 ID、修订、指纹、请求键、游标从选中对象或协议取得。用户可编辑的业务值必须有可见标签和适当控件。新字段的含义以当批源码为准。[请求模型与源码索引](index/API.md) · [现有适配器](../../WorkWeb/ui/api.js)

## W04 · 会话输入、历史与上下文

主会话的编辑器、队列、上下文与历史详情提供入口。上传图片和本次模型处理报告也从对应消息可达。

| 方法与完整路径 | WorkWeb 当前 | 查询／载荷线索 | 处理函数 |
| --- | --- | --- | --- |
| `GET /api/v1/agents/{agent_id}/context/constants` | 已调用 | 按当前对象／流程读取 | [context_constants](../../agent/src/omni/adapters/http.py#L709) |
| `GET /api/v1/agents/{agent_id}/events/stream` | 已调用 | 查询 `run_id`、`cursor` | [event_stream](../../agent/src/omni/adapters/http.py#L665) |
| `POST /api/v1/agents/{agent_id}/images` | 已调用 | 图片二进制正文，按内容校验，路由上限 16 MiB | [upload_image](../../agent/src/omni/adapters/http_routes/vision.py#L26) |
| `POST /api/v1/agents/{agent_id}/images/{object_id}/prepare` | 已调用 | 动作使用路径或查询，处理函数不读取正文 | [prepare_image](../../agent/src/omni/adapters/http_routes/vision.py#L46) |
| `DELETE /api/v1/agents/{agent_id}/messages/{message_id}` | 已调用 | 动作使用路径或查询，处理函数不读取正文 | [erase_message](../../agent/src/omni/adapters/http.py#L546) |
| `GET /api/v1/agents/{agent_id}/runs/{run_id}/context` | 已调用 | 按当前对象／流程读取 | [run_context](../../agent/src/omni/adapters/http.py#L542) |
| `GET /api/v1/agents/{agent_id}/runs/{run_id}/images` | 已调用 | 按当前对象／流程读取 | [run_images](../../agent/src/omni/adapters/http_routes/vision.py#L50) |
| `GET /api/v1/agents/{agent_id}/runs/{run_id}/live-output` | 已调用 | 按当前对象／流程读取 | [model_live_output](../../agent/src/omni/adapters/http.py#L661) |
| `GET /api/v1/agents/{agent_id}/sessions` | 已调用 | 按当前对象／流程读取 | [sessions](../../agent/src/omni/adapters/http.py#L631) |
| `PUT /api/v1/agents/{agent_id}/sessions/{session_id}` | 已调用 | `SessionRenameInput` · `title`（1–80 可打印字符，手动解析正文，同标题原样返回） | [rename_session](../../agent/src/omni/adapters/http.py#L639) |
| `GET /api/v1/agents/{agent_id}/sessions/{session_id}/captures` | 已调用 | 查询 `after`、`limit` | [session_captures](../../agent/src/omni/adapters/http.py#L754) |
| `DELETE /api/v1/agents/{agent_id}/sessions/{session_id}/captures/{capture_id}` | 已调用 | 动作使用路径或查询，处理函数不读取正文 | [release_capture](../../agent/src/omni/adapters/http.py#L766) |
| `GET /api/v1/agents/{agent_id}/sessions/{session_id}/context-overview` | 已调用 | 按当前对象／流程读取 | [session_context_overview](../../agent/src/omni/adapters/http.py#L718) |
| `GET /api/v1/agents/{agent_id}/project-context` | 待映射 | 查询 `session_id`（可省）、`project_key`（可省，缺省取该会话 Run 捕获的工作区）；只读返回最新持久接手摘要：修订、目标版本、基线引用与指纹、事实（来源 kind／id／version、可见范围）、过期码与失效原因；无记录返回 `state=absent` | [project_context](../../agent/src/omni/adapters/http.py) |
| `POST /api/v1/agents/{agent_id}/project-context` | 待映射 | 查询 `session_id`、`project_key`；从当前持久事实重新投影一份接手摘要，旧修订保留在历史中可回读 | [refresh_project_context](../../agent/src/omni/adapters/http.py) |
| `GET /api/v1/agents/{agent_id}/project-context/history` | 待映射 | 查询 `session_id`、`project_key`、`after`（修订游标）、`limit`（1–100）；按修订升序返回摘要历史 | [project_context_history](../../agent/src/omni/adapters/http.py) |
| `GET /api/v1/agents/{agent_id}/runtime-tools` | 已调用 | 查询 `session_id`（可省，新会话语义）、`mode`（default／auto／chat／retrieval／agent）、`query`、`cursor`、`limit`、`lookup`（精确工具名）、`snapshot`（仅配合 `lookup`，只读插件缓存核对）、`task_key`（可选，按工程任务扩展绑定复核）；只读返回作用域、档位说明、工具公开参数、`draft` 可填字段、`definition` 指纹与 `list_version`；插件工具附 `snapshot` 状态（verified／drift_confirmed／cache_missing／not_authorized／unavailable），MCP 与内置工具为 not_applicable；不创建会话、Run、模型或提供方调用；未知／跨 Agent／私有 Worker 或 Ticket 会话 404，QQ 会话只读不可用 | [runtime_tools](../../agent/src/omni/adapters/http.py#L646) · [预览](../../agent/src/omni/application/runtime_tools.py) · [插件快照](../../agent/src/omni/application/extensions.py) · 已调用：[WorkWeb/ui/api.js#runtimeTools](../../WorkWeb/ui/api.js) |
| `GET /api/v1/agents/{agent_id}/sessions/{session_id}/task-plan` | 待映射 | 只读工程计划：修订、目标版本、条目（验收条件/依赖/下一步/预算/截止）、派生状态（下一动作、阻塞项、过期与陈旧条目）与仍缺证据；无计划返回 revision 0 | [session_task_plan](../../agent/src/omni/adapters/http.py) |
| `GET /api/v1/agents/{agent_id}/evaluation` | 待映射 | 查询 `limit`（1–50，默认 20）；所有者内核评测汇总：有界窗口内交付/失败/取消计数与交付率、provider/scripted 计量分布、已知费用与未知费用运行数、耗时、预期/待决审批、意外接管与误报完成计数；样本来自 Run/动作/模型/审批/交付回执，Run 详情另含单次 evaluation | [evaluation](../../agent/src/omni/adapters/http.py) |
| `GET /api/v1/agents/{agent_id}/dev-queue` | 待映射 | 查询 `limit`（1–40，默认 20）；只读长程开发队列：运行/等待原因（审批、澄清、子任务依赖、远端派发、隔离清理、待核查）、计划进度、交付证据计数、模型调用与已知费用、交付率、计划内审批数与意外接管原因；不派发、不审批、不重放 | [dev_queue](../../agent/src/omni/adapters/http.py) |
| `GET /api/v1/agents/{agent_id}/sessions/{session_id}/messages` | 已调用 | 分页查询 limit、before、erasure_count；无查询保留原最近 50 条响应 | [messages](../../agent/src/omni/adapters/http.py#L635) |
| `GET /api/v1/agents/{agent_id}/summaries/{summary_id}` | 已调用 | 按当前对象／流程读取 | [summary](../../agent/src/omni/adapters/http.py#L551) |
| `POST /api/v1/agents/{agent_id}/turns` | 已调用 | `TurnInput` · `session_id`、`key`、`message`、`image_ids`、`mode`、`skill_ids`、`task_key`、`goal_update` | [turn](../../agent/src/omni/adapters/http.py#L601) |

## W05 · 实例、空间、模型与配置

通过连接、空间、模型、运行设置与凭据表单操作。区分实例级凭据、Agent 级配置与 Run 只读快照。

2026-12-01 核实及修复：凭据八条“已调用”保留为接线事实；原先连接、操作目标、确认绑定、状态与分页缺口已在当前工作区修复，routing 草稿也已复核其编辑闭环，见[修复与验收](WORKWEB_REVIEW_FIXES_2026-12-01.md)。旧提交未自动更新，正式包及项目发布另验；表头历史调用数不代表最新功能完成度。

| 方法与完整路径 | WorkWeb 当前 | 查询／载荷线索 | 处理函数 |
| --- | --- | --- | --- |
| `GET /api/v1/agents` | 已调用 | 按当前对象／流程读取 | [agents](../../agent/src/omni/adapters/http.py#L524) |
| `POST /api/v1/agents` | 已调用 | `AgentInput` · `name` | [create_agent](../../agent/src/omni/adapters/http.py#L528) |
| `GET /api/v1/agents/{agent_id}` | 已调用 | 按当前对象／流程读取 | [get_agent](../../agent/src/omni/adapters/http.py#L533) |
| `PUT /api/v1/agents/{agent_id}` | 已调用 | `AgentRenameInput` · `name`、`revision` | [rename_agent](../../agent/src/omni/adapters/http.py#L537) |
| `GET /api/v1/agents/{agent_id}/configurations` | 已调用 | 查询 `kind`、`after`、`limit` | [configurations](../../agent/src/omni/adapters/http_routes/configurations.py#L49) |
| `POST /api/v1/agents/{agent_id}/configurations` | 已调用 | `ConfigurationInput` · `kind`、`name`、`enabled`、`value`、`image_policy` | [create_configuration](../../agent/src/omni/adapters/http_routes/configurations.py#L77) |
| `POST /api/v1/agents/{agent_id}/configurations/preview` | 已调用 | 正文 `schema`、`kind`、`name`、`enabled`、`value`，模型可附 `image_policy` | [preview_configuration](../../agent/src/omni/adapters/http_routes/configurations.py#L96) |
| `GET /api/v1/agents/{agent_id}/configurations/template` | 已调用 | 查询 `kind` | [configuration_template](../../agent/src/omni/adapters/http_routes/configurations.py#L89) |
| `GET /api/v1/agents/{agent_id}/configurations/{config_id}` | 已调用 | 按当前对象／流程读取 | [get_configuration](../../agent/src/omni/adapters/http_routes/configurations.py#L101) |
| `PUT /api/v1/agents/{agent_id}/configurations/{config_id}` | 已调用 | `ConfigurationEdit` · `name`、`enabled`、`revision`、`value`、`image_policy` | [save_configuration](../../agent/src/omni/adapters/http_routes/configurations.py#L105) |
| `DELETE /api/v1/agents/{agent_id}/configurations/{config_id}` | 已调用 | 查询 `revision`。动作使用路径或查询，处理函数不读取正文 | [archive_configuration](../../agent/src/omni/adapters/http_routes/configurations.py#L118) |
| `GET /api/v1/agents/{agent_id}/configurations/{config_id}/diagnosis` | 已调用 | 按当前对象／流程读取 | [configuration_diagnosis](../../agent/src/omni/adapters/http_routes/configurations.py#L135) |
| `GET /api/v1/agents/{agent_id}/configurations/{config_id}/preset` | 已调用 | 按当前对象／流程读取 | [apply_preset](../../agent/src/omni/adapters/http_routes/configurations.py#L139) |
| `POST /api/v1/agents/{agent_id}/configurations/{config_id}/probe` | 已调用 | 动作使用路径或查询，处理函数不读取正文；探测回执 `content` 取 `reply.text`（2026-12-01 修复原 `reply.content` 恒空的字段名错误） | [configuration_probe](../../agent/src/omni/adapters/http_routes/configurations.py#L143) |
| `GET /api/v1/agents/{agent_id}/configurations/{config_id}/revisions` | 已调用 | 查询 `after`、`limit` | [configuration_history](../../agent/src/omni/adapters/http_routes/configurations.py#L125) |
| `GET /api/v1/agents/{agent_id}/routing` | 已调用 | 按当前对象／流程读取 | [route_policy](../../agent/src/omni/adapters/http_routes/configurations.py#L65) |
| `PUT /api/v1/agents/{agent_id}/routing` | 已调用 | `RoutingInput` · `revision`、`value` | [save_route_policy](../../agent/src/omni/adapters/http_routes/configurations.py#L69) |
| `GET /api/v1/agents/{agent_id}/runs/{run_id}/configuration` | 已调用 | 按当前对象／流程读取 | [run_configuration](../../agent/src/omni/adapters/http_routes/configurations.py#L204) |
| `GET /api/v1/agents/{agent_id}/runs/{run_id}/routing` | 已调用 | 按当前对象／流程读取 | [route_report](../../agent/src/omni/adapters/http_routes/configurations.py#L73) |
| `GET /api/v1/agents/{agent_id}/settings` | 已调用 | 按当前对象／流程读取 | [settings](../../agent/src/omni/adapters/http_routes/configurations.py#L208) |
| `PUT /api/v1/agents/{agent_id}/settings` | 已调用 | `SettingsInput` · `revision`、`value` | [save_settings](../../agent/src/omni/adapters/http_routes/configurations.py#L212) |
| `GET /api/v1/agents/{agent_id}/settings/revisions` | 已调用 | 查询 `after`、`limit` | [settings_history](../../agent/src/omni/adapters/http_routes/configurations.py#L195) |
| `GET /api/v1/credentials` | 已调用 | 查询 `after`、`limit` | [credential_list](../../agent/src/omni/adapters/http_routes/credentials.py#L35) |
| `PUT /api/v1/credentials` | 已调用 | 查询 `reference`。`CredentialInput` · `value` | [put_credential](../../agent/src/omni/adapters/http_routes/credentials.py#L81) |
| `DELETE /api/v1/credentials` | 已调用 | 查询 `reference`。动作使用路径或查询，处理函数不读取正文 | [delete_credential](../../agent/src/omni/adapters/http_routes/credentials.py#L89) |
| `POST /api/v1/credentials/register` | 已调用 | `CredentialRegistration` · `reference` | [credential_register](../../agent/src/omni/adapters/http_routes/credentials.py#L41) |
| `GET /api/v1/credentials/{identity}` | 已调用 | 按当前对象／流程读取 | [credential_get](../../agent/src/omni/adapters/http_routes/credentials.py#L46) |
| `GET /api/v1/credentials/{identity}/operations` | 已调用 | 查询 `after`、`limit` | [credential_operations](../../agent/src/omni/adapters/http_routes/credentials.py#L50) |
| `POST /api/v1/credentials/{identity}/review` | 已调用 | `CredentialReview` · `revision`、`authority_epoch`、`fingerprint`、`policy`、`decision`、`evidence` | [credential_review](../../agent/src/omni/adapters/http_routes/credentials.py#L68) |
| `GET /api/v1/credentials/{identity}/reviews` | 已调用 | 查询 `after`、`limit` | [credential_reviews](../../agent/src/omni/adapters/http_routes/credentials.py#L59) |
| `GET /api/v1/owner-token/local` | 已调用 | 按当前对象／流程读取 | [owner_token_local](../../agent/src/omni/adapters/http.py#L484) |
| `GET /api/v1/version` | 已调用 | 按当前对象／流程读取 | [version](../../agent/src/omni/adapters/http.py#L474) |

## W06 · 运行、协作、审批与交付

从会话决定卡、进展、Worker、任务、核查或交付物进入。选择受权对象，按原修订和范围提交并回读。

| 方法与完整路径 | WorkWeb 当前 | 查询／载荷线索 | 处理函数 |
| --- | --- | --- | --- |
| `GET /api/v1/agents/{agent_id}/action-reviews` | 已调用 | 查询 `after`、`limit` | [action_review_list](../../agent/src/omni/adapters/http_routes/action_reviews.py#L16) |
| `GET /api/v1/agents/{agent_id}/actions/{action_id}/review` | 已调用 | 按当前对象／流程读取；详情含 proof、head、last_review 与 history 首页 | [action_review_detail](../../agent/src/omni/adapters/http_routes/action_reviews.py#L25) |
| `POST /api/v1/agents/{agent_id}/actions/{action_id}/review` | 已调用 | 正文 `decision`、`evidence`、`review_id`、`revision`、`history_epoch`、`fingerprint`、`policy` | [action_review_commit](../../agent/src/omni/adapters/http_routes/action_reviews.py#L39) |
| `GET /api/v1/agents/{agent_id}/actions/{action_id}/reviews` | 已调用 | 查询 `after`、`limit` | [action_review_history](../../agent/src/omni/adapters/http_routes/action_reviews.py#L29) |
| `GET /api/v1/agents/{agent_id}/approvals` | 已调用 | 按当前对象／流程读取 | [approvals](../../agent/src/omni/adapters/http.py#L723) |
| `POST /api/v1/agents/{agent_id}/approvals/{approval_id}` | 已调用 | `ApprovalInput` · `allowed`、`policy_revision` | [approve](../../agent/src/omni/adapters/http.py#L727) |
| `GET /api/v1/agents/{agent_id}/clarifications` | 已调用 | 按当前对象／流程读取 | [clarifications](../../agent/src/omni/adapters/http.py#L732) |
| `POST /api/v1/agents/{agent_id}/clarifications/{clarification_id}/cancel` | 已调用 | `ClarifyCancelInput` · `revision`、`notice` | [cancel_clarify](../../agent/src/omni/adapters/http.py#L745) |
| `POST /api/v1/agents/{agent_id}/clarifications/{clarification_id}/respond` | 已调用 | `ClarifyRespondInput` · `answers`、`revision`、`policy_revision` | [respond_clarify](../../agent/src/omni/adapters/http.py#L736) |
| `GET /api/v1/agents/{agent_id}/omniweave/main-session` | 已调用 | 按当前对象／流程读取 | [main_session](../../agent/src/omni/adapters/http_routes/omniweave.py#L27) |
| `PUT /api/v1/agents/{agent_id}/omniweave/main-session` | 已调用 | `MainSessionInput` · `session_id` | [select_main_session](../../agent/src/omni/adapters/http_routes/omniweave.py#L31) |
| `GET /api/v1/agents/{agent_id}/omniweave/rules` | 已调用 | 按当前对象／流程读取 | [rules](../../agent/src/omni/adapters/http_routes/omniweave.py#L39) |
| `PUT /api/v1/agents/{agent_id}/omniweave/rules` | 已调用 | `RuleInput` · `source`、`source_key`、`mode`、`external_thread_key` | [set_rule](../../agent/src/omni/adapters/http_routes/omniweave.py#L43) |
| `GET /api/v1/agents/{agent_id}/omniweave/sessions/{session_id}/artifacts/{artifact_id}/content` | 已调用 | 按当前对象／流程读取 | [artifact_content](../../agent/src/omni/adapters/http_routes/omniweave.py#L73) |
| `GET /api/v1/agents/{agent_id}/omniweave/sessions/{session_id}/artifacts/{artifact_id}/shares` | 已调用 | 按当前对象／流程读取 | [artifact_shares](../../agent/src/omni/adapters/http_routes/omniweave.py#L87) |
| `DELETE /api/v1/agents/{agent_id}/omniweave/sessions/{session_id}/artifacts/{artifact_id}/shares/{reader_key}` | 已调用 | 动作使用路径或查询，处理函数不读取正文 | [revoke_artifact](../../agent/src/omni/adapters/http_routes/omniweave.py#L95) |
| `GET /api/v1/agents/{agent_id}/omniweave/sessions/{session_id}/ticket-options` | 已调用 | 当前协作主会话，最多50个可选根 Ticket；每项为当前目标版本 | [ticket_options](../../agent/src/omni/adapters/http_routes/omniweave.py#L69) |
| `GET /api/v1/agents/{agent_id}/omniweave/sessions/{session_id}/tickets` | 已调用 | 查询 `ticket_id`、`run_id` 二者互斥；历史根 Run 可解析到同目标当前版本，不回退最新其他目标；投影驱动「交付阶段」记账（受理／Worker 发布／最终交付各自以回执为准，见 W06.5） | [ticket](../../agent/src/omni/adapters/http_routes/omniweave.py#L53) |
| `GET /api/v1/agents/{agent_id}/omniweave/jobs/{job_id}` | 已调用 | 按公开作业号读取；详情含 phase（waiting／executing／cleaning_up／needs_review／终态）、receipt、goal_superseded 与当前目标版本 | [job_detail](../../agent/src/omni/adapters/http_routes/omniweave.py#L61) |
| `POST /api/v1/agents/{agent_id}/omniweave/jobs/{job_id}/cancel` | 已调用 | 动作使用路径或查询，处理函数不读取正文；终态作业按原回执幂等应答 | [cancel_job](../../agent/src/omni/adapters/http_routes/omniweave.py#L65) |
| `GET /api/v1/agents/{agent_id}/runs` | 已调用 | 按当前对象／流程读取 | [runs](../../agent/src/omni/adapters/http.py#L653) |
| `GET /api/v1/agents/{agent_id}/runs/{run_id}` | 已调用 | 按当前对象／流程读取 | [run](../../agent/src/omni/adapters/http.py#L657) |
| `POST /api/v1/agents/{agent_id}/runs/{run_id}/cancel` | 已调用 | 动作使用路径或查询，处理函数不读取正文 | [cancel](../../agent/src/omni/adapters/http.py#L704) |
| `GET /api/v1/agents/{agent_id}/runs/{run_id}/delegations` | 已调用 | 按当前对象／流程读取 | [run_delegations](../../agent/src/omni/adapters/http.py#L649) |
| `GET /api/v1/agents/{agent_id}/runs/{run_id}/events` | 已调用 | 查询 `cursor`、`limit` | [events](../../agent/src/omni/adapters/http.py#L691) |
| `GET /api/v1/agents/{agent_id}/sessions/{session_id}/todos` | 已调用 | 按当前对象／流程读取 | [session_todos](../../agent/src/omni/adapters/http.py#L645) |

## W07 · 记忆与来源资料

从知识与人物的记忆／资料页选择事实、文档、来源或修订，查询、编辑、组织或重建。

| 方法与完整路径 | WorkWeb 当前 | 查询／载荷线索 | 处理函数 |
| --- | --- | --- | --- |
| `GET /api/v1/agents/{agent_id}/documents` | 已调用 | 查询 `after`、`limit` | [source_documents](../../agent/src/omni/adapters/http_routes/documents.py#L37) |
| `POST /api/v1/agents/{agent_id}/documents` | 已调用 | `SourceDocumentInput` · `document_id`、`title`、`content`、`revision` | [source_document_create](../../agent/src/omni/adapters/http_routes/documents.py#L46) |
| `POST /api/v1/agents/{agent_id}/documents/import` | 已调用 | `SourceDocumentImport` · `title`、`object_id`、`document_id`、`revision` | [source_document_import](../../agent/src/omni/adapters/http_routes/documents.py#L57) |
| `GET /api/v1/agents/{agent_id}/documents/search` | 已调用 | 查询 `q`、`limit` | [source_document_search](../../agent/src/omni/adapters/http_routes/documents.py#L68) |
| `GET /api/v1/agents/{agent_id}/documents/{document_id}` | 已调用 | 查询 `revision_id` | [source_document_get](../../agent/src/omni/adapters/http_routes/documents.py#L77) |
| `PUT /api/v1/agents/{agent_id}/documents/{document_id}` | 已调用 | `SourceDocumentInput` · `document_id`、`title`、`content`、`revision` | [source_document_save](../../agent/src/omni/adapters/http_routes/documents.py#L85) |
| `DELETE /api/v1/agents/{agent_id}/documents/{document_id}` | 已调用 | 查询 `revision`。动作使用路径或查询，处理函数不读取正文 | [source_document_erase](../../agent/src/omni/adapters/http_routes/documents.py#L94) |
| `GET /api/v1/agents/{agent_id}/documents/{document_id}/indexes` | 已调用 | 查询 `after`、`limit` | [source_document_indexes](../../agent/src/omni/adapters/http_routes/documents.py#L111) |
| `POST /api/v1/agents/{agent_id}/documents/{document_id}/indexes` | 已调用 | `SourceIndexInput` · `kind` | [source_document_rebuild](../../agent/src/omni/adapters/http_routes/documents.py#L123) |
| `GET /api/v1/agents/{agent_id}/documents/{document_id}/revisions` | 已调用 | 查询 `after`、`limit` | [source_document_history](../../agent/src/omni/adapters/http_routes/documents.py#L101) |
| `GET /api/v1/agents/{agent_id}/memory` | 已调用 | 查询 `q` | [memories](../../agent/src/omni/adapters/http_routes/memory.py#L28) |
| `POST /api/v1/agents/{agent_id}/memory` | 已调用 | `MemoryInput` · `content`、`message_id`、`quote`、`action_id`、`document_revision_id` | [remember](../../agent/src/omni/adapters/http_routes/memory.py#L119) |
| `GET /api/v1/agents/{agent_id}/memory/decay` | 已调用 | 按当前对象／流程读取；WorkWeb 衰减区块回读状态 | [memory_decay_state](../../agent/src/omni/adapters/http_routes/memory.py#L40) |
| `POST /api/v1/agents/{agent_id}/memory/decay` | 已调用 | 可选布尔字段 `force`，默认 false；409 后由显式「强制重跑」触发 | [memory_decay](../../agent/src/omni/adapters/http_routes/memory.py#L44) |
| `POST /api/v1/agents/{agent_id}/memory/index` | 已调用 | 查询 `after`、`limit`。动作使用路径或查询，处理函数不读取正文 | [memory_index](../../agent/src/omni/adapters/http_routes/memory.py#L63) |
| `GET /api/v1/agents/{agent_id}/memory/organizations` | 已调用 | 查询 `after`、`limit`；WorkWeb 整理批次分页（游标取自最后一批 sequence） | [memory_organizations](../../agent/src/omni/adapters/http_routes/memory.py#L89) |
| `POST /api/v1/agents/{agent_id}/memory/organizations` | 已调用 | 正文 `key`、`sources`。来源从所选事实取得；key 按选择组合幂等 | [memory_organization_create](../../agent/src/omni/adapters/http_routes/memory.py#L83) |
| `POST /api/v1/agents/{agent_id}/memory/organizations/candidates/{candidate_id}/decision` | 已调用 | 正文 `decision`、`revision`、`fingerprint`、`epoch`；确认框决定后重新 GET 回读 | [memory_organization_decision](../../agent/src/omni/adapters/http_routes/memory.py#L113) |
| `GET /api/v1/agents/{agent_id}/memory/organizations/{batch_id}` | 已调用 | 按当前对象／流程读取；候选与来源正文随详情快照 | [memory_organization_detail](../../agent/src/omni/adapters/http_routes/memory.py#L98) |
| `POST /api/v1/agents/{agent_id}/memory/organizations/{batch_id}/cancel` | 已调用 | 正文 `revision`；确认框绑定批次快照修订 | [memory_organization_cancel](../../agent/src/omni/adapters/http_routes/memory.py#L102) |
| `POST /api/v1/agents/{agent_id}/memory/semantic-links/{link_id}/decision` | 已调用 | 正文 `decision`、`revision`、`fingerprint`、`epoch` | [semantic_decide](../../agent/src/omni/adapters/http_routes/memory.py#L77) |
| `GET /api/v1/agents/{agent_id}/memory/semantics` | 已调用 | 查询 `after`、`limit` | [semantic_batches](../../agent/src/omni/adapters/http_routes/memory.py#L57) |
| `POST /api/v1/agents/{agent_id}/memory/semantics` | 已调用 | 正文 `key`、`sources` | [semantic_propose](../../agent/src/omni/adapters/http_routes/memory.py#L69) |
| `GET /api/v1/agents/{agent_id}/memory/semantics/{batch_id}` | 已调用 | 按当前对象／流程读取 | [semantic_detail](../../agent/src/omni/adapters/http_routes/memory.py#L73) |
| `DELETE /api/v1/agents/{agent_id}/memory/{memory_id}` | 已调用 | 查询 `revision`。动作使用路径或查询，处理函数不读取正文 | [forget](../../agent/src/omni/adapters/http_routes/memory.py#L130) |
| `GET /api/v1/agents/{agent_id}/memory/{memory_id}/revisions` | 已调用 | 查询 `after`、`limit`；来源锚点（消息／动作／对象／资料修订／人工）与正文随修订返回，遗忘后正文与来源已清除 | [memory_revisions](../../agent/src/omni/adapters/http_routes/people.py#L135) |

## W08 · 人物、人格与学习

从人物／成长／反思与学习页进入档案、候选、证据和批次。

| 方法与完整路径 | WorkWeb 当前 | 查询／载荷线索 | 处理函数 |
| --- | --- | --- | --- |
| `GET /api/v1/agents/{agent_id}/memory/reviews` | 已调用 | 查询 `after`（sequence 游标）、`limit≤50`；返回 `{items, next_after}`（仅满页给游标），行含 valid 历史纪元判定 | [background_reviews](../../agent/src/omni/adapters/http_routes/learning.py#L50) |
| `POST /api/v1/agents/{agent_id}/memory/reviews` | 已调用 | 正文 `run_id`，仅已完成回合（否则 422）；同回合幂等返回同一批次；共享维护队列满 503 | [background_review_create](../../agent/src/omni/adapters/http_routes/learning.py#L44) |
| `POST /api/v1/agents/{agent_id}/memory/reviews/candidates/{candidate_id}/decision` | 已调用 | 正文 `decision`（apply/reject/undo）、`revision`、`fingerprint`、`epoch`；修订/指纹/纪元不符或批次取消均 409/422 | [background_review_decision](../../agent/src/omni/adapters/http_routes/learning.py#L72) |
| `GET /api/v1/agents/{agent_id}/memory/reviews/{batch_id}` | 已调用 | 详情含状态机、修订、历史纪元与候选列表（proposal 展开、valid 标志） | [background_review_detail](../../agent/src/omni/adapters/http_routes/learning.py#L59) |
| `POST /api/v1/agents/{agent_id}/memory/reviews/{batch_id}/cancel` | 已调用 | 正文 `revision`（批次快照）。修订不符 409、已完成 422、已取消幂等；取消把 pending 候选作废 | [background_review_cancel](../../agent/src/omni/adapters/http_routes/learning.py#L63) |
| `GET /api/v1/agents/{agent_id}/people` | 已调用 | 查询 `after`、`limit` | [list_people](../../agent/src/omni/adapters/http_routes/people.py#L48) |
| `POST /api/v1/agents/{agent_id}/people` | 已调用 | `PersonInput` · `name` | [create_person](../../agent/src/omni/adapters/http_routes/people.py#L57) |
| `GET /api/v1/agents/{agent_id}/people/owner` | 已调用 | 按当前对象／流程读取 | [owner_person](../../agent/src/omni/adapters/http_routes/people.py#L44) |
| `GET /api/v1/agents/{agent_id}/people/{person_id}` | 已调用 | 名称、修订与所有者标记按详情回读 | [get_person](../../agent/src/omni/adapters/http_routes/people.py#L61) |
| `PUT /api/v1/agents/{agent_id}/people/{person_id}` | 已调用 | `PersonEdit` · `name`、`revision`。修订不符 409，UI 保留草稿 | [rename_person](../../agent/src/omni/adapters/http_routes/people.py#L65) |
| `DELETE /api/v1/agents/{agent_id}/people/{person_id}` | 已调用 | 查询 `revision`（详情快照）。所有者受保护与修订不符均 409；UI 原生确认框执行 | [erase_person](../../agent/src/omni/adapters/http_routes/people.py#L69) |
| `GET /api/v1/agents/{agent_id}/people/{person_id}/accounts` | 已调用 | 查询 `after`、`limit` | [person_accounts](../../agent/src/omni/adapters/http_routes/people.py#L74) |
| `POST /api/v1/agents/{agent_id}/people/{person_id}/accounts` | 已调用 | `AccountInput` · `channel`、`external_id` | [bind_account](../../agent/src/omni/adapters/http_routes/people.py#L84) |
| `DELETE /api/v1/agents/{agent_id}/people/{person_id}/accounts/{account_id}` | 已调用 | 查询 `revision`（列表快照）。修订不符 409，不属于该人物 404 | [unbind_account](../../agent/src/omni/adapters/http_routes/people.py#L88) |
| `GET /api/v1/agents/{agent_id}/people/{person_id}/documents/{kind}` | 已调用 | 无文档时 entry_id 空、修订 0、正文空，如实回读 | [personal_document](../../agent/src/omni/adapters/http_routes/people.py#L95) |
| `PUT /api/v1/agents/{agent_id}/people/{person_id}/documents/{kind}` | 已调用 | `DocumentInput` · `entry_id`、`revision`、`content`。不符 409，UI 保留草稿；空正文即清除 | [save_personal_document](../../agent/src/omni/adapters/http_routes/people.py#L101) |
| `POST /api/v1/agents/{agent_id}/people/{person_id}/documents/{kind}/import` | 已调用 | `DocumentImport` · `entry_id`、`revision`、`object_id`。要求 UTF-8 文本且 ≤32000 字节，否则 422 | [import_personal_document](../../agent/src/omni/adapters/http_routes/people.py#L118) |
| `GET /api/v1/agents/{agent_id}/persona-growth` | 已调用 | 缓存与当前渲染不一致时 409 persona_growth_stale，需显式重建；ready 返回正文、计数与指纹 | [persona_growth](../../agent/src/omni/adapters/http_routes/people.py#L145) |
| `POST /api/v1/agents/{agent_id}/persona-growth/rebuild` | 已调用 | 无正文；按当前已批准反思重渲染并替换缓存，返回完整记录 | [persona_growth_rebuild](../../agent/src/omni/adapters/http_routes/people.py#L149) |
| `GET /api/v1/agents/{agent_id}/reflections` | 已调用 | 查询 `after`、`limit≤50`、`approved`；返回 `{items}`，条数达上限才可能还有下一页 | [reflections](../../agent/src/omni/adapters/http_routes/learning.py#L18) |
| `POST /api/v1/agents/{agent_id}/reflections/candidates/{candidate_id}/decision` | 已调用 | 正文 `decision`（approve/reject/retract）、`revision`、`digest`。指纹或修订不符 409；同向重复决定幂等 | [reflection_decision](../../agent/src/omni/adapters/http_routes/learning.py#L38) |
| `GET /api/v1/agents/{agent_id}/reflections/{journal_id}` | 已调用 | 详情含八栏正文、来源锚点、候选与撤回状态；来源失效 409 | [reflection_detail](../../agent/src/omni/adapters/http_routes/learning.py#L28) |
| `PUT /api/v1/agents/{agent_id}/reflections/{journal_id}` | 已调用 | 正文 `body`（八栏，encounter/missing 必填非空 ≤12000 字）、`revision`。修订不符 409；正文变化让既有候选失效 | [reflection_edit](../../agent/src/omni/adapters/http_routes/learning.py#L32) |

## W09 · 文本技能与可信插件

从工具与扩展登记、审阅和管理。回合可用技能也回到主输入。包、版本与授权要分别回读。

| 方法与完整路径 | WorkWeb 当前 | 查询／载荷线索 | 处理函数 |
| --- | --- | --- | --- |
| `GET /api/v1/agents/{agent_id}/extensions` | 已调用 | 查询 `after`（sequence 游标，仅满页给 `next_after`）、`limit≤50`；行含完整登记快照（版本/指纹/工具授权） | [extension_list](../../agent/src/omni/adapters/http_routes/extensions.py#L166) · 已调用：[WorkWeb/ui/api.js#extensionsPage](../../WorkWeb/ui/api.js) |
| `POST /api/v1/agents/{agent_id}/extensions` | 已调用 | 正文 `key`（本次登记幂等标识）、`source`（本机插件目录）、`extension_id`、`revision`；首次登记空 extension_id+revision 0；按 key+指纹幂等重放；来源不可读 503；登记撤销既有授权 | [extension_install](../../agent/src/omni/adapters/http_routes/extensions.py#L150) · 已调用：[WorkWeb/ui/api.js#registerExtension](../../WorkWeb/ui/api.js) |
| `POST /api/v1/agents/{agent_id}/extensions/market` | 已调用 | 正文 `source`（本地市场目录绝对路径）；只读清单扫描，候选含 installed/is_current_version/update_available 标记；非绝对目录 422 | [extension_market](../../agent/src/omni/adapters/http_routes/extensions.py#L154) · 已调用：[WorkWeb/ui/api.js#scanExtensionMarket](../../WorkWeb/ui/api.js) |
| `GET /api/v1/agents/{agent_id}/extensions/{extension_id}` | 已调用 | 详情含版本、修订、包/清单指纹、来源、逐工具授权（granted）与 runtime_error_code | [extension_detail](../../agent/src/omni/adapters/http_routes/extensions.py#L188) · 已调用：[WorkWeb/ui/api.js#extensionDetail](../../WorkWeb/ui/api.js) |
| `GET /api/v1/agents/{agent_id}/extensions/{extension_id}/actions` | 已调用 | 查询 `after`（动作 id 游标，仅满页给 `next_after`）、`limit≤50`；行只含工具/状态/效果/结束时间与产物元数据（≤4 条 id/media_type/bytes），不含参数与自由文本 | [extension_actions](../../agent/src/omni/adapters/http_routes/extensions.py#L192) · 已调用：[WorkWeb/ui/api.js#extensionActions](../../WorkWeb/ui/api.js) |
| `PUT /api/v1/agents/{agent_id}/extensions/{extension_id}/authorization` | 已调用 | 正文六字段快照：`revision`、`package_sha256`、`catalog_sha256`、`history_epoch`（详情快照四件套）+ `tools`（当前目录内 1–16 个，去重）+ `trust:true`；修订不符或指纹/纪元过期 409（`revision_conflict`/`extension_not_authorized`）、drifted 409、工具越目录或容量超 64 个启用工具 422；成功撤销旧授权（authority_epoch+1）并取消排队调用 | [extension_authorization](../../agent/src/omni/adapters/http_routes/extensions.py#L202) · 已调用：[WorkWeb/ui/api.js#authorizeExtension](../../WorkWeb/ui/api.js) |
| `POST /api/v1/agents/{agent_id}/extensions/{extension_id}/disable` | 已调用 | 正文 `revision`（详情快照编辑修订，≥1）；不符 409；已停用幂等返回（不新增修订或审计）；成功撤销全部授权并取消排队调用 | [extension_disable](../../agent/src/omni/adapters/http_routes/extensions.py#L208) · 已调用：[WorkWeb/ui/api.js#disableExtension](../../WorkWeb/ui/api.js) |
| `GET /api/v1/agents/{agent_id}/runs/{run_id}/skills` | 已调用 | 按当前对象／流程读取 | [skill_run_report](../../agent/src/omni/adapters/http_routes/skills.py#L117) |
| `GET /api/v1/agents/{agent_id}/skills` | 已调用 | 查询 `after`（技能 id 游标）、`limit≤50`；返回 `{items, next_after, platform}`（仅满页给游标），行含编辑修订、状态与头修订清单信息 | [skill_list](../../agent/src/omni/adapters/http_routes/skills.py#L51) · 已调用：[WorkWeb/ui/api.js#skillsPage](../../WorkWeb/ui/api.js) |
| `POST /api/v1/agents/{agent_id}/skills` | 已调用 | 正文 `content`（≤32000）、`skill_id`、`revision`；新建 revision=0，更新绑定详情快照的编辑修订，修订不符或已归档 409，正文校验 422，保存后状态为停用须重新审阅 | [skill_save](../../agent/src/omni/adapters/http_routes/skills.py#L57) · 已调用：[WorkWeb/ui/api.js#saveSkill](../../WorkWeb/ui/api.js) |
| `GET /api/v1/agents/{agent_id}/skills/available` | 已调用 | 按当前对象／流程读取 | [skill_available](../../agent/src/omni/adapters/http_routes/skills.py#L73) |
| `POST /api/v1/agents/{agent_id}/skills/import` | 已调用 | 正文 `object_id`、`format`(markdown/zip)、`skill_id`、`revision`；导入即停用修订，更新绑定编辑修订（409 同保存）；文件集合校验 422 | [skill_import](../../agent/src/omni/adapters/http_routes/skills.py#L63) · 已调用：[WorkWeb/ui/api.js#importSkill](../../WorkWeb/ui/api.js) |
| `GET /api/v1/agents/{agent_id}/skills/{skill_id}` | 已调用 | 查询 `revision_id`、`path`；返回头修订详情（`content_revision`、`manifest_sha256`、`files`）与 SKILL.md 正文 | [skill_detail](../../agent/src/omni/adapters/http_routes/skills.py#L85) · 已调用：[WorkWeb/ui/api.js#skillDetail](../../WorkWeb/ui/api.js) |
| `POST /api/v1/agents/{agent_id}/skills/{skill_id}/export` | 已调用 | 查询 `revision_id`（缺省头修订）；返回 `{object_id, filename, sha256}`，ZIP 正文经对象内容接口下载 | [skill_export](../../agent/src/omni/adapters/http_routes/skills.py#L77) · 已调用：[WorkWeb/ui/api.js#exportSkill](../../WorkWeb/ui/api.js) |
| `GET /api/v1/agents/{agent_id}/skills/{skill_id}/history` | 已调用 | 查询 `after`（修订号游标，仅满页给 `next_after`）、`limit≤50`；行含修订号、时间与清单指纹，无正文 | [skill_versions](../../agent/src/omni/adapters/http_routes/skills.py#L97) · 已调用：[WorkWeb/ui/api.js#skillHistory](../../WorkWeb/ui/api.js) |
| `POST /api/v1/agents/{agent_id}/skills/{skill_id}/rollback` | 已调用 | 正文 `revision`（详情快照编辑修订）、`revision_id`（历史修订 id）；复制为新停用修订，不改写历史；修订不符或已归档 409，上限 128 修订 422 | [skill_rollback](../../agent/src/omni/adapters/http_routes/skills.py#L113) · 已调用：[WorkWeb/ui/api.js#rollbackSkill](../../WorkWeb/ui/api.js) |
| `PUT /api/v1/agents/{agent_id}/skills/{skill_id}/state` | 已调用 | 正文 `revision`、`state`(enabled/disabled/archived)、`revision_id`、`manifest_sha256`（详情快照三件套）；不符 409；归档只能恢复为停用；最多 32 个启用 422 | [skill_change_state](../../agent/src/omni/adapters/http_routes/skills.py#L107) · 已调用：[WorkWeb/ui/api.js#changeSkillState](../../WorkWeb/ui/api.js) |

2026-12-07 DEV-06 在既有扩展管理入口（`/api/v1/agents/{agent_id}/extensions`）补一小组 Hooks 与工程任务扩展引用接口；它们与插件登记共用所有者鉴权、修订与审计，现有插件字段与路径不变。下表这些行尚无前端入口，标记为待映射，消费者与面板接入另行安排。钩子只读摘要与回执可经本组接口回读；真正派发仍走原审批、预算与动作账本。

| 方法与完整路径 | WorkWeb 当前 | 查询／载荷线索 | 处理函数 |
| --- | --- | --- | --- |
| `GET /api/v1/agents/{agent_id}/extensions/hooks` | 已调用 | 查询 `after`（页游标）、`limit≤50`；行含事件、任务范围、处理器与修订、启停、快照指纹 `sha256` | [hook_page](../../agent/src/omni/adapters/http_routes/extensions.py#L61) |
| `POST /api/v1/agents/{agent_id}/extensions/hooks` | 已调用 | 正文 `name`、`event`（tool.before_dispatch／action.settled／run.end）、`task_key`、`handler_id`、`scope`；创建即停用，处理器与修订由服务端解析 | [hook_create](../../agent/src/omni/adapters/http_routes/extensions.py#L70) |
| `GET /api/v1/agents/{agent_id}/extensions/hooks/handlers` | 已调用 | 返回已登记处理器清单（id／修订／事件／角色／超时），不接受任意代码 | [hook_handlers](../../agent/src/omni/adapters/http_routes/extensions.py#L40) |
| `GET /api/v1/agents/{agent_id}/extensions/hooks/invocations` | 待映射 | 查询 `after`、`limit≤50`、`hook_id`、`run_id`；行含事件 ID、状态、错误码、耗时与只读摘要 | [hook_invocations](../../agent/src/omni/adapters/http_routes/extensions.py#L44) |
| `GET /api/v1/agents/{agent_id}/extensions/hooks/{hook_id}` | 待映射 | 详情附 `last_invocation`（最近一次调用结果） | [hook_detail](../../agent/src/omni/adapters/http_routes/extensions.py#L74) |
| `PUT /api/v1/agents/{agent_id}/extensions/hooks/{hook_id}` | 已调用 | 正文含观测 `revision` 与订阅字段；修订不符 409，成功后处理器修订重新固定 | [hook_update](../../agent/src/omni/adapters/http_routes/extensions.py#L78) |
| `DELETE /api/v1/agents/{agent_id}/extensions/hooks/{hook_id}` | 待映射 | 正文 `revision`；删除订阅及其调用回执 | [hook_delete](../../agent/src/omni/adapters/http_routes/extensions.py#L84) |
| `POST /api/v1/agents/{agent_id}/extensions/hooks/{hook_id}/state` | 已调用 | 正文 `revision`、`enabled`；启停产生新修订，旧派发不受影响 | [hook_state](../../agent/src/omni/adapters/http_routes/extensions.py#L90) |
| `POST /api/v1/agents/{agent_id}/extensions/hooks/{hook_id}/rollback` | 已调用 | 正文 `revision`、`target_revision`；复制为新的停用修订，须重新审阅启用 | [hook_rollback](../../agent/src/omni/adapters/http_routes/extensions.py#L96) |
| `POST /api/v1/agents/{agent_id}/extensions/hooks/{hook_id}/dry-run` | 已调用 | 正文 `tool`、`writes`、`arguments`、`task_key`；只读试运行，返回选择结果与摘要，不写调用回执、不产生副作用 | [hook_dry_run](../../agent/src/omni/adapters/http_routes/extensions.py#L102) |
| `GET /api/v1/agents/{agent_id}/extensions/hooks/{hook_id}/history` | 已调用 | 查询 `after`（修订号游标）、`limit≤50`；返回每次启停／修订的配置快照与指纹 | [hook_history](../../agent/src/omni/adapters/http_routes/extensions.py#L108) |
| `GET /api/v1/agents/{agent_id}/extensions/hooks/{hook_id}/invocations` | 已调用 | 查询 `after`、`limit≤50`；按订阅分页回读调用回执 | [hook_subscription_invocations](../../agent/src/omni/adapters/http_routes/extensions.py#L118) |
| `GET /api/v1/agents/{agent_id}/extensions/tasks` | 待映射 | 返回已登记工程任务标识、绑定数与整体状态 | [task_list](../../agent/src/omni/adapters/http_routes/extensions.py#L130) |
| `GET /api/v1/agents/{agent_id}/extensions/tasks/{task_key}` | 待映射 | 逐项复核：技能修订、插件快照、MCP 授权；失效项给出可继续的后续步骤与 `blocked_tools` | [task_detail](../../agent/src/omni/adapters/http_routes/extensions.py#L134) |
| `PUT /api/v1/agents/{agent_id}/extensions/tasks/{task_key}` | 待映射 | 正文 `kind`（skill／extension／mcp）与观测身份：技能 `skill_id`+`revision_id`；插件 `extension_id`+公开工具名；MCP `config_id`+公开工具名。只冻结当前已授权修订 | [task_bind](../../agent/src/omni/adapters/http_routes/extensions.py#L138) |
| `DELETE /api/v1/agents/{agent_id}/extensions/tasks/{task_key}/{kind}` | 待映射 | 删除该任务的某一类引用；最后一项删除后任务为空并在详情返回 `task_not_found` | [task_unbind](../../agent/src/omni/adapters/http_routes/extensions.py#L144) |

## W10 · MCP

从 MCP 服务器详情进入连接、目录授权、认证与调用记录。配置写入在 W05。

| 方法与完整路径 | WorkWeb 当前 | 查询／载荷线索 | 处理函数 |
| --- | --- | --- | --- |
| `GET /api/v1/agents/{agent_id}/mcp/health` | 已调用 | 运行时健康快照：`closing`、`pending/max_pending`（在途业务）、`cleanup_pending`、`transports`（hosts 快照：`resident/max_sessions`、`oauth.pending`、`sessions[]`）；只读，无需先连接 | [mcp_health](../../agent/src/omni/adapters/http_routes/mcp.py#L128) · 已调用：[WorkWeb/ui/api.js#mcpHealth](../../WorkWeb/ui/api.js) |
| `GET /api/v1/agents/{agent_id}/mcp/servers` | 已调用 | 概览行含配置快照（名称/修订/transport/endpoint/command）与运行状态（state/error_code/connected_at/tool_count/authorized_tools/read_only_tools/fingerprint） | [mcp_servers](../../agent/src/omni/adapters/http_routes/mcp.py#L55) · 已调用：[WorkWeb/ui/api.js#mcpServersOverview](../../WorkWeb/ui/api.js) |
| `GET /api/v1/agents/{agent_id}/mcp/servers/{config_id}` | 已调用 | 同概览行的单条回读（配置快照+运行状态） | [mcp_server](../../agent/src/omni/adapters/http_routes/mcp.py#L58) · 已调用：[WorkWeb/ui/api.js#mcpServerDetail](../../WorkWeb/ui/api.js) |
| `PUT /api/v1/agents/{agent_id}/mcp/servers/{config_id}/authorization` | 已调用 | `MCPAuthorizationInput` · `catalog_fingerprint`、`tools`、`evidence` | [mcp_authorize](../../agent/src/omni/adapters/http_routes/mcp.py#L86) |
| `GET /api/v1/agents/{agent_id}/mcp/servers/{config_id}/calls` | 已调用 | id 游标分页（`after` UUID 空=首页，省略参数；`limit` 1–100 默认 50）；行含 `name/writes/state/error_code/text_chars/truncated/duration_ms/created_at/finished_at/run_id/action_id`；仅满页给 `next_after`；服务器无运行行 404 `mcp_not_connected`；终态 `done/failed/denied/unknown/cancelled`（unknown/failed/denied 必带 error_code），断开后记录保留 | [mcp_calls](../../agent/src/omni/adapters/http_routes/mcp.py#L112) · 已调用：[WorkWeb/ui/api.js#mcpCalls](../../WorkWeb/ui/api.js) |
| `GET /api/v1/agents/{agent_id}/mcp/servers/{config_id}/catalog` | 已调用 | 查询 `after`（position 游标，空省略默认 -1）、`limit≤100`；外层含 server 视图与 catalog 指纹/计数，行含 tool_id/name/exposed_name/description/input_schema/tool_fingerprint/position/authorized/read_only；`next_after` 仅满页；未连接回空目录 | [mcp_catalog](../../agent/src/omni/adapters/http_routes/mcp.py#L76) · 已调用：[WorkWeb/ui/api.js#mcpCatalog](../../WorkWeb/ui/api.js) |
| `POST /api/v1/agents/{agent_id}/mcp/servers/{config_id}/connect` | 已调用 | 正文 `revision`（配置快照修订）；不符 409 `mcp_revision_conflict`；握手+目录拉取失败是合同内回执 `connected=false`（含 error_code，服务器状态记录失败），不是异常 | [mcp_connect](../../agent/src/omni/adapters/http_routes/mcp.py#L63) · 已调用：[WorkWeb/ui/api.js#mcpConnect](../../WorkWeb/ui/api.js) |
| `POST /api/v1/agents/{agent_id}/mcp/servers/{config_id}/disconnect` | 已调用 | 无正文；停止传输回 idle；幂等（重复提交不产生新状态）；工具授权保持 | [mcp_disconnect](../../agent/src/omni/adapters/http_routes/mcp.py#L68) · 已调用：[WorkWeb/ui/api.js#mcpDisconnect](../../WorkWeb/ui/api.js) |
| `POST /api/v1/agents/{agent_id}/mcp/servers/{config_id}/oauth/start` | 已调用 | `MCPOAuthStartInput` · `redirect_uri` 可省（默认本机回环 `/oauth/callback`）；仅 streamable_http + oauth，否则 422 `mcp_oauth_not_configured`；回环地址校验 422 `mcp_oauth_redirect_invalid`；元数据发现/注册失败 502；每服务器单待授权（满 503）。返回 `authorization_url`（提供方授权页，新标签打开）、`expires_at`、`redirect_uri`、`scope`、`server`；回环 `GET /oauth/callback` 由协议提供（服务端 HTML 页，state 单次使用、过期/未知 409，成功后撤权并 epoch+1 需重连） | [mcp_oauth_start](../../agent/src/omni/adapters/http_routes/mcp.py#L122) · 已调用：[WorkWeb/ui/api.js#mcpOAuthStart](../../WorkWeb/ui/api.js) |
| `POST /api/v1/agents/{agent_id}/mcp/servers/{config_id}/reset` | 已调用 | 无正文；回 idle 并清错误码；幂等 | [mcp_reset](../../agent/src/omni/adapters/http_routes/mcp.py#L72) · 已调用：[WorkWeb/ui/api.js#mcpReset](../../WorkWeb/ui/api.js) |
| `PUT /api/v1/agents/{agent_id}/mcp/servers/{config_id}/tools/{tool_id}/authorization` | 已调用 | 正文 `catalog_fingerprint`（目录快照指纹）、`read_only`、`authorized`、`evidence`（1–200 字）；服务器须 ready；指纹不符 409 mcp_catalog_changed；工具不在当前目录 422 | [mcp_authorize_tool](../../agent/src/omni/adapters/http_routes/mcp.py#L99) · 已调用：[WorkWeb/ui/api.js#mcpAuthorizeTool](../../WorkWeb/ui/api.js) |

## W11 · 文件与媒体

从对象／媒体页进入，按用途选择来源、上传、固定、下载和管理处理作业。工作区文件工具与受管浏览器走回合合同。

| 方法与完整路径 | WorkWeb 当前 | 查询／载荷线索 | 处理函数 |
| --- | --- | --- | --- |
| `GET /api/v1/agents/{agent_id}/media/frames/{frames_id}` | 已调用 | 按当前对象／流程读取 | [media_frames](../../agent/src/omni/adapters/http_routes/media.py#L124) |
| `GET /api/v1/agents/{agent_id}/media/jobs/{job_id}` | 已调用 | 按当前对象／流程读取 | [media_job](../../agent/src/omni/adapters/http_routes/media.py#L102) |
| `POST /api/v1/agents/{agent_id}/media/jobs/{job_id}/cancel` | 已调用 | 动作使用路径或查询，处理函数不读取正文 | [media_job_cancel](../../agent/src/omni/adapters/http_routes/media.py#L106) |
| `GET /api/v1/agents/{agent_id}/media/processor` | 已调用 | 按当前对象／流程读取 | [media_processor](../../agent/src/omni/adapters/http_routes/media.py#L128) |
| `POST /api/v1/agents/{agent_id}/media/processor/probe` | 已调用 | 动作使用路径或查询，处理函数不读取正文 | [media_processor_probe](../../agent/src/omni/adapters/http_routes/media.py#L132) |
| `GET /api/v1/agents/{agent_id}/media/sources` | 已调用 | 查询 `after`、`limit` | [media_sources](../../agent/src/omni/adapters/http_routes/media.py#L53) |
| `POST /api/v1/agents/{agent_id}/media/sources` | 已调用 | `MediaSourceInput` · `config_id`、`target` | [media_source_register](../../agent/src/omni/adapters/http_routes/media.py#L48) |
| `GET /api/v1/agents/{agent_id}/media/sources/{source_id}` | 已调用 | 按当前对象／流程读取 | [media_source](../../agent/src/omni/adapters/http_routes/media.py#L67) |
| `DELETE /api/v1/agents/{agent_id}/media/sources/{source_id}` | 已调用 | 动作使用路径或查询，处理函数不读取正文 | [media_source_delete](../../agent/src/omni/adapters/http_routes/media.py#L71) |
| `GET /api/v1/agents/{agent_id}/media/sources/{source_id}/jobs` | 已调用 | 查询 `after`、`limit` | [media_jobs](../../agent/src/omni/adapters/http_routes/media.py#L92) |
| `POST /api/v1/agents/{agent_id}/media/sources/{source_id}/jobs` | 已调用 | `MediaJobInput` · `operation`、`model`、`device`、`compute_type`、`count`、`width`、`timestamps`、`select` | [media_job_submit](../../agent/src/omni/adapters/http_routes/media.py#L76) |
| `GET /api/v1/agents/{agent_id}/media/transcripts/{transcript_id}` | 已调用 | 按当前对象／流程读取 | [media_transcript](../../agent/src/omni/adapters/http_routes/media.py#L110) |
| `GET /api/v1/agents/{agent_id}/media/transcripts/{transcript_id}/window` | 已调用 | 查询 `start`、`length` | [media_transcript_window](../../agent/src/omni/adapters/http_routes/media.py#L114) |
| `POST /api/v1/agents/{agent_id}/media/uploads` | 已调用 | `MediaUploadSourceInput` · `object_id`、`title` | [media_upload_source](../../agent/src/omni/adapters/http_routes/media.py#L62) |
| `GET /api/v1/agents/{agent_id}/objects` | 已调用 | id 游标分页（`after` UUID 空=首页省略参数，`limit` 1–200）；行含 `id/media_type/bytes/pinned/revision/created_at/expires_at/sha256`（不含 references），排除 OmniWeave 交付物作用域；仅满页给 `next_after` | [list_objects](../../agent/src/omni/adapters/http.py#L575) · 已调用：[WorkWeb/ui/api.js#objectsPage](../../WorkWeb/ui/api.js) |
| `POST /api/v1/agents/{agent_id}/objects` | 已调用 | 查询 `pinned`。文件二进制正文，媒体类型来自 Content-Type | [upload_object](../../agent/src/omni/adapters/http.py#L555) |
| `GET /api/v1/agents/{agent_id}/objects/{object_id}` | 已调用 | 详情回读：元数据 + `references` 引用计数；未知或交付物作用域 404 `not_found` | [describe_object](../../agent/src/omni/adapters/http.py#L584) · 已调用：[WorkWeb/ui/api.js#objectDescribe](../../WorkWeb/ui/api.js) |
| `GET /api/v1/agents/{agent_id}/objects/{object_id}/content` | 已调用 | 二进制正文（octet-stream 附件）；读取期间对象引用换代 409 `object_scope_conflict` | [download_object](../../agent/src/omni/adapters/http.py#L588) · 已调用：[WorkWeb/ui/api.js#objectBlob](../../WorkWeb/ui/api.js) |
| `PUT /api/v1/agents/{agent_id}/objects/{object_id}/pin` | 已调用 | `ObjectPinInput` · `pinned`（bool）、`revision`（≥1，详情快照修订）；修订不符 409 `revision_conflict`；成功回读行 revision+1 | [pin_object](../../agent/src/omni/adapters/http.py#L597) · 已调用：[WorkWeb/ui/api.js#objectPin](../../WorkWeb/ui/api.js) |

## W12 · 计划与投递

从计划或投递页选择计划、发生记录、草稿、渠道、尝试或核查结果。

| 方法与完整路径 | WorkWeb 当前 | 查询／载荷线索 | 处理函数 |
| --- | --- | --- | --- |
| `GET /api/v1/agents/{agent_id}/deliveries` | 已调用 | 查询 `after`、`limit`、`include_archived` | [deliveries](../../agent/src/omni/adapters/http_routes/deliveries.py#L53) |
| `POST /api/v1/agents/{agent_id}/deliveries` | 已调用 | `DeliveryInput` · `message_id`、`config_id`、`target`、`key`、`parent_id`、`acknowledge_duplicate` | [create_delivery](../../agent/src/omni/adapters/http_routes/deliveries.py#L64) |
| `GET /api/v1/agents/{agent_id}/deliveries/capabilities` | 已调用 | 按当前对象／流程读取 | [delivery_capabilities](../../agent/src/omni/adapters/http_routes/deliveries.py#L49) |
| `GET /api/v1/agents/{agent_id}/deliveries/channels` | 已调用 | 查询 `after`、`limit` | [delivery_channels](../../agent/src/omni/adapters/http_routes/deliveries.py#L40) |
| `GET /api/v1/agents/{agent_id}/deliveries/{delivery_id}` | 已调用 | 按当前对象／流程读取 | [delivery](../../agent/src/omni/adapters/http_routes/deliveries.py#L77) |
| `DELETE /api/v1/agents/{agent_id}/deliveries/{delivery_id}` | 已调用 | 查询 `revision`。动作使用路径或查询，处理函数不读取正文 | [archive_delivery](../../agent/src/omni/adapters/http_routes/deliveries.py#L110) |
| `GET /api/v1/agents/{agent_id}/deliveries/{delivery_id}/attempts` | 已调用 | 查询 `after`、`limit` | [delivery_attempts](../../agent/src/omni/adapters/http_routes/deliveries.py#L81) |
| `POST /api/v1/agents/{agent_id}/deliveries/{delivery_id}/cancel` | 已调用 | 动作使用路径或查询，处理函数不读取正文 | [cancel_delivery](../../agent/src/omni/adapters/http_routes/deliveries.py#L99) |
| `POST /api/v1/agents/{agent_id}/deliveries/{delivery_id}/decision` | 已调用 | `DeliveryDecision` · `allowed`、`revision`、`fingerprint` | [decide_delivery](../../agent/src/omni/adapters/http_routes/deliveries.py#L92) |
| `POST /api/v1/agents/{agent_id}/deliveries/{delivery_id}/review` | 已调用 | `DeliveryReview` · `revision`、`fingerprint`、`decision`、`evidence` | [review_delivery](../../agent/src/omni/adapters/http_routes/deliveries.py#L103) |
| `GET /api/v1/agents/{agent_id}/schedules` | 已调用 | 查询 `after`、`limit`、`include_archived` | [schedules](../../agent/src/omni/adapters/http_routes/schedules.py#L29) |
| `POST /api/v1/agents/{agent_id}/schedules` | 已调用 | `ScheduleInput` · `name`、`enabled`、`value`、`revision` | [create_schedule](../../agent/src/omni/adapters/http_routes/schedules.py#L42) |
| `GET /api/v1/agents/{agent_id}/schedules/{schedule_id}` | 已调用 | 按当前对象／流程读取 | [schedule](../../agent/src/omni/adapters/http_routes/schedules.py#L49) |
| `PUT /api/v1/agents/{agent_id}/schedules/{schedule_id}` | 已调用 | `ScheduleInput` · `name`、`enabled`、`value`、`revision` | [save_schedule](../../agent/src/omni/adapters/http_routes/schedules.py#L53) |
| `DELETE /api/v1/agents/{agent_id}/schedules/{schedule_id}` | 已调用 | 查询 `revision`。动作使用路径或查询，处理函数不读取正文 | [archive_schedule](../../agent/src/omni/adapters/http_routes/schedules.py#L60) |
| `GET /api/v1/agents/{agent_id}/schedules/{schedule_id}/history` | 已调用 | 查询 `after`、`limit` | [schedule_history](../../agent/src/omni/adapters/http_routes/schedules.py#L67) |
| `GET /api/v1/agents/{agent_id}/schedules/{schedule_id}/occurrences` | 已调用 | 查询 `after`、`limit` | [schedule_occurrences](../../agent/src/omni/adapters/http_routes/schedules.py#L78) |
| `POST /api/v1/agents/{agent_id}/schedules/{schedule_id}/occurrences/{occurrence_id}/cancel` | 已调用 | 动作使用路径或查询，处理函数不读取正文 | [schedule_cancel](../../agent/src/omni/adapters/http_routes/schedules.py#L97) |
| `POST /api/v1/agents/{agent_id}/schedules/{schedule_id}/review` | 已调用 | `ScheduleReview` · `occurrence_id`、`fingerprint` | [schedule_review](../../agent/src/omni/adapters/http_routes/schedules.py#L89) |

## W13 · QQ 与 B 站

从渠道与自动化的账号／绑定、读取与拟稿页进入。外发复用投递与批准流程。

| 方法与完整路径 | WorkWeb 当前 | 查询／载荷线索 | 处理函数 |
| --- | --- | --- | --- |
| `GET /api/v1/agents/{agent_id}/bilibili/profiles/{config_id}` | 已调用 | 按当前对象／流程读取 | [bilibili_profile](../../agent/src/omni/adapters/http_routes/bilibili.py#L70) |
| `PUT /api/v1/agents/{agent_id}/bilibili/profiles/{config_id}` | 已调用 | `BilibiliProfileInput` · `enabled`、`headless`、`forms`、`revision` | [bilibili_profile_save](../../agent/src/omni/adapters/http_routes/bilibili.py#L74) |
| `GET /api/v1/agents/{agent_id}/bilibili/publications` | 已调用 | 查询 `after`、`limit` | [bilibili_publications](../../agent/src/omni/adapters/http_routes/bilibili.py#L109) |
| `POST /api/v1/agents/{agent_id}/bilibili/publications` | 已调用 | `BilibiliPublicationInput` · `config_id`、`message_id`、`kind`、`target`、`mentions`、`key` | [bilibili_prepare](../../agent/src/omni/adapters/http_routes/bilibili.py#L96) |
| `GET /api/v1/agents/{agent_id}/bilibili/publications/{identity}` | 已调用 | 按当前对象／流程读取 | [bilibili_publication](../../agent/src/omni/adapters/http_routes/bilibili.py#L118) |
| `POST /api/v1/agents/{agent_id}/bilibili/read` | 已调用 | `BilibiliReadInput` · `config_id`、`operation`、`target`、`limit` | [bilibili_read](../../agent/src/omni/adapters/http_routes/bilibili.py#L89) |
| `GET /api/v1/agents/{agent_id}/bilibili/risk/{config_id}` | 已调用 | 按当前对象／流程读取 | [bilibili_risk_state](../../agent/src/omni/adapters/http_routes/bilibili.py#L81) |
| `POST /api/v1/agents/{agent_id}/bilibili/risk/{config_id}/resume` | 已调用 | 动作使用路径或查询，处理函数不读取正文 | [bilibili_risk_resume](../../agent/src/omni/adapters/http_routes/bilibili.py#L85) |
| `GET /api/v1/agents/{agent_id}/qq/bindings` | 已调用 | 查询 `after`、`limit` | [qq_bindings](../../agent/src/omni/adapters/http_routes/qq.py#L36) |
| `POST /api/v1/agents/{agent_id}/qq/bindings` | 已调用 | `QQBindingInput` · `config_id`、`scene`、`peer_id`、`enabled`、`persona`、`cooldown_s`、`revision` | [qq_binding_create](../../agent/src/omni/adapters/http_routes/qq.py#L49) |
| `PUT /api/v1/agents/{agent_id}/qq/bindings/{binding_id}` | 已调用 | `QQBindingInput` · `config_id`、`scene`、`peer_id`、`enabled`、`persona`、`cooldown_s`、`revision` | [qq_binding_edit](../../agent/src/omni/adapters/http_routes/qq.py#L57) |
| `GET /api/v1/agents/{agent_id}/qq/status` | 已调用 | 按当前对象／流程读取 | [qq_status](../../agent/src/omni/adapters/http_routes/qq.py#L45) |

## W14 · 安卓与桌面

从已授权设备、窗口或会话入口观察、请求动作和核对结果。门户与控制授权有独立生命周期。

| 方法与完整路径 | WorkWeb 当前 | 查询／载荷线索 | 处理函数 |
| --- | --- | --- | --- |
| `GET /api/v1/agents/{agent_id}/android/access` | 已调用 | 查询 `after`、`limit` | [android_access_list](../../agent/src/omni/adapters/http_routes/android.py#L69) |
| `POST /api/v1/agents/{agent_id}/android/access/{access_id}/revoke` | 已调用 | 正文 `revision` | [android_access_revoke](../../agent/src/omni/adapters/http_routes/android.py#L75) |
| `POST /api/v1/agents/{agent_id}/android/actions` | 已调用 | 正文 `kind`、`text`、`consent`、`grant_id`、`observation_id`、`node_id`、`session_id`、`request_id`，按动作提供 `params` | [android_action](../../agent/src/omni/adapters/http_routes/android.py#L122) |
| `GET /api/v1/agents/{agent_id}/android/environments` | 已调用 | 查询 `after`、`limit` | [android_ime_environments](../../agent/src/omni/adapters/http_routes/android.py#L56) |
| `POST /api/v1/agents/{agent_id}/android/environments/{environment_id}/restore` | 已调用 | 正文 `consent`、`session_id`、`request_id`、`revision` | [android_ime_restore](../../agent/src/omni/adapters/http_routes/android.py#L62) |
| `GET /api/v1/agents/{agent_id}/android/grants` | 已调用 | 查询 `after`、`limit` | [android_grants](../../agent/src/omni/adapters/http_routes/android.py#L32) |
| `POST /api/v1/agents/{agent_id}/android/grants` | 已调用 | 正文 `consent`、`probe_id` | [android_grant](../../agent/src/omni/adapters/http_routes/android.py#L92) |
| `POST /api/v1/agents/{agent_id}/android/grants/{grant_id}/apps` | 已调用 | 正文 `consent`，可选游标 `after` | [android_apps](../../agent/src/omni/adapters/http_routes/android.py#L80) |
| `POST /api/v1/agents/{agent_id}/android/grants/{grant_id}/capture` | 已调用 | 正文 `consent`、`session_id` | [android_capture](../../agent/src/omni/adapters/http_routes/android.py#L111) |
| `POST /api/v1/agents/{agent_id}/android/grants/{grant_id}/observe` | 已调用 | 正文 `consent` | [android_observe](../../agent/src/omni/adapters/http_routes/android.py#L104) |
| `POST /api/v1/agents/{agent_id}/android/grants/{grant_id}/revoke` | 已调用 | 正文 `revision` | [android_revoke](../../agent/src/omni/adapters/http_routes/android.py#L99) |
| `GET /api/v1/agents/{agent_id}/android/grants/{grant_id}/unicode` | 已调用 | 按当前对象／流程读取 | [android_unicode_profile](../../agent/src/omni/adapters/http_routes/android.py#L45) |
| `PUT /api/v1/agents/{agent_id}/android/grants/{grant_id}/unicode` | 已调用 | 正文 `profile`、`revision`。配置含 `enabled`、`credential_ref`、`apk_sha256`、`certificate_sha256` | [android_unicode_profile_save](../../agent/src/omni/adapters/http_routes/android.py#L49) |
| `DELETE /api/v1/agents/{agent_id}/android/observations/{observation_id}` | 已调用 | 动作使用路径或查询，处理函数不读取正文 | [android_dismiss](../../agent/src/omni/adapters/http_routes/android.py#L118) |
| `POST /api/v1/agents/{agent_id}/android/probe` | 已调用 | 正文 `consent`、`config_id` | [android_probe](../../agent/src/omni/adapters/http_routes/android.py#L38) |
| `GET /api/v1/agents/{agent_id}/desktop` | 已调用 | 按当前对象／流程读取 | [desktop_status](../../agent/src/omni/adapters/http_routes/desktop.py#L29) |
| `POST /api/v1/agents/{agent_id}/desktop/actions` | 已调用 | 正文 `kind`、`text`、`consent`、`view_id`、`snapshot_id`、`target_id`、`observation_id`、`node_id`、`session_id`、`request_id`，前台动作另需 `takeover` | [desktop_action](../../agent/src/omni/adapters/http_routes/desktop.py#L97) |
| `POST /api/v1/agents/{agent_id}/desktop/capture` | 已调用 | 正文 `consent`、`view_id`、`snapshot_id`、`target_id`、`session_id` | [desktop_capture](../../agent/src/omni/adapters/http_routes/desktop.py#L63) |
| `GET /api/v1/agents/{agent_id}/desktop/control` | 已调用 | 查询 `view_id` | [desktop_control_status](../../agent/src/omni/adapters/http_routes/desktop.py#L89) |
| `POST /api/v1/agents/{agent_id}/desktop/control` | 已调用 | 正文 `consent`、`purpose`、`devices`、`view_id` | [desktop_control_open](../../agent/src/omni/adapters/http_routes/desktop.py#L85) |
| `DELETE /api/v1/agents/{agent_id}/desktop/control` | 已调用 | 查询 `view_id`、`grant_id`。动作使用路径或查询，处理函数不读取正文 | [desktop_control_close](../../agent/src/omni/adapters/http_routes/desktop.py#L93) |
| `POST /api/v1/agents/{agent_id}/desktop/observe` | 已调用 | 正文 `consent`、`view_id`、`snapshot_id`、`target_id` | [desktop_observe](../../agent/src/omni/adapters/http_routes/desktop.py#L57) |
| `GET /api/v1/agents/{agent_id}/desktop/portal` | 已调用 | 查询 `view_id` | [desktop_portal_status](../../agent/src/omni/adapters/http_routes/desktop.py#L73) |
| `POST /api/v1/agents/{agent_id}/desktop/portal` | 已调用 | 正文 `consent`、`view_id` | [desktop_portal_open](../../agent/src/omni/adapters/http_routes/desktop.py#L69) |
| `DELETE /api/v1/agents/{agent_id}/desktop/portal` | 已调用 | 查询 `view_id`、`grant_id`。动作使用路径或查询，处理函数不读取正文 | [desktop_portal_close](../../agent/src/omni/adapters/http_routes/desktop.py#L81) |
| `POST /api/v1/agents/{agent_id}/desktop/portal/capture` | 已调用 | 正文 `consent`、`view_id`、`grant_id`、`session_id` | [desktop_portal_capture](../../agent/src/omni/adapters/http_routes/desktop.py#L77) |
| `POST /api/v1/agents/{agent_id}/desktop/probe` | 已调用 | 正文 `consent`、`view_id` | [desktop_probe](../../agent/src/omni/adapters/http_routes/desktop.py#L39) |
| `DELETE /api/v1/agents/{agent_id}/desktop/snapshot` | 已调用 | 查询 `view_id`。动作使用路径或查询，处理函数不读取正文 | [desktop_forget](../../agent/src/omni/adapters/http_routes/desktop.py#L105) |
| `POST /api/v1/agents/{agent_id}/desktop/targets` | 已调用 | 正文 `consent`、`view_id`、`limit` | [desktop_targets](../../agent/src/omni/adapters/http_routes/desktop.py#L45) |
| `POST /api/v1/agents/{agent_id}/desktop/verify` | 已调用 | 正文 `consent`、`view_id`、`snapshot_id`、`target_id` | [desktop_verify](../../agent/src/omni/adapters/http_routes/desktop.py#L51) |
| `POST /api/v1/agents/{agent_id}/desktop/view` | 已调用 | 正文 `consent`、`view_id` | [desktop_begin](../../agent/src/omni/adapters/http_routes/desktop.py#L33) |

## W15 · 终端与终端核查

从所有者终端选择会话，分清连接、输入、输出、关闭与单次操作核查。

| 方法与完整路径 | WorkWeb 当前 | 查询／载荷线索 | 处理函数 |
| --- | --- | --- | --- |
| `GET /api/v1/agents/{agent_id}/terminal-operations/{operation_id}` | 已调用 | 按当前对象／流程读取 | [terminal_lookup](../../agent/src/omni/adapters/http_routes/terminals.py#L68) |
| `GET /api/v1/agents/{agent_id}/terminal-reviews` | 已调用 | 查询 `after`、`limit` | [terminal_review_list](../../agent/src/omni/adapters/http_routes/terminals.py#L17) |
| `GET /api/v1/agents/{agent_id}/terminal-reviews/{operation_id}` | 已调用 | 按当前对象／流程读取 | [terminal_review_detail](../../agent/src/omni/adapters/http_routes/terminals.py#L23) |
| `POST /api/v1/agents/{agent_id}/terminal-reviews/{operation_id}` | 已调用 | 正文 `decision`、`evidence`、`acknowledge_limits`、`review_id`、`revision`、`history_epoch`、`fingerprint`、`policy` | [terminal_review_record](../../agent/src/omni/adapters/http_routes/terminals.py#L37) |
| `GET /api/v1/agents/{agent_id}/terminal-reviews/{operation_id}/history` | 已调用 | 查询 `after`、`limit` | [terminal_review_history](../../agent/src/omni/adapters/http_routes/terminals.py#L27) |
| `DELETE /api/v1/agents/{agent_id}/terminal-reviews/{operation_id}/history/{review_id}/evidence` | 已调用 | 正文必须是空 JSON 对象 `{}`，适配器生成 | [terminal_review_erase_evidence](../../agent/src/omni/adapters/http_routes/terminals.py#L43) |
| `GET /api/v1/agents/{agent_id}/terminals` | 已调用 | 查询 `after`、`limit` | [terminal_list](../../agent/src/omni/adapters/http_routes/terminals.py#L55) |
| `POST /api/v1/agents/{agent_id}/terminals` | 已调用 | 正文 `shell`、`cols`、`rows`、`trust`、`operation_id`。大小来自终端尺寸，信任由用户明确确认 | [terminal_open](../../agent/src/omni/adapters/http_routes/terminals.py#L64) |
| `GET /api/v1/agents/{agent_id}/terminals/options` | 已调用 | 按当前对象／流程读取 | [terminal_options](../../agent/src/omni/adapters/http_routes/terminals.py#L51) |
| `GET /api/v1/agents/{agent_id}/terminals/{terminal_id}` | 已调用 | 按当前对象／流程读取 | [terminal_detail](../../agent/src/omni/adapters/http_routes/terminals.py#L72) |
| `POST /api/v1/agents/{agent_id}/terminals/{terminal_id}/attach` | 已调用 | 正文必须是空 JSON 对象 `{}`，适配器生成 | [terminal_attach](../../agent/src/omni/adapters/http_routes/terminals.py#L80) |
| `POST /api/v1/agents/{agent_id}/terminals/{terminal_id}/close` | 已调用 | 正文 `operation_id`、`revision` | [terminal_close](../../agent/src/omni/adapters/http_routes/terminals.py#L118) |
| `POST /api/v1/agents/{agent_id}/terminals/{terminal_id}/detach` | 已调用 | 正文 `connection_id` | [terminal_detach](../../agent/src/omni/adapters/http_routes/terminals.py#L86) |
| `POST /api/v1/agents/{agent_id}/terminals/{terminal_id}/input` | 已调用 | 正文 `data`、`operation_id`、`connection_id` | [terminal_input](../../agent/src/omni/adapters/http_routes/terminals.py#L106) |
| `GET /api/v1/agents/{agent_id}/terminals/{terminal_id}/operations/{operation_id}` | 已调用 | 按当前对象／流程读取 | [terminal_receipt](../../agent/src/omni/adapters/http_routes/terminals.py#L76) |
| `GET /api/v1/agents/{agent_id}/terminals/{terminal_id}/output` | 已调用 | 查询 `connection_id`、`stream_id`、`after` | [terminal_output](../../agent/src/omni/adapters/http_routes/terminals.py#L93) |
| `POST /api/v1/agents/{agent_id}/terminals/{terminal_id}/resize` | 已调用 | 正文 `cols`、`rows`、`operation_id`、`connection_id` | [terminal_resize](../../agent/src/omni/adapters/http_routes/terminals.py#L112) |

## W16 · 运维、诊断与维护

从能力、令牌、诊断、审计和维护查找。健康证明与服务排空属于已审查的运行／发布流程。在对应功能说明条件和结果。

| 方法与完整路径 | WorkWeb 当前 | 查询／载荷线索 | 处理函数 |
| --- | --- | --- | --- |
| `GET /api/v1/agents/{agent_id}/audit` | 已调用 | 查询 `cursor`、`limit` | [audit](../../agent/src/omni/adapters/http_routes/operations.py#L68) |
| `GET /api/v1/agents/{agent_id}/audit/retention-preview` | 已调用 | 查询 `cursor`、`limit`、`as_of` | [audit_retention_preview](../../agent/src/omni/adapters/http_routes/operations.py#L45) |
| `GET /api/v1/agents/{agent_id}/debug` | 已调用 | 按当前对象／流程读取 | [debug_status](../../agent/src/omni/adapters/http_routes/operations.py#L83) |
| `POST /api/v1/agents/{agent_id}/debug` | 已调用 | `DebugInput` · `duration_s` | [debug_start](../../agent/src/omni/adapters/http_routes/operations.py#L87) |
| `DELETE /api/v1/agents/{agent_id}/debug/{operation_id}` | 已调用 | 动作使用路径或查询，处理函数不读取正文 | [debug_stop](../../agent/src/omni/adapters/http_routes/operations.py#L92) |
| `GET /api/v1/agents/{agent_id}/debug/{operation_id}/logs` | 已调用 | 查询 `limit`、`cursor` | [debug_logs](../../agent/src/omni/adapters/http_routes/operations.py#L96) |
| `GET /api/v1/agents/{agent_id}/events/retention-preview` | 已调用 | 查询 `cursor`、`limit`、`as_of` | [event_retention_preview](../../agent/src/omni/adapters/http_routes/operations.py#L29) |
| `GET /api/v1/agents/{agent_id}/maintenance` | 已调用 | 查询 `after`、`limit` | [maintenance_list](../../agent/src/omni/adapters/http_routes/maintenance.py#L22) |
| `POST /api/v1/agents/{agent_id}/maintenance` | 已调用 | 正文 `kind`、`key`。重建索引需 `document_id`、`revision`，继续擦除需 `erasure_job_id` | [maintenance_submit](../../agent/src/omni/adapters/http_routes/maintenance.py#L18) |
| `GET /api/v1/agents/{agent_id}/maintenance/{job_id}` | 已调用 | 按当前对象／流程读取 | [maintenance_get](../../agent/src/omni/adapters/http_routes/maintenance.py#L31) |
| `POST /api/v1/agents/{agent_id}/maintenance/{job_id}/cancel` | 已调用 | 正文 `revision` | [maintenance_cancel](../../agent/src/omni/adapters/http_routes/maintenance.py#L35) |
| `GET /api/v1/agents/{agent_id}/runs/{run_id}/retention` | 已调用 | 按当前对象／流程读取 | [run_retention](../../agent/src/omni/adapters/http_routes/operations.py#L59) |
| `PUT /api/v1/agents/{agent_id}/runs/{run_id}/retention-pin` | 已调用 | `RunPinInput` · `pinned`、`revision` | [run_retention_pin](../../agent/src/omni/adapters/http_routes/operations.py#L63) |
| `GET /api/v1/capabilities` | 已调用 | 按当前对象／流程读取 | [capabilities](../../agent/src/omni/adapters/http.py#L478) |
| `POST /api/v1/owner-token/rotate` | 已调用 | 动作使用路径或查询，处理函数不读取正文 | [owner_token_rotate](../../agent/src/omni/adapters/http.py#L517) |
| `GET /api/v1/owner-token/sessions` | 已调用 | 按当前对象／流程读取 | [owner_token_sessions](../../agent/src/omni/adapters/http.py#L510) |
| `POST /api/v1/service/drain` | 协议流程 | 服务控制生成带签名的已审核计划，与当前启动身份绑定 | [drain](../../agent/src/omni/adapters/http.py#L430) |
| `GET /api/v1/system/audit` | 已调用 | 查询 `cursor`、`limit` | [instance_audit](../../agent/src/omni/adapters/http_routes/operations.py#L131) |
| `GET /api/v1/system/diagnostics` | 已调用 | 按当前对象／流程读取 | [diagnostic_bundle](../../agent/src/omni/adapters/http_routes/operations.py#L108) |
| `GET /api/v1/system/logs` | 已调用 | 查询 `limit`、`cursor`、`level`、`component`、`run_id`、`since`、`until` | [logs](../../agent/src/omni/adapters/http_routes/operations.py#L117) |
| `GET /api/v1/system/metrics` | 已调用 | 按当前对象／流程读取 | [metrics](../../agent/src/omni/adapters/http_routes/operations.py#L79) |
| `GET /health/identity` | 协议流程 | 查询 `challenge` | [identity_proof](../../agent/src/omni/adapters/http.py#L419) |
| `GET /health/live` | 已调用 | 按当前对象／流程读取 | [live](../../agent/src/omni/adapters/http.py#L410) |
| `GET /health/ready` | 已调用 | 按当前对象／流程读取 | [ready](../../agent/src/omni/adapters/http.py#L414) |

## OpenAPI 之外的流程

V2 源码索引另列静态界面和回环协议入口。`GET /` 转到 WorkWeb 的 `/workweb/`，兼容页定位到 `/v2/`。WorkWeb 自有资源由 `/workweb/{path:path}` 提供，共享令牌和兼容页资源通过 `/assets/{path:path}` 提供。`GET /oauth/callback` 是 W10 的回环授权回执：WorkWeb 在「工具与文件 → MCP 服务器」按当前所选服务器发起授权，提供方跳回本机回环地址后回到同一面板重连复查；授权链接只随所属服务器显示，切换服务器即从界面撤下。框架生成的 `/openapi.json` 被 WorkWeb 用于同源探测，正式入口和静态演示 `/ui/` 各自验证。离线命令、只经回合执行的工具和浏览器本地偏好按[页外能力表](WORKWEB_COVERAGE.md)验收。

## 下一次基线如何复核

在仓库根的 PowerShell 中运行下面的只读检查。它列出新出现、已移除的操作，以及遗漏了哪一个方法。若有差异，把操作及用户去向登记到相应业务卡，再更新清单。字段签名变化另查请求模型、路由校验和旧页控件。单纯的集合相等不能证明表单完整。

```powershell
@'
from pathlib import Path
from tempfile import TemporaryDirectory
import re
from omni.composition.http import http_app
with TemporaryDirectory() as tmp:
    paths = http_app(Path(tmp)).openapi()['paths']
actual = {(method.upper(), path) for path, spec in paths.items() for method in spec}
doc = Path('docs/v/WORKWEB_API_MAP.md').read_text(encoding='utf-8')
listed = re.findall(r'^\| `(GET|POST|PUT|DELETE|PATCH|HEAD|OPTIONS) (\/[^`]+)` \|', doc, re.M)
print('新增或未登记', sorted(actual - set(listed)))
print('过期', sorted(set(listed) - actual))
assert actual == set(listed) and len(listed) == len(actual)
'@ | uv run --no-sync python -
```

## 配对远程执行（待映射）

| 方法与完整路径 | WorkWeb 当前 | 查询／载荷线索 | 处理函数 |
| --- | --- | --- | --- |
| `GET /api/v1/agents/{agent_id}/paired-runner/machines` | 待映射 | 列出已配对机器、能力引用与最近核对状态；不返回凭据、端点或密钥 | [paired_runner](../../agent/src/omni/adapters/http_routes/paired_runner.py) |
| `POST /api/v1/agents/{agent_id}/paired-runner/machines` | 待映射 | 所有者显式配对：登记机器键、仓库、允许操作与隔离档；凭据只在宿主 | [paired_runner](../../agent/src/omni/adapters/http_routes/paired_runner.py) |
| `GET /api/v1/agents/{agent_id}/paired-runner/machines/{machine_id}` | 待映射 | 读取一台配对机器的能力与状态 | [paired_runner](../../agent/src/omni/adapters/http_routes/paired_runner.py) |
| `DELETE /api/v1/agents/{agent_id}/paired-runner/machines/{machine_id}` | 待映射 | 删除配对记录（不回收远端凭据） | [paired_runner](../../agent/src/omni/adapters/http_routes/paired_runner.py) |
| `POST /api/v1/agents/{agent_id}/paired-runner/machines/{machine_id}/disconnect` | 待映射 | 断开连接但保留配对，可重连 | [paired_runner](../../agent/src/omni/adapters/http_routes/paired_runner.py) |
| `POST /api/v1/agents/{agent_id}/paired-runner/machines/{machine_id}/revoke` | 待映射 | 撤销配对（终态），旧凭据立即失效 | [paired_runner](../../agent/src/omni/adapters/http_routes/paired_runner.py) |
| `POST /api/v1/agents/{agent_id}/paired-runner/machines/{machine_id}/rotate` | 待映射 | 轮换共享凭据引用与代次 | [paired_runner](../../agent/src/omni/adapters/http_routes/paired_runner.py) |
| `POST /api/v1/agents/{agent_id}/paired-runner/machines/{machine_id}/refresh` | 待映射 | 重新探测执行端能力与仓库基线 | [paired_runner](../../agent/src/omni/adapters/http_routes/paired_runner.py) |
| `GET /api/v1/agents/{agent_id}/paired-runner/dispatches` | 待映射 | 列出远程派发回执与对账状态 | [paired_runner](../../agent/src/omni/adapters/http_routes/paired_runner.py) |
| `GET /api/v1/agents/{agent_id}/paired-runner/dispatches/{dispatch_id}` | 待映射 | 读取一次派发的信封/回执/基线核对 | [paired_runner](../../agent/src/omni/adapters/http_routes/paired_runner.py) |
| `POST /api/v1/agents/{agent_id}/paired-runner/dispatches/{dispatch_id}/reconcile` | 待映射 | 断连后核对原动作：not_seen 重投、completed 取回、unknown 进入核查 | [paired_runner](../../agent/src/omni/adapters/http_routes/paired_runner.py) |
| `GET /api/v1/agents/{agent_id}/paired-runner/runs/{run_id}` | 待映射 | 按 Run 汇总远程派发与产物回执 | [paired_runner](../../agent/src/omni/adapters/http_routes/paired_runner.py) |
