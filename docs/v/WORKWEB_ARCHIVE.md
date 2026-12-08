# WorkWeb 入口与历史界面归档

WorkWeb 是 OmniOperator 的工作台。Windows 下双击 `start.bat`，或运行 `uv run --no-sync python -m omni serve --open-browser`。发行包的浏览器命令是 `omni-web --open-browser`，默认回环端口为 `8766`。

## 正式源码

| 内容 | 路径 |
| --- | --- |
| 工作台页面、组件、业务面板 | [WorkWeb/ui](../../WorkWeb/ui/) |
| 功能入口及参数合同 | [功能目录](../../WorkWeb/ui/feature-directory.json) |
| HTTP 客户端与接口映射 | [api.js](../../WorkWeb/ui/api.js) · [接口映射](WORKWEB_API_MAP.md) |
| WorkWeb 组件与交互规范 | [组件规范](design/WORKWEB_UI_COMPONENTS.md) · [交互标准](design/WORKWEB_UI_STANDARD.md) |
| HTTP 装配、鉴权、资源挂载 | [HTTP 入口](../../agent/src/omni/adapters/http.py) |

当前实例在 `/openapi.json` 公布 OpenAPI 3.1。业务路由使用 `/api/v1`，由现行内核统一执行鉴权、审批、持久化和回读。WorkWeb 的终端、安卓、桌面、通道、令牌和运维面板在 `WorkWeb/ui/panels/`，共用 WorkWeb 的 API 客户端。

## 历史资源

- [V1 工作台](../../web/archive/index.html)、[V2 工作台](../../web/archive/ui/v2/index.html)及原始样式、模块和 [Windows 旧启动器](../../web/archive/launchers/start-v1.bat)收在 `web/archive/`。归档保存历史界面字节，对应来源提交 `0bd67365036e196148569ab8bfc61f13ac75f334`。
- `/`、`/v1/` 和 `/v2/` 统一转入 `/workweb/`。旧书签的 `?page=` 和 `#page=` 迁至功能目录中的对应项。对话和未知页书签落在主会话。
- 新 wheel 与 sdist 收录 WorkWeb 页面和显式登记的共享资源。归档的浏览器测试在隔离测试服务中挂载旧页，用于检查历史客户端合同。
- 旧可编辑环境中的 `omni-web` 入口转发至 WorkWeb。需要查阅完整的历史启动链时，从来源提交打开对应脚本。旧实例的配置与数据路径仍由对应版本管理。

## 本批验证

2026-12-08 至 12-09，Windows，任务分支 `workweb-only`，起点 `0bd67365`。

- 135 份归档文件与来源提交核对一致。WorkWeb 迁入 13 个业务面板及依赖模块；2026-12-09 验收复核再从 FIX-07 恢复 `panels/hooks.js` 与目录/页面入口，共 14 个业务面板。
- 2026-12-09 验收复核发现合并 `50714bb5` 时 WorkWeb 侧丢失三项 v2 功能：FIX-07 Hooks 工作台入口、DEV-01 Run 详情「工程交付」投影、DEV-09 工作区「开发队列」摘要。已按 v2 侧 `f51846ae` 内容恢复到现行 WorkWeb 结构，目录 v38 补回 `automation.hooks`（174 项）；对应浏览器与专项用例通过。
- WorkWeb、入口、功能目录和 HTTP 专项 85 项通过，204.53 秒。发布、启动和历史兼容专项 280 项通过，272.93 秒。引导、容器配方、指纹和历史客户端补核 27 项通过，24.01 秒。
- Windows 隔离实例实测 `start.bat` 与本机已安装的 `omni-web` 均提供 WorkWeb。Edge 覆盖四种视口和白色、深色、青瓷三套主题，共 38 张前后截图。令牌页在 1440px 和 390px 复验。截图仅存本机 `output/playwright/workweb-only-0988f046/`。
- 直接 wheel 和 sdist 转 wheel 的 50 份资源一致，通过隔离启动与旧资源拒绝访问检查。资源清单 SHA-256 为 `15f206f7bfb4a73d921262cd550ad2dfc1db64c5a4318455aa36a8325a043ea0`。
- 当前 OpenAPI 3.1.0 的 250 条路径和 308 个操作与来源提交逐字节一致。规范化 JSON 的 SHA-256 为 `5663b20c69034c90bf56e8be6e0f8fa588b0cbf8a1167685d5fe486443a4d6fc`。
- Pyright 严格范围为 0 错误、0 警告。Ruff、Python 格式和 34 个原生 JS 模块语法通过。Prettier 标记了两份既有共享资源 `web/ui/image-data.js` 与 `web/ui/tokens.css` 的格式。

本批执行专项与隔离构建，当前源码尚未经过离线全量和发布候选验收。旧维护程序的资源检查依赖旧页面路径，WorkWeb 发行包使用本批维护程序校验和准备。

## 复核入口

- 运行 `uv run --no-sync python scripts/check_package.py` 验证两条打包链和隔离启动。
- 使用 [功能开发地图](index/FEATURES.md) 选择受影响的 WorkWeb 与 HTTP 专项。
- 查看 [开发状态](STATUS.md) 获取本批实际验证范围。
