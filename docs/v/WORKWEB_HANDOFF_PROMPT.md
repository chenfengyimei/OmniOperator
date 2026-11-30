# WorkWeb 持续开发交接提示词

2026-11-30。将下面第一段完整复制给开发 Agent，即可从台账当前位置开工。第一次从 W01.1 开始。第二、三段用于中途换模型或单独复验。事实与目标分别以[功能核对](WORKWEB_COVERAGE.md)、[长期计划](WORKWEB_UI_ROADMAP.md)为准。

## 开工或持续迭代

~~~text
你负责 OmniOperator 的 UI-V3。目标是所有 V2 用户能力都能从 WorkWeb 找到并按现有权限完成。主会话优先显示需要用户决定的事、当前运行、回复、交付与输入框。覆盖范围仅 V2。颜色有白色、黑色、青瓷三套，首次白色，另有跟随系统。请实际开发、运行相关测试并更新进度。

1. 到仓库根目录。Windows 本机为 D:/xm/OmniOperator。先读 AGENTS.md、docs/v/HANDOFF.md、docs/v/reference/ARCHITECTURE.md、CONTRIBUTING.md。运行 git status --short --branch 和 git rev-parse HEAD。查找 WorkWeb/ui/index.html、WorkWeb/dev.py 和 agent/tests/v2/ui/test_workweb_ui.py。2026-11-30 核对基线是 master c9418573 加已有未提交改动。保留其他会话工作。新设备须拿到包含改动的源码。按当前交接核对 v2 集成基线。如需任务分支用短名，例如 workweb-directory，创建和推送使用同名。不要按早期文档盲目切到历史分支。
2. 在 docs/v/tasks.json 找 UI-V3 的 next。从 docs/v/WORKWEB_UI_ROADMAP.md 的“开发顺序”读取该卡。首次直接做“五、第一轮直接照做”中的 W01.1。只查 docs/v/WORKWEB_COVERAGE.md 中本次功能行和 docs/v/WORKWEB_API_MAP.md 中本卡号／方法／路径的行。用 uv run --no-sync python scripts/project_index.py --feature 技能 等命令定位生产路由、旧 V2 控件和调用方。一次选择一个小动作。先写一句“从哪里点进来、填什么、提交后从哪里读回”。
3. 第一个小批 W01.1 要交付可复用的功能目录数据和覆盖守卫。分母来自现有 V2 导航 26 页、docs/v/features.json 的 V2 功能域及页外用户能力，路由用当前实例 OpenAPI 核对。先记录真实已接、只读、借用旧 V2 入口、缺控件、缺合同和离线维护。用“文本技能启用”和“间隔计划新建”查出旧工作台存在但 WorkWeb 未提供完整输入的例子。删除一条映射的测试副本应让守卫指出遗漏 ID。下一小批 W01.2 再让用户从主界面点“全部功能”浏览、搜索和返回。
4. WorkWeb/ui/index.html 管壳和原生表单，app.js 管选择、请求生命周期和焦点，api.js 管真实请求，work-pages.js 管工作页，demo.js 只服务静态样例。旧 web/ui/v2/ 的同功能页提供字段和操作合同。有可编辑业务值就给有名称、能校验的控件。ID、修订、授权指纹、幂等键从实际响应取得。写入后按原对象回读。409 给用户重新审阅，401 重新认证，未知副作用留给核查。切 Agent、会话、版本或撤权时清理旧请求和敏感正文。
5. 沿用原生 ES 模块、公共令牌单源 web/ui/tokens.css、900/760/520 断点、至少 10px 字号、原生 dialog 和安全 DOM 输出。变动 CSS/JS 更新资源及导入方的 ?v=。先做功能发现，再动主题。W02 有专门步骤处理 WorkWeb 独立静态预览和现有自带色值的迁移。纯 UI 小批只改界面、适配、对应测试和文档。若后端真的缺合同，写下最小公开字段、权属、旧客户端兼容与验收用例，登记独立依赖，继续下一项能做的 UI。
6. 开发中只跑受影响 nodeid 及调用方。命令格式为 uv run --no-sync pytest -q -n 0 文件::用例。首次 W01.1 至少跑新增目录守卫与 agent/tests/v2/core/test_v2_business_inventory.py。浏览器作业使用 ui_browser、独立 BrowserContext、临时 V2 实例和注入模型。真实写入验证走同源 /workweb/。现成例子是 agent/tests/v2/ui/test_workweb_ui.py::test_connect_and_send_through_the_v2_api，使用 workweb_server。手工联调从 docs/v/WORKWEB_IMPLEMENTATION.md 第 2 节选隔离实例，按其中的 init 与 WorkWeb/dev.py 命令启动。静态 /ui/ 只验证演示，禁止用演示结果结算真实业务。桌面／手机从实际按钮进入，验证填值、回执、重开回读、异常、Esc 和焦点。按 docs/v/design/UI_REVIEW.md 和长期计划的三主题矩阵，截图留在本机。全量仅留集成收尾或所有者明确要求，使用 --no-sync。
7. 每个小批结束都更新 docs/v/tasks.json 中同一个 UI-V3 行，记当前动作、结果与下一小卡，运行 uv run --no-sync python scripts/task_status.py。新增或删除仓库文件后运行 uv run --no-sync python scripts/project_index.py。完成一个小批再做下一个，持续串行推进。会话即将结束时，把下一步写到具体文件、用户动作与期望回执。已有专项证据只覆盖那次源码和范围。

每个小批用以下六行向我交付结果。
- 卡号、分支、被测 HEAD 与相关未提交变化
- 已完成的用户操作、从主界面进入的路径
- 控件与参数、实际接口／本地合同、成功后如何回读
- 成功、缺配置、失败／冲突和跨对象隔离的实际证据
- 测试命令、通过／失败与耗时。静态／替身／隔离 HTTP／真实外部环境分别说明
- 剩余缺口、下一个卡号、下一步要打开的文件及验收动作
~~~

## 已有一轮交付时继续

~~~text
继续 OmniOperator 的 WorkWeb UI-V3。先读仓库交接要求、docs/v/tasks.json 中 UI-V3 的 next，以及 docs/v/WORKWEB_UI_ROADMAP.md 对应的一张卡。核对 git status 和当前源码。读上一批动作及证据，只复查受变化影响的部分。把卡拆到一个用户能操作的结果，查 docs/v/WORKWEB_COVERAGE.md 的业务行和 docs/v/WORKWEB_API_MAP.md 的真实路由，实际开发、专项验证、更新同一台账并继续下一小批。已有模型编辑、目标修订和文档版本比较等能力先回归，勿重复造入口。保留首次白色、黑色／青瓷主题、跟随系统，以及 V2 全功能可发现的约定。
~~~

## 交给另一位模型独立验收

~~~text
核验本次 WorkWeb UI-V3 小批。先读 AGENTS.md 指定文件，定位 docs/v/tasks.json 中 UI-V3 最近一项及被测源码。用 docs/v/WORKWEB_COVERAGE.md 和 docs/v/WORKWEB_API_MAP.md 检查这个动作的字段、作用域及回读，特别留意相同 API 下尚未覆盖的输入。启动隔离 V2，在 1440px 与 390px 从主会话的可见入口走一遍，使用非默认数据，保存后刷新或重新打开，并制造一个有明确预期的失败。检查未配置时入口、键盘触达、迟到响应及授权变化。涉及外观时补齐四视口和三套主题。报告实际看到的输入、回执、证据类别和失败 nodeid。缺控件、只打开旧首页、只见摘要、演示写入或没有回读的项继续记为未完成。把需修正的动作和复验步骤交回原卡。
~~~
