# 数据与隐私地图（初版，2026-12-15）

> 配套机器可读分类：[index/data-map.json](../index/data-map.json)（`scripts/data_map.py --write` 生成，`--check` 入快车道）。
> 表/保留/擦除合同见 [DATA_MODEL.md](DATA_MODEL.md)、[OPERATIONS.md](OPERATIONS.md)、[STORAGE.md](STORAGE.md)；发布验收见 [ACCEPTANCE.md](ACCEPTANCE.md)。本页为**初步分类**，敏感度由所有者/OPT-12.5 评审迭代；分类变更只需改 `data-map.json` 中对应条的 `category`/`sensitivity` 后运行 `--write` 保留覆盖。
> 范围：V2 metadata 182 表（DB 另含 `alembic_version` 与迁移内建表，合计 193 表）；V1 两库不在本图内（2.0 退场）。

## 1. 分类口径

| 类别 | 含义 | 默认敏感度 | 表数 | 典型内容 |
|---|---|---|---|---|
| `personal` | 所有者/人物身份与偏好 | medium | 35 | agents、people、accounts、settings、configurations、memory_entries、reflection_* |
| `content` | 会话/文档/产物/记忆正文等用户内容 | medium | 53 | sessions、messages、runs、objects、summaries、documents、owa_*、media_* |
| `audit` | 动作/审批/审计/保留执行记录 | medium | 22 | actions、approvals、audit、action_reviews、retention_*、maintenance_* |
| `operational` | 调度/投递/路由/平台运行数据 | low | 58 | outbox、delivery_*、model_calls、schedules、terminal_*、paired_runner_*、extensions/mcp/skills |
| `credential` | 凭据引用/授权/会话令牌/租约 | high | 7 | credential_references、credential_operations、auth_sessions、vault、leases、grants |
| `external` | 外部渠道标识与绑定 | medium | 7 | qq_bindings/qq_runs、bilibili_profiles/publications 等 |

说明：分类按 schema 域自动归组，**不等于最终数据保护等级**；`credential` 一律按高敏处理，正文类内容须结合保留/擦除策略与备份加密决策（D-08）。

## 2. 生命周期与入口

| 环节 | 现有机制 | 关键位置/命令 |
|---|---|---|
| 保留期 | 运行/事件/审计/保留批次与目标表；参考发布禁止引用被删数据；摘要 180 天清理等待定项 | `scripts/retention_*`（测试）；[DATA_MODEL.md](DATA_MODEL.md)；OPT-12.3 核清 |
| 端到端演练 | 运行 5 个离线核心套件（80 项，真实 SQLite 临时库）：保留预览、审计/事件/执行清理、人物成长擦除；产出脱敏回执（原始 JUnit 留本机） | `uv run --no-sync python scripts/privacy_drill.py --output docs/v/evidence/privacy-drill-<date>.json`；回执 `evidence/privacy-drill-2026-12-15.json` |
| 擦除 | 记忆遗忘/人物删除、文档擦除任务、来源锚定失效、摘要/投影/向量失效传播；审计与墓碑保留 | `test_v2_persona_growth_erasure.py`、`test_workweb_export_scope.py`、保留/擦除专项 |
| 导出 | 所有者按作用域读取/导出消息与历史；越权与跨 Agent 拒绝 | WorkWeb 导出/擦除范围测试；OPT-12.3 端到端演练 |
| 备份/恢复 | 一致快照、恢复只进新目录、凭据默认不复制；当前备份未静态加密（D-08） | `dr_drill.py`、`rehearse_upgrade.py`；[OPERATIONS.md](OPERATIONS.md)、[UPDATES.md](UPDATES.md) |
| 日志/诊断/回执 | 诊断包脱敏、owner token/密钥不进日志；证据只存脱敏回执与哈希 | `observability_check.py`、`secret_scan.py`、`audit_sensitive.py`；evidence 规则见 [TESTING.md](TESTING.md) |
| 向量/派生 | 派生索引可失效、可重建，不作为删除依据 | `memory_embeddings` 等；[RETRIEVAL.md](RETRIEVAL.md) |

## 3. 已知待定与风险

1. **备份加密**：当前备份含私人记忆且默认不加密（本机私有目录约束）；D-08 待所有者决定是否/如何加密（DPAPI/Keychain/口令）及迁移。
2. **180 天摘要清理**：等待定项；需在 12.3 明确是否自动清理及与擦除/审计的关系。
3. **证据/日志边界**：原始日志/截图/依赖包只在本机私有目录；仓库只存脱敏回执。新增诊断字段或证据格式须过 `observability_check`/`secret_scan`，并登记分类。
4. **分类精度**：当前按 schema 域粗分；个人数据（人物/记忆/文档）与 `content`/`personal` 的精确边界由 12.5 评审；新增表必须先 `data_map.py --write` 才能过快车道。
5. **凭据后端**：`vault`/`credential_*` 为高敏；密钥后端与备份加密联动（18.3/12.4）。

## 4. 维护规则

- 新增/改名表：`uv run --no-sync python scripts/data_map.py --write`（保留已有分类并补齐新表），`--check` 必须通过。
- 调整分类：直接编辑 `docs/v/index/data-map.json` 对应条目，再运行 `--write` 固化；`--check` 校验集合/取值合法。
- 本页与 `data-map.json`、`DATA_MODEL` 的计数以生成物为准；不要手改生成物计数。
