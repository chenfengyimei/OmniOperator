# OmniOperator 项目介绍

OmniOperator（小鱼）是常驻本地、具有自主能动性的数字具身智能体。它以拟人情感为核心，借助本机的记忆、节律、感知与受授权的行动参与日常生活。通过 WorkWeb 可发起任务、查看模型调用、处理工具审批和核对交付结果。Windows 下双击 `start.bat` 即可进入 WorkWeb。 [使用说明](../README.md)

工作台涵盖对话、记忆、文件与媒体、定时任务、终端、浏览器以及桌面和安卓设备。实际可用的操作取决于平台、安装组件、凭据和授权。同一实例管理审批与运行记录，保留待确认或结果未知的操作供所有者核查。 [WorkWeb 功能目录](../WorkWeb/ui/feature-directory.json) · [公开接口映射](v/WORKWEB_API_MAP.md)

Python 产品位于 `agent/`，Web 界面位于 `web/`。源码职责、调用关系与测试可以从 [模块索引](v/index/MODULES.md) 查找。准备接手开发请读 [开发交接](v/HANDOFF.md)，安排验收请看 [当前进度与待办](v/STATUS.md)。
