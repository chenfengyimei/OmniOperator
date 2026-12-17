# 1.1.0 发布门 Owner 运行手册（本机未完成项）

> 2026-12-18 更新。1.1.0 已按现有条件发布（tag `v1.1.0` 指向候选 `8c7ec4d8`，证据 `evidence/release-1.1.0-2026-12-18.json`）；桌面 capture/assess 仍为发布后补验（本机无交互桌面，env-blocked），候选重放必须使用 `8c7ec4d8` 的干净 worktree。
> 候选产物与回执：`docs/v/evidence/candidate-1.1.0-2026-12-14.json`；发布门缺口：`docs/v/RELEASE_1.1_GATE_GAPS.md`；长期计划与决策 D-01..D-11：`docs/v/ROADMAP.md`。
> 所有私有证据目录保持在仓库外，不入库、不上传。

## 0. 候选与已验证项（直接引用，无需重跑）

| 项 | 值 |
|---|---|
| wheel | `omnioperator-1.1.0-py3-none-any.whl`，sha256 `034520901995078108e4d8e3a34b5200ba3b0fc433d9d078121f3949b3621e6f`，2,929,329 B |
| sdist | `omnioperator-1.1.0.tar.gz`，sha256 `21b848637e053784ebed6933e9c6783f87c593885207e8ffe0ac4f9f1ff44216` |
| 依赖包 | 99 wheels，manifest sha256 `483c079354b583787eb17fad3d141b8c5f457413e5193f10e3281eb83d403f58`，156,735,955 B |
| 隔离安装 | `check_v2_installation` verified=true（uv-managed 基础解释器 + 私有 manager/home） |
| 升级演练 | 1.0.0→1.1.0 switch/migrate/doctor/rollback 拒绝/uninstall data_kept 全部通过；回执 `evidence/upgrade-1.0.0-to-1.1.0-2026-12-14.json` |
| 本地重放 | remaining `-n 4`：9,620 项/9,589 passed/3 UI 负载 flaky（串行 `-n 0` 3 passed）/28 skipped；native 11/12（capture 需交互桌面） |

## 1. 交互桌面：native + remaining 绿色报告与 assess（唯一需桌面的一步）

在**安静、已登录的 Windows 交互桌面**、**候选 `8c7ec4d8` 的干净 worktree** 中执行（避免并行全量；不要在 HEAD `b06d384a` 上跑，否则源码指纹与候选不符）：

```powershell
# 1) 准备候选 worktree（如尚不存在）
git worktree add --detach D:\xm\omni-110-candidate 8c7ec4d8
Set-Location D:\xm\omni-110-candidate

# 私有证据目录（仓库外）
$qa = "D:\omni-private-evidence\v1.1.0-final"
New-Item -ItemType Directory -Force $qa | Out-Null

# 2) 分段全量（各自保存 JUnit 与命令/退出码）
uv run --no-sync python scripts/ci_v2.py --windows-repository native --evidence "$qa\segmented-native"
uv run --no-sync python scripts/ci_v2.py --windows-repository remaining --evidence "$qa\segmented"
```

- native 需要 owned interactive desktop fixture（当前 headless 会话只能到 11/12）。
- 若 UI 负载 flaky 再次出现：用失败 nodeid 串行 `-n 0` 复核，并在报告中记录为 flaky；候选必须有一段 0 failed 的原始报告。
- 之后按 `docs/v/PROJECT_RELEASE_ACCEPTANCE_PLAN.md` 的八项检查组装 manifest，执行（`--root` 指向候选 worktree）：

```powershell
uv run --no-sync python scripts/v2_candidate_gate.py assess --root D:\xm\omni-110-candidate --manifest "$qa\manifest.json" --output "$qa\assessment.json"
```

## 2. 24h 采样（新 campaign 已结束；owner waiver 已归档）

隔离候选服务（本机，已停止）：home `D:/xm/omni-soak/home`、回环 `http://127.0.0.1:8771`、实例 `c098fc15-33c0-419b-be9c-b0cd259d3ee8`、boot `3b8b7738-48a2-4851-9b66-fa199bccc545`。

- **旧 campaign**（`D:/xm/omni-soak/evidence`）：2026-12-14 19:04:33 启动，899 样本 / 53,959.7 s / `failed_samples=0` / RSS 峰值 177,975,296 B、线程 17、描述符 417；采样器于 10:03 中断，`report` 仅剩 `duration_below_24h`，**不计通过**（历史归档）。
- **新 campaign**（`D:/xm/omni-soak/evidence-24h-2`）：2026-12-15 11:14:55 启动，同 boot/collector，60s/样本；结束时 **1439 样本/86,394.49 s/0 失败（23.998h，距 24h 差 5.5 s）**；**所有者 2026-12-15 16:29 书面豁免 24h**（“运行超过 1 小时即可默认正常”），`soak_archive --owner-waiver` 已记录 `status=owner_waived`、`stability_gate_satisfied=true`（初版 `evidence/v2-soak-owner-waiver-2026-12-15.json`，最终 `evidence/v2-soak-final-2026-12-16.json`），但 report 自身仍为 `duration_below_24h`、不标 passed。采样器已结束，隔离服务 PID 13520 已停止；如需重开按 ACCEPTANCE 归档规则处理。

```powershell
# 结束后只读查看/归档
uv run --no-sync python scripts/v2_soak.py report --output D:\xm\omni-soak\evidence-24h-2
# 满 24h 且 report 通过后归档（未通过时退出 2、不写 passed 回执；见 scripts/soak_archive.py）
uv run --no-sync python scripts/soak_archive.py --output-dir D:\xm\omni-soak\evidence-24h-2 `
  --archive docs/v/evidence/v2-soak-24h-2026-12-16.json
# 若确需续采同一 campaign（仅在同 boot/collector 且中断符合规则时）
uv run --no-sync python scripts/v2_soak.py run --home D:\xm\omni-soak\home --url http://127.0.0.1:8771 `
  --limits D:\xm\omni-soak\limits.json --output D:\xm\omni-soak\evidence-24h-2 --hours 24 --interval 60 --resume
```

要求：同一 boot、连续采样链；停机/换版/断档后按 ACCEPTANCE 规则归档并重开 24h 窗口。旧 campaign 回执 `evidence/v2-soak-progress-2026-12-15.json`。

## 3. 官方 1.0.0 产物升级重放（本机缺原始工件）

本地演练使用 tag `v1.0.0` 重建的 wheel（sha `b14bcf2a…`），与 1.0.0 发布回执的原始 wheel 字节不同。发布证据需用原始 1.0.0 工件在干净机重放升级/回滚/保留数据卸载；命令与期望见 `evidence/upgrade-1.0.0-to-1.1.0-2026-12-14.json`。

## 4. 外部资源清单（缺条件即登 `env-blocked`）

| 项 | 需要的条件 | 用途 |
|---|---|---|
| 真实模型 | 脱敏 profile、drivers 配置、预算 | KERNEL-EVAL 288 collect/score、真实 Agent E2E、记忆质量评测 |
| 账号/设备 | QQ/B站隔离测试账号、安卓/桌面设备、媒体素材 | BIZ/E2E/真实能力验收 |
| 原生平台 | 干净 Windows VM（管理员）、真实 Linux logind/portal 桌面 | HOST-03/06/07/08/09/10 |
| 容器 | 可用 Docker 引擎 | 容器构建/运行/隔离 |
| 签名 | Authenticode / Developer ID 证书与分发机 | 签名、公证、干净机 Gatekeeper |
| 云端 CI | GitHub Actions 手动 `V2 full validation`（按需，不设定时） | 跨平台全量复核 |

## 5. 提交前自检

```powershell
uv run --no-sync python scripts/ci_fast.py           # 期望 ~177 项、约 95-105 秒
uv run --no-sync python scripts/project_index.py --check
uv run --no-sync python scripts/task_status.py --check
uv run --no-sync python scripts/doc_metrics.py --check
uv run --no-sync python scripts/check_release_consistency.py
```

证据纪律：原始日志/截图只在本机 `output/` 或仓库外私有目录；`docs/v/evidence/*.json` 只放脱敏回执（哈希、命令、退出码、环境、结论），不上传、不入库大文件。

## 6. 1.1.0 发布记录（2026-12-18 现有条件发布；桌面/assess 补验清单）

**发布结果（2026-12-18）**：云端整轮 CI run `50106060144`（`f18cb944`）全绿后，所有者按“CI 全绿即按现有条件发布”授权；已创建 annotated tag `v1.1.0` 指向 `8c7ec4d8`，写 `evidence/release-1.1.0-2026-12-18.json` 并更新 `releases.json`/CHANGELOG/README/STATUS，双远端回读一致。24h 最终回执 `evidence/v2-soak-final-2026-12-16.json`（1439 样本/86,394.5 s/0 失败、`status=owner_waived`，report 仍不标 passed）；桌面 capture/assess 因无交互桌面 env-blocked，现有分段回执 3 并行 UI flaky（串行全过）+ native capture 1 失败；外部缺口见 release evidence。

**发布后补验/后续发布沿用清单**：以下 1–5 步保留，用于 1.1.0 发布后的交互桌面补验与后续版本发布；1.1.0 的 tag 与证据已固定，补验不改写已发布 tag。
1. 候选 worktree `8c7ec4d8` 干净检出（已创建 `D:\xm\omni-110-candidate`，detached、git status 干净），在 owner 交互桌面跑 `scripts/ci_v2.py --windows-repository native|remaining`（保存 JUnit/退出码/环境；可将结果同步到 `temp/release/v1.1.0/segmented*` 以便预检读取）。
   - **快照行尾注意（2026-12-15 复核）**：候选冻结快照 source_sha 为 `b819af24…`（来自混合 CRLF/LF 的冻结工作树）；干净检出 `8c7ec4d8` 的 `v2_candidate_gate.py snapshot` 得到 `f86aa90d…`；2040 个文件中 112 个仅行尾不同（80 个原 CRLF/现 LF，32 个原 LF/现 CRLF，0 语义差异），详见 `evidence/candidate-1.1.0-verification-2026-12-15.json`。桌面重放的 manifest 必须使用**同一候选 worktree 现场生成的 snapshot**（`f86aa90d…`），不可把 `b819af24…` 写成干净检出快照；release evidence 同时记录两个身份与对账结论。可用以下命令把“行尾差异/语义差异”显式分类（退出码 1 表示有语义差异或文件增减，必须停止发布）：
     ```powershell
     uv run --no-sync python scripts/source_snapshot_reconcile.py --expected temp/release/v1.1.0/source.json --actual "$qa\source.json" --worktree D:\xm\omni-110-candidate
     ```
     若要求与冻结快照逐字节一致，需 owner 决定是否从干净树重建候选产物（会改变 wheel/依赖哈希并使当前 campaign/豁免绑定失效）。
2. 按 8 项检查组装 manifest，`v2_candidate_gate.py assess --root <候选 worktree> --manifest … --output …`，要求 8/8、0 blockers（24h 例外引用 owner waiver）。
   - 预检已支持 `--soak-waiver`（校验候选/状态/`stability_gate_satisfied`/statement）：`candidate_preflight.py --release-dir temp/release/v1.1.0 --soak-output D:\xm\omni-soak\evidence-24h-2 --soak-waiver docs/v/evidence/v2-soak-owner-waiver-2026-12-15.json --output …`；`soak_24h` 仍如实显示 report 未通过，`soak_owner_waiver` 记录豁免并把 24h 从 blockers 中移除。
3. 写 `docs/v/evidence/release-1.1.0-<date>.json`（含 24h waiver、桌面/assess 结果、候选 commit/tree、wheel/sdist/依赖包/package-evidence/SHA256SUMS 哈希、env-blocked 外部范围），在 `docs/v/releases.json` 增加 1.1.0 条目（`tag: v1.1.0`、`commit: 8c7ec4d8…`、`tree: b82a9e19…`、evidence 路径、5 类产物 file/sha256），把 `CHANGELOG.md` 的 1.1.0 标题由“候选版本”改为已发布，确认 README/STATUS 口径。
4. 在 `8c7ec4d8` 上创建 annotated tag `v1.1.0`（不早于上述证据提交）；先推 Gitee、再推 GitHub 并回读同 SHA；运行 `check_release_consistency.py`。
5. 归档/停止本机候选采样进程（PID 15980、候选服务 PID 13520，均为 1.1.0 隔离实例）；保留私有证据目录，清理旧 worktree。
