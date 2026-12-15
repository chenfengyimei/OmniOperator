# 文档入口与权威索引

> 2026-12-15 建立（随 ROADMAP 月度例审更新）。目标：让新会话/新接手者在 10 分钟内找对入口，知道哪些是**当前权威**、哪些是**历史记录**、哪些是**生成物/证据**。
> 链接检查由 `scripts/link_check.py` 覆盖 `docs/v` 与 README；本页新增/删除文档时同步本页与 ROADMAP。

## 10 分钟阅读路径

1. [README.md](../../README.md)（发布/安装/能力入口）
2. [HANDOFF.md](HANDOFF.md) 最上方当前条目（现状、下一步、待 owner 决定）
3. [ROADMAP.md](ROADMAP.md) §0 摘要、§2 基线、§5 收口、§7 版本/批次、§11 决定
4. [STATUS.md](STATUS.md) 与 [tasks.json](tasks.json) 当前任务行（`next` / `evidence`）
5. [ITERATION_GOVERNANCE.md](ITERATION_GOVERNANCE.md)（批次节奏/DoD/证据/CI 策略）
6. 按领域进入下方参考文档；提交前按 [TESTING.md](reference/TESTING.md) 与 [PR 模板](../../.github/pull_request_template.md) 执行

## 计划、台账与发布

| 文档 | 角色 |
|---|---|
| [ROADMAP.md](ROADMAP.md) | 长期总计划（版本列车/程序/任务/KPI/风险/决定）；唯一计划权威 |
| [tasks.json](tasks.json) / [STATUS.md](STATUS.md) | 任务台账与生成状态页（`task_status.py` 再生） |
| [ITERATION_GOVERNANCE.md](ITERATION_GOVERNANCE.md) | 批次节奏、DoD、证据失效、CI 与分支规则 |
| [HANDOFF.md](HANDOFF.md) | 当前会话交接入口（历史条目保留） |
| [ITERATION_LOG_2026-12.md](ITERATION_LOG_2026-12.md) | B001/B002 历史计划与执行记录（不再更新） |
| [RELEASE_1.1_GATE_GAPS.md](RELEASE_1.1_GATE_GAPS.md) / [RELEASE_1.1_OWNER_RUNBOOK.md](RELEASE_1.1_OWNER_RUNBOOK.md) | 1.1.0 发布门缺口与 owner 运行手册 |
| [releases.json](releases.json) | 已发布版本注册表（证据/产物哈希） |
| [reference/ACCEPTANCE.md](reference/ACCEPTANCE.md) | 发布门与证据要求（版本列车以 ROADMAP 为准） |
| [PROJECT_RELEASE_ACCEPTANCE_PLAN.md](PROJECT_RELEASE_ACCEPTANCE_PLAN.md) / [PROJECT_RELEASE_ACCEPTANCE_MATRIX.md](PROJECT_RELEASE_ACCEPTANCE_MATRIX.md) | 验收计划与 192 项矩阵（历史台账；发布时引用） |
| [AGENT_ENGINEERING_PLAN.md](AGENT_ENGINEERING_PLAN.md) | Agent 能力/OWA 演进与“外部等待时如何推进” |

## 架构、内核与合同

| 文档 | 角色 |
|---|---|
| [reference/ARCHITECTURE.md](reference/ARCHITECTURE.md) | 四层架构、组装、依赖方向、设计约束 |
| [reference/KERNEL.md](reference/KERNEL.md) | 统一执行/审批/动作账本/恢复/上下文/预算内核 |
| [reference/OMNIWEAVE.md](reference/OMNIWEAVE.md) | OWA Ticket/Mandate/交付/长作业/Worker 合同 |
| [reference/DATA_MODEL.md](reference/DATA_MODEL.md) | 单库模型、表/索引/迁移/保留/擦除（表数与迁移头以实测为准） |
| [reference/PLUGIN_SYSTEM.md](reference/PLUGIN_SYSTEM.md) / [reference/CAPABILITY_PLUGINS.md](reference/CAPABILITY_PLUGINS.md) | 插件体系与能力插件 |
| [reference/MCP.md](reference/MCP.md) / [reference/EXTENDING.md](reference/EXTENDING.md) | MCP 与扩展/技能开发 |
| [reference/PROMPT_CONTEXT.md](reference/PROMPT_CONTEXT.md) / [reference/RETRIEVAL.md](reference/RETRIEVAL.md) | 提示词/上下文与检索/记忆 |
| [reference/OPERATIONS.md](reference/OPERATIONS.md) / [reference/STORAGE.md](reference/STORAGE.md) / [reference/UPDATES.md](reference/UPDATES.md) / [reference/V2_PACKAGING.md](reference/V2_PACKAGING.md) | 运维、存储、更新、打包 |
| [reference/DATA_PRIVACY_MAP.md](reference/DATA_PRIVACY_MAP.md) | 数据/隐私地图（182 表分类、保留/擦除/导出/备份边界；初版） |
| [reference/REFACTORING.md](reference/REFACTORING.md) / [reference/V2_REFACTOR.md](reference/V2_REFACTOR.md) | 重构约束与历史重构记录 |
| [reference/TESTING.md](reference/TESTING.md) / [reference/UI_QA.md](reference/UI_QA.md) | 测试命令/门禁/基线、UI 验收 |
| [reference/TESTING_HISTORY.md](reference/TESTING_HISTORY.md) | 测试历史测量与 R3 保留/清理阶段记录（历史，不作当前证据） |
| [reference/TYPE_CHECKING.md](reference/TYPE_CHECKING.md) | strict 覆盖范围与历史基线 |
| [reference/WORKWEB_INTEGRATION.md](reference/WORKWEB_INTEGRATION.md) / [WORKWEB_API_MAP.md](WORKWEB_API_MAP.md) | WorkWeb 集成与 API 映射 |

## 设计系统与 UI

| 文档 | 角色 |
|---|---|
| [design/MASTER.md](design/MASTER.md) / [design/PRODUCT.md](design/PRODUCT.md) | 设计总纲与产品界面原则 |
| [design/WORKWEB_UI_STANDARD.md](design/WORKWEB_UI_STANDARD.md) / [design/WORKWEB_UI_COMPONENTS.md](design/WORKWEB_UI_COMPONENTS.md) | WorkWeb 视觉/组件标准 |
| [design/UI_REVIEW.md](design/UI_REVIEW.md) | 视觉/可访问性验收流程（截图仅本机） |
| [reference/UI_DESIGN_SYSTEM.md](reference/UI_DESIGN_SYSTEM.md) | 令牌/组件/主题规范 |
| [design/AGENT_SKILLS.md](design/AGENT_SKILLS.md) | UI/UX 技能安装与调度 |

## 生成物、基线与证据

| 路径 | 说明 |
|---|---|
| [index/project.json](index/project.json) / [index/MODULES.md](index/MODULES.md) | 项目索引（`project_index.py` 再生） |
| [index/doc-metrics.json](index/doc-metrics.json) / [index/type-coverage.json](index/type-coverage.json) / [index/code-health.json](index/code-health.json) / [index/architecture-baseline.json](index/architecture-baseline.json) | 文档/类型/代码健康/架构环基线 |
| [index/db-baseline.json](index/db-baseline.json) / [index/schema-report.json](index/schema-report.json) / [index/migration-baseline.json](index/migration-baseline.json) | 数据库/schema/迁移基线 |
| [index/data-map.json](index/data-map.json) | 表级数据分类（`scripts/data_map.py` 生成；新表未分类即失败） |
| [index/perf-baseline.json](index/perf-baseline.json) / [index/frontend-baseline.json](index/frontend-baseline.json) / [index/resource-baseline.json](index/resource-baseline.json) | 性能/前端/资源基线 |
| [index/coverage-baseline.json](index/coverage-baseline.json) / [index/coverage-full-baseline.json](index/coverage-full-baseline.json) / [index/suite-speed.json](index/suite-speed.json) | 覆盖率与套件画像 |
| `evidence/*.json` | 脱敏回执（候选冻结、预检、升级演练、24h 进度、发布回执、依赖审计等） |
| 本机 `output/`、`temp/`、仓库外私有目录 | 原始 JUnit/日志/截图/依赖包；不入库、不上传 |

## 历史与归档（不作为当前权威）

- 顶层 `MAC-MINI-*`、`OMNIWEAVE-*`、`WORKWEB_BOARD_*`/`WORKWEB_CLOSEOUT_*`/`WORKWEB_DEVELOPMENT_PLAN_*`/`WORKWEB_GIT_CLOSEOUT_*`/`WORKWEB_HANDOFF_PROMPT.md`/`WORKWEB_REMAINING_WORK.md`、`PLUGIN_MIGRATION.md` 等为历史交接/过程记录；与当前计划冲突时以 ROADMAP/STATUS/最新证据为准。
- [OPTIMIZATION_ROADMAP_2026-12.md](OPTIMIZATION_ROADMAP_2026-12.md) 是迁移存根；旧内容在 [ITERATION_LOG_2026-12.md](ITERATION_LOG_2026-12.md)。
- 更早的项目历史在 `docs/temp/`（本地忽略，不入库）。

## 维护规则

- 新增/改名/归档文档：同步本页与引用它的导航；`link_check.py` 必须 0 断链；生成物不手改。
- 权威层级：ROADMAP（计划）→ `reference/` 合同 → `tasks/STATUS/evidence`（事实/回执）→ 历史文档（仅追溯）。
- 月度（每月 15 日）随 ROADMAP 例审核对本页“日期”与权威链接；季度重排时清理重复/过期入口。
