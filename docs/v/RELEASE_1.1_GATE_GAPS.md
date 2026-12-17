# 1.1.0 发布门状态与缺口清单

> 2026-12-18 更新。基线：分支 `opt-b001`、1.1.0 候选 `8c7ec4d8`；**1.1.0 已按现有条件发布**（tag `v1.1.0`；证据 `evidence/release-1.1.0-2026-12-18.json`；云端 CI run `50106060144` 全绿）。本页汇总发布时仍存在的门/例外与后续补验项；长期计划/后续版本见 [ROADMAP.md](ROADMAP.md)，逐项技术证据与命令见 [验收标准](reference/ACCEPTANCE.md) 与 [1.1.0 Owner 运行手册](RELEASE_1.1_OWNER_RUNBOOK.md)。

## 1. 一句话结论

**解冻完成**：原会话的 approval-mode 改动已由本迭代接管并提交（`d0fd9da7`），索引与生成物基线在干净工作树统一再生（`44570b7e`），干净检出 `project_index/doc_metrics/supply_chain --check` 全通；分支已推送 Gitee 与 GitHub；filelock 40 项 CVE 经升级 litellm 1.113.4 修复（filelock 4.5.3 无 override 通过 `pip check`，audit 109 依赖 **0 漏洞**）；1.1.0 候选 wheel/sdist/依赖包已构建，`check_package` 51 资源通过、隔离安装 **verified=true**。
**发布时仍存在的门/例外（已如实登记，不改变已发布 tag）**：候选 `8c7ec4d8` 的桌面分段绿色报告与 `assess` 未产出（本机无交互桌面，capture 探针失败 → env-blocked）；24h 新 campaign 已结束（1439 样本/86,394.5 s/0 失败、距 24h 差 5.5 s），report 仍 `duration_below_24h`，按所有者 2026-12-15 书面豁免记录为 `owner_waived`、**不标 passed**；现有分段回执 remaining 9,589 passed/3 个并行 UI flaky（串行全过）/28 skipped、native 11/12（capture 需交互桌面）；官方 1.0.0 原工件/真实模型账号设备/容器/签名仍缺。**候选不等于 HEAD**：tag `v1.1.0` 固定于 `8c7ec4d8`，候选后源码与 B005 改动不属于 1.1.0；发布证据位于后续文档提交。

## 2. 发布门逐项状态

| 发布门（ACCEPTANCE） | 状态 | 证据 / 缺口 |
|---|---|---|
| 干净 worktree 重新冻结候选（源码指纹/wheel/依赖哈希） | **已完成候选冻结** | 候选 commit `8c7ec4d8`、tree `b82a9e19…`、源码指纹 `b819af24…`（2040 文件）；wheel `0345209…`/2,929,329 B、sdist `21b8486…`、依赖包 99 wheels/manifest `483c079…`；回执 `evidence/candidate-1.1.0-2026-12-14.json` |
| 官方 native+remaining 分段全量 0 failed | **本地重放未全绿（环境受限）** | remaining `-n 4`：9,620 项/9,589 passed/3 failed/28 skipped，3 项均为并行浏览器负载 flaky（串行 `-n 0` 3 passed/57.98s）；native：12 项/11 passed/1 failed（`capture` 需 owned interactive desktop fixture）。官方绿色报告需在安静交互桌面重放 |
| 闸门 `assess` 8/8、0 blockers | **未运行（受阻）** | 本地 headless 环境无法产出 native capture 与 business_ui/windows_lifecycle 桌面证据；2026-12-15 复测 capture 探针仍失败（`desktop_observation_unavailable`/无交互桌面）；需 owner 在交互会话执行 8 项检查 manifest |
| `check_package` 51 资源、隔离安装 verified | **已验证（候选）** | `check_package` 51 assets/直接 wheel/隔离导入通过；`check_v2_installation` 在 uv-managed 基础解释器 + 私有目录上 **verified=true**；2026-12-15 预检（`evidence/candidate-1.1.0-preflight-2026-12-15.json`）确认 wheel（4 份匹配）与 sdist（2 份）哈希/大小、99 wheels 依赖包、源码快照、安装与升级回执一致 |
| 升级/回滚/保留数据卸载 | **已验证（候选演练）** | 1.0.0（tag 重建 wheel）→ 1.1.0：switch 后显式 `installation migrate` v2_0074→v2_0075、doctor integrity ok/agents=1 数据保留；rollback 被 `rollback_schema_mismatch` 正确拒绝（需恢复匹配备份，install 时 rollback-check 已验证 v2_0074 备份可恢复）；uninstall `data_kept=true`；回执 `evidence/upgrade-1.0.0-to-1.1.0-2026-12-14.json`；预检重新确认 `passed=true` 与哈希一致 |
| 真实能力（模型/账号/设备/媒体） | **阻塞（外部）** | 无授权模型端点、QQ/B站账号、安卓/桌面设备、媒体素材 |
| 原生平台（干净 Windows 系统服务、Linux logind/portal） | **阻塞（外部）** | WSLg 仅得传输/前置证据；无干净 Windows VM、无真实 Linux 桌面会话 |
| 容器（构建/运行/隔离） | **阻塞（外部）** | Docker 引擎不可达；WSL 内未跑容器 |
| 连续 24 小时采样 | **所有者书面豁免已记录（未写 passed）** | 旧 campaign 899 样本中断不计；新 campaign 2026-12-15 11:14:55 启动，结束于 **1439 样本/86,394.49 s/0 失败（23.998h，距 24h 差 5.5 s）**；`report` 仍 `duration_below_24h`，但所有者 2026-12-15 16:29 书面豁免“运行超过 1 小时即可默认正常”，`soak_archive --owner-waiver` 记录 `status=owner_waived`/`stability_gate_satisfied=true`（初版 `evidence/v2-soak-owner-waiver-2026-12-15.json`，最终 `evidence/v2-soak-final-2026-12-16.json`），**不把 report 标为 passed**；采样器已结束、候选服务已停止；最终预检 `evidence/candidate-1.1.0-preflight-2026-12-16.json` 的 blockers 仅 desktop/segmented |
| 签名与公证（Authenticode / Developer ID） | **阻塞（外部）** | 无签名证书；`signtool` 缺失 |
| 文档/台账/证据一致性 | **已达成** | 主工作树与干净检出均通过 `check_release_consistency`、`task_status --check`、`doc_metrics --check`、`project_index --check` |
| 快车道与质量门 | **已达成** | `ci_fast.py` 177 项/约 95–105 秒；25 步覆盖发布一致性、状态、文档指标、链接、技能/扩展 lint、代码健康、密钥扫描、覆盖率/套件/资源/类型/迁移/schema/数据地图/DR/span/metrics/基线审计/架构环、索引、ruff/格式、strict Pyright、fast tests |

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

## 4. 建议的下一阶段顺序（B003，详见 [ROADMAP.md](ROADMAP.md) §5）

1. **候选工作树桌面重放（owner 会话）**：干净检出候选 `8c7ec4d8`，在安静、已登录的 Windows 桌面跑 `scripts/ci_v2.py --windows-repository native`（需 owned interactive fixture）与 `remaining`，组装 8 项检查 manifest 并执行 `v2_candidate_gate.py assess --root <候选 worktree> --manifest ...`；若仍有 UI 负载 flaky，按串行 nodeid 复核并记录。不得在 HEAD 工作树评估候选。
2. **24h**：新 campaign 已结束（1439 样本/86,394.5 s/0 失败，距 24h 差 5.5 s；report 仍 `duration_below_24h`，未写 passed）；最终 owner waiver 回执 `evidence/v2-soak-final-2026-12-16.json`；采样器已结束、候选服务 PID 13520 已停止；若需重开按 ACCEPTANCE 规则。
3. **候选后改动**：建议 span 导出/metrics 趋势/CJK 发现等进入 1.2.0；若 owner 要求纳入 1.1.0，须重新冻结并重取全部门证据（ROADMAP D-01）。
4. **官方 1.0.0 工件**：有原始工件则重放升级并替换演练回执；无则 env-blocked，`upgrade-1.0.0-to-1.1.0-2026-12-14.json` 仅作排练。
5. **发布评审**：`evidence/release-1.1.0-<date>.json` + `releases.json` + CHANGELOG/README/STATUS + `check_release_consistency.py`；owner 批准后 tag `v1.1.0` 指向 `8c7ec4d8`、Gitee→GitHub 同 SHA；清理 worktree/采样进程。

## 5. 明确不在本迭代内

- 不引入新框架/构建器、不更换数据库、不新增状态库；不为对齐 Hermes 而扩张渠道/工具数量。
- 不把合成/注入证据写成真实通过；不静默跳过测试；不放宽断言。
- 1.2.0+ 的架构/数据/渠道/扩展/UI/发布工程等范围见 [ROADMAP.md](ROADMAP.md) 与 tasks.json `OPT-11..OPT-20`。
