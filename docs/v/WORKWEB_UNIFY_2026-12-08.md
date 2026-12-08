# WorkWeb UI 风格统一与 UI 开发规范（UNIFY 批）

日期：2026-12-08。共享工作树快照：本批经用户授权提交推送（分支 `workweb-unify`）；工作树同时含其他会话未提交修改；`index.html` 与 `workspace.css` 的哈希为快照值（含对方区块），主线未合并。

## 背景与方向

用户要求把 WorkWeb 整个网页的风格与 CSS 全部统一、界面舒适：按钮、输入框、选择框等组件语言一致；先设计样式，再产出一套 WorkWeb UI 开发规范（以后怎么添加、怎么选择、用哪些）。经确认：幅度＝统一＋视觉精修（保留扁平与三主题）；规范形态＝规范文档＋组件目录（不做预览页）。

## 统一语言 v1（已固化进规范）

- 几何尺：按钮默认 36 / compact 28 / lg 40 / 触靶 ≤900 升 40（compact/micro 36）、≤520 主操作 40；输入/select/textarea 36、padding 6px 12px、14px；搜索容器 36 同配方，内部 input 透明无边框。
- 字阶全走令牌：22 显示 / 16 区块 / 15 pane 与正文 / 14 表单 / 13 次级与小按钮 / 12 meta / 11 chip / 10 微注（`--text-10/11` 本批补定义，修悬空）。
- 圆角收敛 xs4 / sm6 / md10 / lg14 / pill；用户气泡异形 `md md xs md`；进度条 2px 微圆角登记例外。
- focus 唯一环 `outline: 2px solid var(--focus)` offset 2（滚动容器内下划线 tab 与 directory/artifact 例外 -2）；保留 pointer 抑制二态机制；输入附加 border moss。
- disabled 统一 `opacity: var(--disabled-opacity)`（.55）＋not-allowed。
- 选中＝moss-soft 底＋moss-ink＋650（rail/会话/目录/cap-item）；分段 pressed＝raised 底＋ink-strong＋650 无投影；下划线 tab 2px moss 保留。
- 投影仅浮层（dialog/drawer/session-menu 用 `--shadow`）；卡片/按钮/分段一律无投影。
- 扁平红线：禁 backdrop-filter、inset sheen、外发光、按压 translateY、composer 流动虚线 ::before；状态动画（connection-pulse）保留；渐变仅 body 环境光与主题 swatch。
- 顶栏/会话栏/阅读列/产物栏/抽屉底改实色；品牌底与 #send 改 moss-deep 实心＋on-moss；用户气泡 moss-soft 底＋moss 26% 混线边。

## 文件改动

- 新增 `WorkWeb/ui/components.css`（统一组件皮肤层，约 370 行）：index.html 在本地 tokens 之后、workspace.css 之前加载；接管按钮族/输入族/搜索容器/chip/badge/callout/dialog 族皮肤与触靶升档。类名契约不变（quiet-button/primary-button/inline-button 等不改名）；无类按钮（owner-controls、rail、board-filters）用作用域选择器接管，不补 class。
- `WorkWeb/ui/tokens.css` 结构层：补 `--text-10/11`、`--space-0`、`--radius-xs`、`--control-h/compact/lg/touch`、`--disabled-opacity`；删死令牌 `--font-display/--text-26/--space-8` 与整块 `--glass-*`、`--topbar-*`（保留 `--topbar-height` 与 swatch 令牌）。公共 `web/ui/tokens.css` 零改动（celadon 继承关系保真）。
- 七个页面 CSS（workspace/workspace-nav/board/configuration/ticket/review/owner-controls）删除被接管皮肤与玻璃残留，仅留布局、宽度、上下文 min-height、状态语义与响应式骨架；其他会话区块保留。
- `index.html`：插 components.css link、各 CSS ?v= 递增（本地 tokens 14、workspace 20261208unify1、nav 11、board 5、configuration/ticket/review 2、owner-controls 4）；删 `stop-button` 死类。JS 缓存链不动。
- 顺手修缺口：`.danger-button` 定义、ask() 的 `.ui-primary/.ui-danger` 与动态 input 皮肤、`.badge[data-pinned]`、`#runtime-tools-search` 等 UA 默认控件、`.board-chip-quiet`。
- 移动端精修（视觉验收撞出）：顶栏/抽屉/对话框关闭按钮标签 `white-space: nowrap` 修 390 下两字竖排；≤520 `#open-settings` 隐藏文字 span 改图标按钮（aria-label 保留）；components.css ?v=2。
- 看板既有缺口修复（看板批 1000px 截图同症，非本批回归）：列网格 `minmax(0,1fr)` 改 `minmax(140px,1fr)`＋`.work-board` 板内横向滚动：1440 五列总宽 748 恰容板宽 780，900–1100 宽产物栏开启时板内滚动不再逐字换行；board.css ?v=6→8。
- 对比度精修（视觉抽查撞出）：soft 底令牌为 mix 定义，计算样式序列化 `color(srgb 0–1)`，旧探针按 0–255 解析得假值（review 3.32／ok 4.16 系解析缺陷）；修 lum 自适应 0–1/0–255 后复测，同时 WorkWeb 层 `color-mix(tone 60%, ink)` 收敛 chip 与 board-state 文字色保 AA（ink 随主题翻面，双向成立），公共色板零改动；探针改测元素实际用色；components.css ?v=3。
- 页头瘦身（所有者追加要求）：`#session-head` 仅余 h1；删除 `#session-context` 空态注记及其写入；功能块移入会话内容顶部 `#session-meta`；配置/工单页旧隐藏规则删除；app.js/workspace.css ?v=20261208head1、configuration/ticket ?v=3；四处专项断言改钉「页头不含附加块」；规范§8 登记判例。受影响专项（token_source/components/session_head/decisions/erase_message/ui 全文件）98 passed in 586.10s；暗/浅截图目验页头仅标题。
- 守卫扩展 `agent/tests/v2/ui/test_workweb_token_source.py`：COMPONENT_STYLESHEETS 扩到 8 个组件 CSS、hex 禁令补 rgb()/rgba()、新增 components.css 加载顺序断言。
- 新增 `agent/tests/v2/ui/test_workweb_components.py`：真实 Chromium 计算样式钉统一语言（按钮/输入几何、focus 环、disabled、扁平红线、micro/chip 字阶、触靶升档与不溢出）。
- 规范文档：新增 `docs/v/design/WORKWEB_UI_COMPONENTS.md`（定位与优先级、硬约束、令牌表、组件目录、状态语言、新增组件/页面流程、验收清单、既成判例与例外登记）；`MASTER.md` §9 加链接；`WORKWEB_UI_STANDARD.md` 玻璃措辞改扁平；`workweb/DESIGN_SYSTEM.md` 标注被取代并修单源措辞。
- 本机视觉脚本 `output/unify_visual_check.py`（Git 忽略）：连接态 route 全量 mock 矩阵 4 视口×3 主题（主会话/设置/ask/会话菜单/composer 聚焦/任务/进展＋双视口次要页与配置/核查/工单抽屉）＋真 API 三主题通道；打印 no_overflow 与对比度计算式抽查。

## 验证（专项，未跑全量）

- 守卫＋组件计算样式：`uv run --no-sync pytest -q -n 0 agent/tests/v2/ui/test_workweb_token_source.py agent/tests/v2/ui/test_workweb_components.py` → 精修后终跑 13 passed in 12.49s（精修前 13/8.80s、精修中 13/8.63s）；ui 几何子集 `-k "topbar_theme or modifier_key or composer_dock or short_window"` 6 passed in 46.03s。
- 批 A（ui/session_head/return_focus/run_focus/context_page）：79 passed in 576.60s。
- 批 B（decisions/queue/directory/feature_destinations_ui/configuration/tickets/reviews/feature_destinations/feature_directory）：105 passed in 1015.88s。
- 批 C（jobs/mcp/credentials/runtime_tool_drafts/model_setup/erase_message/media/images/space_setup）：47 passed in 528.55s。
- 视觉矩阵＋真 API 通道（第十轮终版）：15 组（4 视口×3 主题＋live×3）no_overflow 全 True；对比度三主题令牌对全 ≥4.5（light min 4.69、dark min 6.87、celadon min 4.53），chip/board-state 实际用色探针 6.21–8.42；截图人工核验覆盖主会话/任务/进展/设置/ask/会话菜单/composer 聚焦/审批/工具文件/上下文/目录与详情卡×三主题×四视口，另含加载/空/错误态。
- board_visual_check.py / flat_visual_check.py 回归：board 四视口 no_overflow 全 True；flat 1440/390 no_overflow 全 True（unify-board-rerun.log / unify-flat-rerun.log）。
- 全量验证留发布冻结集成收尾（HANDOFF 纪律）；本批源码尚未被全量覆盖。

## 边界与判例登记

- owner-panels 复用的 web/ui/v2 面板不引主应用 components.css（玻璃令牌在 workweb 块未定义会悬空），沿用作用域皮肤并纳入统一语言。
- 审批末位实心 `.approval-actions .work-action:last-child` 为既成位置契约保留。
- rail 53/54 高度、2px 微间隙、进度条微圆角、focus offset -2 例外均登记于规范§8。

## 台账

evidence：`docs/v/evidence/workweb-unify-2026-12-08.json`；tasks.json UI-V3 next 追加＋evidence 登记；新增文件后跑 `scripts/project_index.py` 与 `scripts/task_status.py`。用户授权后提交推送：分支 `workweb-unify`，工作提交 `94b833cf`、台账提交 `28176068`，已推 Gitee 与 GitHub（共享工作树快照，主线未合并；其他会话 234 项未提交修改保留）。