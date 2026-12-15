# 迭代治理：批次、DoD、证据与发布门

> 配套 [长期总计划 ROADMAP.md](ROADMAP.md)（v3.0，2026-12-15，替代 2026-12 路线图；旧计划与 B001/B002 记录见 [ITERATION_LOG_2026-12.md](ITERATION_LOG_2026-12.md)）。本页规定“怎么持续做”，不重复各工作流的范围；版本列车、任务矩阵与 KPI 以 ROADMAP.md 为准。

## 1. 批次节奏

- **双周批次（B001 起）**：周一规划 30 分钟（领取 `tasks.json` 就绪项、确认写作用域与单写者），周五收口（证据、台账、STATUS、交接）。
- **月度候选**：每月最后一个周五冻结候选（源码指纹 + wheel + 证据），跑分段闸门与包检查；不发布也可作为内部候选。
- **季度发布**：1.1.0 / 1.2.0 按版本列车；补丁版只做文档/证据/缺陷。
- **等待即转向**：外部条件缺失时按 [AGENTS.md](../../AGENTS.md) 的“遇到等待时怎样继续开发”表转向独立任务，不空等。
- **WIP 限制**：每人最多 2 个并行批次；共享迁移、协议、锁文件、组装根、候选 manifest 单写者。
- **批次记录**：`docs/v/evidence/<batch>-<date>.json`（脱敏摘要）+ `tasks.json` 对应行；原始 JUnit/日志/截图只存本机。批次编号自 B003（2026-12-15）继续。
- **计划维护**：ROADMAP.md 月度例审（每月 15 日 KPI 快照）、季度重排；变更写入 ROADMAP §13 并同步 tasks/受影响导航；重大决定写 ADR（`docs/v/adr/`）。
- **CI 策略**：push/PR 到 `v2`/`master` 仅跑快车道；云端全量仅 `workflow_dispatch` 按需手动触发，不设定时全量（owner 2026-12-14 决定）。

## 2. Definition of Done（每批）

1. 代码/文档/迁移改动完成；受影响专项与直接调用方通过，记录 nodeid 范围与耗时。
2. 修缺陷有先红后绿回执；重构有前后行为对照；性能优化有同条件前后测量。
3. `docs/v/tasks.json` 对应行更新（状态、下一步、证据路径），运行 `scripts/task_status.py` 再生 `STATUS.md`。
4. 新增/删除仓库文件后运行 `scripts/project_index.py`，`--check` 通过。
5. 共享迁移/依赖/协议变更登记“需重取的证据”，不沿用旧结论。
6. 无静默跳过、无缩短被测超时、无放宽断言；离线默认套件保持离线。
7. 批次收口输出：范围、命令、结果、剩余项、下一批入口；跨设备项写明平台、提交与产物。

## 3. 证据规则

- 候选冻结后，任何 `agent/src`、测试、验证器、依赖或 collector 变化都会改变源码/证据绑定；受影响项必须重取，旧证据只作历史。
- 发布证据统一放 `docs/v/evidence/release-<version>-<date>.json`，并在 [releases.json](releases.json) 登记；机器门：
  ```powershell
  uv run --no-sync python scripts/check_release_consistency.py
  ```
- 原始全量、分段 JUnit、日志、截图、私有回执只存本机 `output/` 或临时目录；仓库只保存脱敏摘要与哈希。
- 环境阻断项保留 `env-blocked`、条件、owner 与精确复跑命令；离线替身/注入后端只标 `synthetic`，不得写成真实通过。

## 4. 分支与双设备

- 主线 `v2`（Gitee `origin` 为准，GitHub 镜像同 SHA）；任务分支用短名（如 `opt-b001`、`approval-mode`、`ci-fast`）。
- Windows 主机：Windows 原生、Web、内核、发布；Mac mini：macOS helper/TCC/原生与包生命周期；Linux/容器在独立环境。
- 合入前核对远端 tip、实际差异与调用方专项；保留其他会话在途修改；不覆盖、不回滚、不整体卷入。
- worktree 按批次清理：只保留主线/当前候选/当前任务所需；旧候选与已归档 worktree 移除（`D:/xm/omni-clean`、`D:/xm/omni-100`、`D:/xm/omni-upgrade` 在证据归档后清理）；本地 `v2` 落后时先从 `origin/v2` 快进。

## 5. 发布门（所有版本）

1. 冻结候选：干净 worktree、`v2_candidate_gate.py snapshot` 源码指纹、wheel/sdist/依赖哈希。
2. 分段全量：native + remaining 退出码 0、0 failed；28 项平台跳过合同全部证明。
3. 闸门 `assess`：8/8、0 blockers；`production_release_ready` 由所有者确认。
4. 包：`check_package` 51 资源、隔离安装 verified、升级/回滚/保留数据卸载。
5. 真实能力：按声明范围；缺项登记 env-blocked 与复跑命令。
6. 稳定性：连续 24 小时（或所有者书面豁免并登记；补丁文档版可复用同候选证据）。
7. 文档：CHANGELOG、README、STATUS、releases.json、evidence 一致（一致性门通过）。
8. 所有者批准后打 tag、发布、Gitee/GitHub 同 SHA 回读。

## 6. 度量与复盘

- 月度：从 JUnit/coverage/perf/code-health/doc-metrics JSON 汇总 KPI（见 [ROADMAP.md](ROADMAP.md) §8），与上月对比。
- 周度：flaky 报告、失败分类（环境/真实缺陷/负载波动）、未关闭 env-blocked 变化。
- 季度：安全评审（依赖审计、SBOM、签名）、灾备演练、V1 迁移进度、路线图重排。
- 指标只用于判断趋势与回归，不用来替代真实验收；任何“通过”都必须绑定候选、平台与证据。

## 7. 变更管理

- 新增工作流/任务：先在 ROADMAP.md 登记，再在 `tasks.json` 建行；状态词只使用 `task_status.py` 已登记的值（含 `planned`）。
- 破坏性 API/Schema 变更：先写迁移与弃用政策，再改实现；2.0 前保持 V1 兼容读取。
- 路线图调整：所有者批准；调整记录写入 ROADMAP.md §13 与 `tasks.json` 的 `next`、批次证据，不静默改历史结论。
