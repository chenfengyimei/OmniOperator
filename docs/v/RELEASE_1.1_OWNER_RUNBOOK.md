# 1.1.0 发布门 Owner 运行手册（本机未完成项）

> 2026-12-14 更新。适用候选：commit `8c7ec4d8`、tree `b82a9e19…`、源码指纹 `b819af24…`（2040 文件）。
> 候选产物与回执：`docs/v/evidence/candidate-1.1.0-2026-12-14.json`；发布门缺口：`docs/v/RELEASE_1.1_GATE_GAPS.md`。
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

在**安静、已登录的 Windows 交互桌面**、干净候选 worktree 中执行（避免并行全量）：

```powershell
# 私有证据目录（仓库外）
$qa = "D:\omni-private-evidence\v1.1.0-final"
New-Item -ItemType Directory -Force $qa | Out-Null

# 1) 分段全量（各自保存 JUnit 与命令/退出码）
uv run --no-sync python scripts/ci_v2.py --windows-repository native --evidence "$qa\segmented-native"
uv run --no-sync python scripts/ci_v2.py --windows-repository remaining --evidence "$qa\segmented"
```

- native 需要 owned interactive desktop fixture（当前 headless 会话只能到 11/12）。
- 若 UI 负载 flaky 再次出现：用失败 nodeid 串行 `-n 0` 复核，并在报告中记录为 flaky；候选必须有一段 0 failed 的原始报告。
- 之后按 `docs/v/PROJECT_RELEASE_ACCEPTANCE_PLAN.md` 的八项检查组装 manifest，执行：

```powershell
uv run --no-sync python scripts/v2_candidate_gate.py assess --root . --manifest "$qa\manifest.json" --output "$qa\assessment.json"
```

## 2. 24h 采样（已启动，需进程存活满 24h）

已运行的隔离候选服务（本机）：home `D:/xm/omni-soak/home`、回环 `http://127.0.0.1:8771`、证据 `D:/xm/omni-soak/evidence`。
当前 27 样本 / 1,562 秒，`failed_samples=0`，资源峰值 RSS 154,800,128 B、线程 17、描述符 417，全部在 limits 内；report 唯一 blocker 是 `duration_below_24h`。

```powershell
# 断点续采（同输出目录、同 origin、同 collector）
uv run --no-sync python scripts/v2_soak.py run --home D:\xm\omni-soak\home --url http://127.0.0.1:8771 `
  --limits D:\xm\omni-soak\limits.json --output D:\xm\omni-soak\evidence --hours 24 --interval 60 --resume
# 完成后
uv run --no-sync python scripts/v2_soak.py report --output D:\xm\omni-soak\evidence
```

要求：同一 boot、连续采样链；停机/换版/断档后按 ACCEPTANCE 规则归档并重开 24h 窗口。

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
uv run --no-sync python scripts/ci_fast.py           # 期望 ~130 项、约 60-70 秒
uv run --no-sync python scripts/project_index.py --check
uv run --no-sync python scripts/task_status.py --check
uv run --no-sync python scripts/doc_metrics.py --check
uv run --no-sync python scripts/check_release_consistency.py
```

证据纪律：原始日志/截图只在本机 `output/` 或仓库外私有目录；`docs/v/evidence/*.json` 只放脱敏回执（哈希、命令、退出码、环境、结论），不上传、不入库大文件。
