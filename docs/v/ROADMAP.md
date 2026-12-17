# OmniOperator 长期优化与持续迭代总计划

> 版本 **v3.0**（2026-12-15 制定）· 替代 `OPTIMIZATION_ROADMAP_2026-12.md`（拆分见 [ITERATION_LOG_2026-12.md](ITERATION_LOG_2026-12.md)）· 下次月度例审 2027-01-15 · 季度重排 2027-03-08。
> 本页是范围、版本列车、任务优先级与验收的**唯一权威**；进度以 [tasks.json](tasks.json) 为准；批次节奏、DoD 与证据规则见 [ITERATION_GOVERNANCE.md](ITERATION_GOVERNANCE.md)；发布门见 [ACCEPTANCE.md](reference/ACCEPTANCE.md)；架构与合同见 [ARCHITECTURE.md](reference/ARCHITECTURE.md)、[KERNEL.md](reference/KERNEL.md)、[OMNIWEAVE.md](reference/OMNIWEAVE.md)、[DATA_MODEL.md](reference/DATA_MODEL.md)；当前交接见 [HANDOFF.md](HANDOFF.md)。
> 计划调整须在 §13 变更记录登记，并同步 tasks.json 与受影响导航文档；不在本页之外另立并行的长期计划。

## 0. 一页摘要

- **现在**：**1.1.0 已于 2026-12-18 按现有条件发布**（annotated tag `v1.1.0` → 候选 `8c7ec4d8`，wheel `0345209…`/sdist `21b8486…`/依赖包 99 wheels `483c079…`）；云端整轮 CI run `50106060144`（`f18cb944`）全绿；24h 新 campaign 结束（1439 样本 / 86,394.5 s / 0 失败，距 24h 差 5.5 s），按 owner waiver 记录为 `owner_waived`（report 仍 `duration_below_24h`，不标 passed），采样与服务进程已清理；桌面 capture/assess 因本机无交互桌面 env-blocked，现有分段回执 9,589 passed/3 并行 UI flaky（串行全过）/28 skipped、native 11/12；发布证明见 `evidence/release-1.1.0-2026-12-18.json`，后续 1.2.0 工作在 `opt-b001` HEAD 前进（不属于 1.1.0）。
- **下一站 1.2.0**：架构第一波（schema 分包、ports 分包、engine 阶段 1–2、仓储门面）+ 数据治理 + 渠道 SDK 与首个适配（建议飞书）+ 扩展 SDK v0.1 + 确定性内核/检索评测 + 可访问性/视觉回归 + 发布自动化；strict 覆盖改为 **V2-only ≥95%**；>2,000 行文件清零。
- **1.3.0**：V2 strict 100%；engine/仓储收尾；V1 冻结与迁移指南；扩展 SDK v1；第二渠道；真实评测/平台/签名（条件可用时）；套件 ≤45 分钟。
- **2.0.0（决策门）**：V1 移除、API/SDK/schema 契约稳定与弃用政策、迁移指南与完整发布门；未经所有者批准不执行移除。
- **六条长期优先级**：① 1.1.0 发布门如实收口；② 证据与候选绑定、生成物基线不漂移；③ 大文件与 strict 按 V2 范围稳步收口，不把资源投给待退场的 V1；④ 渠道/扩展/数据治理做可复用的合同而非一次性适配；⑤ 质量门与测试速度/稳定性同步提升，不靠放宽断言换绿灯；⑥ 外部条件缺失时按 fallback 推进独立批次并如实登记 `env-blocked`。
- **已决定（2026-12-15）**：D-01..D-11 已按建议默认值记录（D-01 保持候选 `8c7ec4d8`，候选后改动进 1.2.0；D-02 strict V2-only；D-04 API 契约版本独立；D-05 V1 1.2 冻结/1.3 指南/2.0 移除需批准；D-06 英文文档优先；D-07 飞书先行；D-08 1.2 评估备份加密；D-09 24h/书面豁免；D-10 外部资源仍 env-blocked；D-11 云端 CI 仅手动）；1.1.0 于 2026-12-18 按现有条件发布（见 §11）。

## 1. 目标、不变式与边界

**总目标**：在不改变“本地优先、单一所有者、中文优先、无构建 UI、单一 `omni.db`、V2 不导入 V1、Gitee 主仓 + GitHub 同 SHA 镜像”的前提下，把 OmniOperator 从“1.1.0 候选可验证”推进到“发布可复现、证据可复算、架构可维护、能力可扩展、外部验收按条件闭环”的长期项目。

**工程不变式（任何批次不得破坏）**
1. 单一 `omni.db` 是业务真值；不新增状态库；派生数据可失效、可重建。
2. V2 不导入 V1 运行时（`test_v2_architecture.py` 守卫）；V1 在 2.0 前只修缺陷/安全。
3. 写动作绑定观察、逐次许可与动作账本；unknown 永不自动重放；取消/失败不提前释放资源归属。
4. 所有公开面继承所有者鉴权、来源/目标版本与逐次复核；外部内容是不可信数据，不授予权限。
5. 证据绑定候选源码、产物、依赖、测试与平台；`agent/src`、测试、验证器、脚本、依赖、collector 任一变化按失效矩阵重取；文档/证据不写“待真实验收”为“已通过”。
6. 默认套件离线；不静默跳过、不缩短业务超时、不放宽断言；不为绿灯改测试。
7. 云端全量 CI 仅在需要时手动触发（owner 2026-12-14 决定）；推送/PR 只跑快车道。
8. 不引入 UI 构建器/新前端框架；WorkWeb 为唯一工作台，`web/ui/tokens.css` 为唯一共享令牌源，三主题/四视口/断点 900/760/520/字号下限 10px 保持。
9. 文档权威分层：本页（计划）→ reference 合同 → tasks/STATUS/evidence；生成物由脚本再生，不手改基线数字。

**非目标**：多租户/SaaS、公开注册、营销站、移动原生 App、更换数据库/UI 技术栈、为对齐 Hermes 盲目扩张渠道/工具、把环境阻断项写成通过、在未授权时创建 tag/发布/推送新分支策略。

## 2. 基线快照（2026-12-15）

### 2.1 发布、候选与分支
| 项 | 值 / 来源 |
|---|---|
| 已发布 | **1.0.0**：tag `v1.0.0` → `c94c9d2b`；wheel `e669bd79…`/2,927,209 B；原始工件本机不在，升级演练以 tag 重建 wheel `b14bcf2a…`/2,941,069 B、bundle `71f8e4b2…`（`evidence/upgrade-1.0.0-to-1.1.0-2026-12-14.json`） |
| 当前版本 | `omni.__version__ = 1.1.0`；README：1.0.0 已发布、1.1.0 候选未发布；CHANGELOG 有 `[1.1.0]` 候选段；`releases.json` 仍仅 1.0.0 |
| 1.1.0 候选 | **`8c7ec4d8`**，tree `b82a9e19…`，源码指纹 `b819af24…`/2040 文件；wheel `0345209…`/2,929,329 B；sdist `21b8486…`/4,231,194 B；依赖包 manifest `483c079…`/99 wheels/156,735,955 B；回执 `evidence/candidate-1.1.0-2026-12-14.json` |
| 包与安装 | `check_package` 51 资源/直接 wheel/隔离导入通过；`check_v2_installation` verified=true（uv-managed 基础解释器）；1.0.0→1.1.0 switch/显式 migrate v2_0074→v2_0075/doctor/回滚拒绝（需备份）/uninstall data_kept 通过；**2026-12-15 预检**（`evidence/candidate-1.1.0-preflight-2026-12-15.json`）：wheel（4 份匹配）/sdist（2 份）/99 wheels 依赖包/源码快照/安装/升级哈希一致；当前 blocker：desktop、segmented（3+1 失败）、24h（进行中） |
| 本地重放 | remaining `-n 4`：9,620 项 / 9,589 passed / 3 UI 负载 flaky（串行 `-n 0` 3 passed/57.98s）/28 skipped；native：12 项 / 11 passed / 1 failed（`test_fixed_windows_uia_worker_reads_only_owned_fixture_and_redacts_password[capture]`）；分段时间 3,846.7 s / 34.1 s |
| 已知 flaky 节点 | `test_owa_delivery_appears_in_main_session_and_downloads_scoped_artifact[omniweave]`、`test_owa_composer_targets_the_chosen_ticket_and_preserves_a_conflicting_draft[omniweave]`、`test_workweb_queue.py::test_queue_keeps_order_blocks_on_head_failure_and_settles_dedup` |
| 分支/HEAD | `opt-b001`，自 `c94c9d2b` 计 **45 提交**，HEAD `b06d384a`，Gitee/GitHub 同 SHA；候选后 8 提交，源码差异 = `adapters/tracing.py`、`composition/instance.py`、`domain/routing.py` + `scripts/`、`tests/` |
| 24h 采样 | **旧 campaign**：2026-12-14 19:04:33 启动，899 样本 / 53,959.7 s（14.99h）/ 0 失败，采样器 10:03 中断存在间隙，不计通过。**新 campaign**：2026-12-15 11:14:55 启动，`D:/xm/omni-soak/evidence-24h-2`，60s/样本；结束时 **1439 样本 / 86,394.49 s（23.998h）/ 0 失败**，距 24h 差 5.5 s，`report` 仍为 `observational_soak_passed=false`（blocker `duration_below_24h`，**不标 passed**）；**所有者 2026-12-15 16:29 书面豁免**“24 小时窗口我手动同意，运行超过 1 小时即可按正常处理”；`soak_archive --owner-waiver` 记录 `status=owner_waived`、`stability_gate_satisfied=true`，初版回执 `evidence/v2-soak-owner-waiver-2026-12-15.json`（318 样本/19,049s 时点），最终回执 `evidence/v2-soak-final-2026-12-16.json`（1439 样本/86,394s/0 失败）。采样器已结束，候选服务 PID 13520 已停止；后续重开/续采按 ACCEPTANCE 规则 |

### 2.2 规模、数据与接口
| 项 | 值 / 来源 |
|---|---|
| 源码 | 881 py / 185,985 行；V2 四层 622 文件（adapters 391/87,247、application 86/22,373、composition 52/4,969、domain 93/20,818）；V1 256 文件/49,682 行（tools 88、channels 44、system 41、memory 40、core 16、plugins 12、llm 7、safety 7、bootstrap 1）；root 3 文件/896 行 |
| 数据 | 193 表 / 263 索引 / 354 触发器 / 4,628,480 B / init 6,125 ms（2026-12-15 复测）；**75 迁移**，头 **v2_0075**；metadata 182 表；数据地图 182/182 分类（`index/data-map.json`）；`docs/v/index/db-baseline.json` |
| API / 工具 | 524 路由；OpenAPI **250 paths / 308 ops**（`info.version=2.0.0-alpha`）；**94 声明工具**；65 模块；148 请求模型；6 入口；`project.json`/`test_v2_openapi_contract.py` |
| WorkWeb | 174 功能条目（`WorkWeb/ui/feature-directory.json`）；44 源文件；三主题（light/dark/celadon）；四视口（1440/1024/760/390）；断点 900/760/520；无构建 |
| 文档 | `docs/v` 357 文件、179 证据（`doc-metrics.json` 为准） |
| 台账 | 65 requirements：implemented_scoped_passed 30、development_in_progress 11、planned 10、accepted 5、waiting_for_external_acceptance 5、code_audit_in_progress 2、deferred_by_scope 2；192 项验收台账 pass 154 / env-blocked 30 / NA 8 |

### 2.3 质量、性能、安全、运维基线
| 类别 | 基线 |
|---|---|
| 测试分层 | 692 测试文件 / 5,615 函数；fast 37 / unit 383 / contract 36 / integration 139 / browser 90 / native 2 / e2e 0；候选全量约 9,632 项 |
| 全量时长 | remaining 4 worker 3,846.7 s（约 64 min）+ native 34 s；含覆盖率全量 4,986.5 s（83 min） |
| 覆盖率 | 全量 overall **85.63%**（78,514/91,685 行，779 文件）、core **90.42%**（21,643/23,936 行，180 文件）；干净树复核 85.63/90.43；范围化 7 文件子集 18.92%；9,617 项/7 失败已归因/28 跳过（`coverage-full-baseline.json`、`evidence/coverage-full-2026-12-14.json`） |
| 套件画像 | 逐项累计 19,567 s；v2/ui 7,347 s（37.5%）；最慢单测 88.6 s；summary/erasure 8 组合各 70–76 s（`suite-speed.json`） |
| 类型 | strict **553 文件**（全部在 V2 四层）；V2 覆盖 **553/622 = 88.91%**；全源 553/881 = 62.77%；基线 `type-coverage.json` 已含 `v2` 指标（11.1 已落地：V2 strict 数量/百分比与全源 strict 回退均受 `--check` 约束；ports/schema/UoW 分包后 strict 清单由 522/591 → 527/596 → 543/612 → 553/622） |
| 代码健康 | 12 文件 >1,000 行；1 文件 >2,000 行（`engine.py` 2,385）；11 个 >300 行函数冻结例外；0 TODO；`code-health.json` |
| 性能 | ready 2,156 ms；health p95 16 ms；首字节 p95 31 ms；RSS 148.6 MB；句柄 461；停止 234 ms；mixed 200 请求 0 错误 2,922 ms（`perf-baseline.json`） |
| 前端/资源 | load 344 ms（DCL 341 ms）、DOM 2,358、heap 2.1 MB、0 pageerror；8 轮启停 RSS -11.9 MB/句柄 +8/线程 0/端口全释放/停止最慢 312 ms（`frontend-baseline.json`、`resource-baseline.json`） |
| 可观测/UI | 12 组合 UI 审计 0 问题（溢出/可访问名称/alt/空态/表单标签/role 控件键盘可达/重复 id/pageerror）；span 1 个 `agent.turn` 无泄漏；metrics 8 样本单调/request +14；DR 全链路约 15–16 s（`ui-audit-baseline.json`、`spans-baseline.json`、`metrics-trend-baseline.json`、`dr-baseline.json`） |
| 供应链/安全 | SBOM 132 组件、120 installed/0 mismatch/12 lock-only；secret scan 1,023 文件/8 规则/0；依赖审计 109 依赖 **0 漏洞**（litellm 1.113.4、filelock 4.5.3、OTel 1.45.2）；`supply-chain.json`、`secret-scan.json`、`evidence/dependency-audit-2026-12-14.json` |
| 快车道 | `ci_fast.py` 25 步（release-consistency、task-status、doc-metrics、link-check、skill-lint、extension-lint、code-health、secret-scan、coverage-baseline、suite-speed、resource-baseline、type-coverage、migration-lint、schema-report、data-map、dr-baseline、spans-baseline、metrics-trend、project-index、baseline-audit、architecture-audit、ruff-check、ruff-format、pyright-strict、fast-tests）**177 项/约 95–105 s**；推送/PR 到 v2/master 自动运行 |
| 外部 | 30 项 env-blocked；缺交互桌面证据、官方 1.0.0 原工件、真实模型/预算、QQ/B站账号、安卓/桌面设备、干净 Windows VM、真实 Linux logind/portal 桌面、容器引擎、签名证书 |

### 2.4 关键矛盾与漂移（本计划必须处理）
1. **候选 ≠ HEAD**：`8c7ec4d8` 之后有 3 个源码提交；24h/安装/重放证据绑定候选；1.1.0 是否保持候选（建议）或重冻结（D-01）。
2. **24h 采样中断后重开**：旧 campaign 899 样本不计通过；新 campaign 在跑；不预写通过。
3. **生成物与基线漂移（已部分收敛）**：`11.1` 已完成 type_coverage 的 V2-only 指标/回退约束与基线刷新（当前 553/881）；`doc_metrics` 改为从 `project_index.build_index()` 计算；`19.2` 已新增 `scripts/link_check.py`（0 断链）与 `scripts/baseline_audit.py`（project.json 与源构建不一致即失败；6 个度量基线已复测）；`12.2` 已新增 `scripts/migration_lint.py` + `index/migration-baseline.json`（75 迁移/v2_0075 冻结、单头/命名/破坏性标记）；`12.1` 已新增 `scripts/schema_report.py` + `index/schema-report.json`（193 表/263 索引/354 触发器/v2_0075 与 DATA_MODEL 头部一致）；`11.8` 已新增 `scripts/architecture_audit.py` + `index/architecture-baseline.json`（622 模块/2,561 内部边，10 个已知静态环；2026-12-15 起忽略 `TYPE_CHECKING` 仅静态边，环由 21 降至 10；新增环即失败）；`11.2` 已把 schema 拆为 16 模块+patches 并在 `index/schema-report.json` 与迁移/反射守卫下保持 193 表/263 索引/354 触发器/v2_0075；`12.5` 已新增 `scripts/data_map.py` + `index/data-map.json`（182/182 表分类，新表未分类即失败）与 `reference/DATA_PRIVACY_MAP.md`；`12.3` 已新增 `scripts/privacy_drill.py` 与 `evidence/privacy-drill-2026-12-15.json`（80 项/0 失败/147.14s）。以上均入快车道或按演练命令执行。原 6 个旧提交度量基线（db/frontend/observability/schema-report/spans/ui-audit）已于 2026-12-15 在 HEAD `1fd432aa` 复测刷新（刷新时 `baseline_audit` fresh=6/stale=0；后续提交会使度量基线显示为上一提交，属正常，按需复测）；本文档批次的 `ui_audit` 扩展后已重新测量；文档收敛见 19.1。
4. **文档口径漂移**：`DATA_MODEL.md` 头“125 表/v2_0035”；`TESTING.md` “覆盖率待交付”；`TYPE_CHECKING.md` 未分 V2/V1；`RELEASE_1.1_GATE_GAPS.md` 24h 27 样本/快车道 118 项；旧路线图 §7.1 检查项与已交付事实矛盾。本批修正直接影响判断的条目，其余入 OPT-19.1。
5. **strict 目标与 V1 退场冲突**：全源 849 需类型化 256 个 V1 文件/49,682 行，而这些文件计划在 2.0 移除；建议改 V2-only 100%（D-02）。
6. **API 版本分离未成政策**：`info.version=2.0.0-alpha` 与包版本 1.1.0 未定义关系（D-04）。

## 3. 架构、内核与协议评估

| 域 | 现状（责任与关键合同） | 已知债 / 风险 | 对应程序 |
|---|---|---|---|
| 分层 | domain（纯规则）→ application（用例/端口）→ adapters（持久化/HTTP/模型/平台/worker）→ composition（唯一组装/关闭）；V1 独立旧包 | schema 已拆 16 模块+patches（最大 patches 745 行）、ports 已拆 6 文件包 + UnitOfWork 10 个领域协议 mixin（572 方法不变）、`engine.py` 2,385、`repository.py` 1,696 行；V2 strict 未覆盖 69 文件；导入/循环/大函数需守卫 | OPT-11 |
| 数据模型 | 单库 193 表/263 索引/354 触发器/75 迁移；objects/来源/修订/墓碑/保留/擦除/审计/凭据/OWA 等均有 SQL 约束；V1 两库不导入 V2 | 历史文档表数过期；缺自动 schema 报告/迁移 lint；保留/擦除/摘要链路需端到端核对；备份含私人记忆、加密未决 | OPT-12 |
| 内核执行 | Run 生命周期（准入/队列/租约/fence/审批/动作/预算/上下文/压缩/恢复/检查点/完成核验/后台学习）；manual/auto/full 审批档位（`v2_0075`）；unknown 不重放；`safe_resume` | engine 过大；审批×风险×无人值守矩阵需系统化负向；上下文/缓存/压缩质量需评测；KERNEL-EVAL 288 缺 99 份真实模型采集 | OPT-15、OPT-11 |
| 上下文/记忆/检索 | 提示词唯一 system、前缀稳定、快照冻结、群聊隔离、来源锚定、遗忘传播；FTS+可选 embedding | 混合检索未用真实模型验证（FTS 基线 0.7778）；记忆质量/衰减/整理回归需固定评测集；长历史压缩质量未量化 | OPT-15、OPT-12 |
| OWA | 七阶段：Ticket/Mandate/邮箱/产物/目标修订/工程分工/长作业/身体/触发/交付；同一账本与租约；Phase 4–7 已交付 | 缺并发/成本/租约竞争基准与预算上限可量化目标；真实模型场景 E2E 未闭环（外部） | OPT-15、OPT-17 |
| 渠道 | QQ/B 站适配、outbox/投递审批/回执/核查；渠道提供者注册 | 无通用渠道 SDK；只有 2 个渠道；飞书/企业微信/邮件未接；真实账号验收缺条件 | OPT-13 |
| 扩展 | Capability 插件、Feature 安装器、Extension（隔离包+指纹+审批）、MCP stdio/HTTP OAuth、 Skills、CLI 命令插件、V1 插件社区 | Extension SDK 未冻结（清单/API/权限/升级）；MCP 缺预置目录；SDK 示例/作者工具链不足；V1 插件与 V2 扩展是两个体系 | OPT-14、OPT-20 |
| 平台/设备 | Windows/macOS/Linux 桌面、终端、Android、浏览器、受管 worker、配对 runner、容器 Dockerfile | 真实验收外部受阻；Linux logind/portal 与 WSLg 证据不足；干净 Windows VM/容器/签名缺；配对跨机未实测 | OPT-13、OPT-18 |
| HTTP/UI | 回环 HTTP+SSE、owner token、Origin/Host/CSRF、安全头、X-Request-ID；WorkWeb 无构建、174 功能条目、三主题四视口 | OpenAPI 版本策略未定；四态/可访问性/视觉回归/大数据 UI 未自动化全覆盖；UI 套件耗时长且 3 个负载 flaky | OPT-16、OPT-17、OPT-18 |
| 打包/更新/发布 | wheel/sdist/依赖包、隔离安装、`installation` 命令、更新器、候选闸门、24h 采样、发布一致性门 | 发布自动化未成一条命令；签名缺；1.0.0 原工件不在；候选冻结/证据失效需纪律化 | OPT-18、OPT-12 |
| 可观测/运维 | metrics/logs/diagnostics/诊断包/可选 JSONL span/metrics 趋势/资源回收/DR/doctor | trace 只覆盖引擎 span；UI 无长期趋势；泄漏/长跑依赖手工窗口；信号与日志贯穿可更完整 | OPT-17 |
| 安全 | 工作树密钥扫描、SBOM、依赖审计、负向边界测试、审批/隔离、诊断脱敏、DPAPI/Keychain 凭据 | 缺系统化威胁模型与注入/SSRF/重放矩阵；备份加密未决；证据/日志脱敏边界需定期审计 | OPT-18、OPT-12 |
| 测试/CI | 679 文件/5,568 函数；7 层分类；快车道 130 项；专项 `-n 0`、全量 4 worker；手动云端全量 | e2e 层 0；3 个 UI 负载 flaky；套件 69 分钟；生成物滞后/跨工作树基线敏感；测试中版本字面量已修但需守卫 | OPT-17、OPT-11、OPT-19 |

### 3.1 内核、协议与数据不变量（设计与验证锚点）

- **受理与执行**：`POST /turns` → 应用用例准入 → 入站/Run/`work_items` → 租约领取（lease/fence）→ 模型与工具循环 → 终态；读侧（Run 详情/事件/SSE）与写侧同源。锚点：`application/engine.py`、`adapters/persistence/repository.py`、`lease_repository.py`、`adapters/http.py`、`reference/KERNEL.md`。
- **审批与动作**：写动作在 prepare 时进入 `actions` 账本并产生审批项；`manual` 等人工、`auto` 以 180s 有界窗口自动批准、`full` 常驻自动批准（默认 `manual`）；自动档位仍写账本、`action.auto_approved` 审计、策略代次复核与隔离边界；外部效果未知保持 `unknown`，不自动重放。锚点：`adapters/persistence/repository.py`、`domain/settings.py`、迁移 `v2_0075`、`test_v2_execution.py`。
- **取消、恢复与核查**：取消等待不丢弃实际资源/锁/清理义务；重启按租约/fence/检查点恢复；`safe_resume` 仅本地普通回合且在已记录调用前/回执齐全；待审批、未落库结果、撤权/擦除进入核查。锚点：`repository.recover`、`run_checkpoint_repository`、`domain/verification_stop.py`、`application/action_review.py`。
- **上下文与提示词**：唯一 system；工具规格回合冻结；历史快照稳定（时间/记忆只在快照变化处注入）；压缩保留当前约束与完整工具调用组；usage 缓存字段按供应商上报或 null。锚点：`core/context.py`（V1 参考）、V2 上下文/摘要仓储、`PROMPT_CONTEXT.md`、`CONTEXT_SETTINGS.md`。
- **记忆、来源与擦除**：事实/档案/会话/摘要/来源锚定同库；修订、墓碑、遗忘、文档擦除、摘要失效、向量派生失效按事务传播；`model_calls` 未知费用不释放。锚点：`DATA_MODEL.md`、`adapters/persistence/*`、`memory/*`（V1 历史）、`RETRIEVAL.md`。
- **OWA**：Ticket 目标版本、Mandate、任务依赖、邮箱、产物、长作业、身体、交付在同一库；每目标版本一次交付；未知不进入交付；Worker 私有会话/工作区/产物范围隔离；目标修订只重做受影响任务。锚点：`application/omniweave.py`、`adapters/persistence/omniweave_*.py`、`reference/OMNIWEAVE.md`。
- **扩展与权限**：Extension 安装只做数据校验、激活即人工确认、内容指纹绑定、工具名前缀；MCP 进程外会话、目录漂移撤权、失败/未知不重放；外部内容是不可信数据。锚点：`adapters/extensions/`、`application/mcp.py`、`PLUGIN_SYSTEM.md`、`MCP.md`。
- **渠道**：统一投递审批、回执与 unknown 语义；渠道 SDK（OPT-13）必须复用 outbox/delivery 账本，不建第二状态库。
- **存储、安装与更新**：单一 `omni.db` + 对象存储；备份使用一致快照、恢复只进新目录、凭据默认不复制；升级以 backup→switch→migrate→seal→启动/健康为序，schema 不匹配的回滚以恢复匹配备份为准（不原地降级）。锚点：`DATA_MODEL.md`、`OPERATIONS.md`、`UPDATES.md`、`V2_PACKAGING.md`、`installation`/`updates` 模块。
- **平台与 Worker**：受管子进程归属/回收可证明；原生辅助程序不打开业务库；worker 预算与资源上限；配对 runner 同动作 ID/请求键不重复外部写入。
- **可观测与证据**：日志/指标/诊断包脱敏；可选 JSONL span 默认关闭且限 allowlist；metrics 趋势、资源回收、DR 纳入基线；候选源码指纹/产物/依赖/平台绑定并在失效矩阵下重取。
- **安全边界**：回环 HTTP、owner token、Origin/Host/CSRF、安全头；写动作逐次许可；插件/MCP/渠道不绕过审批与隔离；密钥扫描/依赖审计/SBOM/备份加密按程序推进。

## 4. 程序总览

| ID | 程序 | 目标 | 主版本 | 规模 | 承接 |
|---|---|---|---|---|---|
| OPT-11 | 架构与代码健康 | schema/ports/repository/engine 可维护；V2 strict 100%；大文件/长函数清零；架构守卫 | 1.2/1.3 | L | OPT-03 |
| OPT-12 | 数据、备份与隐私治理 | schema 文档/迁移 lint；保留/擦除/导出/DR 闭环；PII 数据地图；容量 | 1.2/1.3 | L | OPT-09 |
| OPT-13 | 渠道 SDK 与外部集成 | 渠道 SDK + 首个适配 + 第二适配；QQ/B站加固；平台/真实能力取证 | 1.2/1.3 | L | OPT-01、OPT-06.5 |
| OPT-14 | 扩展生态与插件 SDK | Extension SDK v0.1→v1、作者工具链、MCP 预置、技能 12+、安全审查 | 1.2/1.3/2.0 | M | OPT-06、OPT-08.6 |
| OPT-15 | 内核质量与评测 | 确定性内核矩阵、记忆/检索评测、发现评测、OWA 成本并发、KERNEL-EVAL 288 | 1.2/1.3 | L | OPT-06 |
| OPT-16 | 产品体验、可访问性与 i18n | 功能目录/四态/首用、键盘读屏、视觉回归、大数据 UI、i18n 决策 | 1.2/1.3 | M | OPT-07 |
| OPT-17 | 性能、容量与可观测性 | SLO/容量/前端预算、trace 扩展、soak 自动化、套件提速与 flaky 治理 | 1.2/1.3 | M | OPT-04 |
| OPT-18 | 安全供应链与发布工程 | 威胁模型/负向、SBOM/审计节奏、发布自动化、签名/CI 治理、回滚预案 | 1.2/1.3 | M/L | OPT-05、OPT-08 |
| OPT-19 | 文档、DX 与治理 | 文档收敛/链接与基线审计、TESTING 拆分、dev 脚本、ADR、分支/镜像卫生 | 1.2 持续 | S/M | OPT-08、OPT-09 |
| OPT-20 | 2.0 API 稳定与 V1 退场 | API 版本/弃用政策、V1 冻结/迁移指南、2.0 移除、SDK v1、2.0 发布门 | 1.2/2.0 | M | 新 |

**规模约定**：S ≤1 个双周批次；M 2–3 批；L 4–6 批。**WIP**：每名人类同时最多 2 个程序；共享迁移、协议、锁文件、组装根、索引/候选 manifest 单写者。**裁剪规则**：外部条件/容量不足时先保发布门与 Must 项；Should/Could 顺延并在 §13 登记，不降低验收标准。

## 5. 1.1.0 收口与 1.1.x 策略

### 5.1 B003 收口清单（优先于新功能）
1. **24h**：检查 `D:/xm/omni-soak/evidence-24h-2`；预计 2026-12-16 11:15 后可 `v2_soak.py report`。通过则归档 `observational_soak_passed=true`、样本数/哈希链/资源峰值/退出码；未完成/中断/失败按 ACCEPTANCE 处理（同 boot 连续可 `--resume`；断档/换版归档重开；不修改限额、不删除坏样本）。旧 campaign（899 样本）仅作历史，不算通过。
2. **交互桌面重放**：在 **候选 worktree（干净检出 `8c7ec4d8`）** 执行：
   - `uv run --no-sync python scripts/ci_v2.py --windows-repository native --evidence <私有目录>/segmented-native`
   - `uv run --no-sync python scripts/ci_v2.py --windows-repository remaining --evidence <私有目录>/segmented`
   - 组装 8 项检查 manifest（full_pytest[segmented]、strict_types、ruff、python_format、frontend、package、windows_lifecycle、business_ui），`v2_candidate_gate.py assess --root <候选 worktree> --manifest ...`；不得在 HEAD worktree 评估候选（源码快照不同）。
   - 若 UI 负载 flaky 再现：记录失败 nodeid、串行 `-n 0` 复核；候选必须有一份 0 failed 的原始分段报告，否则不出具绿色结论。
3. **候选 vs HEAD（D-01）**：建议保持 1.1.0 = `8c7ec4d8`，把 span 导出/metrics 趋势/CJK 发现等候选后源码留给 1.2.0。若 owner 要求纳入 1.1.0：重新冻结（新 commit → 新 wheel/sdist/依赖包/snapshot）→ 重取全部分段/桌面/包/升级证据 → 重启 24h 或书面豁免 → 更新 runbook/证据；预计至少 +1 天并淘汰现有 24h/候选证据。
4. **官方 1.0.0 工件（D-10）**：有原始 wheel/依赖包则重放 1.0.0→1.1.0 升级并替换演练回执；无则登记 env-blocked，`upgrade-1.0.0-to-1.1.0-2026-12-14.json` 仅作排练（回执已注明），不得当作正式升级证据。
5. **1.1.0 发布评审**：新增 `evidence/release-1.1.0-<date>.json`（候选、wheel/sdist/依赖哈希、分段/闸门/24h/包/升级/签名或 env-blocked、所有者批准）；`releases.json` 增加 1.1.0 条目（commit `8c7ec4d8`、tag `v1.1.0`、evidence 路径、5 类产物哈希/大小）；CHANGELOG/README/STATUS 口径一致；`check_release_consistency.py` 通过；**所有者批准后**创建 annotated tag `v1.1.0`（指向候选提交），Gitee 先推、再同步 GitHub 同 SHA 并回读。无签名/无真实能力范围如实登记。
6. **清理与移交**：只停止本次创建的隔离采样/服务进程；保留私有证据目录；归档/清理 worktree（`D:/xm/omni-clean`、`D:/xm/omni-100`、`D:/xm/omni-upgrade`）；更新 ROADMAP/台账/交接。

### 5.2 1.1.x（按需，W4–W5）
- 只做缺陷修复、证据补全、文档/口径修正；不纳入候选后新功能。补丁文档版可复用同候选证据并登记差异；涉及 `agent/src`/测试/验证器/依赖/collector 的补丁需新 24h 或所有者书面豁免（登记在 release evidence/ROADMAP）。
- 候选后已排队的新功能（OPT-11/13/15/17 等）进入 1.2.0，不在 1.1.x 抢跑。

## 6. 程序任务矩阵

> 每项验收要求“可复算/可回执”；未列出的文档/测试同步属于 DoD。主要改动位置为起点，不是限制。

### 6.1 OPT-11 架构与代码健康
| ID | 任务与主要改动 | 验收 | 版本 | 规模 |
|---|---|---|---|---|
| 11.1 | 基线与守卫加固：`type_coverage.py` 增 V2-only 覆盖率与 source 数量 ratchet；`doc_metrics.py` 改调 `project_index.build_index()`；新增 `baseline_audit.py`（freshness/来源 sha/计数） | 干净树再生一致；V2/全源两项指标；基线过期可见；测试覆盖数量回退 | 1.2 | S |
| 11.2 | schema 分包：`schema.py`（4,383 行/182 metadata 表）→ `schema/` 16 模块 + patches（base/identity/execution/actions/delivery/memory/documents/owa/schedules/channels/routing/security/platform/extensions/retention/patches + `__init__` 再导出 193 名与 OBJECT/AUDIT_REFERENCES）；136 条顶层 Index/append/循环收进 patches 并在全部表定义后执行 | metadata 182 表列/外键与冻结迁移反射一致；DB 193 表/263 索引/354 触发器/v2_0075 与 DATA_MODEL 一致；`schema.py` 删除；code-health >2,000 文件 1（engine）；保留再导出 | 1.2 | L |
| 11.3 | ports 分包：`ports.py` 1,555 行/54 协议 → `ports/`（base/services/platform/capabilities/uow 等，`__init__` 再导出 58 名）；`uow.py` 再拆为 10 个领域协议 mixin（actions/core/delivery/execution/extensions/memory/omniweave/platform/retention/schedules）+ 复合 `UnitOfWork`，572 方法不变 | 调用方零改动；新包 strict；最大 uow_platform 402 行；`UnitOfWork` 方法与 `DatabasePort` 不变 | 1.2 | M |
| 11.4 | 仓储/UoW 拆分：UoW 协议拆分已在 11.3 完成（10 个领域 mixin）；剩余 `repository.py` 1,696 行收窄为领域仓储 + 窄 `Repositories` 门面；事务/约束不变 | engine/HTTP/OWA 调用方全绿；回滚/中断/迁移测试；门面 ≤300 行 | 1.2/1.3 | M |
| 11.5 | engine 拆分（3 阶段）：`engine.py` → `engine/` 阶段模块（turn/tool/delegation/owner/jobs/notices）；保持 `Application` 公共方法 | 阶段 1 纯搬移+黄金测试；阶段 2 TurnExecutor；阶段 3 收尾；`engine.py` ≤600 行；内核/执行/OWA 调用方全绿 | 1.3 | L |
| 11.6 | 代码健康 ratchet 二阶段：>2,000 行 2→0；>1,000 行 14→≤6→≤3；>300 行函数 11→≤4→0；TODO/环 0；新模块守卫 | 基线更新；不得新增例外；拆分批次同步减例外 | 1.2/1.3 | S/M |
| 11.7 | strict 扩面（V2）：1.2 ≥95%（≈562/591）→1.3 100%；顺序 adapters 41 → composition 6 → domain 11 → application 11；禁新增 `type: ignore`/`Any` 逃逸 | strict 0/0；`type_coverage` V2 100%；新增豁免登记 | 1.2/1.3 | M |
| 11.8 | 架构守卫/ADR：依赖方向、V1 隔离、组装根唯一、路由/功能登记冲突、导入环、基线 freshness 守卫；ADR 模板（见 19.6） | 守卫进快车道；违例先红后绿；无循环 | 1.2 | S |

### 6.2 OPT-12 数据、备份与隐私治理
| ID | 任务与主要改动 | 验收 | 版本 | 规模 |
|---|---|---|---|---|
| 12.1 | `scripts/schema_report.py`：从真实 DB/DDL 生成表/索引/触发器/迁移头/按域归属；`DATA_MODEL.md` 头自动对账 | 报告与 `PRAGMA`/`alembic` 一致；文档守卫；头为 193/v2_0075 | 1.2 | S |
| 12.2 | `scripts/migration_lint.py`：单头、v00NN 命名、已发布迁移不可改（哈希）、破坏性变更需标记+备份、downgrade 政策；进批次门/快车道 | 负例失败、正例通过；现有 75 迁移通过 | 1.2 | S |
| 12.3 | 保留/擦除/导出 E2E：execution/audit/events retention、文档/记忆/人物擦除、摘要与 source_anchors 传播；核清 180 天摘要清理待定项 | 删后注入/检索/投影不可见、审计/墓碑保留、unknown 不释放；脚本化演练 + 未实现项清单 | 1.2 | M |
| 12.4 | 备份/DR/加密：`dr_drill.py`/`rehearse_upgrade.py` 每版本演练；RPO/RTO；加密方案与 owner 决策；恢复新目录/凭据不复制 | 每版本 DR 回执；加密决定/实现及测试/迁移说明 | 1.2/1.3 | M |
| 12.5 | 数据地图/PII：表/对象/日志/证据分类与保留期；诊断包/证据脱敏测试；新增字段登记 | 数据地图 + 脱敏专项；新字段有分类 | 1.2 | S/M |
| 12.6 | 容量与查询计划：10k/100k 行夹具；top 查询 EXPLAIN；分页/索引/WAL/vacuum；p95 基线 | 无全表扫描/缺索引；容量脚本/基线；并入 perf/db 门 | 1.2 | M |
| 12.7 | 升级/兼容文档：v2_0075 后迁移政策、备份兼容、失败回滚（备份恢复，不原地降级） | 与 lint 一致；升级演练覆盖新迁移 | 1.3 | S |

### 6.3 OPT-13 渠道 SDK 与外部集成
| ID | 任务与主要改动 | 验收 | 版本 | 规模 |
|---|---|---|---|---|
| 13.1 | 渠道 SDK v0.1：入站/出站合同（验签、去重键、线程/人物绑定、审批、回执/unknown、限流退避、可观测钩子）；复用 outbox/delivery 表 | 合同文档/接口；fake provider 全链（入站→审批→投递→回执→unknown→重连）；无新表 | 1.2 | M |
| 13.2 | 首个适配（建议飞书）：事件验签/去重/owner 绑定/出站审批与回执；离线签名夹具；真实账号 runbook | 离线全绿；真实回执或 env-blocked；不自动重放 | 1.2 | L |
| 13.3 | 第二适配（企业微信/邮件，owner 选一） | 复用 SDK；专项；真实条件登记 | 1.3 | L |
| 13.4 | QQ/B 站加固：重连退避/限流/去重/审批/风控边界；真实账号验收 | 离线回归 + 真实回执或 env-blocked | 1.2 | S/M |
| 13.5 | Provider/模型目录：预设/能力/回退链/费用面板；真实端点核验 | 目录校验；回退/429/未知用量测试；费用可见 | 1.2 | S/M |
| 13.6 | 平台验收矩阵：Windows 服务、macOS、Linux logind/portal、容器；每项 runbook+回执 | 逐项通过或 env-blocked（条件/命令/owner） | 1.2/1.3 | L |
| 13.7 | 配对/多机：配对/轮换/撤销/断连不重复写；真实两机回执 | 跨机回执或 env-blocked；本机两进程回归保持 | 1.3 | M |

### 6.4 OPT-14 扩展生态与插件 SDK
| ID | 任务与主要改动 | 验收 | 版本 | 规模 |
|---|---|---|---|---|
| 14.1 | Extension SDK v0.1：清单/register(ctx)/权限/版本/升级失效/兼容矩阵；两份示例（含写工具风险）；文档 | 示例端到端（安装→审批→升级→停用→回滚）；合同测试；无隐式权限 | 1.2 | M |
| 14.2 | 作者工具链：`scripts/extension_pack.py`（校验/打包/哈希/扫描）+ 模板/示例；不执行包代码 | 工具测试 + 示例包；与隔离安装链一致 | 1.2 | S |
| 14.3 | MCP 预置目录：stdio/HTTP OAuth 模板、回调/权限默认、目录文档；不自动安装 | 配置校验；离线流；目录漂移撤权保持 | 1.2 | S/M |
| 14.4 | 技能种子与作者指南：10→12；linter CLI；ZIP/修订/回滚示例 | linter 进快车道；12 个有效；文档 | 1.2 | S |
| 14.5 | 扩展安全审查：权限/代码执行边界、升级/撤销/降级、恶意包场景、审查清单 | 负向测试；升级后旧授权失效；审查清单 | 1.2 | S |
| 14.6 | SDK v1 稳定：2.0 前冻结清单/API 版本/弃用/兼容窗口 | 2.0 门；迁移指南；版本兼容测试 | 2.0 | M |

### 6.5 OPT-15 内核质量与评测
| ID | 任务与主要改动 | 验收 | 版本 | 规模 |
|---|---|---|---|---|
| 15.1 | 确定性内核矩阵：审批档位×风险×无人值守、tool discovery（含 CJK）、上下文压缩、完成核验、恢复/检查点、unknown、fallback、safe_resume、预算/步数 | 全离线可重复；新增场景进 fast/unit；安全计数全 0 | 1.2 | M |
| 15.2 | KERNEL-EVAL 288：补 recovery/delegation/learning 99 份；真实模型 collect/score（外部） | 288 份带计量；安全 0；CI 下界 ≥−5pp；token ≤120% Hermes；缺条件 env-blocked | 1.2/1.3 | L |
| 15.3 | 记忆/检索质量：FTS 基线 0.7778；本地/API embedding 评测（Recall/MRR/延迟/内存/费用）；衰减/整理/擦除 | 评测报告；有模型真实回执，无模型 harness+标注；回归门 | 1.3 | M |
| 15.4 | 工具发现与选择：CJK 已交付（候选后）；ranking/同义词/多工具/窗口回归与评测夹具 | 确定性测试；评测指标；不混模型行为 | 1.2 | S |
| 15.5 | OWA 并发/成本：并发、租约竞争、单 Ticket 成本、预算上限、邮箱延迟、重启恢复基准 | 脚本化基准报告；上限生效；回归门 | 1.2 | M |
| 15.6 | 提示词/上下文缓存：前缀稳定、工具冻结、压缩边界、token 预算/真实 usage 字段 | 确定性断言；命中率有数据才报告 | 1.2 | S/M |
| 15.7 | Provider 韧性：429/超时/断流/未知用量/模型拒绝/回退链；不自动重放 | 负向专项；fallback 账本正确 | 1.2 | S |

### 6.6 OPT-16 产品体验、可访问性与 i18n
| ID | 任务与主要改动 | 验收 | 版本 | 规模 |
|---|---|---|---|---|
| 16.1 | 功能目录与首用：174 条目核对入口/四态；首用引导；未连接/未绑定主会话路径 | 目录守卫；无死入口；首用脚本 | 1.2 | S/M |
| 16.2 | 状态/文案审计：空/加载/错误/成功；未知/冲突/迟到/撤权；错误下一步 | 状态矩阵脚本；截图本机；文案清单 | 1.2 | S |
| 16.3 | 可访问性：键盘/焦点/Esc/抽屉/对话框/200% 缩放/390×844；自动化 + NVDA/VoiceOver runbook | 自动化进周期门；人工回执或 env-blocked | 1.2/1.3 | M |
| 16.4 | 视觉回归：4 视口×3 主题关键页；本机截图；差异阈值/遮罩；不入库 | 基线脚本 + 差异报告；不把环境差异当回归 | 1.2 | M |
| 16.5 | 大数据 UI：10k 日志/5k 审计/1k 事件/100 任务；分页/虚拟化/DOM/heap 预算 | 夹具 + 测量；预算门 | 1.2 | M |
| 16.6 | i18n 决策与首片：英文文档优先；UI 语言政策；若做则抽取/locale | 决策记录；首片验收或明确不做 | 1.2/1.3 | S/M |
| 16.7 | UI 套件效率：summary/erasure 8 组、history pages 等优化不减覆盖；浏览器复用 | 画像下降；测试节点不减少 | 1.2 | S/M |

### 6.7 OPT-17 性能、容量与可观测性
| ID | 任务与主要改动 | 验收 | 版本 | 规模 |
|---|---|---|---|---|
| 17.1 | SLO/负载：固化口径（spawn→ready、health/首字节 p50/p95、mixed 200、SSE、RSS/句柄、停止、并发回合） | perf_gate 阈值不降标准；发布回执同机复测 | 1.2 | S |
| 17.2 | DB 容量：10k/100k 行、分页/索引/EXPLAIN、WAL/vacuum、保留后查询、DB 大小/init | 查询计划无退化；阈值入基线 | 1.2 | M |
| 17.3 | 前端预算：首屏 load/DOM/heap、切换、长列表/大数据渲染 | 超预算失败；报告 | 1.2 | M |
| 17.4 | 可观测纵深：在可选 JSONL span 基础上补 HTTP/OWA/工具 span、trace_id 贯穿日志/动作、allowlist 审查；metrics 趋势周期门 | spans_check/metrics_trend 扩展；默认关闭；专项 | 1.2 | S/M |
| 17.5 | 长跑与回收：每版本 24h；资源 8 轮；取消/停止/异常退出；泄漏阈值；采样器进程治理 | 候选 soak/资源回执；失败续采/重开规则 | 1.2 | S |
| 17.6 | 套件提速与 flaky：69→≤55→≤45 min；top 慢用例；3 个 flaky 修复/登记；flake_report 周期 | 同 node 覆盖、不缩短超时、不放宽断言 | 1.2/1.3 | M |

### 6.8 OPT-18 安全、供应链与发布工程
| ID | 任务与主要改动 | 验收 | 版本 | 规模 |
|---|---|---|---|---|
| 18.1 | 威胁模型与负向测试：外部内容提示注入、SSRF/路径/重定向、Origin/CSRF/重放、审批/隔离绕过、插件/MCP 边界、诊断泄漏 | 负向套件扩充；威胁模型更新；高危 0 开放 | 1.2 | M |
| 18.2 | 供应链节奏：每版本 SBOM；发布前 pip-audit（hashes，0 high/critical）；lock 刷新 runbook（升级→专项→包/安装→审计）；OSV 可选 | 发布回执含 SBOM/audit；升级流程演练；无无记录跳过 | 1.2 | S |
| 18.3 | 密钥/隐私：secret_scan 持续；历史/文档/证据扫描；日志/诊断脱敏；凭据后端；备份加密（12.4） | 扫描 0；脱敏测试；决策落地 | 1.2 | S |
| 18.4 | 发布自动化 `scripts/release.py`：冻结→构建/校验→依赖包→checksums→包证据→snapshot→assess→evidence/releases.json→（dry-run/owner 确认后）tag/发布 | dry-run 可复现；门禁语义不变；与手工流程对照 | 1.2 | M |
| 18.5 | 签名/公证：证书可用时接入；校验与 Gatekeeper 回执；不可用 runbook+env-blocked | 回执或登记缺条件 | 1.3 | L |
| 18.6 | CI/工作流治理：快车道 push/PR 保持；云端全量仅手动；权限最小化、action 固定 SHA、产物保留；不定时全量 | 审查记录；策略写入治理 | 1.2 | S |
| 18.7 | 回滚/事件响应：候选失效、备份恢复回滚、发布回滚、安全公告处置、复盘模板 | 演练记录；手册；与 ACCEPTANCE 一致 | 1.2 | S |

### 6.9 OPT-19 文档、DX 与治理
| ID | 任务与主要改动 | 验收 | 版本 | 规模 |
|---|---|---|---|---|
| 19.1 | 文档收敛：333 文档/165 证据分类（活跃参考/设计/历史/证据）；导航与归档；新人 10 分钟路径；旧参考历史数字标注 | 活跃索引；归档清单；无并行权威 | 1.2 | M |
| 19.2 | 链接/基线审计：`scripts/link_check.py`（相对链接/锚点/旧路径白名单）；`baseline_audit.py`（freshness/source 数量回退）；进快车道/周期门 | 0 断链；基线漂移可见；规则入 TESTING | 1.2 | S |
| 19.3 | TESTING 拆分：快速上手/TESTING 参考/批次记录分开；修旧句 | 导航清晰；门命令完整无重复 | 1.2 | S/M |
| 19.4 | DX：`scripts/dev.ps1`（lint/type/test tier/快车道/基线；不自动同步）；提交/PR 模板；本地证据目录约定 | 脚本与文档；不破坏现有命令 | 1.2 | S |
| 19.5 | 分支/worktree/镜像卫生：清理旧 worktree；短分支；合入前核对 tip/差异；Gitee→GitHub 同 SHA 校验步骤/脚本 | 清单；镜像核对记录 | 1.2 | S |
| 19.6 | ADR 与计划维护：`docs/v/adr/` 模板与首批 ADR（候选冻结/证据、strict 范围、API 版本、V1 退场、i18n、渠道顺序、备份加密）；月度 KPI/季度重排 | ADR 索引；评审记录；§13 更新 | 1.2 持续 | S |
| 19.7 | 路线图进度自动化（可选）：从 tasks/evidence 生成进度摘要，减少手写漂移 | 生成物校验；不引入第二真值 | 1.3 | S |

### 6.10 OPT-20 2.0 API 稳定与 V1 退场
| ID | 任务与主要改动 | 验收 | 版本 | 规模 |
|---|---|---|---|---|
| 20.1 | API 版本/弃用/错误码：`info.version` 与产品版本关系（D-04）；弃用政策/错误目录；快照与 WorkWeb 映射同步 | 政策文档；契约测试；无未公告破坏性变更 | 1.2 | S |
| 20.2 | V1 冻结与盘点：V1 入口/命令/脚本/模块/测试清单与 V2 对照；1.2 冻结；V1 不自动导入说明；2.0 移除范围 | 清单完整；冻结声明；迁移/替代路径 | 1.2 | S/M |
| 20.3 | Schema/备份兼容与迁移指南：2.0 前 schema 稳定、备份/恢复兼容、升级/回退说明 | 演练回执；文档与实现一致 | 1.3 | S |
| 20.4 | V1 移除（2.0，需批准）：删 V1 模块/测试/脚本/入口并调整打包/索引；保留 tag/归档；重算指标 | owner 批准；2.0 门；打包/安装/升级；可回退 | 2.0 | L |
| 20.5 | 插件 SDK v1：清单/API 冻结、版本/弃用、示例/兼容测试 | SDK v1 文档；示例；兼容矩阵 | 2.0 | M |
| 20.6 | 2.0 发布门与长期维护：评审、支持矩阵、维护节奏 | owner 签收；发布回执 | 2.0 | M |

## 7. 版本列车与批次日历

**版本列车（D0 = 2026-12-15）**

| 版本 | 时间窗（指示） | 范围 | 发布门 |
|---|---|---|---|
| 1.1.0 | W1–W3（至 2027-01-11；门满足可提前） | 审批档位+B002 工程门；候选 `8c7ec4d8` | 分段全量 0 failed（安静交互桌面）、assess 8/8/0 blockers、包/隔离安装/升级回滚、24h 或书面豁免、签名（证书可用时）、文档一致、owner 签收 |
| 1.1.x | W4–W5（按需，至 2027-01-25） | 仅缺陷/证据/文档；不含候选后新功能 | 继承候选或按失效矩阵重取；代码改动需新 24h 或书面豁免；定向回归+包检查 |
| 1.2.0 | 候选 W22（2027-05-04–05-17），发布 W23–W24（2027-05-31 前） | OPT-11 第一波、12、13.1–13.2、14.1–14.2、15 确定性/评测基础、16.1–16.5、17、18.1–18.4、19 | 同 1.1.0 + 新能力专项；strict V2 ≥95%、>2,000 行 0、已知 flaky 0、套件 ≤55 min、文档/链接门 |
| 1.3.0 | 候选 W35（2027-08-10–08-16），发布 W36（2027-08-23） | strict V2 100%、engine/仓储收尾、V1 冻结与迁移指南、SDK v1、第二渠道、真实评测/平台/签名（条件可用时）、套件 ≤45 min | 1.2 门 + strict/代码健康/性能/扩展与渠道专项/数据演练/安全门 |
| 2.0.0 | 决策 W44–W46（2027-10），发布 W48（2027-11-15）或延期 | V1 移除（批准后）、API/SDK/schema 稳定、迁移指南、2.0 门 | 所有者批准 + 2.0 评审 + 门/平台范围登记 |

> 日期为指示窗口，实际以门与 owner 决定为准。

**批次日历（双周；B003 起）**

| 批次 | 周 | 主题/主要程序 | 批次出口 |
|---|---|---|---|
| B003 | W1–W2（12-15–12-28） | **1.1.0 收口**：ROADMAP 落地；24h report；候选 worktree 桌面重放/assess；D-01；gate/runbook 刷新；发布评审准备 | 门证据齐备或明确 owner 阻塞；ROADMAP/台账生效 |
| B004 | W3–W4（12-29–01-11） | 1.1.0 发布（批准后）；清理 worktree/采样进程；3 flaky 修复（后续候选）；文档/基线审计起步；TESTING/口径修正 | 1.1.0 已发布或登记保持/延期；工作树干净 |
| B005 | W5–W6（01-12–01-25） | 11.1/11.2(1)/11.8；12.1/12.2；19.1–19.2 | 基线守卫、schema 报告/lint、文档导航/链接门 |
| B006 | W7–W8（01-26–02-08） | 11.2(2)/11.3；12.3；15.4；17.4 | schema 大部分搬迁；ports；保留 E2E；trace 扩展 |
| B007 | W9–W10（02-09–02-22） | 11.4；12.4/12.5；13.1；14.1 | 仓储门面；DR/数据地图；渠道 SDK；扩展 SDK v0.1 |
| B008 | W11–W12（02-23–03-08） | 13.2；14.2/14.4；16.1/16.2；Q1 评审 | 飞书离线全链；作者工具；功能/状态审计；Q1 重排 |
| B009 | W13–W14（03-09–03-22） | 11.2(3)；12.6；17.2 | schema 分包完成；DB 容量 |
| B010 | W15–W16（03-23–04-05） | 11.5(1)；11.6；16.3；17.3；20.2 | engine 阶段1；健康 ratchet；可访问性/前端预算；V1 盘点 |
| B011 | W17–W18（04-06–04-19） | 15.3；18.1/18.2；16.4；20.1 | 检索评测 harness；威胁模型/供应链；视觉回归；API 政策 |
| B012 | W19–W20（04-20–05-03） | 11.5(2)；17.6；18.4；19.3–19.5；20.3 | engine 阶段2；套件提速；发布自动化；文档/DX |
| B013 | W21–W22（05-04–05-17） | 14.3；16.5/16.6；19.6；**1.2.0 候选冻结**（W22 末） | MCP 预置；大数据 UI；i18n/ADR；候选冻结 |
| B014 | W23–W24（05-18–05-31） | **1.2.0 重放/24h/assess/发布**；稳定修复 | 发布或 owner 阻塞；无新源码改动 |
| B015–B020 | W25–W36（06-01–08-23） | 11.5(3)/11.7；20.2/20.3；13.3；14.6；16 人工/读屏；17.5；18.5；15.2（有模型时） | 1.3.0 候选 W35、发布 W36 |
| B021–B026 | W37–W48（08-24–11-15+） | 20.1–20.6；V1 移除（批准后）；SDK v1；迁移/兼容；2.0 门；或 1.3.x 维护 | 2.0.0 决策/发布或延期记录 |

**容量规则**：外部条件不可用时按 [AGENT_ENGINEERING_PLAN.md](AGENT_ENGINEERING_PLAN.md) “遇到等待时怎样继续开发”转向不依赖项；不得用假通过/放宽断言填充批次。版本候选冻结后不再合并新功能（1.1.x 例外仅缺陷）。批次可按 owner 评审重排，但须在 §13 与 tasks.json 登记。

## 8. 度量、SLO、门禁与证据失效

### 8.1 KPI（基线→目标）
| 指标 | 当前 | 1.2.0 | 1.3.0 / 2.0.0 | 测量 |
|---|---|---|---|---|
| 192 台账 env-blocked | 30 | ≤15 | ≤5 / 0（或 owner 登记范围） | 台账 CSV + 证据 |
| V2 strict 覆盖 | 553/622 = 88.91% | ≥95%（≈591/622） | 100% | `type_coverage.py`（11.1 增 V2 指标直接输出） |
| 全源 strict | 553/881 = 62.77% | 记录不设目标 | 2.0 后重算 | 同上（D-02） |
| >2,000 行文件 | 1 | 0 | 0 | `code_health.py` |
| >1,000 行文件 | 12 | ≤6 | ≤3 | `code_health.py` |
| >300 行函数例外 | 11 | ≤4 | 0 | `code_health.py` |
| 全量 4 worker 时长 | remaining ~64–69 min；含覆盖 83 min | ≤55 min | ≤45 min / ≤40 min | JUnit 起止/`suite_speed.py` |
| 覆盖率 overall/core | 85.63% / 90.42% | 不下降 | 不下降（core ≥85%） | `coverage_full.py` |
| 已知 flaky | 3（串行通过） | 0 未登记 | <0.5% | 3× 重复 + `flake_report.py` |
| 快车道 | 177 项/约 95–105 s | ≤2 min | ≤2 min | workflow 计时 |
| 性能（同机） | ready 2,156 ms；health p95 16；首字节 31；RSS 148.6 MB；停止 234 ms | 不超既有阈值；每版本复测 | 维持/收紧 | `perf_gate.py` |
| DB | 193 表/263 索引/354 触发器/4.63 MB/init 6.1 s | 无全表扫描；10k 容量 | 100k 容量；init 不退化 | `db_perf.py` + 新容量脚本 |
| 文档 | 337 文件/166 证据；0 断链（link-check）；旧口径漂移继续在 19.1 收敛 | 0 断链/链接与基线审计门；活跃索引 | 维持 | `doc_metrics.py` + `link_check.py` + `baseline_audit.py`（待建） |
| 供应链 | 132 SBOM/120 installed/0 mismatch；audit 0 | 每版本 SBOM + 0 high/critical | 同 | `supply_chain.py` + `pip-audit` |
| 安全 | secret 0；DR ~15 s；未建威胁模型 | 威胁模型/负向套件；每版本 DR | 同 + 签名（可用时） | 专项/回执 |
| 发布证据 | 1.0.0 ✓；1.1.0 待门 | 每版本 candidate gate/24h/包/升级 | 同 | `check_release_consistency.py` |

### 8.2 门禁清单（阶段/频率）
| 门 | 命令/产物 | 阶段 | 频率 |
|---|---|---|---|
| 快车道 | `scripts/ci_fast.py`（17 步含 fast tests；`evidence` 不产出） | 每次提交/PR | 自动 |
| 发布一致性 | `check_release_consistency.py` | 发布 | 发布/月度 |
| 契约/文档/类型/代码健康 | OpenAPI 快照、`doc_metrics`、`code_health`、strict Pyright、`type_coverage`、`project_index`、`link_check`（新） | 批次 | 每次快车道/PR |
| 安全 | secret scan、supply chain、pip-audit、威胁模型专项 | 批次/发布 | 每批/发布前 |
| 测试 | 分层 `test_tiers`、专项 `-n 0`、全量 4 worker、flake 3×、覆盖率全量 | 批次/集成/发布 | 专项每批、全量集成/发布 |
| 性能/容量 | perf、db、frontend、资源、DR、spans、metrics | 批次/发布 | 每批可跑、发布必跑 |
| 候选门 | snapshot/assess、分段全量、check_package、隔离安装、升级/回滚、24h（或豁免） | 发布 | 每版本 |
| 旧版/升级 | 1.0.0→1.1.0 演练、备份恢复、`rehearse_upgrade` | 发布 | 每版本 |
| 周期 | 依赖审计、文档链接/基线审计、UI 可访问性/视觉回归、数据演练 | 月度/季度 | 月度/季度 |

### 8.3 证据失效矩阵（摘要；完整表见附录 B）
| 变更 | 失效证据 | 重取动作 |
|---|---|---|
| `agent/src`、`agent/tests`、`agent/scripts`、`scripts`、`web`、`WorkWeb`、`deploy/v2`、`README`/配置/`docs/v/reference/V2_*.md` | snapshots/源码指纹、候选闸门、包证据（如进包）、全量、覆盖率、性能基线、24h（若确定候选） | 重新冻结候选；按受影响重取分段/包/安装/升级/24h；生成物基线再生 |
| 仅 `docs/v` 非契约文档 | 文档指标、link/baseline 审计 | 再生文档指标、跑链接门；不失效候选（除非 README/V2 参考） |
| 依赖/`uv.lock` | 包/安装/升级、SBOM、审计、候选源码指纹（lock 属 CONFIGS） | lock 更新→专项→包/安装→审计→重冻候选；supply-chain/coverage 等基线再生 |
| 测试配置/conftest | 全量/分段、覆盖率、时长/flaky | 重跑受影响全量与基线 |
| collector/soak 脚本 | 24h 采样 | 旧 campaign 归档；新窗口 |
| 证据 JSON/台账 | 发布一致性/状态页 | 重新生成并在批次回执说明；不改历史事实 |

## 9. 执行模型与治理（同时更新 ITERATION_GOVERNANCE.md）

- **批次**：双周；周一领题（≤30 分钟，确认写作用域/单写者/验收），周五收口（tasks/STATUS/证据/交接）。B003 起沿用批次号；批次记录用 `evidence/<batch>-<date>.json`（脱敏摘要）+tasks 行。
- **DoD**：见 §附录 E；每条包含受影响专项+直接调用方、先红后绿（缺陷）、前后对比（重构/性能）、tasks/STATUS、索引、重取证据登记、不静默跳过。
- **WIP/单写者**：每人 ≤2 程序；共享迁移、协议、锁文件、组装根、候选 manifest、索引单写者；跨会话冲突按“保留在途改动、只暂存本批文件、干净 worktree、合入前核对 tip/diff”。
- **测试纪律**：日常 `-n 0` 专项；多个模块集成收尾或 owner 要求时全量 4 worker；不并行跑两份全量；不在用户服务运行时 `uv sync`；全量结果只在源码/测试/依赖/配置一致时复用；测试中不硬编码版本字面量（`test_updates_api` 已修，新增守卫）。
- **CI**：快车道在 push/PR 到 v2/master 自动；云端全量仅 `workflow_dispatch` 手动、按需（D-11）；workflow 权限最小化、action 固定版本/哈希；不设定时全量。
- **分支/推送**：`v2` 主线、任务短名分支（如 `opt-b001`）；Gitee 先推，GitHub 镜像同 SHA 回读；不 force push；清理已合并/归档 worktree。
- **候选冻结**：干净 worktree；`v2_candidate_gate.py snapshot`；构建 wheel/sdist/依赖包；包/安装/升级演练；分段全量 + assess；24h 绑定候选；冻结后不再合并新功能；证据只看候选 worktree，不拿 HEAD 代替。
- **计划维护**：月度（每月 15 日）从 JUnit/coverage/perf/type/code-health/doc-metrics 汇总 KPI 快照；季度释出重排（版本/优先级/决定）；§13 记录变更；重大决定写 ADR。
- **文档**：计划（本页）→合同（reference）→执行记录（ITERATION_LOG/evidence）；同一事实只在一处维护；新增文件更新 tasks/索引/导航；过期历史数字标注“历史”。

## 10. 风险、假设与反模式

| 风险 | 触发/影响 | 缓解 | 关联 |
|---|---|---|---|
| 外部条件长期缺失 | 门无法关闭、env-blocked 滞留 | 保留 env-blocked+复跑命令；先交付独立批次；按 1.0.0 方式登记发布范围 | OPT-10/13/18 |
| 候选与 HEAD/证据漂移 | 发布时证据失效/重取成本 | 候选冻结纪律；D-01；失效矩阵；runbook 用候选 worktree | OPT-10/18 |
| 大文件拆分回归 | 核心链路行为变化 | 一批一模块、纯搬移、黄金测试、调用方专项、可回退 | OPT-11 |
| strict/拆分挤压功能 | 交付延期 | V2-only KPI；按波次与目录排序；Must/Should/Could 裁剪 | OPT-11 |
| 数据迁移/保留误删 | 数据丢失/不可恢复 | 已发布迁移不改；lint；备份/DR；保留/擦除 E2E；downgrade 拒绝 | OPT-12 |
| 测试变慢/flaky | 反馈慢、红灯噪声 | flaky 3× 复核；quarantine 登记；UI 矩阵优化但覆盖不减；不缩短超时 | OPT-17 |
| 依赖升级 | 安装/运行破坏 | lock+专项+包/安装+审计门；升级 runbook；必要时回退 | OPT-18 |
| 双会话冲突 | 丢改动/索引冲突 | 单写者、短分支、staged 精确路径、干净 worktree、核对 tip/差异 | 治理 |
| 文档漂移 | 决策失真 | 自动基线/链接门/月度审/ADR；本页唯一权威 | OPT-19 |
| V1 退场影响 | 旧用户/脚本/数据断裂 | 冻结→迁移指南→2.0 门→保留 tag/归档；owner 批准 | OPT-20 |
| 任务范围膨胀 | 版本延期 | Must/Should/Could；季度重排；缺口显式 | 治理 |
| 证据/隐私泄漏 | 安全/合规 | 脱敏扫描、诊断包/证据审计、私有目录、不上传 | OPT-18/12 |

**假设**：当前产品约束不变；团队约 1–1.5 FTE+Agent；外部条件可能长期缺失；所有者可按需批准范围/豁免/删除 V1/改变优先级。
**反模式**：为绿灯改测试/放宽断言/缩短超时；把 `env-blocked` 写成通过；在脏树/HEAD 冻结候选；用同一全量结果替代不同源码证据；在已发布迁移上直接改 SQL；为 strict 覆盖率给 V1 大量加类型；把过程指标（行数/文件数）当成验收；新并行计划文档/第二套 schema/第二套 UI 栈。

## 11. 待所有者决定（D-01..D-11）

**所有者批准记录（2026-12-15，回复“允许执行，全部同意”）**：按建议默认值记录——D-01 1.1.0 保持候选 `8c7ec4d8`，候选后改动进 1.2.0；D-02 strict 改 V2-only（1.2 ≥95%、1.3 100%；V1 不投入类型化）；D-03 不单独做 1.0.1；D-04 API 契约版本独立并写弃用政策；D-05 V1 1.2 冻结、1.3 迁移指南、2.0 移除（移除前仍需批准）；D-06 1.2 先英文文档、UI 语言后置；D-07 渠道顺序飞书 → 企业微信/邮件；D-08 1.2 评估可选备份加密；D-09 24h/豁免按建议；D-11 云端 CI 仍仅手动。**D-10**：外部资源（桌面/真实模型/账号设备/容器/签名/官方 1.0.0 工件）未提供，继续按实缺登记 `env-blocked`。所有者授权在 24h 满窗且发布门可满足后，进行正式全方位验收与 1.1.0 小版本发布；缺资源项仍如实登记、不伪造通过。D-01 生效后无需再等待该决定，余下发布硬门为 24h 满窗与候选 worktree 桌面重放/assess。

**24h 豁免记录（2026-12-15 16:29）**：所有者书面指示“24 小时窗口我手动同意，只要你运行超过 1 小时了，本次可以默认正常了”。已写入 `evidence/v2-soak-owner-waiver-2026-12-15.json`：campaign 318 样本/19,049.3 s/0 失败（>1 小时）、`status=owner_waived`、`stability_gate_satisfied=true`，但 `observational_soak_passed` 仍为 false、不伪写通过；旧 campaign 不计。D-09 稳定性门按该 waiver 满足。**所有者随后选择（2026-12-15 16:39）暂缓发布**：不采用“现有条件发布”，先等在 owner 交互桌面完成候选 worktree native+remaining 与 8 项 manifest/assess；候选、24h 豁免与私有产物校验材料保持不动，发布材料已备但未创建 tag/未写 release 回执/未发布（`evidence/release-1.1.0-readiness-2026-12-15.json`、runbook §6）。发布仍需满足的硬门：候选 worktree 交互桌面 native+remaining、8 项 manifest/assess（本机无交互桌面，capture 探针失败）；现有分段回执中 remaining 3 个并行负载 flaky（串行全过）与 native capture 1 失败须由桌面重放覆盖为绿色报告；官方 1.0.0 原工件/真实模型账号设备/容器/签名等外部项如实登记 env-blocked。

**所有者发布授权（2026-12-17）**：云端整轮 CI 全绿后，所有者确认“CI 修复之后整轮重跑一下，没问题就提交推送与发布”，并在发布范围确认中选择“授权：CI 全绿即按现有条件发布 1.1.0”。据此于 2026-12-18 创建 annotated tag `v1.1.0` 指向候选 `8c7ec4d8`，在 `docs/v/evidence/release-1.1.0-2026-12-18.json` 如实记录 24h owner waiver、桌面 capture/assess 因无交互桌面 env-blocked、现有分段 3 并行 UI flaky（串行全过）+ native capture 1 失败、官方 1.0.0 原工件/真实模型账号设备/容器/签名缺失；`releases.json`/CHANGELOG/README/STATUS 同步，云端 CI run `50106060144`（`f18cb944`）全绿。发布后仍需在 owner 交互桌面补 native+remaining 与 `assess`，并按外部资源到位情况补验（不改变已发布 tag）。

| ID | 决定 | 选项与建议 | 期限/影响 |
|---|---|---|---|
| D-01 | 1.1.0 候选与 HEAD 分叉 | 建议保持 `8c7ec4d8`（保留 24h/重放/安装证据）；候选后源码进 1.2.0。若纳入：重冻结+重取全部门证据+重启 24h/豁免 | B003 前；发布时点与等待 |
| D-02 | strict KPI | 建议 V2-only 95%/100%；全源 849 不再作为 1.2/1.3 目标；V1 不投入类型化，2.0 后重算 | B005 前；影响排期与资源 |
| D-03 | 1.0.1 补丁 | 不建议单独做；仅文档/证据补丁按需；审批档位已进 1.1.0 | 低 |
| D-04 | OpenAPI 版本 | 建议 API 契约版本独立（`info.version` 表示 API 版本，产品版本见包/`/api/system/version`）；写弃用政策；2.0 定 API 2.x | B005 前；契约快照/映射 |
| D-05 | V1 退场 | 建议 1.2 冻结、1.3 迁移指南、2.0 移除（需批准）；否则延长冻结/维护 | 1.3 前 |
| D-06 | i18n | 建议 1.2 先英文文档，UI 语言后置；若做 UI 则单列 16.6 范围 | B013 前 |
| D-07 | 渠道顺序 | 建议飞书→企业微信/邮件 | B007 前 |
| D-08 | 备份加密 | 1.2 评估可选加密（DPAPI/Keychain/口令），不破坏现有备份格式；若实现需迁移/恢复测试 | 1.2 前 |
| D-09 | 24h 政策 | minor/major 连续 24h 或 owner 书面豁免；文档补丁可复用同候选证据；代码补丁需新 24h/豁免 | 每版本 |
| D-10 | 外部资源时间 | 交互桌面、真实模型/预算、账号/设备/容器/签名、官方 1.0.0 工件；缺失即 env-blocked 并推进 fallback | 持续 |
| D-11 | 云端 CI | **已确认**：仅按需手动；不设定时全量 | 已生效 |

## 12. 交付物与文档落点

- **计划**：本页（权威）；**执行记录**：[ITERATION_LOG_2026-12.md](ITERATION_LOG_2026-12.md)（旧路线图内容）；**旧路径**：`OPTIMIZATION_ROADMAP_2026-12.md` 存根指向本页与执行记录。
- **导航**：HANDOFF（当前入口）、ITERATION_GOVERNANCE（节奏/DoD/证据/CI）、ACCEPTANCE（版本列车与门）、RELEASE_1.1_GATE_GAPS/OWNER_RUNBOOK（1.1.0 收口）、README（项目入口）。
- **台账**：tasks.json 新增 OPT-11..OPT-20；STATUS 再生；doc-metrics 再生；投影/index 校验。
- **基线/证据**：`docs/v/index/*` 全部生成物；`docs/v/evidence/*` 回执；原始日志/截图只在本机。
- **后续新增**：ADR（`docs/v/adr/`）、批次回执（`evidence/<batch>-<date>.json`）、执行日志；不新增并行总计划。

## 13. 变更记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v3.0 | 2026-12-15 | 初始：替代 2026-12 路线图；建立 1.1.0 收口、OPT-11..OPT-20、1.2/1.3/2.0 列车、KPI/门禁/失效矩阵/决策 D-01..D-11；旧内容移入 ITERATION_LOG_2026-12.md |
| v3.1 | 2026-12-15 | 11.1 落地：`type_coverage.py` 增 V2-only 指标（522/591=88.32%）与回退约束、基线刷新到 source 850；`doc_metrics.py` 改为由 `project_index.build_index()` 计算；19.2 起点：新增 `scripts/link_check.py` 并入快车道（0 断链）；更新基线/文档漂移描述 |
| v3.2 | 2026-12-15 | 12.2 落地：新增 `scripts/migration_lint.py` 与 `index/migration-baseline.json`（75 迁移/v2_0075；单头、命名、历史哈希冻结、破坏性变更需 `migration-lint: destructive-approved`），并入快车道（19 步/139 项）；更新基线计数与变更记录 |
| v3.3 | 2026-12-15 | 12.1/19.2 落地：新增 `scripts/schema_report.py` + `index/schema-report.json`（193 表/263 索引/354 触发器/v2_0075，校验 DATA_MODEL 头部）与 `scripts/baseline_audit.py`（project.json 源构建一致性 + 5 个旧提交度量基线信息），并入快车道（21 步/147 项）；更新基线计数与变更记录 |
| v3.4 | 2026-12-15 | 14.4 部分落地：种子技能 10→12（`project-handoff`、`release-candidate`），新增 `scripts/skill_lint.py`（frontmatter/名称-目录/description/正文/四节校验）并入快车道（22 步/150 项）；更新基线计数（683 测试文件/5,585 函数、339 文档） |
| v3.5 | 2026-12-15 | 11.8 落地：新增 `scripts/architecture_audit.py` + `index/architecture-baseline.json`（591 模块/2,491 内部边、21 个已知静态导入环登记、新增环即失败），并入快车道（23 步/153 项）；更新基线计数（684 测试文件/5,588 函数） |
| v3.6 | 2026-12-15 | B003 预检：新增 `scripts/candidate_preflight.py` + `evidence/candidate-1.1.0-preflight-2026-12-15.json`，重核候选 wheel（4 份匹配）/sdist（2 份）/99 wheels 依赖包/源码快照/安装/升级回执一致；blockers=`desktop_replay_pending`、`segmented_remaining_not_green`（9,620 项/3 失败）、`segmented_native_not_green`（12 项/1 失败）、`soak_24h_not_passed`（43 样本/2,524s/进行中）；4 项单测入 fast（157 项）；更新基线计数（686 测试文件/5,595 函数、341 文档/167 证据） |
| v3.7 | 2026-12-15 | 基线复测刷新：`db_perf`（init 6,125 ms/850 源文件）、`schema_report`（193 表/v2_0075）、`spans_check`、`observability_check`、`frontend_perf`（load 344 ms/DCL 341 ms）、`ui_audit` 在 HEAD `1fd432aa` 重测；`baseline_audit` fresh=6/stale=0；更新 DB/前端基线数字与变更记录 |
| v3.8 | 2026-12-15 | 16.3 部分落地：`scripts/ui_audit.py` 新增表单控件标签、role 控件键盘可达性、重复 id 检查（12 组合 0 问题，`ui-audit-baseline.json` 重测）；校正 ROADMAP 中 schema/engine/ports/repository 实测行数（4,383/2,385/1,555/1,696）与基线新鲜度表述 |
| v3.9 | 2026-12-15 | 14.1/14.2 部分落地：新增第二个扩展示例 `agent/examples/extensions/line-count`（`ext__line_count__line_count`，直接调用测试验证行/非空行/字符数），新增 `scripts/extension_lint.py`（用运行时 `parse_manifest` 静态校验清单、entry 存在与可编译、`invoke` 存在、包大小限制；不执行插件代码）并入快车道（24 步/162 项）；EXTENDING 文档与基线计数更新（687 测试文件/5,600 函数） |
| v4.0 | 2026-12-15 | 11.3 落地：`application/ports.py`（1,555 行/54 协议）→ `application/ports/` 包（base/services/platform/capabilities/uow + `__init__` 再导出 58 名；保留 `@runtime_checkable` 装饰器与全部导入面）；strict 清单 522/591→527/596（V2 88.42%），架构 596 模块/2,507 边/21 环，源 855 文件/184,016 行，更新 MODULES/WORKWEB_MASTER_PLAN 链接与基线；调用方专项（openapi/architecture/execution/fast）通过；uow.py 1,088 行留待 11.4 再拆 |
| v4.1 | 2026-12-15 | 19.4 落地：新增 `scripts/dev.ps1`（fast/tiers/typecheck/lint/format/status/index/baseline/test/soak-report/preflight；始终 `--no-sync`、不启动全量）与 `.github/pull_request_template.md`；TESTING 增加快捷入口说明；fast 分层计数 37（总 687） |
| v4.2 | 2026-12-15 | 19.1 起步：新增 `docs/v/DOC_INDEX.md`（10 分钟阅读路径；计划/合同/设计/生成物/历史分类与权威层级；维护规则），README/HANDOFF 增加入口；`link_check` 覆盖 143 文件/4,618 链接 0 断链；基线计数更新（342 文档/167 证据） |
| v4.3 | 2026-12-15 | ports 分包调用方专项证据：`evidence/ports-split-targeted-2026-12-15.json`（execution 6、architecture/openapi/tracing/tool-discovery 22、action-review/isolation/engineering 22 项均 0 失败；fast lane 162 项/95.41s；全量未跑，候选 1.1.0 不受影响）；基线计数 343 文档/168 证据 |
| v4.4 | 2026-12-15 | 18.6 部分落地：`.github/workflows/v2.yml` 增加顶层 `permissions: contents: read` 与 fast-lane 并发取消（`v2-fast-${{ github.ref }}`），保留 push/PR 仅快车道、全量 job 仅 workflow_dispatch、无 schedule；新增 `test_ci_workflow_policy.py` 2 项静态守卫（fast 164 项/688 测试文件/5,602 函数）；actions SHA 固定与产物保留策略列为后续项 |
| v4.5 | 2026-12-15 | 11.2 落地：`schema.py`（4,383 行/182 metadata 表）→ `schema/` 16 模块 + patches；136 条顶层 Index/append/循环迁入 patches 并在全部表后执行；`__init__` 再导出 193 名与 OBJECT/AUDIT_REFERENCES；strict 543/612（V2 88.73%）、全源 543/871、架构 612 模块/2,550 边/21 环、code-health >2,000 文件 1（engine 2,385）；DB 193 表/263 索引/354 触发器/v2_0075 与 DATA_MODEL 一致；证据 `evidence/schema-split-targeted-2026-12-15.json`；ROADMAP 计数与基线更新 |
| v4.6 | 2026-12-15 | 11.4 部分（UoW）落地：`uow.py` 1,088 行/572 方法 → 复合 `UnitOfWork` + 10 个领域协议 mixin（uow_actions/core/delivery/execution/extensions/memory/omniweave/platform/retention/schedules，最大 uow_platform 402 行）；`TurnCancellation`/`TurnAdmissionObserver` 移至 `base.py`（TYPE_CHECKING 前向引用）；`architecture_audit` 忽略 TYPE_CHECKING 边（环 21→10，模块 622/边 2,561）；strict 553/622（V2 88.91%）、全源 553/881、code-health >1,000 文件 12；证据 `evidence/uow-split-targeted-2026-12-15.json`；新增 TYPE_CHECKING 边单测（fast 165 项/5,603 函数） |
| v4.7 | 2026-12-15 | 12.5 起步：新增 `scripts/data_map.py` + `index/data-map.json`（metadata 182 表 → schema 模块 + category/sensitivity；分类：personal 35/content 53/audit 22/operational 58/credential 7/external 7），`--check` 入快车道（25 步/168 项）；新增 `reference/DATA_PRIVACY_MAP.md`（生命周期/入口/待定项：备份加密 D-08、180 天摘要清理、证据边界、分类精度）；DOC_INDEX 增入口；基线计数 347 文档、689 测试文件/5,606 函数 |
| v4.8 | 2026-12-15 | 12.3 演练脚本：新增 `scripts/privacy_drill.py` 并实跑 5 个离线核心套件（保留预览、审计/事件/执行清理、人物成长擦除）**80 项/0 失败/147.14s**；回执 `evidence/privacy-drill-2026-12-15.json`（只存计数/命令/提交，原始 JUnit 留本机）；DATA_PRIVACY_MAP 增加演练入口；基线计数 348 文档/171 证据 |
| v4.9 | 2026-12-15 | B003 归档工具：新增 `scripts/soak_archive.py` + 3 项单测（仅当 `observational_soak_passed` 且无 blocker 才写 passed 回执；未通过退出 2 不落盘；对当前 campaign 实测 204 样本/12,199s 判定 incomplete 且不写文件）；runbook §2 增加归档命令；fast 171 项/690 测试文件/5,609 函数 |
| v4.10 | 2026-12-15 | 19.3 部分：TESTING.md 耗时历史与 R3 保留/清理/游标阶段记录（原 278 行后段）移入 `reference/TESTING_HISTORY.md`（历史，不作当前证据）；TESTING 保留当前命令/门禁并链接历史；DOC_INDEX 增入口；基线计数 349 文档/171 证据 |
| v4.11 | 2026-12-15 | 所有者批准记录：24h 满窗后可进行正式全方位验收与 1.1.0 小版本发布；D-01 保持 `8c7ec4d8` 等决定按建议记录（见 §11）；D-10 外部资源仍 env-blocked。14:50 后复检：24h campaign `evidence-24h-2` 258 样本/15,444s/0 失败，`duration_below_24h` 未通过、未写 passed 回执；`candidate_preflight` 重核哈希仍通过，blockers=desktop/segmented 3+1/24h；桌面 capture 探针仍失败（无交互桌面）；当前不改候选、不执行发布 |
| v4.12 | 2026-12-15 | 所有者 16:29 书面豁免 24h：`soak_archive --owner-waiver` 记录 `evidence/v2-soak-owner-waiver-2026-12-15.json`（318 样本/19,049s/0 失败；status=owner_waived、stability_gate_satisfied=true，report 仍 false 不标 passed）；新增 waiver 判定单测（运行 ≥1h 且 0 失败）；桌面 capture 探针复测仍失败（无交互桌面），assess 未成；发布是否按“现有条件”记录桌面/外部例外待所有者确认（本轮询问） |
| v4.13 | 2026-12-15 | 所有者选择**暂缓发布**，待交互桌面重放与 8 项 assess；24h 豁免/候选/私有产物校验材料保留，发布材料备至可执行状态（runbook §6、私有 `SHA256SUMS`/`package-evidence.json`、`evidence/release-1.1.0-readiness-2026-12-15.json`）；未创建 tag、未写 release 回执、未发布；基线计数更新（351 文档/173 证据） |
| v4.14 | 2026-12-15 | 复核候选 8c7ec4d8（证据 `evidence/candidate-1.1.0-verification-2026-12-15.json`）：干净 worktree 建于 `D:/xm/omni-110-candidate`；strict Pyright 0/0、ruff/format 通过；已知 3 个并行 flaky 串行 3 passed/52.9s；architecture/openapi/execution 14 passed/33.5s；隔离安装 verified=true；desktop capture 探针仍失败。**发现并记录快照行尾差异**：冻结 source_sha `b819af24…` vs 干净检出 `f86aa90d…`，2040 文件中 112 个仅行尾不同（80 CRLF/LF、32 LF/CRLF，0 语义差异）；桌面重放须在候选 worktree 自行生成 manifest 快照（f86aa90d），release evidence 同时记录两者与对账结论；是否重新冻结产物由 owner 决定（当前保持候选、暂缓发布）；基线计数 352 文档/174 证据 |
| v4.15 | 2026-12-15 | 修复复核发现的两处工具问题：① `candidate_preflight.py` 新增 `--soak-waiver`（校验候选/状态/`stability_gate_satisfied`/statement 后移除 24h blocker；`soak_24h` 仍如实 false，新增 `soak_owner_waiver`），带 waiver 重跑预检后 blockers 仅剩 desktop/segmented；② 新增 `scripts/source_snapshot_reconcile.py`（冻结快照 vs 干净 worktree 逐文件分类 EOL-only/语义差异；1.1.0 实测 112 EOL-only/0 semantic/退出 0）与 3 项单测；runbook §6 增加 reconcile 与带 waiver 预检命令；GitHub 推送恢复（`a789ce29` 双远端一致）；测试 691 文件/5,613 函数、快车道 175 项 |
| v4.16 | 2026-12-15 | 触发手动云端 CI（run `49518201382`，`8f3edbd6`）并根据首轮失败修复：① `offline-kernel (ubuntu)` 4 条测试 lint（`test_v2_owner_command_migration.py` 未用 import、`test_v2_omniweave_jobs.py` 2 处未用 receipt、`test_v2_qq.py` 未用 unpack 变量）→ 清理，ruff 与 9 项定向测试通过；② `performance-baseline` “port was not released after graceful stop”：`port_released` 在非 Windows 设置 `SO_REUSEADDR` 并 3s 重试兼容 TIME_WAIT（Windows 绑定语义不变），`test_perf_gate` 通过；修复后提交并重跑云端 CI，结果见后续回执 |
| v4.17 | 2026-12-15 | 第二轮云端 CI（run `49519241258`）确认 `performance-baseline` 已通过；`offline-kernel (ubuntu/macos)` 失败于 `scripts/ci_v2.py` 用默认配置对全部源做 Pyright（332/147 个非 strict 范围错误），修复为 `--project pyrightconfig.strict.json`（与快车道同一 strict 范围），新增 `test_ci_v2.py` 守卫；测试 692 文件/5,614 函数、快车道 176 项；重新提交并触发第三轮云端 CI |
| v4.18 | 2026-12-15 | 第三轮云端 CI（run `49521763674`）：`performance-baseline` 通过；`offline-kernel (ubuntu)` 在 strict 范围内仍失败于 `service_admin_policy.py` 13 条 Linux stub 类型问题（未注解 lambda `fields`、未注解 `matches` 空列表）→ 抽出 `_stat_fields(info: os.stat_result)` 并注解 `matches: list[tuple[int,int,str,str]]`；本地 `pyright --project pyrightconfig.strict.json --pythonplatform Linux` 与 Windows strict 均 0/0，`test_v2_service_admin.py` 19 项通过；重新提交并触发第四轮云端 CI |
| v4.19 | 2026-12-16 | 收尾云端 CI 首轮全量失败（run `49523301364`，`evidence/ci-validation-2026-12-16.json`）：修复 schema 分包丢失 `image_objects.info["object_metadata"]=True`（图像/扩展迁移/工具图像 12 项专项通过，旧 schema 193 个顶层名称全部可用）；同步 TYPE_CHECKING strict 表到 553 文件（守卫 2 通过）；task_status 将本地私有证据渲染为代码而非链接（消除 clean checkout 断链，新增单测）；migration_lint 哈希按 CRLF→LF 归一化并重生 baseline；CI checkout 使用 fetch-depth:0 取 tag；macOS preflight/transport 测试仅在 darwin 运行；24h 新 campaign 结束（1439 样本/86,394.5s/0 失败，差 5.5s）并生成最终 owner waiver 回执 `evidence/v2-soak-final-2026-12-16.json`（report 仍 false）、最终预检 `evidence/candidate-1.1.0-preflight-2026-12-16.json`（blockers 仅 desktop/segmented）、停止 PID 13520；本地专项 51 通过、快车道 177 项；云端重跑待验证，已知剩余 UI 负载 flaky、OWA HTTP 偶发与 Linux portal Windows 超时 |
| v4.20 | 2026-12-18 | 云端 CI 整轮收尾：依次修复 run 49523301364/49799364246/49850400554/49909587185/49948413467/49978466284/49996459459/50024263935/50049281778/50077585168 暴露的 schema 分包 image_objects metadata、TYPE_CHECKING strict 表、task_status 私有链接、migration_lint 行尾、fetch-depth、macOS 平台守卫、慢速 runner 等待上限与下划线常量（5e839010/93194474）、Windows UI 4 串行分片（60d50181）、外部作业交付 tick 与 UI 路由竞态（df4fb277）、macOS arm64/Intel runner 选择（6f8c7ff8）、剩余 deadline 与 project 索引（9c754325）、macOS 三个慢 runner 竞态（cd6b9ba5）、终端 kill 竞态（2fb24c21）、macOS 传输清理轮询 / 根级 UI 测试迁入串行分片 / 路由导航强制点击（176448e9）、清理轮询递归与 hooks 汇总/等待竞态（f18cb944）；最终 run `50106060144`（`f18cb944e1c5cf92ddda7b86e3953b7968c9c35f`）全部非跳过 job 全绿。所有者批准“CI 全绿即按现有条件发布 1.1.0”：tag `v1.1.0` → `8c7ec4d8`，写 release evidence、更新 releases.json/CHANGELOG/README/STATUS/runbook/gate/HANDOFF，双远端回读同 SHA；桌面 capture/assess、24h waiver 与外部缺口如实登记（`production_release_ready=false`、`external_acceptance_complete=false`）；文档计数 357/179、测试 692/5,615、快车道 177 项 |

## 附录 A 旧新对照
| 旧项 | 新归属 |
|---|---|
| OPT-00 发布收口/口径 | 已完成；后续文档/发布工程 → OPT-18/19 |
| OPT-01 外部平台/真实能力 | OPT-10（1.1.0 门）+ OPT-13/18（平台/真实验收） |
| OPT-02 质量体系 | 1.1.0 已交付分层/契约/覆盖率；后续套件/flaky/链接/基线 → OPT-17.6/19.2 |
| OPT-03 架构/代码健康 | OPT-11 |
| OPT-04 性能/容量/可观测 | OPT-17 |
| OPT-05 安全/可靠性 | OPT-18（数据保留 → OPT-12） |
| OPT-06 Agent 能力/对标 | OPT-15、OPT-14、OPT-13 |
| OPT-07 产品/UI | OPT-16 |
| OPT-08 文档/DX/发布/生态 | OPT-19、OPT-18、OPT-14 |
| OPT-09 数据/隐私 | OPT-12 |
| OPT-10 1.1.0 门 | B003 收口后关闭；后续版本门见 §7 |
| W0–W9 / DEV-01..09 / OWA Phase 1–7 | 已完成项保留在 ITERATION_LOG 与 evidence；未完成项迁入上述程序 |

## 附录 B 证据失效矩阵细表

| 变更路径/类型 | 源码指纹/快照 | 分段全量 | 候选 assess | 包/安装 | 升级/回滚 | 24h | 覆盖率/套件 | 性能/DB/前端/资源 | 文档/链接/基线 | 处理规则 |
|---|---|---|---|---|---|---|---|---|---|---|
| `agent/src`、`agent/tests`、`agent/scripts`、`scripts`、`web`、`WorkWeb`、`deploy/v2` | 失效 | 失效 | 失效 | 若进包/启动则重取 | 若变更影响安装/迁移则重取 | 失效（须新候选窗口） | 失效（重跑/再生） | 失效（重测/再生） | 生成物再生 | 重新冻结候选并重取全部门证据；`agent/src` 改动不得混入已冻候选（1.1.0 例外见 D-01） |
| `README.md`、`pyproject.toml`、`agent/pyproject.toml`、`uv.lock`、`pyrightconfig*.json`、`start.bat` 等 CONFIGS | 失效 | 失效 | 失效 | 失效（依赖/元数据） | 失效（依赖/打包） | 失效（候选身份） | 失效 | 失效（依赖环境） | 文档再生 | 属源码指纹/候选身份；改后需重新冻结；`uv.lock` 变更另做专项+包/安装+审计 |
| `docs/v/reference/V2_*.md` | 失效 | 失效 | 失效 | 不失效 | 不失效 | 不失效 | 不失效 | 不失效 | 文档再生 | 属源码指纹（capture_source 收录 V2 参考文档），改后按候选重取相关证据 |
| 其他 `docs/v` / `CHANGELOG` / 上层说明 | 不失效 | 不失效 | 不失效 | 不失效 | 不失效 | 不失效 | 不失效 | 不失效 | 文档/链接/基线再生 | 文档类变更只跑文档门与快车道；发布证据另按一致性门 |
| 测试配置/`conftest.py`/pytest 参数 | 不失效 | 失效 | 失效 | 不失效 | 不失效 | 不失效 | 失效（重跑） | 不失效 | 不失效 | 重跑受影响全量并更新时长/flaky/覆盖基线 |
| 验证器/闸门脚本（`v2_candidate_gate.py` 等） | 可能失效（`scripts` 属快照） | 重跑 | 重取 | 不失效 | 不失效 | 不失效 | 不失效 | 不失效 | 不失效 | 验证器改动会改源码指纹；旧候选用 `--root` 旧 worktree 回放，或重冻后重取 |
| collector/soak 脚本（`v2_soak.py`/`soak_monitor.py`） | 不失效 | 不失效 | 不失效 | 不失效 | 不失效 | 失效 | 不失效 | 不失效 | 不失效 | 旧 campaign 归档；同候选新开 24h 窗口（collector 一致性校验） |
| 新增测试文件/测试数量变化 | 失效 | 失效 | 失效 | 不失效 | 不失效 | 若候选变更则失效 | 失效（重跑） | 不失效 | `suite-speed`/`doc-metrics` 再生 | 属 `agent/tests`，进入源码指纹；候选冻结后不得加测试再声称原候选 |
| `docs/v/evidence/*`（回执/台账） | 不失效 | 不失效 | 不失效 | 不失效 | 不失效 | 不失效 | 不失效 | 不失效 | 一致性/状态门 | 只追加新回执，不改历史事实；发布证据须与 registry/产物一致 |
| 私有目录/本机采样/截图/外部资源状态 | 不失效 | 不失效 | 需对应回执 | 不失效 | 不失效 | 仅影响该 campaign | 不失效 | 不失效 | 需脱敏回执 | 原始件不入库；仓库只放哈希/命令/结论；缺条件登记 env-blocked |

## 附录 C 命令与门禁速查

| 领域 | 命令 | 产出/判定 |
|---|---|---|
| 快车道 | `uv run --no-sync python scripts/ci_fast.py` | 19 步全绿；约 65–75 s |
| 状态/文档/索引 | `task_status.py`/`--check`；`doc_metrics.py`/`--check`；`project_index.py`/`--check`；`code_health.py`/`--check`；`type_coverage.py`/`--check` | 再生/检查生成物；失败先再生再检查 |
| 链接/基线审计（待建） | `scripts/link_check.py`；`scripts/baseline_audit.py` | 断链=失败；基线过期/回退=告警或失败（OPT-19.2） |
| 契约/类型/静态 | `pytest agent/tests/v2/http/test_v2_openapi_contract.py`；`pyright --project pyrightconfig.strict.json`；`ruff check agent/src/omni`；`ruff format --check` | OpenAPI 快照；strict 0/0；ruff/格式 |
| 测试分层/专项 | `test_tiers.py --check`；`pytest -q -n 0 <受影响文件>`；重跑失败 `--lf` | 分层无漏；专项通过 |
| 全量/覆盖率/耗时 | `pytest -q`（默认最多 4 worker）；`coverage_full.py --write`；`coverage_report.py --write`；`suite_speed.py --write` | 全量 JUnit；overall/core 与画像基线 |
| 包/安装 | `check_package.py`；`check_v2_installation.py --wheel --sha256 --dependency-bundle --dependency-sha256 --output <绝对新目录> --base-python <无 omni 的 Python>` | 51 资源/隔离导入；verified=true |
| 候选/发布 | `v2_candidate_gate.py snapshot/assess`；`ci_v2.py --windows-repository native|remaining`；`check_release_consistency.py`；`scripts/release.py`（待建） | 候选快照/8 项 assess；分段 JUnit；registry 一致；dry-run |
| 升级/DR | `dr_drill.py --write/--check`；`rehearse_upgrade.py --run`；`v2_soak.py run/report`；安装/更新 CLI | DR 回执；升级演练；24h report |
| 性能/资源/观测 | `perf_gate.py --write/--check`；`db_perf.py`；`frontend_perf.py`；`resource_soak.py`；`ui_audit.py`；`observability_check.py`；`spans_check.py`；`metrics_trend.py` | 同机基线/阈值；12 组合 UI；诊断脱敏；span/metrics |
| 安全/供应链 | `secret_scan.py --check`；`supply_chain.py --check`/`--sbom`；`pip-audit`（联网）；`audit_sensitive.py` | 0 findings；SBOM/一致性；0 high/critical；历史字面量 |
| 其他 | `provider_catalog.py`；`check_frontend.py`；`check_ui_contract.py`；`flake_report.py`；`env_probe.py` | Provider 目录；前端/UI 合同；flaky；环境回执 |

## 附录 D 术语（补充）
- **Workstream/Program**：长期程序（OPT-11..OPT-20），包含多个任务与发布目标。
- **Batch**：双周执行单元（B003 起）；产物为代码/文档改动 + 证据 + 台账 + STATUS。
- **Candidate**：冻结候选（commit/tree/源码指纹/产物/依赖哈希）；之后任何源码/测试/脚本/依赖变更使其证据失效。
- **Evidence matrix**：附录 B 的失效与重取规则。
- **Gate**：命令/检查与阻断阶段（快车道/批次/发布/周期）。
- **Fallback**：外部条件缺失时的替代推进路径（见 AGENT_ENGINEERING_PLAN）。
- **V1/V2**：V1 为历史兼容运行时（两库、旧命令/入口）；V2 为当前四层单库运行时。两者代码/数据不互相导入。

## 附录 E 批次 DoD 与发布评审清单

**每批 DoD（全部勾选才收口）**
- [ ] 范围、写作用域、单写者、依赖与风险已登记；未覆盖的外部条件已写明。
- [ ] 代码/文档/迁移完成；受影响专项与直接调用方通过（记录 nodeid/耗时）；缺陷先红后绿；重构/性能有前后对照。
- [ ] 未静默跳过、未缩短超时、未放宽断言；默认套件保持离线；必要的新测试已加入正确分层。
- [ ] 共享迁移/依赖/协议变更已按附录 B 登记需重取证据；未沿用失效证据。
- [ ] `tasks.json` 对应行更新；`task_status.py` 再生；`STATUS.md` 一致。
- [ ] 新增/删除文件已跑 `project_index.py`；相关生成物基线再生并通过 `--check`。
- [ ] 快车道全绿；文档/链接/基线审计通过；无未登记生成物漂移。
- [ ] 批次回执（脱敏）与私有原始证据路径已记录；提交范围精确（不含他人在途改动）。
- [ ] 输出：范围/命令/结果/剩余/下一批入口；跨设备项写明平台、提交、产物。

**发布评审清单（每个版本）**
- [ ] 候选冻结于干净 worktree；snapshot/源码指纹、wheel/sdist/依赖包/哈希归档；候选后无未纳入源码。
- [ ] 分段 native+remaining 退出码 0、0 failed、跳过按平台合同证明；`assess` 8/8、0 blockers；`--root` 为候选 worktree。
- [ ] 24h（或 owner 书面豁免并登记）；样本链/collector/身份/资源峰值/失败计数归档；report 退出码 0。
- [ ] 包/模拟安装：`check_package`、隔离安装 verified、升级/回滚/保留数据卸载/备份恢复；记忆与数据库迁移演练。
- [ ] 真实能力/平台/容器/签名按声明范围；缺项 env-blocked（条件/命令/owner）；无假通过。
- [ ] 性能/覆盖/套件/flaky/代码健康/类型/文档门达到该版本目标或 owner 批准例外。
- [ ] CHANGELOG/README/STATUS/releases.json/evidence 一致；`check_release_consistency.py` 通过。
- [ ] owner 批准；annotated tag 指向发布 commit；Gitee 先推，GitHub 同 SHA 回读；快照/产物/证据保留；支持范围登记。
- [ ] 发布后清理：worktree、临时进程、候选暂存；交接与下一版本入口。

## 附录 F 运行手册与外部缺口
见 [RELEASE_1.1_OWNER_RUNBOOK.md](RELEASE_1.1_OWNER_RUNBOOK.md) 与 [RELEASE_1.1_GATE_GAPS.md](RELEASE_1.1_GATE_GAPS.md)；外部资源清单与复跑命令按其维护，后续版本的同类清单在各候选 runbook 追加。
