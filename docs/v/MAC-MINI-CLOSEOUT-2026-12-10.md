# Mac mini 正式版前收尾（2026-12-10）

一句话状态：在冻结提交 `5c2047392b7451b7d6359d4641ac86738c8ddcbf` 上完成 Mac 可执行的 native/包/升级/回滚/边界/性能/全量复验，修复 4 项跨平台缺陷，192 项覆盖台账与接续记录入库；其余为 Windows/Linux/真实能力等外部条件项。

## 候选与分支

| 项 | 值 |
| --- | --- |
| 冻结接管 SHA | `5c2047392b7451b7d6359d4641ac86738c8ddcbf`（origin/workweb-only tip） |
| 任务分支 | `mac-release-followup`（Gitee origin 已同步；GitHub 镜像待凭据） |
| 被测源码头 | `dc6ed983a45ae4b908a8e4bae42315c9013e68d2`（之后仅文档/回执提交；分支 tip 见 `origin/mac-release-followup`） |
| 源码指纹 | `5af1842736f2f633f4465163a7c72056b0634bdaeca2f0e2f4cc71a0ed1bb359`（1992 文件） |
| 环境 | Mac mini arm64 / macOS 27.2.1 (26B131) / Swift 6.4.2 / SDK 27.2 / Python 3.12.16 / Aqua uid 501 |

## 修复提交

| 提交 | 内容 |
| --- | --- |
| `cc7450a3` | `check_package` 资产路径比较兼容 macOS `/var` 符号链接（假红） |
| `f9aa048b` | AUTH-05 隔离能力报告种子用例改按 `sys.platform` 校验（Windows 写死假红） |
| `7f5b4c31` | macOS 宿主严格 Pyright 清零：5 个 Darwin/POSIX 条件分支文件类型补全 |
| `22d40964` | WorkWeb 技能切换确认框 `close` 事件竞态修复（取消后迟到 close 覆盖新切换） |

## 结果摘要

| 项 | 结果 |
| --- | --- |
| macOS 平台套件 | 233 passed / 0 failed / 0 skipped（含 Windows 跳过 25 项：launcher 11、preflight 8、transport faults 6） |
| helper / Swift / 签名 | arm64 exec `4b977340…`，manifest `e7338e1b…`，cdhash `498cc09f…`，Swift 门禁 9+8，strict 签名通过 |
| TCC | 授权 4/4 granted → 受控样例通过 → `tccutil reset` 后 denied → 恢复后 granted，只读验收再次通过 |
| LaunchAgent | absent→registered→loaded→ready→排空→停止→重启→解绑→absent；无残留，数据保留 |
| 正式包 | 最终 wheel `e4155911…`（2,925,372 B，含 UI 与损坏库修复）；依赖包 `9f743bb4…`（96 wheels）；全新解释器安装 verified；预检六项 ok |
| 安装/升级/回滚 | 旧候选 `3d47cae2`→`5c204739`：v2_0068→v2_0074 迁移、业务读回、跨 schema 回滚拒绝、旧包+旧备份读回、保留数据卸载与复装 |
| WorkWeb | 源码 serve 与包内 omni-web 均进入 WorkWeb；静态资源/旧书签/所有者接口/SSE 连接/重启回读通过；浏览器 smoke 无 pageerror |
| 严格质量门 | Pyright 522/0/0；ruff（agent/src/omni）通过；格式 1698 文件；前端 35 模块；UI 契约；架构守卫 35 |
| 全量复验（最终源码头 + all-extras） | 9478 项：9431 passed / 31 failed / 0 errors / 16 skipped（40:18）；失败串行复跑 4 passed，余 27 项为 Windows/宿主平台族 |
| 性能（最终包） | 冷启动 p50 780.6 ms、热启动 777.5 ms、首字节 p50 1.37 ms、agents p50 9.96 ms、RSS 149 MB、优雅停止 310.3 ms |
| 覆盖台账 | 192 行：pass 154 / env-blocked 30 / not-applicable 8（partial 0） |

## 证据索引（脱敏，可跨设备复核）

| 文件 | 内容 | sha256 |
| --- | --- | --- |
| [mac-release-acceptance-2026-12-10.json](evidence/mac-release-acceptance-2026-12-10.json) | 25 项跳过用例、helper/TCC、LaunchAgent、WorkWeb 包、升级回滚 | `b473274d0fe054b1d6326b7c5553d6de7ac0528ede3fe268ecf0bd7aede9e995` |
| [mac-release-fullsuite-2026-12-10.json](evidence/mac-release-fullsuite-2026-12-10.json) | 默认依赖全量 9450 项与质量门分类 | `9f8c85e5548da6390fa8b258ff89a2df2b49e6f1db3f7c3f25fcae77a2b35094` |
| [mac-release-round2-2026-12-10.json](evidence/mac-release-round2-2026-12-10.json) | 分域种子、OWA 红项、AUTH-05 修复、性能基线 | `876d708df25765d263e8b89cfc44e8d5bdbd63318f7c50e5ddcd6ac987758498` |
| [mac-release-round3-2026-12-10.json](evidence/mac-release-round3-2026-12-10.json) | 严格类型门清零与源码 serve 入口 | `c8917be94987512ba499dd9a0509bfa964632ca04d2c0be60fa0f009d4f88a56` |
| [mac-release-round4-2026-12-10.json](evidence/mac-release-round4-2026-12-10.json) | WorkWeb 技能切换竞态修复与包重建 | `51b5b0d782615463bc7d1fc670e28a67f52811bafd8951b63cb9778e6fb96d96` |
| [mac-release-round5-2026-12-10.json](evidence/mac-release-round5-2026-12-10.json) | 固定包 API/AUTH/WEB 边界与保留数据复装 | `91dd23da54d3420f27112cc4a1b49fcc4ed9a750521f28706532c3b8f7e5d76b` |
| [mac-release-round6-2026-12-10.json](evidence/mac-release-round6-2026-12-10.json) | 修复分支全量复验与失败分类、文档审计 |
| [mac-release-round7-2026-12-10.json](evidence/mac-release-round7-2026-12-10.json) | API 输入边界实测与覆盖台账逐行映射 |
| [mac-release-round8-2026-12-10.json](evidence/mac-release-round8-2026-12-10.json) | 性能分场景、WorkWeb 视口/主题、初始化副作用、快速开始 |
| [mac-release-round9-2026-12-10.json](evidence/mac-release-round9-2026-12-10.json) | SSE 续读/分页/投影/token 轮换/诊断包 |
| [mac-release-round10-2026-12-10.json](evidence/mac-release-round10-2026-12-10.json) | 擦除/历史/视觉/记忆/导出导入/入口登记 |
| [mac-release-round11-2026-12-10.json](evidence/mac-release-round11-2026-12-10.json) | 损坏库可诊断修复/并发写/网络观测/WorkWeb 全状态映射 |
| [mac-release-round12-2026-12-10.json](evidence/mac-release-round12-2026-12-10.json) | 最终 wheel 重建/包链/最终全量与性能 |
| [mac-release-round13-2026-12-10.json](evidence/mac-release-round13-2026-12-10.json) | 浏览器页面组/键盘可访问/上下文窗口/Shell 分类 |
| [mac-release-round14-2026-12-10.json](evidence/mac-release-round14-2026-12-10.json) | 174 项功能目录登记与 OpenAPI/页面组核对 |
| [mac-release-round15-2026-12-10.json](evidence/mac-release-round15-2026-12-10.json) | CORE 边界/取消映射与 AUTH-05 环境登记 |
| [mac-release-round16-2026-12-10.json](evidence/mac-release-round16-2026-12-10.json) | 隔离小卷磁盘压力与恢复 |
| [mac-release-round17-2026-12-10.json](evidence/mac-release-round17-2026-12-10.json) | 跨工具批量/同环境失败比对/真实能力 env-blocked 登记 |
| [mac-release-round18-2026-12-10.json](evidence/mac-release-round18-2026-12-10.json) | 长中文/审查/OWA 贯通与跨平台 env-blocked 收口 |
| [mac-release-round19-2026-12-10.json](evidence/mac-release-round19-2026-12-10.json) | API-08 兼容实测与 SOAK-07 终审材料 | `fa50f94502dacb1163443db763210e1bcc1ca5926f39c9ae5ee84e4d37e7db20` |
| [mac-release-coverage-2026-12-10.csv](evidence/mac-release-coverage-2026-12-10.csv) | 192 项覆盖台账 | `ad007e9713c42185c0bb698fe316ab05055ff11ec22e56e8d3917bcc6d85ff4b`（Git/LF 归档；Mac 保存的 CRLF 字节为 `40e8c3a592c41cead598e3ac5b5d41955f3c183053582a7cc7d5dc0c188a5650`） |
| [release-ledger-corrected-2026-12-10.csv](evidence/release-ledger-corrected-2026-12-10.csv) | 校正后的 192 项逐项证据归属台账 | `224aeb70d1c8a414ac6c8568dbea58bfeeb1e3cb96a3e2dd96ccc0f6c6b58f22` |
| [mac-release-continuation-2026-12-10.json](evidence/mac-release-continuation-2026-12-10.json) | 本机接续记录 | `670fd13e49f0031cc18fa3758acce5f4c6278a10146100d1f573258494453b13` |

原始 JUnit、日志、pyright JSON、截图与构件留本机私有目录 `temp/build/mac-release-2026-12-10/`，不入库。

## 仍欠外部条件

| 项 | 责任方 | 下一条命令/入口 |
| --- | --- | --- |
| Windows 干净机、UIA、前台 Worker、真实服务 | Windows 集成方 | `uv run --no-sync python scripts/ci_v2.py --windows-repository native/remaining` |
| Linux X11/Wayland、dbus_next、用户服务 | 原生 Linux | `uv run --no-sync pytest -q -n 0 agent/tests/v2/platforms/linux`（装 desktop-linux extra） |
| 容器构建/运行 | 有 Docker 引擎主机 | `docker build -f deploy/v2/Dockerfile -t omnioperator:v2 .` + `scripts/check_v2_container.py` |
| 真实模型/账号/设备/计费 | 所有者授权环境 | 按 `docs/v/reference/ACCEPTANCE.md` 场景执行 |
| 锁屏/睡眠恢复 | 所有者 GUI 窗口 | 解除 IOKit 断言后按 MAC-MINI-HANDOFF 探针流程 |
| 干净机 Gatekeeper/公证 | 所有者（延期范围） | Developer ID 签名+公证+干净机 `spctl` 取证 |
| GitHub 镜像 | 所有者凭据 | `git push github mac-release-followup`（同 SHA） |

## 复跑起点

```sh
cd /Users/chenfeng/xm/omni-release-mac.j5ITrv   # 本机 worktree（保留）
uv run --no-sync pytest -q -n 0 agent/tests/v2/platforms/macos
uv run --no-sync pytest -q -n 0 agent/tests/v2/ui/test_workweb_skills.py
uv run --no-sync python -m pyright --project pyrightconfig.strict.json
uv run --no-sync python scripts/check_package.py
```

接续记录见 [mac-release-continuation-2026-12-10.json](evidence/mac-release-continuation-2026-12-10.json)；逐项台账见 [release-ledger-corrected-2026-12-10.csv](evidence/release-ledger-corrected-2026-12-10.csv)（原 [coverage.csv](evidence/mac-release-coverage-2026-12-10.csv) 保留为采集时原始回执）。

## 校正注记（2026-12-10 Windows 收尾轮，原文保留）

1. 证据索引原有 3 处过期/串号引用，已按当前字节校正：round19 由 round6 文件哈希 `7a280cf1…` 校正为 `fa50f945…`；CSV 由 round6 时点 CRLF 哈希 `90530574…` 校正为 Git/LF 归档 `ad007e97…`（原 Mac CRLF 字节为 `40e8c3a5…`，内容一致）；continuation 由 `d824102f` 时点版本 `72847448…` 校正为 `670fd13e…`。原始回执未改动，勘误明细见 [windows-ledger-correction-2026-12-10.json](evidence/windows-ledger-correction-2026-12-10.json)。
2. 结果段「9478 项：9431 passed / 31 failed / 16 skipped」的实际回执是 round12（源码头 `dc6ed983`）；[mac-release-fullsuite-2026-12-10.json](evidence/mac-release-fullsuite-2026-12-10.json) 记录的是默认依赖 9450 项运行（9290/102/42/16，运行头 `080fc672`，最近源码 `cc7450a3`，且 `080fc672` 是 `dc6ed983` 的祖先），不得与最终全量混用。
3. 192 行台账的逐行证据归属已校正到实际源码提交（22d40964 112 行、dc6ed983 51 行、not-run 8 行、3d47cae2 6 行、a43a58d0 6 行、5c204739 5 行、cc7450a3 2 行、7f5b4c31 1 行、f9aa048b 1 行），status 仍为 pass 154 / env-blocked 30 / not-applicable 8；原始 CSV 保留不改。
