# 开发交接

先看 [当前状态与未完成项](STATUS.md)，再核对本机分支、提交和实际源码。任务编号、下一步、完成条件和已有证据统一维护在 [tasks.json](tasks.json)。同一事项沿用同一行，完成时附被测提交、平台与证据，再生成状态页。

## Windows 集成候选与 Mac 复验

冻结源码 **7022d6fba124059e62d28fb2dd0eb868fd8889e8**。Windows 离线全量 8915 通过、0 失败、0 错误、28 跳过，3259.42 秒。Windows 候选闸门暂未通过，阻塞见候选回执。Windows 官方包生命周期和证据哈希已归档。[候选回执](evidence/v2-windows-integration-2026-11-29.json)

复查这份冻结候选时，Mac mini 在独立工作树检出该完整 SHA，按收尾清单 §8 执行以下验证。[Mac 收尾清单](MACOS-CLOSEOUT-2026-11-29.md)

- arm64 重建 helper，两组 Swift 门禁、严格签名与 cdhash、固定安装及 TCC 授权、撤销与恢复。复跑 macOS 平台专项、传输故障与回收、终端代次门、预检及桌面调用方。
- 从该源码构建 wheel 和平台依赖包。用隔离实例验证官方安装、升级、备份恢复、迁移与切换、状态核对和保留数据卸载。记录 v2_0068、仓库与运行指针对齐、预检六项及产物哈希。
- 复验锁屏安全降级、解锁恢复和恢复后原生实写。记录睡眠窗口和干净机 Gatekeeper 的实际可用性。既有 72 小时采样仍归属原 wheel。
- 回传完整源码 SHA、wheel／依赖包／helper 哈希、TCC、预检、隔离生命周期和缺口。回执放在 docs/v/evidence/。Mac 已将回执入口迁至 v2。若 macos-closeout 恢复，该分支的回执同样按源码 SHA 核对。代码修复使用独立任务短名分支并附受影响专项。

## 当前接续顺序

拿到功能需求后，在仓库根用一句任务或一个功能名定位生产入口、组装点、改动影响和专项命令。例如：

```powershell
uv run --no-sync python scripts/project_index.py --feature 修改插件授权
uv run --no-sync python scripts/project_index.py --feature 修改技能回滚
uv run --no-sync python scripts/project_index.py --feature 排查安卓截图
```

也可浏览[功能开发地图](index/FEATURES.md)或[技能、插件和 MCP 开发手册](reference/EXTENDING.md)。接手 V1 独立 QQ 命令查 `omni-qq`，接手 V2 工作台 QQ 通道查 `qq`。在对应功能的专项运行通过后，把本次验证范围登记到任务行。

接手内核从「运行内核」「学习」「上下文」三个功能的入口查起。当前开发优先代码逻辑和提供者组装，使用已有环境和离线替身。KERNEL-EVAL 保留已采集的模型结果，另行安排真实评测。恢复、核验和评测规则见 [V2 内核合同](reference/KERNEL.md)。

接手 OmniWeave 时读当前提示词，再查询 `--feature OWA` 定位生产路径与回归。日常每批跑通受影响的真实入口和直接调用方，核对结果，再记录源码 SHA、验证范围和剩余工作。候选全量、真机和 72 小时采样在正式发布准备时集中安排。[Mac mini 接续提示词](OMNIWEAVE-HANDOFF-PROMPT.md) · [功能闭环迭代进度](OMNIWEAVE-FUNCTION-LOOP-PROGRESS.md) · [OWA 收口开发手册](OMNIWEAVE-COMPLETION.md) · [Phase 7 批次记录](OMNIWEAVE-RELEASE-PROGRESS.md) · [技术规格 V1.0](architecture/OMNIWEAVE-ARCHITECTURE-SPEC-V1.0.md) · [现行实现和验证](reference/OMNIWEAVE.md)

接手 UI V3 WorkWeb，从 UI-V3 任务行取下一张小卡。2026-11-30 在本机 `master c9418573` 加已有未提交改动复核，同源开发入口为 `/workweb/`，正常 V2 启动仍从 `/` 进入。WorkWeb 专项 61 项通过（299.84 秒）。真实会话、审批、Worker、交付物和部分管理表单已有基础。长期开发先做 W01.1 的 V2 功能目录数据和覆盖守卫，再接可浏览目录及白、黑、青瓷主题。历史集成与真实供应商证据保存在原实施记录。全仓与发布按各自候选验证。[长期开发计划](WORKWEB_UI_ROADMAP.md) · [26 页与页外功能去向](WORKWEB_COVERAGE.md) · [逐接口对照](WORKWEB_API_MAP.md) · [接续开发提示词](WORKWEB_HANDOFF_PROMPT.md) · [原实施记录](WORKWEB_IMPLEMENTATION.md)

添加产品工具时查询 `--feature 能力注册`。接入传输或后端时分别查询「模型提供者」「渠道提供者」「平台提供者」。挂载、授权和关闭规则见 [V2 能力插件与组装](reference/CAPABILITY_PLUGINS.md)。

迁移完整业务功能时，从 Android 或媒体的安装器和路由工厂读起。后台功能参考调度与 QQ 的启动和回滚，共享传输参考投递的排空与租约释放，跨平台资源参考桌面与终端。跨功能依赖参考动作核查对调度服务的读取，按回合工具参考可执行插件和 MCP 的授权与宿主静默回调。[功能迁移说明](reference/CAPABILITY_PLUGINS.md#业务功能登记与启动顺序)

需要依赖已装配服务或读取工具快照时，参考视觉、学习和维护的工作流安装。模块范围、推进顺序和收尾条件维护在 [V2 业务插件化迁移](PLUGIN_MIGRATION.md)。

新增离线运维或部署命令时，在 `composition/commands/` 内维护参数和执行入口，再接入 CLI 命令目录。按原有审批、锁和退出码核对调用方。安装、服务与发布的代码路径可查询 `--feature 发布`。[CLI 命令登记](reference/CAPABILITY_PLUGINS.md#cli-命令登记)

1. 每批代码调整记录改动、专项与调用方覆盖。发布冻结时由 Windows 集成会话核对 `origin/v2`、工作树和候选差异，打包并登记新的候选。
2. 可以并行安排干净 Windows、测试账号、安卓真机、兼容视觉模型、Mac mini 和 Linux 原生会话。每项结果都记具体设备、提交、产物和未覆盖范围。
3. 最终候选确定后统一执行离线全量、官方产物生命周期和 72 小时验证。旧长跑可以继续留存；把它登记在实际运行的候选名下。

## Windows 主机

负责 Windows 原生能力、Web、通用内核与跨平台集成。接手时先检查工作区并保留其他会话的修改，从最新 `origin/v2` 起短名分支。合入 Mac 或 Linux 批次前，核对远端分支 tip、实际差异与调用方专项。已有服务与测试实例分开运行。

## Mac mini

负责 macOS 原生 helper、TCC、用户域服务和交付实测。Linux 桌面与容器在独立 Linux 环境验证，记录架构和会话类型。开始前核对 arm64 环境、基线和工作树，交接时提供任务分支、SHA、原生结果及下一项所需资源。 开发顺序、真机门槛和 OWA Phase 5 接续见 [Mac mini 长程开发交接](MAC-MINI-HANDOFF.md)。

两端均以 `v2` 集成，任务分支直接用短名，例如 `macos-helper-tcc`。同一批共享数据库、协议、依赖锁或 CI 变更由一个会话负责。每批跑受影响模块与调用方专项，按 [开发规则](../../AGENTS.md) 和 [测试纪律](reference/TESTING.md) 协调全量。

## Gitee 与 GitHub 同步

Windows 和 Mac mini 都从 Gitee 的 `origin/v2` 接续开发。任务分支、`v2` 集成、`master` 晋级和 `v1` 维护均将同一提交推送至两库。评审与合入沿用 [Gitee PR 流程](../../CONTRIBUTING.md)。

在每台设备的 Gitee 开发克隆中配置一次。先用 `git remote -v` 确认 `origin` 指向 Gitee。如果尚未登记 `github`，执行 `git remote add github https://github.com/chenfengyimei/OmniOperator.git`。使用 HTTPS 的配置如下。

```sh
git config --local --replace-all remote.origin.pushurl https://gitee.com/chenfengloveyuri/OmniOperator.git
git config --local --add remote.origin.pushurl https://github.com/chenfengyimei/OmniOperator.git
git remote get-url --push --all origin
```

用 `git push -u origin <任务分支>` 交付新任务分支。通过 Gitee 网页合并后，由合并人补推同一 SHA，并核对两库分支指向。以 `v2` 为例，执行以下命令。

```sh
git fetch origin
git push origin refs/remotes/origin/v2:refs/heads/v2
git ls-remote origin refs/heads/v2
git ls-remote github refs/heads/v2
```

两端可能分别成功或失败。遇到拒绝时，分别取回两库分支并核对祖先关系，再快进落后一端。有独有改动时按相应分支流程集成并验证后同步。

## 文档怎么放

| 内容 | 维护位置 |
|---|---|
| 项目介绍 | `docs/README.md` |
| 开发计划、进度、未完成项 | 编辑 `docs/v/tasks.json`，运行 `uv run --no-sync python scripts/task_status.py` 更新 `docs/v/STATUS.md` |
| 跨设备分工、下一会话的接手步骤 | 更新本页；需要独立计划或交接时直接建在 `docs/v/` 下 |
| 工作台读取的手册、受测试约束的合同 | `docs/v/reference/` |
| 源码、路由与工具索引 | `docs/v/index/`，由 `uv run --no-sync python scripts/project_index.py` 生成 |
| 功能名、别名、关键路径与影响 | 编辑 [features.json](features.json)，用同一条命令再生；`--check` 检查路径、符号、页面覆盖和生成差异 |
| 新验收证据 | 需跨设备复核的脱敏摘要可建在 `docs/v/evidence/`；任务行关联对应提交和产物 |

旧版 V1、V2、历史计划和证据的本机原件在 `docs/temp/`，该目录由 Git 忽略。`docs/temp/归档索引.json` 记录原路径、归档位置和 SHA-256。其他机器可从整理前的 [固定版本文档树](https://gitee.com/chenfengloveyuri/OmniOperator/tree/3f6594ebd307dfd3d7f64be7b21c83a36b938fb5/docs) 查阅已提交的材料。本机整理前的未提交修订随本机归档保存。
