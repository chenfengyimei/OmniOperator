# OmniWeave V1.0 收口开发手册

Mac mini 接手 OWA 的共享代码开发、离线回归和 macOS 原生验收。按本文顺序完成当前范围内的实现与交付，遇到外部设备、测试账号或系统授权缺口时继续推进独立工作。开发要求以技术规格 V1.0 为准，任务进展写入现有台账。[可复制交接提示词](OMNIWEAVE-HANDOFF-PROMPT.md) · [OWA 技术规格](architecture/OMNIWEAVE-ARCHITECTURE-SPEC-V1.0.md) · [项目台账](STATUS.md)

## 1. 接手基线

| 来源 | 已核实的事实 |
| --- | --- |
| 交接起草时双库 `v2` | `04f6e116b9ed27d508e398377fa20d58af9f7f8b`。接手当天重新回读 Gitee 和 GitHub，以实际最新 `origin/v2` 为开发基线。 |
| Windows 冻结源码 | `7022d6fba124059e62d28fb2dd0eb868fd8889e8`。与上述 `v2` 的程序、测试、依赖及打包输入一致。全量 8915 通过、0 失败、0 错误、28 跳过。隔离包生命周期通过，候选零跳过闸门仍阻塞。 |
| 最新 Windows OWA 专项核实 | 当前 `v2` 上 90 通过、1 失败。丢失执行者的 Watchdog 用例在重排后以 `run_lease_lost` 进入 `interrupted`，原 nodeid 隔离复跑通过。旧 `d85288b2` 也记录过该用例间歇失败。 |
| 安装和平台历史 | `1132ba54` 的 Windows 安装回执与 Mac wheel `dec4e828…` 的安装、锁屏和采样记录按各自候选保留。最终新候选需取回自己的回执。 |
| 当前架构 | V2 业务插件化已验收。OWA 以 `FeaturePlugin` 安装，已具备主会话、Router、私有 Worker、持久邮箱、版本化产物、目标修订、脱离主回合的作业与 Watchdog。当前迁移头为 `v2_0068`，169 张声明表。 |
| 当前未完成 | Worker 的计划工具仍限工作区文件，四类 Body 已装配但 Worker 到实际 Body 的派发尚待收口。QQ 和调度已有外部观察，`auto` 只记录判定。外部订阅续接、调度接管、T01/T02 细项、7c 配对基准、T13 仍待完成。 |

7b 进度页中的 151 项失败归属旧源码 `d85288b2`。上表的 Windows 全量归属 `7022d6fb`，本次专项另保留 Watchdog 首轮失败。源码发生变化后按新候选计划验证。[Windows 集成回执](evidence/v2-windows-integration-2026-11-29.json) · [历史 7b 回执](evidence/owa-phase7-full-suite-2026-11-29.json) · [现有发布矩阵](evidence/owa-release-matrix.json)

在已有开发检出中先核对工作树和两个远端。保全用户改动、stash 和在用实例。复用干净的任务工作树，或按仓库流程从最新 `origin/v2` 建短名分支 `owa-completion`。若已有同一任务分支，先比较祖先与实际差异，再接续有效提交。共享数据库、协议、锁文件或 CI 同批由一个会话负责。[双仓协作](HANDOFF.md#gitee-与-github-同步) · [PR 流程](../../CONTRIBUTING.md)

```sh
git status --short --branch
git worktree list
git fetch origin
git fetch github
git rev-parse origin/v2 github/v2
git log -1 --oneline origin/v2
uname -m
sw_vers
uv run --no-sync python -c 'import platform, sys; print(platform.machine(), sys.version.split()[0])'
uv run --no-sync python scripts/project_index.py --feature OWA
uv run --no-sync python scripts/project_index.py --feature 发布
```

在 macOS 14+ 的原生 arm64 环境使用 Python 3.12+ 和仓库所需的 Swift 工具链。已有环境使用 `--no-sync`，全新专用检出若缺锁定依赖则按贡献指南准备。[Mac 开发环境](MAC-MINI-HANDOFF.md) · [贡献指南](../../CONTRIBUTING.md)

## 2. 共同架构合同

- 生产装配沿用 `composition/features/catalog.py`、`KernelFeatureContext` 和现有启动回收顺序。应用负责用例，领域负责规则，持久化适配器负责 SQL 与事务。继续用一个 `omni.db`、一个 V2 Application 和 dispatcher，以及原 Run、工作队列、租约、审批、预算、动作、投递、对象与审计账本。[V2 架构](reference/ARCHITECTURE.md) · [能力组装](reference/CAPABILITY_PLUGINS.md)
- 默认 `off`。观察模式保持原 V2 回合且启动零个 OWA Worker。启用后只对显式选定的私有主会话接入 Router。外部准入规则按其独立合同判定，`off` 或 `observe` 的 OWA 实例仍保留各模式规定的派发边界。保留旧 `delegate_task`、会话与事件流、所有者鉴权和 HTTP 202 回执。[当前实现说明](reference/OMNIWEAVE.md)
- 执行权限取当前策略、根与执行 Mandate、Worker Profile、本轮工具快照和资源授权的交集。派发前与实际消费时核对有效性。写动作继续绑定真实目标、观测、参数指纹和 V2 逐次审批。已派发且结果未知使用现有核查流程。资源在执行器确认结束或静默后释放。[OWA 规格 §12–§14](architecture/OMNIWEAVE-ARCHITECTURE-SPEC-V1.0.md)
- 从实际数据库单头接续必要的加法迁移。复用现有模型与约束。空库和脱敏旧库分别验证，含委派、审批、租约、未知结果、对象引用和冻结预算。检查 `integrity_check`、`foreign_key_check`、升级前备份及恢复。迁移编号以接手时实际单头为准。[数据模型](reference/DATA_MODEL.md) · [升级与快照](reference/UPDATES.md)

## 3. A 批 Watchdog 恢复与 T01/T02

先用原测试建立可重跑的基线。Watchdog 用例先观察旧执行者领取，故障注入后等作业重排，再用测试 SQL 过期该 Run 的持有租约。抓取旧与新 `claim_token`、fence、租约和重排顺序，核对过期 SQL 是否会命中重新领取后的代次。这是待验证的竞争假设。确认是测试同步问题时，把屏障与清理绑定到被模拟丢失的旧领取。确认是生产问题时，修复对应所有权检查或事务，并用确定性屏障复现和证明修复。

验收包含未派发故障可恢复一次、过期执行者无法结算或释放新领取、已派发或状态未知时不重放、清理期保留资源。保留首轮失败与复跑的结果。失败诊断优先原 nodeid，保持原断言、超时与审批。[Watchdog 用例](../../agent/tests/v2/http/test_v2_omniweave_watchdog.py) · [领取仓储](../../agent/src/omni/adapters/persistence/lease_repository.py)

- **T01** 用同一私有主会话完成交互。经现有所有者 HTTP、真实工作台测试和搜索入口，验证内部 Worker Session、事件正文、私有报告无法通过公开列表、详情或搜索取出。用可被搜索的种子或对照记录证明搜索实际命中，核对已授权主会话投影与旧 202 回执。
- **T02** 用三个明确屏障证明三个 Worker 的运行窗重叠，第四条主会话控制输入在任一屏障释放前得到 Router 实际应答。补同一 Worker 的 FIFO、旧 Run 公平性和现有上限，覆盖默认容量下保留控制位、根 Ticket 计划上限和旧委派配额。记录每个断言的用例。

```sh
uv run --no-sync pytest -q -n 0 'agent/tests/v2/http/test_v2_omniweave_watchdog.py::test_watchdog_loop_recovers_a_lost_executor_and_fences_the_old_claim'
uv run --no-sync pytest -q -n 0 agent/tests/v2/http/test_v2_omniweave_watchdog.py agent/tests/v2/http/test_v2_omniweave_jobs.py agent/tests/v2/http/test_v2_omniweave_receipt_resume.py
uv run --no-sync pytest -q -n 0 agent/tests/v2/http/test_v2_omniweave_http.py agent/tests/v2/core/test_v2_session_search.py agent/tests/v2/core/test_v2_workbench.py
```

## 4. B 批 Worker 与数字身体

先从当前 Worker 工具快照、`BodyRuntime`、平台安装器和现有所有者命令入口绘出计划、领取、派发、回执全链路。通过现有能力登记把选定的 Body 能力接进 Worker 受管路径。用当前实现的 Profile 和 Mandate 区分角色、操作集合与具体资源授权。首条垂直链路在隔离替身通过后，按规格扩展到桌面、受管终端、受管浏览器和 Android。[Worker 工具合同](../../agent/src/omni/domain/omniweave.py) · [Body 安装器](../../agent/src/omni/composition/features/body.py) · [BodyRuntime](../../agent/src/omni/application/body_runtime.py)

1. 计划只可选实际登记、符合 Profile 与当前策略的操作。按规范化物理资源键绑定 Body 身份、代次、授权范围与期限。在领取和派发事务核对当前 Agent、根 Ticket、目标版本、快照、租约和 fence。复用现有动作管线、参数检查、审批及后验。
2. 两个独立 Worker 争抢同一物理输入时，只有一个有效写者。设备失联时可见等待原因，恢复前核对新观测、授权与原执行器静默。把同一操作重投、撤权、代次过期、取消中仍在清理、效果未知无自动重放串进同一个生产入口闭环。
3. 原有四类 Body 的独立适配证据继续引用各自历史 SHA。补真实 HTTP/工作台发起的 Worker 计划到 Body 的回执，离线用注入后端。macOS 用已授权候选 helper 取同链路原生证据。Windows 桌面、Android 真机、真实 Playwright worker 按实际可用的验证对象登记。远端配对试验按规格 §13 的显式身份、短期授权、去重和控制端账本验收，启用范围以已核实的资源为准。

```sh
uv run --no-sync pytest -q -n 0 agent/tests/v2/platforms/common/test_v2_omniweave_bodies.py agent/tests/v2/http/test_v2_omniweave_http.py agent/tests/v2/http/test_v2_omniweave_jobs.py
uv run --no-sync pytest -q -n 0 'agent/tests/v2/integrations/test_v2_android.py::test_android_device_body_registration_and_epoch_gate' agent/tests/v2/platforms/common/test_v2_terminal_epoch_gate.py
```

按实际改动补平台适配器、所有者 HTTP 与 SSE 调用方。涉及工作台界面改动时用现行 UI 技能与 `ui_browser` 隔离约定，覆盖对应的真实浏览器动作。[测试纪律](reference/TESTING.md) · [UI 验收](design/UI_REVIEW.md)

## 5. C 批多 Trigger 续接与调度接管

从 `owa_triggers`、`owa_proactive_rules` 与当前 QQ、调度准入扩展点实现规格 §8。以实际受信任的来源配置、账号、Thread 绑定、订阅和去重键执行准入。使用同一写事务完成事件关联与已有收件人邮箱/持久递送的提交。消费时再核订阅、目标版本和授权。外部内容只有授权范围内可观察的信息进入上下文。[外部事件规格](architecture/OMNIWEAVE-ARCHITECTURE-SPEC-V1.0.md) · [现有规则报告](evidence/owa-phase6-proactive-rules-2026-11-29.json)

1. 用两条不同的有效 Trigger 推进同根 Ticket。相同稳定键同载荷返回原回执，异载荷冲突保留原数据。用真实入口测试重复投递、并发追加、跨 Agent/来源作用域、未绑定 QQ 发送者、撤权、目标修订、取消后的新输入和重启。旧目标与已撤销订阅继续遵循现有消费保护。
2. 把调度一次出现的派发决策写回现有事务。具备显式启用规则、可信来源、有效目标、允许频率和只读授权，且 OWA 可派发时，同一 `occurrence` 只由 OWA 路径接管。其它情况按既有调度合同推进。在已接管的出现次数上，重复/重启/未知状态沿原回执恢复。证明旧 Run 与 OWA Run 对同一出现次数不会双派发，保持外部试点只读。
3. 验证 `off`、`observe`、`dispatch` 三类 OWA 模式和外部规则三态的组合。用授权测试账号复核真实 QQ 与来源范围。覆盖同一事务内的去重/撤权、迁移完整性、原 QQ 独立会话与原调度、SSE 游标恢复和旧客户端合同。

```sh
uv run --no-sync pytest -q -n 0 agent/tests/v2/integrations/test_v2_qq.py agent/tests/v2/core/test_v2_schedule_review_blocker.py agent/tests/v2/core/test_v2_schedule_bindings.py
uv run --no-sync pytest -q -n 0 agent/tests/v2/core/test_v2_omniweave_migration.py agent/tests/v2/operations/test_v2_schema_release.py agent/tests/v2/core/test_v2_event_stream.py
```

## 6. D 批合并、基准与候选冻结

复用以下验收编号。对每个可判定条件记录实际测试 nodeid 或操作、被测 SHA、运行平台、结果及原始报告/哈希。现有带编号证据按受影响范围复验。以真实报告更新现有发布矩阵中的候选、全量、启用范围和缺口。[技术规格验收线](architecture/OMNIWEAVE-ARCHITECTURE-SPEC-V1.0.md#19-测试评估与性能基准) · [发布矩阵](evidence/owa-release-matrix.json)

| ID | 本轮闭合点 |
| --- | --- |
| T01 | 单私有主会话、公开列表与搜索隔离、旧 202 回执。 |
| T02 | 三 Worker 重叠、Router 保留响应、同一 Worker FIFO、旧 Run 公平性与限额。 |
| T03 | 同根双向邮箱与授权产物，跨域、伪造、去重、环路及超时。 |
| T04 | 依赖与过时产物的验收，失败或未知不能计成功，每目标版本唯一最终交付。 |
| T05 | 多 Trigger 接续、同键重投、异载荷冲突、并发、订阅授权及旧调度单入口。 |
| T06 | 受理、领取、派发、报告与邮箱确认边界的重启续接，旧 fence 拒绝结算。 |
| T07 | Worker 经 Body 的真实生产入口、双写者、失联、重连、授权与静默后恢复。 |
| T08 | 已派发未知、重复取消、人工核查与清理前保留资源。 |
| T09 | 权限交集、逐次审批、撤权、预算并发和外部内容隔离。 |
| T10 | OWA 模式兼容、旧客户端与委派、QQ、调度、SSE、空库与旧库。 |
| T11 | 目标修订、撤权、来源擦除、备份恢复及旧版证据边界。 |
| T12 | Watchdog 卡点、退避/上限、等待、关闭与回收，重跑原间歇用例及其确定性回归。 |
| T13 | 最终源码、正式产物、离线候选、原生/干净机、升级回滚和 72 小时回执对齐。 |

**7c 配对基准。** 用真实受理与执行入口比较 V2 默认、V2 显式 `delegate_task`、OWA。每方案至少 30 次配对种子，固定同一候选、硬件、模型档位、预算、并发、输入、延迟、故障序列和检查器。用离线替身跑路由与恢复，选择可客观判定的样例核对质量。保存逐种子数据、评判、受理/控制响应/端到端 p50/p95、质量差值区间、Token/成本和安全反例。按 §19 的控制响应、并行效率、质量/成本和零违规阈值判定。有缺失的计量或不满足的指标据实记录。调优后以冻结候选的实际测量为准。真实模型与设备结果单独按实际平台和授权取证。[内核评估合同](reference/KERNEL.md) · [离线多 Worker 样例](../../agent/tests/v2/http/test_v2_omniweave_campus.py)

**冻结。** 取回最新 `origin/v2`，核对待集成提交、源码差异、迁移与依赖。每批已跑专项的结果随提交保留。相关源码、测试和构建输入固定后，按仓库纪律统筹一次离线全量，保存完整收集清单、JUnit、耗时、退出码和 SHA。核对严格类型、Ruff、格式、前端、打包、业务 UI 和生命周期回执。Windows 候选按现行 `scripts/v2_candidate_gate.py snapshot/assess` 流程，需要全量零失败、零错误、零跳过。平台条件导致跳过时记录具体用例和实际平台回执，按现有闸门结果登记候选状态。GitHub 的 `V2 full validation` 可按现有流程手动补云端全量和 CI 安装证据，独立机器的 GUI/服务与真机回执取自对应平台。[测试纪律](reference/TESTING.md) · [候选校验脚本](../../scripts/v2_candidate_gate.py)

## 7. E 批同源包、原生平台与 72 小时

在 Mac mini 用最终候选的独立检出、独立实例和获准的 GUI 测试身份。先构建同源 arm64 helper，复核两组 Swift 门禁、严格签名、cdhash 和实际执行身份。用固定候选的安装合同完成 TCC 授权、撤权与恢复、锁屏/睡眠、原生观察与实写、桌面和终端中断后安全回收。按已有手册保全正在运行的 helper 与用户服务，真实授权由所有者按系统流程完成。[Mac 原生手册](MAC-MINI-HANDOFF.md) · [Mac 历史回执与复验要求](MACOS-CLOSEOUT-2026-11-29.md)

```sh
owa_run_dir="$(mktemp -d "${TMPDIR:-/tmp}/omni-owa.XXXXXX")"
uv run --no-sync python agent/scripts/build_macos_helper.py --arch arm64 --output "$owa_run_dir/helper"
codesign --verify --strict "$owa_run_dir/helper/OmniOperator Desktop Helper.app"
uv run --no-sync pytest -q -n 0 agent/tests/v2/platforms/macos
uv build --offline --package omnioperator --wheel --out-dir "$owa_run_dir/wheels"
```

从同一锁文件准备平台依赖包，记录 wheel、依赖清单、helper 签名、包安装与预检哈希。用官方脚本完成隔离新装、旧 schema 升级、备份、恢复演练、允许的回滚/切换、重启与保留数据卸载。记录 macOS 用户域服务、最新候选实际安装/运行路径和预检。包、helper、配置来源发生影响验收的变更后，重做受影响环节。[V2 打包手册](reference/V2_PACKAGING.md) · [macOS 预检入口](../../agent/scripts/preflight_macos_candidate.py)

以下命令使用经锁文件校验的离线 wheelhouse、候选 wheel 与已核对的 SHA-256。安装检查使用新目录。预检的 `owa_candidate_home` 指向按正式路径安装并启动过的隔离实例。

```sh
uv run --no-sync python scripts/build_v2_dependencies.py \
  --wheels "$owa_lock_wheelhouse" --output "$owa_run_dir/dependencies"
uv run --no-sync python scripts/check_v2_installation.py \
  --wheel "$owa_candidate_wheel" --sha256 "$owa_candidate_wheel_sha" \
  --dependency-bundle "$owa_run_dir/dependencies" --dependency-sha256 "$owa_dependency_manifest_sha" \
  --output "$owa_run_dir/fresh-install"
uv run --no-sync python agent/scripts/preflight_macos_candidate.py \
  --build "$owa_run_dir/helper" --wheel "$owa_candidate_wheel" --deps "$owa_run_dir/dependencies" \
  --home "$owa_candidate_home" --output "$owa_run_dir/preflight.json"
```

| 验收范围 | 实际验收环境 |
| --- | --- |
| Mac 原生与候选包 | 原生 arm64 Mac、正常图形身份、候选 helper 与同源包。记录 TCC、LaunchAgent/运行链、桌面、终端、锁屏和睡眠各自证据。 |
| 干净 Windows 与桌面 | 独立 Windows 和真实 Win32 路径，复核服务注册、启动停止、卸载、端口与数据清理，以及 OWA Body 的实际启用范围。 |
| Linux 原生与平台包 | 有真实图形会话的 Linux 验证承诺的 Wayland portal、X11 及平台包。 |
| 真机与真实账号 | Android 真机、真实 Playwright worker、QQ/NapCat 和其他账号以实际启用能力和台账环境为准。使用已授权的设备与测试账号取证。 |
| 连续 72 小时 | 按验收合同在同源正式产物和明确配置阈值下实际连续采样，保留预热、启动/截止时间、健康阈值、样本与最终报告。旧 wheel 和冒烟各自保留原归属。 |

确认候选包与运行实例对齐并完成预热后，用最终候选独立 home、环回地址和已登记的 V2 阈值启动采样。以下变量取实际候选路径和参数。已有旧候选继续按原配置运行。时间窗尚未届满时，在台账登记开始时间、预计截止时间、输出位置和候选身份，继续推进其余验证。到期读取最终报告并核对候选和连续样本。真实条件未就绪时保留具体资源、已完成范围和待取得的证据。[正式验收合同](reference/ACCEPTANCE.md) · [常驻采样入口](../../scripts/v2_soak.py)

```sh
uv run --no-sync python scripts/v2_soak.py run \
  --home "$owa_candidate_home" --url "$owa_candidate_url" --limits "$owa_limits_file" \
  --output "$owa_run_dir/soak" --hours 72 --interval 60
uv run --no-sync python scripts/v2_soak.py report --output "$owa_run_dir/soak"
```

## 8. 交付与完成条件

- 每批以相关模块及调用方专项为准。失败优先原 nodeid，保留离线网络/模型闸门、断言和超时。原始日志、数据库和产物留本机，仓库 `docs/v/evidence/` 只登记脱敏摘要及哈希。更新 `tasks.json` 的 `OMNIWEAVE`，按实际结果同步 `MAC`、`RC` 等相关行。运行状态页生成。增删文件时运行索引生成及检查。[项目交接](HANDOFF.md)
- 提交并普通推送同名任务分支到 Gitee 和 GitHub，两端回读同一 SHA。按 Gitee PR 流程集成到 `v2`，网页合并后补推 GitHub。若远端推进，先核对并合入有效差异，再做受影响复验。若最后只更新台账和回执，登记被测 SHA、集成 SHA，以及源码、测试、依赖、打包输入的核对结果。`master` 按仓库最终晋级流程处理。[双仓同步](HANDOFF.md#gitee-与-github-同步)
- 对所有要求可核验后关闭相应项。交付回执列出双库分支及完整 SHA、数据库迁移头、T01–T13 逐项证据、7c 数据、离线全量和候选闸门、同源包及平台/72 小时回执。需要平台机、测试账号、授权操作或时间窗时，保留已验证的 `v2` 进度，列出待取得的回执与实际来源。

```sh
uv run --no-sync python scripts/task_status.py
uv run --no-sync python scripts/task_status.py --check
uv run --no-sync python scripts/project_index.py
uv run --no-sync python scripts/project_index.py --check
```
