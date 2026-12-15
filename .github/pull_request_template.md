## 改了什么

- 范围/批次（B003+）：
- 改动文件与关键原因：
- 架构/数据/API/UI 影响（没有就写“无”）：

## 验证与证据

- 专项（nodeid/命令/结果/耗时）：
- 快车道：`uv run --no-sync python scripts/ci_fast.py` → 结果：
- 全量是否需要/是否已覆盖（源码/测试/依赖/配置是否与上次全量一致）：
- 生成物基线：`type_coverage`/`code_health`/`architecture_audit`/`doc_metrics`/`project_index`/`task_status` 是否需要再生（列出）：
- 外部条件或 `env-blocked`（条件/owner/复跑命令）：

## 检查清单

- [ ] 未静默跳过测试、未缩短被测超时、未放宽断言；默认套件离线
- [ ] 未使用 `uv sync` 重建环境；未在并发全量运行时启动另一份全量
- [ ] `tasks.json`/`STATUS.md`/相关文档已同步；新增文件已进 `project_index`
- [ ] 变更按证据失效矩阵需要重取证据（列出）或确认不失效
- [ ] 保留其他会话在途改动；仅提交本批路径
- [ ] 证据与回执已脱敏；原始日志/截图不入库、不上传
