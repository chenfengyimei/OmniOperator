# 本地 Agent 产品

这里是 OmniOperator（小鱼）的 Python 产品源码。V2 实例负责回合、模型、调度、审批、存储和平台能力的组装。OmniWeave Architecture（OWA）通过实例的功能安装器接入，用同一套 Run 队列、预算和回执协调 Router、Worker 与 Ticket。唯一工作台 WorkWeb 的界面源码位于仓库根目录的 `WorkWeb/ui/`。

[项目介绍](../docs/README.md) · [开发交接](../docs/v/HANDOFF.md) · [V2 架构](../docs/v/reference/ARCHITECTURE.md) · [OWA 运行合同](../docs/v/reference/OMNIWEAVE.md) · [仓库结构](../docs/v/reference/REPOSITORY_STRUCTURE.md)

```text
agent/
  pyproject.toml       产品依赖、打包、omni/omni-web/omni-qq/omni-heartbeat
  src/omni/
    domain/            V2纯领域合同
    application/       V2 应用用例、内核与 OWA 编排
    adapters/          V2数据/平台/通道适配
    composition/       V2独立实例、CLI/Web组装根
    bootstrap.py       V1兼容组装根
    core/              Agent 内核、上下文、review、调度
    channels/          兼容入口、QQ、心跳与终端适配
    tools/             文件、命令、浏览器、安卓、MCP 等能力域
    memory/            记忆、档案、会话和运行账本
    llm/               模型、embedding 与用量协议
    safety/            审批、风险与无人值守策略
    plugins/           插件宿主和扩展注册
    system/            平台原语、服务、目录与索引
    config.py          声明配置与路径锚点
  tests/v2/            V2 按 core/http/ui/platforms/operations/integrations 分组的测试
  tests/omni_test_support/v2/  V2 共享样例与路径助手
  tests/test_*.py      保留的 V1 与通用守卫；conftest/离线插件仍在 tests 根
  config/              可提交的配置模板
  scripts/             产品校验、评测、诊断与开发脚本的正式实现
```

从仓库根执行 `uv run pytest`、`uv run omni-web` 等原命令仍然有效；也可
`cd agent` 后执行。锁文件与虚拟环境由根 uv 工作区统一管理，无须建立第二套环境。

使用 `omni-web --open-browser` 或 `python -m omni serve --open-browser` 打开 WorkWeb。V1 用户配置、`.env`、资料和运行技能由历史实例的 RuntimePaths 管理。
`agent/config/` 只有模板。代码目录重排不会迁移真实数据。安装/启动脚本在根 `scripts/`，
其中旧开发命令只有转发器；开发新能力修改这里的正式实现。

V2 平台适配实现按 `adapters/platform/{desktop,services,releases,runtime}` 归组，Linux 桌面实现位于 `desktop/linux`。原生资源仍位于固定 workers 目录。完整新旧路径见仓库目录说明中的迁移清单。
