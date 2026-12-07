"""DEV-04.2 window-pressure behavior: deterministic anchors survive lossy compression.

Long-history compression must keep the original goal, explicit user constraints, the most
recent complete tool-call rounds and open task-plan items verbatim even when the model summary
drops them. Summary revisions keep the same anchors so a later window still contains the goal
after the source turns leave the live history.
"""

from __future__ import annotations

import asyncio
import json

from omni_test_support.v2.context import (
    Clock,
    Model,
    opened,
    prepare,
    s,
    select,
    service,
)
from omni_test_support.v2.v2_configuration_helpers import model_uow


def configure_model(u, agent):
    model_uow(u, agent)
    cfg = u.settings(agent)
    u.settings_put(agent, {**cfg["value"], "call_reservation_micro": 100}, cfg["revision"])


def seed_running_turn(u, agent, goal, *, todos=()):
    configure_model(u, agent)
    turn = u.accept_turn(agent, None, "window", goal, {})
    u.transition(agent, turn["run_id"], "running")
    if todos:
        session = u.one(s.sessions, agent, turn["session_id"])
        u._record(
            s.session_todos,
            {
                "session_id": turn["session_id"],
                "session_epoch": session["content_epoch"],
                "revision": 1,
                "items": [
                    {"id": f"t{index}", "content": text, "status": "pending"} for index, text in enumerate(todos)
                ],
                "updated_at": u.clock.now(),
            },
            agent,
        )
    return turn


def tool_round(index, size):
    return [
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": f"call-{index}",
                    "type": "function",
                    "function": {"name": "files_read", "arguments": "{}"},
                }
            ],
        },
        {"role": "tool", "content": "x" * size, "tool_call_id": f"call-{index}"},
    ]


def test_compaction_keeps_goal_constraints_open_items_and_recent_complete_rounds(tmp_path):
    async def scenario():
        async with opened(tmp_path, Clock()) as (_, db, _, agent):
            goal = "实现跨文件修复，必须保持向后兼容，不要修改公开 API"
            turn = await db.write(
                lambda u: seed_running_turn(u, agent, goal, todos=("补齐跨文件回归用例", "复跑失败用例"))
            )
            cfg = await db.read(lambda u: u.run_settings(agent, turn["run_id"]))
            head = [{"role": "system", "content": "frozen system prefix"}, {"role": "user", "content": goal}]
            rounds = [tool_round(index, 14_000) for index in range(4)]
            constraint = {"role": "user", "content": "约束：只能改 src/parser.py，禁止改公开 API"}
            # The constraint sits inside the span about to be summarized; only the
            # deterministic anchor block can keep it for the next model call.
            messages = [*head, *rounds[0], *rounds[1], constraint, *rounds[2], *rounds[3]]
            original_tail = [dict(row) for row in messages[7:]]
            model = Model()
            applied = await service(db, model).compact_run(agent, turn["run_id"], messages, (), cfg)
            assert applied is True
            assert messages[:2] == head
            assert messages[3:] == original_tail, "most recent complete tool rounds must stay intact"
            replacement = messages[2]
            assert replacement["role"] == "user"
            content = replacement["content"]
            assert "Earlier tool-round summary" in content
            assert "Anchored historical decisions" in content
            assert "Preserved progress anchors" in content
            assert goal in content
            assert "只能改 src/parser.py" in content
            assert "补齐跨文件回归用例" in content
            assert "复跑失败用例" in content
            assert '"recent_complete_tool_rounds_preserved":2' in content
            # The dropped old tool output is gone from the live window (no large body copy).
            assert "x" * 1000 not in content

    asyncio.run(scenario())


def test_summary_revision_keeps_goal_and_constraint_anchors_after_long_history(tmp_path):
    async def scenario():
        async with opened(tmp_path, Clock()) as (_, db, _, agent):
            goal = "项目目标：修复跨文件解析缺陷，必须保持向后兼容"

            def seed(u):
                configure_model(u, agent)
                session = None
                first_message = None
                for index in range(40):
                    text = goal if index == 0 else f"历史消息 {index}"
                    turn = u.accept_turn(agent, session, str(index), text, {})
                    session = turn["session_id"]
                    u.transition(agent, turn["run_id"], "running")
                    u.finish(agent, turn["run_id"], f"reply {index}")
                    if index == 0:
                        first_message = u.messages(agent, session, 2)[0]["id"]
                current = u.accept_turn(agent, session, "current", "继续当前请求", {})
                u.transition(agent, current["run_id"], "running")
                return current, first_message

            current, first_message = await db.write(seed)
            model = Model()
            result = await prepare(db, agent, current, model)
            assert result["mode"] == "summary"
            request = json.dumps(result["request"], ensure_ascii=False)
            assert "deterministic_anchors" in request
            assert goal in request
            anchors = result["summary"]["anchors"]
            assert anchors["goal"].startswith("项目目标")
            persisted = await db.read(
                lambda u: dict(
                    u.connection.execute(select(s.summaries.c.anchors).where(s.summaries.c.state == "ready"))
                    .mappings()
                    .one()
                )
            )
            assert persisted["anchors"]["goal"] == anchors["goal"]
            prompt = model.requests[0][0]["content"]
            assert "explicit constraints" in prompt
            # Erasing the anchored source invalidates the summary and clears its anchors.
            await db.write(lambda u: u.erase_message(agent, first_message))
            invalidated = await db.read(
                lambda u: dict(
                    u.connection.execute(
                        select(s.summaries.c.anchors, s.summaries.c.state).order_by(s.summaries.c.created_at).limit(1)
                    )
                    .mappings()
                    .one()
                )
            )
            assert invalidated["state"] == "invalidated" and invalidated["anchors"] is None

    asyncio.run(scenario())
