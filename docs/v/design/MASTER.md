# WorkWeb 设计系统

WorkWeb 的界面源码在 `WorkWeb/ui/`。组件、令牌和状态语言以 [组件规范](WORKWEB_UI_COMPONENTS.md) 为准，会话、导航与阅读行为以 [交互标准](WORKWEB_UI_STANDARD.md) 为准。

## 资源与复用

| 职责 | 来源 |
| --- | --- |
| 三主题公共色板 | `web/ui/tokens.css` 的 `html[data-workweb]` |
| 排版、间距、结构令牌 | `WorkWeb/ui/tokens.css` |
| 按钮、表单、徽章、弹窗 | `WorkWeb/ui/components.css` |
| 布局与页面状态 | `WorkWeb/ui/` 中对应页面的样式 |
| 业务面板与 API | `WorkWeb/ui/panels/` 与 `WorkWeb/ui/api.js` |

页面沿用扁平实色表面、细边线和留白。CSS 使用 900、760、520 三个断点，字号至少 10px。变更 HTML、JS 和 CSS 时核对对应的资源版本串。弹窗使用原生 `<dialog>`，模型与用户文本用 `textContent` 写入。

## 导航与验证

功能条目的面板、焦点控件与回读入口在 `WorkWeb/ui/feature-directory.json` 登记。接口操作和字段以当前实例的 OpenAPI 与 [接口映射](../WORKWEB_API_MAP.md) 核对。旧书签由功能目录映射到 WorkWeb 对应条目。 [入口与归档记录](../WORKWEB_ARCHIVE.md)

界面改动覆盖桌面和 390px，核对键盘焦点、连接状态、迟到响应和各主题下的溢出，再运行对应浏览器专项。 [验收矩阵](UI_REVIEW.md)
