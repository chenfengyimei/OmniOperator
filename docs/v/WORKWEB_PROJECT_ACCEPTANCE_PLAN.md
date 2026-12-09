# OmniOperator 全项目长程验收计划

正式版前全项目执行以 [全项目方案](PROJECT_RELEASE_ACCEPTANCE_PLAN.md)、[逐项验收矩阵](PROJECT_RELEASE_ACCEPTANCE_MATRIX.md) 和 [接手提示词](PROJECT_RELEASE_ACCEPTANCE_PROMPT.md) 为入口。下文保留上一轮 WorkWeb 归档批的验收接手参考。

执行目标是把当前 WorkWeb 项目从可运行的工作树推进到可复现、可恢复、可评审的候选版本。覆盖正式界面、内核、数据、公开接口、渠道和设备、三平台、构建发布、性能和 24 小时稳定性。每个发现都经过定位、修复、生产入口复验和证据登记。

2026-12-09 验收轮已签收稳定性。本轮按补验计划推进其他项目，长跑章节供后续独立发布轮次使用。[本轮补验计划](PROJECT_RELEASE_FOLLOWUP_PLAN.md) · [本轮签收](evidence/soak-owner-acceptance-2026-12-09.json)

执行 Agent 从 [接手提示词](WORKWEB_PROJECT_ACCEPTANCE_PROMPT.md) 开始。各阶段的外部资源缺口单独留在验收清单，执行者继续处理同阶段可运行的场景及后续阶段。

## 1. 起点与版本归属

| 项目 | 2026-12-09 接手时核实 |
| --- | --- |
| 项目与主线 | Windows 工作区 `D:\xm\OmniOperator`，开发主线 `v2`。当前分支 `workweb-only`，HEAD 为 `0bd67365036e196148569ab8bfc61f13ac75f334`。 |
| 待验对象 | WorkWeb 归档批存在已跟踪差异和未跟踪新文件。验收工作树必须包含这批变化，尤其是 `WorkWeb/ui/panels/`、`web/archive/`、新增后端资源清单、旧文件移除和生成索引。 |
| 初始源码指纹 | 按现行候选工具扫描范围测得 `9188f451577d188d752677f8207826d5688821ab0db26c2490a511a84e73a46e`。执行时重新采样并绑定实际工作树。 |
| 功能和接口基线 | WorkWeb 功能目录 v38 的 174 项为原生 162（含恢复的 automation.hooks）、缺合同 6、只读 3、离线 3。当前 OpenAPI 3.1.0 为 250 路径、308 操作。 |
| 已有证据 | 归档批已有入口及 WorkWeb 专项、发布与兼容专项、浏览器矩阵和隔离包测试。当前工作树全量、干净机与 24 小时以新候选独立取证。 |

交接人先读仓库规则和当前源码，核对 `git status`、`git diff --name-status HEAD`、暂存区及新增文件。按确认归属的文件清单在隔离工作树制作本地检查点，带齐修改、新增、删除和重命名。原工作树留在原处，跨机器只交接脱敏的已审源码、完整提交 SHA、源码指纹及产物哈希。Windows 和 Mac mini 使用交接约定的短名分支，核对 Gitee 与 GitHub 的来源归属。 [开发交接](HANDOFF.md) · [架构](reference/ARCHITECTURE.md) · [归档证据](WORKWEB_ARCHIVE.md)

本地检查点记录提交 SHA、工作树/候选指纹、`uv.lock` 和测试配置 SHA-256、Python/浏览器版本、平台/架构、关键原生 helper 与 wheel 哈希。构建、测试与报告均引用其实际被测版本。源码、测试、锁文件、运行配置或产物变化后，按影响复验。等待外部回执的旧候选可以继续留档。

## 2. 执行秩序与接续

1. **建立事实。** 在隔离目录完成入口探测、测试收集和现有专项冒烟，建立覆盖表与缺陷表。每条覆盖记录挂一个真实入口和可判断的结果。由 `features.json`、WorkWeb 功能目录、实际 OpenAPI、CLI 帮助和各平台合同生成待验证清单。缺口有负责人和下一动作。
2. **边验证边修复。** 优先处理数据损坏或权限越界、重复外部写、无法启动或完成关键任务、恢复失败。随后修复兼容、可访问性、状态呈现和有证据的性能问题。每一项保存失败复现，最小修复后运行同一用例和直接调用方，必要时增加能稳定抓住回归的断言。
3. **小批集成。** 单 Agent 按表执行即可。有多个执行者时，共享一份冻结基线，以短名工作树按领域分工。数据库迁移、公开合同、共享组装、锁文件和候选报告分别由指定责任人写入。合入者再跑交叉调用方，连续只保留一份同候选全量或长跑活动。
4. **有限重试。** 同一错误先保存完整回执，定位到首个失败边界。按证据改变一个变量，例如单例运行、隔离目录、固定 fixture、受控资源负载或正确工具链，再重试。两个有依据的尝试仍遇同一限制，就保留最小复现和已试方法，转到下一个可运行事项。修复或环境变化后从该 nodeid 继续。
5. **持续推进。** 设备、账号、宿主权限、原生环境或依赖包缺失时，用已有隔离端口、回放、受管进程或容器配方完成能做的合同验收，另外登记缺失的原生场景、所需资源和可直接续跑的命令。记录状态后立即执行其他条目。可运行的 P0/P1 代码缺陷持续修到回归通过，完整验收结论按实证判定。
6. **保持现场可恢复。** 耗时任务留独立日志、JUnit、执行身份和最后进度，执行者持续检查实际进程直到退出。工具会话或机器中断时，下一会话先按已有回执确认可续传性，再续跑当前候选，复用内容相同的已通过报告。 [测试纪律](reference/TESTING.md)

现有项目环境用 `uv run --no-sync`。为候选构建新增的环境单独创建并按锁定依赖装配。涉及写入、崩溃、恢复、升级、服务启停和卸载的实验使用隔离实例、临时数据、专属端口及脚本所拥有的进程。真实账号、付费模型、真机和生产切换依照已有的授权、预算和审批执行。归档和对外发布按交接中的所有者授权执行。

## 3. 全覆盖执行表

并行域共享同一套缺陷、覆盖与候选标识。完成条件以可复核证据为准。

| 编号与领域 | 主要动作 | 收口证据 |
| --- | --- | --- |
| A0 基线、入口与归档 | 核对 WorkWeb 工作树、启动脚本、旧可编辑命令和最终 wheel 命令。检查根入口、历史书签、未知页、静态资源清单、OpenAPI、README 和开发导航。检查旧工作台源码归档范围、版本来源和打包排除。 | 同源源码、测试配置和依赖清单，隔离启动和关闭，浏览器落到 `/workweb/`，历史入口的重定向和旧资源拒绝访问。 |
| A1 WorkWeb 产品全路径 | 逐条走 174 项目录及新增条目。原生动作走控件、公开 API、结果回读及刷新。会话预填写入可编辑草稿后由用户动作发送。只读条目核对范围与空态。离线路径校验帮助、前置条件和回执。覆盖主会话、审批、进展、Worker、上下文、配置、文件、终端、设备、数据和运维。 | 目录 ID → 面板/控件 → 方法/路由 → 回读/错误的覆盖表。桌面到 390px、四视口三主题、键盘焦点、错误恢复、请求交错、重复点击、断线刷新、Agent/会话切换和无横向溢出。 [界面标准](design/WORKWEB_UI_STANDARD.md) · [视觉验收](design/UI_REVIEW.md) |
| A2 HTTP、CLI 和访问边界 | 对照实际 OpenAPI、前端客户端、功能目录、HTTP 路由和 CLI 注册。逐域覆盖成功、空列表、分页/游标、边界参数、修订冲突、标准错误、超时、SSE 重接、请求键幂等。用隔离所有者、Agent 和会话数据验证鉴权、撤权、对象归属、日志脱敏、静态挂载和路径边界。 | schema 与方法/路由差分，已知兼容性结论，HTTP、CLI、浏览器调用方回归。未知写入的处理和重复请求的回执一致性。 [接口映射](WORKWEB_API_MAP.md) |
| A3 内核、协作与调度 | 验证 Run 阶段、队列、预算、模型/工具路由、工具批准、澄清、Stop/Resume、取消、有限重试与恢复。覆盖 OWA Ticket、Worker/委派、计划、上下文接手、补丁检验、工程交付证据、Hooks、配对执行器、执行隔离以及调度/投递。对派发前、已派发回执不明、提交后丢回执等位置故障注入。 | 实际生产入口和 SQLite 账本可互证。逐次审批与代次正确，unknown 可核查，幂等操作可复查，持有中的真实资源被回收且完成证据与结果匹配。 [内核合同](reference/KERNEL.md) · [OmniWeave](reference/OMNIWEAVE.md) |
| A4 数据、升级和恢复 | 使用已脱敏的旧候选副本及非空合成数据，覆盖当前迁移链、并发打开、旧结构升级、备份恢复、读取隔离、回滚、导入导出、记忆/对象擦除、审计/保留和引用回收。关键路径在写入中断、权限撤销和强制退出后重开。 | 迁移头、SQLite 完整性、关键表计数/字段/对象引用摘要及恢复副本哈希。旧维护程序的资源要求与当前 WorkWeb-only 包兼容性单独验证。 [打包、更新与恢复](reference/V2_PACKAGING.md) |
| A5 能力、渠道和设备 | 覆盖模型/凭据/视觉、技能、插件、MCP 目录与 OAuth 回环、媒体及索引、浏览器文件、QQ/B 站、受管终端、安卓、桌面及受控配对端。测试授权丢失、空/禁用状态、断开重连、对象换代、回执不明、停止清理与节流。先跑隔离全路径，再跑已有授权的真实读取、测试账号与安全的专用动作。 | 每一能力记录软件注入和真机证据来源。核对对应输出、隔离和回读。真实模型按冻结题集、版本、参数、预算、成功判据和实际费用记录。 |
| A6 平台、构建与生命周期 | Windows 干净环境跑安装、启动器、服务生命周期、升级、回滚、备份恢复、保留数据卸载和进程/端口归属。Mac mini 原生 arm64 候选验 helper、Swift、签名/cdhash、TCC 授权/撤销/恢复、用户域服务、锁屏、睡眠。Linux 分别验 X11、Wayland/portal、用户服务和原生容器的非 root、卷持久化及优雅停机。各平台构建同源 wheel 与依赖包。 | 环境、完整 SHA、wheel/依赖包/helper 哈希、安装与退出收据、迁移和再打开证据。明确宿主机、VM、WSL、容器和原生图形会话实际覆盖。 [Mac 收尾清单](MACOS-CLOSEOUT-2026-11-29.md) |
| A7 性能与可维护性 | 用冻结的交互、并发、媒体、大对象、分页、长对话及启停负载复测启动到 ready、首屏、P50/P95 请求和回合延迟、CPU/RSS、句柄、线程、子进程、SQLite/日志/对象增长和测试耗时。用一致环境、版本和工作量做多轮前后比较。依据剖析结果提交小批优化，复跑关键业务与故障场景。 | 同机同输入的版本、命令、样本数、测量值及可复现的改善，错误率、取消、审批、证据和资源归属的复验。格式检查覆盖正式共享资源，已知 Prettier 问题作为可修项。 |
| A8 集成全量与候选闸门 | 合入修复后在隔离干净检出固定完整候选。执行源码快照、完整测试收集、一次离线仓库全量、严格类型、Ruff、Python 格式、前端语法与格式、包构建、隔离安装及包内业务 UI。保留原始命令、退出码和文件哈希。 | 本版 JUnit、原始测试清单、软件/平台覆盖表、候选闸门报告、构建件、最终分支和复验记录。旧全量、不同源、单文件和复跑都保留自己的证据归属。 |
| A9 24 小时与验收交付 | 固定候选的真实启动身份、实例、collector、版本和限额，先做短预检。启动同源连续采样，同时完成独立准备、文档和已授权外测。拿到采样最终报告后核对时长、样本/异常、资源、清理、失败与未知回执增量。最后按各平台和路径核对签收材料。 | 采样链、出具报告的命令和退出码、测试工作量、有界阈值、异常调查、独立证据哈希与明确候选结论。 [验收材料](reference/ACCEPTANCE.md) |

### 原生覆盖与平台跳过

旧 Windows 候选曾因平台跳过被 `v2_candidate_gate.py` 拒绝。当前闸门要求全量 JUnit 与收集集合一致，并且零失败、零错误、零跳过。先运行当前合同，保留实际结果。对于设计要求跨平台执行的测试，从同一源码、测试和配置收集适用平台及原始跳过原因，在适用原生环境取得对应完整 nodeid 的通过回执。比较平台名称、版本、测试标识和证据哈希。超时、崩溃、意外跳过、来源不符和缺失行保留其实际状态。 [既有候选记录](WORKWEB_W19_W21_CANDIDATE_2026-12-07.md)

若确认闸门结构需要承接跨平台证据，以独立改动实现可核验的合并合同。原始 JUnit 保真，测试回归为错平台、错提交、缺失、失败、重复、意外跳过和不适用平台的真实证据分别给出判定。完整跨平台实证齐备前，已有候选闸门结果按原样登记。修闸门、构建和诊断其他场景可以继续。

已知的安装配对探测、Windows UIA、前台 Worker 和受管作业失败先按原 nodeid 在同一宿主比较基线与候选。Windows 原生 UIA 诊断可使用 `scripts/ci_v2.py --windows-repository native` 的独立报告，完整的官方 Windows 分段还包含 `remaining`。通用 V2 CI 使用 `test_v2_*.py` 的收集规则，WorkWeb 浏览器专项另行取得相应证据。卡住的子进程保存进程树、最后完成的 nodeid 和输出后按实际原因恢复，原失败留在该轮报告。 [既有集成记录](evidence/dev-final-integration-2026-12-08.json)

## 4. 常用命令与产物核对

以下命令从与当前阶段匹配的仓库根执行。先为本轮选一个私有证据目录，指定路径的输入来自本次环境或已核对回执。日常阶段使用专项命令，正式全量集中在 A8。

```powershell
$qaRoot = Join-Path ([IO.Path]::GetTempPath()) ("omni-workweb-qa-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $qaRoot | Out-Null
$repoRoot = (Get-Location).Path
$sourceProof = Join-Path $qaRoot "source.json"
$fullJunit = Join-Path $qaRoot "full.xml"

git status --short --branch
git rev-parse HEAD
uv run --no-sync python scripts/v2_candidate_gate.py snapshot --root $repoRoot --output $sourceProof
uv run --no-sync python scripts/project_index.py --feature kernel
uv run --no-sync pytest -q -n 0 agent/tests/v2/ui/test_workweb_feature_directory.py agent/tests/v2/ui/test_workweb_api_parity.py

# 候选冻结后取得原始 collection、完整日志与 JUnit
uv run --no-sync pytest -q -n 0 --collect-only
uv run --no-sync pytest -q "--junitxml=$fullJunit"
uv run --no-sync python scripts/run_pyright.py
uv run --no-sync ruff check agent/src/omni
uv run --no-sync ruff format --check agent/src/omni agent/tests agent/scripts agent/hatch_build.py
npm --prefix web run format:check
uv run --no-sync python scripts/check_frontend.py
uv run --no-sync python scripts/check_package.py --build-dir (Join-Path $qaRoot "package")
```

- 用 `scripts/project_index.py --feature` 按实际领域选择测试。没有专项命令时定位生产入口与已有夹具。修复后按失败 nodeid 和直接调用方复验，`--lf --last-failed-no-failures=none` 用于已有失败缓存。
- 用 `scripts/build_v2_dependencies.py` 物化平台依赖清单，再用 `scripts/check_v2_installation.py` 的 `--wheel`、`--sha256`、`--dependency-bundle`、`--dependency-sha256` 和 `--output` 验证同源包。平台命令、Docker 配方和手动 CI 入口以现行手册与 `.github/workflows/v2.yml` 为准。缺少 Docker 引擎时保存配方和构建输入检查，继续候选链的其余项。
- 依现有候选工具输入生成八项回执及 `manifest.json`。再执行 `uv run --no-sync python scripts/v2_candidate_gate.py assess --root $repoRoot --manifest $gateManifest --output $gateReceipt`，其中两个路径指向本批新文件。候选验证按工具的实际返回收口。
- 在 A9 用已核对的候选启动专用实例。取样限制以 `docs/v/reference/v2-soak-limits.example.json` 为字段参考，在开始前依本机基线和授权工作量登记。用 `uv run --no-sync python scripts/v2_soak.py run --home $isolatedHome --url $loopbackUrl --output $soakEvidence --limits $reviewedLimits --hours 24 --interval 60`，再用 `uv run --no-sync python scripts/v2_soak.py report --output $soakEvidence`。同一 boot/collector 的续跑按脚本 `--resume` 合同核对整条链。中断、换代、超限或采样断档保留原报告，按实际原因修复并重新计时。故障注入在独立实例进行。

## 5. 证据、结论和长期维护

- **覆盖表**每行记录领域、功能 ID、入口/用例、平台与场景、同源 SHA 或指纹、结果、证据路径、所需回执和下一动作。结果使用“通过”“失败”“平台不适用”“待原生或授权实证”等明确状态。场景矩阵同时收录真实环境和隔离输入的证据等级。
- **缺陷表**每行记录优先级、首个坏边界、复现输入、归属、补丁或提交、先红后绿的 nodeid 与直接调用方结果、仍缺的外部条件。把环境故障和程序缺陷的证据都留住。再做一次独立差异复核，核对敏感信息、数据保全、权限与回滚。
- **发布候选证据**保留完整原始日志和 JUnit、收集清单、构建件和依赖包哈希、平台收据、24 小时总结与可复现命令。截图、数据库副本、令牌和测试账号凭据留在受控本机目录。仓库证据仅写脱敏摘要。
- **最终交付**报告本批各阶段结果，列出已修复问题、未解决问题、剩余真实验收的条件、谁可执行及精确复跑命令。分别给出“同源离线候选结果”“原生与真实场景结果”“24 小时结果”“发布评审状态”。验收通过以目标场景、现有门槛和同源证据都成立为准。对外发布由所有者确认对应候选。
- **下一候选接续**按差异触发相应领域与调用方的专项。多域集成时重新冻结并执行全量。依赖、迁移或原生 helper 变动时更新对应证明。持续把结论写回 `docs/v/tasks.json` 已有的 WORKWEB-ARCHIVE、UI-V3、RC、WIN、MAC、LINUX、KERNEL-EVAL 和 SOAK 等任务行，并运行 `uv run --no-sync python scripts/task_status.py`。增删文件后再生项目索引。
