# W22 WorkWeb 运行前可用工具开发计划

2026-12-07（UTC+8） · `UI-V3` · **已交付（开发专项通过，正式验收暂缓）**。发送前发现可用工具、查看公开参数和生成会话草稿这条用户路径已接通，见 [W22 交付记录](WORKWEB_W22_2026-12-07.md)。[任务台账](STATUS.md) · [接手提示词](WORKWEB_HANDOFF_PROMPT.md#复制到新会话)

## 当前差距

- `runtime_tools` 是当前 WorkWeb 功能目录唯一的 `pending` 条目。173 项里没有 `gap` 或依赖旧页面的条目。待补的动作是根据当前 Agent、会话和实际权限，在发送前发现工具及可公开参数。[功能目录](../../WorkWeb/ui/feature-directory.json)
- W20 已交付「工作进展 → 本轮工具」历史快照，读取实际发生的模型调用。九个已知工具名已能打开六个文件、浏览器或视觉预填表单。W22 要把这些可用入口提前到发送前，同时接入受当前授权约束的动态工具信息。[W19–W21 开发记录](WORKWEB_W19_W20_W21_2026-12-07.md) · [现有预填映射](../../WorkWeb/ui/work-pages.js)
- 实例 `GET /api/v1/capabilities` 提供实例级能力状态。内核的 `discover_tools` 在回合内使用。当前公开 HTTP 缺少从指定主会话读取当下有权工具及参数的合同。[现有接口](reference/WORKWEB_INTEGRATION.md) · [回合工具发现](reference/KERNEL.md)

## 1. 先实现服务端只读查询

1. 在同源 `/api/v1` 所有者路由下补一个只读查询。建议 `GET /agents/{agent_id}/runtime-tools`，接收可选 `session_id`、当前 `mode`、搜索词及分页条件。沿用既有客户端的请求错误、鉴权和分页方式。页面未产生首条消息时省略会话 ID，计算该 Agent 的新主会话可见范围，查询本身无需创建会话或 Run。[HTTP 所有者入口](../../agent/src/omni/adapters/http.py) · [首条消息受理](../../agent/src/omni/adapters/persistence/repository.py)
2. 先解析和校验 Agent 与会话归属，再读取工具。查询参数中的 `session_id` 须显式走现有公开范围判断，同时确认该会话确实属于本 Agent。当前鉴权依赖只自动检查路径中的资源 ID。未知、跨 Agent、私有 Worker 或 Ticket 会话沿用既有不可见规则。QQ 等只读会话给出公开的不可用状态。角色与可写性从服务端事实推导，客户端仅传选择信息。[鉴权与范围入口](../../agent/src/omni/adapters/http.py) · [OmniWeave 公开范围](../../agent/src/omni/application/omniweave.py)
3. 复用实际组装和授权读取。内置工具用已组装的 `CapabilityRegistry.tools`，应用当前设置中的 `disabled_tools` 与现有档位规则。可信插件和 MCP 分别复用 `_extension_live_grants`、`_mcp_live_grants` 的当前授权条件和已有启用、撤权、修订检查。需要提取只读公共逻辑时，让预览与原捕获路径共用。`CapabilityRegistry.capture` 和 `tools_for_run` 依赖真实 Run，预览从当前只读数据构建，禁止为预览创建临时 Run 或调用提供方。[能力注册](../../agent/src/omni/application/capabilities.py) · [回合组装](../../agent/src/omni/application/engine.py) · [插件授权](../../agent/src/omni/adapters/persistence/extension_repository.py) · [MCP 授权](../../agent/src/omni/adapters/persistence/mcp_repository.py)
4. 固定档位按既有 `requested`、`select_tools` 规则展示。跟随设置读取当前默认档位。自动档位展示当前允许的候选及适用档位，明确实际档位、工具窗口和 `discover_tools` 展开由发送后的 Run 决定。GET 只传选择条件和工具搜索词，保持消息草稿、附件和凭据在原有流程中。[档位和工具窗口](../../agent/src/omni/domain/routing.py)
5. 给接口定义小而稳定的响应。回传查询作用域、档位说明、工具展示名、来源、读写属性、可预填条件、公开参数及下页游标。按稳定顺序分页，每次读取按当前有效授权过滤。参数沿用已公开的业务字段或已有工具目录允许展示的定义，裁剪到此界面所需。凭据、内部绑定、私有 Worker 数据及参数默认值中的敏感内容留在原授权边界。只在回合内成立的控制能力保留其既有归属，用户按对应公开流程使用。
6. 工具能力用例在 application，授权读取在 persistence，HTTP 负责输入校验和错误映射。服务端保持只读，不发模型调用、MCP 请求、插件执行或业务写入。实际发送时继续由既有 Run 重新做授权、档位、预算、审批和执行校验。服务端合同先落地，界面阶段按 `AGENTS.md` 调度共享技能并消费该合同。[分层边界](reference/ARCHITECTURE.md)

## 2. 接通发送前的 WorkWeb 入口

1. 在会话区的既有工具入口放「可用工具」，让「全部功能 → 动态工具与回合专属工具」也能到达同一面板。沿用现有工作区结构。客户端在明确打开、搜索或作用域变化时读取当前 Agent、当前选择和 composer 档位。`session_id` 为空时使用前面的新会话合同。[现有 composer](../../WorkWeb/ui/index.html) · [目录路由和选中会话](../../WorkWeb/ui/app.js) · [API 客户端](../../WorkWeb/ui/api.js)
2. 提供工具名搜索、来源、公开字段、适用档位和按需更多。用既有 DOM 控件把工具描述和参数作为纯文本与数据渲染。处理加载、空列表、未连接、只读会话、401、读取失败和权限变化。以 Client、Agent、会话、档位、搜索条件作为请求归属，切换时撤下旧结果，丢弃迟到响应。重新打开或准备预填时用现有查询读回最新作用域，撤权后停止预填并提示刷新。
3. 优先复用 `TOOL_PREFILL`、W11.2 表单和现有草稿保存逻辑。授权插件或 MCP 工具已有可公开、可安全填写的字段时，可沿公开字段生成有界的可编辑草稿。缺少业务表单或公开字段的条目保留可公开说明，并引导到原所属面板。字段由其合同校验，预填只写当前主会话的输入框，保留此前草稿和附件的归属。用户使用原「发送」按钮才进入 Run。[历史工具与预填入口](../../WorkWeb/ui/work-pages.js) · [带参会话入口](WORKWEB_W112_2026-12-03.md)
4. 主会话历史仍由「工作进展 → 本轮工具」读取实际模型调用。发送前的入口用「当前可用」表达查询结果，历史用「本轮工具」表达已发生记录。两处各自用既有公开合同和权限读取。

## 3. 完成目录和交接收尾

- 真正接上查询和预填后，保留 `runtime_tools` 的 ID 和锚点，将其改为可达的 WorkWeb 入口。登记真实 HTTP 方法、路径、可填查询字段、控件焦点与回读位置。在 API 对照、功能覆盖、`UI-V3` 台账及客户端资源版本链同步改动。历史 `chat.run_snapshots` 的入口保留其已交付动作。[API 对照](WORKWEB_API_MAP.md) · [功能覆盖](WORKWEB_COVERAGE.md)
- 交付标准是从默认入口在首次发送前找到可用工具，选到有公开字段的工具后得到可编辑草稿，确认发送后由原 Run 处理。切 Agent、会话或发生撤权时，旧工具及其参数不会进入当前面板或草稿。固定档位、自动档位、历史快照各自显示真实含义。
- `UI-V3` 记录代码入口、已支持的作用域、可公开参数和草稿行为。用 `uv run --no-sync python scripts/task_status.py` 生成状态页。新增或删除文件时再生项目索引。若还有原约定场景缺合同，写清复现入口与缺少的字段，按实际开发状态交接。

## 验证投入

先完成代码，正式验收暂缓。整轮默认只在收尾时集中跑一次受影响专项，优先一个 HTTP 授权范围场景和一个 WorkWeb 用户路径，使用 `uv run --no-sync pytest -q -n 0` 加具体 nodeid。有实际失败时只定位并复跑失败项。不要循环验收，也不要把本卡推进到全量、冻结候选、候选闸门、打包、真机或跨平台验收。

- HTTP 场景用既有隔离实例覆盖一个可见工具和一个撤权或跨会话分支，确认读查询未新增 Run。若新增测试模块，遵循仓库对该模块的最小覆盖要求。
- 浏览器优先改用已有 `test_default_entry_walks_run_tools_and_directory_history`，实际走「查询工具 → 预填 → 用户发送 → 历史快照」。该用例及 `test_a_pending_feature_states_the_reason_and_the_next_step` 目前检查 `runtime_tools` 的待办文案，随入口改动调整为真实去向断言。目录守卫需要时和上述专项同批运行。保留原超时、隔离库、审批与离线闸门。[W21 路径用例](../../agent/tests/v2/ui/test_workweb_context_page.py) · [目录去向用例](../../agent/tests/v2/ui/test_workweb_feature_destinations_ui.py)
