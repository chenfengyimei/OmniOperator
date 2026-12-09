# OmniWeave Phase 7 当前进度

2026-11-29 · Windows 集成

集成候选 7022d6fba124059e62d28fb2dd0eb868fd8889e8 的全量为 8915 通过、0 失败、0 错误、28 跳过。Windows 候选闸门暂未通过，阻塞见候选回执。Windows 包生命周期和 Mac 复验已登记。下方 7a–7e 保留各批次的原验证记录。[当前候选交接](HANDOFF.md#windows-集成候选与-mac-复验)

核对时 Windows 的 `v2` 与 Gitee `origin/v2` 同为 `1132ba54`，迁移头 `v2_0068`，169 张声明表。OWA 的最后一批生产变更是 `f6049f3a`，`5b5e66c5` 随后修正迁移守卫。交接应从发布收尾继续。[任务台账](STATUS.md) · [可复制交接提示词](OMNIWEAVE-HANDOFF-PROMPT.md#当前接续提示词)

| 批次 | 当前进度 |
| --- | --- |
| 7a 验收矩阵 | T01、T02 有相关用例，待按验收标准逐项核对。T05、T07 部分取证。T10 的 SSE 已对齐真实 HTTP 断线续接用例。T13 发布仍在进行。[发布矩阵](evidence/owa-release-matrix.json) |
| 7b 离线全量 | `d85288b2`，4 个 worker，3556.37 秒。**8719 通过、151 失败、28 跳过**。当前 `1132ba54` 尚缺同源码的通过结果。[全量证据](evidence/owa-phase7-full-suite-2026-11-29.json) |
| 7c 配对基准 | 待完成。技术规格 §19 的三个方案是 V2 默认、V2 显式 `delegate_task`、OWA。离线路由每方案至少 30 次，固定种子、延迟和故障序列，真实模型结果单独登记。[技术规格 §19](architecture/OMNIWEAVE-ARCHITECTURE-SPEC-V1.0.md#19-测试评估与性能基准) |
| 7d Windows 包生命周期 | `1132ba54` wheel 和 99 个锁定依赖已离线构建。本机独立新装、`v2_0067 → v2_0068` 升级、备份恢复演练和保留数据卸载已验证。干净 Windows 待验。[生命周期证据](evidence/owa-phase7-windows-lifecycle-2026-11-29.json) |
| 7e 平台与常驻 | Mac mini 已登记两轮官方升级 `v2_0064 → v2_0066 → v2_0068`，终轮 wheel `dec4e828…`，回执和预检均已登记。最终候选的独立机器、原生平台范围与 24 小时采样待补。[Mac mini 证据](evidence/owa-macos-8h-2026-11-29.json) |

## 7b 失败复核

- **119 项 UI**，分布在 34 个文件。用同一开发环境串行运行 `test_workbench_chat_memory_and_theme[light-760]`，`19683d98` 与 `1132ba54` 都在 760px 下由打开的 `#sessions-panel` 拦截发送按钮点击。其余 UI 失败需要按调用点核对。`master` 的 `aed82569`、`b63a5764`、`bd11ed27` 可参考。
- **29 项迁移守卫**，`5b5e66c5` 已补齐 169 张声明表断言。修复后历史专项为 113 通过、1 项隔离安装失败。
- **1 项隔离安装**，`1132ba54` 上用 pytest `pythonpath` 指定本检出源码，避免向子进程传入仓库源码的 `PYTHONPATH`，同一 nodeid 串行复验通过。向子进程传入源码 `PYTHONPATH` 后，复现了 `platformdirs` 与 `omni.fixture_console` 导入错误。
- **2 项作业与 Watchdog**，历史隔离串行复跑均通过，触发条件待确认。[完整分类、nodeid 和 JUnit 哈希](evidence/owa-phase7-full-suite-2026-11-29.json)

## 7d Windows 回执

- 当前 wheel SHA-256 `4e380e4b3ddaf6e7da1c595ce8548c9a89bb2839de6dedc102eb6a4d22af0550`。
- 依赖包清单 SHA-256 `71f8e4b206133b948bf9f400b49f53fb4be5c1587270fdfe4870b839f9a1a898`，99 个 wheel 已对照当前锁定导出。
- `check_v2_installation.py` 核对独立维护器、候选解释器和命令包装。首次卸载返回 `uninstall_cleanup_pending`，检查器第二次尝试完成，数据库和备份清单 SHA 保持。
- 跨 schema 链从 `be038549` 的 `v2_0067` 开始。官方命令完成暂存、独立依赖环境、冒烟、备份、恢复演练、迁移、切换和启动器 `doctor`。恢复样本保持 `v2_0067`，升级实例为 `v2_0068`，两份库的完整性为 `ok` 且外键错误为 0。直接跨 schema 回滚返回 `rollback_schema_mismatch`。卸载第二次完成并保留数据库和备份。
- 候选 `assess` 使用已登记的本机生命周期报告和部分清单。`ready_for_windows_offline_review=false`（exit 1），全量、类型检查、Ruff、Python 格式、前端、打包合同与业务 UI 的同源回执待补。
- Windows 本机原始回执目录 `D:\xm\tmp\owa7d-1132ba54-d27398`。

本次任务状态、仓库布局、候选闸门和隔离安装专项合计 33 项通过。状态页与索引检查通过。

## 接续顺序

1. 先处理 v2 的 UI 失败与 28 项跳过的前置条件。对每个代表性 nodeid 保留独立 BrowserContext、临时数据库、原断言与超时。
2. 最终候选冻结后，按现有离线规程执行一次完整 pytest，保留同 SHA 的收集清单、JUnit、退出码与耗时。候选闸门要求零失败、零错误、零跳过。
3. 补齐 T01/T02 的逐条映射、7c 配对运行和 7e 外部验收。发布判断以同一候选的源码、产物与回执为准。
