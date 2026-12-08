# WorkWeb 进展／任务看板（2026-12-07）

把「工作进展」「任务」两页从纯列表改为状态看板卡片，参考所有者提供的多彩 pastel 看板画风；
数据全部来自既有只读 API 投影，不新增写接口。本批含断点续作：断点前完成看板主体、用例操作路径同步与
review 语义色；续作完成卡片底部 meta 换行修复的复检、五列配色补齐（琥珀／绿）与合并树复验。

## 交互与结构

- 新增 `WorkWeb/ui/work-board.js` 与 `WorkWeb/ui/board.css`；`index.html` 增加 `#work-board-controls`
  （搜索框＋状态筛选组）、`#board-summary` 计数行与 `#work-board` 容器；`work-pages.js` 在
  activity／tasks 两页读取完成后 `showBoard`，其余页面 `hideBoard` 回落到原列表。
- 五列：待办（pending/queued）、进行中（in_progress/running/cancelling）、待确认
  （waiting_approval/waiting_peer/interrupted）、已完成（completed/succeeded）、已停止（cancelled/failed）。
  「全部」且已停止列为空时隐藏该列，呈四列；筛选单列时只渲染该列。
- 搜索匹配标题／详情／首行入参；筛选与搜索只作用于当前页已读回的行，不发新请求。
- 进度为 10 段分段条。服务端无进度字段，按状态推导：完成／停止 100%、待确认 50%、其余 0%，
  推导规则在 `work-board.js#progressOf` 注释明示，不假装服务端进度。
- 卡片展开按钮复用 `activityRecord` 的执行记录与 `runSnapshot` 的配置／技能／本轮工具快照，
  展开态随卡片重建重置；任务页行没有执行记录来源，故不放展开按钮，不编造交互。
- 相对时间（刚刚／分钟／小时／天／日期）＋ `title` 全量时间戳。
- 窄屏：900px 两列、760px 单列；搜索 40px、筛选与展开按钮 36px 触控高度。四视口无横向溢出。
- 侧栏顺序按所有者直觉调整：主会话 → Worker → 进展 → 任务 → 审批 → 工具文件 → 上下文
  （进展与 Worker 互换）；导航只有一份静态 HTML，无顺序依赖的逻辑或断言。

## 配色与令牌单源

- 列 tone：teal／amber／review／ok／danger。琥珀复用既有 `--workweb-warning`；review 紫为断点前
  新增；本批在 `web/ui/tokens.css` 的 workweb 色板块新增 `--workweb-ok`／`--workweb-ok-soft`
  （复用已登记 `--ok` 色值：浅 #15803d、深 #4ade80，软底 color-mix 派生；青瓷继承浅底块），
  `WorkWeb/ui/tokens.css` 增加 `--ok`／`--ok-soft` 映射。组件样式只引用语义名，无散落色值。
- 修掉三列同属蓝色系的问题：待确认→review 紫、进行中→琥珀、已完成→绿，与参考图蓝／橙／粉紫／绿对应，
  已停止保留 danger 红。青瓷主题待办（海绿）与已完成（森林绿）同族但深浅可辨，属该主题单色倾向。

## 本批修复

- `node()` 助手把第二参当文本，DOM 数组被字符串化成 `[object HTMLDetailsElement]`；改为逐个 append。
- 窄列宽下卡片底部状态文字被挤成竖排：meta 允许换行、状态与时间各自 nowrap。
- 4 个浏览器用例的操作路径同步到 `.board-card`／`.board-toggle`（断点前完成，断言未放宽）。
- 缓存版本链递增：work-board.js?v=4、work-pages.js?v=59、board.css?v=4、tokens.css?v=13、
  /assets/ui/tokens.css 与 app.js?v=20261207board3。

## 扁平化选中态与提示条（2026-12-07 追加）

所有者要求扁平、不要 3D 效果：去掉选中态左缘 inset bar 与外阴影，提示条左边框改均匀细边框。

- 侧栏选中（`workspace-nav.css`）：`inset 2px 0 0` ＋外阴影 → 同色浅底 `--moss-soft` ＋墨色
  `--moss-ink` ＋标签字重 650；图标加粗保留。
- 会话选中：`inset 3px 0 0` 去除，保留浅底与均匀细边框（扁平轮廓，非左缘）。
- 模型失败提示条（`workspace.css#.message-run-failure`）：`border-inline-start 2px warning` →
  均匀 `1px` warning 45% 混线边框，与队列横幅同款。
- 调用详情（`.chain-detail`）：左 2px moss ＋半角圆角 → 均匀细边框＋全圆角。
- 失败队列项（`.queue-item[data-state="failed"]`）：左 3px warning → warning 浅底＋状态字 warning 色。
- 缓存版本：workspace.css?v=20261207flat1、workspace-nav.css?v=9。

验证：守卫＋失败提示三参数＋调用链左缘对齐＋队列全文件＋导航选中态 17 项通过 / 99.37 秒；
chain-detail 可见性专项复跑见证据。扁平化截图 `output/flat_visual_check.py`（真实失败模型隔离实例）
1440/390 × light/dark 四张＋看板脚本复跑 17 张，选中态与提示条均无左缘、无外阴影，窄屏无溢出。

## 侧栏分隔线（2026-12-07 追加二）

所有者划线要求侧栏与主内容清晰分割、组间分隔参考外部截图：

- 侧栏右缘（划线处）：桌面补 `border-right: 1px solid var(--line-strong)`（原先仅窄屏抽屉有），
  整个侧栏作为一个单元与主内容分开；rail 与列表之间维持 `--line` 浅分隔。
- 搜索组与会话列表之间加水平细线（`.session-list` border-top），搜索框补下外边距 10px；
  页脚原有 border-top 保留，形成 head／list／footer 三段分组。
- 缓存版本：workspace-nav.css?v=10。

验证：守卫＋导航换头＋交付物分离 9 项通过 / 23.18 秒；看板脚本复跑 17 张确认竖线／水平分组线
在四视口三主题可见、无溢出。

## 验证（续作合并树）

| 范围 | 命令 | 结果 |
| --- | --- | --- |
| 令牌守卫＋上下文页＋看板直接专项 | `uv run --no-sync pytest -q -n 0 agent/tests/v2/ui/test_workweb_token_source.py agent/tests/v2/ui/test_workweb_context_page.py agent/tests/v2/ui/test_workweb_ui.py::test_tasks_page_reads_real_session_todos agent/tests/v2/ui/test_workweb_ui.py::test_session_approval_allows_a_real_memory_write_and_rereads agent/tests/v2/ui/test_workweb_ui.py::test_work_navigation_keeps_deliverables_separate` | 13 通过 / 50.81 秒 |
| 其余进看板页的调用方 | `uv run --no-sync pytest -q -n 0 agent/tests/v2/ui/test_workweb_session_head.py agent/tests/v2/ui/test_workweb_ui.py::test_work_summary_reads_the_selected_ticket_and_approval_scope agent/tests/v2/ui/test_workweb_ui.py::test_conversation_restores_reading_position_and_can_jump_to_latest agent/tests/v2/ui/test_workweb_ui.py::test_dispatch_binding_ticket_worker_and_artifact` | 6 通过 / 58.61 秒 |
| 侧栏顺序互换后合并复跑 | 上述两组合并（守卫＋上下文页＋session_head＋看板与导航调用方） | 19 通过 / 128.88 秒 |
| 视觉 | `uv run --no-sync python output/board_visual_check.py`（隔离实例＋注入多状态数据） | 1440/1000/760/390 四视口、light/dark/celadon 三主题 17 张截图，均无横向溢出；截图仅本机 output/ |

断点前的专项与守卫运行已被上述合并树复跑取代，不重复引用旧计数。本批不含全量；同源全量与候选冻结归 RC 行。

## 边界与剩余

- 任务页是会话 todos 的只读投影：没有新建／编辑任务的后端合同，看板不放参考图中的「新建任务」按钮。
- 进度百分比为状态推导（见上），服务端进度字段出现后再接真值。
- 看板只在导航时重建；运行事件不触发整页重绘，搜索词不会被轮询清空（当前无轮询路径）。