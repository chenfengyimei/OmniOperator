# OmniOperator Mac mini 最终交付（2026-12-10）

一句话：在冻结提交 `5c2047392b7451b7d6359d4641ac86738c8ddcbf` 上完成 Mac 可执行的全部验收项，取得 5 项修复、同源全量/包/原生/升级回滚/性能证据，192 项台账收口，剩余外部条件项已登记接续。

## 1. 候选身份

| 项 | 值 |
| --- | --- |
| 冻结接管 SHA | `5c2047392b7451b7d6359d4641ac86738c8ddcbf`（origin/workweb-only tip，已核对） |
| 任务分支 | `mac-release-followup`（Gitee origin 已同步；GitHub 镜像未推：外部凭据/网络） |
| 被测源码头 | `dc6ed983a45ae4b908a8e4bae42315c9013e68d2`（之后仅文档/回执提交） |
| 源码指纹 | `5af1842736f2f633f4465163a7c72056b0634bdaeca2f0e2f4cc71a0ed1bb359`（1992 文件） |
| 最终 wheel | `e415591164978300ce8e009a5b1fd921da2245fe2f85661af954706780704570`（2,925,372 B） |
| 依赖包 | `9f743bb4f220828707a423dce096165c17ae70baa6497108bacd285a8893d61d`（96 wheels，darwin/arm64/py3.12） |
| helper | exec `4b97734096030f2ed43240ec91e7a57b69ff5764e9b0e391b7ec59b53327ec15`；manifest `e7338e1b…`；cdhash `498cc09f…`；arm64 ad-hoc，strict 签名通过 |
| 环境 | Mac mini arm64 / macOS 27.2.1 (26B131) / Swift 6.4.2 / SDK 27.2 / Python 3.12.16 / Aqua uid 501 |

## 2. 缺陷修复（5 项）

| 提交 | 内容 | 回归 |
| --- | --- | --- |
| `cc7450a3` | check_package 资产路径兼容 macOS `/var` 符号链接 | 打包门复跑通过 |
| `f9aa048b` | AUTH-05 隔离能力报告不绑定 win32 | 11 项通过（含调用方） |
| `7f5b4c31` | macOS 宿主严格 Pyright 清零（5 文件条件分支类型） | 522/0/0；调用方 384 passed |
| `22d40964` | WorkWeb 技能切换确认框 close 事件竞态 | 技能 UI 6 + 相邻 8 passed；包重建 |
| `dc6ed983` | 损坏数据库改为可诊断 `database_corrupt` 错误 | 23 passed（含 2 新增）+ 调用方 39 passed |

## 3. 验收结果

| 项 | 结果 |
| --- | --- |
| macOS 平台套件 | 233 passed / 0 failed / 0 skipped（含历史跳过 25 项：launcher 11、preflight 8、transport faults 6） |
| helper/Swift/签名 | arm64 重建；Swift 门禁 9+8；codesign --verify --strict 通过；固定位置安装与预检互证 |
| TCC | 4/4 granted → 受控样例通过 → tccutil reset 后 denied → 恢复 granted；只读验收再次通过 |
| LaunchAgent | absent→registered→loaded→ready→排空→停止→重启→解绑→absent；无残留、数据保留 |
| 正式包 | 最终 wheel 全链：check_package（51 资源）、全新解释器安装 verified、升级链全过、预检六项 ok、包内 WorkWeb/所有者接口 smoke 通过 |
| 升级与回滚 | 3d47cae2(v2_0068)→5c204739(v2_0074)：备份/演练/迁移/切换、业务读回、跨 schema 回滚拒绝、旧包+旧备份读回、保留数据卸载与复装 |
| WorkWeb | 源码 serve 与包内 omni-web 均进入 WorkWeb；静态/旧书签/所有者接口/SSE 连接续读/重启回读通过；浏览器 4 视口/主题/键盘/可访问/长中文草稿通过 |
| 严格门 | Pyright 522/0/0；ruff（agent/src/omni）通过；格式 1698 文件；前端 35 模块；UI 契约；架构守卫 35 |
| 同源全量 | 9478 项：9431 passed / 31 failed / 0 errors / 16 skipped（40:18）；失败串行 4 项 UI 波动通过，余 27 项 Windows/宿主平台族（含基线对照 3/3 同族） |
| 性能 | 冷启动 p50 780.6 ms、热启动 777.5 ms、首字节 1.37 ms、agents p50 9.96 ms、RSS 148.9 MB、优雅停止 310.3 ms、200 请求 0 个 5xx |
| 覆盖台账 | 192 行：pass 154 / env-blocked 30 / not-applicable 8（partial 0） |
| 稳定性 | 引用所有者签收的候选 D：17.268 小时 / 1,034 样本 / 0 失败（[签收回执](evidence/soak-owner-acceptance-2026-12-09.json)） |

## 4. 证据索引（sha256）

| 文件 | sha256 |
| --- | --- |
| [mac-release-acceptance-2026-12-10.json](evidence/mac-release-acceptance-2026-12-10.json) | `b473274d0fe054b1d6326b7c5553d6de7ac0528ede3fe268ecf0bd7aede9e995` |
| [mac-release-arch-review-2026-12-10.json](evidence/mac-release-arch-review-2026-12-10.json) | `e71e386e9df8b2af981b9bf764b364b7e0a1cb03e7675039d7118153029f5e72` |
| [mac-release-continuation-2026-12-10.json](evidence/mac-release-continuation-2026-12-10.json) | `670fd13e49f0031cc18fa3758acce5f4c6278a10146100d1f573258494453b13` |
| [mac-release-feature-registry-2026-12-10.json](evidence/mac-release-feature-registry-2026-12-10.json) | `138de34084ee0fcd05e1a32c250642838790142a4a043723afcecc306f313295` |
| [mac-release-fullsuite-2026-12-10.json](evidence/mac-release-fullsuite-2026-12-10.json) | `9f8c85e5548da6390fa8b258ff89a2df2b49e6f1db3f7c3f25fcae77a2b35094` |
| [mac-release-owa-traceability-2026-12-10.json](evidence/mac-release-owa-traceability-2026-12-10.json) | `998f3fbedf61bc02fe2f1f163b70b22c1b58039de0943248bde214401e81a2c5` |
| [mac-release-round10-2026-12-10.json](evidence/mac-release-round10-2026-12-10.json) | `5adafb5dd24d547e143972ea2ed76c416d021f9309bd273a39a762f76c223dd2` |
| [mac-release-round11-2026-12-10.json](evidence/mac-release-round11-2026-12-10.json) | `198ee8a5909ad12ddf9a8af2074a931aff4b86840a4d3c8eb9bff43d331f6ed3` |
| [mac-release-round12-2026-12-10.json](evidence/mac-release-round12-2026-12-10.json) | `8fa27d76c96842bad6443dfe0d89d44dffd48a1028daa908da336d64c0420990` |
| [mac-release-round13-2026-12-10.json](evidence/mac-release-round13-2026-12-10.json) | `204ce92f8673b1c6df4e877e27a5aef2e7402571d22643999d96ae26a6c3ae07` |
| [mac-release-round14-2026-12-10.json](evidence/mac-release-round14-2026-12-10.json) | `7cd0d77b2875fd8eb1946030ea207f8a5401eb359a2b53645aa742553f4d5af0` |
| [mac-release-round15-2026-12-10.json](evidence/mac-release-round15-2026-12-10.json) | `ba89e9f163f5db8de06b12ca9b3fa40f17608cf3e91c6cd2eb1e370a87308b56` |
| [mac-release-round16-2026-12-10.json](evidence/mac-release-round16-2026-12-10.json) | `b38a1f0bb70f9390ea2818b7bcc2625fdb46890cf4f752ff4439aa4ecfab8e42` |
| [mac-release-round17-2026-12-10.json](evidence/mac-release-round17-2026-12-10.json) | `01e452ea7f52ca345e74bec05f7990fad58b1104c1cfd2f6434c6b7ff830418d` |
| [mac-release-round18-2026-12-10.json](evidence/mac-release-round18-2026-12-10.json) | `b35922c0e271a29954d779c4e7e9a2a4dfc631a97e38f191ff53ba144d4bdb07` |
| [mac-release-round2-2026-12-10.json](evidence/mac-release-round2-2026-12-10.json) | `876d708df25765d263e8b89cfc44e8d5bdbd63318f7c50e5ddcd6ac987758498` |
| [mac-release-round3-2026-12-10.json](evidence/mac-release-round3-2026-12-10.json) | `c8917be94987512ba499dd9a0509bfa964632ca04d2c0be60fa0f009d4f88a56` |
| [mac-release-round4-2026-12-10.json](evidence/mac-release-round4-2026-12-10.json) | `51b5b0d782615463bc7d1fc670e28a67f52811bafd8951b63cb9778e6fb96d96` |
| [mac-release-round5-2026-12-10.json](evidence/mac-release-round5-2026-12-10.json) | `91dd23da54d3420f27112cc4a1b49fcc4ed9a750521f28706532c3b8f7e5d76b` |
| [mac-release-round6-2026-12-10.json](evidence/mac-release-round6-2026-12-10.json) | `7a280cf193352a3e199a92eb9f5019111a14e16f8cea003e52f7a4b3f7bc8232` |
| [mac-release-round7-2026-12-10.json](evidence/mac-release-round7-2026-12-10.json) | `abcdff380d2e1cf24a9bd1c3fee114a5e70eac8f44da01c9bb363babce1f0323` |
| [mac-release-round8-2026-12-10.json](evidence/mac-release-round8-2026-12-10.json) | `dfce8b1564bd40a1cfa2700008ef17b3c1e413ef1033855048a11b1629407d15` |
| [mac-release-round9-2026-12-10.json](evidence/mac-release-round9-2026-12-10.json) | `7c37ba4b41e5752b05f1487d1cd81e57dd035571cea053b9ef0897f648804a6e` |
| [mac-release-round19-2026-12-10.json](evidence/mac-release-round19-2026-12-10.json) | `fa50f94502dacb1163443db763210e1bcc1ca5926f39c9ae5ee84e4d37e7db20` |
| [mac-release-coverage-2026-12-10.csv](evidence/mac-release-coverage-2026-12-10.csv) | `40e8c3a592c41cead598e3ac5b5d41955f3c183053582a7cc7d5dc0c188a5650`（Mac 保存 CRLF 字节；Git/LF 归档为 `ad007e9713c42185c0bb698fe316ab05055ff11ec22e56e8d3917bcc6d85ff4b`） |
| [release-ledger-corrected-2026-12-10.csv](evidence/release-ledger-corrected-2026-12-10.csv) | `224aeb70d1c8a414ac6c8568dbea58bfeeb1e3cb96a3e2dd96ccc0f6c6b58f22`（校正后台账，192 行逐项证据归属） |
| [windows-ledger-correction-2026-12-10.json](evidence/windows-ledger-correction-2026-12-10.json) | `67d7796e5a96586a3587b05e53a92035517928dfc416c583205b1ad7ca8034cd`（校正回执：归属、哈希引用、字节形式与全量数字勘误） |

原始 JUnit、日志、pyright JSON、截图、诊断包与小卷镜像留在本机私有目录 `temp/build/mac-release-2026-12-10/`（不入库）。

## 5. 外部欠项（env-blocked 30 项）

| 类别 | 条目 | 负责人 | 下一条命令/入口 |
| --- | --- | --- | --- |
| Windows 原生 | HOST-01/02/03、TOOL-06、BIZ-08、FAULT-09、E2E-07 等 | Windows 集成方 | `uv run --no-sync python scripts/ci_v2.py --windows-repository native/remaining` |
| Linux 原生 | HOST-06/07/08、LINUX dbus_next | 原生 Linux | 装 desktop-linux extra 后跑 platforms/linux |
| 容器 | HOST-09/10、AUTH-05 | 有容器引擎主机 | docker build + check_v2_container / 隔离后端探测 |
| 真实模型/账号/设备 | MODEL-05/10/11、BIZ-03/04/05/06/07/09/10、WEB-10、E2E-01/02～06 | 所有者授权环境 | 按 ACCEPTANCE 清单执行 |
| 稳定性/权限 | SOAK-01/02/04/05（24h 后续轮次）、AUTH-10（秘密字面量） | 所有者 | 独立发布轮次/提供私有字面量 |
| 发布 | 干净机 Gatekeeper/公证、GitHub 镜像 | 所有者 | 延期范围；`git push github mac-release-followup` |

## 6. 回滚演练与支持范围

- 回滚演练：跨 schema 指针回滚被 `rollback_schema_mismatch` 拒绝；数据回滚 drill 将备份恢复到新目录并以旧 wheel 读回会话/待办/对象；保留数据卸载后复装读回默认 Agent。
- 支持范围：本机为 ad-hoc 签名开发构建，未公证；公开分发、干净机 Gatekeeper 与系统域服务不在本机已验范围。WorkWeb 为唯一正式界面，V1/V2 旧界面归档保留并 307 重定向。
- 发布就绪：本机可执行项与同源证据齐备，最终发布由所有者按同源门槛确认。

## 7. 复跑命令

```sh
cd /Users/chenfeng/xm/omni-release-mac.j5ITrv
uv run --no-sync pytest -q -n 0 agent/tests/v2/platforms/macos
uv run --no-sync pytest -q -n 0 agent/tests/v2/ui/test_workweb_skills.py
uv run --no-sync python -m pyright --project pyrightconfig.strict.json
uv run --no-sync python scripts/check_package.py
uv run --no-sync pytest -q  # 默认 4 worker，全量约 40 分钟
```

接续记录：[mac-release-continuation-2026-12-10.json](evidence/mac-release-continuation-2026-12-10.json)；逐项台账：[coverage.csv](evidence/mac-release-coverage-2026-12-10.csv)。

## 8. 校正注记（2026-12-10 Windows 收尾轮，原文保留）

本节只更正索引与归属，不替换任何原始回执；原始回执照采集时内容归档。

1. **全量数字归属。** 第 3 节「同源全量 9478 项：9431 passed / 31 failed / 16 skipped（40:18）」的实际载体是 [mac-release-round12-2026-12-10.json](evidence/mac-release-round12-2026-12-10.json)（源码头 `dc6ed983`）；[mac-release-fullsuite-2026-12-10.json](evidence/mac-release-fullsuite-2026-12-10.json) 记录的是**默认依赖**下 9450 项运行（9290 passed / 102 failed / 42 errors / 16 skipped，41:53），其运行头 `080fc672` 的最近源码祖先是 `cc7450a3`，且 `080fc672` 是 `dc6ed983` 的祖先而非其后回执提交。两处数字各自算术自洽，引用时不得互换；`PROJECT_RELEASE_FOLLOWUP_PLAN.md` 中候选 D 的 `-n 2` 9431 passed/17 failed/28 skipped 与本轮 9478 项全量无关。
2. **台账归属。** 原 `coverage.csv` 192 行 `tested_sha` 均填 `5c204739`，与逐行证据实际产出的源码状态不符。已按 git 逐版台账把每行归属到其最后实质更新轮次的源码提交，输出 [release-ledger-corrected-2026-12-10.csv](evidence/release-ledger-corrected-2026-12-10.csv)：`22d40964` 112 行、`dc6ed983` 51 行、`not-run` 8 行、`3d47cae2` 6 行、`a43a58d0` 6 行、`5c204739` 5 行、`cc7450a3` 2 行、`7f5b4c31` 1 行、`f9aa048b` 1 行；status 仍为 pass 154 / env-blocked 30 / not-applicable 8。原 CSV 保留不改，字节形式记录为：Mac 保存 CRLF `40e8c3a5…`、Git/LF 归档 `ad007e97…`，两者内容一致。
3. **哈希引用。** 本文件原第 51 行接续 JSON 哈希 `e9871b73…` 对应上一提交 `569f8e5f` 版本，现校正为 `670fd13e…`；证据表补入 round19。收尾文档另有 3 处过期/串号引用，见 [windows-ledger-correction-2026-12-10.json](evidence/windows-ledger-correction-2026-12-10.json)。
4. **索引缺口。** 本证据表原先未列 round19，收尾文档未列 arch-review / feature-registry / owa-traceability / soak-owner-acceptance；round2/7–18 的 `coverage_ledger.sha256` 与 continuation `receipts[3]` 属各自时点台账快照，保留为历史快照，以校正回执和新台账为准。
5. **复算与复跑。** 校正由 `docs/v/evidence/windows-ledger-correction-2026-12-10.json` 记录，生成脚本在 Windows 收尾轮私有证据目录 `audit/scripts/`（不入库），可用同一 git 历史复跑。
