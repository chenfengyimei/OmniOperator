# 1.1.0 发布门状态与缺口清单

> 2026-12-14 更新。基线：分支 `opt-b001`（自 `c94c9d2b` 起 45+ 提交，已推送 Gitee/GitHub 同 SHA）。本页汇总「发布门还差什么、由谁决定」，逐项技术证据与命令见 [优化路线图](OPTIMIZATION_ROADMAP_2026-12.md) 与 [验收标准](reference/ACCEPTANCE.md)。本机未完成项的逐条命令见 [1.1.0 Owner 运行手册](RELEASE_1.1_OWNER_RUNBOOK.md)。

## 1. 一句话结论

**解冻完成**：原会话的 approval-mode 改动已由本迭代接管并提交（`d0fd9da7`），索引与生成物基线在干净工作树统一再生（`44570b7e`），干净检出 `project_index/doc_metrics/supply_chain --check` 全通；分支已推送 Gitee 与 GitHub；filelock 40 项 CVE 经升级 litellm 1.113.4 修复（filelock 4.5.3 无 override 通过 `pip check`，audit 109 依赖 **0 漏洞**）；1.1.0 候选 wheel/sdist/依赖包已构建，`check_package` 51 资源通过、隔离安装 **verified=true**。
**1.1.0 仍未发布就绪**：冻结候选的分段全量重放、真实能力/原生平台/容器/签名与 24 小时采样尚未完成。24h 采样与手动云端 CI 已获所有者批准，待候选重放后执行。

## 2. 发布门逐项状态

| 发布门（ACCEPTANCE） | 状态 | 证据 / 缺口 |
|---|---|---|
| 干净 worktree 重新冻结候选（源码指纹/wheel/依赖哈希） | **已完成候选冻结** | 候选 commit `8c7ec4d8`、tree `b82a9e19…`、源码指纹 `b819af24…`（2040 文件）；wheel `0345209…`/2,929,329 B、sdist `21b8486…`、依赖包 99 wheels/manifest `483c079…`；回执 `evidence/candidate-1.1.0-2026-12-14.json` |
| 官方 native+remaining 分段全量 0 failed | **本地重放未全绿（环境受限）** | remaining `-n 4`：9,620 项/9,589 passed/3 failed/28 skipped，3 项均为并行浏览器负载 flaky（串行 `-n 0` 3 passed/57.98s）；native：12 项/11 passed/1 failed（`capture` 需 owned interactive desktop fixture）。官方绿色报告需在安静交互桌面重放 |
| 闸门 `assess` 8/8、0 blockers | **未运行（受阻）** | 本地 headless 环境无法产出 native capture 与 business_ui/windows_lifecycle 桌面证据；需 owner 在交互会话执行 8 项检查 manifest |
| `check_package` 51 资源、隔离安装 verified | **已验证（候选）** | `check_package` 51 assets/直接 wheel/隔离导入通过；`check_v2_installation` 在 uv-managed 基础解释器 + 私有目录上 **verified=true** |
| 升级/回滚/保留数据卸载 | **已验证（候选演练）** | 1.0.0（tag 重建 wheel）→ 1.1.0：switch 后显式 `installation migrate` v2_0074→v2_0075、doctor integrity ok/agents=1 数据保留；rollback 被 `rollback_schema_mismatch` 正确拒绝（需恢复匹配备份，install 时 rollback-check 已验证 v2_0074 备份可恢复）；uninstall `data_kept=true`；回执 `evidence/upgrade-1.0.0-to-1.1.0-2026-12-14.json` |
| 真实能力（模型/账号/设备/媒体） | **阻塞（外部）** | 无授权模型端点、QQ/B站账号、安卓/桌面设备、媒体素材 |
| 原生平台（干净 Windows 系统服务、Linux logind/portal） | **阻塞（外部）** | WSLg 仅得传输/前置证据；无干净 Windows VM、无真实 Linux 桌面会话 |
| 容器（构建/运行/隔离） | **阻塞（外部）** | Docker 引擎不可达；WSL 内未跑容器 |
| 连续 24 小时采样 | **进行中（27 样本/1,562s，唯一 blocker duration_below_24h）** | 隔离安装的 1.1.0 候选（wheel `0345209…`，schema v2_0075，实例 `c098fc15…`）在回环 `127.0.0.1:8771` 上运行 `v2_soak`（60s/样本，24h 窗口）；`failed_samples=0`，资源峰值 RSS 154,800,128 B/线程 17/描述符 417 均在 limits 内；进度回执 `evidence/v2-soak-progress-2026-12-14.json`；完成需进程持续存活 24h 并跑 `report`（见 Owner 运行手册 §2） |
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

1. **交互桌面重放（owner 会话）**：在安静、已登录的 Windows 桌面跑 `scripts/ci_v2.py --windows-repository native`（需 owned interactive fixture）与 `remaining`，产出 8 项检查 manifest 并执行 `v2_candidate_gate.py assess`；若仍有 UI 负载 flaky，按串行 nodeid 复核并记录。
2. **包升级闭环**：1.0.0→1.1.0 升级/迁移/回滚/保留数据卸载已在隔离目录演练通过（`evidence/upgrade-1.0.0-to-1.1.0-2026-12-14.json`）；发布证据需使用官方 1.0.0 产物在干净机重放。
3. **外部补齐**：真实模型/账号/设备/容器/签名取证；不可用项保留 `env-blocked` 与精确复跑命令。
4. **稳定性**：在冻结候选上执行已批准的 24h 采样；完成后更新 192 项台账与发布证据，由所有者决定 1.1.0 发布时点。

## 5. 明确不在本迭代内

- 不引入新框架/构建器、不更换数据库、不新增状态库；不为对齐 Hermes 而扩张渠道/工具数量。
- 不把合成/注入证据写成真实通过；不静默跳过测试；不放宽断言。
