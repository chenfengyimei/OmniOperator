# Mac mini 正式版前补验交接

在 Mac mini 上接手 `workweb-only` 的冻结提交。先完成 macOS arm64 原生、安装生命周期和可在 Mac 上复验的共用代码，再把同源回执和缺陷留给 Windows 集成。项目总体验收继续按逐项矩阵推进。[全项目补验计划](PROJECT_RELEASE_FOLLOWUP_PLAN.md) · [逐项矩阵](PROJECT_RELEASE_ACCEPTANCE_MATRIX.md) · [通用执行提示词](PROJECT_RELEASE_FOLLOWUP_PROMPT.md)

**本轮稳定性已签收。** 候选 D `a43a58d0` 的 17.268 小时、1034 条采样、0 条失败作为本轮稳定性验收依据。Mac 直接推进原生和构件验证。本轮实测材料保留 D 的归属，后续独立发布轮次采用连续 24 小时标准。 [签收回执](evidence/soak-owner-acceptance-2026-12-09.json)

## 1. 拉取并固定真实验收源码

在 Mac 的 OmniOperator 克隆中先读仓库开发规则、架构和贡献指南。从 Gitee 主仓取 `workweb-only`，使用交接消息给出的完整 SHA 核对远端。在新的 worktree 运行，保留原检出和原有服务。如果新看到的分支 tip 已推进，按交接给定 SHA 取本轮源码，另行登记推进后的版本。下面的命令取得并记录当前分支 tip。

```sh
git status --short --branch
git fetch origin refs/heads/workweb-only:refs/remotes/origin/workweb-only
omni_release_sha=$(git rev-parse refs/remotes/origin/workweb-only)
git show --no-patch --format='%H %s' "$omni_release_sha"
omni_mac_parent=$(dirname "$(git rev-parse --show-toplevel)")
omni_mac_worktree=$(mktemp -d "$omni_mac_parent/omni-release-mac.XXXXXX")
git worktree add --detach "$omni_mac_worktree" "$omni_release_sha"
cd "$omni_mac_worktree"
git status --short
uname -sm
sw_vers
xcode-select -p
xcrun swift --version
uv --version
```

确认是原生 arm64 和可用的 Swift/Xcode 工具链。新 worktree 使用专用虚拟环境和仓库锁定依赖。已有运行环境使用 `uv run --no-sync`。新检出若缺依赖，只在该检出的隔离环境按贡献指南初始化。分开记录 GUI 登录、终端测试和远程终端条件。 [开发规则](../../AGENTS.md) · [架构](reference/ARCHITECTURE.md) · [贡献指南](../../CONTRIBUTING.md)

## 2. 先取得可立即运行的原生证据

历史 D 的 Windows 报告有 25 个 macOS 用例跳过，原始收集分布为 launcher 11、preflight 8、transport faults 6。在这次 Mac 源码上重新收集并保存实际用例数与原始 JUnit。另有 Windows 上受 POSIX 目录描述符、符号链接能力限制的两项，适用时在 Mac 复验。Linux `dbus_next` 场景转原生 Linux 队列。分别保留源码、环境、退出码与通过范围。 [D 的原始证据摘要](evidence/release-acceptance-2026-12-09.json)

```sh
mkdir -p output
omni_mac_qa=$(mktemp -d "$PWD/output/mac-release.XXXXXX")
uv run --no-sync python scripts/v2_candidate_gate.py snapshot \
  --root . --output "$omni_mac_qa/source.json"

uv run --no-sync pytest -q -n 0 --collect-only agent/tests/v2/platforms/macos
uv run --no-sync pytest -q -n 0 agent/tests/v2/platforms/macos \
  --junitxml="$omni_mac_qa/macos-pytest.xml"

uv run --no-sync pytest -q -n 0 \
  agent/tests/test_filesystem_guard.py::test_directory_relative_cleanup_respects_the_descriptor_base \
  agent/tests/v2/core/test_v2_persona_growth.py::test_linked_cache_file_is_rejected \
  --junitxml="$omni_mac_qa/portable-pytest.xml"

uv run --no-sync python agent/scripts/build_macos_helper.py \
  --arch arm64 --output "$omni_mac_qa/helper"
codesign --verify --strict "$omni_mac_qa/helper/OmniOperator Desktop Helper.app"
```

保存两个 Swift 测试门禁、签名、cdhash、helper 可执行文件与构建清单 SHA-256。原生 Python 专项与 Swift 构建分别留结果。共用验证优先检查 OmniWeave HTTP 的重启后单次交付、产物版本、收件授权、撤权及消费前重查，再跑直接调用方与架构/执行内核专项。用原失败 nodeid、隔离持久化和原有断言复验。 [原生操作入口](MAC-MINI-HANDOFF.md) · [全项目已知失败](PROJECT_RELEASE_FOLLOWUP_PLAN.md#1-已知结果和未关闭问题)

## 3. 在正式包和适用图形环境补齐交付

| 项目 | 同源回执 |
| --- | --- |
| GUI、helper 与 TCC | 用已有授权的隔离图形登录账号，对同一构件检查实际启动身份、只读窗口观测、撤权/恢复和受控样例回读。锁屏、睡眠、Keychain、PTY 及前台 Worker 分场景登记。按 Mac 操作手册使用自有测试窗口、专用实例和已获批准的动作。 |
| Wheel 和工作台 | 用同源源码构建正式 wheel 和锁定依赖包，在全新独立解释器走实际安装、`omni-web`、WorkWeb 静态资源、所有者接口、会话和重启回读。同时校验 helper 与 wheel 的构建归属。 |
| LaunchAgent 和生命周期 | `macos-user` 路径验证 `absent`、`registered`、`loaded`、`ready`、排空、停止、解绑及保留数据卸载。已有现场权限时走仓库现有 operation plan 与批准流程。使用专用服务身份和端口留收据，并核对关闭后无本次进程残留。 |
| 升级与回滚 | 使用匹配 Mac 平台的依赖和经核对的旧 wheel。`3d47cae2` 的 Windows 本机产物仅供定位旧版本，Mac 用对应 Git 对象或已有同版构件重建可核验基线。创建合成旧数据，按备份、迁移、切换、业务读回、配对恢复和保留数据复装取证。 |
| 通用能力与其余平台 | 可在 Mac 上补架构、执行内核、OmniWeave、WorkWeb、包内业务和本机可安全复现的缺陷。Windows 真服务、UIA 与 Linux X11/Wayland 由相应原生环境补证。Mac 上存在已配置容器引擎时，可另存 Linux 容器验证回执。 |

没有 GUI 会话、工具链、安装权限或旧构件时，记录受影响场景、实际尝试、复跑命令和需要回传的证据，继续可执行的原生专项、共用回归或文档审阅。原始测试、截图、运行数据和凭据留在本机私有目录。Windows 私有 `output/acceptance-2026-12-09/` 与历史安装包依靠原机的授权证据副本另行回看。 [Mac 原生操作手册](MAC-MINI-HANDOFF.md) · [包与升级合同](reference/V2_PACKAGING.md)

## 4. 回交进展、缺陷与可验结果

在 `docs/v/evidence/` 写脱敏 Mac 回执，注明被测完整 SHA、源码指纹、macOS/arm64/SDK、GUI 场景、实际命令和退出码、测试收集与通过失败/跳过范围、artifact 哈希、签名/TCC、服务和升级回滚结果、已修缺陷及仍待外部条件。回写任务台账 `MAC` 行并生成状态页。Windows 汇总与原生接续分别引用各自原始回执。

只读验收仍用冻结 worktree；发现需要修复时，从该 SHA 建短名任务分支 `mac-release-followup`，提交前加相邻用例与调用方的专项复验。原生回执及修复遵循 Gitee 主仓、GitHub 同 SHA 镜像的协作顺序。给 Windows 返回 Mac 分支和提交、原验证 SHA、证据路径、修复状态及未覆盖平台。共享内核、迁移和协议变更通过当前双设备交接由一处合入，实际发布由所有者确认。 [双设备交接与同步](HANDOFF.md#gitee-与-github-同步)
