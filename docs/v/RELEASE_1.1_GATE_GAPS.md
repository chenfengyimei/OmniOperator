# 1.1.0 发布门状态与缺口清单

> 2026-12-14 更新。基线：分支 `opt-b001`（自 `c94c9d2b` 起 33 个提交，已推送 Gitee/GitHub 同 SHA）。本页汇总「发布门还差什么、由谁决定」，逐项技术证据与命令见 [优化路线图](OPTIMIZATION_ROADMAP_2026-12.md) 与 [验收标准](reference/ACCEPTANCE.md)。

## 1. 一句话结论

**解冻完成**：原会话的 approval-mode 改动已由本迭代接管并提交（`d0fd9da7`），索引与生成物基线在干净工作树统一再生（`44570b7e`），干净检出 `project_index/doc_metrics/supply_chain --check` 全通；分支已推送 Gitee 与 GitHub；filelock 40 项 CVE 经升级 litellm 1.113.4 修复（filelock 4.5.3 无 override 通过 `pip check`，audit 109 依赖 **0 漏洞**）；1.1.0 候选 wheel/sdist/依赖包已构建，`check_package` 51 资源通过、隔离安装 **verified=true**。
**1.1.0 仍未发布就绪**：冻结候选的分段全量重放、真实能力/原生平台/容器/签名与 24 小时采样尚未完成。24h 采样与手动云端 CI 已获所有者批准，待候选重放后执行。

## 2. 发布门逐项状态

| 发布门（ACCEPTANCE） | 状态 | 证据 / 缺口 |
|---|---|---|
| 干净 worktree 重新冻结候选（源码指纹/wheel/依赖哈希） | **已执行候选构建** | 候选 artifact 回执 `evidence/candidate-1.1.0-2026-12-14.json`：wheel `0345209…`/2,929,329 B、sdist `21b8486…`、依赖包 99 wheels/manifest `483c079…`；源码快照随最终提交登记 |
| 官方 native+remaining 分段全量 0 failed | **待新候选重放** | 1.0.0/164a5398 有 8/8、28/28 回执；approval-mode 相关 139 专项通过，尚未跑新候选分段全量 |
| 闸门 `assess` 8/8、0 blockers | **待重放** | 同上；需 owner 确认 `production_release_ready` |
| `check_package` 51 资源、隔离安装 verified | **已验证（候选）** | `check_package` 51 assets/直接 wheel/隔离导入通过；`check_v2_installation` 在 uv-managed 基础解释器 + 私有目录上 **verified=true** |
| 升级/回滚/保留数据卸载 | **部分** | 1.0.0 与历史候选有回执；approval-mode 迁移（v2_0075，纯加法）需在新候选重跑 |
| 真实能力（模型/账号/设备/媒体） | **阻塞（外部）** | 无授权模型端点、QQ/B站账号、安卓/桌面设备、媒体素材 |
| 原生平台（干净 Windows 系统服务、Linux logind/portal） | **阻塞（外部）** | WSLg 仅得传输/前置证据；无干净 Windows VM、无真实 Linux 桌面会话 |
| 容器（构建/运行/隔离） | **阻塞（外部）** | Docker 引擎不可达；WSL 内未跑容器 |
| 连续 24 小时采样 | **已批准，待执行** | 所有者已批准；计划在冻结 1.1.0 候选上跑 24h（或书面豁免），当前仅有 17.268 小时旧采样 |
| 签名与公证（Authenticode / Developer ID） | **阻塞（外部）** | 无签名证书；`signtool` 缺失 |
| 文档/台账/证据一致性 | **已达成** | 主工作树与干净检出均通过 `check_release_consistency`、`task_status --check`、`doc_metrics --check`、`project_index --check` |
| 快车道与质量门 | **已达成** | `ci_fast.py` 118 项/约 62 秒；覆盖 strict Pyright、ruff/格式、发布一致性、密钥扫描、覆盖率/资源/DR/类型/套件基线 |

## 3. 阻塞项与决策（更新）

| # | 阻塞/决策 | 状态 | 下一步 |
|---|---|---|---|
| 1 | 原会话未提交的 approval-mode 改动 | **已解决**：接管提交 `d0fd9da7`，索引再生 `44570b7e` | 无 |
| 2 | 分支 `opt-b001` 未推送 | **已解决**：Gitee/GitHub 同 SHA `af0222b4`（后续提交继续推送） | 保持同步 |
| 3 | 授权模型端点与预算 | 阻塞（外部） | 提供脱敏 profile、drivers 配置与预算 |
| 4 | QQ/B站账号、安卓/桌面设备、媒体素材 | 阻塞（外部） | 提供隔离测试账号/设备与授权 |
| 5 | 干净 Windows VM、真实 Linux 桌面、容器引擎 | 阻塞（外部） | 提供环境与管理员权限 |
| 6 | Authenticode / Developer ID 证书 | 阻塞（外部） | 提供所有者批准的证书与分发机 |
| 7 | 24 小时连续采样 | **已批准**（owner 2026-12-14） | 冻结候选后安排 24h 窗口或登记豁免 |
| 8 | filelock 3.32.7 的 40 项 CVE | **已解决**：升级 litellm 到 1.113.4（允许 filelock<5），filelock 4.5.3 无 override 通过 `pip check`；候选隔离安装 verified；audit 0 漏洞 | 每次依赖刷新重跑审计 |
| 9 | 云端夜间/周度全量 CI | **已批准但限制频率**：仅在需要时手动触发 `V2 full validation`，不设定时 | 按需手动启动 |

## 4. 建议的下一阶段顺序

1. **冻结 1.1.0 候选**：干净 worktree 重新导出源码指纹/wheel/依赖哈希，再生全部 `docs/v/index` 与生成物基线（已具备条件）。
2. **重放发布门**：分段全量 → `assess` 闸门 → `check_package` → 隔离安装/升级/回滚/v2_0075 保留数据卸载。
3. **外部补齐**：按上表 3–6 项并行取证；不可用项保留 `env-blocked` 与精确复跑命令。
4. **稳定性**：在冻结候选上执行已批准的 24h 采样；完成后更新 192 项台账与发布证据，由所有者决定 1.1.0 发布时点。

## 5. 明确不在本迭代内

- 不引入新框架/构建器、不更换数据库、不新增状态库；不为对齐 Hermes 而扩张渠道/工具数量。
- 不把合成/注入证据写成真实通过；不静默跳过测试；不放宽断言。
