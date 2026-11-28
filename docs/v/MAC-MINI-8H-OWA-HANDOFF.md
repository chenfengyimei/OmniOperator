# Mac mini OmniWeave 八小时开发交接

你是 OmniOperator 的 Mac mini 开发 Agent。在约 8 小时内持续提交可合入 `v2` 的代码。优先完成 OWA Phase 5 的 macOS 执行器生命周期和可复跑的故障场景，再补终端派发与 macOS 候选预检。每批从现有产品入口复现问题、实现修改、跑相关专项、留下可续接的提交。遇到需要系统交互、外部账号或其他设备的步骤，记录准确前置条件，立即转做独立开发。

## 基线与项目目标

OmniOperator 是常驻本地的具身 Agent。OWA 让用户从单一主会话发起、修订和取消任务，由 Router 与隔离的 Worker 协作，再经原有授权、审批、账本和租约调用本机能力。Mac 本轮负责让数字身体在中断、取消和恢复时可核查，并给后续 macOS 候选交付提供可自动执行的预检。Phase 6 继续处理外部事件，Phase 7 在确定启用范围后统一验收。 [项目定位](../README.md) · [OWA 路线图](OMNIWEAVE-ROADMAP.md) · [架构规格 §11–13、§18–20](architecture/OMNIWEAVE-ARCHITECTURE-SPEC-V1.0.md)

2026-11-29 核对的主线基线是 Gitee `origin/v2` 的 `6746a987`，迁移头 `v2_0066`。接手时用实际 fetch 到的 SHA 更新工作记录。

| 已在基线中 | 接手时沿用的事实 |
| --- | --- |
| `ff8f7070`、`22689e6e` | Mac 桌面已有六能力真机闭环、两条独立流争用、旧 `body_epoch` 拒绝、34 项终端专项和三轮真实 helper 中断。三轮均为 denied、零原生写入，旧执行器静默后再次实写成功。写后丢回执的 unknown 来自离线核查合同。 [Mac 身体](evidence/owa-phase5-macos-body-2026-11-29.json) · [终端和中断](evidence/owa-phase5-macos-terminal-interrupt-2026-11-29.json) |
| `8e83b8f8`、`559bcbe6` | `terminal/managed` 已接入 `BodyRuntime` 注册、打开和关闭路径。终端代次目前随返回值公开，尚未进入原生放行检查。 [终端身体证据](evidence/owa-phase5-terminal-body-2026-11-29.json) |
| `cf466c6b`、`6746a987` | QQ 与调度已接 Phase 6 的外部来源 observe 记录和绑定。调度 observe 独立用例、主动规则、多 Trigger 与收件者授权仍在后续主线。 [外部事件证据](evidence/owa-phase6-external-events-2026-11-29.json) |
| Mac 候选与正式验收 | 旧 arm64 候选已有隔离安装、用户域服务周期和短采样。真实锁屏/睡眠、真实 `desktop_cleanup_pending`、干净机 Gatekeeper 与正式 72 小时各自保留验收项。 [Mac 候选](evidence/v2-macos-candidate-2026-11-28.json) · [状态台账](STATUS.md) |

## 开工和八小时节奏

先读 [AGENTS](../../AGENTS.md)、[HANDOFF](HANDOFF.md)、[架构](reference/ARCHITECTURE.md)、[贡献指南](../../CONTRIBUTING.md) 和 [测试纪律](reference/TESTING.md)。Mac、Windows 各用自己的检出，Gitee `v2` 是集成基线。确认 remote 和未提交修改后，在干净且可快进的 Mac `v2` 同步。保留现有服务、安装 helper、权限和其他会话的改动。记录开始时间、计划截止时间和实际基线。

```sh
git remote get-url origin
git status --short --branch
git fetch origin v2
git log -8 --oneline origin/v2
# 以下三条仅用于干净的检出，origin 指向 Gitee。
git switch v2
git merge --ff-only origin/v2
git rev-parse HEAD origin/v2
uname -sm
sw_vers
uv run --no-sync python -c 'import platform, sys; print(platform.machine(), sys.version.split()[0])'
uv run --no-sync python scripts/project_index.py --feature macOS
uv run --no-sync python scripts/project_index.py --feature OWA
```

在本机忽略目录 `temp/build/` 建独立的运行目录。数据库、套接字、回执、临时构建和 fixture 都用这轮目录或测试注入。只操作本轮创建且已核对身份的进程。每批登记绝对截止时间、被测 SHA、当前节点、命令与下一步，便于会话中断后从检查点接回。首批直接定位 helper 的可复现失败。

| 从开工起 | 工作 | 完成门槛 |
| --- | --- | --- |
| 0:00–0:20 | 核对远端、工具链和本机在途改动 | 确认实际基线、独立目录、首个相关 nodeid |
| 0:20–2:10 | 修复 macOS helper 的启动时限、退出和连接回收 | 生产适配器变更与回归形成可独立提交的一批 |
| 2:10–3:45 | 开发可重跑的原生传输故障与双流争用场景 | 有同步屏障、失败判据和复用检查，可在无 GUI 审批环境运行 |
| 3:45–5:35 | 补终端代次派发门，或修复 Darwin PTY 生命周期 | 至少完成其中一个可验证的代码批次 |
| 5:35–6:50 | 开发 macOS 候选只读预检 | 能指出产物身份或运行就绪的具体缺口 |
| 6:50–7:25 | 补当前批次调用方，或做会话变化的独立专项 | 结束在可提交的边界 |
| 7:25–8:00 | 核对差异、专项、生成文件和远端 | 逐批交付，记录实际 SHA、证据等级、待接续点 |

时间段是切换参考。首批出现可复现的高优先级回收问题时，优先完成修复和回归，再进入下一项。同一阻塞排查约 20 分钟仍需外部条件时，先保留失败探针和线索并转做备选。提前完成就进入下一批。

## 第一批 macOS helper 启动和回收

从 `agent/src/omni/adapters/platform/desktop/macos_launch.py`、同目录 `backend.py` 和 `test_v2_macos_launcher.py` 入手。检查 `launch_helper` 在 launcher 等待和接入等待中重复使用同一段相对超时，以及 `LaunchedHelper._cleanup` 的半关闭和真实传输回收。后者先用隔离 socket 验证是否有描述符或任务残留。

1. 用既有的 `open_command` 或 `macos_launcher` 注入制造启动阶段耗时、Launcher 先退出、peer 未连接、peer 连接后早退以及调用方取消。用屏障或注入时钟控制阶段，不靠抢毫秒窗口。修复确认的问题，让启动各等待共享调用方的单调截止时间，保留既有产品超时和错误映射。
2. 对已验证的 helper 保留 PID、创建时间、UID 和固定可执行文件核对。区分写端半关闭与最终 transport 关闭，确保半关闭后完整回执仍可读取。只有确认旧执行器静默后才结束资源所有权。重复回收可安全重试，身份无法核实则保留相应未知或清理责任。
3. 保持派发前和派发后丢回执的语义。发出可能产生写入的帧、却缺少可信后验时，走现有 unknown 与核查链。用受影响的 DesktopBackend、桌面动作和关闭调用方回归确认在途取消、迟回执不会提前释放或覆盖新分配。

```sh
uv run --no-sync pytest -q -n 0 agent/tests/v2/platforms/macos/test_v2_macos_launcher.py
uv run --no-sync pytest -q -n 0 agent/tests/v2/platforms/common/test_v2_desktop_backend.py agent/tests/v2/platforms/common/test_v2_desktop_action_transport.py
```

## 第二批 可重跑的故障和双流争用

复用 `agent/scripts/accept_macos_desktop.py`、`OmniDesktopFixture`、launcher 专项和 `test_v2_omniweave_bodies.py`。将上一轮靠外部探测时序的关键步骤变成仓库内可调用的回归或验收入口。把阶段屏障放在测试或 fixture 层，沿用私有 socket 和运行时注入。

1. 覆盖接入前退出、已接入但未放行、已接收写帧但回执缺失三个边界。逐个要求独立可观测信号证明命中阶段、记录派发次数与回执结论。使用真实 Darwin 进程、Unix socket 或 PTY 来验证资源事实，副作用只写入本轮的隔离 fixture。受控 peer 的结果登记为本机传输注入。
2. 从两条独立会话走现有动作和审批链，在 A 持有资源且实际清理未完成时放行 B 的申请。验证 B 以 `desktop_cleanup_pending` 拒绝且无写帧派发。释放屏障后核对旧进程身份结束、`resident=0` 和租约释放，再刷新观察及授权，以同一资源执行一笔新的 fixture 写入。unknown 场景要求账本保留核查义务且无重投生效。
3. 记录场景、派发阶段、回执、写入次数与清理结果。只有同一版本的已授权隔离 GUI fixture 可用时才补真正的 AX 样例。证据表标明原生 AX、Darwin 传输注入、纯离线替身各自覆盖的事实。

```sh
uv run --no-sync pytest -q -n 0 agent/tests/v2/platforms/common/test_v2_omniweave_bodies.py agent/tests/v2/platforms/macos/test_v2_macos_launcher.py
```

## 第三批 终端派发与 Darwin PTY

Windows 继续负责 Phase 6、共享 Schema、Browser/Android 身体和 WorkWeb。开工前检查最新提交与交接。如果本批终端公共路径有单一修改方且无需新增迁移，可接下面的终端代次派发门。遇到交叉改动或需要存储方案协调，直接做 Darwin PTY 备选，留下真实约束供公共批次接续。

**终端代次派发门。** 从 `BodyRuntime.open_terminal`、`TerminalService.open`、`terminal_assert_start` 与 `TerminalProcess._start` 跟到原生 `go`。沿用服务器内部捕获的 `terminal/managed` epoch、当前终端评审及工作区授权，在允许真正启动 shell 的边界复核。旧代次、新代次后的新请求、同 `operation_id` 重放，以及撤权发生在放行后的清理都要有明确语义。保留已有回执、终端容量、关闭幂等和旧 HTTP 调用。若需要引入持久化变更才能维持重放语义，先完成独立 Darwin 工作；应用门与公共账本由同一集成批次收口。报告区分新打开的派发门与已运行会话的输入授权。

**Darwin PTY 备选。** 沿 `adapters/platform/runtime/terminal.py`、`adapters/workers/terminal.py` 和现有 native 用例，优先复现真实终端在 gate 等待期取消，或 leader 先退出而同一受管会话仍有子进程的边界。用受管 PTY、无外部副作用的 shell fixture 及已验证的进程和会话身份执行。有成员或证据不全时保留清理义务，完整回收后才允许终态与容量复用。若第一个场景基线已覆盖，转查 UTF-8 跨块与 EOF/取消竞态，修复实际复现的问题。

```sh
uv run --no-sync pytest -q -n 0 agent/tests/v2/platforms/common/test_v2_terminal_native.py agent/tests/v2/platforms/common/test_v2_terminals_lifecycle.py
uv run --no-sync pytest -q -n 0 agent/tests/v2/platforms/common/test_v2_omniweave_bodies.py agent/tests/v2/http/test_v2_terminals_http.py
```

## 第四批 macOS 候选只读预检

从 `agent/scripts/build_macos_helper.py`、`accept_macos_desktop.py`、`accept_macos_services.py`、`v2_soak.py` 和现有交付适配器中复用验证逻辑。优先把分散的只读核对接成可复用的预检，覆盖 arm64 构建及签名水平、helper 清单与可执行文件指纹、wheel 与依赖包指纹，以及可选测试实例的 boot/build/schema 对齐。固定同一候选的来源，报告给出实际核验出的事实、缺失输入或不匹配原因。用临时产物和隔离 loopback 测试，正常输入、错配、无法读取与权限不足均能区分。预检可在无固定位置 helper 或无图形会话时返回具体待验项。

若预检已经合入，做会话信号备选。沿 Swift `Identity.swift`、`FocusWatch.swift` 和 `ForegroundCore` 用例注入会话失活、睡眠通知或目标身份切换，复现未放行时安全失败，以及恢复时重新获取有效观察。复用原生测试包和现有协议。真实电源、锁屏和 TCC 操作留给专门验收。

改动 Swift/C 后，在新输出目录运行现有 arm64 helper 构建与 Swift Testing 门禁。部署预检走 `test_v2_macos_services.py`、`test_v2_packaging_contract.py` 或 `test_v2_soak.py` 的相关 nodeid。当前 8 小时用来开发，最多观察一次隔离实例的短采样以验收采集链，保留正式 72 小时判据和独立候选边界。 [发布合同](reference/V2_PACKAGING.md) · [常驻验收](reference/ACCEPTANCE.md)

## 专项、提交和续接

- 使用现有环境。开发时以 `uv run --no-sync pytest -q -n 0 <文件或 nodeid>` 核对每批改动及调用方，执行改动文件的格式、静态检查。全量 pytest 与云端验证留给共享集成收尾。失败先跑原 nodeid，增加回归只针对新增行为或已有用例遗漏的具体问题。
- 沿用同一业务库、现有授权和审批、单一租约及 fence。使用隔离账号与数据路径，真实 GUI 动作仅限预先获准的本轮 fixture。已有服务权限保持原状。涉及系统注册、真实渠道、需要点选 TCC 或安装固定位置 helper 的验收，记下条件并继续独立代码任务。
- 用小提交推进 Gitee `v2`。只暂存本批文件。每次推送前 fetch 比较上游差异，远端有新提交时只整理本会话未发布的提交，重跑受影响专项再普通推送。遇到公共文件冲突先保留两边工作并继续独立范围，末尾登记待整合 SHA。使用同一 `v2` 推进本轮，无需逐批创建分支。
- 每批在私有记录写清改动、命令、通过数、失败、耗时、证据类型和下一批入口。收尾更新 `docs/v/tasks.json` 的 `MAC` 行，公共 OWA 进度由共享负责人合并。必要时登记一份脱敏 `docs/v/evidence/`，原始回执、凭据、窗口内容和产物留在本机。运行 `task_status.py`，增删文件时运行 `project_index.py`，最后检查生成差异和待提交文件。
- 收尾给出起始与最终 SHA、远端核验、每批源码行为、实际专项及被测提交、还需所有者做的验收、未完成项的下一条可执行工作。在截止点保留可安全合入的提交与清楚的本地检查点。若会话意外断开，按同一截止时间从最近一批接续。

现在开始核对基线和第一批 launcher 用例。在隔离进程上建立可重复的失败，再修改生产适配器。
