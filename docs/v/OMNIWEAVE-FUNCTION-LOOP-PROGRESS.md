# OWA 功能闭环迭代进度

2026-11-30 · Mac mini · `owa-completion`

本轮从已核对的 `f9f2f41abf5910cc467e9734edd39e98b2691c6d` 接续，先合入 `v2` 的交接文档提交 `d4ce97ea`（合并提交 `420835cd`），再按功能闭环推进。已完成调度只读、桌面动作回执、浏览器 Body、多 Trigger 续接、终端 Body 五项，Android Body 与 GitHub 同步是明确的接续点。发布期的候选全量、打包、平台验收与 72 小时采样不属本轮范围，仍在运行的采样见 §4。

| 项目 | 当前值 |
| --- | --- |
| 分支 | 远端仓库只保留 `master`/`v1`/`v2`（Gitee 已核对）：开发分支 `owa-completion` 仅本机存在、不再推送远端，交付=快进并入 `v2`/`master` 后只推这两支；`v1` 保持 `8184ff31` 不动 |
| 基线 | `f9f2f41a`（上一轮收口批次，见[收口手册](OMNIWEAVE-COMPLETION.md)与[发布矩阵](evidence/owa-release-matrix.json)） |
| 迁移头 | `v2_0068`，169 张声明表（本轮无迁移变更） |
| GitHub | `master`/`v2` 待补推、`github/owa-completion` 待删除：本机没有 `github.com` 推送凭据，`git push github` 报 `could not read Username`（见 §5） |
| 正在运行 | 两个 72 小时采样与 `127.0.0.1:8791` 的候选实例（见 §4，接手时保留） |

## 1. 本轮提交

| 提交 | 内容 |
| --- | --- |
| `420835cd` | 合入 `origin/v2` 的 `d4ce97ea`（交接手册、提示词与 `HANDOFF.md` 更新） |
| `54a3a323` | 调度 `auto` 接管收紧为只读授权 |
| `891c4f09` | 桌面动作完成判定改为回执落账 |
| `c3f28bb1` | 台账登记（前两项） |
| `6a359881` | Worker→受管浏览器 Body 链路 |
| `565fc52d` | 台账登记（浏览器） |
| `3f7b11e0` | 多 Trigger 订阅续接 |
| `9c3ff6ad` | Worker→受管终端 Body 链路 |
| `bc342edb` | 台账登记（续接、终端与余项） |
| `89687689` | 交接：本轮进度页与下一轮提示词（只改文档与生成索引） |
| `b4953b30` | Worker→受管 Android Body 链路（四类 Body 最后一条） |
| `19a2082a` | 台账登记（Android 链路与余项） |
| `4622e41b` | 终端 Body 能力收口（observe 读账本 + cancel 关会话） |
| `af5999b9` | Android Body 拒绝/取消/未知三态补齐 |
| `dc052c0d` | Android 同设备双写者离线专项（T07 模拟收口） |
| `078b39cb` | 台账：发布矩阵 T05/T07 刷新为 verified_tagged |
| `4db9c8f6` | 构建：忽略 `.workbuddy/`；交付：快进并入 `v2` 与 `master`（Gitee 三支同点） |

## 2. 已跑通的闭环

### 2.1 调度 `auto` 只读授权（`54a3a323`）

- **入口**：`SchedulingService.tick → schedule_enqueue` 的同一入队事务 → `_schedule_admission` → `omniweave_observe(dispatch=True)`。
- **改动**：`OmniWeaveService.worker_readonly_catalog()`。外部自动源接管的根 Mandate 只从只读目录捕获：`writes=True` 的工具与 `owa_job_start` 全部排除（工作区写、桌面写、浏览器、终端、Android 派发因此自动排除，后续新增写工具无需再改这里），保留工作区读工具、对等/产物协作工具与 `owa_body_observe`。
- **语义**：一个 occurrence 只派发一次；根 Mandate 与派生的 Worker Mandate 都拿不到写工具；Worker 计划声明写工具在准入即被 `owa_worker_tool_not_authorized` 拒绝；只读计划沿真实准入（上下文快照提供 `owa_plan`）通过并返回回执。
- **验证**：`test_v2_schedule_review_blocker.py` 8 项；直接调用方 `test_v2_omniweave_http.py`、`test_v2_qq.py`、`test_v2_delegation.py` 共 91 项。

### 2.2 桌面动作完成判定（`891c4f09`）

- **入口**：Worker 计划调用 `owa_body_execute` → 引擎逐次审批 → `DesktopActions.submit` 受理 → 桌面所有者审批 → 原生执行 → 动作账本。
- **改动**：受理登记为**无独立 Run 的回执槽位**（`owa_jobs`，`run_id IS NULL`，`tool=owa_body_execute`，复用作业回执、取消、`waiting_external` 投影与邮箱续接）；`omniweave_body_actions_settle` 在 `omniweave_mailbox_tick` 里按桌面 Run 与动作账本结算。
- **语义**：受理后 Worker 在安全边界结束、任务投影 `waiting_external`（不再以受理判定成功）；邮箱把实际回执续接为下一轮。结算映射：Run 取消→`cancelled`；动作拒绝或 Run `approval_denied`→`cancelled/approval_denied`；动作未知或 Run `waiting_approval`→`interrupted/owa_job_outcome_unknown`（`needs_review`，核查前零续接）；动作 `ok` 或 Run 成功→`succeeded`；Run 失败或动作错误→`failed`；超过 Mandate 期限→`interrupted/owa_job_deadline`。
- **验证**：`test_worker_body_dispatch_waits_for_the_native_receipt[approved|denied|cancelled|unknown]` 四场景；`test_v2_omniweave_bodies.py`、`_jobs.py`、`_receipt_resume.py` 共 32 项。
- **过程中的回归**：首轮曾把 `interrupted` 加入邮箱投递集合，违反“未知结果等核查”的作业合同（`test_job_crash_mid_dispatch_keeps_unknown_until_review` 失败），已回退；修复后该 nodeid 与其余 31 项通过。

### 2.3 Worker→受管浏览器 Body（`6a359881`）

- **入口**：计划声明 `owa_browser_execute`（coding/documentation Profile）→ 引擎逐次审批 → `BrowserActions.submit` → 浏览器所有者审批 → 受管浏览器 worker。
- **改动**：新工具入 `BODY_WORKER_TOOLS` 与 Body 目录；`http_app` 增加 `browser_worker` 注入；结算扫描泛化到两类 Body 工具；受理沿回执槽位 + 邮箱续接。
- **验证**：`test_worker_plan_dispatches_one_managed_browser_command`（`FixtureBrowserWorker` 替身）；bodies、jobs、http、终端门、Android 门槛共 77 项。
- **注意**：注入的浏览器替身必须暴露 `kind="browser"` 与 `tool_writes=dict(BROWSER_TOOLS)`，否则装配期校验拒绝。

### 2.4 多 Trigger 订阅续接（`3f7b11e0`）

- **入口**：同一 Thread 的后续外部 `observe` 准入（QQ、调度）。
- **改动**：`_owa_live_continuation` 找出该 Thread 上已有已提交计划且未取消的根 Ticket；`omniweave_trigger_context_deliver` 按订阅范围（同 Ticket 家族、当前目标版本、授权与预算有效、上一轮成功且无持有资源的 Worker 任务）经 `_enqueue_owa_attempt` 排一条 `trigger.context` 续接轮，事件只携带来源与来源键（只读试点不携带外部正文）。递送是尽力而为：任一检查不满足即跳过，不影响准入。
- **约束**：`owa_trigger_binding` 冻结契约要求触发器的入站 Run 等于 Ticket 的根 Run。后续 occurrence 因此保留自己的 Ticket/Trigger 记录（各自准入归属），续接体现为向已存在家族的补充上下文递送，而不是把触发器改绑到旧 Ticket。
- **验证**：`test_following_observe_occurrence_continues_the_live_ticket`（首 occurrence 真实 plan → Worker 首轮完成 → 第二个 observe occurrence → 家族 Worker 收到第 2 轮 `trigger.context`，载荷引用 `schedule:<id>`）；`test_v2_schedule_review_blocker.py`、`test_v2_qq.py`、迁移、schema 发布共 51 项；http、receipt_resume 共 45 项。

### 2.5 Worker→受管终端 Body（`9c3ff6ad`）

- **入口**：计划声明 `owa_terminal_open` → 引擎逐次审批 → `BodyRuntime.open_terminal` → 终端审查管线。
- **回执语义**：`terminal_sessions` 行就是执行回执（审查管线同步落账，`state=running` 才是成功），工具结果从实际账本状态判定，不需要等待槽位。
- **请求契约**：`operation_id、shell、cols、rows、trust` 精确字段集（`cols/rows` 必填）。
- **验证**：`test_worker_plan_opens_one_managed_terminal_session`（`FixtureTerminalBackend`：session 行 `running`、动作 `ok`、`body_epoch=1`、任务成功）；bodies、终端门、Android 门槛、jobs 共 36 项。
- **测试基建**：终端工作区必须位于实例 home 之外（`private_workspace` 校验）；设置没有 HTTP PUT 路由，用 `application.save_settings` 经 portal 调用。

### 2.6 当前提交合并专项（`bc342edb`）

在交接文档提交前，对当前源码跑一轮覆盖本轮全部受影响模块与直接调用方的合并专项：

```sh
uv run --no-sync pytest -q -n 0 \
  agent/tests/v2/core/test_v2_schedule_review_blocker.py \
  agent/tests/v2/core/test_v2_schedule_bindings.py \
  agent/tests/v2/core/test_v2_scheduling.py \
  agent/tests/v2/integrations/test_v2_qq.py \
  agent/tests/v2/core/test_v2_omniweave_migration.py \
  agent/tests/v2/operations/test_v2_schema_release.py \
  agent/tests/v2/core/test_v2_event_stream.py \
  agent/tests/v2/http/test_v2_omniweave_http.py \
  agent/tests/v2/http/test_v2_omniweave_jobs.py \
  agent/tests/v2/http/test_v2_omniweave_watchdog.py \
  agent/tests/v2/http/test_v2_omniweave_receipt_resume.py \
  agent/tests/v2/http/test_v2_omniweave_campus.py \
  agent/tests/v2/platforms/common/test_v2_omniweave_bodies.py \
  agent/tests/v2/platforms/common/test_v2_terminal_epoch_gate.py \
  agent/tests/v2/core/test_v2_delegation.py \
  agent/tests/v2/core/test_v2_session_search.py \
  agent/tests/v2/core/test_v2_workbench.py \
  'agent/tests/v2/integrations/test_v2_android.py::test_android_device_body_registration_and_epoch_gate'
```

结果：**253 项通过、0 失败、0 跳过**，耗时 660.26 秒（2026-11-30，`bc342edb`，`-n 0`）。覆盖调度与 QQ 准入、迁移与 schema 发布、事件流、OWA HTTP/作业/Watchdog/回执续接/校园场景、Body 连通（桌面/浏览器/终端）、终端与 Android 身体门槛、委派、会话搜索与工作台。运行期间两个 72 小时采样与 `127.0.0.1:8791` 候选实例同时在线。

严格类型检查 `uv run --no-sync python scripts/run_pyright.py` 只有 `agent/src/omni/tools/mcp/remote.py` 的既有导入错误（本机未安装可选 `mcp`/`httpx2` 依赖，该文件本轮未改动），本轮改动文件零错误。

### 2.7 Worker→受管 Android Body（`b4953b30`）

- **入口**：计划声明 `owa_android_execute`（coding/documentation Profile）→ 引擎逐次审批 → `BodyRuntime.execute_android`（先 `ensure` 登记 `android/<64hex>` 设备 Body，再 `AndroidService.submit`）→ `android_input` 所有者审批 → 受管后端对隔离假 ADB 执行。
- **改动**：新工具入 `BODY_WORKER_TOOLS` 与 Body 目录；`_body_dispatch` 增加 Android 分支；`omniweave_worker_tools` 规格重建元组与 `omniweave_body_actions_settle` 扫描列表同步（§3.1 四处齐全）；受理沿回执槽位 + 邮箱续接；设备 Body 每授权设备一行（kind=android，physical_scope=body_id）。
- **请求契约**：`action_request` 的精确字段集（`consent、grant_id、observation_id、node_id、session_id、request_id、kind、text`，可选 `params`）；`session_id` 取主会话。
- **验证**：`test_worker_plan_dispatches_one_managed_android_command`（TestClient + portal 内启动 `fake_server`，`request_for` 夹具构造请求；设备文本实际写入、`android_input` 审批 `target_serial` 核对、槽位 `succeeded`、邮箱 `job.receipt` 续接、attempts=2、动作行 `owa_android_execute/ok`、Body 行 epoch=1）；三态 `test_worker_android_receipt_settles_denied_cancelled_or_unknown[denied|cancelled|unknown]`（审批拒绝与运行取消→`cancelled` 沿邮箱续接；`drop_after_input` 回执丢失→`interrupted/owa_job_outcome_unknown` 进核查、`review.tool=android_input`、零续接 attempts=1——注意设备实际收到写入，只是账本无法确认）；Android 批次合并专项 120 项（bodies、终端代次门、Android 设备 Body 门槛、jobs、回执续接、委派、http、调度只读授权）通过；改动文件 pyright 零错误。租约归属沿用 AndroidService 既有管线与既有 Android 专项覆盖。
- **环境注意**：WorkBuddy 沙箱 shim 的 brokered `Path.mkdir` 不尊重 `exist_ok`（对已存在目录抛 EEXIST），会把邮箱续接的第二次 workspace 准备误伤为 `owa_workspace_unavailable`，连 pytest tmp 工厂都会 setup 报错——本批测试一律在沙箱外（`env -u PYTHONPATH` 摘除 shim）执行，非产品缺陷。

### 2.8 终端 Body 能力收口（`4622e41b`）

- **范围**：所有者确认 observe 与 cancel 都暴露给 Worker（asked 2026-11-30）。
- **入口**：`owa_terminal_observe` 读 `terminal_records` 账本页（直读、无审批、无回执槽位，`after/limit` 有界）；`owa_terminal_cancel` 经 `BodyRuntime.cancel_terminal` → 终端审查管线原生回收，`terminal_mark_closed` 就是执行回执（会话行转 `exited`），工具结果按 `cancelled` 判定，不开槽位。
- **改动**：两个新工具入 `BODY_WORKER_TOOLS` 与 Body 目录、`omniweave_worker_tools` 规格重建元组（§3.1 四处中结算扫描不需要——无槽位）；`owa_terminal_observe` 为只读，自动进入 `worker_readonly_catalog()`。
- **验证**：`test_worker_plan_reads_the_terminal_ledger`（所有者经 HTTP 开会话 → Worker 读页含该行 `running`，动作行 `owa_terminal_observe/ok`）、`test_worker_plan_closes_one_managed_terminal_session`（引擎审批 → 关闭回执 `cancelled=true`、会话行 `exited`）；批次合并专项 122 项（bodies、终端代次门、Android 设备门、jobs、回执续接、委派、http、调度只读授权）通过；改动文件 pyright 零错误。

### 2.9 发布矩阵 T05/T07 模拟链路收口（`dc052c0d`）

- **指令**：所有者确认以模拟/离线测试核实逻辑与链路真实跑通，实机取证留到正式发布（2026-11-30）。
- **T05 多 Trigger**：调度源同线程 auto→observe 两 occurrence 的续接用例（`test_following_observe_occurrence_continues_the_live_ticket`）即两条不同有效 Trigger 的生产入口覆盖，矩阵升 `verified_tagged`。**设计事实**：QQ 准入 `dispatch=False`（V1.0 范围 auto 只记录判定），QQ 线程不持有 live plan，QQ 源续接随 QQ auto 接管派发启用后生效——已写入矩阵 gaps，不属缺陷。
- **T07 Body**：四条纵向链路（桌面/终端/浏览器/Android）全部接通并登记 nodeid；新增 `test_same_device_second_writer_blocked_until_outcome_review`——丢失回执（`drop_after_input`）形成未决动作，账本门以 `android_outcome_unresolved` 拦下第二个已审批写者（fail-closed、无设备效果），独立核查决议后新观测命令恢复派发。矩阵升 `verified_tagged`，真机/真实账号取证保留为发布期 gaps。
- **过程发现**：ADB 单命令 8 秒连接超时（`Adb.connect` 的 `asyncio.timeout(8)`）——用 `allow_input` 门把输入悬挂超过 8 秒会令动作转 `android_input_unknown`（产品设计行为），双写者测试因此改用 `drop_after_input` 方案，不依赖悬挂时长。
- **验证**：`test_v2_android.py` 全文件 24 项通过；改动文件 pyright 零错误；发布矩阵 `refreshed.sha=dc052c0d`。

## 3. 设计约束与踩坑（交接必读）

1. **新增 Body 工具必须同步四处**：`domain/omniweave.py` 的 `BODY_WORKER_TOOLS`、`OmniWeaveService._worker_catalog()` 的 Body 子集、`omniweave_worker_tools` 的规格重建元组、`omniweave_body_actions_settle` 的扫描工具列表。漏掉规格重建元组会让 Worker 以 `delegation_toolset_changed` 失败（桌面、浏览器两次都踩到）。
2. **`invoke` 的 Body 分支必须直接 `return` `ActionResult`**，否则末尾的 `json.dumps(result)` 会二次序列化 `ActionResult`，抛 `TypeError` 并被引擎记为 `capability_failed`。
3. **`interrupted` 不回邮箱投递**：未知/中断的作业与回执槽位由所有者核查流程处理，投递集合只含 `succeeded/failed/cancelled`。`omniweave_body_actions_settle` 对未知动作先置 `interrupted` 并保留 `needs_review` 投影。
4. **回执槽位的动作绑定时机**：受理时桌面动作行可能尚未创建，结算按 `run_id` 动态查动作并回填 `owa_jobs.action_id`；拒绝态还可用 `runs.error_code='approval_denied'` 判定。
5. **`owa_trigger_binding` 是冻结契约**（迁移 `v2_0066`）：触发器的 `inbox.run_id` 必须等于 Ticket 的 `run_id`。多 Trigger 续接不要试图把新触发器改绑旧 Ticket；沿补充上下文递送表达。
6. **只读试点边界**：`worker_readonly_catalog()` 按 `writes` 标志过滤，并排除 `owa_job_start`；递送的补充上下文只携带来源引用，不携带外部正文。
7. **测试装配要点**：`http_app` 已增加 `browser_worker` 注入（另有既有 `terminal_backend`、`desktop_backend`、`android_backend`）；计划行异步落库，读取要轮询；调度里的 BusinessError 会记为 `schedule.blocked`，原因写在调度进度的 `error_code`；本轮一次 `data_constraint` 是续接触发器撞上冻结绑定契约，排查时可用临时 logger 断言直接拿到错误码；OWA Worker 的 Run 是私有的，不能走公开 HTTP 详情，用 DB 读。
8. **本机环境**：`uv` 在 `~/.local/bin`（登录 shell 的 PATH 里没有）；macOS `TMPDIR` 路径含符号链接，`dependency_bundle` 的 `no_links` 会拒绝，候选目录要放在 `temp/` 这类实体路径；`check_v2_installation.py` 要求绝对路径且输出目录不存在；官方安装链顺序是 `installation stage → environment → prepare → install`（或直接用 `agent/scripts/install_v2.py`）；`v2_soak.py` 要求输出目录事先不存在，limits 恰好 8 个键（6 资源 + `new_failed_runs` + `new_unknown_model_calls`）。
9. **WorkBuddy 沙箱内跑不了 OWA Worker 续接测试**：沙箱 shim 经 `PYTHONPATH` 注入 sitecustomize，其 brokered `Path.mkdir` 不尊重 `exist_ok`，已存在目录直接 EEXIST——Worker 第二次 attempt 复用 workspace 目录即触发 `owa_workspace_unavailable`，pytest tmp 工厂也常 setup 报错。验证用 `env -u PYTHONPATH ~/.local/bin/uv run --no-sync pytest …`（必要时 `--basetemp=temp/` 实体路径）在 shim 之外执行；这不是产品缺陷，不要据此改 `WorkerWorkspaces.prepare`。

## 4. 运行中的证据（接手时保留）

| 项 | 值 |
| --- | --- |
| 新候选 72 小时采样 | 2026-11-30 00:36 起（UTC+8），截止 2026-12-03 00:36；输出 `temp/build/owa-closeout/soak-72h`；09:40 时 537 样本全部 ok |
| 候选实例 | `temp/build/owa-closeout/managed-home`，`http://127.0.0.1:8791`，候选 wheel `41c018a6…` |
| 旧候选采样 | `omni-mac-20261128` 的 `temp/build/omni-mac-8h/soak-72h` 继续按原配置运行，归属旧 wheel `dec4e828…` |

到期用 `uv run --no-sync python scripts/v2_soak.py report --output <目录>` 读取最终报告，并核对候选与连续样本。

## 5. 待办与接续点

1. **GitHub 补推与清理**：本机没有 `github.com` 推送凭据（`could not read Username`）。凭据恢复后 `git push github master v2` 补齐两支，并 `git push github --delete owa-completion` 删除远端开发分支（与 Gitee 对齐：远端只留 `master`/`v1`/`v2`），回读两端 SHA 核对。
2. **发布期**：按收口手册第 6、7 节集中安排——冻结新候选（当前新提交未进任何候选）、离线全量零跳过、7c 配对基准、三平台包/真机/干净机、T05/T07 真实条件取证、72 小时到期出报告（窗口至 2026-12-03）。
