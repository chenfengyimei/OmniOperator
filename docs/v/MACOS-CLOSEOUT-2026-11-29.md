# Mac mini 收尾交接清单（2026-11-29）

一句话状态：Mac mini 上 OmniOperator v2 的全部已完成且已验证的工作均已汇入 `origin/v2`；本地没有尚未汇入的已验证工作；本清单由 `macos-closeout` 分支承载，Windows 负责汇入与推送 `v2`。冻结候选 SHA 到达后的 Mac 侧流程见 §8。

## 1. 远端分支与完整 SHA

| 分支 | 完整 SHA | 说明 |
| --- | --- | --- |
| `origin/v2` | `abe89e14743abece434c7c808d58a76406a0b51f` | 集成基线；Mac 全部已验证工作已在其中，本地 `v2` 与其零差异 |
| `origin/macos-helper-tcc` | `c9c27acf8bc7367cad4267f1782070fb30b8c1ad` | 2026-11-28 候选闭环证据分支；已合入 v2，远端保留 |
| `origin/master` | `7467bb443710142bba88bc0fbb55fe173fb4470a` | 参照 |
| `origin/v1` | `8184ff3148a17b27765560ecb0d51a9de811985e` | 参照 |
| `macos-closeout`（本轮新建） | 推送后见远端 | 本清单 + 后续冻结候选回执的文档分支，Windows 决定合入 v2 时点 |

## 2. 本轮会话（2026-11-29）基线与提交

- 基线：`55ab358d`（02:38）→ `abe89e14`（15:35），期间远端演进到迁移头 `v2_0068`（Windows 批次 7b，全量 8719 通过，`4ba5d1d1`）。
- Mac 提交（全部已推送，完整 SHA 与本地时间）：

| 完整 SHA | 时间 | 内容 |
| --- | --- | --- |
| `148b68de2c85087b86cee95d748b2f4ffce95e47` | 02:45 | helper 启动时限与回收修复（接入等待共享单调截止时间、取消回收 launcher、确认退出后全关传输） |
| `4d38054cc79347f70421fc55a6d70d8fbae81418` | 03:19 | 可重跑传输故障与双流争用专项（真实 launch_helper 注入三边界 + desktop_cleanup_pending 确定性） |
| `903e10b2b6e1d3a6a3005f3eb9a1b9f80032b434` | 03:24 | terminal/managed 代次派发门（open 捕获 epoch、authorize 边界复核） |
| `988de354767ea9448790044612dd6e804b796285` | 03:29 | 候选只读预检脚本 + 五态区分 |
| `a6d1d1e75a38b6c6348664e65befba7fd3e46038` | 03:31 | 预检补运行对齐（runtime/current.json 同源与 schema 对齐） |
| `1210e79ad60f99bc49d8442166e24c06b2b49f5c` | 03:32 | 八小时交接证据登记 |
| `93ddfb4ccc0cd7060b5a2eacf067cc10ca95ee7c` | 14:59 | 部署实例官方路径升级 v2_0064→v2_0066（wheel 3578decb…） |
| `1132ba5442d975422f2b9c92a057ba3b1875c8d7` | 15:01 | 第二轮官方升级 v2_0066→v2_0068（wheel dec4e828…） |
| `2d02b9cce9a4d8a4e0097215b9c5d182b2b7711b` | 15:33 | 锁屏/睡眠会话状态实测（半程） |
| `abe89e14743abece434c7c808d58a76406a0b51f` | 15:35 | 锁屏恢复实测收口 + 实写闭环 |

- 改动范围：
  - 生产源码：`agent/src/omni/adapters/platform/desktop/macos_launch.py`、`agent/src/omni/application/terminals.py`
  - 脚本：`agent/scripts/preflight_macos_candidate.py`（新增）
  - 测试：`test_v2_macos_launcher.py`（+3 回归）、`test_v2_macos_transport_faults.py`（新增 6）、`test_v2_terminal_epoch_gate.py`（新增 4）、`test_v2_preflight_macos.py`（新增 8）
  - 文档/证据：`docs/v/evidence/owa-macos-8h-2026-11-29.json`、`docs/v/tasks.json` MAC 行、`STATUS.md`、索引

## 3. 合入顺序（Windows 侧执行）

1. `v2` 已包含全部 Mac 工作——无需额外汇入动作，正常推进即可。
2. `macos-closeout` 仅含本文档（纯 docs，与源码零冲突面），Windows 可在任意时点合入 `v2`，或仅作为阅读分支保留；后续冻结候选回执继续追加到该分支。
3. 如 Windows 需要重新组织 Mac 提交（rebase），受影响专项已在各批次验证，重放后只需复跑 §4 列出的专项。

## 4. 专项与真机结果（本轮，汇总）

| 批次 | 专项结果 | 真机结果 |
| --- | --- | --- |
| helper 生命周期修复（`148b68de`） | 3 条新回归旧码全红→修复后 launcher 11 / desktop caller 31 / macos 平台 219 全绿 | 真实 LaunchServices helper 每周期无描述符泄漏、取消无孤儿 |
| 传输注入与双流（`4d38054c`） | 6 专项 4.4s 确定性；macos 225；bodies/actions 20 | 真实 Darwin 对端：三边界回执结论 + cleanup_pending 拒绝零写帧 + 恢复实写 |
| 终端代次门（`903e10b2`） | 4 专项；终端 34+6；HTTP 3 | 准入捕获/边界复核/重放历史语义成立 |
| 候选预检（`988de354`/`a6d1d1e7`） | 8 专项（含真实 ad-hoc 签名夹具）；macos 233 | 真机核出部署实例 schema 落后（驱动了升级） |
| 官方升级两轮（`93ddfb4c`/`1132ba54`） | 预检 + 终端门 12 复跑绿 | v2_0064→v2_0066→v2_0068 全链回执；8893/8895 启动演练 200 后干净停止；预检六项全 ok 双对齐 |
| 锁屏实测（`2d02b9cc`/`abe89e14`） | — | 锁屏期间安全降级零崩溃、解锁首探针即全 granted、恢复后真实原生实写闭环 |
| 全量 | 远端批次 7b（`4ba5d1d1`）8719 通过，覆盖本批全部文件 | — |

## 5. 本机分支与工作树盘点（全部保留，未清理）

| 本机分支 | 状态 | 处置 |
| --- | --- | --- |
| `v2`（`abe89e14`） | = `origin/v2` | 当前工作分支 ✓ |
| `macos-helper-tcc`（`c9c27acf`） | = `origin/macos-helper-tcc`，已合入 v2 | 保留 |
| `codex/macos-helper-tcc-r2`（`378456c9`） | 已合入 v2（0 ahead） | 保留；它是 `codex/macos-helper-tcc` 的 31 提交重放交付分支 |
| `codex/macos-helper-tcc`（`983daba5`，31 ahead） | 内容已被 r2 重放合入（git cherry 仅 4 个补丁因 rebase 消解不等价） | **不推送**（会被取代），本机保留 |
| `macos-helper`（`5e50abe8`，1 ahead） | 补丁已在 v2 中等价存在（git cherry `-`） | **不推送**，本机保留 |
| `linux-container-g3`（`32d35898`） | 已合入 v2 | 保留（Linux 会话分支） |
| `macos-release-closeout`（`a85ac83c`） | 已合入 v2 | 保留；检出在 worktree `/Users/chenfeng/Developer/omni-release-closeout` |
| `macos-pty-reclaim`（`3b2dbc74`，28 ahead，19 个源码文件差异） | 旧候选时代（runtime `d9da1ec1`/v0052）历史分支，其证据与源码改动均针对已被取代的 runtime | **不推送**（避免向当前 v2 回灌旧语义），本机保留 |
| worktree `temp/build/base-check`（`18b75b75` detached） | 提交已在 `origin/v2` 历史中 | git-ignored 目录内遗留只读检查工作树，保留 |
| stash `stash@{0}`（linux-container-g3 会话） | 生成的 docs/index 缓存（2026-11-28，可由 `project_index.py` 再生） | 其他会话的改动，**保留不动** |

未提交改动盘点：主检出仅 `?? .zcode/`（本机会话配置，不入库）；无其他会话未提交修改需要保留到提交里。

## 6. 运行中的长验收（收尾时点 2026-11-29 15:40）

- **72 小时正式采样**：soak PID 52892（15:18 起，`--hours 72 --interval 60`，V2 八键限额），判据到期 **2026-12-02 15:18**；收尾时点已 120 样本全 ok（前 2 小时零失败）。实例常驻 serve PID 52863（`dec4e828…` venv，`127.0.0.1:8896`）。中途查报告：`uv run --no-sync python scripts/v2_soak.py report --output …`。原始输出 `temp/build/omni-mac-8h/soak-72h/`。
- 原始回执目录：`temp/build/omni-mac-8h/`（upgrade-receipts/、preflight-20261129.json、preflight-post-v0068.json、lock-probe.jsonl、lock-recovery-watch.jsonl、recovery-write/receipts.json）——不入库，仅本机。

## 7. 剩余阻塞与待验

1. **72h 判据**：2026-12-02 15:18 到期，读取 soak report 定论。
2. **干净机 Gatekeeper**：需干净 macOS 机器（SCOPE 行管辖的发布范围事项），本机无法自验。
3. **睡眠恢复验收**：本机系统睡眠当前被 IOKit 断言阻止（`pmset`: sleep prevented by powerd, oplus_remote_service, UURemote, configd，`sleep 0`）——需断言解除或专用窗口；流程复用 §9 的 recovery-watcher。
4. **冻结候选验证**：等待 Windows 发冻结候选 SHA（流程见 §8）。

## 8. 冻结候选到达后的 Mac 侧流程（既定，Windows 发 SHA 即启动）

1. `git fetch origin && git worktree add temp/build/candidate-<sha前8> <完整SHA>`——独立工作树验证，不动主检出。
2. 按当前候选完成 Mac 侧受影响验收：
   - 受影响专项：`uv run --no-sync pytest -q -n 0 agent/tests/v2/platforms/macos` + common 传输/终端/预检相关文件；
   - 原生 helper/TCC：`build_macos_helper.py --arch arm64 --output <新输出目录> --install`（两组 Swift 门禁 + 严格签名 + 新 TCC 授权一轮）；
   - 官方包生命周期：wheel/依赖包构建 → `install_v2.py` 隔离安装 → `installation` 链（artifact/stage/environment/prepare/backup/smoke/rollback-check/migrate/switch/verify）→ `preflight_macos_candidate.py` 六项核对；
   - 适用恢复验收：锁屏半边可按 §9 流程复跑；睡眠视本机断言状态。
3. 回执：**实际测试 SHA、产物哈希（wheel/helper/deps/预检）、结果与缺口** 更新到 `docs/v/evidence/` 并推送 `macos-closeout`。
4. 发现需要修的代码 → 独立任务分支（任务短名）正常推送 origin，交还 Windows 纳入下一版候选；不在 macos-closeout 上修源码。

## 9. 锁屏恢复（已入 v2）与睡眠恢复（待验）分别登记

**锁屏恢复——已入 v2（`2d02b9cc` + `abe89e14`）**：锁屏期间（18 连续样本）session 安全降级 `unknown`、四能力不可用、零崩溃零残留、targets/实写请求安全拒绝；解锁首个探针即 `interactive` + 四能力全 granted（无需重授权、无需重启 tccd，cdhash 绑定的 TCC 授权跨锁屏生效）；看护自动完成恢复后真实原生 set_text 实写闭环（run succeeded、租约归零、resident=0）。证据：`docs/v/evidence/owa-macos-8h-2026-11-29.json` `session_state_acceptance`；原始时间线 `temp/build/omni-mac-8h/lock-probe.jsonl`、`lock-recovery-watch.jsonl`、`recovery-write/receipts.json`（本机）。

**睡眠恢复——待验**：本机系统睡眠当前被 IOKit 断言阻止（见 §7.3），真实睡眠轮不可执行。届时验收流程：所有者让 Mac 睡眠 ≥60s 后唤醒 → 后台 recovery-watcher（每 20s 探针）自动捕获恢复样本并自动执行真实原生实写验证 → 回执登记"睡眠前/唤醒后"对照与 TCC 保持事实。若唤醒后 TCC 丢失，按 2026-11-28 教训处理（重授权后需 `sudo killall tccd` 刷新）。

## 10. 本机清理执行记录（2026-11-29，所有者指令，本清单并入 v2 同批执行）

所有者指令"核实本地 git 干净、多余分支清理、多余内容并入 v2"，本节取代 §1/§5 中与本节冲突的"保留"结论。执行前已核实：§5 各分支内容均已在 v2（含 `codex/macos-helper-tcc` 4 个 cherry 不等价补丁的特征行抽查——`REQUIRED_LOADED`、enabled/disabled 语法、Swift `watch?.arm()`/`desktop_monitor_unavailable` 均在 v2 源码）；72h soak（PID 52892）与 8896 serve（PID 52863）cwd 均在主检出，不依赖任何被删 worktree。

- `macos-closeout` 两个文档提交 fast-forward 并入 `v2`（本清单即其内容）；**后续冻结候选回执不再推送 macos-closeout 分支，直接更新 v2 的 `docs/v/`**（§8.3 流程照走，仅推送目标改为 v2）。
- 已删除本地分支（tip SHA 留档备查，均无未入 v2 的内容）：`codex/macos-helper-tcc`（`983daba5a5e6929d5c3c515db106dfd9988617a2`，内容经 r2 重放入 v2）、`codex/macos-helper-tcc-r2`（`378456c9b8513a3f8d4e0fed9776b8f39ab92445`）、`linux-container-g3`（`32d35898e6bb6ddedc927f21a6430f8b8ab91ff1`）、`macos-helper`（`5e50abe8ee705cbbc8b92d0a94311c75422c1721`）、`macos-helper-tcc`（`c9c27acf8bc7367cad4267f1782070fb30b8c1ad`，远端保留）、`macos-pty-reclaim`（`3b2dbc74332e08b410ed4fc8404ddba12d9b2fd0`，旧候选时代分支，按 §5 结论不回灌）、`macos-release-closeout`（`a85ac83c8afa38e2c505702a509a427a6e2ba3d0`）、`macos-closeout`（内容已入 v2）。
- 已移除 worktree：`/Users/chenfeng/Developer/omni-release-closeout`、`temp/build/base-check`（detached `18b75b75`，提交在 v2 历史中）。
- 已删除远端 `origin/macos-closeout`（内容随本清单在 v2）；`origin/macos-helper-tcc` 按原决策保留。
- 已丢弃 stash `stash@{0}`（linux-container-g3 会话生成的 docs/index 缓存，可再生；丢弃前已确认 v2 当前索引无需再生成）。
- `.zcode/`（本机会话配置，原为唯一未跟踪项）已加入 `.gitignore`。
- 未动：`origin/master`、`origin/v1`（参照）、`origin/macos-helper-tcc`、72h soak 与 8896 常驻实例、`temp/build/omni-mac-8h/` 原始回执。
