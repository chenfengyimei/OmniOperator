---
name: project-handoff
description: 接手项目：核对分支、台账、证据与未提交改动
version: 1
platforms:
- windows
- macos
- linux
---

# project-handoff（项目接手与交接）

## When to Use（何时用）

- 新会话或换设备接手 OmniOperator 开发
- 需要判断当前分支、候选、证据、台账与未提交改动状态
- 准备在共享仓库中开始一批改动，或收口时写给下一位接手者

## Procedure（步骤）

1. **读入口**：`docs/v/HANDOFF.md` 当前条目 → `docs/v/ROADMAP.md`（版本/批次/决策）→ `docs/v/STATUS.md` 与 `docs/v/tasks.json` 的 `next`；不凭记忆判断现状。
2. **核对仓库**：`git status --short --branch`、`git log --oneline -5`、`git rev-parse HEAD`，对照 ROADMAP/候选证据冻结的 commit；检查 `git worktree list` 与任务分支。
3. **保留他人在途改动**：只暂存本批明确路径，不 `git add -A`；共享迁移/锁文件/组装根/索引单写者；需要干净环境时用独立 worktree（候选证据必须在候选 commit 的 worktree 重放）。
4. **核实证据**：检查 `docs/v/evidence` 与 `docs/v/index` 中相关回执/基线是否绑定当前候选、是否过期；外部缺失项保持 `env-blocked`，不把待办写成通过。
5. **开始工作**：从 tasks/ROADMAP 领取一个就绪任务，先跑受影响专项 `-n 0`；批次收口更新 tasks/STATUS/证据、再生索引并跑快车道，推 Gitee 再推 GitHub 同 SHA。

## Pitfalls（坑）

- 只看旧交接不看当前 `git status`，覆盖其他会话未提交改动。
- 在 HEAD 上重放候选证据，而候选源码指纹属于更早 commit。
- 用旧全量结果证明新源码；把 `env-blocked` 写成通过。
- 把生成物基线从脏工作树提交，干净检出 `--check` 失败。

## Verification（验证）

- 能说出：当前分支/HEAD、候选 commit/产物、24h/门状态、未提交改动归属、下一批就绪任务与验收。
- 工作树只包含本批提交；双远端 SHA 一致；快车道与相关生成物 `--check` 通过。
- 交接信息写入 HANDOFF/tasks/批次回执，下一位可复跑命令。
