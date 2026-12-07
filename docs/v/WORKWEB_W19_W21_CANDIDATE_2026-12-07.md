# W19–W21 候选：3d47cae2

2026-12-07（UTC+8）。在 W19–W21 开发收尾完成后冻结的候选。源码从共享工作树固化到独立检出
`D:\xm\oo-w19w21-3d47cae2`，在该检出（Python 3.12 独立 venv）完成同源全量与候选检查；不改变共享工作树里其他会话的在途修改。

## 源码与包

| 项 | 值 |
| --- | --- |
| 候选提交 | `3d47cae22001178964beed3d9b9acbe88650a04c` |
| 基线提交 | `74b12be1a046e27e4e34154d1f1f73a3057f408e` |
| 上一候选 | `d6bf8d441a11d86a0af5e621395422350ffc6260`（W18） |
| 候选树 | `9e09d699eadc21720142b2bdd9ce702003fb0141` |
| 源码指纹 | `8b2aff4d10d3876505947874e2ed0f7903c7da0bd88f16d3161d1e57aecbcb11` |
| 相对上候选改动 | 29 个文件（含另一会话并入的看板视图） |
| 候选 bundle | `candidate.bundle`，718540 字节，sha256 `14b18a73812e6d135ff7e3c496d5540d1c94e7637829286f697da09f6d8fe1cc`（相对基线的增量包） |
| wheel | `omnioperator-0.1.0-py3-none-any.whl`，3334656 字节，sha256 `4c34457e0733b4da751c46107db0580b08c7299535a0a2ebba3014accfa52717` |
| 包内资源 | 161 项；`c48c60408faa8ecf7b2f239bfc25b2e7c421c9c5786bbc0620f940d1c1637b6c` |
| Dockerfile COPY 输入重建 wheel | 与候选 wheel 同一 sha256 `4c34457e0733b4da751c46107db0580b08c7299535a0a2ebba3014accfa52717`（运行时容器仍未验证） |

候选包含 W19 MCP 授权链接隔离、W20 运行快照「本轮工具」与六个既有会话预填入口、W21 默认入口日常收口用例，以及另一会话交付的进展／任务看板视图（`WorkWeb/ui/work-board.js`、`board.css` 等，按其自身验证保留并由本候选的全量与包内业务复验覆盖）。

## 同源全量

- 集合：`9213` 项（`--collect-only -q -n 0`）。
- 全量：`9185 passed, 28 skipped, 6 warnings in 4344.19s (1:12:24)`，JUnit `full.xml` 1466837 字节。
- 失败 0；跳过 28 项为 Windows 平台跳过（原生桌面／输入法等平台条件），不是本批功能偶发。

## 候选闸门（`v2_candidate_gate.py assess`）

`ready_for_windows_offline_review = false`；唯一 blocker：

```
["full_pytest:ValueError:full_suite_has_failures_or_skips"]
```

即 `full_suite_has_failures_or_skips`：闸门要求全量零失败且零跳过，而 Windows 上 28 个平台用例按设计跳过，结构上无法满足。除该项外其余 7 项检查均通过：

| 检查 | 结果 |
| --- | --- |
| strict_types | Pyright 分析 521 个文件，0 错误、0 警告（`26.5` s） |
| ruff | `agent/src/omni` 通过 |
| python_format | `agent/src/omni`、`agent/tests`、`agent/scripts`、构建脚本通过 |
| frontend | 115 个 ES 模块语法通过 + 事件流 Node 测试 |
| package | 候选 wheel、sdist 转 wheel、隔离导入三链一致；包内资源 161 项 |
| windows_lifecycle | 全新隔离安装、启动器、当前版本与保留数据卸载 verified；`installation.json` |
| business_ui | 包内 WorkWeb 业务 14 项通过（含 W19 OAuth 回环、W20 快照、看板适配的上下文页） |

## 隔离升级（前候选 → 候选）

从上一候选同源的 W17 wheel（sha `79358c9d…`，schema `v2_0067`）升级到本候选（`v2_0068`）：升级前 seed 的 Agent 记录保留，迁移 `v2_0067 → v2_0068` 并重新 seal；候选启动、回滚到旧 wheel、旧 runtime doctor、卸载后数据保留均 verified（14 个阶段），见 `upgrade.json`。

## 未验证发布闸门

`["real_accounts", "real_devices", "native_desktop", "72h", "other_platforms"]`：真实账号、真实设备、原生桌面、72 小时与其它平台仍需按 RC、WIN、MAC、LINUX、SOAK 处理。

## 证据位置

全部本机回执在 `output/integration-w19w21-2026-12-07/`：`source.json`、`collected.json`、`full.xml`/`full.log`、`*-gate.json`、`manifest.json`、`assessment.json`、`package/`、`installation.json`、`upgrade.json`、`business-ui.xml`、`docker-context.json`、`candidate.bundle`、`freeze.json`。证据清单见 [证据 JSON](evidence/workweb-w19-w21-candidate-2026-12-07.json)。
