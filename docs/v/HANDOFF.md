# 开发交接

先看 [当前状态与未完成项](STATUS.md)，再核对本机分支、提交和实际源码。任务编号、下一步、完成条件和已有证据统一维护在 [tasks.json](tasks.json)。同一事项沿用同一行，完成时附被测提交、平台与证据，再生成状态页。

## 2026-12-15 长期总计划与 1.1.0 收口（当前入口）

**长期计划入口已更新为 [ROADMAP.md](ROADMAP.md)（v3.0，2026-12-15）**，替代原 `OPTIMIZATION_ROADMAP_2026-12.md`；原计划范围与 B001/B002 执行记录移入 [ITERATION_LOG_2026-12.md](ITERATION_LOG_2026-12.md)。**文档入口与权威索引见 [DOC_INDEX.md](DOC_INDEX.md)**（10 分钟阅读路径、计划/合同/设计/生成物/历史分类）。批次节奏、DoD、证据与 CI 策略见 [ITERATION_GOVERNANCE.md](ITERATION_GOVERNANCE.md)；发布门见 [reference/ACCEPTANCE.md](reference/ACCEPTANCE.md)。

**1.1.0 已按现有条件发布（2026-12-18）；当前分支进入 1.2.0 维护**：
- **1.1.0 发布（2026-12-18）**：annotated tag `v1.1.0` 指向候选 `8c7ec4d8`（tree `b82a9e19…`）；云端整轮 CI run `50106060144`（`f18cb944`）全绿；release evidence `evidence/release-1.1.0-2026-12-18.json`；`releases.json`/CHANGELOG/README/STATUS 已更新；Gitee/GitHub 分支与 tag 回读一致。发布时例外已如实登记：24h 按 owner waiver（1439 样本/86,394.5 s/0 失败，report 仍 `duration_below_24h`、不标 passed）、桌面 capture/assess 因无交互桌面 env-blocked、现有分段 3 并行 UI flaky（串行全过）+ native capture 1 失败、官方 1.0.0 原工件与真实模型/账号设备/容器/签名仍缺；`production_release_ready=false`、`external_acceptance_complete=false`。

- 候选冻结 `8c7ec4d8`（tree `b82a9e19…`，源码指纹 `b819af24…`/2040 文件；wheel `0345209…`/2,929,329 B、sdist `21b8486…`、依赖包 99 wheels/`483c079…`）；隔离安装 verified、1.0.0→1.1.0 升级/迁移/回滚演练通过；本地 remaining 9,589 passed/3 UI 负载 flaky（串行全过）/28 skipped，native 11/12（`capture` 需交互桌面）。详见 [RELEASE_1.1_GATE_GAPS.md](RELEASE_1.1_GATE_GAPS.md) 与 [RELEASE_1.1_OWNER_RUNBOOK.md](RELEASE_1.1_OWNER_RUNBOOK.md)。
- 分支 `opt-b001` 已在 1.2.0 方向推进（B005 交付：ports/schema/UoW 分包、数据地图与隐私演练、候选预检/24h 归档工具、扩展与技能 lint、架构环守卫、CI 策略加固、文档索引等；当前 HEAD 见 `git log -1`，Gitee 已同步、GitHub 以本地回读为准）。候选仍 `8c7ec4d8`；候选后的源码（tracing/metrics/CJK 及 B005 全部）**不进 1.1.0**；建议保持该候选（D-01 待 owner 确认），交互桌面重放必须用候选 worktree。
- 24h 采样（2026-12-16 收尾）：旧 campaign 899 样本（14.99h、0 失败）因中断不计通过；新 campaign（`D:/xm/omni-soak/evidence-24h-2`，2026-12-15 11:14:55 启动）结束时 **1439 样本 / 86,394.49 s / 0 失败（23.998h，距 24h 差 5.5 s）**。**所有者 2026-12-15 16:29 书面豁免 24h**（“运行超过 1 小时即可默认正常”）；`soak_archive --owner-waiver` 记录 `status=owner_waived`、`stability_gate_satisfied=true`（初版 `evidence/v2-soak-owner-waiver-2026-12-15.json`、最终 `evidence/v2-soak-final-2026-12-16.json`），但 report 自身仍为 `duration_below_24h`、**不标 passed**。采样器已结束、候选服务 PID 13520 已停止；最终 `candidate_preflight`（`evidence/candidate-1.1.0-preflight-2026-12-16.json`）重核哈希通过，blockers 仅 desktop/segmented（24h 按豁免记录）。
- 所有者决定沿革：2026-12-15“允许执行，全部同意”（D-01 保持 `8c7ec4d8` 等默认决定记录在 ROADMAP §11；D-10 外部资源仍 env-blocked），16:29 书面豁免 24h，16:39 选择暂缓发布等交互桌面/assess；2026-12-17 所有者授权按现有条件发布 1.1.0（“CI 修复之后整轮重跑一下，没问题就提交推送与发布”）；2026-12-18 云端整轮 CI 全绿后完成发布。本机交互桌面探针仍失败（无交互桌面），桌面 native+remaining 与 8 项 `assess` 作为发布后补验保留；原“未创建 tag/未写 release 回执/未发布”状态已于 2026-12-18 发布时结束（见上方发布记录与 `evidence/release-1.1.0-2026-12-18.json`）。
- 2026-12-15 复核（`evidence/candidate-1.1.0-verification-2026-12-15.json`）：已建候选干净 worktree `D:/xm/omni-110-candidate`；候选 strict Pyright 0/0、ruff/format 通过；已知 3 个并行 flaky 串行 3 passed/52.9s；architecture/openapi/execution 14 passed/33.5s；隔离安装再次 verified=true；桌面 capture 探针仍失败。**重要**：冻结快照 b819af24 与干净检出快照 f86aa90d 有 112 个文件仅行尾差异（0 语义差异）；桌面重放 manifest 必须用候选 worktree 现场 snapshot（f86aa90d），release evidence 同时记录两者与对账；是否重冻产物待 owner 决定。
- 下一步：1.1.0 已发布；发布后补验（候选 worktree 交互桌面 native+remaining、8 项 manifest/assess、用 `source_snapshot_reconcile.py` 核快照、官方 1.0.0 原工件到位后的正式升级重放，以及真实模型/账号/设备/容器/签名）不改变已发布 tag；1.2.0 按 ROADMAP §7 在 `opt-b001` 继续。
- 2026-12-16/17 云端 CI 收尾（`evidence/ci-validation-2026-12-16.json`、`evidence/ci-validation-2026-12-18.json`）：run `49523301364` 暴露并修复 schema 分包 image_objects metadata、TYPE_CHECKING strict 表 553 文件、task_status 私有证据不渲染为链接、migration_lint 行尾归一化、workflow checkout `fetch-depth: 0`、macOS preflight/transport 仅 darwin 运行；run 49799364246/49850400554/49909587185 修复慢速 runner 超时（5e839010）、下划线等待字面量与 skills/job 竞态（93194474）、Windows UI 4 串行分片（60d50181）；run 49948413467/49978466284 修复外部作业交付 tick 与 UI 路由竞态（df4fb277）、macOS arm64/Intel runner 选择（6f8c7ff8）、剩余轮询 deadline 与 project 索引（9c754325）；run 49996459459/50024263935 依次修复 macOS 三个慢 runner 竞态（cd6b9ba5）与终端 kill 竞态（2fb24c21）；run 50049281778 修复 macOS 传输清理竞态、根级 UI 测试并行超时与窄屏导航点击拦截（176448e9）；run 50077585168 通过 Windows 非 UI、全部 UI 分片与 Ubuntu，仅 macOS 因清理轮询递归与 hooks 汇总竞态失败 → f18cb944 修复轮询递归、hooks 汇总可空窗口与 wait_run 120s；run `50106060144` 在 `f18cb944e1c5cf92ddda7b86e3953b7968c9c35f` 上全部非跳过 job 全绿。
- 证据与回执：`evidence/release-1.1.0-2026-12-18.json`、`evidence/ci-validation-2026-12-18.json`、`evidence/ci-validation-2026-12-16.json`、`evidence/candidate-1.1.0-preflight-2026-12-16.json`、`evidence/candidate-1.1.0-verification-2026-12-15.json`、`evidence/v2-soak-final-2026-12-16.json`、`evidence/privacy-drill-2026-12-15.json`；快车道现为 25 步/177 项；`ROADMAP.md` 变更记录已到 v4.20。
- 长期程序 OPT-11..OPT-20 已登记到 [tasks.json](tasks.json)；1.2.0（架构第一波+数据治理+渠道/扩展 SDK）、1.3.0（V2 strict 100%+V1 迁移指南+SDK v1）、2.0.0（V1 退场）排期见 ROADMAP §7。D-01..D-11 已于 2026-12-15 按建议记录（ROADMAP §11）；1.1.0 已发布，后续按 1.2.0 RN 车推进。

## 2026-12-14 1.0.0 发布收口与优化迭代接续

**1.0.0 已由所有者按现有条件发布**：tag `v1.0.0` → commit `c94c9d2b`（tree `c5681f27`），wheel `e669bd79…`（2,927,209 B）、sdist `f1ad9b3b…`、110 个依赖 wheel 与 51 资源打包证据位于本机 gitignored `temp/release/v1.0.0/`。发布回执已回填 [release-1.0.0-2026-12-11.json](evidence/release-1.0.0-2026-12-11.json)，发布注册表 [releases.json](releases.json)，机器门 [check_release_consistency.py](../../scripts/check_release_consistency.py)。**外部验收仍未闭环**：192 项台账 pass 154 / env-blocked 30 / not-applicable 8；冻结候选 `164a5398` 分段闸门 ready=true、0 blockers，但 `whole_v2_complete=false`、`production_release_ready=false`；24 小时标准留后续独立发布轮次，本轮引用所有者签收的 17.268 小时 / 1,034 样本 / 0 失败。

**当前迭代入口是 [全方面优化与持续迭代计划](OPTIMIZATION_ROADMAP_2026-12.md)**，节奏与 DoD 见 [迭代治理](ITERATION_GOVERNANCE.md)。B001 首批（1.0.x 收口轨）包含：1.0.0 证据回填与发布注册表、发布一致性门、状态口径统一、1.0.1 文档/证据补丁、快车道 CI、代码健康 ratchet、性能基线门、flaky 第一批、KERNEL-EVAL 缺口准备。台账 `OPT-00` 进行中、`OPT-01..09` 已排期。

- 发布后的审批档位 manual/auto/full 在途改动（迁移 `v2_0075`、settings/UI/18 个测试）属原会话，**不并入 1.0.0/1.0.1**；由原会话收口后再进入 1.1.0。
- 本轮已在任务分支 `opt-b001` 落地发布回执、注册表、一致性检查器与状态页口径；下一步从 B001 剩余项接续，外部平台/真实能力项按 `OPT-01` 逐项关闭。
- 分支/镜像核对：本机 `readme-owa-intro` 即 `origin/v2`（`c94c9d2b`）；本地 `v2` 在另一 worktree 落后 3 个提交；远端 Gitee/GitHub 实际状态需联网回读。

## 2026-12-11 最终收尾轮（接续入口）

固定候选 **`164a5398`**（tree `b5e41c58`，源码指纹 `9eed1105…`/1993 文件，wheel `ac7d5a4f…`/2,940,514 字节），验证器交付 **`7426fe5f`**。本轮在独立 worktree `D:\xm\omni-final-followup`（分支 `release-final-followup`）把平台跳过收紧为 28 行精确合同（nodeid 范围、原始原因、允许平台、必要依赖），验证器升为 `omni-v2-candidate-gate-code-3`（脚本 SHA-256 `1764ba83…`）；冻结候选重放 `ready_for_windows_offline_review=true`、0 blockers、28/28 登记与证明，旧 single 模式仍保留实际拒绝，先红后绿 4/22 失败→66 通过。真实环境方面：按产品声明的 **windows-user** 目标完成冻结 wheel 隔离安装、Task Scheduler 注册、启动就绪（PID/创建时间/boot）、WorkWeb+owner API 合成写入读回、优雅停止、重启、注销、保留数据（db SHA-256 不变）、再注册再启动读回再注销，清理后无任务/端口/进程残留；WSLg X11（X.Org 24.1.6）与 Wayland（wayland-0，GTK 窗口）传输与窗口位图实测，但正式 Linux acceptance 因非 logind 会话返回 `desktop_session_unverified`，portal 缺后端未执行；容器引擎、真实模型/账号/设备与签名证书缺席，均已登记条件与精确复跑命令；AUTH-10 合成脱敏探针无泄漏。四个独立状态、192 项台账最新 Windows/平台列与 remaining_gaps 见 [最终收尾回执](evidence/windows-final-followup-2026-12-11.json)；台账最新版本见 [192 项台账](evidence/release-ledger-final-2026-12-11.csv)（macOS 原始 154/30/8 不变）。正式发布仍未就绪，由所有者评审。

## 2026-12-10 Windows 分段闸门与平台补证轮（接续入口）

固定候选 **`164a5398`**（tree `b5e41c58`，源码指纹 `9eed110569abbf5d8f8ca71807d864a342628b702f31c9875b1b49286d744dbd`/1993 文件，wheel `ac7d5a4f…`/2,940,514 字节）。本轮在独立 worktree `D:\xm\omni-gate-followup`（分支 `release-gate-followup`）实现官方 `native + remaining` 分段证据模式（`agent/scripts/v2_candidate_gate.py`；验证器 `omni-v2-candidate-gate-code-2`，脚本 SHA-256 `410eee41b4fa2cce0a7994200b2fc9484427fab0ea7f4e2e5e2a708bf04ec1db`；旧单份全量模式保留兼容），并对冻结候选回放：9495 = native 12 + remaining 9483，两段退出码 0；remaining 9455 passed / 0 failed / 28 skipped。原始全量 9495 项 9463/4/0/28 保留为非权威历史，4 项失败均在官方分段中通过。28 项平台 skip 全部由同源原生回执关闭：macOS 27.2.1 arm64 25 passed（uv.lock `3900d190…`，JUnit `88faa08b…`）、WSL2 Ubuntu 24.04 Linux 3 passed（dbus-next 0.2.3 与 POSIX 2 项，JUnit `c9973f01…`）。机器闸门 `ready_for_windows_offline_review=true`、`blockers=[]`、8/8 检查；`whole_v2_complete=false`、`production_release_ready=false`。四个独立状态（Windows 分段复验 / 机器离线闸门 / 跨平台与真实环境 / 正式发布评审）、可复跑命令与 remaining_gaps 见 [Windows 分段闸门回执](evidence/windows-segmented-gate-2026-12-10.json)；192 行台账补充见 [Windows 台账补充](evidence/release-ledger-windows-gate-2026-12-10.csv)（原文不改，status 154/30/8 不变）。
- 验证器边界：闸门/测试改动会改变新工作树源码指纹；本回放以 `--root` 指向冻结 worktree 复核旧候选。若把验证器改动并入新的发布候选，必须重新冻结并重取受变化影响的证据。
- 仍欠：HOST-03 干净 Windows 真实服务、HOST-06/07/08 Linux 桌面、HOST-09/10/AUTH-05 容器、真实模型/账号/设备、24h 连续采样、Mac 公证/Windows 签名。
- 回交：分支 `release-gate-followup` 先推 Gitee、再同步 GitHub 同 SHA；最终 SHA 与 gateway 字段见回执。

## 2026-12-09 正式版前验收轮（接续入口）

本机 `workweb-only` 的上轮验证候选 **D = `a43a58d0`**（源码指纹 `a6e6e62318862d649d0677d4d1d0549102ed237e2531915308e3f817d5d5404d`，9476 项收集）。证据目录 `output/acceptance-2026-12-09/` 含 `coverage/coverage.csv`、`issues.md`、`candidate/candidate.json` 与原始报告。当前任务从全量红项、192 项矩阵和候选评审缺口接续。[上轮证据摘要](evidence/release-acceptance-2026-12-09.json) · [补验计划](PROJECT_RELEASE_FOLLOWUP_PLAN.md) · [补验提示词](PROJECT_RELEASE_FOLLOWUP_PROMPT.md)

Mac mini 从 `workweb-only` 的交接提交在独立 worktree 接续，先做 arm64 helper、macOS 原生跳过项和包生命周期。 [Mac mini 补验交接](MAC-MINI-RELEASE-HANDOFF.md)

- 已通过：严格类型 522 文件 0 error/0 warning、ruff、格式 1698 文件、前端 35 模块、直接 wheel＋sdist→wheel＋隔离导入 51 资源一致、隔离安装 `verified: true`、包内业务 UI 16 项、Windows 原生 UIA/前台 Worker 12 项、产品域非 UI 全量 8865 passed/0 failed/28 skipped。
- 同源全量原始 JUnit 保留。`-n 0` 9424/24/28（5:54:12），`-n 2` 9431/17/28（2:52:05）。串行复验通过。UI/UIA 时序、进程回收和 `-n 0` 的 5 项 OmniWeave HTTP 红项均纳入下一轮根因诊断。
- 根候选闸门八项中七项通过，唯一阻断为原始全量。28 项 Windows 跳过含 25 项 macOS、1 项 Linux `dbus_next`、1 项 POSIX 目录描述符及 1 项符号链接权限。旧平台清单标记前序 C，下一轮从最终候选的原始 JUnit 重建清单，并以原生回执补证。
- **本轮稳定性验收通过（所有者签收）。** 候选 D 实测 17.268 小时、1034 样本、0 失败，服务与采样进程已结束。本轮直接引用签收与原始证据，补验继续其他项目。后续独立发布轮次执行连续 24 小时标准。[本轮签收](evidence/soak-owner-acceptance-2026-12-09.json) · [后续采样标准](reference/ACCEPTANCE.md)
- 本轮修复 10 项缺陷（严格类型、OmniWeave 失败路径 NameError、合并丢失 Hooks/交付/开发队列、serve 诊断、类型文档/格式门、媒体 UI 导入、AbortError、受限环境启动、入口探针回归），先红后绿记录在 `output/acceptance-2026-12-09/issues.md`。
- 仍待签收的外部环境包括干净 Windows 服务注册、Mac/Linux 原生、真实模型/账号/设备和 Docker 引擎。旧候选 `3d47cae2` 的对象与本机 wheel 已核对，可安排隔离升级和回滚。全项目矩阵仍有 87 项无对应登记，E2E 的 7 项合并记录需拆开。实际发布由所有者确认。[逐项补验入口](PROJECT_RELEASE_FOLLOWUP_PLAN.md)

## Windows 集成候选与 Mac 复验

冻结源码 **7022d6fba124059e62d28fb2dd0eb868fd8889e8**。Windows 离线全量 8915 通过、0 失败、0 错误、28 跳过，3259.42 秒。Windows 候选闸门暂未通过，阻塞见候选回执。Windows 官方包生命周期和证据哈希已归档。[候选回执](evidence/v2-windows-integration-2026-11-29.json)

复查这份冻结候选时，Mac mini 在独立工作树检出该完整 SHA，按收尾清单 §8 执行以下验证。[Mac 收尾清单](MACOS-CLOSEOUT-2026-11-29.md)

- arm64 重建 helper，两组 Swift 门禁、严格签名与 cdhash、固定安装及 TCC 授权、撤销与恢复。复跑 macOS 平台专项、传输故障与回收、终端代次门、预检及桌面调用方。
- 从该源码构建 wheel 和平台依赖包。用隔离实例验证官方安装、升级、备份恢复、迁移与切换、状态核对和保留数据卸载。记录 v2_0068、仓库与运行指针对齐、预检六项及产物哈希。
- 复验锁屏安全降级、解锁恢复和恢复后原生实写。记录睡眠窗口和干净机 Gatekeeper 的实际可用性。既有 72 小时采样仍归属原 wheel。
- 回传完整源码 SHA、wheel／依赖包／helper 哈希、TCC、预检、隔离生命周期和缺口。回执放在 docs/v/evidence/。Mac 已将回执入口迁至 v2。若 macos-closeout 恢复，该分支的回执同样按源码 SHA 核对。代码修复使用独立任务短名分支并附受影响专项。

## 当前接续顺序

WorkWeb 工作台收口批的页面、接口客户端、旧书签和构建资源以 [入口与归档记录](WORKWEB_ARCHIVE.md) 为准。旧 V1/V2 界面收在 `web/archive/`，日常开发从 `WorkWeb/ui/` 与 [功能开发地图](index/FEATURES.md) 接续。

正式版前的全项目架构与内核审查、缺陷修复、优化和各平台验收从 [正式版前方案](PROJECT_RELEASE_ACCEPTANCE_PLAN.md)、[逐项验收矩阵](PROJECT_RELEASE_ACCEPTANCE_MATRIX.md) 与 [执行提示词](PROJECT_RELEASE_ACCEPTANCE_PROMPT.md) 接续。

WorkWeb W01–W25 的开发队列已结清。主线集成从已交付分支提取正式入口、完整功能与调用方，现行交接从两库同一版本的 `v2`／`master` 接续。发布候选、全量、真机与 24 小时仍按各自任务行处理。[主线集成记录](WORKWEB_GIT_CLOSEOUT_2026-12-07.md) · [总计划](WORKWEB_MASTER_PLAN.md)

V2 长程工程任务已排入 DEV-01 至 DEV-09，以 [开发计划](AGENT_ENGINEERING_PLAN.md) 为范围、[开发台账](tasks.json) 为进度依据。DEV-01（工程交付证据与修复后判定）已在 `dev-receipts` 分支交付：Run 详情新增可选 `delivery` 摘要（目标、变更文件版本、检查命令与退出码、先红后绿两次尝试、仍缺证据），同一检查命令与工作目录且复跑观察版本等于最终交付版本才采信；未满足检查进入有界 verify-on-stop 提醒，V2 执行时间线与 WorkWeb 工作进展快照可见。批末串行专项 45 项通过（含 2 项浏览器），HTTP 调用方整文件 8 项通过；全量未跑。[证据](evidence/dev01-engineering-delivery-2026-12-07.json) DEV-02（本地仓库、终端、测试与浏览器）已交付：新增 repo_status／repo_diff／repo_worktree／repo_apply_patch 四个工作区工具，固定 git 参数与受控离线配置，补丁按基线＋工作区相交校验后才应用，shell 回执区分测试失败/无法启动/超时/未知；delivery 增加仓库基线与补丁范围。批末串行 73 项通过（含 2 项浏览器与能力插件、运行时工具预览调用方）；全量未跑。DEV-06（扩展与 Hooks）与 DEV-07（执行隔离与审计）已由独立工作树交付并合入集成分支：任务级技能/插件/MCP 绑定与派发复核、三时点声明式 Hooks；trusted_host/os_isolated 执行环境、逐次 permit 复核、容器隔离后端与无引擎不可用回执、isolation 作业表（迁移 v2_0069/v2_0070，合并后 176 表）与 Run/capabilities 诊断。合入后集成分支串行复验 300 项通过（含迁移头/表数、WorkWeb 守卫与两处浏览器）。DEV-04（项目上下文）已交付并合入：有来源的持久项目接手摘要与历史修订、压缩保留原目标/约束/未关闭事项锚点、新会话按 Agent+工作区取回、Worker 只收获准目标片段与产物、来源擦除/遗忘/撤权/换代即失效（迁移 v2_0071，合并后 178 表）。合入后项目上下文/上下文页 19 项、WorkWeb 守卫 22 项、迁移断言 134 项通过。DEV-03（持久计划、长作业与故障恢复）已交付：task_plans（迁移 v2_0072、合并后 179 表）登记目标版本/验收条件/依赖/下一动作/预算与截止，task_plan 控制工具与 Run 详情/只读 HTTP 投影；失败回执提取失败用例与文件摘录、相同调用有界重试、连续失败以 repeated_no_progress 停止并给出 recovery 建议；等待审批/澄清/依赖的运行让出所有者并发。批末串行 81＋24＋49＋48 项通过。DEV-08（已配对远程机器）已交付并合入：所有者显式配对与能力发现、共享密钥双向互验、断开/重连/撤销/轮换；omni-paired-runner/1 回环 HTTP+HMAC 信封复用动作 ID/请求键/配对代次/租约/fence/目标/截止时间，执行端独立进程最小去重、补丁与日志按指纹回传并核对仓库基线；断连先查原动作（not_seen 重投、completed 取原回执、unknown 进入核查），本机真实两进程验证连接丢失/重连/执行端重启不重复写入（迁移 v2_0073、合并后 181 表）。分支专项 276 项通过，合入后复验通过。DEV-09（长期开发队列）本机首版已交付：只读 /dev-queue 从既有 Run/计划/审批/澄清/委派/远端派发/隔离占用/模型账本派生运行与等待原因、可开始项、交付证据、交付率、计划内审批与意外接管原因；等待任务让出容量、独立任务先交付，重启恢复现场且未知动作保持核查；WorkWeb 工作进展页显示开发队列摘要。批末串行 98＋29 项通过。DEV-05（多 Agent 仓库分工与交付）已交付并合入：owa_plan 仓库基线与核验绑定、私有 owa-workspaces 副本与补丁指纹、核验副本逐补丁应用、复用定向邮箱/产物订阅/依赖通知只重做受影响任务、交付归约的补丁候选/冲突/依赖失败/待所有者决定，仅证据匹配当前目标时原会话提交一次交付；迁移 v2_0074、合并后 182 表。合入时修复 TurnPrompt 动态通知污染 Worker 结构化提示的回归（campus 全链恢复通过）。至此 DEV-01 至 DEV-09 共 27 个子任务全部开发交付并合入集成分支。最终多模块集成收尾已完成：一次同源全量 9319 passed / 20 failed / 28 skipped（82 分钟，4-worker；失败项串行复跑 20 项通过，余 13 项在纯净基线 fc576b28 同样复现，属宿主环境/既有失败：installer pair-link、Windows UIA/foreground worker、OWA jobs）。收尾修复：WorkWeb 模块版本统一（避免双 api.js 实例导致写入冲突误判）、离线命令目录补 paired-executor、Worker 结构化提示不再被运行时通知污染、无计划时不追加计划提示。证据见 [最终集成证据](evidence/dev-final-integration-2026-12-08.json)。真实模型、双机、容器与正式验收仍待外部条件。

WorkWeb W23–W25 已交付：插件与 MCP 工具按公开参数生成可编辑草稿（生成前复核 Agent、会话、档位、授权、定义与插件快照，用户显式发送后走原 Run）；换搜索词立即撤旧请求，分页按 `list_version` 发现授权/集合变化后撤页重读；选中插件工具只读核对所选修订缓存，漂移阻止写草稿、缓存缺失沿用执行中重建。合并最小专项 44 项通过（68.55 秒），Pyright 521 文件 0 错误 0 警告；目录 v37 共 173 项，待合同项归零；开发队列清空。正式验收、全量、候选冻结与真机暂缓。[W23–W25 交付记录](WORKWEB_W23_W25_2026-12-07.md) · [总计划](WORKWEB_MASTER_PLAN.md) · [复制开发提示词](WORKWEB_HANDOFF_PROMPT.md#复制到新会话)

2026-12-08 WorkWeb 完整并入 v2 主线：UNIFY/UI-V3 统一皮肤与组件规范（components.css 皮肤层、令牌结构层收敛、七页面 CSS 只留布局与状态语义、扁平红线）、13 个页面模块、MCP 来源回合（Monika 桌面伴侣）与 v2 DEV-01..09 工程交付／凭据／评审修复合并（merge `50714bb5`，冲突 40 处按 v2 后端＋unify UI／特性取舍，engine／http／repository／ports 同时保留 task_key＋mcp_source＋task_binding 与 handoff＋companion 双通知）。完整快照 `8c35eac6` 收拢主仓 232 项 WorkWeb 工作。专项 250 项全绿（DEV 回归 51＋UNIFY 守卫/OWA 工程 35＋OWA http 72＋WorkWeb UI 92），全量按所有者豁免，留发布冻结集成收尾。[UNIFY 记录](WORKWEB_UNIFY_2026-12-08.md) · [集成证据](evidence/workweb-integration-2026-12-08.json)

2026-12-08 全项目收尾与分支收拢：核实全部本地／远端分支与遗漏内容，将 owa-validation 扩展评测工具链（配对基准重写＋语言对照／本地模型适配＋离线回归 15 项）与 tool-output-budget 大型工具输出预算内预览＋浏览器长页偏移续读（适配 v2 现行设计，保留 `_page_evidence` 证据指纹）整合入 v2；agent-foundations／model-quota-notice 内容已在 v2，WorkWeb W19–W25 经 `fc576b28` squash 并入，DEV-01..09 与各任务分支均为 v2 祖先。合并 tip `493466fb`，专项累计 466 项全绿、官方 pyright 闸门 0、ruff 通过，全量按所有者豁免。远端只保留 `v1`／`v2`／`master`（其余分支内容均已并入 v2 后删除），其他任务分支保留本地但退役不再使用。[收尾证据](evidence/project-closeout-2026-12-08.json)

WorkWeb 的 2026-12-07 开发收尾 W19–W21 已交付：MCP 授权链接只随当前服务器显示并在切换时撤下，`protocol.oauth_callback` 已接回 MCP 面板；主会话 Run 快照的「本轮工具」显示实际工具，files_read／files_write／files_search／browser_*／visual_subagent 可从工具名打开既有会话预填表单；默认入口日常路径复验未发现新阻断。目录 v36 共 173 项，按去向为原生 160、会话预填 6、只读 3、离线 3、待合同 1（运行前动态枚举）。受影响专项与直接调用方 63 项通过，五条日常路径 11 项通过，48 张四视口三主题截图仅留本机。W19–W21 已冻结候选 `3d47cae2` 并从独立检出完成同源全量与候选检查：9213 项收集、9185 通过、0 失败、28 项 Windows 平台跳过（4344.19 秒）；闸门 7/8 通过，唯一 blocker 为零跳过要求与 Windows 平台跳过冲突；包、Docker 上下文 wheel、Windows 全新安装与保留数据卸载、前候选 v2_0067→v2_0068 隔离升级和包内 WorkWeb 业务 14 项通过。下一步按 RC、WIN、MAC、LINUX、SOAK 补外部平台、真实账号设备与 24 小时。[W19–W21 记录](WORKWEB_W19_W20_W21_2026-12-07.md) · [开发收尾计划](WORKWEB_DEVELOPMENT_PLAN_2026-12-07.md) · [复制接手提示词](WORKWEB_HANDOFF_PROMPT.md)

2026-12-05 已在共享工作树切换 V2 默认浏览器入口。正常 `/` 转到 `/workweb/`，`/v2/` 保留旧页，历史页链接继续可用。W11.4–W11.5 已接入媒体面板。[入口与媒体验证](WORKWEB_CLOSEOUT_2026-12-05.md)之后，[W12 计划与投递](WORKWEB_W12_2026-12-05.md)已完成，[W13 QQ 与 B 站](WORKWEB_W13_2026-12-05.md)也已闭环，[W14 设备](WORKWEB_W14_2026-12-05.md)和[W15 终端](WORKWEB_W15_2026-12-05.md)已交付，[W16 运维](WORKWEB_W16_2026-12-05.md)已交付。[W17 开发差集](WORKWEB_W17_2026-12-05.md)已补齐，进入同源候选验收。

2026-12-07 的 WorkWeb 断点是候选 `d6bf8d44`。四项全量失败已复核：失败入队反馈与人物重命名冲突提示是真实界面竞态并已修复（各补确定性并发回归）；两条交付失败是四 worker 并发下交付管线时延逼近原超时，界面显示顺序无缺陷。调度写放大实验留档后回退。同源全量 9211 项为 9181 通过、2 失败（两条与本批无关的负载偶发）、28 跳过；Windows 平台跳过使候选闸门无法满足零跳过，其余闸门回执齐全。剩余为干净 Windows 服务、原生 Mac/Linux、真实账号设备与 24 小时。[W18 本批记录](WORKWEB_W18_2026-12-07.md) · [复制接手提示词](WORKWEB_HANDOFF_PROMPT.md)

拿到功能需求后，在仓库根用一句任务或一个功能名定位生产入口、组装点、改动影响和专项命令。例如：

```powershell
uv run --no-sync python scripts/project_index.py --feature 修改插件授权
uv run --no-sync python scripts/project_index.py --feature 修改技能回滚
uv run --no-sync python scripts/project_index.py --feature 排查安卓截图
```

也可浏览[功能开发地图](index/FEATURES.md)或[技能、插件和 MCP 开发手册](reference/EXTENDING.md)。接手 V1 独立 QQ 命令查 `omni-qq`，接手 V2 工作台 QQ 通道查 `qq`。在对应功能的专项运行通过后，把本次验证范围登记到任务行。

接手内核从「运行内核」「学习」「上下文」三个功能的入口查起。当前开发优先代码逻辑和提供者组装，使用已有环境和离线替身。KERNEL-EVAL 保留已采集的模型结果，另行安排真实评测。恢复、核验和评测规则见 [V2 内核合同](reference/KERNEL.md)。

接手 OmniWeave 时读当前提示词，再查询 `--feature OWA` 定位生产路径与回归。日常每批跑通受影响的真实入口和直接调用方，核对结果，再记录源码 SHA、验证范围和剩余工作。候选全量、真机和 24 小时采样在正式发布准备时集中安排。[Mac mini 接续提示词](OMNIWEAVE-HANDOFF-PROMPT.md) · [功能闭环迭代进度](OMNIWEAVE-FUNCTION-LOOP-PROGRESS.md) · [OWA 收口开发手册](OMNIWEAVE-COMPLETION.md) · [Phase 7 批次记录](OMNIWEAVE-RELEASE-PROGRESS.md) · [技术规格 V1.0](architecture/OMNIWEAVE-ARCHITECTURE-SPEC-V1.0.md) · [现行实现和验证](reference/OMNIWEAVE.md)

接手 UI V3 WorkWeb，从 UI-V3 任务行取下一张小卡。W06.3 已在当前工作区完成动作核查与证据历史的原生闭环，见[本批交付](WORKWEB_W063_2026-12-02.md)及[源码证据](evidence/workweb-w063-2026-12-02.json)。标题栏「动作核查」页提供待核查列表分页、详情快照、结论＋必填依据确认提交与历史分页；409保留草稿，未知结果显式核对后重放相同请求，原始unknown与核查结论分开显示，两个Agent／动作草稿与挂起请求隔离，迟到回执不污染，证据清除后旧结论不作当前状态。浏览器专项7项通过/42.52秒，守卫35项通过/2.42秒，调用方20项通过/73.34秒；Chromium四视口三主题24张视图通过，截图仅本机。W06.4已在当前工作区完成受管作业公开详情与幂等取消：Ticket历史任务卡的作业详情（阶段/回执/目标已换代/待核查不重放）与取消入口，见[本批交付](WORKWEB_W064_2026-12-02.md)及[源码证据](evidence/workweb-w064-2026-12-02.json)。浏览器专项3项通过/44.52秒，守卫35项/2.53秒，调用方35项/354.65秒（1次环境性抖动单独复跑过）；Chromium四视口三主题12张视图通过，截图仅本机。W06.5已在当前工作区完成授权真实最终delivery的阶段记账：Ticket历史公开详情的交付阶段区块把受理、Worker发布与最终交付三行分别以服务端回执显示，部分交付与未登记如实警告，见[本批交付](WORKWEB_W065_2026-12-02.md)及[源码证据](evidence/workweb-w065-2026-12-02.json)；专项3项通过，守卫49项/18.46秒，调用方19项通过（含环境性抖动单独复跑），Chromium四视口三主题12张视图通过，截图仅本机。W07.1已在当前工作区完成资料列表与修订历史的游标分页、索引状态如实呈现，见[本批交付](WORKWEB_W071_2026-12-02.md)及[源码证据](evidence/workweb-w071-2026-12-02.json)；专项3项通过/23.61秒，守卫49项/18.51秒，调用方3项通过，Chromium四视口三主题12张视图通过，截图仅本机。W07.2已在当前工作区完成语义索引/降级/维护的原生接入，见[本批交付](WORKWEB_W072_2026-12-02.md)及[源码证据](evidence/workweb-w072-2026-12-02.json)；专项3项通过/18.81秒，守卫49项/16.89秒，调用方3项+回归3项通过，Chromium四视口三主题12张视图通过，截图仅本机。W07.3已在当前工作区完成记忆来源与修订的原生接入：长期记忆每行「来源与修订」对话框按服务端修订号升序游标分页回读修订与五类来源（含依据摘录），忘记后正文与来源如实清除，硬删除404提示并清空旧内容，切换对象整体重建，见[本批交付](WORKWEB_W073_2026-12-02.md)及[源码证据](evidence/workweb-w073-2026-12-02.json)；专项3项通过/20.54秒，守卫49项/16.19秒，调用方35项通过，主回归65项通过（2项环境性readonly抖动单独复跑均过），Chromium四视口三主题12张视图与键盘验收通过，截图仅本机。W07.4已在当前工作区完成记忆衰减与整理批次的原生接入：长期记忆区块新增「整理重复事实」（提案受理后异步准备候选，批次sequence游标分页，候选保留/重复成对在原生确认框决定应用/拒绝/撤销，批次取消绑定快照修订，外部先决定后409框内提示）与「记忆衰减」（状态如实回读，当日重复执行409后显式强制重跑），见[本批交付](WORKWEB_W074_2026-12-02.md)及[源码证据](evidence/workweb-w074-2026-12-02.json)；专项3项通过/21.53秒（1次环境性readonly抖动单独复跑过），守卫49项/17.32秒，调用方41项/79.85秒，主回归65项通过（2项环境性readonly抖动单独复跑均过），Chromium四视口三主题24张区块视图与键盘验收通过，截图仅本机。W08.1已在当前工作区完成人物、档案名称与账号关联的原生接入（人物id游标分页、新建对话框、重命名409留草稿并以最新修订再提交、账号绑定幂等/他人占用409/解除关联确认框绑定快照修订），专项3项/27.14秒、守卫49项、调用方83项（1项环境性readonly抖动单独复跑两次过）、Chromium四视口三主题12张区块截图，见[本批交付](WORKWEB_W081_2026-12-02.md)及[源码证据](evidence/workweb-w081-2026-12-02.json)。W08.2已在当前工作区完成人物常驻文档与擦除的原生接入（双草稿409保留并以最新修订再提交、清空即清除、对象导入422如实提示、修订历史复用来源与修订对话框、擦除确认框绑定快照修订且所有者禁用、410 回读提示），专项3项/20.51秒、守卫49项、主回归64+1项（1项环境性readonly抖动单独复跑过）+调用方13项、Chromium四视口三主题13张截图，见[本批交付](WORKWEB_W082_2026-12-02.md)及[源码证据](evidence/workweb-w082-2026-12-02.json)。W08.3已在当前工作区完成人格成长派生视图与显式重建的原生接入（就绪回读、409 过期清空旧正文不残留、显式重建回读一致；新区块 growth-* 前缀避开设置页 id，误伤引用已修复），专项1项/9.35秒、守卫49项、主回归63+2项（2项抖动复跑过）+批次83项、Chromium四视口三主题13张截图，见[本批交付](WORKWEB_W083_2026-12-02.md)及[源码证据](evidence/workweb-w083-2026-12-02.json)。W08.4已在当前工作区完成反思信笺闭环的原生接入（两列+详情八栏与来源锚点、批准/拒绝/撤回确认框快照修订与指纹、编辑对话框409留草稿并以最新修订再提交、撤回后派生视图不残留），专项3项/20.53秒、守卫49项、批次88项（1项抖动复跑过）、Chromium四视口三主题14张截图，见[本批交付](WORKWEB_W084_2026-12-02.md)及[源码证据](evidence/workweb-w084-2026-12-02.json)。W08.5已在当前工作区完成记忆评审批次闭环的原生接入（提交幂等/422/404/503 如实提示、候选采纳/拒绝/撤销绑定修订+指纹+纪元且结果未知先显式核对、取消确认框快照修订），专项3项通过、守卫49项、批次91项（88过+3项抖动复跑过）、Chromium四视口三主题13张截图，见[本批交付](WORKWEB_W085_2026-12-02.md)及[源码证据](evidence/workweb-w085-2026-12-02.json)。W09.1已在当前工作区完成文本技能新建与保存为修订的原生接入（技能id游标分页、新建frontmatter模板草稿、保存为停用新修订、409保留草稿并自动重读详情快照以最新修订再提交、422如实提示、脏草稿切换确认框），专项3项/26.58秒、守卫54项/65.53秒（legacy阈值68→66）、调用方批次见证据与台账、Chromium四视口三主题13张截图，见[本批交付](WORKWEB_W091_2026-12-02.md)及[源码证据](evidence/workweb-w091-2026-12-02.json)。W09.2已在当前工作区完成技能导入／导出、审阅启停、回滚与修订历史的原生接入（状态决定快照三件套 409 重读、回滚复制为新停用修订并重读同步正文、导入客户端拦截与 422/409 如实提示、导出 ZIP 下载、修订历史修订号游标分页），专项6项/64.26秒、守卫54项/67.29秒（legacy 样例换 extensions.register）、调用方批次见证据与台账、Chromium 四视口三主题13张截图，见[本批交付](WORKWEB_W092_2026-12-02.md)及[源码证据](evidence/workweb-w092-2026-12-02.json)。W09.3已在当前工作区完成可信插件来源与本地市场登记的原生接入（市场扫描候选卡片、来源登记确认框与幂等 key、插件分页与详情回读、409/422/503 按真实合同提示），专项3项/18.58秒、专项加守卫合跑60项/131.75秒（legacy 样例换 extensions.authorize）、调用方批次见证据与台账、Chromium 四视口三主题13张截图，见[本批交付](WORKWEB_W093_2026-12-03.md)及[源码证据](evidence/workweb-w093-2026-12-03.json)。W09.4已在当前工作区完成插件逐工具授权与停用的原生接入（快照四件套授权、409 重读再提交、幂等停用撤销授权），专项5项/30.64秒、专项加守卫合跑65项64过+1项抖动复跑过、守卫54项（legacy 样例换 extensions.actions）、调用方批次见证据与台账、Chromium 四视口三主题13张截图，见[本批交付](WORKWEB_W094_2026-12-03.md)及[源码证据](evidence/workweb-w094-2026-12-03.json)。W09.5已在当前工作区完成插件动作与产物记录的原生接入（调用记录 id 游标分页、状态/效果标签、产物元数据、空态与失败显式提示），**W09 全卡（W09.1–W09.5）收束**。专项6项/38.88秒、守卫54项（legacy 样例换 mcp.configure）、调用方批次见证据与台账、Chromium 四视口三主题12张截图，见[本批交付](WORKWEB_W095_2026-12-03.md)及[源码证据](evidence/workweb-w095-2026-12-03.json)。W10.1已在当前工作区完成 MCP 配置创建引导与显式连接的原生接入（MCP 服务器区块：下拉/详情/连接/断开/重置，失败回执如实显示，409 重读再连接），专项2项/17.64秒（stdio fixture）、守卫54项（legacy 样例换 mcp.catalog）、调用方批次见证据与台账、Chromium 四视口三主题13张截图，见[本批交付](WORKWEB_W101_2026-12-03.md)及[源码证据](evidence/workweb-w101-2026-12-03.json)。W10.2已在当前工作区完成工具目录分页与逐工具授权的原生接入（目录卡片/授权徽标/审查依据必填/409 重读），专项5项/34.70秒、守卫54项（legacy 样例换 mcp.calls）、调用方批次见证据与台账、Chromium 四视口三主题12张截图，见[本批交付](WORKWEB_W102_2026-12-03.md)及[源码证据](evidence/workweb-w102-2026-12-03.json)。W10.3已在当前工作区完成调用记录与健康的原生接入（调用记录 id 游标分页+终态徽标/写操作/截断/错误码/run、action 短标识、健康快照、未连接短路引导、断开后历史保留、切换清理重读），专项7项/48.61秒、守卫49项（legacy 样例换 mcp.oauth）、调用方批次3文件84项（81过+3项抖动复跑过）、Chromium 四视口三主题12张截图，见[本批交付](WORKWEB_W103_2026-12-03.md)及[源码证据](evidence/workweb-w103-2026-12-03.json)。W10.4已在当前工作区完成 OAuth 授权回环的原生接入（streamable_http+oauth 才可发起、授权链接/有效期/回环提示、422/502/503 如实提示、state 单次重放 409、本机假提供方全链验证），专项8项两连跑/57.76秒与54.37秒（并修复 drift 测试断言竞态）、守卫49项（legacy 样例换 media.jobs）、调用方批次3文件84项（81过+3项抖动复跑过）、Chromium 四视口三主题12张截图，见[本批交付](WORKWEB_W104_2026-12-03.md)及[源码证据](evidence/workweb-w104-2026-12-03.json)。W11.1已在当前工作区完成通用对象列表/详情/固定/下载的原生接入（「对象」区块：id 游标分页/引用计数详情/固定快照修订 409 重读重放/下载内容比对），专项2项两连跑/16.62秒与18.09秒、守卫49项、调用方批次5文件90项（87过+3项抖动复跑过）、Chromium 四视口三主题12张截图，见[本批交付](WORKWEB_W111_2026-12-03.md)及[源码证据](evidence/workweb-w111-2026-12-03.json)。W11.2已在当前工作区完成文件工作区／受管浏览器的带参数会话入口（compose 目录表单：参数校验/模板替换预填主会话草稿/不自动发送/旧草稿存回；五条 missing_contract 特性 pending→compose，顶层公布 kind），专项1项/6.86秒、守卫50项（pending 样例换 chat.history_paging）、调用方批次4文件86项（83过+3项抖动复跑过）、Chromium 四视口三主题13张截图，见[本批交付](WORKWEB_W112_2026-12-03.md)及[源码证据](evidence/workweb-w112-2026-12-03.json)。W11.3已在当前工作区完成视觉输入与来源收口（对象图片「校验并附加到消息」走 prepare 合同、非图片按钮隐藏、422 直探核对；vision.subagent 转 compose 会话入口；chat.images/vision.input 转 native 收正目录描述），专项4项/34.34秒、守卫50项+图片专项组合轮54项/102.25秒、调用方批次4文件72项（69过+3项抖动复跑过）、Chromium 四视口三主题13张截图，见[本批交付](WORKWEB_W113_2026-12-03.md)及[源码证据](evidence/workweb-w113-2026-12-03.json)。**W08全卡收束、W09全卡收束、W10全卡收束。**上述为各小卡当时的验证记录。当前入口与接续点见本节开头。集成前重查两库和各批源码归属，保留其他会话修改。[未完成项](WORKWEB_REMAINING_WORK.md) · [接续提示词](WORKWEB_HANDOFF_PROMPT.md)

添加产品工具时查询 `--feature 能力注册`。接入传输或后端时分别查询「模型提供者」「渠道提供者」「平台提供者」。挂载、授权和关闭规则见 [V2 能力插件与组装](reference/CAPABILITY_PLUGINS.md)。

迁移完整业务功能时，从 Android 或媒体的安装器和路由工厂读起。后台功能参考调度与 QQ 的启动和回滚，共享传输参考投递的排空与租约释放，跨平台资源参考桌面与终端。跨功能依赖参考动作核查对调度服务的读取，按回合工具参考可执行插件和 MCP 的授权与宿主静默回调。[功能迁移说明](reference/CAPABILITY_PLUGINS.md#业务功能登记与启动顺序)

需要依赖已装配服务或读取工具快照时，参考视觉、学习和维护的工作流安装。模块范围、推进顺序和收尾条件维护在 [V2 业务插件化迁移](PLUGIN_MIGRATION.md)。

新增离线运维或部署命令时，在 `composition/commands/` 内维护参数和执行入口，再接入 CLI 命令目录。按原有审批、锁和退出码核对调用方。安装、服务与发布的代码路径可查询 `--feature 发布`。[CLI 命令登记](reference/CAPABILITY_PLUGINS.md#cli-命令登记)

1. 每批代码调整记录改动、专项与调用方覆盖。发布冻结时由 Windows 集成会话核对 `origin/v2`、工作树和候选差异，打包并登记新的候选。
2. 可以并行安排干净 Windows、测试账号、安卓真机、兼容视觉模型、Mac mini 和 Linux 原生会话。每项结果都记具体设备、提交、产物和未覆盖范围。
3. 最终候选确定后统一执行离线全量与官方产物生命周期。当前轮次引用已签收的稳定性回执，后续独立发布轮次执行连续 24 小时标准。长跑记录归实际运行候选。[本轮签收](evidence/soak-owner-acceptance-2026-12-09.json)

## Windows 主机

负责 Windows 原生能力、Web、通用内核与跨平台集成。接手时先检查工作区并保留其他会话的修改，从最新 `origin/v2` 起短名分支。合入 Mac 或 Linux 批次前，核对远端分支 tip、实际差异与调用方专项。已有服务与测试实例分开运行。

## Mac mini

负责 macOS 原生 helper、TCC、用户域服务和交付实测。Linux 桌面与容器在独立 Linux 环境验证，记录架构和会话类型。开始前核对 arm64 环境、基线和工作树，交接时提供任务分支、SHA、原生结果及下一项所需资源。 开发顺序、真机门槛和 OWA Phase 5 接续见 [Mac mini 长程开发交接](MAC-MINI-HANDOFF.md)。

两端均以 `v2` 集成，任务分支直接用短名，例如 `macos-helper-tcc`。同一批共享数据库、协议、依赖锁或 CI 变更由一个会话负责。每批跑受影响模块与调用方专项，按 [开发规则](../../AGENTS.md) 和 [测试纪律](reference/TESTING.md) 协调全量。

## Gitee 与 GitHub 同步

Gitee（`origin`）是主仓，GitHub（`github`）是 Gitee 的单向镜像。Windows 和 Mac mini 从 Gitee 的 `origin/v2` 接续开发。任务分支、`v2` 集成、`master` 晋级和 `v1` 维护先在 Gitee 确定提交，随后把同名分支的同一 SHA 同步到 GitHub。评审与合入沿用 [Gitee PR 流程](../../CONTRIBUTING.md)。

开发克隆用 `origin` 读取 Gitee。缺少 `github` 远端时，用 `git remote add github https://github.com/chenfengyimei/OmniOperator.git` 登记镜像。若 `origin` 已配置两个推送地址，先使用 Gitee 仓库地址单独推送，以便先完成主仓操作。

Gitee 上的目标分支更新后，从 Gitee 取回该分支并同步至 GitHub。以 `v2` 为例。

```sh
git fetch origin refs/heads/v2:refs/remotes/origin/v2
git push github refs/remotes/origin/v2:refs/heads/v2
git ls-remote origin refs/heads/v2
git ls-remote github refs/heads/v2
```

回读两库同名分支并确认 SHA 一致。镜像拒绝快进时先核对两端的祖先关系与 GitHub 独有提交的归属，按实际情况处理镜像分歧。主线的开发与合入仍以 Gitee 为准。

## 文档怎么放

| 内容 | 维护位置 |
|---|---|
| 项目介绍 | `docs/README.md` |
| 开发计划、进度、未完成项 | 编辑 `docs/v/tasks.json`，运行 `uv run --no-sync python scripts/task_status.py` 更新 `docs/v/STATUS.md` |
| 跨设备分工、下一会话的接手步骤 | 更新本页；需要独立计划或交接时直接建在 `docs/v/` 下 |
| 工作台读取的手册、受测试约束的合同 | `docs/v/reference/` |
| 源码、路由与工具索引 | `docs/v/index/`，由 `uv run --no-sync python scripts/project_index.py` 生成 |
| 功能名、别名、关键路径与影响 | 编辑 [features.json](features.json)，用同一条命令再生；`--check` 检查路径、符号、页面覆盖和生成差异 |
| 新验收证据 | 需跨设备复核的脱敏摘要可建在 `docs/v/evidence/`；任务行关联对应提交和产物 |

旧版 V1、V2、历史计划和证据的本机原件在 `docs/temp/`，该目录由 Git 忽略。`docs/temp/归档索引.json` 记录原路径、归档位置和 SHA-256。其他机器可从整理前的 [固定版本文档树](https://gitee.com/chenfengloveyuri/OmniOperator/tree/3f6594ebd307dfd3d7f64be7b21c83a36b938fb5/docs) 查阅已提交的材料。本机整理前的未提交修订随本机归档保存。

收口批次进展：FIX-01..FIX-04 已交付（OWA 取消清理、Worker 补丁新文件、末次检查采信、队列私有过滤与交付率口径），专项 44 项通过；FIX-05..FIX-08 与冻结源码全量待继续。

收口批次（FIX-01..08）全部完成：OWA 取消清理、Worker 新文件补丁、末次检查采信、开发队列私有过滤与交付率、长检查受管作业、浏览器证据关联、Hooks 工作台入口、内核评测采集；冻结源码 41cc7c82 默认离线全量 9343 passed / 32 failed / 28 skipped（80:39），失败串行复跑 19 项通过，余 13 项与纯净基线一致（宿主环境），7 项既有崩溃子进程用例按环境排除。证据见 [收口最终验证](evidence/dev-continuation-final-2026-12-08.json)。
