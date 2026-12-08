# WorkWeb 组件层工程规范（UI V3）

> 本文是 WorkWeb 工作台（`WorkWeb/ui/`）的**组件级开发规范**：令牌怎么取、组件怎么选、
> 新组件/新页面怎么加、验收怎么过。布局与产品交互标准见
> [WORKWEB_UI_STANDARD.md](WORKWEB_UI_STANDARD.md)，全局硬约束索引见 [MASTER.md](MASTER.md)，
> 验收矩阵见 [UI_REVIEW.md](UI_REVIEW.md)。本文不复制色值——**色值真源永远是
> `web/ui/tokens.css` 的 `html[data-workweb]` 三主题块**，`WorkWeb/ui/tokens.css` 只做旧名映射与结构令牌。

## 1. 定位与决策优先级

用户明确要求 > 真实业务约束 > Agent 交互标准（agent-product-ui-ux）> 本页与 STANDARD > 通用视觉建议。
WorkWeb 的既定视觉方向是**扁平**：细边线与留白分层，不依赖重阴影、玻璃模糊、内高光或按压位移
（2026-12-07 所有者确认「扁平化、不需要 3D 效果」；看板批与统一批为既成判例）。
主应用 V1/V2 的暗玻璃语言**不适用于 WorkWeb**；不要引入 `web/ui/components.css`/`base.css`
（其玻璃令牌在 workweb 块未定义，引入即悬空）。

## 2. 硬约束摘要

- 无构建：原生 ES module + 分层 CSS；缓存链 `index.html → app.js?v= → work-pages.js?v= → work-board.js?v=`，CSS 各自 `?v=`。改哪个文件递增哪个版本串；**不得动其他会话的版本串**。
- 断点只有 **900 / 760 / 520**；390px 主流程无横向溢出；字号下限 **10px**。
- 原生 `<dialog>`；禁自制 modal、禁 `alert/confirm/prompt`、禁内联 `on*=`、禁内联 `style=` 写视觉。
- 模型/用户输出经 DOM 工厂 `textContent` 转义（app.js `child()` / work-pages.js `node()` / work-board.js `node()`）；**禁止引入 innerHTML**。
- 类名即契约：`quiet-button`(308 处)/`primary-button`/`inline-button`/`work-action` 等不改名；无类按钮（owner 面板、rail、board 筛选）靠作用域选择器命中，**不要给它们补 class**。
- 守卫：`test_workweb_token_source.py`（色板单源/映射恰好一次/加载顺序/组件层 hex+rgb 禁令）、`test_workweb_components.py`（几何/状态/扁平红线计算样式）。

## 3. 令牌表

### 3.1 语义色（旧名 → `--workweb-*`，三主题自动翻面）

| 组 | 名 | 用途 |
| --- | --- | --- |
| 表面 | `--paper` / `--paper-deep` / `--surface` / `--surface-raised` / `--surface-muted` | 页面底 / 深底 / 面板与控件底 / 浮起卡与弹窗 / 弱底与 hover |
| 文本 | `--ink` / `--ink-strong` / `--muted` / `--faint` | 正文 / 标题 / 次级 / 占位与微注 |
| 边线 | `--line` / `--line-strong` | 内部细线 / pane 边界与控件描边 |
| 品牌 | `--moss`(=`--teal`) / `--moss-deep` / `--moss-soft` / `--moss-ink` / `--on-moss` | 强调 / 实心主按钮 / 选中浅底 / 选中墨字 / 实心底上的字 |
| 状态 | `--danger` / `--warning` / `--running` / `--review` / `--ok` 各带 `-soft` | 失败 / 待确认 / 执行中 / 核查 / 完成；**unknown 待核查用 warning，不得复用 ok** |
| 其他 | `--focus` / `--overlay` / `--shadow` / `--shadow-subtle` / `--ambient-left/right` | 焦点环 / 遮罩 / 浮层投影 / 备用轻投影 / 页面环境光 |

celadon 未定义 `warning/warning-soft/ok/ok-soft`，继承 light——**守卫保真，不要补**。

### 3.2 结构令牌（`WorkWeb/ui/tokens.css`，主题无关）

- 字阶：`--text-10/11/12/13/14/15/16/18/22`。用途：10 微注/rail 标签/徽标；11 meta/署名/时间；12 次级与小控件；13 控件与次正文；14 表单与卡题；15 阅读基线(body)；16 区块 h3；18 详情标题；22 视图 h2/dialog h2/连接标题。**禁止裸 px 字号**。
- 间距：`--space-0..6` = 2/4/8/12/16/20/24。控件内 gap/padding 用尺；2px 微间隙走 `--space-0`；布局节奏就近吸附，不逐像素 churn。
- 圆角：`--radius-xs/sm/md/lg/pill` = 4/6/10/14/999。微件 xs、控件 sm、卡片 md、dialog lg、胶囊 pill。登记例外：进度段 2px、圆点 50%、气泡不对称角用 token 组合（`md md xs md`）。
- 控件尺：`--control-h:36` / `--control-h-compact:28` / `--control-h-lg:40` / `--control-h-touch:40`；`--disabled-opacity:.55`。
- 布局：`--topbar-height:56` / `--crumb-height:42` / `--rail-width:64` / `--sessions-width:252` / `--artifacts-width:300` / `--reading-width:704`。
- 动效：`--ease`；hover 120-150ms、开合 160-180ms；`prefers-reduced-motion` 全局兜底（workspace.css 尾部）。**状态动画保留**（connection-pulse），装饰动画禁止。

## 4. 组件目录（类名 → 何时用 → 禁止）

统一配方层 = `WorkWeb/ui/components.css`（加载顺序：公共 tokens → 本地 tokens → components → 页面 CSS）。页面 CSS 只留布局、宽度/flex、上下文 min-height 与状态色语义。

| 组件 | 类/选择器 | 何时用 | 禁止 |
| --- | --- | --- | --- |
| 主按钮 | `.primary-button` | 每屏最多一个主操作；moss-deep 实心 | 第二套主按钮类；渐变底 |
| 次按钮 | `.quiet-button` / `.work-action` / owner 无类 / `.ui-dialog-actions>button` | 次要操作；line-strong 描边透明底 | 自造描边色 |
| 危险实心 | `.danger-button` / `.primary-button.danger` / `.ui-dialog .ui-danger` | 确认型破坏操作，必须配确认 | 无确认的直接破坏 |
| 危险描边/文字 | `.quiet-button[data-danger="true"]` / `.danger-text` / `#stop` | 行内破坏入口 | 用 danger 实心做行内小动作 |
| 强调描边 | `.quiet-button[data-accent="true"]`（现例 `#open-artifact`） | 产物打开等强调次操作 | — |
| 文字块/链接 | `.text-button` / `.inline-button` | 刷新/查看/段落内链接；moss-ink | 用状态色当链接色 |
| 图标按钮 | `.icon-button`(36) / 微件 28：`.message-copy/.message-erase/.chain-row-toggle/.session-more/.board-toggle/.dock-add` | 工具条与行内微动作 | 微件 <28 桌面 |
| 顶栏壳 | `.top-button/.mobile-switch/.close-button/.connection/.theme-option` | 顶栏专用；实色 surface + 细边 | 玻璃 blur/sheen/发光 |
| 发送/停止/回最新 | `#send`(36 圆 moss-deep) / `#stop` / `#jump-latest` | composer 动作 | 渐变、brightness、translateY |
| 输入/textarea/select | 组件层 `:where(input…, select, textarea)` 单点配方 | 所有表单控件；36/6×12/sm/line-strong/surface/14 | 页面重复写几何；UA 默认外观 |
| 大输入 | `#owner-token` / `#agent-select` / `.connection-actions` 按钮 | 连接面板主输入与主操作（40） | — |
| 复合搜索 | `.search-field/.board-search/.directory-search/.runtime-tools-search` | 带图标搜索；容器承载 focus-within 环 | 内部 input 自带边框/环 |
| composer | `.composer-card` + `#draft` | 输入坞；实色 raised + 细边，focus-within 环 | 光晕/流动虚线/内高光 |
| chip/badge | `.state-pill/.board-chip/.board-count/.rail-count/.runtime-tools-tag/.image-draft/.mcp-tool-head .badge` | 状态与元信息胶囊；语义 soft 底 | 硬编码 999px/裸字号 |
| 卡片 | `.board-card/.directory-detail/.empty-state`(md)；行内引用块 sm：`.memory-quote/.semantic-link/.extension-candidate/.batch-candidate/.runtime-tools-row/.chain-detail` | 内容容器 | 非浮层投影 |
| 提示条 | `.session-approval/.session-clarification/.model-banner/.workflow-banner/.message-run-failure/.queue-strip/.directory-notice` | 统一 1px `color-mix(tone 45%, line)` 边 + soft 底 + sm | 纯色粗边/左缘条 |
| dialog | 原生 `dialog` + `.dialog-head/body/actions`；ask() `.ui-dialog` + `.ui-primary/.ui-danger` | 所有模态；lg + `--shadow` | 自制 modal |
| 分段 | `.board-filters` / `.configuration-tabs` | pressed = raised 底 + ink-strong + 650，**无投影** | pressed 带阴影 |
| 下划线 tab | `.worker-detail-tabs` / `.artifact-list` | 横向条带页签；2px moss 下划线 | 左边条选中 |
| 列表选中 | rail `[aria-current=page]` / session-list / `.directory-button` / `.cap-item.active` | moss-soft 底 + moss-ink + 650 | inset 边条/外阴影 |
| 浮层菜单 | `.session-menu` | `--shadow` + sm | 硬编码 rgb 阴影 |
| 空态 | `.empty-state/.empty-note/.board-column-empty` | 四态文案按 STANDARD「为什么空+怎么不空」 | 只写「暂无数据」 |

## 5. 状态语言

- hover：弱底 `--surface-muted`（次按钮/微件）或 `--moss-soft`（文字块/选中族）。
- active：不做位移；底同 hover 或回基色。
- focus：唯一环 `outline:2px solid var(--focus)`；全局 offset 2；登记例外：贴边满宽行（`.directory-button`、`.artifact-list`）offset -2；复合搜索/composer 用 `:focus-within` 承载、内部 input `outline:0`。输入 focus 附加 `border-color:var(--moss)`。**保留 `html[data-input="pointer"]` 抑制机制**（鼠标点出的焦点不套环，键盘态 solid；test_workweb_ui 钉死）。
- disabled：统一 `opacity:var(--disabled-opacity)` + `cursor:not-allowed`（inline 为 wait）；不换底、不多档透明度。
- 触靶：≤900 标准控件 40、紧凑 36、微件 36；≤520 微件与发送 40；rail 54、会话行 50 保留；行内散文链接按 WCAG 行内例外豁免。

## 6. 新增组件 / 新增页面流程

**新组件**：① 查 §4 目录——是变体就加修饰类或 `data-*` 状态属性；② 确属新组件才进 `components.css` 写配方（几何/状态/焦点齐全），并更新本文目录；③ 类名 kebab-case 语义名（`.tag` 不叫 `.green-pill`）；④ 只用令牌，过 token_source 与 components 守卫；⑤ 递增 components.css `?v=`；⑥ 专项测试 + 截图。
**新页面**：① 页面 CSS 只写布局（作用域选择器），控件回落组件层；② mount/load 约定照 work-pages.js；③ 四态齐备；④ 390 无溢出 + 触靶档；⑤ `?v=` + 专项 + 4 视口×3 主题截图；⑥ 台账登记。
**复用 v2 owner 面板**（终端/安卓/桌面/QQ/B站/能力/令牌/日志审计）：沿用 `.owner-controls` / `.media-fields` 作用域皮肤（已纳入统一语言），不引入主应用 CSS。

## 7. 验收清单

- [ ] 守卫：`uv run --no-sync pytest -q -n 0 tests/v2/ui/test_workweb_token_source.py tests/v2/ui/test_workweb_components.py`
- [ ] 受影响业务专项（ui/session_head/return_focus/run_focus/context_page/directory/jobs/mcp/queue/configuration/reviews/tickets/credentials/decisions 等）分批 `-n 0`
- [ ] `uv run --no-sync python output/unify_visual_check.py`：4 视口×3 主题 no_overflow=True；对比度计算式抽查正文对 ≥4.5
- [ ] 截图只存本机 output/；前后同视口对照；键盘 Tab 焦点环特写
- [ ] `?v=` 逐文件递增；未动文件不动版本串
- [ ] 无 <10px 字号、无裸 hex/rgb、无内联 on*/style、无新增 innerHTML
- [ ] 台账：批次 md + evidence json + tasks.json UI-V3 + project_index + task_status

## 8. 既成判例与例外登记

- 2026-12-07 看板批：选中去 inset 左缘条改浅底+墨字+650；提示条改均匀 1px 混色边；侧栏 pane 边界 `--line-strong`、组间 `--line` 细线。
- 2026-12-08 统一批：顶栏/面包屑/会话栏/阅读列/产物栏/抽屉去玻璃改实色；品牌底与发送键改 moss-deep 实心；用户气泡改 moss-soft；composer 去光晕与流动虚线；分段 pressed 去投影；输入/按钮/焦点/disabled 单点配方。
- 2026-12-08 页头瘦身（所有者要求「标题底下不要放任何东西」）：`#session-head` 仅余 h1 标题；空态注记（如「发送第一条消息后由实例创建」）不得进页头；功能性元信息（核对决定、Ticket/修订目标/待审批胶囊、Worker/任务计数、模型/协作横幅、瞬时报备）放会话内容顶部 `#session-meta`，有内容才显示，属正文流而非页头装饰；新页面页头 likewise 只放标题。
- 例外：mask `linear-gradient(#000 0 0)`（形状模板，守卫白名单）；主题 swatch 渐变端色（主题样品，非 chrome）；body 环境光 radial（扁平底纹）；进度段 2px 与圆点 50%；气泡不对称角；`#draft`/搜索内 input/dock-pick select 无边透明；下划线 tab 与贴边行 focus offset。