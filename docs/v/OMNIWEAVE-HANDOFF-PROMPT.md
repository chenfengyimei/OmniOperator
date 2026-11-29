# OWA 开发交接提示词

## 当前接续提示词

将下方代码块全文复制到 Mac mini 的开发会话。手册包含分批入口、T01–T13、复验命令和交付条件。[OWA 收口开发手册](OMNIWEAVE-COMPLETION.md)

```text
我把 OmniOperator v2 的 OmniWeave Architecture（OWA）V1.0 收口开发交给当前 Mac mini 会话。请实际实现、测试、提交和交付本轮工作。按依赖连续推进共享架构、离线回归和 macOS 原生验收。遇到需用户授权、外部机器、测试账号或实测时间窗的事项，给出对应条件并继续所有独立工作。交付到 v2，master 按仓库的最终晋级流程处理。

先读 AGENTS.md、docs/v/HANDOFF.md、docs/v/reference/ARCHITECTURE.md、CONTRIBUTING.md、docs/v/OMNIWEAVE-COMPLETION.md，以及 OWA V1.0 规格 §8、§11–§14、§18–§20。再读 docs/v/STATUS.md、docs/v/evidence/owa-release-matrix.json 和 docs/v/evidence/v2-windows-integration-2026-11-29.json。用 git status、git worktree list 和 Git 回读核对两个远端、所有在途改动与最新 origin/v2。保全别的会话及运行中的服务。从最新共同基线接续短名任务分支 owa-completion，已有有效工作先做祖先和补丁核对。按 HANDOFF 配置 GitHub 和 Gitee 同步。用项目索引 --feature OWA 定位实际代码。

交接起草时两库 v2 为 04f6e116b9ed27d508e398377fa20d58af9f7f8b，迁移 v2_0068，169 张声明表。Windows 冻结源码 7022d6fba124059e62d28fb2dd0eb868fd8889e8 的全量为 8915 通过、0 失败、0 错误、28 跳过，隔离包生命周期通过，零跳过闸门阻塞。151 项失败来自历史候选 d85288b2。随后当前版本的 OWA 专项首轮 90 通过、1 失败，失败是 test_watchdog_loop_recovers_a_lost_executor_and_fences_the_old_claim，作业重排后以 run_lease_lost 进入 interrupted，原 nodeid 隔离复跑通过。当前已具备主会话、Router、多 Worker、持久邮箱、版本化产物、目标修订、作业和 Watchdog。四类 Body 已装配，Worker 计划仍只允许工作区工具。QQ 和调度已有观察，auto 当前只记判定。

第一批先收 Watchdog 与 T01/T02。按原 nodeid 确定性验证丢失执行者、重排、过期 lease 和新 fence，分清测试竞态与实际所有权错误，保留断言、超时及未知结果合同。补 T01 私有报告搜索隔离和 202 兼容。补 T02 三 Worker 活动期间 Router 实际响应、同一 Worker FIFO、旧 Run 公平性与现行限额。每个判据对照真实入口和可回读的用例。

第二批把 Worker 的受控派发接到现有 BodyRuntime。用现有 FeaturePlugin、V2 dispatcher、Mandate、能力快照、逐次审批、资源租约和动作账本。派发前复核 Agent、根 Ticket、目标版本、Body/资源身份、授权、观测代次和 fence。先完成一条生产入口到隔离 Body 的闭环，再覆盖桌面、终端、浏览器和 Android。验证双写者、失联等待、重连再授权、清理、旧执行者过期和未知结果。对已派发未知保持原核查路径。真实 Mac helper 按同一候选取证，平台替身和原生回执按实际范围登记。

第三批完成多 Trigger 续接与调度桥。按现有 Thread 绑定、可信来源、当前版本和订阅做准入及消费复核，使用持久回执、同键同载荷复用和异载荷冲突。验证外部补充、并发、撤权、取消和重启。将同一 occurrence 的接管选择落到原事务里。具备显式启用的规则、频率、可信作用域和只读授权后，同一出现只可走一个派发入口。保留默认 off、观察零 Worker、旧 QQ/调度、delegate_task、HTTP/SSE、来源与预算合同。沿用 V2 四层、同一 omni.db 与原账本。新增迁移从实测单头接续，验证空库、脱敏旧库、完整性、外键、备份和恢复。

第四批按手册逐条核对 T01–T13，更新发布矩阵的实际用例、平台、候选和证据。完成规格 §19 的 V2 默认、V2 显式 delegate_task、OWA 三方案配对基准，每方案至少 30 次固定种子，保存逐种子测量和阈值判定。每个小批只跑相关模块与调用方，优先指定失败 nodeid，用 uv run --no-sync 和默认离线闸门，数据与服务用隔离实例。集成时重新取最新 v2，处理新增有效改动并回归。冻结后协调一次同源离线全量，记录收集清单、JUnit、原始报告和适用候选闸门。需要云端缺口时按仓库流程手动运行 V2 full validation。

第五批以最终候选执行 Mac arm64 helper、两组 Swift 门禁、严格签名/cdhash、固定安装、TCC、原生桌面和终端、锁屏/睡眠和部署服务。用相同源码和锁定依赖构建 wheel，完成独立新装、跨 schema 升级、备份恢复、切换、回滚与保留数据卸载，记录预检及产物哈希。按验收合同对实际冻结产物启动 72 小时采样并保留开始与截止时间。干净 Windows、Linux 图形会话、真实 Android/浏览器/QQ 和授权操作由有相应资源的环境完成，回执必须对应同一最终源码和平台产物。等待这些项时保留当前候选与进度。旧 wheel、短冒烟和单平台回执各自按实际身份使用。

每批把实际源码 SHA、迁移、命令、范围、结果、耗时、哈希及余项登记到 docs/v/tasks.json 的 OMNIWEAVE 和受影响任务行，在 docs/v/evidence 保存脱敏回执。生成 STATUS.md，增删文件后再生索引。普通推送同名任务分支到两库，按 Gitee PR 合入 v2，核对 Gitee 和 GitHub 的分支完整 SHA。按源码、测试、依赖和打包输入的一致性核对后续文档提交。最终回报双库分支、源码和产物身份、T01–T13 与 7c 结果、全量和候选闸门、同源原生及 72 小时回执。仍待外部条件的项列明具体证据与接续点，其余范围继续做到可交付。
```

## 历史提示词（1132ba54）

接手前核对当前集成 SHA、Windows 回执及 Mac 待验清单。[当前候选交接](HANDOFF.md#windows-集成候选与-mac-复验)

下方代码块保留 1132ba54 的收尾上下文。[Phase 7 进度](OMNIWEAVE-RELEASE-PROGRESS.md)

```text
请接手 OmniOperator v2 的 OmniWeave Phase 7 发布收尾。先读 AGENTS.md、docs/v/HANDOFF.md、docs/v/reference/ARCHITECTURE.md、CONTRIBUTING.md，再读 docs/v/OMNIWEAVE-RELEASE-PROGRESS.md 和技术规格 §19。用 git worktree list 找到 v2 工作树，核对 git status、HEAD、origin/v2 和迁移头，保留其他会话的改动。

2026-11-29 Windows 检查点为 1132ba54，迁移 v2_0068、169 表。7b 的全量属于 d85288b2，8719 通过、151 失败、28 跳过。失败分布为 UI 119、迁移守卫 29、隔离安装 1、作业和 Watchdog 2。迁移守卫已由 5b5e66c5 修正，隔离安装在 1132ba54 使用 pytest pythonpath 复验通过。任务基线 19683d98 和 1132ba54 的 light-760 抽样均由 #sessions-panel 拦截发送按钮。请逐簇核对其余 UI 失败，参考 master 的 aed82569、b63a5764、bd11ed27。保持原断言、超时、离线闸门和独立 BrowserContext。用现成环境与 uv run --no-sync，源码路径限于 pytest 进程，避免污染独立 venv 子进程。

7d 已从 1132ba54 构建 Windows wheel 并按 uv.lock 离线选择 99 个依赖 wheel，本机独立新装、v2_0067→v2_0068 升级、备份恢复演练和保留数据卸载均已验证。两次卸载均在第二次尝试完成。部分候选清单 assess 返回 ready_for_windows_offline_review=false。继续在干净 Windows 用新 home 与维护器复验，并保留服务和端口清理回执。候选定版后跑一次完整离线 pytest，保留同源的收集清单和 JUnit，补齐其他验证回执后运行 scripts/v2_candidate_gate.py assess。闸门要求全量零失败、零错误、零跳过。

补 T01 私有报告与搜索隔离、T02 同 Worker FIFO/旧 Run 公平性/限额的逐条验收。7c 按 §19 运行 V2 默认、V2 delegate_task 和 OWA，每方案至少 30 个配对种子。7e 以最终候选核对干净 Windows、真实平台和 72 小时采样。Mac mini 本轮升级证据已随 1132ba54 回流。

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

随后分阶段推进。Phase 2 完成 Router / Worker 和任务依赖，验收三个 Worker 并行时 Router 仍能处理主会话新输入。Phase 3 验收同组双向邮箱、版本化产物、追加需求和重启续接，由 Router 在原会话交付。Phase 4 补长作业与 Watchdog。Phase 5 接数字身体。Phase 6 观测并逐步接外部事件。Phase 7 冻结发布候选，核对全量、升级回滚、真实平台与 72 小时常驻。

遵循仓库离线测试纪律。每批按受影响模块和调用方跑专项，保留现有网络和模型闸门，以临时目录与替身作测试。集成收尾安排一次全量并记录实际覆盖的 SHA。使用 docs/v/tasks.json 中的 OMNIWEAVE 条目，必要时新增该条目，按仓库命令再生状态页和索引。首批交付时给我候选分支、基线和测试 SHA、迁移前后头、专项结果、尚存阻塞及 Phase 2 的切入点。
```
