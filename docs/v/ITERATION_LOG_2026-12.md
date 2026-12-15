# 迭代执行记录：B001/B002（2026-12 基线）

> 本页是原 `OPTIMIZATION_ROADMAP_2026-12.md`（v2.0，2026-12-13 制定、2026-12-14 起执行）的归档内容，保留当时的范围、基线与 B001/B002 进度，作为历史记录。**不再更新**；与当前基线冲突处，以 [ROADMAP.md](ROADMAP.md)、[tasks.json](tasks.json) 与最新证据为准。
> 已知过程漂移：原 §7.1 及 B001 清单中部分“待后续/待交付”项已在 B002 完成（覆盖率基线、W1/W4/W5/W6/W7 自动化取证、provider/依赖审计等）；清单中重复或未勾选项按历史记录保留。当前状态与长期计划见 ROADMAP.md。
> 迁移日期：2026-12-15。原路径存根仍可解析。

---

# OmniOperator 全方面优化与持续迭代计划（2026-12 基线）

> 制定于 2026-12-13，2026-12-14 起执行。范围、优先级与验收条件以本页为准；进度以 [开发台账](tasks.json) 的 `OPT-00..OPT-09` 行为准；节奏、DoD 与证据规则见 [迭代治理](ITERATION_GOVERNANCE.md)。
> 本计划不重复 [正式版前补验计划](PROJECT_RELEASE_FOLLOWUP_PLAN.md)（作为 W0/W1 的收口依据）、[V2 长程开发计划](AGENT_ENGINEERING_PLAN.md)（DEV-01..09 已交付）与 WorkWeb W01–W25（已交付）。

## 1. 目标与成功标准

**总目标**：在不改变“本地优先、单一所有者、中文优先、无构建 UI、单一 `omni.db`、Gitee 主仓”这些产品与工程约束的前提下，把项目从“已按现有条件发布 1.0.0、外部验收未闭环”推进到“发布可复现、验收可关闭、性能与安全有门、能力可持续迭代”。

**成功标准**
- **1.0.1**：1.0.0 证据回填；`docs/v` 无“已发布/未就绪”矛盾；发布一致性脚本通过；1.0.1 文档/证据补丁可复现；定向回归全绿。
- **1.1.0**：192 项台账 env-blocked 30 → ≤10；分段全量 0 失败；快车道 CI <10 分钟；性能 SLO 达标；真实 Agent E2E 通过；KERNEL-EVAL 288/288；审批档位完整；如证书可用则产物签名。
- **1.2.0**：>2,000 行文件清零（或有登记例外）；strict Pyright 849 文件；文档指标与链接门全绿；插件 SDK/示例与一个新增渠道适配落地；数据治理闭环。

## 2. 已核实基线（2026-12-13）

| 项 | 事实 |
|---|---|
| 发布 | tag `v1.0.0` → `c94c9d2b`；1.0.0 提交只改 8 文件 +62/−12（无业务逻辑）；产物在 gitignored `temp/release/v1.0.0/`；证据见 [release-1.0.0-2026-12-11.json](evidence/release-1.0.0-2026-12-11.json) |
| 冻结候选 | `164a5398`（源码指纹 `9eed1105…`/1993 文件，wheel `ac7d5a4f…`，版本 0.1.0）；HEAD 与候选 `agent/src` 只差 `omni/__init__.py` 一行版本号 |
| 台账 | 44 项 requirements：implemented 29 / accepted 5 / 外部验收 5 / 核对中 2 / 延期 2 / 开发中 1；192 项 pass 154 / env-blocked 30 / NA 8 |
| 规模 | `agent/src` 849 py / 183,734 行；652 个测试文件 / 5,452 测试函数；收集 9,528（工作树）/ 9,495（候选）；迁移 75；OpenAPI 250 paths/308 ops；WorkWeb 174 功能/23 视图 |
| 质量门 | 分段全量 9,467 passed/0 failed/28 skipped；验证器 code-3 8/8；严格 Pyright 522 文件 0/0；ruff/格式/前端 35 通过 |
| 性能 | 冷启动 p50 780.6 ms；首字节 1.37 ms；agents 9.96 ms；200 混合请求 p95 22.89 ms；RSS 149 MB；优雅停止 310.3 ms |
| CI | 仅手动 `workflow_dispatch` 全量 + Windows Jenkins；无 push/PR 快车道、无定时全量、无覆盖率门、无 SBOM |
| 双轨 | `xuexi/NOTES.md` 的 D33/P5-b 等落地多在 V1 兼容线；V2 不导入 V1，部分能力有独立实现或缺口 |
| 在途 | 审批档位 manual/auto/full（`v0075` + settings/UI/18 个测试）属发布后原会话，未提交、无全量；不并入 1.0.x |

## 3. 三条轨道与版本列车

| 版本 | 时间窗（相对 D0） | 范围 | 发布门 |
|---|---|---|---|
| 1.0.1 | D0–W2 | 1.0.0 证据回填、口径统一、文档/计数器修复、flaky 第一批、发布一致性门；不改业务行为 | 定向回归 + 包检查 + 所有者签收；复用 1.0.0 候选证据并登记差异 |
| 1.1.0 | W3–W12 | 审批档位、外部平台与真实能力、测试分层/CI、性能 SLO、安全供应链、真实 Agent E2E、KERNEL-EVAL 288、技能种子、发布自动化 | 分段全量 0 失败 + 8/8 + 性能门 + E2E + 24h（或所有者书面豁免并登记） |
| 1.2.0 | W13–W24 | 架构拆分、V1 冻结/迁移、数据治理、插件 SDK/MCP 目录、渠道适配、i18n 决策、视觉回归 | 架构 ratchet + strict 849 + 文档门 + 数据演练 |
| 2.0.0 | 决策门 | V1 移除、API 稳定化、插件 SDK v1、可能的破坏性迁移 | 所有者评审 + 迁移指南 + 兼容期 |

## 4. 公共 API、Schema 与数据流变更

- **公共 API**：settings 增加 `approval_mode`（`manual|auto|full`，默认 `manual`，向后兼容），不新增端点；OpenAPI `info.version` 与包版本统一并新增契约快照测试与弃用政策；错误码目录化。
- **Schema**：`v2_0075` 为 `settings`/`settings_revisions` 加 `approval_mode` 列与 CHECK；仅加法迁移、`downgrade` 明确拒绝；迁移头断言从 v2_0074 更新到 v2_0075；后续 schema 拆分只改 Python 模块组织，不改表/迁移。
- **审批数据流**：设置页 → `configurations` HTTP → `settings`/`settings_revisions` → `application/engine.py` 审批闸门 → 动作账本/审计；`auto/full` 仍受逐次 permit、隔离边界与审计约束，无人值守默认 deny。
- **证据流**：候选源码 → `v2_candidate_gate.py snapshot` → 分段 JUnit → `assess` → `docs/v/evidence/*.json` → [releases.json](releases.json) → `STATUS.md`；发布证据含 tag/commit/wheel/sdist/依赖 SHA-256 与打包链。
- **指标流**：perf/coverage/code-health/doc-metrics 输出 JSON → 月度汇总；OTel trace_id/span_id 贯穿日志与动作账本。
- **发布流**：tag/commit → build wheel/sdist/依赖 → checksums → package-evidence → evidence JSON → Gitee Release → GitHub 镜像同 SHA 回读。
- **不变式**：单一 `omni.db` 为业务真值；V2 不导入 V1；不新增状态库；不引入 UI 构建器；缺条件时不做“假通过”。

## 5. 工作流与任务

优先级：P0 = 1.0.x/发布正确性；P1 = 1.1.0；P2 = 1.2.0/持续。

### W0 发布收口与口径治理（P0，B001 进行中）

| ID | 任务 | 改动位置 | 验收 |
|---|---|---|---|
| OPT-00.1 | 1.0.0 发布证据回填 | `docs/v/evidence/release-1.0.0-2026-12-11.json`、`docs/v/releases.json` | 证据与产物 SHA/尺寸一致；注册表可被检查器解析 |
| OPT-00.2 | 发布一致性门 | `scripts/check_release_consistency.py`、`agent/tests/test_release_consistency.py` | tag/commit/tree/版本/CHANGELOG/README/STATUS/证据/产物一致；负例失败 |
| OPT-00.3 | 状态口径统一 | `docs/v/HANDOFF.md`、`docs/v/tasks.json`、`docs/v/STATUS.md`、`ACCEPTANCE.md` | 无“已发布/未就绪”矛盾；`task_status.py --check` 通过 |
| OPT-00.4 | 1.0.1 文档/证据补丁 | 干净 worktree；`v2_candidate_gate.py snapshot/assess`、`check_package.py`、`check_v2_installation.py`；tag `v1.0.1` | 8/8、51 资源、隔离安装 verified、1.0.1 evidence 入库 |
| OPT-00.5 | 版本串与计数器 | `adapters/http.py`、根 `pyproject.toml`、`scripts/doc_metrics.py` | 版本策略文档化；计数自动生成；`--check` 通过 |
| OPT-00.6 | flaky 第一批 | UI/UIA/OWA HTTP 测试 | 重复 3 次记录；修 top 3；其余 `flaky` 标记并登记 |

### W1 外部平台与真实能力验收（P0/P1，W3–W12）

| ID | 任务 | 入口/脚本 | 验收 |
|---|---|---|---|
| OPT-01.1 | HOST-03 干净 Windows 系统级服务 | `scripts/install_v2.py`、服务 capture/plan/apply | 干净 VM + 管理员；注册/就绪/读回/停止/重启/注销/保留数据/清理无残留 |
| OPT-01.2 | HOST-06/07/08 Linux 原生 | `agent/scripts/accept_linux_desktop.py`、`accept_linux_portal.py`、systemd user service | logind X11、Wayland+portal、用户服务回执 |
| OPT-01.3 | HOST-09/10/AUTH-05 容器 | `deploy/v2/Dockerfile`、`scripts/check_v2_container.py` | 镜像 ID、非 root、只读根、network none、卷持久化、优雅退出 |
| OPT-01.4 | MODEL/BIZ/WEB-10/E2E 真实能力 | `agent/scripts/eval_kernel*.py`、验收清单 | 授权账号/设备/模型/预算；回执含终态、读回、清理；缺项保持 env-blocked |
| OPT-01.5 | DEV-08 双机配对 | `omni-paired-runner/1`、配对/轮换/撤销 | Windows↔Mac 真实执行；断连重连不重复写入 |
| OPT-01.6 | PKG 签名/公证 | Authenticode、Developer ID、spctl/verify | 签名产物 + 干净机 Gatekeeper 回执 |
| OPT-01.7 | SOAK 24h | `scripts/v2_soak.py` | 86,400 秒连续窗口、0 失败/未知、报告归档 |

### W2 质量体系（P1，W3–W10）

| ID | 任务 | 改动位置 | 验收 |
|---|---|---|---|
| OPT-02.1 | 测试分层与标记 | `agent/pyproject.toml`、`scripts/test_tiers.py`、`TESTING.md` | fast/contract/integration/e2e/native/browser 六层；无未归类测试 |
| OPT-02.2 | 快车道 CI | `scripts/ci_fast.py`、`.github/workflows/v2.yml` | <10 分钟：ruff/format/pyright strict/import 守卫/核心 fast 子集 |
| OPT-02.3 | 夜间/周度全量 | workflow `schedule` + `scripts/ci_v2.py` | 三 OS JUnit 工件；趋势 JSON |
| OPT-02.4 | flaky 治理 | `scripts/flake_report.py`、`flaky` 标记 | 周度报告；flaky 率 <1%→<0.5%；不静默 skip |
| OPT-02.5 | 覆盖率基线 | `scripts/coverage_report.py` | 基线 JSON；1.1 core ≥80%、整体 ≥70% |
| OPT-02.6 | 套件提速 | fixtures/DB 模板/惰性导入 | 4 worker 全量 ≤45 分钟 |
| OPT-02.7 | OpenAPI 契约测试 | `agent/tests/v2/http/test_v2_openapi_contract.py` | 250 paths/308 ops 快照；破坏性变更失败 |

### W3 架构与代码健康（P1/P2，W5–W20）

| ID | 任务 | 改动位置 | 验收 |
|---|---|---|---|
| OPT-03.1 | schema 拆分 | `persistence/schema.py`（4,285 行）→ `schema/` 分包 | 表数 182、迁移头不变、专项通过 |
| OPT-03.2 | engine 拆分 | `application/engine.py`（2,250 行）→ `engine/` 阶段模块 | 行为不变；受影响专项全绿 |
| OPT-03.3 | ports/repository 拆分 | `application/ports.py`、`persistence/repository.py` | 导入图无环；调用方通过 |
| OPT-03.4 | 代码健康 ratchet | `scripts/code_health.py` + 基线 | 文件 ≤2,000（例外清单）、函数 ≤300、CC ≤20、无新增 TODO、无导入环 |
| OPT-03.5 | V1/V2 收口 | `ARCHITECTURE.md` §3、V1 冻结说明 | V1 仅 bugfix；V1-only 清单与迁移/延期决定；2.0 移除门 |
| OPT-03.6 | 类型覆盖 | `pyrightconfig.strict.json` | 522→700（1.1）→849（1.2）；0/0 |
| OPT-03.7 | API 稳定 | OpenAPI 版本、弃用政策、错误码目录 | 契约测试 + 政策文档 |

### W4 性能、容量与可观测性（P1，W5–W14）

| ID | 任务 | 改动位置 | 验收 |
|---|---|---|---|
| OPT-04.1 | SLO + 性能门 | `scripts/perf_gate.py` + evidence JSON | 冷/热启动、首字节、API p50/p95、SSE、RSS、句柄、优雅停止；固定负载 |
| OPT-04.2 | 数据库性能 | 查询计划、索引审计、分页上限、WAL/vacuum、保留策略 | 1 万/10 万级数据 p95 目标；无全表扫描回归 |
| OPT-04.3 | 前端性能 | `WorkWeb/ui/app.js`、`index.html`、`api.js` | 页面切换/DOM/内存预算；10k 日志/5k 审计/1k 事件可渲染 |
| OPT-04.4 | OWA 并发/成本 | `application/omniweave.py`、邮箱/产物仓储 | 吞吐、租约竞争、单 Ticket 成本；预算上限生效 |
| OPT-04.5 | 资源回收 | 进程/句柄/线程/临时文件 | 24h 无泄漏；取消/停止后清理 |
| OPT-04.6 | 可观测性 | `adapters/diagnostics.py`、metrics 端点/OTel span | trace_id 贯穿回合/工具/派发；结构化日志；WorkWeb 诊断页 |

### W5 安全与可靠性（P0/P1，W3–W14）

| ID | 任务 | 改动位置 | 验收 |
|---|---|---|---|
| OPT-05.1 | 审批矩阵 | `domain/settings.py`、`engine.py`、`configuration-page.js` | manual/auto/full × SAFE/CONFIRM/DANGEROUS × 无人值守；默认 manual；审计/隔离不绕过 |
| OPT-05.2 | 隔离实证 | 容器后端、permit/TOCTOU | 真实读写/网络/资源限额；撤权/过期拒绝；fail-closed |
| OPT-05.3 | 供应链 | SBOM（CycloneDX）、pip-audit/osv、pin 政策、构建来源 | 0 high/critical；每次发布附 SBOM；签名 |
| OPT-05.4 | 密钥/隐私 | `scripts/audit_sensitive.py`、脱敏、诊断包 | 日志/URL/证据无密钥；诊断包脱敏测试 |
| OPT-05.5 | 负向测试 | CSRF/Origin/Host/路径穿越/SSRF/重放/审批绕过 | 套件全绿；威胁模型文档更新 |
| OPT-05.6 | 混沌/DR | kill -9、DB 锁、磁盘满、时钟跳变、断网、备份恢复 | 混沌套件通过；季度恢复演练记录 |

### W6 Agent 能力与对标（P1/P2，W5–W20）

| ID | 任务 | 改动位置 | 验收 |
|---|---|---|---|
| OPT-06.1 | KERNEL-EVAL 288 | `agent/scripts/eval_kernel*.py`；补 recovery/delegation/learning 99 份 | 288/288；评分报告；CI 下界 ≥−5pp、token ≤Hermes 120% |
| OPT-06.2 | 工具发现回归 | `runtime_tools.py`/engine | 候选 0/12 → ≥基线 12/12 |
| OPT-06.3 | 技能种子 | `skills/` 3→10；技能 linter | QQ/B站/ADB/桌面/终端/浏览器等种子；linter 进快车道 |
| OPT-06.4 | Provider 目录 | 模型预设/能力声明/回退链/费用面板 | 目录化；真实端点核验；费用可见 |
| OPT-06.5 | 渠道 SDK + 1 适配 | 新渠道适配（飞书/企业微信/邮件择一） | 审批、fail-closed、重连测试 |
| OPT-06.6 | 记忆质量 | 衰减/评分/锚定/后台评审 | 固定评测集；回归门 |
| OPT-06.7 | OWA 能力 | profiles/plan/recovery/成本上限 | 场景套件；成本上限生效 |

### W7 产品与 UI/UX（P1，W5–W16）

| ID | 任务 | 改动位置 | 验收 |
|---|---|---|---|
| OPT-07.1 | 真实 Agent E2E | 配置测试模型 + OWA | 调度/审批/停止/多 Worker 依赖/失败恢复全通过 |
| OPT-07.2 | 真机与读屏 | NVDA/VoiceOver、390/430 | 检查清单通过；安全区/抽屉/审批播报 |
| OPT-07.3 | 大数据 UI | WorkWeb | 10k 日志/5k 审计/1k Worker 事件/100 任务；内存/DOM 预算 |
| OPT-07.4 | 视觉回归 | Playwright 截图（本机） | 4 视口 × 2 主题基线；差异报告；截图不入库 |
| OPT-07.5 | 引导/空错态 | WorkWeb | 首用引导；空/加载/错误/成功四态文案审计 |
| OPT-07.6 | i18n 决策 | 决策文档 | 英文 UI 或仅英文文档；若做则字符串抽取 |

### W8 文档、DX、发布工程与生态（P2，持续）

| ID | 任务 | 改动位置 | 验收 |
|---|---|---|---|
| OPT-08.1 | 文档指标与门 | `scripts/doc_metrics.py`、链接/陈旧引用检查 | 计数自动生成；0 断链；索引/STATUS/feature `--check` 全绿 |
| OPT-08.2 | 文档收敛 | `docs/v` 索引、归档历史 | 300 文件→精选索引 + 归档；新人 10 分钟上手 |
| OPT-08.3 | DX | `scripts/dev.ps1`、pre-commit、任务模板 | lint/type/test 分层命令；提交模板 |
| OPT-08.4 | 发布自动化 | `scripts/release.py` | 冻结→构建→签名→校验→证据→闸门→发布一条命令 |
| OPT-08.5 | 分支/远端治理 | 分支策略、worktree 清理、SHA 校验脚本 | 只保留 v1/v2/master + 短名任务分支；镜像 SHA 一致 |
| OPT-08.6 | 插件 SDK/MCP 目录 | 扩展 API、示例插件、MCP 目录 | SDK 文档 + 示例 + 安装/验证测试 |

### W9 数据与隐私治理（P2，W13–W24）

| ID | 任务 | 改动位置 | 验收 |
|---|---|---|---|
| OPT-09.1 | schema 归属/迁移 lint | 新迁移 linter | 单头、命名、破坏性变更需备份 |
| OPT-09.2 | 保留/擦除/导出 | 既有 retention/erasure/export | 端到端测试；审计可回查 |
| OPT-09.3 | 备份加密/DR | 备份/恢复 | 季度演练；RPO/RTO 记录 |
| OPT-09.4 | PII 分类 | 数据地图 | 脱敏测试；诊断包不泄密 |

## 6. 迭代节奏

双周批次（B001 起）、月度候选、季度发布；WIP 限制与单写者规则、DoD、证据与发布门见 [迭代治理](ITERATION_GOVERNANCE.md)。

## 7. KPI

| 指标 | 现状 | 1.0.1 | 1.1.0 | 1.2.0 | 度量 |
|---|---:|---:|---:|---:|---|
| 192 台账 env-blocked | 30 | 30 | ≤10 | ≤5 | `release-ledger-*.csv` |
| 分段全量时长（4 worker） | ~76 分钟 | ≤76 | ≤45 | ≤40 | JUnit 起止 |
| flaky 率 | 历史单份 4/9,495；UI+OWA 3×112 全过/0 flaky | 修 top 3 | <1% | <0.5% | `flake_report.py` |
| 严格 Pyright 文件 | 522/848（61.56%） | 522 | 700 | 849 | `pyrightconfig.strict.json` |
| >2,000 行文件 | 2（schema/engine） | 2 | 0（例外登记） | 0 | `code_health.py` |
| 进程就绪 p50（spawn→ready） | 2,156 ms | ≤2,500 | ≤2,000 | ≤1,500 | `perf_gate.py` |
| health p95 / 首字节 p95 | 16 / 31 ms | ≤50 / ≤100 | ≤40 / ≤80 | ≤30 / ≤60 | `perf_gate.py` |
| 优雅停止 p50 | 234 ms | ≤500 | ≤500 | ≤500 | `perf_gate.py` |
| RSS | 148.6 MB | ≤170 | ≤160 | ≤150 | `perf_gate.py` |
| 文档漂移 | 5 处已知 | 0 | 0 | 0 | `doc_metrics.py --check` |
| 发布证据完整率 | 0/1（1.0.0 缺） | 1/1 | 1/1 | 1/1 | `check_release_consistency.py` |
| KERNEL-EVAL | 189/288 | 189 | 288 | 288 | `eval_kernel.py score` |
| 技能种子 | 10 | 10 | 10 | 12 | `skills/` 计数 |
| 覆盖率 | 全量 overall 85.63% / core 90.42%（4 worker，83 分钟）；范围化子集 18.92% | 全量基线已建 | core ≥80%、整体 ≥70% 已达成 | 维持 ≥core 85% | `coverage_full.py` / `coverage_report.py` |
| 快车道 CI | 无 | <10 分钟 | <10 分钟 | <8 分钟 | workflow 计时 |

> 历史“冷启动 p50 780.6 ms”是实例构造口径，与 `perf_gate.py` 的“进程 spawn → /health/ready”口径不同，不直接比较；两套口径分别保留在历史证据与本基线中。

## 7.1 1.1.0 首批进展（B002 起）

- [x] W2.1 测试分层：`scripts/test_tiers.py`（fast/unit/contract/integration/browser/native/e2e，全量测试文件恰好归一层；`--check` 防漏分类）
- [x] W4.2 数据库基线：`scripts/db_perf.py`（干净 HEAD 导出初始化临时 home：193 表/263 索引/354 触发器/4.62 MB/init 6.2–6.8 s/head v2_0075/integrity ok）
- [x] W5.3 供应链：`scripts/supply_chain.py` 生成 CycloneDX 1.5 SBOM（130 包）并校验已安装 116 包与 `uv.lock` 一致；基线 `index/supply-chain.json`
- [x] W6.3 技能种子：新增 `qq-messaging`、`bilibili-research`、`android-device`、`desktop-control`、`terminal-session`、`memory-curation`、`workweb-review`（种子 3→10，全部通过 linter 校验）
- [x] W1 环境诊断回执：`scripts/env_probe.py` + `evidence/env-probe-2026-12-14.json`（pass 5 / unavailable 1 / env-blocked 2：WSL2 内核 6.18.33.2 + WSLg X11 可用、Chromium 可用，但无 systemd/logind 与桌面 portal 后端；Docker 引擎不可达，模型端点与签名证书缺失，均附复跑命令）
- [x] W4.3 前端首屏基线：`scripts/frontend_perf.py`（干净 HEAD 实例 + Chromium：load 359–375 ms、DOM 2,358、heap 2.1 MB、0 page errors；基线 `index/frontend-baseline.json`）
- [x] W4.6 可观测性首步：`scripts/observability_check.py` 只读审计（临时干净 HEAD 实例验证 metrics 5 键、logs 结构化字段、诊断包 3 条目且不含 owner token、安全头与 X-Request-ID；基线 `index/observability-baseline.json`）；span 导出与 metrics 趋势导出留后续批次
- [x] W6.4 Provider 目录首步：`scripts/provider_catalog.py`（Node 导入 WorkWeb 预设，校验 9 供应商/34 模型、供应商内模型 ID 唯一、ctx>out>0、名称/base/ref 完整；`opencode-go` 复用一线模型 ID 记入 `shared_model_ids` 而非报错；基线 `index/provider-catalog.json`，digest `89851b5b…`）
- [x] W4.2 查询级索引门：`db_perf.py` 对 sessions/messages/runs/model_calls/settings 五类代表查询做 `EXPLAIN QUERY PLAN`，拒绝全表扫描与缺失索引（基线 `index/db-baseline.json`）
- [x] W5.4 密钥扫描门：`scripts/secret_scan.py` 扫描 1,023 个跟踪代码/配置文件、8 条高信号规则（私钥/AWS/OpenAI/GitHub/Slack/Google/B站 Cookie），报告只含前缀、0 findings，命中基线 `index/secret-scan.json`；合成 canary 文件登记 allowlist
- [x] W7.2/W7.4 自动化部分：`scripts/ui_audit.py` 在干净 HEAD 实例上跑 4 视口 × 3 主题（1440/1024/760/390 × dark/light/celadon），检查横向溢出、可访问名称、图片 alt、空态容器（≥5 个，可见空态必须有说明文案）与未捕获 pageerror；基线 `index/ui-audit-baseline.json`（12 组合、0 问题），截图为本机 `output/`；真机读屏与像素级视觉回归仍待外部条件
- [x] 基础设施探测：干净 worktree（`D:/xm/omni-clean`）用主 `.venv` + `PYTHONPATH` 可正确导入并跑测试；同时发现 HEAD 干净检出 `project_index --check` 过期（1.0.0 发布提交改版本号未再生索引），回执 `evidence/clean-worktree-probe-2026-12-14.json`；agent/src 改动待他人提交统一再生索引后再并入
- [x] W1 Linux/WSLg 取证：WSL2 Ubuntu 24.04 内 `pip install -e` 干净 worktree 成功，CLI 帮助与 `init`（schema v2_0074、193 表）通过；WSLg `DISPLAY=:0`/`wayland-0` 可用，安装 python-xlib+dbus-next 后 `accept_linux_desktop.py` X11 只读采样仍返回 `desktop_session_unverified`（无 logind/XDG 会话，capture/foreground 适配未实现），cleanup 通过；进一步安装 xdg-desktop-portal 1.18.4 + gtk 后端后 `accept_linux_portal.py` 同样返回 `desktop_session_unverified`、未读像素/未开 PipeWire、cleanup 通过；回执 `evidence/linux-wsl-desktop-sample-2026-12-14.json`，正式 HOST-06/07 验收仍待真实 Linux 桌面会话
- [x] W2.5 覆盖率基线（范围化）：新增 dev 依赖 `coverage 7.18.0` 与 `scripts/coverage_report.py`，固定 7 个代表性离线测试文件 + branch 覆盖 `agent/src/omni`；基线 `index/coverage-baseline.json` 当前 **18.92%（20,495/92,847 行，849 文件）**，`--check` 重跑约 184 秒并拒绝 >1pp 回退；top missing 为 workers/main.py、memory/skills.py 等
- [x] W2.5 全量覆盖率（4 worker）：新增 `pytest-cov 7.1.0` 与 `scripts/coverage_full.py`；9,617 项 / 4,986.5 秒（约 83 分钟）/ 7 失败 / 28 跳过，**overall 85.63%（78,514/91,685 行，779 文件）、core（domain+application+core）90.42%（21,643/23,936 行，180 文件）**；7 失败均不归因于已提交 HEAD（3 项 UI 负载 flaky 串行通过、2 项由他人未提交 approval-mode 改动导致且干净 worktree 通过、1 项 supply-chain 基线过期已再生、1 项 Windows UIA 环境限制）；回执 `evidence/coverage-full-2026-12-14.json`，`coverage_full --check --no-run` 进快车道，全量长跑留发布/周期步骤
- [x] W2.6 套件耗时画像：`scripts/suite_speed.py` 从全量 JUnit 生成 `index/suite-speed.json`——9,617 项、逐项累计 19,567 秒（≈5.4 小时串行）、4 worker 墙钟 4,986.5 秒；分组 v2/ui 7,347 秒（37.5%）、v2/core 4,038 秒、integrations 2,154 秒、http 2,047 秒、top-level 1,731 秒、platforms 1,004 秒、operations 1,241 秒；最慢单测 88.6 秒（history pages export/erasure），UI「summary/erasure」8 个视口/主题组合各 70–76 秒；`--check` 拒绝 >240 秒单测与超过基线 150% 的整轮时长
- [x] W4.6 span 导出：`omni/adapters/tracing.py` 提供显式选择加入的 JSONL 导出（`OMNI_TRACE_FILE`），仅输出 allowlist 低基数属性（omni.outcome/error.type/http.*/request.id），不写提示词、工具参数、token；`Observation` 安装 SimpleSpanProcessor，进程关闭时随 TracerProvider shutdown；`scripts/spans_check.py` 在干净 HEAD 临时实例上跑一次不可达模型的 turn 并校验 `agent.turn` span、ID 形状与 canary 不泄漏
- [x] W4.6 metrics 趋势：`scripts/metrics_trend.py` 8 个样本（1.5 秒间隔）采样 `/api/v1/system/metrics`，验证直方图计数单调不减、`request/ok` 每样本增长、`dropped=0`、series 集合稳定；基线 `index/metrics-trend-baseline.json`（request_growth=14，数据库读写计数同增），`--check --no-run` 进快车道
- [x] W6.2 tool-discovery 中文支持：`discover()` 分词从单一 `\w+` 改为「拉丁词 + CJK 整段 + CJK bigram」，中文/混中英查询可命中工具名与描述（如「帮我搜索哔哩哔哩视频」→ `bilibili_search`）；新增 2 项确定性回归，routing 相关调用方 384 项通过
- [x] W2.5 干净 worktree 全量复核：`D:/xm/omni-clean`（44c06291）4 worker 9,617 项/5,211.3 秒/6 失败/28 跳过，overall 85.63%、core 90.43%，与共享脏树基线一致（差异 <0.01pp）；6 失败：3 项 UI 负载 flaky（串行通过）、2 项为跨工作树生成物基线差异（doc-metrics/supply-chain，主工作树通过）、1 项 Windows UIA 环境；0 项归因已提交 HEAD，回执已并入 `evidence/coverage-full-2026-12-14.json`
- [x] W4.5 资源回收：`scripts/resource_soak.py` 8 轮启停干净 HEAD 实例，记录 RSS/句柄/线程、就绪与停止时间、端口释放；基线 `index/resource-baseline.json`（RSS -11.9 MB、句柄 +8、线程 0、就绪最慢 5.9 秒、端口全部释放、停止最慢 312 ms）；`--check --no-run` 进快车道，阈值 RSS≤40 MB、句柄≤20、线程≤10、就绪≤6 秒
- [x] W3.6 严格类型覆盖清单：`scripts/type_coverage.py` 解析 strict include 与跟踪源码，基线 `index/type-coverage.json`——**522/848 文件（61.56%）**；未覆盖集中 tools 88/88、channels 44/44、system 41/41、memory 40/40、adapters 39/373、core 16/16；ratchet 拒绝文件数/百分比回退与 include 指向缺失文件，已进快车道；扩到 700/849 仍需逐模块补类型（待索引解冻后）
- [x] W5.6 灾难恢复演练：`scripts/dr_drill.py` 在干净 HEAD 导出上完成 init→backup→restore→doctor→损坏库识别，基线 `index/dr-baseline.json`（schema v2_0074；init 6.7s/备份 2.9s/恢复 1.6s/doctor 1.5s/损坏识别 1.4s；restore 不还原凭据、工作隔离；损坏库 exit 1 且为业务错误、无 traceback）；`--check --no-run` 进快车道，阈值总耗时 ≤120 秒
- [x] 解冻 approval-mode：接管原会话在途改动（所有者批准），修复旧归档 UI 缺 approval_mode 的 PUT 兼容与 v2_0022 中断迁移测试的 pinned-schema 种子；提交 `d0fd9da7`（31 文件，相关 139 项通过），随后统一再生索引与生成物基线（`44570b7e`；干净检出 `project_index/doc_metrics/supply_chain --check` 全通）
- [x] 分支推送：`opt-b001` 已推送到 Gitee 与 GitHub，同 SHA `af0222b4`（29→31 提交后）；修复 supply-chain 基线跨检出 CRLF 差异（LF 归一化哈希，`af0222b4`）
- [x] filelock CVE 修复（owner 批准修复）：先验证 override 到 4.5.3 因 litellm 旧元数据导致候选 `pip check` 失败，最终**升级 litellm 1.106.4→1.113.4**（允许 `filelock<5`）并移除 override；gateway/retrieval 61 项通过、**候选隔离安装 verified=true**；`pip-audit --no-deps` 复核 **109 依赖 0 漏洞**（回执 dependency-audit-2026-12-14.json）
- [x] 1.1.0 候选冻结：`agent/src/omni` 版本 1.1.0 + CHANGELOG/README 候选段；wheel `0345209…`（2,929,329 B）、sdist `21b8486…`、99 wheels 依赖包 `483c079…`；候选 commit `8c7ec4d8`/源码指纹 `b819af24…`（2040 文件）；`check_package` 51 资源、隔离安装 verified；回执 candidate-1.1.0-2026-12-14.json
- [x] 1.1.0 本地重放与升级演练：remaining `-n 4` 9,620 项/9,589 passed/3 UI 负载 flaky（串行全过）/28 skipped，native 11/12（capture 需交互桌面）；1.0.0（tag 重建）→1.1.0 switch + 显式 migrate v2_0074→v2_0075、doctor integrity/agents 保留、rollback 被正确拒绝需备份恢复、uninstall data_kept；回执 upgrade-1.0.0-to-1.1.0-2026-12-14.json
- [x] 24h 候选采样启动：隔离安装 1.1.0 候选（wheel 0345209…、schema v2_0075、实例 c098fc15…）在回环 8771 上由 `v2_soak` 每 60 秒采样；前 11 样本全部 ok（RSS 141–146 MB、线程 ≤17、描述符 ≤417、失败/未知模型调用 0、哈希链连续），进度回执 `evidence/v2-soak-progress-2026-12-14.json`；完成 24h 窗口后跑 `report`
- [x] 1.1.0 Owner 运行手册：`RELEASE_1.1_OWNER_RUNBOOK.md` 固化候选产物哈希、交互桌面 native+remaining 与 manifest/assess 步骤、24h 采样续采/report 命令、官方 1.0.0 工件重放要求、外部资源清单与提交前自检；当前 24h 采样 27 样本/failed_samples=0、唯一 blocker `duration_below_24h`
- [x] W5.3 依赖漏洞审计（网络取证）：`pip-audit 2.10.1` 审计 runtime+dev 导出，41 漏洞/2 包 → 升级 OpenTelemetry 1.45.1→1.45.2（api/sdk/semconv）后 40 漏洞/1 包；剩余 `filelock 3.32.7` 40 项因 `litellm==1.106.4` 要求 `<4.0` 无法安装修复版，登记为已接受风险并留上游升级/override-dependencies 决策；回执 `evidence/dependency-audit-2026-12-14.json`
- [x] W6.2 确定性补强：新增 9 项 `discover`/`tool_window`/`select_tools` 边界回归；KERNEL-EVAL 的 tool-discovery 0/12 属模型行为差异，需带计量复跑定位，不在无模型条件下冒充已修复
- [x] W2.7 OpenAPI 契约快照：250 paths / 308 operations、指纹 `55a4964c…`、`info.version=2.0.0-alpha`、10 条关键路径；任何增删改需同步 WorkWeb API 映射与本快照
- [x] W5.5 V2 HTTP 边界负向测试：跨源读写拒绝且无副作用、`null` Origin 拒绝、同源允许、未认证关联错误、CSP/nosniff/no-store 安全头、未知路由不泄漏内部细节（6 项）
- [ ] W2.1 覆盖率基线：`coverage` 依赖离线不可用（不在 uv 缓存），待联网 `uv add --dev coverage` 后补 `coverage_report.py`
- [ ] W1 环境诊断回执、W4 前端性能、W5 负向测试与依赖审计、W6 tool-discovery 回归/provider 目录、W7 真实 E2E 待后续批次

## 8. B001 首批清单（D0–W2）

- [x] 1.0.0 发布证据回填（`release-1.0.0-2026-12-11.json`）
- [x] 发布注册表（`releases.json`）与一致性检查器（`check_release_consistency.py` + 测试）
- [x] 状态口径统一（tasks.json / HANDOFF / STATUS / ACCEPTANCE）
- [x] 代码健康 ratchet（`code_health.py` + 基线 `index/code-health.json`）
- [x] 文档指标（`doc_metrics.py` + 基线 `index/doc-metrics.json`）
- [x] 快车道 CI（`ci_fast.py` + workflow push/PR；本机实测 40.4 秒）
- [x] 性能基线门（`perf_gate.py` + 基线 `index/perf-baseline.json`；本机进程就绪 2,156 ms、health p95 16 ms、首字节 p95 31 ms、RSS 148.6 MB、优雅停止 234 ms）
- [x] KERNEL-EVAL 缺口准备（288 个隔离 job 已生成；回执 `evidence/kernel-eval-prepare-2026-12-14.json`，待授权模型 collect/score）
- [x] flaky 第一批（UI + OWA HTTP 各 3 次重复运行：112 项 ×3 全过、0 flaky，单轮 850–883 秒；回执 `evidence/flaky-ui-owa-2026-12-14.json`；UIA 重复待隔离桌面会话；`flake_report.py` 已交付）
- [ ] 1.0.1 文档/证据补丁候选（待所有者决定；证据回填与口径统一已入库，不改变 1.0.0 版本与产物时默认不做）
- [ ] 审批档位收口由原会话提交（本计划不覆盖其未提交改动）

## 9. 风险、假设与不做

**风险与缓解**

| 风险 | 影响 | 缓解 |
|---|---|---|
| 外部账号/设备/证书/模型不可用 | 30 项 env-blocked 无法关闭 | 保留 env-blocked 与复跑命令；离线替身只标 synthetic；不伪造回执 |
| 大文件拆分引入回归 | 核心链路风险 | 一批一个模块、纯搬迁不改行为、黄金测试与调用方专项、回滚分支 |
| 审批 auto/full 误用 | 安全边界 | 默认 manual、显式开启、逐次 permit、审计/隔离不可绕过、负向测试 |
| 重新冻结使证据失效 | 发布证据断裂 | 证据失效矩阵；只对受影响项重取；候选 manifest 单写者 |
| 测试套件 flaky/耗时 | 开发节奏 | 分层、快车道、夜间全量、隔离标记、周度复盘 |
| 双设备/多会话冲突 | 合并丢失 | 单写者、短名分支、合入前核对 tip 与差异、保留在途改动 |
| 依赖升级风险 | 环境不稳 | 月度评审、精确 pin、离线锁、升级前后专项与包检查 |
| 容量不足 | 计划延期 | WIP 限制、双周批次、按“可先写”拆任务、外部阻塞时转向 |

**假设**：产品保持本地优先、单所有者、中文优先、无 SaaS、无 UI 构建器、单一 `omni.db`；团队约 1–1.5 FTE + Agent；外部条件可能长期缺失；1.0.1 不新增 24h；minor/major 按 24h 或所有者书面豁免；V1 在 2.0 前只修 bug。

**不做**：多租户/SaaS、公开注册、营销站、移动原生 App；更换 UI 技术栈或新增第二套色板/断点/弹窗；更换数据库引擎或新增状态库；为对齐 Hermes 盲目扩张渠道/工具；把环境阻断项写成通过、静默跳过、放宽断言、缩短被测超时。

## 10. 需要所有者决定的事项

最新发布门缺口与决策清单见 [1.1.0 发布门状态与缺口](RELEASE_1.1_GATE_GAPS.md)。摘要：

1. 1.0.1 是否限定为“文档/证据补丁”（建议是；审批档位进 1.1.0）。
2. 补丁版是否沿用 24h 采样，或允许书面豁免（建议仅文档补丁豁免）。
3. 外部资源（干净 Windows VM、Linux 桌面、容器引擎、真实账号/设备、模型预算、签名证书）何时可用。
4. 是否投入英文 UI/i18n（建议 1.2 先做英文文档）。
5. V1 是否在 2.0 移除（建议是，先冻结 + 迁移清单）。
6. 团队实际容量与双周批次是否可行。

## 11. 文档与交付落点

- 新文档：本页、[迭代治理](ITERATION_GOVERNANCE.md)、[发布注册表](releases.json)、[1.0.0 发布回执](evidence/release-1.0.0-2026-12-11.json)。
- 更新：`tasks.json`（OPT-00..09）、`STATUS.md`（再生）、`HANDOFF.md`、`ACCEPTANCE.md`、`README.md`、`CHANGELOG.md`、`TESTING.md`（分层后）。
- 新脚本：`check_release_consistency.py`（已交付）、`doc_metrics.py`、`code_health.py`、`perf_gate.py`、`ci_fast.py`、`flake_report.py`、`coverage_report.py`、`release.py`、`test_tiers.py`。
