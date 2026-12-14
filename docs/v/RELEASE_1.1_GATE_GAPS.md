# 1.1.0 发布门状态与缺口清单

> 2026-12-14 更新。基线：分支 `opt-b001`（自 `c94c9d2b` 起 29+ 提交）。本页只汇总「发布门还差什么、由谁决定」，逐项技术证据与命令见 [优化路线图](OPTIMIZATION_ROADMAP_2026-12.md) 与 [验收标准](reference/ACCEPTANCE.md)。

## 1. 一句话结论

本机可做的工程门已基本补齐：测试分层/契约/覆盖率（overall 85.63%、core 90.42%）、性能/资源基线、供应链与密钥扫描、依赖审计、V2 边界负向测试、灾难恢复演练、10 个种子技能、Provider 目录、KERNEL-EVAL 288 job 准备、UI 12 组合自动化审计均已交付并纳入快车道或基线。
**1.1.0 仍不能宣布发布就绪**：发布门要求的冻结候选重放、外部平台/容器/真实能力、签名与公证、24 小时采样，以及需要先提交的另一会话 approval-mode 改动都尚未完成。

## 2. 发布门逐项状态

| 发布门（ACCEPTANCE） | 状态 | 证据 / 缺口 |
|---|---|---|
| 干净 worktree 重新冻结候选（源码指纹/wheel/依赖哈希） | **未开始（阻塞）** | 需先提交另一会话的 `v0075` approval-mode 改动；HEAD 干净检出 `project_index --check` 仍过期（1.0.0 发布提交改版本未再生索引） |
| 官方 native+remaining 分段全量 0 failed | **部分** | 冻结候选 164a5398 的 code-3 回放已通过（8/8、28/28 平台合同）；1.1.0 新候选尚未重放 |
| 闸门 `assess` 8/8、0 blockers | **待重放** | 同上；另需 owner 确认 `production_release_ready` |
| `check_package` 51 资源、隔离安装 verified | **待重跑** | 1.0.0 产物有回执；1.1.0 候选需重建 |
| 升级/回滚/保留数据卸载 | **部分** | 1.0.0 与历史候选有回执；1.1.0 需在候选上重跑 |
| 真实能力（模型/账号/设备/媒体） | **阻塞（外部）** | 无授权模型端点、QQ/B站账号、安卓/桌面设备、媒体素材 |
| 原生平台（干净 Windows 系统服务、Linux logind/portal） | **阻塞（外部）** | WSLg 仅得传输/前置证据；无干净 Windows VM、无真实 Linux 桌面会话 |
| 容器（构建/运行/隔离） | **阻塞（外部）** | Docker 引擎不可达；WSL 内未跑容器 |
| 连续 24 小时采样 | **未执行** | 本轮只有所有者在 2026-12-09 签收的 17.268 小时；1.1.0 独立轮次需 24h 或书面豁免 |
| 签名与公证（Authenticode / Developer ID） | **阻塞（外部）** | 无签名证书；`signtool` 缺失 |
| 文档/台账/证据一致性 | **已达成** | `check_release_consistency`、`task_status --check`、`doc_metrics --check`、`project_index --check` 全绿（主工作树） |
| 快车道与质量门 | **已达成** | `ci_fast.py` 118 项/约 76 秒；覆盖 strict Pyright、ruff/格式、发布一致性、密钥扫描、覆盖率/资源/DR/类型基线 |

## 3. 阻塞项与决策人

| # | 阻塞/决策 | 影响 | 建议 owner 动作 |
|---|---|---|---|
| 1 | 另一会话未提交的 approval-mode 改动（`v0075` + settings/UI/18 测试） | 阻塞 `agent/src` 冻结、project_index 再生、span 导出、OWA 并发成本、渠道 SDK、strict 扩 700 | 提交/合并该改动，或明确授权由本迭代接管索引与提交 |
| 2 | 分支 `opt-b001`（29+ 提交）未推送 | 无法双机/发布流程 | 先推 Gitee、再同步 GitHub 同 SHA |
| 3 | 授权模型端点与预算 | 阻塞 KERNEL-EVAL 288 collect/score、真实 Agent E2E、记忆质量评测 | 提供脱敏 profile、drivers 配置与预算 |
| 4 | QQ/B站账号、安卓/桌面设备、媒体素材 | 阻塞 BIZ/E2E/真实能力验收 | 提供隔离测试账号/设备与授权 |
| 5 | 干净 Windows VM、真实 Linux 桌面、容器引擎 | 阻塞 HOST-03/06/07/08/09/10 | 提供环境与管理员权限 |
| 6 | Authenticode / Developer ID 证书 | 阻塞签名、公证、干净机 Gatekeeper | 提供所有者批准的证书与分发机 |
| 7 | 24 小时连续采样 | 阻塞 1.1.0 稳定性门 | 安排窗口，或书面豁免并登记 |
| 8 | filelock 3.32.7 的 40 项 CVE | 已登记接受风险（litellm 要求 <4.0） | 决定等待 litellm 上游或批准 `override-dependencies` |
| 9 | 云端夜间/周度全量 CI | 当前仅手工 GitHub workflow | 决定是否启用云端定时全量 |

## 4. 建议的下一阶段顺序

1. **解冻**：提交 approval-mode → 干净 worktree 重新冻结 1.1.0 候选 → 再生 `docs/v/index` 与所有生成物基线（doc-metrics/supply-chain 等跨工作树差异一并修正）。
2. **复跑**：分段全量 → 闸门 assess → `check_package` → 隔离安装/升级/回滚/保留数据卸载。
3. **外部补齐**：按上表 3–7 项并行取证；不可用的项保留 `env-blocked` 与精确复跑命令。
4. **发布评审**：24h 采样（或豁免）+ 签名 + 192 项台账更新，由所有者决定 1.1.0 发布时点与支持范围。

## 5. 明确不在本迭代内

- 不引入新框架/构建器、不更换数据库、不新增状态库；不为对齐 Hermes 而扩张渠道/工具数量。
- 不把合成/注入证据写成真实通过；不静默跳过测试；不放宽断言。
