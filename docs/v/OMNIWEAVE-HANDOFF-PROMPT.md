## 当前接续提示词

将下方代码块复制到 Mac mini 的开发会话。当前按功能闭环交付。本轮进度、设计约束与接续点见[功能闭环迭代进度](OMNIWEAVE-FUNCTION-LOOP-PROGRESS.md)，正式发布流程见[收口手册](OMNIWEAVE-COMPLETION.md)。

```text
请接手 OmniOperator v2 的 OWA 下一轮功能迭代。当前交付标准是走现有项目入口，跑通被改动的调用链，核对模块协作、实际结果和关键状态。请分小批实现、验证、提交，然后接着做下一项。

先读 AGENTS.md、docs/v/HANDOFF.md、docs/v/reference/ARCHITECTURE.md、CONTRIBUTING.md，再读 docs/v/OMNIWEAVE-FUNCTION-LOOP-PROGRESS.md（本轮已跑通的入口、设计约束、验证记录与接续点）、收口手册和 OWA V1.0 规格的相关章节。执行 git fetch origin 并核对两个远端和工作树，从最新 owa-completion 接续，保全本机在途改动、正在运行的采样与服务进程。交接时已核对的任务提交是 bc342edb，其后是只改文档与生成索引的交接提交，源码、测试、依赖与打包输入与该提交一致；受影响模块在当前源码上的合并专项有 253 项通过，命令与节点清单在进度页 §2.6。Gitee 的 owa-completion 已同步；GitHub 的 owa-completion 仍停在 f9f2f41a，原因是本机没有 github.com 的推送凭据，凭据恢复后先执行 git push github owa-completion 并回读两库 SHA，再继续开发。用项目索引 --feature OWA 定位实际生产路径。

1. 补 Worker→Android Body 调用，完成四类 Body 的最后一条纵向链路。复用 agent/tests/omni_test_support/v2/android.py 的 fake_server、probe、grant、observe 与 request_for 夹具：先建 Android 渠道配置（driver 为 android，endpoint 指向隔离假 ADB），完成 probe 与 grant，observe 取支持目标动作的 node，再由 Worker 计划调用新的 owa_android_execute。请求沿用 action_request 的精确字段集（consent、grant_id、observation_id、node_id、session_id、request_id、kind、text，可选 params），经 AndroidService.submit、引擎逐次审批和 android_input 所有者审批，由受管 worker 对隔离假 ADB 执行。受理后沿本轮回执槽位机制登记（工具记 owa_android_execute），邮箱按所有者命令运行与动作账本结算并续接 Worker，核对设备目标、body 代次、租约归属以及拒绝、取消和结果未知的状态。新增 Body 工具时同步四处：BODY_WORKER_TOOLS、OmniWeaveService._worker_catalog 的 Body 子集、omniweave_worker_tools 的规格重建元组、omniweave_body_actions_settle 的扫描工具列表，漏掉规格重建会让 Worker 以 delegation_toolset_changed 失败。fake_server 运行在事件循环内，经 TestClient 装配时要放进 portal 事件循环。

2. 收口终端 Body 的其余能力。当前只接通 owa_terminal_open（以 terminal_sessions 行同步落账为准）；observe（terminal_records）与 cancel（cancel_terminal）是否也暴露给 Worker，先向所有者确认范围，再按同一回执与账本模式实现。

3. 完成双库同步并复核分发。GitHub 凭据恢复后推送 owa-completion 并回读两端 SHA；具备集成条件后按 Gitee PR 流程交付 v2，合并后由合并人补推 GitHub。其余功能缺口按进度页 §5 的接续点排序，逐条推进。

每小批用 uv run --no-sync pytest -q -n 0 跑受影响的测试文件或 nodeid，跨模块改动覆盖直接调用方。已有用例优先复用，按需要用临时库和外部适配器替身做一次本地联调。确认实际返回值、落库记录、产物或终态。候选全量、打包、跨平台真机和 24 小时采样到正式发布准备时集中安排。

每批简要记录跑通的入口、结果、专项范围和提交 SHA 到进度页。阶段有进展时更新 docs/v/tasks.json 的 OMNIWEAVE 并生成状态页。普通推送 owa-completion 到 Gitee 和 GitHub，回读两库 SHA。遇到外部资源或权限缺口时记录具体接续点，继续可独立完成的功能。
```

## 历史提示词（d4ce97ea）

上一轮提示词，保留当时的断点描述与分支核对要求；该轮结果见[功能闭环迭代进度](OMNIWEAVE-FUNCTION-LOOP-PROGRESS.md)。

```text
请接手 OmniOperator v2 的 OWA 下一轮功能迭代。当前交付标准是走现有项目入口，跑通被改动的调用链，核对模块协作、实际结果和关键状态。请分小批实现、验证、提交，然后接着做下一项。

先读 AGENTS.md、docs/v/HANDOFF.md、docs/v/reference/ARCHITECTURE.md、CONTRIBUTING.md，再查收口手册和 OWA V1.0 规格的相关章节。执行 git fetch origin 并核对两个远端和工作树，从最新 owa-completion 接续，保全本机在途改动。交接时已核对的任务提交是 f9f2f41abf5910cc467e9734edd39e98b2691c6d，Watchdog、T01、T02 和已有桌面、调度主路径的 Windows 专项共 8 项通过。用项目索引 --feature OWA 定位实际生产路径。

1. 收紧调度 auto。当前生产装配会把 files_patch、files_write 和 owa_body_execute 写入外部自动触发的根 Mandate。沿现有调度、OWA 授权和入队事务修成只读，核对实际写入的根与 Worker 授权，同时验证一个 occurrence 只派发一次，普通所有者会话与旧调度的相关调用仍能使用。
2. 修复桌面动作完成判定。当前 Worker 可在桌面命令才受理时进入 succeeded。沿现有动作/作业回执与归约机制，把底层终态接回 Worker 和 Ticket。需等待时保持可续接的等待状态。用现成隔离后端跑通审批、执行、落账、交付，覆盖本次修复直接涉及的拒绝、取消或结果未知。
3. 上述两点通过后，按小批补多 Trigger 订阅续接，以及 Worker 到受管终端、浏览器和 Android 的调用。每次先完成一条真实项目入口到结果的纵向链路。复用现有 Thread、邮箱、BodyRuntime、适配器、审批和租约。多 Trigger 核对同一 Ticket、去重和订阅权限。Body 核对目标、回执、资源归属和失败状态。

每小批用 uv run --no-sync pytest -q -n 0 跑受影响的测试文件或 nodeid，跨模块改动覆盖直接调用方。已有用例优先复用，按需要用临时库和外部适配器替身做一次本地联调。确认实际返回值、落库记录、产物或终态。候选全量、完整基准、打包、跨平台真机和 24 小时采样到正式发布准备时集中安排。

每批简要记录跑通的入口、结果、专项范围和提交 SHA。阶段有进展时更新 docs/v/tasks.json 的 OMNIWEAVE 并生成状态页。普通推送 owa-completion 到 Gitee 和 GitHub，回读两库 SHA。具备集成条件后按 Gitee PR 流程交付 v2。遇到外部资源或权限缺口时记录具体接续点，继续可独立完成的功能。
```

## 历史提示词（1132ba54）

接手前核对当前集成 SHA、Windows 回执及 Mac 待验清单。[当前候选交接](HANDOFF.md#windows-集成候选与-mac-复验)

下方代码块保留 1132ba54 的收尾上下文。[Phase 7 进度](OMNIWEAVE-RELEASE-PROGRESS.md)

```text
请接手 OmniOperator v2 的 OmniWeave Phase 7 发布收尾。先读 AGENTS.md、docs/v/HANDOFF.md、docs/v/reference/ARCHITECTURE.md、CONTRIBUTING.md，再读 docs/v/OMNIWEAVE-RELEASE-PROGRESS.md 和技术规格 §19。用 git worktree list 找到 v2 工作树，核对 git status、HEAD、origin/v2 和迁移头，保留其他会话的改动。

2026-11-29 Windows 检查点为 1132ba54，迁移 v2_0068、169 表。7b 的全量属于 d85288b2，8719 通过、151 失败、28 跳过。失败分布为 UI 119、迁移守卫 29、隔离安装 1、作业和 Watchdog 2。迁移守卫已由 5b5e66c5 修正，隔离安装在 1132ba54 使用 pytest pythonpath 复验通过。任务基线 19683d98 和 1132ba54 的 light-760 抽样均由 #sessions-panel 拦截发送按钮。请逐簇核对其余 UI 失败，参考 master 的 aed82569、b63a5764、bd11ed27。保持原断言、超时、离线闸门和独立 BrowserContext。用现成环境与 uv run --no-sync，源码路径限于 pytest 进程，避免污染独立 venv 子进程。

7d 已从 1132ba54 构建 Windows wheel 并按 uv.lock 离线选择 99 个依赖 wheel，本机独立新装、v2_0067→v2_0068 升级、备份恢复演练和保留数据卸载均已验证。两次卸载均在第二次尝试完成。部分候选清单 assess 返回 ready_for_windows_offline_review=false。继续在干净 Windows 用新 home 与维护器复验，并保留服务和端口清理回执。候选定版后跑一次完整离线 pytest，保留同源的收集清单和 JUnit，补齐其他验证回执后运行 scripts/v2_candidate_gate.py assess。闸门要求全量零失败、零错误、零跳过。

补 T01 私有报告与搜索隔离、T02 同 Worker FIFO/旧 Run 公平性/限额的逐条验收。7c 按 §19 运行 V2 默认、V2 delegate_task 和 OWA，每方案至少 30 个配对种子。7e 以最终候选核对干净 Windows、真实平台和 24 小时采样。Mac mini 本轮升级证据已随 1132ba54 回流。

每批将实际 SHA、覆盖范围、命令、结果、产物哈希和余项登记到 docs/v/tasks.json 与证据文件，再运行 uv run --no-sync python scripts/task_status.py。新增或移除文件后运行项目索引生成。使用隔离数据和服务，按仓库纪律调度全量。
```

## 初次开发提示词

复制下方全文发送到 OmniOperator 主设备会话。提示词包含独立的目标、首批范围和验收条件。配套资料见 [开发策划案](OMNIWEAVE-ROADMAP.md) 与 [技术规格书 V1.0](architecture/OMNIWEAVE-ARCHITECTURE-SPEC-V1.0.md)。

```text
请接手 OmniOperator v2 的 OmniWeave Architecture（OWA）。我已安排你在当前开发批次交付后接续这项工作。副设备已经完成策划和技术规格，本轮请从主设备的实际源码开始核对和开发。

目标是一个用户只用一个私有 Web 主会话。Router 理解需求、规划、调度、协调和最终交付。多个 Worker 各自使用内部 Session、工作目录、能力范围和预算，经同一内核并行执行。Worker 可以在同一个根 Ticket 范围内直接发起请求、接收回复和共享授权产物，未完成的任务和未消费的消息可在重启后续接。用户在主会话追加、审批、取消和读取结果。

先读 AGENTS.md、docs/v/HANDOFF.md、docs/v/reference/ARCHITECTURE.md、CONTRIBUTING.md 和当前台账。若已收到配套文件，再读 docs/v/OMNIWEAVE-ROADMAP.md 与 docs/v/architecture/OMNIWEAVE-ARCHITECTURE-SPEC-V1.0.md。仅收到本提示词时，也可按以下范围完成首批工作。保留其他会话的在途修改，核对主设备 HEAD、最新 origin/v2、实际迁移头和候选证据。策划使用公开快照 702ff47。原规格使用 7372a00。已归档的 8739 项离线通过属于 1a2810ea。以接手当天的真实源码和各自证据为准。

首批从 Phase 0 到 Phase 1。在最新可用 v2 上用短名任务分支，例如 owa-tickets。Phase 0 固定计划改动的入口和基线。用现有功能索引定位 /turns、SSE、Application、work_items、leases、审批/动作核查、现有调度和功能登记。核对空库与旧 V2 测试数据的升级方式，并记录涉及的共用接口。基线成立后直接做 Phase 1 首个生产闭环。

Phase 1 先定最小 Trigger、Thread、Ticket 与授权来源。沿现有 Web /turns 打通一条观察链路。默认 off。observe 在同一数据库事务保存规范事件和观察决定，正常完成原 V2 回合，后台 Worker 启动数为零。验证相同来源键同载荷返回原回执，异载荷冲突，事务中断和并发重投无额外任务或 Run，跨 Agent 与跨主会话引用被拒绝。沿用 HTTP 202 和 run_id、session_id、duplicate 回执。必要的 Alembic 加法迁移从实际头接续，验证空库、旧 V2 测试副本、integrity_check 和 foreign_key_check。

实现走 V2 四层、同一 omni.db 和同一 Application/dispatcher。以现有 FeaturePlugin 登记，同一实例拥有 HTTP、工具和生命周期。需要内核回调时参照 KernelFeatureContext 和调度启动顺序。沿用原有 Run、工作队列、租约、预算、审批、动作、投递和核查账本。旧 delegate_task 继续按原合同提供。Worker 写入须按现有逐次审批。已派发且结果不明的操作进入原 unknown 核查流程，资源在执行器清理后释放。内部 Session、Worker 私有文本与跨范围引用由服务端执行访问控制。

随后分阶段推进。Phase 2 完成 Router / Worker 和任务依赖，验收三个 Worker 并行时 Router 仍能处理主会话新输入。Phase 3 验收同组双向邮箱、版本化产物、追加需求和重启续接，由 Router 在原会话交付。Phase 4 补长作业与 Watchdog。Phase 5 接数字身体。Phase 6 观测并逐步接外部事件。Phase 7 冻结发布候选，核对全量、升级回滚、真实平台与 24 小时常驻。

遵循仓库离线测试纪律。每批按受影响模块和调用方跑专项，保留现有网络和模型闸门，以临时目录与替身作测试。集成收尾安排一次全量并记录实际覆盖的 SHA。使用 docs/v/tasks.json 中的 OMNIWEAVE 条目，必要时新增该条目，按仓库命令再生状态页和索引。首批交付时给我候选分支、基线和测试 SHA、迁移前后头、专项结果、尚存阻塞及 Phase 2 的切入点。
```
