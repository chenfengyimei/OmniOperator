---
name: release-candidate
description: 冻结候选并收集发布证据：快照、包、分段与 24h
version: 1
platforms:
- windows
- macos
- linux
---

# release-candidate（候选冻结与发布证据）

## When to Use（何时用）

- 准备 minor/major 版本发布或内部候选（如 1.1.0/1.2.0）
- 校验候选源码、产物、依赖、分段全量、24h 与发布一致性
- 外部条件（桌面、真实账号/设备、模型、签名）缺失时登记发布范围

## Procedure（步骤）

1. **固定候选**：在干净 worktree 以目标 commit 执行 `scripts/v2_candidate_gate.py snapshot --root <worktree> --output <私有>/source.json`；记录 commit/tree/源码指纹/文件数；冻结后不再合并新源码。
2. **构建产物**：`uv build --package omnioperator --out-dir <私有>/vX`；导出 runtime 依赖、`uvx --from pip pip download`（平台匹配）后 `scripts/build_v2_dependencies.py` 生成依赖包；记录 wheel/sdist/bundle 哈希与大小。
3. **包验证**：`check_package.py`；`check_v2_installation.py --wheel … --sha256 … --dependency-bundle … --dependency-sha256 … --output <绝对新目录> --base-python <无 omni 的 Python>`；升级/回滚/保留数据卸载演练（`installation` 命令/`dr_drill.py`/`rehearse_upgrade.py`）。
4. **分段与闸门**：在候选 worktree 跑 `scripts/ci_v2.py --windows-repository native|remaining`（交互桌面）；按八项检查组装 manifest，`v2_candidate_gate.py assess --root <候选 worktree> --manifest …`；失败/跳过逐项归因，不伪造通过。
5. **24h**：隔离安装候选 wheel 启动回环实例，`scripts/v2_soak.py run --home … --url … --limits … --output <私有>` 采样 24h；完成后 `report`，要求 `observational_soak_passed=true`（或 owner 书面豁免并登记）；中断/断档按 ACCEPTANCE 归档重开。
6. **发布评审**：`check_release_consistency.py`；写 `evidence/release-X.Y.Z-<date>.json` 与 `releases.json`；更新 CHANGELOG/README/STATUS；owner 批准后打 annotated tag、Gitee 先推、GitHub 同 SHA 回读；清理 worktree/采样进程。

## Pitfalls（坑）

- 候选不是从干净 worktree 构建，或冻结后继续提交源码导致证据失效。
- 用 HEAD 而不是候选 worktree 跑 assess；本地旧结果冒充新候选。
- 24h 采样与候选 wheel/boot/collector 不一致，或断档后续采仍当通过。
- 24h 未完成/外部条件缺失就写“发布就绪”；忘记 `--base-python` 指向不含 omni 的解释器。

## Verification（验证）

- 候选 commit/tree/源码指纹、wheel/sdist/依赖包哈希可复算；候选后无源码变化。
- 分段报告 0 failed、`assess` 8/8、0 blockers；包/安装/升级/回滚/保留数据回执齐备。
- 24h report 通过（或登记的豁免）；发布证据/注册表/文档一致；tag/远端 SHA 回读一致。
