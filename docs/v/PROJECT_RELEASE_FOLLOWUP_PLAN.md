# OmniOperator 正式版前补验、修复与优化计划

本轮从候选 D 的验收收口接续。**本轮稳定性已由所有者签收**，依据为候选 D 实测 17.268 小时、1034 条采样、0 条失败。补验直接推进全量红项、逐项覆盖、历史升级和平台等未完成工作。后续独立发布轮次执行连续 24 小时标准。实际发布由所有者确认。[本轮签收回执](evidence/soak-owner-acceptance-2026-12-09.json)

[可直接转交的提示词](PROJECT_RELEASE_FOLLOWUP_PROMPT.md) · [完整验收矩阵](PROJECT_RELEASE_ACCEPTANCE_MATRIX.md) · [开发交接](HANDOFF.md) · [运行与验收规范](reference/ACCEPTANCE.md)

## 1. 已知结果和未关闭问题

上轮工作树在 `workweb-only`，受验候选 `a43a58d088992af4766c8f020f14a42ab5ef0be4`，收口提交 `04b10c78`。D 源码指纹为 `a6e6e62318862d649d0677d4d1d0549102ed237e2531915308e3f817d5d5404d`，wheel SHA-256 为 `3e70f15b04e27b43e0cdf8a7c3e9e75f0a67e1df6fd4ba07b4c1cf758143d54b`。当前 24 小时规则会改变源码指纹和 collector 指纹。接手时核对实际差异，冻结新的受验身份。D 的日志、签收和采样归属保留原样。

| 顺序 | 事项 | 已核对的情况 | 本轮结束证据 |
| --- | --- | --- | --- |
| 1 | 全量失败及回收 | D 的 `-n 0` 为 9424 通过、24 失败、28 跳过，`-n 2` 为 9431 通过、17 失败、28 跳过。按 JUnit 的 classname 和 name 合并得到 36 个不同用例，5 个两轮均失败。串行诊断和非 UI 套件通过，根因仍需按故障链分别核实。 | 原 nodeid、首个故障边界、红绿回执、真实入口和原失败运行模式的复验。最终原始全量无未解决失败或错误。 |
| 2 | 5 个 OmniWeave HTTP 失败 | `-n 0` 中有 5 个后端用例，涉及重启后单次交付、产物版本引用、收件人授权、撤权后丢弃和消费前复检。原始回执与 UI/UIA 分开调查。 | 验证交付恰好一次、授权与撤权生效时点、迟到或换版引用的处理，包含对应用例和持久化回读。 |
| 3 | 28 项平台跳过及闸门 | D 原始 JUnit 含 25 个 macOS launcher/preflight/transport 场景、1 个 Linux `dbus_next` 场景、1 个 POSIX 目录描述符和 1 个符号链接权限场景。旧 `platform-skips-plan.json` 首行标的是前序 C。根闸门清单可复算，8 项中 7 项通过。独立诊断清单引用的全量报告哈希已失配。 | 从最终候选原始收集/JUnit 重建跳过清单，取原生同源回执并校验关联。保存真实退出码、根清单、诊断及各自固定的输入。旧证据独立归档。 |
| 4 | 全项目逐项覆盖 | 192 项中 98 项有独立登记，7 项 E2E 合在同一条且为 `partial`，87 项无对应登记。99 条原始记录含 `pass` 84 条、`partial` 11 条、`env-blocked` 4 条，且跨多个候选。Agent 执行内核只有 6/20 项登记。 | 192 条独立矩阵记录，合并行拆为各自场景。每条结论可追到测试、审查或原生回执，并标识实际候选。可本地完成的缺证项完成闭环。 |
| 5 | 旧版升级与回滚 | 本机存在历史候选 `3d47cae22001178964beed3d9b9acbe88650a04c` 的 Git 对象和直构 wheel，已核对 SHA-256 `4c34457e0733b4da751c46107db0580b08c7299535a0a2ebba3014accfa52717` 与原签收一致。该候选目标 schema `v2_0068`。 | 隔离实例完成实际旧包安装→新包升级→业务验证→按备份与版本回滚→复装读回。这条路径可先做本地准备和演练。 |
| 6 | 干净机和原生平台 | D 的隔离安装与 Windows UIA/前台 Worker 12 项有证据，干净 Windows 实际服务注册未签收。macOS arm64 helper/签名/TCC，Linux X11、Wayland、用户服务及可选依赖未获同源回执。 | 各原生环境从候选 SHA 构建或安装，记录权限、进程、服务状态、功能动作、回滚和清理。名单逐一对齐承诺平台和构件。 |
| 7 | Docker 实跑 | 本机有 Docker CLI，复查时 Docker Desktop Linux 引擎不可连接。已有配方和构建上下文证据。 | 同源实际镜像 ID、构建日志、容器检查结果、持久化及退出/重启回执。可用的独立 Docker 环境优先接续。 |
| 8 | 真实模型、账号及设备 | D 的包内 provider 传输有正负证据。当前候选的模型任务成功率/费用、真实账号和设备的授权闭环仍欠证据。 | 按实际授权、测试账号和隔离设备来回验证。保留评分、对账、终态、人工核实和清理证据。 |
| 9 | 稳定性签收完成 | D 实测 17.268 小时、1034 条、0 条失败，518 轮模型无关负载。原实例已关停。 | 本轮评审引用所有者签收和 D 原始报告，实测时长、机器判定和候选归属按原记录填写。 |

原始日志在本机 `output/acceptance-2026-12-09/`。交接到其他机器时，使用已授权的私有证据副本、脱敏摘要和 Git 原件复核。`coverage.csv` 实际路径为该目录下 `coverage/coverage.csv`。 [上轮脱敏摘要](evidence/release-acceptance-2026-12-09.json) · [历史升级构件证据](evidence/workweb-w19-w21-candidate-2026-12-07.json)

## 2. 按原矩阵补齐覆盖

下表中的数字含 7 个合并登记的 E2E 编号。`partial`、`env-blocked` 及早期候选的 `pass` 需要依据当前候选逐条复核。“无登记”指缺乏矩阵级映射，已有套件可能覆盖其中的用例。先寻找足以支撑同一场景的证据，证据不足再补测试或审查。 [原矩阵](PROJECT_RELEASE_ACCEPTANCE_MATRIX.md)

| 域 | 上轮登记 | 无登记编号 | 已知未完整的记录 |
| --- | ---: | --- | --- |
| BASE 接手与证据 | 6/6 | — | BASE-03、BASE-06 |
| ARCH 分层、投影与适配 | 10/12 | ARCH-09、ARCH-10 | 按新源码复核全域 |
| CORE Agent 执行内核 | 6/20 | CORE-04～12、CORE-15、CORE-16、CORE-18～20 | OmniWeave 后端失败另关联 OWA、FAULT、E2E |
| MODEL 模型与评测 | 5/11 | MODEL-05～08、MODEL-10、MODEL-11 | 已登记传输结果，真实模型评测待补 |
| DATA 数据、迁移与恢复 | 4/14 | DATA-02～04、DATA-07、DATA-09～14 | 历史构件和数据升级要用本候选实跑 |
| OWA 多 Agent 和长作业 | 7/12 | OWA-01、OWA-04、OWA-05、OWA-09、OWA-12 | 原始 HTTP 红项需重新落账 |
| AUTH 授权、隔离与供应链 | 5/11 | AUTH-02～04、AUTH-08～10 | 撤权、授权快照和私有证据重点复查 |
| API HTTP、SSE 与 CLI | 4/8 | API-03、API-04、API-07、API-08 | 与 WorkWeb 实际调用交叉复核 |
| EXT 扩展、Hooks 和 MCP | 3/9 | EXT-02、EXT-04～07、EXT-09 | 扩展升级、绑定、退出及撤权证据 |
| TOOL 文件、终端、浏览器和视觉 | 3/8 | TOOL-02～04、TOOL-06、TOOL-08 | 运行环境和回执分别登记 |
| BIZ 调度、渠道、媒体和设备 | 5/10 | BIZ-03、BIZ-05、BIZ-07、BIZ-08、BIZ-10 | 真实账号、设备场景独立取证 |
| WEB WorkWeb | 10/10 | — | 原始长套件 UI 红项及本候选包内复验 |
| HOST 原生平台和容器 | 4/11 | HOST-01、HOST-04～08、HOST-11 | HOST-03、HOST-09、HOST-10 |
| PKG 安装、升级、回滚与评审 | 7/12 | PKG-01、PKG-08～10、PKG-12 | PKG-06、PKG-11 |
| FAULT 故障与并发 | 4/9 | FAULT-03～06、FAULT-09 | 长时间运行红项保持原证据 |
| PERF 性能与容量 | 2/8 | PERF-02～06、PERF-08 | 已有冷启动可用于建立同环境基准 |
| E2E 组合业务验收 | 9/9 | — | E2E-01～09 全部为 `partial`，逐条独立补验 |
| SOAK 稳定性与收口 | 7/7 | — | SOAK-03 引用实测与签收，SOAK-06 引用停机归档，SOAK-07 汇总到最终评审 |
| DOC 发布说明和独立项目 | 4/5 | DOC-05 | DOC-01、DOC-02 |

新 `coverage.csv` 预先写齐 192 个矩阵 ID，一行一项。保留实际的入口、要求、命令或 nodeid、预期与观测、状态、环境、完整 SHA 和指纹、回执路径和 SHA-256、修复提交及下一步。引用前序证据时记录其原候选及本轮采信理由。审查项附代码路径和调用链，场景项附实际回执。状态至少区分 `pending`、`pass`、`fail`、`partial`、`env-blocked`、`not-applicable`。`not-applicable` 附平台条件与支持范围，并保留其他平台的执行义务。核算唯一 ID 和各状态总数，与原矩阵对照后生成域级汇总。

## 3. 执行顺序和并行安排

| 批次 | 可以直接执行的任务 | 继续条件与产出 |
| --- | --- | --- |
| A 接管、基线和证据 | 读仓库规则，记录状态与运行者身份。建立短名任务分支或隔离工作树，从当前源码采集新快照。逐个核对 D 的根清单、收集、JUnit 和摘要。把旧表展开并排入 192 项。启动本地入口冒烟、核心架构静态门和旧 wheel 校验。 | 证据目录、源码身份、差异归属和待验清单齐备。远端或私有原始证据暂不可访问时继续当前工作树和可读材料。 |
| B 原始红项和核心合同 | 优先检查 OmniWeave 后端失败、窗口/UIA 用例以及在两轮均失败的 5 个用例。同期补 ARCH、CORE、DATA、AUTH、API、FAULT 的本地缺项。 | 修复先红后绿，包含受影响下游和原运行条件。风险未定的失败保留原标签并继续相邻可执行任务。 |
| C 业务、平台、性能 | 并行准备旧包升级、部署模板、各机环境、模型/设备试验材料。补完 OWA、MODEL、EXT、TOOL、BIZ、WEB、E2E，以及可复现的性能和资源测试。运行可用设备，登记其他环境缺项。 | 新的证据包括主路径、边界、故障和恢复，所有可验证缺陷进入修复与复验。 |
| D 冻结、构建与同源验证 | 合入已验证修复后冻结完整提交和指纹。构建 wheel、sdist 和平台依赖包。复跑严格质量门、隔离安装、包内 UI、升级回滚和一次原始全量。Native 和 remaining 按正式入口分段保留，和原始全量依次安排。 | 候选材料唯一可追溯。修复改变代码、依赖、测试、构件或 collector 时登记需重取的证据。 |
| E 原生、真实签收与稳定性归档 | 用冻结构件取得原生回执和授权真实业务证据，复核包证据与发布文档。本轮稳定性采用已有所有者签收。 | 平台和外测按实际条件取得结论。稳定性材料附原始实测与签收记录。 |
| F 复验、回滚及评审 | 检查缺陷和矩阵状态，核验原始收集、所有质量门、产物哈希、回滚及清理。更新任务台账、项目状态页和脱敏候选回执。 | 交付最终候选、复现命令、修复和优化证据、通过范围、实际欠项及发布评审结论。 |

单 Agent 顺序领取工作，团队按域独立推进也可执行。共享 DB 迁移、HTTP/Worker 合同、锁文件、组装根和候选 manifest 各由一个写入者负责。全量 pytest 同时只运行一份。每次等待先完成可独立移交的下一项。

## 4. 定位与复验细则

### 4.1 全量失败、进程清理及平台闸门

1. 解析 `full-n0-a43a58d0.xml`、`full-n2-a43a58d0.xml` 和当前源码 `--collect-only`，建立实际 nodeid 映射。保留参数标识、两轮交集、最早异常、测试前序、表面症状和首个持久状态偏离。优先复查两轮重叠的 OWA composer/delivery、图片草稿与 WorkWeb 作业取消。原始日志独立固定 SHA-256。
2. 对 `agent/tests/v2/http/test_v2_omniweave_http.py` 的五个红项按原系列复验，通过明确的事件、事务和同步点重建重启、撤权、版本替换与消费顺序。观察同一主会话、任务、产物版本、授权代次、领取/确认及最终快照。分别核对重复提交、旧授权引用、取消后恢复和晚到回执。
3. UI 失败读取浏览器侧 `pageerror`、网络状态、SSE 游标、焦点及本机进程/浏览器/DB 清理。用每例独立 BrowserContext 与临时库复验，涉及视图状态时检查真实端点和落库。UIA 和前台 Worker 记录真实测试窗口、焦点与进程归属。逐文件、单例、最小前序、原始协同模式依次收窄。修复绑定可观测条件、资源关闭或实际业务缺陷，依原断言和原业务超时复验。
4. Windows 的 28 项跳过从当前 JUnit 重建，写清每项预期平台、实际导入依赖、条件和真实通过回执。macOS 领取 daemon/helper/预检/传输用例，Linux 领取 `dbus_next` 与适用 POSIX 用例，符号链接权限归能合法运行该用例的已授权环境。Windows 记录原 skip，平台用例真实执行后保存原报告。
5. `v2_candidate_gate.py` 已实现官方 Windows `native + remaining` 分段证据模式（`omni-v2-candidate-gate-code-2`）：按 `scripts/ci_v2.py` 的 `WINDOWS_UIA_TESTS` 校验分区（native=收集清单同文件项，remaining=补集），校验两段实际命令、退出码、环境与候选 commit/tree、JUnit 哈希与摘要一致性；平台 skip 逐项要求同源原生通过回执（平台、原因、JUnit 哈希、依赖证明），未知/缺依赖/跨候选/重复/仍跳过一律阻断；历史全量只作非权威证据，单份全量模式保留兼容。冻结候选 `164a5398` 回放 8/8 检查通过、28/28 平台回执（macOS 25、Linux/POSIX 3），`ready_for_windows_offline_review=true`，正式发布仍未就绪。根清单和诊断资料引用各自的不可变文件，写下实际退出码。

### 4.2 项目架构、内核和可靠性

| 场景 | 具体操作与观测 |
| --- | --- |
| 架构和真值 | 用架构守卫结合 AST/实际导入图检查 `domain`、`application`、`adapters`、`composition`，跟踪 Run、审批、费用、计划、队列、投递与设备回执的写入、事件、读侧和重启。比对应用组装、HTTP、CLI 与 WorkWeb 使用的同一业务实例。审查 V1 非 Web 兼容合同与归档资源的发行边界。 |
| 入队、并行与预算 | 通过实际 Run 和 Worker 入口创建可控队列，检查幂等键、调度公平、计划更新、工具目录快照、步骤/深度/时间/费用边界。推进迟到回答、跨会话请求、撤权与取消事件。核对业务终态、执行数量、账本、读回和旧回执处理。 |
| 审批和未知结果 | 使用隔离替身验证有效审批、拒绝、过期、授权撤销、外部操作结果已知/未知、作业回收和重复执行控制。以机制测试和用户侧可见回执验证处置。故障或权限测试只作用于自有本地实例和受控替身。 |
| 数据、迁移和恢复 | 从空库和真实旧结构的隔离数据副本各走一遍。覆盖修订冲突、备份冻结点、迁移中断、占用、索引和完整性、对象引用、迟到事件、保留/裁剪、升级后回读及回滚。固定事务前后的断点，检查数据、文件和日志的一致性。 |
| HTTP、SSE、CLI 和运行环境 | 以冻结候选导出的 OpenAPI 与现行客户端对齐认证、修订、错误体、分页、去重和断线补发。确切核验 CLI 参数、退出码、运行身份及配置优先级。验证已提供的审批、绑定、沙箱、路径和泄露防护合同，所有实例和测试用密钥独立。 |
| 扩展和长作业 | 验技能/插件/MCP 绑定、Hooks 触发、更新撤权、工具收回、Watchdog、邮箱、产物恢复、关闭后进程与临时文件清理。测试失败后保存授权、Run、Worker 及执行代次，同步关停的可见状态。 |
| WorkWeb 正式入口 | 先从源码 `python -m omni serve` 和冻结 wheel `omni-web` 分别进入实际工作台。核对固定路由、包内资源、旧书签、失败响应与 WorkWeb 唯一用户界面。浏览器实测发送、审批、停止、重连、焦点、附件、历史回读和相应业务面板。UI 改动按仓库要求调度设计与 Playwright 技能。 |
| 性能和容量 | 固定主机、解释器、依赖、实例、数据规模与工作负载，分冷/热运行。重测启动、回合首事件与终态、OpenAPI、数据查询、SSE/队列、供给与退出回收，按实际样本量给出 p50/p95、失败率及内存/句柄趋势。对确认的热点做前后对照，再核对结果、预算、权限、审计和回收。 |

### 4.3 安装、历史升级、原生和真实能力

- **旧包和当前包。** 从 `output/integration-w19w21-2026-12-07/package/direct/omnioperator-0.1.0-py3-none-any.whl` 复核旧 wheel SHA 和依赖证据。如果只能拿到 Git 对象，用同 SHA 的隔离检出与固定依赖重建，记录新产物哈希与可比范围。配置合成旧数据，包含会话、Run、审批、待办、文件引用及需保留的状态。通过旧版公开入口落地，备份验证后，走官方安装/升级进入新候选。对照实际 schema、指针、读回、任务、引用、重启、失败恢复和保留数据卸载再复装。将旧代码与旧备份成对恢复到新路径，核对两端证据。旧版本可用性、升级成功和回滚成功各自有回执。
- **恢复边界。** 可参考同目录的 `upgrade.py` 和历史 `upgrade.json`，核对当前 `installation install/status/rollback-check` 及官方启动入口。匹配 schema 时按现有入口验证代码指针回滚。schema 变化后验证拒绝跨 schema 指针回滚，并用此前旧 wheel 和旧备份在新目录恢复原版本读回。故障点覆盖迁移前、迁移后到切换前以及切换后复启。 [构建与安装合同](reference/V2_PACKAGING.md)
- **Windows 真服务。** 有干净 VM 或测试账户时，按候选官方安装链走安装、服务注册、身份就绪、权限/ACL、排空与停止、重启、解绑、保留数据卸载。以本次专用服务名、候选 wheel、隔离 home、端口和 PID 创建时间关联。Windows 登录任务、开发常驻和安装验证各按实际契约取证。缺干净机时先做启动器和模板预检、隔离生命周期、注册前后对照准备。
- **macOS / Linux。** Mac mini arm64 从同源码构建 helper，记录 Swift 检验、签名、cdhash、TCC 授予/撤销恢复、用户域服务、锁屏睡眠后恢复与退出。Linux 在原生 X11 和原生 Wayland 分开核验，记录系统、架构、会话/桌面、portal 同意和拒绝、设备回执、退出及 user service。宿主自动化只作用于专用会话和测试对象。
- **容器。** 可用的 Docker 主机构建 `deploy/v2/Dockerfile`，核对镜像 ID、构建输入、配置、WorkWeb 资源、健康、只读根、非 root 权限、离线网络、卷、优雅退出和重启回读，保存 checker 输出。引擎缺失时先核查 Docker context 和安装材料，准备在可用主机运行的命令与预期检查。
- **模型、账号和设备。** 先准备固定数据与候选，沿实际配置和角色授权验证正常、取消、预算耗尽、空流、拒绝、未知费用及恢复。模型评测使用同数据、模型设置、种子和配对方案。账号、渠道、设备与媒体按矩阵从真实入口走实际授权至回执，确认撤销、重复请求、失败清理和结果回读。外部权限或预算未给时继续固定输入、隔离负载、传输、回放与 `prepare`，登记需要的最小测试资源、实际命令与回执字段。

完整三方内核对跑沿用仓库的 32 个场景、3 个环境、各 3 次及计量规则。分批执行时如实登记实际分母与已接通的驱动，按现有评分器查看任务成功率、配对区间、token、费用和安全计数。OmniWeave、默认内核与委派模式各自保留相同任务下的交付和清理证据。 [内核评测合同](reference/KERNEL.md) · [OmniWeave 评测设计](architecture/OMNIWEAVE-ARCHITECTURE-SPEC-V1.0.md)

## 5. 命令起点与稳定性回执

下列 PowerShell 命令在仓库根执行。将路径变量绑定到新的本机私有目录和本轮实际清单。Mac/Linux 使用对应终端。日志、原始 JUnit、清单、代码状态及退出码分别保存。

```powershell
$qaRoot = Join-Path (Get-Location).Path ('output/release-followup-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $qaRoot | Out-Null
git status --short --branch
git rev-parse HEAD
uv run --no-sync python scripts/v2_candidate_gate.py snapshot --root . --output (Join-Path $qaRoot 'source.json')
uv run --no-sync pytest -q -n 0 agent/tests/test_arch.py agent/tests/v2/core/test_v2_architecture.py agent/tests/v2/core/test_v2_kernel.py
uv run --no-sync pytest -q -n 0 --collect-only
```

```powershell
# 在候选冻结后执行全量。Windows 分段与全量按仓库规则顺序运行。
uv run --no-sync pytest -q --junitxml (Join-Path $qaRoot 'full.xml')
uv run --no-sync python scripts/ci_v2.py --windows-repository native --evidence (Join-Path $qaRoot 'win-native')
uv run --no-sync python scripts/ci_v2.py --windows-repository remaining --evidence (Join-Path $qaRoot 'win-remaining')
uv run --no-sync python -m pyright --project pyrightconfig.strict.json --outputjson
uv run --no-sync ruff check agent/src/omni
uv run --no-sync ruff format --check agent/src/omni agent/tests agent/scripts agent/hatch_build.py
uv run --no-sync python scripts/check_frontend.py
uv run --no-sync python scripts/check_package.py --build-dir (Join-Path $qaRoot 'package')
uv run --no-sync python scripts/v2_candidate_gate.py assess --root . --manifest $qaManifest --output (Join-Path $qaRoot 'assessment.json')
```

| 验证 | 入口和执行条件 |
| --- | --- |
| 包与依赖 | 使用 `scripts/build_v2_dependencies.py --wheels ... --output ...`，以及 `scripts/check_v2_installation.py --wheel ... --sha256 ... --dependency-bundle ... --dependency-sha256 ... --output ...`。按平台配置独立依赖包，清洁隔离解释器可用时指定 `--base-python`。 |
| 历史数据 | `scripts/rehearse_upgrade.py --run --data-dir ... --config ... --output ...` 只针对与脚本合同相符的隔离副本。V2 从官方候选安装/切换路径做实际包升级、状态检查和回滚。按 `--help` 及包合同填参数。 |
| 容器 | `docker build -f deploy/v2/Dockerfile -t <新标签> .`，然后 `uv run --no-sync python scripts/check_v2_container.py --image <新标签> --output <新目录>`。 |
| 内核评测 | `agent/scripts/eval_kernel.py prepare <目录> --profile <配置> --candidate <SHA>`。具备权限、预算与实际驱动后，`collect <目录> --drivers <配置>`，再 `score <目录> --output <报告>`。 [评测合同](reference/KERNEL.md) |
| 本轮稳定性 | 引用所有者签收与原始 D 报告。覆盖表以签收为验收依据，采样结果仍登记在 D 名下。 [本轮签收回执](evidence/soak-owner-acceptance-2026-12-09.json) |

## 6. 中断处理和终审

- 常规可逆诊断、隔离构建、源码修复、专项复验和证据准备直接执行。遇到故障先用退出码、日志和最小复现定位。能本地恢复的修复后复验。外部能力缺失时写明具体依赖、当前能做的替代验证、真实环境、原 nodeid 或命令和需要回传的回执，然后领取下一项。已有授权和仓库审批合同继续生效。
- 独立工作全部完成后，仍需真实环境的每项保留真实状态和可接手命令。
- 最终交付完整候选 SHA 和指纹、wheel/sdist/依赖/镜像/原生构件哈希、192 项覆盖台账、缺陷和修复回执、原始全量与分段 JUnit、跳过和原生对应、本轮稳定性签收及原始报告、包升级/备份/回滚、已授权真实业务回执、性能对照和支持范围。原始证据存本机，仓库只附脱敏摘要。更新 `docs/v/tasks.json` 并再生 `STATUS.md`，新增/删除文件后更新项目索引。
- 发布评审核对最终候选、原始全量、平台回执和已声明支持范围的核心场景。稳定性填写本轮已签收，并注明实际观测候选及 17.268 小时结果。分别给出离线候选、原生平台、真实能力、稳定性、发布评审状态和仍欠事项。需要变更支持范围或执行实际发布时由所有者决定。
