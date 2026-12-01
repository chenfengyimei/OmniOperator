# WorkWeb 的 V2 HTTP 逐项对照

2026-12-01 Windows，`master 9ee988d0` 加未提交工作区。默认 `http_app(临时目录).openapi()` 产生 **222 条路径、273 个方法与路径组合**。通过 WorkWeb 客户端逐项对照，**56 项已调用**（含另一会话未提交批次的会话重命名）。只登记当前静态调用关系，不按该比例计算用户功能完成度。[用户操作与字段去向](WORKWEB_COVERAGE.md) · [开发卡与验收](WORKWEB_UI_ROADMAP.md)

按卡号、路径或处理函数搜索，只阅读本次动作的几行。每个方法单独一行，保留实例与 Agent 的完整前缀。「已调用」只证明至少一条前端路径，例如 `POST /api/v1/agents/{agent_id}/turns` 已用到文本和目标修订，模式、技能、图片仍需单独验收。「待映射」要求接手者落实用户入口或已核实的消费者。只读摘要、导入时的间接上传不能代表所有操作。

查询与正文列来自当前 OpenAPI、处理函数、应用或领域校验，以及原 V2 表单。手动读取正文的路径也列出字段。部分字段会随配置或动作类型变化，按行末的处理函数追到对应校验，再与真实表单复核。路径 ID、修订、指纹、请求键、游标从选中对象或协议取得。用户可编辑的业务值必须有可见标签和适当控件。新字段的含义以当批源码为准。[请求模型与源码索引](index/API.md) · [现有适配器](../../WorkWeb/ui/api.js)

## W04 · 会话输入、历史与上下文

主会话的编辑器、队列、上下文与历史详情提供入口。上传图片和本次模型处理报告也从对应消息可达。

| 方法与完整路径 | WorkWeb 当前 | 查询／载荷线索 | 处理函数 |
| --- | --- | --- | --- |
| `GET /api/v1/agents/{agent_id}/context/constants` | 待映射 | 按当前对象／流程读取 | [context_constants](../../agent/src/omni/adapters/http.py#L709) |
| `GET /api/v1/agents/{agent_id}/events/stream` | 待映射 | 查询 `run_id`、`cursor` | [event_stream](../../agent/src/omni/adapters/http.py#L665) |
| `POST /api/v1/agents/{agent_id}/images` | 待映射 | 图片二进制正文，按内容校验，路由上限 16 MiB | [upload_image](../../agent/src/omni/adapters/http_routes/vision.py#L26) |
| `POST /api/v1/agents/{agent_id}/images/{object_id}/prepare` | 待映射 | 动作使用路径或查询，处理函数不读取正文 | [prepare_image](../../agent/src/omni/adapters/http_routes/vision.py#L46) |
| `DELETE /api/v1/agents/{agent_id}/messages/{message_id}` | 待映射 | 动作使用路径或查询，处理函数不读取正文 | [erase_message](../../agent/src/omni/adapters/http.py#L546) |
| `GET /api/v1/agents/{agent_id}/runs/{run_id}/context` | 待映射 | 按当前对象／流程读取 | [run_context](../../agent/src/omni/adapters/http.py#L542) |
| `GET /api/v1/agents/{agent_id}/runs/{run_id}/images` | 待映射 | 按当前对象／流程读取 | [run_images](../../agent/src/omni/adapters/http_routes/vision.py#L50) |
| `GET /api/v1/agents/{agent_id}/runs/{run_id}/live-output` | 待映射 | 按当前对象／流程读取 | [model_live_output](../../agent/src/omni/adapters/http.py#L661) |
| `GET /api/v1/agents/{agent_id}/sessions` | 已调用 | 按当前对象／流程读取 | [sessions](../../agent/src/omni/adapters/http.py#L631) |
| `PUT /api/v1/agents/{agent_id}/sessions/{session_id}` | 已调用 | `SessionRenameInput` · `title`（1–80 可打印字符，手动解析正文，同标题原样返回） | [rename_session](../../agent/src/omni/adapters/http.py#L639) |
| `GET /api/v1/agents/{agent_id}/sessions/{session_id}/captures` | 待映射 | 查询 `after`、`limit` | [session_captures](../../agent/src/omni/adapters/http.py#L754) |
| `DELETE /api/v1/agents/{agent_id}/sessions/{session_id}/captures/{capture_id}` | 待映射 | 动作使用路径或查询，处理函数不读取正文 | [release_capture](../../agent/src/omni/adapters/http.py#L766) |
| `GET /api/v1/agents/{agent_id}/sessions/{session_id}/context-overview` | 待映射 | 按当前对象／流程读取 | [session_context_overview](../../agent/src/omni/adapters/http.py#L718) |
| `GET /api/v1/agents/{agent_id}/sessions/{session_id}/messages` | 已调用 | 按当前对象／流程读取 | [messages](../../agent/src/omni/adapters/http.py#L635) |
| `GET /api/v1/agents/{agent_id}/summaries/{summary_id}` | 待映射 | 按当前对象／流程读取 | [summary](../../agent/src/omni/adapters/http.py#L551) |
| `POST /api/v1/agents/{agent_id}/turns` | 已调用 | `TurnInput` · `session_id`、`key`、`message`、`image_ids`、`mode`、`skill_ids`、`goal_update` | [turn](../../agent/src/omni/adapters/http.py#L601) |

## W05 · 实例、空间、模型与配置

通过连接、空间、模型、运行设置与凭据表单操作。区分实例级凭据、Agent 级配置与 Run 只读快照。

| 方法与完整路径 | WorkWeb 当前 | 查询／载荷线索 | 处理函数 |
| --- | --- | --- | --- |
| `GET /api/v1/agents` | 已调用 | 按当前对象／流程读取 | [agents](../../agent/src/omni/adapters/http.py#L524) |
| `POST /api/v1/agents` | 已调用 | `AgentInput` · `name` | [create_agent](../../agent/src/omni/adapters/http.py#L528) |
| `GET /api/v1/agents/{agent_id}` | 已调用 | 按当前对象／流程读取 | [get_agent](../../agent/src/omni/adapters/http.py#L533) |
| `PUT /api/v1/agents/{agent_id}` | 已调用 | `AgentRenameInput` · `name`、`revision` | [rename_agent](../../agent/src/omni/adapters/http.py#L537) |
| `GET /api/v1/agents/{agent_id}/configurations` | 已调用 | 查询 `kind`、`after`、`limit` | [configurations](../../agent/src/omni/adapters/http_routes/configurations.py#L49) |
| `POST /api/v1/agents/{agent_id}/configurations` | 已调用 | `ConfigurationInput` · `kind`、`name`、`enabled`、`value`、`image_policy` | [create_configuration](../../agent/src/omni/adapters/http_routes/configurations.py#L77) |
| `POST /api/v1/agents/{agent_id}/configurations/preview` | 待映射 | 正文 `schema`、`kind`、`name`、`enabled`、`value`，模型可附 `image_policy` | [preview_configuration](../../agent/src/omni/adapters/http_routes/configurations.py#L96) |
| `GET /api/v1/agents/{agent_id}/configurations/template` | 待映射 | 查询 `kind` | [configuration_template](../../agent/src/omni/adapters/http_routes/configurations.py#L89) |
| `GET /api/v1/agents/{agent_id}/configurations/{config_id}` | 已调用 | 按当前对象／流程读取 | [get_configuration](../../agent/src/omni/adapters/http_routes/configurations.py#L101) |
| `PUT /api/v1/agents/{agent_id}/configurations/{config_id}` | 已调用 | `ConfigurationEdit` · `name`、`enabled`、`revision`、`value`、`image_policy` | [save_configuration](../../agent/src/omni/adapters/http_routes/configurations.py#L105) |
| `DELETE /api/v1/agents/{agent_id}/configurations/{config_id}` | 已调用 | 查询 `revision`。动作使用路径或查询，处理函数不读取正文 | [archive_configuration](../../agent/src/omni/adapters/http_routes/configurations.py#L118) |
| `GET /api/v1/agents/{agent_id}/configurations/{config_id}/diagnosis` | 待映射 | 按当前对象／流程读取 | [configuration_diagnosis](../../agent/src/omni/adapters/http_routes/configurations.py#L135) |
| `GET /api/v1/agents/{agent_id}/configurations/{config_id}/preset` | 待映射 | 按当前对象／流程读取 | [apply_preset](../../agent/src/omni/adapters/http_routes/configurations.py#L139) |
| `POST /api/v1/agents/{agent_id}/configurations/{config_id}/probe` | 已调用 | 动作使用路径或查询，处理函数不读取正文；探测回执 `content` 取 `reply.text`（2026-12-01 修复原 `reply.content` 恒空的字段名错误） | [configuration_probe](../../agent/src/omni/adapters/http_routes/configurations.py#L143) |
| `GET /api/v1/agents/{agent_id}/configurations/{config_id}/revisions` | 待映射 | 查询 `after`、`limit` | [configuration_history](../../agent/src/omni/adapters/http_routes/configurations.py#L125) |
| `GET /api/v1/agents/{agent_id}/routing` | 待映射 | 按当前对象／流程读取 | [route_policy](../../agent/src/omni/adapters/http_routes/configurations.py#L65) |
| `PUT /api/v1/agents/{agent_id}/routing` | 待映射 | `RoutingInput` · `revision`、`value` | [save_route_policy](../../agent/src/omni/adapters/http_routes/configurations.py#L69) |
| `GET /api/v1/agents/{agent_id}/runs/{run_id}/configuration` | 待映射 | 按当前对象／流程读取 | [run_configuration](../../agent/src/omni/adapters/http_routes/configurations.py#L204) |
| `GET /api/v1/agents/{agent_id}/runs/{run_id}/routing` | 已调用 | 按当前对象／流程读取 | [route_report](../../agent/src/omni/adapters/http_routes/configurations.py#L73) |
| `GET /api/v1/agents/{agent_id}/settings` | 已调用 | 按当前对象／流程读取 | [settings](../../agent/src/omni/adapters/http_routes/configurations.py#L208) |
| `PUT /api/v1/agents/{agent_id}/settings` | 已调用 | `SettingsInput` · `revision`、`value` | [save_settings](../../agent/src/omni/adapters/http_routes/configurations.py#L212) |
| `GET /api/v1/agents/{agent_id}/settings/revisions` | 待映射 | 查询 `after`、`limit` | [settings_history](../../agent/src/omni/adapters/http_routes/configurations.py#L195) |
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
| `GET /api/v1/agents/{agent_id}/action-reviews` | 待映射 | 查询 `after`、`limit` | [action_review_list](../../agent/src/omni/adapters/http_routes/action_reviews.py#L16) |
| `GET /api/v1/agents/{agent_id}/actions/{action_id}/review` | 待映射 | 按当前对象／流程读取 | [action_review_detail](../../agent/src/omni/adapters/http_routes/action_reviews.py#L25) |
| `POST /api/v1/agents/{agent_id}/actions/{action_id}/review` | 待映射 | 正文 `decision`、`evidence`、`review_id`、`revision`、`history_epoch`、`fingerprint`、`policy` | [action_review_commit](../../agent/src/omni/adapters/http_routes/action_reviews.py#L39) |
| `GET /api/v1/agents/{agent_id}/actions/{action_id}/reviews` | 待映射 | 查询 `after`、`limit` | [action_review_history](../../agent/src/omni/adapters/http_routes/action_reviews.py#L29) |
| `GET /api/v1/agents/{agent_id}/approvals` | 已调用 | 按当前对象／流程读取 | [approvals](../../agent/src/omni/adapters/http.py#L723) |
| `POST /api/v1/agents/{agent_id}/approvals/{approval_id}` | 已调用 | `ApprovalInput` · `allowed`、`policy_revision` | [approve](../../agent/src/omni/adapters/http.py#L727) |
| `GET /api/v1/agents/{agent_id}/clarifications` | 已调用 | 按当前对象／流程读取 | [clarifications](../../agent/src/omni/adapters/http.py#L732) |
| `POST /api/v1/agents/{agent_id}/clarifications/{clarification_id}/cancel` | 已调用 | `ClarifyCancelInput` · `revision`、`notice` | [cancel_clarify](../../agent/src/omni/adapters/http.py#L745) |
| `POST /api/v1/agents/{agent_id}/clarifications/{clarification_id}/respond` | 已调用 | `ClarifyRespondInput` · `answers`、`revision`、`policy_revision` | [respond_clarify](../../agent/src/omni/adapters/http.py#L736) |
| `GET /api/v1/agents/{agent_id}/omniweave/main-session` | 已调用 | 按当前对象／流程读取 | [main_session](../../agent/src/omni/adapters/http_routes/omniweave.py#L27) |
| `PUT /api/v1/agents/{agent_id}/omniweave/main-session` | 已调用 | `MainSessionInput` · `session_id` | [select_main_session](../../agent/src/omni/adapters/http_routes/omniweave.py#L31) |
| `GET /api/v1/agents/{agent_id}/omniweave/rules` | 待映射 | 按当前对象／流程读取 | [rules](../../agent/src/omni/adapters/http_routes/omniweave.py#L39) |
| `PUT /api/v1/agents/{agent_id}/omniweave/rules` | 待映射 | `RuleInput` · `source`、`source_key`、`mode`、`external_thread_key` | [set_rule](../../agent/src/omni/adapters/http_routes/omniweave.py#L43) |
| `GET /api/v1/agents/{agent_id}/omniweave/sessions/{session_id}/artifacts/{artifact_id}/content` | 已调用 | 按当前对象／流程读取 | [artifact_content](../../agent/src/omni/adapters/http_routes/omniweave.py#L73) |
| `GET /api/v1/agents/{agent_id}/omniweave/sessions/{session_id}/artifacts/{artifact_id}/shares` | 已调用 | 按当前对象／流程读取 | [artifact_shares](../../agent/src/omni/adapters/http_routes/omniweave.py#L87) |
| `DELETE /api/v1/agents/{agent_id}/omniweave/sessions/{session_id}/artifacts/{artifact_id}/shares/{reader_key}` | 已调用 | 动作使用路径或查询，处理函数不读取正文 | [revoke_artifact](../../agent/src/omni/adapters/http_routes/omniweave.py#L95) |
| `GET /api/v1/agents/{agent_id}/omniweave/sessions/{session_id}/ticket-options` | 待映射 | 按当前对象／流程读取 | [ticket_options](../../agent/src/omni/adapters/http_routes/omniweave.py#L69) |
| `GET /api/v1/agents/{agent_id}/omniweave/sessions/{session_id}/tickets` | 已调用 | 查询 `ticket_id`、`run_id` | [ticket](../../agent/src/omni/adapters/http_routes/omniweave.py#L53) |
| `GET /api/v1/agents/{agent_id}/omniweave/jobs/{job_id}` | 待映射 | 按当前对象／流程读取 | [job_detail](../../agent/src/omni/adapters/http_routes/omniweave.py#L61) |
| `POST /api/v1/agents/{agent_id}/omniweave/jobs/{job_id}/cancel` | 待映射 | 动作使用路径或查询，处理函数不读取正文 | [cancel_job](../../agent/src/omni/adapters/http_routes/omniweave.py#L65) |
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
| `GET /api/v1/agents/{agent_id}/memory/decay` | 待映射 | 按当前对象／流程读取 | [memory_decay_state](../../agent/src/omni/adapters/http_routes/memory.py#L40) |
| `POST /api/v1/agents/{agent_id}/memory/decay` | 待映射 | 可选布尔字段 `force`，默认 false | [memory_decay](../../agent/src/omni/adapters/http_routes/memory.py#L44) |
| `POST /api/v1/agents/{agent_id}/memory/index` | 待映射 | 查询 `after`、`limit`。动作使用路径或查询，处理函数不读取正文 | [memory_index](../../agent/src/omni/adapters/http_routes/memory.py#L63) |
| `GET /api/v1/agents/{agent_id}/memory/organizations` | 待映射 | 查询 `after`、`limit` | [memory_organizations](../../agent/src/omni/adapters/http_routes/memory.py#L89) |
| `POST /api/v1/agents/{agent_id}/memory/organizations` | 待映射 | 正文 `key`、`sources`。来源从所选事实取得 | [memory_organization_create](../../agent/src/omni/adapters/http_routes/memory.py#L83) |
| `POST /api/v1/agents/{agent_id}/memory/organizations/candidates/{candidate_id}/decision` | 待映射 | 正文 `decision`、`revision`、`fingerprint`、`epoch` | [memory_organization_decision](../../agent/src/omni/adapters/http_routes/memory.py#L113) |
| `GET /api/v1/agents/{agent_id}/memory/organizations/{batch_id}` | 待映射 | 按当前对象／流程读取 | [memory_organization_detail](../../agent/src/omni/adapters/http_routes/memory.py#L98) |
| `POST /api/v1/agents/{agent_id}/memory/organizations/{batch_id}/cancel` | 待映射 | 正文 `revision` | [memory_organization_cancel](../../agent/src/omni/adapters/http_routes/memory.py#L102) |
| `POST /api/v1/agents/{agent_id}/memory/semantic-links/{link_id}/decision` | 待映射 | 正文 `decision`、`revision`、`fingerprint`、`epoch` | [semantic_decide](../../agent/src/omni/adapters/http_routes/memory.py#L77) |
| `GET /api/v1/agents/{agent_id}/memory/semantics` | 待映射 | 查询 `after`、`limit` | [semantic_batches](../../agent/src/omni/adapters/http_routes/memory.py#L57) |
| `POST /api/v1/agents/{agent_id}/memory/semantics` | 待映射 | 正文 `key`、`sources` | [semantic_propose](../../agent/src/omni/adapters/http_routes/memory.py#L69) |
| `GET /api/v1/agents/{agent_id}/memory/semantics/{batch_id}` | 待映射 | 按当前对象／流程读取 | [semantic_detail](../../agent/src/omni/adapters/http_routes/memory.py#L73) |
| `DELETE /api/v1/agents/{agent_id}/memory/{memory_id}` | 已调用 | 查询 `revision`。动作使用路径或查询，处理函数不读取正文 | [forget](../../agent/src/omni/adapters/http_routes/memory.py#L130) |
| `GET /api/v1/agents/{agent_id}/memory/{memory_id}/revisions` | 待映射 | 查询 `after`、`limit` | [memory_revisions](../../agent/src/omni/adapters/http_routes/people.py#L135) |

## W08 · 人物、人格与学习

从人物／成长／反思与学习页进入档案、候选、证据和批次。

| 方法与完整路径 | WorkWeb 当前 | 查询／载荷线索 | 处理函数 |
| --- | --- | --- | --- |
| `GET /api/v1/agents/{agent_id}/memory/reviews` | 待映射 | 查询 `after`、`limit` | [background_reviews](../../agent/src/omni/adapters/http_routes/learning.py#L50) |
| `POST /api/v1/agents/{agent_id}/memory/reviews` | 待映射 | 正文 `run_id` | [background_review_create](../../agent/src/omni/adapters/http_routes/learning.py#L44) |
| `POST /api/v1/agents/{agent_id}/memory/reviews/candidates/{candidate_id}/decision` | 待映射 | 正文 `decision`、`revision`、`fingerprint`、`epoch` | [background_review_decision](../../agent/src/omni/adapters/http_routes/learning.py#L72) |
| `GET /api/v1/agents/{agent_id}/memory/reviews/{batch_id}` | 待映射 | 按当前对象／流程读取 | [background_review_detail](../../agent/src/omni/adapters/http_routes/learning.py#L59) |
| `POST /api/v1/agents/{agent_id}/memory/reviews/{batch_id}/cancel` | 待映射 | 正文 `revision` | [background_review_cancel](../../agent/src/omni/adapters/http_routes/learning.py#L63) |
| `GET /api/v1/agents/{agent_id}/people` | 待映射 | 查询 `after`、`limit` | [list_people](../../agent/src/omni/adapters/http_routes/people.py#L48) |
| `POST /api/v1/agents/{agent_id}/people` | 待映射 | `PersonInput` · `name` | [create_person](../../agent/src/omni/adapters/http_routes/people.py#L57) |
| `GET /api/v1/agents/{agent_id}/people/owner` | 待映射 | 按当前对象／流程读取 | [owner_person](../../agent/src/omni/adapters/http_routes/people.py#L44) |
| `GET /api/v1/agents/{agent_id}/people/{person_id}` | 待映射 | 按当前对象／流程读取 | [get_person](../../agent/src/omni/adapters/http_routes/people.py#L61) |
| `PUT /api/v1/agents/{agent_id}/people/{person_id}` | 待映射 | `PersonEdit` · `name`、`revision` | [rename_person](../../agent/src/omni/adapters/http_routes/people.py#L65) |
| `DELETE /api/v1/agents/{agent_id}/people/{person_id}` | 待映射 | 查询 `revision`。动作使用路径或查询，处理函数不读取正文 | [erase_person](../../agent/src/omni/adapters/http_routes/people.py#L69) |
| `GET /api/v1/agents/{agent_id}/people/{person_id}/accounts` | 待映射 | 查询 `after`、`limit` | [person_accounts](../../agent/src/omni/adapters/http_routes/people.py#L74) |
| `POST /api/v1/agents/{agent_id}/people/{person_id}/accounts` | 待映射 | `AccountInput` · `channel`、`external_id` | [bind_account](../../agent/src/omni/adapters/http_routes/people.py#L84) |
| `DELETE /api/v1/agents/{agent_id}/people/{person_id}/accounts/{account_id}` | 待映射 | 查询 `revision`。动作使用路径或查询，处理函数不读取正文 | [unbind_account](../../agent/src/omni/adapters/http_routes/people.py#L88) |
| `GET /api/v1/agents/{agent_id}/people/{person_id}/documents/{kind}` | 待映射 | 按当前对象／流程读取 | [personal_document](../../agent/src/omni/adapters/http_routes/people.py#L95) |
| `PUT /api/v1/agents/{agent_id}/people/{person_id}/documents/{kind}` | 待映射 | `DocumentInput` · `entry_id`、`revision`、`content` | [save_personal_document](../../agent/src/omni/adapters/http_routes/people.py#L101) |
| `POST /api/v1/agents/{agent_id}/people/{person_id}/documents/{kind}/import` | 待映射 | `DocumentImport` · `entry_id`、`revision`、`object_id` | [import_personal_document](../../agent/src/omni/adapters/http_routes/people.py#L118) |
| `GET /api/v1/agents/{agent_id}/persona-growth` | 待映射 | 按当前对象／流程读取 | [persona_growth](../../agent/src/omni/adapters/http_routes/people.py#L145) |
| `POST /api/v1/agents/{agent_id}/persona-growth/rebuild` | 待映射 | 动作使用路径或查询，处理函数不读取正文 | [persona_growth_rebuild](../../agent/src/omni/adapters/http_routes/people.py#L149) |
| `GET /api/v1/agents/{agent_id}/reflections` | 待映射 | 查询 `after`、`limit`、`approved` | [reflections](../../agent/src/omni/adapters/http_routes/learning.py#L18) |
| `POST /api/v1/agents/{agent_id}/reflections/candidates/{candidate_id}/decision` | 待映射 | 正文 `decision`、`revision`、`digest` | [reflection_decision](../../agent/src/omni/adapters/http_routes/learning.py#L38) |
| `GET /api/v1/agents/{agent_id}/reflections/{journal_id}` | 待映射 | 按当前对象／流程读取 | [reflection_detail](../../agent/src/omni/adapters/http_routes/learning.py#L28) |
| `PUT /api/v1/agents/{agent_id}/reflections/{journal_id}` | 待映射 | 正文 `body`、`revision` | [reflection_edit](../../agent/src/omni/adapters/http_routes/learning.py#L32) |

## W09 · 文本技能与可信插件

从工具与扩展登记、审阅和管理。回合可用技能也回到主输入。包、版本与授权要分别回读。

| 方法与完整路径 | WorkWeb 当前 | 查询／载荷线索 | 处理函数 |
| --- | --- | --- | --- |
| `GET /api/v1/agents/{agent_id}/extensions` | 已调用 | 查询 `after`、`limit` | [extension_list](../../agent/src/omni/adapters/http_routes/extensions.py#L46) |
| `POST /api/v1/agents/{agent_id}/extensions` | 待映射 | 正文 `source`、`key`、`extension_id`、`revision`。首次登记用空 extension_id 和 revision 0 | [extension_install](../../agent/src/omni/adapters/http_routes/extensions.py#L30) |
| `POST /api/v1/agents/{agent_id}/extensions/market` | 待映射 | 正文 `source` | [extension_market](../../agent/src/omni/adapters/http_routes/extensions.py#L34) |
| `GET /api/v1/agents/{agent_id}/extensions/{extension_id}` | 待映射 | 按当前对象／流程读取 | [extension_detail](../../agent/src/omni/adapters/http_routes/extensions.py#L55) |
| `GET /api/v1/agents/{agent_id}/extensions/{extension_id}/actions` | 待映射 | 查询 `after`、`limit` | [extension_actions](../../agent/src/omni/adapters/http_routes/extensions.py#L59) |
| `PUT /api/v1/agents/{agent_id}/extensions/{extension_id}/authorization` | 待映射 | 正文 `tools`、`trust`、`revision`、`package_sha256`、`catalog_sha256`、`history_epoch` | [extension_authorization](../../agent/src/omni/adapters/http_routes/extensions.py#L69) |
| `POST /api/v1/agents/{agent_id}/extensions/{extension_id}/disable` | 待映射 | 正文 `revision` | [extension_disable](../../agent/src/omni/adapters/http_routes/extensions.py#L75) |
| `GET /api/v1/agents/{agent_id}/runs/{run_id}/skills` | 待映射 | 按当前对象／流程读取 | [skill_run_report](../../agent/src/omni/adapters/http_routes/skills.py#L117) |
| `GET /api/v1/agents/{agent_id}/skills` | 待映射 | 查询 `after`、`limit` | [skill_list](../../agent/src/omni/adapters/http_routes/skills.py#L51) |
| `POST /api/v1/agents/{agent_id}/skills` | 待映射 | `SkillSaveInput` · `content`、`skill_id`、`revision` | [skill_save](../../agent/src/omni/adapters/http_routes/skills.py#L57) |
| `GET /api/v1/agents/{agent_id}/skills/available` | 待映射 | 按当前对象／流程读取 | [skill_available](../../agent/src/omni/adapters/http_routes/skills.py#L73) |
| `POST /api/v1/agents/{agent_id}/skills/import` | 待映射 | `SkillImportInput` · `object_id`、`format`、`skill_id`、`revision` | [skill_import](../../agent/src/omni/adapters/http_routes/skills.py#L63) |
| `GET /api/v1/agents/{agent_id}/skills/{skill_id}` | 待映射 | 查询 `revision_id`、`path` | [skill_detail](../../agent/src/omni/adapters/http_routes/skills.py#L85) |
| `POST /api/v1/agents/{agent_id}/skills/{skill_id}/export` | 待映射 | 查询 `revision_id`。动作使用路径或查询，处理函数不读取正文 | [skill_export](../../agent/src/omni/adapters/http_routes/skills.py#L77) |
| `GET /api/v1/agents/{agent_id}/skills/{skill_id}/history` | 待映射 | 查询 `after`、`limit` | [skill_versions](../../agent/src/omni/adapters/http_routes/skills.py#L97) |
| `POST /api/v1/agents/{agent_id}/skills/{skill_id}/rollback` | 待映射 | `SkillRollbackInput` · `revision`、`revision_id` | [skill_rollback](../../agent/src/omni/adapters/http_routes/skills.py#L113) |
| `PUT /api/v1/agents/{agent_id}/skills/{skill_id}/state` | 待映射 | `SkillStateInput` · `revision`、`state`、`revision_id`、`manifest_sha256` | [skill_change_state](../../agent/src/omni/adapters/http_routes/skills.py#L107) |

## W10 · MCP

从 MCP 服务器详情进入连接、目录授权、认证与调用记录。配置写入在 W05。

| 方法与完整路径 | WorkWeb 当前 | 查询／载荷线索 | 处理函数 |
| --- | --- | --- | --- |
| `GET /api/v1/agents/{agent_id}/mcp/health` | 待映射 | 按当前对象／流程读取 | [mcp_health](../../agent/src/omni/adapters/http_routes/mcp.py#L128) |
| `GET /api/v1/agents/{agent_id}/mcp/servers` | 已调用 | 按当前对象／流程读取 | [mcp_servers](../../agent/src/omni/adapters/http_routes/mcp.py#L55) |
| `GET /api/v1/agents/{agent_id}/mcp/servers/{config_id}` | 待映射 | 按当前对象／流程读取 | [mcp_server](../../agent/src/omni/adapters/http_routes/mcp.py#L59) |
| `PUT /api/v1/agents/{agent_id}/mcp/servers/{config_id}/authorization` | 待映射 | `MCPAuthorizationInput` · `catalog_fingerprint`、`tools`、`evidence` | [mcp_authorize](../../agent/src/omni/adapters/http_routes/mcp.py#L86) |
| `GET /api/v1/agents/{agent_id}/mcp/servers/{config_id}/calls` | 待映射 | 查询 `after`、`limit` | [mcp_calls](../../agent/src/omni/adapters/http_routes/mcp.py#L112) |
| `GET /api/v1/agents/{agent_id}/mcp/servers/{config_id}/catalog` | 待映射 | 查询 `after`、`limit` | [mcp_catalog](../../agent/src/omni/adapters/http_routes/mcp.py#L76) |
| `POST /api/v1/agents/{agent_id}/mcp/servers/{config_id}/connect` | 待映射 | `MCPConnectInput` · `revision` | [mcp_connect](../../agent/src/omni/adapters/http_routes/mcp.py#L63) |
| `POST /api/v1/agents/{agent_id}/mcp/servers/{config_id}/disconnect` | 待映射 | 动作使用路径或查询，处理函数不读取正文 | [mcp_disconnect](../../agent/src/omni/adapters/http_routes/mcp.py#L68) |
| `POST /api/v1/agents/{agent_id}/mcp/servers/{config_id}/oauth/start` | 待映射 | `MCPOAuthStartInput` · `redirect_uri` | [mcp_oauth_start](../../agent/src/omni/adapters/http_routes/mcp.py#L122) |
| `POST /api/v1/agents/{agent_id}/mcp/servers/{config_id}/reset` | 待映射 | 动作使用路径或查询，处理函数不读取正文 | [mcp_reset](../../agent/src/omni/adapters/http_routes/mcp.py#L72) |
| `PUT /api/v1/agents/{agent_id}/mcp/servers/{config_id}/tools/{tool_id}/authorization` | 待映射 | `MCPToolDecisionInput` · `catalog_fingerprint`、`read_only`、`authorized`、`evidence` | [mcp_authorize_tool](../../agent/src/omni/adapters/http_routes/mcp.py#L99) |

## W11 · 文件与媒体

从对象／媒体页进入，按用途选择来源、上传、固定、下载和管理处理作业。工作区文件工具与受管浏览器走回合合同。

| 方法与完整路径 | WorkWeb 当前 | 查询／载荷线索 | 处理函数 |
| --- | --- | --- | --- |
| `GET /api/v1/agents/{agent_id}/media/frames/{frames_id}` | 待映射 | 按当前对象／流程读取 | [media_frames](../../agent/src/omni/adapters/http_routes/media.py#L124) |
| `GET /api/v1/agents/{agent_id}/media/jobs/{job_id}` | 待映射 | 按当前对象／流程读取 | [media_job](../../agent/src/omni/adapters/http_routes/media.py#L102) |
| `POST /api/v1/agents/{agent_id}/media/jobs/{job_id}/cancel` | 待映射 | 动作使用路径或查询，处理函数不读取正文 | [media_job_cancel](../../agent/src/omni/adapters/http_routes/media.py#L106) |
| `GET /api/v1/agents/{agent_id}/media/processor` | 待映射 | 按当前对象／流程读取 | [media_processor](../../agent/src/omni/adapters/http_routes/media.py#L128) |
| `POST /api/v1/agents/{agent_id}/media/processor/probe` | 待映射 | 动作使用路径或查询，处理函数不读取正文 | [media_processor_probe](../../agent/src/omni/adapters/http_routes/media.py#L132) |
| `GET /api/v1/agents/{agent_id}/media/sources` | 待映射 | 查询 `after`、`limit` | [media_sources](../../agent/src/omni/adapters/http_routes/media.py#L53) |
| `POST /api/v1/agents/{agent_id}/media/sources` | 待映射 | `MediaSourceInput` · `config_id`、`target` | [media_source_register](../../agent/src/omni/adapters/http_routes/media.py#L48) |
| `GET /api/v1/agents/{agent_id}/media/sources/{source_id}` | 待映射 | 按当前对象／流程读取 | [media_source](../../agent/src/omni/adapters/http_routes/media.py#L67) |
| `DELETE /api/v1/agents/{agent_id}/media/sources/{source_id}` | 待映射 | 动作使用路径或查询，处理函数不读取正文 | [media_source_delete](../../agent/src/omni/adapters/http_routes/media.py#L71) |
| `GET /api/v1/agents/{agent_id}/media/sources/{source_id}/jobs` | 待映射 | 查询 `after`、`limit` | [media_jobs](../../agent/src/omni/adapters/http_routes/media.py#L92) |
| `POST /api/v1/agents/{agent_id}/media/sources/{source_id}/jobs` | 待映射 | `MediaJobInput` · `operation`、`model`、`device`、`compute_type`、`count`、`width`、`timestamps`、`select` | [media_job_submit](../../agent/src/omni/adapters/http_routes/media.py#L76) |
| `GET /api/v1/agents/{agent_id}/media/transcripts/{transcript_id}` | 待映射 | 按当前对象／流程读取 | [media_transcript](../../agent/src/omni/adapters/http_routes/media.py#L110) |
| `GET /api/v1/agents/{agent_id}/media/transcripts/{transcript_id}/window` | 待映射 | 查询 `start`、`length` | [media_transcript_window](../../agent/src/omni/adapters/http_routes/media.py#L114) |
| `POST /api/v1/agents/{agent_id}/media/uploads` | 待映射 | `MediaUploadSourceInput` · `object_id`、`title` | [media_upload_source](../../agent/src/omni/adapters/http_routes/media.py#L62) |
| `GET /api/v1/agents/{agent_id}/objects` | 待映射 | 查询 `after`、`limit` | [list_objects](../../agent/src/omni/adapters/http.py#L575) |
| `POST /api/v1/agents/{agent_id}/objects` | 已调用 | 查询 `pinned`。文件二进制正文，媒体类型来自 Content-Type | [upload_object](../../agent/src/omni/adapters/http.py#L555) |
| `GET /api/v1/agents/{agent_id}/objects/{object_id}` | 待映射 | 按当前对象／流程读取 | [describe_object](../../agent/src/omni/adapters/http.py#L584) |
| `GET /api/v1/agents/{agent_id}/objects/{object_id}/content` | 待映射 | 按当前对象／流程读取 | [download_object](../../agent/src/omni/adapters/http.py#L588) |
| `PUT /api/v1/agents/{agent_id}/objects/{object_id}/pin` | 待映射 | `ObjectPinInput` · `pinned`、`revision` | [pin_object](../../agent/src/omni/adapters/http.py#L597) |

## W12 · 计划与投递

从计划或投递页选择计划、发生记录、草稿、渠道、尝试或核查结果。

| 方法与完整路径 | WorkWeb 当前 | 查询／载荷线索 | 处理函数 |
| --- | --- | --- | --- |
| `GET /api/v1/agents/{agent_id}/deliveries` | 待映射 | 查询 `after`、`limit`、`include_archived` | [deliveries](../../agent/src/omni/adapters/http_routes/deliveries.py#L53) |
| `POST /api/v1/agents/{agent_id}/deliveries` | 待映射 | `DeliveryInput` · `message_id`、`config_id`、`target`、`key`、`parent_id`、`acknowledge_duplicate` | [create_delivery](../../agent/src/omni/adapters/http_routes/deliveries.py#L64) |
| `GET /api/v1/agents/{agent_id}/deliveries/capabilities` | 待映射 | 按当前对象／流程读取 | [delivery_capabilities](../../agent/src/omni/adapters/http_routes/deliveries.py#L49) |
| `GET /api/v1/agents/{agent_id}/deliveries/channels` | 已调用 | 查询 `after`、`limit` | [delivery_channels](../../agent/src/omni/adapters/http_routes/deliveries.py#L40) |
| `GET /api/v1/agents/{agent_id}/deliveries/{delivery_id}` | 待映射 | 按当前对象／流程读取 | [delivery](../../agent/src/omni/adapters/http_routes/deliveries.py#L77) |
| `DELETE /api/v1/agents/{agent_id}/deliveries/{delivery_id}` | 待映射 | 查询 `revision`。动作使用路径或查询，处理函数不读取正文 | [archive_delivery](../../agent/src/omni/adapters/http_routes/deliveries.py#L110) |
| `GET /api/v1/agents/{agent_id}/deliveries/{delivery_id}/attempts` | 待映射 | 查询 `after`、`limit` | [delivery_attempts](../../agent/src/omni/adapters/http_routes/deliveries.py#L81) |
| `POST /api/v1/agents/{agent_id}/deliveries/{delivery_id}/cancel` | 待映射 | 动作使用路径或查询，处理函数不读取正文 | [cancel_delivery](../../agent/src/omni/adapters/http_routes/deliveries.py#L99) |
| `POST /api/v1/agents/{agent_id}/deliveries/{delivery_id}/decision` | 待映射 | `DeliveryDecision` · `allowed`、`revision`、`fingerprint` | [decide_delivery](../../agent/src/omni/adapters/http_routes/deliveries.py#L92) |
| `POST /api/v1/agents/{agent_id}/deliveries/{delivery_id}/review` | 待映射 | `DeliveryReview` · `revision`、`fingerprint`、`decision`、`evidence` | [review_delivery](../../agent/src/omni/adapters/http_routes/deliveries.py#L103) |
| `GET /api/v1/agents/{agent_id}/schedules` | 已调用 | 查询 `after`、`limit`、`include_archived` | [schedules](../../agent/src/omni/adapters/http_routes/schedules.py#L29) |
| `POST /api/v1/agents/{agent_id}/schedules` | 已调用 | `ScheduleInput` · `name`、`enabled`、`value`、`revision` | [create_schedule](../../agent/src/omni/adapters/http_routes/schedules.py#L42) |
| `GET /api/v1/agents/{agent_id}/schedules/{schedule_id}` | 待映射 | 按当前对象／流程读取 | [schedule](../../agent/src/omni/adapters/http_routes/schedules.py#L49) |
| `PUT /api/v1/agents/{agent_id}/schedules/{schedule_id}` | 已调用 | `ScheduleInput` · `name`、`enabled`、`value`、`revision` | [save_schedule](../../agent/src/omni/adapters/http_routes/schedules.py#L53) |
| `DELETE /api/v1/agents/{agent_id}/schedules/{schedule_id}` | 已调用 | 查询 `revision`。动作使用路径或查询，处理函数不读取正文 | [archive_schedule](../../agent/src/omni/adapters/http_routes/schedules.py#L60) |
| `GET /api/v1/agents/{agent_id}/schedules/{schedule_id}/history` | 已调用 | 查询 `after`、`limit` | [schedule_history](../../agent/src/omni/adapters/http_routes/schedules.py#L67) |
| `GET /api/v1/agents/{agent_id}/schedules/{schedule_id}/occurrences` | 已调用 | 查询 `after`、`limit` | [schedule_occurrences](../../agent/src/omni/adapters/http_routes/schedules.py#L78) |
| `POST /api/v1/agents/{agent_id}/schedules/{schedule_id}/occurrences/{occurrence_id}/cancel` | 待映射 | 动作使用路径或查询，处理函数不读取正文 | [schedule_cancel](../../agent/src/omni/adapters/http_routes/schedules.py#L97) |
| `POST /api/v1/agents/{agent_id}/schedules/{schedule_id}/review` | 待映射 | `ScheduleReview` · `occurrence_id`、`fingerprint` | [schedule_review](../../agent/src/omni/adapters/http_routes/schedules.py#L89) |

## W13 · QQ 与 B 站

从渠道与自动化的账号／绑定、读取与拟稿页进入。外发复用投递与批准流程。

| 方法与完整路径 | WorkWeb 当前 | 查询／载荷线索 | 处理函数 |
| --- | --- | --- | --- |
| `GET /api/v1/agents/{agent_id}/bilibili/profiles/{config_id}` | 待映射 | 按当前对象／流程读取 | [bilibili_profile](../../agent/src/omni/adapters/http_routes/bilibili.py#L70) |
| `PUT /api/v1/agents/{agent_id}/bilibili/profiles/{config_id}` | 待映射 | `BilibiliProfileInput` · `enabled`、`headless`、`forms`、`revision` | [bilibili_profile_save](../../agent/src/omni/adapters/http_routes/bilibili.py#L74) |
| `GET /api/v1/agents/{agent_id}/bilibili/publications` | 待映射 | 查询 `after`、`limit` | [bilibili_publications](../../agent/src/omni/adapters/http_routes/bilibili.py#L109) |
| `POST /api/v1/agents/{agent_id}/bilibili/publications` | 待映射 | `BilibiliPublicationInput` · `config_id`、`message_id`、`kind`、`target`、`mentions`、`key` | [bilibili_prepare](../../agent/src/omni/adapters/http_routes/bilibili.py#L96) |
| `GET /api/v1/agents/{agent_id}/bilibili/publications/{identity}` | 待映射 | 按当前对象／流程读取 | [bilibili_publication](../../agent/src/omni/adapters/http_routes/bilibili.py#L118) |
| `POST /api/v1/agents/{agent_id}/bilibili/read` | 待映射 | `BilibiliReadInput` · `config_id`、`operation`、`target`、`limit` | [bilibili_read](../../agent/src/omni/adapters/http_routes/bilibili.py#L89) |
| `GET /api/v1/agents/{agent_id}/bilibili/risk/{config_id}` | 待映射 | 按当前对象／流程读取 | [bilibili_risk_state](../../agent/src/omni/adapters/http_routes/bilibili.py#L81) |
| `POST /api/v1/agents/{agent_id}/bilibili/risk/{config_id}/resume` | 待映射 | 动作使用路径或查询，处理函数不读取正文 | [bilibili_risk_resume](../../agent/src/omni/adapters/http_routes/bilibili.py#L85) |
| `GET /api/v1/agents/{agent_id}/qq/bindings` | 待映射 | 查询 `after`、`limit` | [qq_bindings](../../agent/src/omni/adapters/http_routes/qq.py#L36) |
| `POST /api/v1/agents/{agent_id}/qq/bindings` | 待映射 | `QQBindingInput` · `config_id`、`scene`、`peer_id`、`enabled`、`persona`、`cooldown_s`、`revision` | [qq_binding_create](../../agent/src/omni/adapters/http_routes/qq.py#L49) |
| `PUT /api/v1/agents/{agent_id}/qq/bindings/{binding_id}` | 待映射 | `QQBindingInput` · `config_id`、`scene`、`peer_id`、`enabled`、`persona`、`cooldown_s`、`revision` | [qq_binding_edit](../../agent/src/omni/adapters/http_routes/qq.py#L57) |
| `GET /api/v1/agents/{agent_id}/qq/status` | 待映射 | 按当前对象／流程读取 | [qq_status](../../agent/src/omni/adapters/http_routes/qq.py#L45) |

## W14 · 安卓与桌面

从已授权设备、窗口或会话入口观察、请求动作和核对结果。门户与控制授权有独立生命周期。

| 方法与完整路径 | WorkWeb 当前 | 查询／载荷线索 | 处理函数 |
| --- | --- | --- | --- |
| `GET /api/v1/agents/{agent_id}/android/access` | 待映射 | 查询 `after`、`limit` | [android_access_list](../../agent/src/omni/adapters/http_routes/android.py#L69) |
| `POST /api/v1/agents/{agent_id}/android/access/{access_id}/revoke` | 待映射 | 正文 `revision` | [android_access_revoke](../../agent/src/omni/adapters/http_routes/android.py#L75) |
| `POST /api/v1/agents/{agent_id}/android/actions` | 待映射 | 正文 `kind`、`text`、`consent`、`grant_id`、`observation_id`、`node_id`、`session_id`、`request_id`，按动作提供 `params` | [android_action](../../agent/src/omni/adapters/http_routes/android.py#L122) |
| `GET /api/v1/agents/{agent_id}/android/environments` | 待映射 | 查询 `after`、`limit` | [android_ime_environments](../../agent/src/omni/adapters/http_routes/android.py#L56) |
| `POST /api/v1/agents/{agent_id}/android/environments/{environment_id}/restore` | 待映射 | 正文 `consent`、`session_id`、`request_id`、`revision` | [android_ime_restore](../../agent/src/omni/adapters/http_routes/android.py#L62) |
| `GET /api/v1/agents/{agent_id}/android/grants` | 待映射 | 查询 `after`、`limit` | [android_grants](../../agent/src/omni/adapters/http_routes/android.py#L32) |
| `POST /api/v1/agents/{agent_id}/android/grants` | 待映射 | 正文 `consent`、`probe_id` | [android_grant](../../agent/src/omni/adapters/http_routes/android.py#L92) |
| `POST /api/v1/agents/{agent_id}/android/grants/{grant_id}/apps` | 待映射 | 正文 `consent`，可选游标 `after` | [android_apps](../../agent/src/omni/adapters/http_routes/android.py#L80) |
| `POST /api/v1/agents/{agent_id}/android/grants/{grant_id}/capture` | 待映射 | 正文 `consent`、`session_id` | [android_capture](../../agent/src/omni/adapters/http_routes/android.py#L111) |
| `POST /api/v1/agents/{agent_id}/android/grants/{grant_id}/observe` | 待映射 | 正文 `consent` | [android_observe](../../agent/src/omni/adapters/http_routes/android.py#L104) |
| `POST /api/v1/agents/{agent_id}/android/grants/{grant_id}/revoke` | 待映射 | 正文 `revision` | [android_revoke](../../agent/src/omni/adapters/http_routes/android.py#L99) |
| `GET /api/v1/agents/{agent_id}/android/grants/{grant_id}/unicode` | 待映射 | 按当前对象／流程读取 | [android_unicode_profile](../../agent/src/omni/adapters/http_routes/android.py#L45) |
| `PUT /api/v1/agents/{agent_id}/android/grants/{grant_id}/unicode` | 待映射 | 正文 `profile`、`revision`。配置含 `enabled`、`credential_ref`、`apk_sha256`、`certificate_sha256` | [android_unicode_profile_save](../../agent/src/omni/adapters/http_routes/android.py#L49) |
| `DELETE /api/v1/agents/{agent_id}/android/observations/{observation_id}` | 待映射 | 动作使用路径或查询，处理函数不读取正文 | [android_dismiss](../../agent/src/omni/adapters/http_routes/android.py#L118) |
| `POST /api/v1/agents/{agent_id}/android/probe` | 待映射 | 正文 `consent`、`config_id` | [android_probe](../../agent/src/omni/adapters/http_routes/android.py#L38) |
| `GET /api/v1/agents/{agent_id}/desktop` | 待映射 | 按当前对象／流程读取 | [desktop_status](../../agent/src/omni/adapters/http_routes/desktop.py#L29) |
| `POST /api/v1/agents/{agent_id}/desktop/actions` | 待映射 | 正文 `kind`、`text`、`consent`、`view_id`、`snapshot_id`、`target_id`、`observation_id`、`node_id`、`session_id`、`request_id`，前台动作另需 `takeover` | [desktop_action](../../agent/src/omni/adapters/http_routes/desktop.py#L97) |
| `POST /api/v1/agents/{agent_id}/desktop/capture` | 待映射 | 正文 `consent`、`view_id`、`snapshot_id`、`target_id`、`session_id` | [desktop_capture](../../agent/src/omni/adapters/http_routes/desktop.py#L63) |
| `GET /api/v1/agents/{agent_id}/desktop/control` | 待映射 | 查询 `view_id` | [desktop_control_status](../../agent/src/omni/adapters/http_routes/desktop.py#L89) |
| `POST /api/v1/agents/{agent_id}/desktop/control` | 待映射 | 正文 `consent`、`purpose`、`devices`、`view_id` | [desktop_control_open](../../agent/src/omni/adapters/http_routes/desktop.py#L85) |
| `DELETE /api/v1/agents/{agent_id}/desktop/control` | 待映射 | 查询 `view_id`、`grant_id`。动作使用路径或查询，处理函数不读取正文 | [desktop_control_close](../../agent/src/omni/adapters/http_routes/desktop.py#L93) |
| `POST /api/v1/agents/{agent_id}/desktop/observe` | 待映射 | 正文 `consent`、`view_id`、`snapshot_id`、`target_id` | [desktop_observe](../../agent/src/omni/adapters/http_routes/desktop.py#L57) |
| `GET /api/v1/agents/{agent_id}/desktop/portal` | 待映射 | 查询 `view_id` | [desktop_portal_status](../../agent/src/omni/adapters/http_routes/desktop.py#L73) |
| `POST /api/v1/agents/{agent_id}/desktop/portal` | 待映射 | 正文 `consent`、`view_id` | [desktop_portal_open](../../agent/src/omni/adapters/http_routes/desktop.py#L69) |
| `DELETE /api/v1/agents/{agent_id}/desktop/portal` | 待映射 | 查询 `view_id`、`grant_id`。动作使用路径或查询，处理函数不读取正文 | [desktop_portal_close](../../agent/src/omni/adapters/http_routes/desktop.py#L81) |
| `POST /api/v1/agents/{agent_id}/desktop/portal/capture` | 待映射 | 正文 `consent`、`view_id`、`grant_id`、`session_id` | [desktop_portal_capture](../../agent/src/omni/adapters/http_routes/desktop.py#L77) |
| `POST /api/v1/agents/{agent_id}/desktop/probe` | 待映射 | 正文 `consent`、`view_id` | [desktop_probe](../../agent/src/omni/adapters/http_routes/desktop.py#L39) |
| `DELETE /api/v1/agents/{agent_id}/desktop/snapshot` | 待映射 | 查询 `view_id`。动作使用路径或查询，处理函数不读取正文 | [desktop_forget](../../agent/src/omni/adapters/http_routes/desktop.py#L105) |
| `POST /api/v1/agents/{agent_id}/desktop/targets` | 待映射 | 正文 `consent`、`view_id`、`limit` | [desktop_targets](../../agent/src/omni/adapters/http_routes/desktop.py#L45) |
| `POST /api/v1/agents/{agent_id}/desktop/verify` | 待映射 | 正文 `consent`、`view_id`、`snapshot_id`、`target_id` | [desktop_verify](../../agent/src/omni/adapters/http_routes/desktop.py#L51) |
| `POST /api/v1/agents/{agent_id}/desktop/view` | 待映射 | 正文 `consent`、`view_id` | [desktop_begin](../../agent/src/omni/adapters/http_routes/desktop.py#L33) |

## W15 · 终端与终端核查

从所有者终端选择会话，分清连接、输入、输出、关闭与单次操作核查。

| 方法与完整路径 | WorkWeb 当前 | 查询／载荷线索 | 处理函数 |
| --- | --- | --- | --- |
| `GET /api/v1/agents/{agent_id}/terminal-operations/{operation_id}` | 待映射 | 按当前对象／流程读取 | [terminal_lookup](../../agent/src/omni/adapters/http_routes/terminals.py#L68) |
| `GET /api/v1/agents/{agent_id}/terminal-reviews` | 待映射 | 查询 `after`、`limit` | [terminal_review_list](../../agent/src/omni/adapters/http_routes/terminals.py#L17) |
| `GET /api/v1/agents/{agent_id}/terminal-reviews/{operation_id}` | 待映射 | 按当前对象／流程读取 | [terminal_review_detail](../../agent/src/omni/adapters/http_routes/terminals.py#L23) |
| `POST /api/v1/agents/{agent_id}/terminal-reviews/{operation_id}` | 待映射 | 正文 `decision`、`evidence`、`acknowledge_limits`、`review_id`、`revision`、`history_epoch`、`fingerprint`、`policy` | [terminal_review_record](../../agent/src/omni/adapters/http_routes/terminals.py#L37) |
| `GET /api/v1/agents/{agent_id}/terminal-reviews/{operation_id}/history` | 待映射 | 查询 `after`、`limit` | [terminal_review_history](../../agent/src/omni/adapters/http_routes/terminals.py#L27) |
| `DELETE /api/v1/agents/{agent_id}/terminal-reviews/{operation_id}/history/{review_id}/evidence` | 待映射 | 正文必须是空 JSON 对象 `{}`，适配器生成 | [terminal_review_erase_evidence](../../agent/src/omni/adapters/http_routes/terminals.py#L43) |
| `GET /api/v1/agents/{agent_id}/terminals` | 待映射 | 查询 `after`、`limit` | [terminal_list](../../agent/src/omni/adapters/http_routes/terminals.py#L55) |
| `POST /api/v1/agents/{agent_id}/terminals` | 待映射 | 正文 `shell`、`cols`、`rows`、`trust`、`operation_id`。大小来自终端尺寸，信任由用户明确确认 | [terminal_open](../../agent/src/omni/adapters/http_routes/terminals.py#L64) |
| `GET /api/v1/agents/{agent_id}/terminals/options` | 待映射 | 按当前对象／流程读取 | [terminal_options](../../agent/src/omni/adapters/http_routes/terminals.py#L51) |
| `GET /api/v1/agents/{agent_id}/terminals/{terminal_id}` | 待映射 | 按当前对象／流程读取 | [terminal_detail](../../agent/src/omni/adapters/http_routes/terminals.py#L72) |
| `POST /api/v1/agents/{agent_id}/terminals/{terminal_id}/attach` | 待映射 | 正文必须是空 JSON 对象 `{}`，适配器生成 | [terminal_attach](../../agent/src/omni/adapters/http_routes/terminals.py#L80) |
| `POST /api/v1/agents/{agent_id}/terminals/{terminal_id}/close` | 待映射 | 正文 `operation_id`、`revision` | [terminal_close](../../agent/src/omni/adapters/http_routes/terminals.py#L118) |
| `POST /api/v1/agents/{agent_id}/terminals/{terminal_id}/detach` | 待映射 | 正文 `connection_id` | [terminal_detach](../../agent/src/omni/adapters/http_routes/terminals.py#L86) |
| `POST /api/v1/agents/{agent_id}/terminals/{terminal_id}/input` | 待映射 | 正文 `data`、`operation_id`、`connection_id` | [terminal_input](../../agent/src/omni/adapters/http_routes/terminals.py#L106) |
| `GET /api/v1/agents/{agent_id}/terminals/{terminal_id}/operations/{operation_id}` | 待映射 | 按当前对象／流程读取 | [terminal_receipt](../../agent/src/omni/adapters/http_routes/terminals.py#L76) |
| `GET /api/v1/agents/{agent_id}/terminals/{terminal_id}/output` | 待映射 | 查询 `connection_id`、`stream_id`、`after` | [terminal_output](../../agent/src/omni/adapters/http_routes/terminals.py#L93) |
| `POST /api/v1/agents/{agent_id}/terminals/{terminal_id}/resize` | 待映射 | 正文 `cols`、`rows`、`operation_id`、`connection_id` | [terminal_resize](../../agent/src/omni/adapters/http_routes/terminals.py#L112) |

## W16 · 运维、诊断与维护

从能力、令牌、诊断、审计和维护查找。健康证明与服务排空属于已审查的运行／发布流程。在对应功能说明条件和结果。

| 方法与完整路径 | WorkWeb 当前 | 查询／载荷线索 | 处理函数 |
| --- | --- | --- | --- |
| `GET /api/v1/agents/{agent_id}/audit` | 待映射 | 查询 `cursor`、`limit` | [audit](../../agent/src/omni/adapters/http_routes/operations.py#L68) |
| `GET /api/v1/agents/{agent_id}/audit/retention-preview` | 待映射 | 查询 `cursor`、`limit`、`as_of` | [audit_retention_preview](../../agent/src/omni/adapters/http_routes/operations.py#L45) |
| `GET /api/v1/agents/{agent_id}/debug` | 待映射 | 按当前对象／流程读取 | [debug_status](../../agent/src/omni/adapters/http_routes/operations.py#L83) |
| `POST /api/v1/agents/{agent_id}/debug` | 待映射 | `DebugInput` · `duration_s` | [debug_start](../../agent/src/omni/adapters/http_routes/operations.py#L87) |
| `DELETE /api/v1/agents/{agent_id}/debug/{operation_id}` | 待映射 | 动作使用路径或查询，处理函数不读取正文 | [debug_stop](../../agent/src/omni/adapters/http_routes/operations.py#L92) |
| `GET /api/v1/agents/{agent_id}/debug/{operation_id}/logs` | 待映射 | 查询 `limit`、`cursor` | [debug_logs](../../agent/src/omni/adapters/http_routes/operations.py#L96) |
| `GET /api/v1/agents/{agent_id}/events/retention-preview` | 待映射 | 查询 `cursor`、`limit`、`as_of` | [event_retention_preview](../../agent/src/omni/adapters/http_routes/operations.py#L29) |
| `GET /api/v1/agents/{agent_id}/maintenance` | 待映射 | 查询 `after`、`limit` | [maintenance_list](../../agent/src/omni/adapters/http_routes/maintenance.py#L22) |
| `POST /api/v1/agents/{agent_id}/maintenance` | 待映射 | 正文 `kind`、`key`。重建索引需 `document_id`、`revision`，继续擦除需 `erasure_job_id` | [maintenance_submit](../../agent/src/omni/adapters/http_routes/maintenance.py#L18) |
| `GET /api/v1/agents/{agent_id}/maintenance/{job_id}` | 待映射 | 按当前对象／流程读取 | [maintenance_get](../../agent/src/omni/adapters/http_routes/maintenance.py#L31) |
| `POST /api/v1/agents/{agent_id}/maintenance/{job_id}/cancel` | 待映射 | 正文 `revision` | [maintenance_cancel](../../agent/src/omni/adapters/http_routes/maintenance.py#L35) |
| `GET /api/v1/agents/{agent_id}/runs/{run_id}/retention` | 待映射 | 按当前对象／流程读取 | [run_retention](../../agent/src/omni/adapters/http_routes/operations.py#L59) |
| `PUT /api/v1/agents/{agent_id}/runs/{run_id}/retention-pin` | 待映射 | `RunPinInput` · `pinned`、`revision` | [run_retention_pin](../../agent/src/omni/adapters/http_routes/operations.py#L63) |
| `GET /api/v1/capabilities` | 已调用 | 按当前对象／流程读取 | [capabilities](../../agent/src/omni/adapters/http.py#L478) |
| `POST /api/v1/owner-token/rotate` | 待映射 | 动作使用路径或查询，处理函数不读取正文 | [owner_token_rotate](../../agent/src/omni/adapters/http.py#L517) |
| `GET /api/v1/owner-token/sessions` | 待映射 | 按当前对象／流程读取 | [owner_token_sessions](../../agent/src/omni/adapters/http.py#L510) |
| `POST /api/v1/service/drain` | 协议流程 | 服务控制生成带签名的已审核计划，与当前启动身份绑定 | [drain](../../agent/src/omni/adapters/http.py#L430) |
| `GET /api/v1/system/audit` | 待映射 | 查询 `cursor`、`limit` | [instance_audit](../../agent/src/omni/adapters/http_routes/operations.py#L131) |
| `GET /api/v1/system/diagnostics` | 待映射 | 按当前对象／流程读取 | [diagnostic_bundle](../../agent/src/omni/adapters/http_routes/operations.py#L108) |
| `GET /api/v1/system/logs` | 待映射 | 查询 `limit`、`cursor`、`level`、`component`、`run_id`、`since`、`until` | [logs](../../agent/src/omni/adapters/http_routes/operations.py#L117) |
| `GET /api/v1/system/metrics` | 待映射 | 按当前对象／流程读取 | [metrics](../../agent/src/omni/adapters/http_routes/operations.py#L79) |
| `GET /health/identity` | 协议流程 | 查询 `challenge` | [identity_proof](../../agent/src/omni/adapters/http.py#L419) |
| `GET /health/live` | 协议流程 | 按当前对象／流程读取 | [live](../../agent/src/omni/adapters/http.py#L410) |
| `GET /health/ready` | 协议流程 | 按当前对象／流程读取 | [ready](../../agent/src/omni/adapters/http.py#L414) |

## OpenAPI 之外的流程

现有 V2 源码索引另列三条不入 schema 的入口。`GET /` 负责正式工作台，`GET /assets/{path:path}` 提供静态资源，两者属 W02／W17。`GET /oauth/callback` 是 W10 的回环授权回执。框架生成的 `/openapi.json` 被 WorkWeb 用于同源探测，开发挂载 `/workweb/` 与静态演示 `/ui/` 各自验证。离线命令、只经回合执行的工具和浏览器本地偏好按[页外能力表](WORKWEB_COVERAGE.md)验收。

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
