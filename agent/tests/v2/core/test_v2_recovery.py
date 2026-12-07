"""DEV-03 bounded failure recovery, capacity yield and interruption recovery on the Run detail.

These scenarios use the real engine: a parked approval must not occupy the owner's whole
tool concurrency, identical failing calls must not loop forever, distinct repeated failures
must stop with an explainable reason, a cancelled wait must never dispatch, and an
interrupted Run must expose the unknown effect plus the next owner action.
"""

import asyncio
import hashlib
import sys

from omni_test_support.v2.execution import configure as configure
from omni_test_support.v2.execution import open_instance as open_instance
from omni_test_support.v2.execution import wait_state as wait_state
from sqlalchemy import select, update

from omni.adapters.persistence import schema as s
from omni.domain.contracts import ActionResult, Effect, Invocation, ModelReply, Outcome
from omni.domain.routing import POLICY_DEFAULT


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


async def kernel_policy(instance, agent, **kernel):
    await instance.routing.save(agent, {**POLICY_DEFAULT, "kernel": {"background_learning": False, **kernel}}, 0)


async def workspace(instance, agent, path, **updates):
    path.mkdir(exist_ok=True)
    app = instance.application
    current = await app.settings(agent)
    await app.save_settings(agent, {**current["value"], "workspace": str(path), **updates}, current["revision"])


async def settle_turn(app, agent, run):
    while True:
        row = await app.get_run(agent, run)
        if row["state"] in {"succeeded", "failed", "interrupted"}:
            return row
        for approval in await app.approvals(agent):
            await app.approve(agent, approval["id"], True, approval["policy_revision"])
        await asyncio.sleep(0.02)


class ParkingModel:
    async def complete(self, messages, tools, settings):
        prompt = str(next((row.get("content") for row in messages if row.get("role") == "user"), ""))
        has_tool = any(row.get("role") == "tool" for row in messages)
        if "hold" in prompt:
            if not has_tool:
                return ModelReply(
                    "",
                    (Invocation("hold-write", "files_write", {"path": "held.txt", "content": "held"}),),
                    cost_micro=0,
                )
            return ModelReply("held done", cost_micro=0)
        if not has_tool:
            return ModelReply("", (Invocation("quick-read", "files_read", {"path": "base.txt"}),), cost_micro=0)
        return ModelReply("quick done", cost_micro=0)


def test_waiting_approval_run_yields_capacity_to_independent_work(tmp_path):
    async def scenario():
        instance = await open_instance(tmp_path / "home", model=ParkingModel())
        try:
            app = instance.application
            app._concurrency = 1
            agent = await configure(app, instance._database)
            await workspace(instance, agent, tmp_path / "workspace", max_steps=6)
            await kernel_policy(instance, agent)
            (tmp_path / "workspace" / "base.txt").write_text("base", encoding="utf-8")
            held = await app.submit_turn(agent, None, "hold", "hold for owner approval", mode="agent")
            await wait_state(app, agent, held["run_id"], {"waiting_approval"}, timeout=20)
            assert await app.approvals(agent)
            quick = await app.submit_turn(agent, None, "quick", "quick independent work", mode="agent")
            async with asyncio.timeout(25):
                while True:
                    row = await app.get_run(agent, quick["run_id"])
                    if row["state"] in {"succeeded", "failed", "interrupted"}:
                        break
                    await asyncio.sleep(0.02)
            assert row["state"] == "succeeded", row
            # The independent run finished while the first run still waits for the owner.
            assert (await app.get_run(agent, held["run_id"]))["state"] == "waiting_approval"
            assert not (tmp_path / "workspace" / "held.txt").exists()
            final = await settle_turn(app, agent, held["run_id"])
            assert final["state"] == "succeeded", final
            assert (tmp_path / "workspace" / "held.txt").read_text(encoding="utf-8") == "held"
        finally:
            assert (await instance.close())["complete"]

    asyncio.run(scenario())


def test_cancelled_wait_never_dispatches_its_write(tmp_path):
    async def scenario():
        instance = await open_instance(tmp_path / "home", model=ParkingModel())
        try:
            app = instance.application
            agent = await configure(app, instance._database)
            await workspace(instance, agent, tmp_path / "workspace", max_steps=6)
            await kernel_policy(instance, agent)
            held = await app.submit_turn(agent, None, "hold", "hold for owner approval", mode="agent")
            await wait_state(app, agent, held["run_id"], {"waiting_approval"}, timeout=20)
            await app.cancel(agent, held["run_id"])
            final = await wait_state(app, agent, held["run_id"], {"cancelled"}, timeout=20)
            assert final["state"] == "cancelled"
            assert not (tmp_path / "workspace" / "held.txt").exists()

            def actions(unit):
                return [
                    dict(row)
                    for row in unit.connection.execute(
                        select(s.actions.c.tool, s.actions.c.state, s.actions.c.effect).where(
                            s.actions.c.agent_id == agent, s.actions.c.run_id == held["run_id"]
                        )
                    ).mappings()
                ]

            rows = await instance._database.read(actions)
            assert rows and all(row["state"] in {"cancelled", "denied"} for row in rows), rows
            assert all(row["effect"] == "none" for row in rows), rows
        finally:
            assert (await instance.close())["complete"]

    asyncio.run(scenario())


class RepeatFailureModel:
    def __init__(self):
        self.tool_texts = []

    async def complete(self, messages, tools, settings):
        tool_rows = [row for row in messages if row.get("role") == "tool"]
        self.tool_texts = [str(row.get("content")) for row in tool_rows]
        if len(tool_rows) < 3:
            return ModelReply(
                "",
                (
                    Invocation(
                        f"fail-{len(tool_rows)}",
                        "shell_execute",
                        {
                            "argv": [
                                sys.executable,
                                "-I",
                                "-c",
                                "print('FAILED tests/t.py::test_red - assert 1 == 2'); raise SystemExit(1)",
                            ]
                        },
                    ),
                ),
                cost_micro=0,
            )
        return ModelReply("Stopped after the bounded retries.", cost_micro=0)


def test_identical_failed_tool_calls_are_bounded_and_keep_diagnostics(tmp_path):
    async def scenario():
        model = RepeatFailureModel()
        instance = await open_instance(tmp_path / "home", model=model)
        try:
            app = instance.application
            agent = await configure(app, instance._database)
            await workspace(instance, agent, tmp_path / "workspace", max_steps=8)
            await kernel_policy(instance, agent)
            turn = await app.submit_turn(agent, None, "retry", "Run the failing check", mode="agent")
            final = await settle_turn(app, agent, turn["run_id"])
            assert final["state"] == "succeeded", final

            # Two real dispatches; the third identical call is refused before an action exists.
            def actions(unit):
                return unit.connection.execute(
                    select(s.actions.c.id).where(
                        s.actions.c.agent_id == agent,
                        s.actions.c.run_id == turn["run_id"],
                        s.actions.c.tool == "shell_execute",
                    )
                ).all()

            assert len(await instance._database.read(actions)) == 2
            assert "[failure digest]" in model.tool_texts[0]
            assert "tests/t.py::test_red" in model.tool_texts[0]
            assert "retry_limit_reached" in model.tool_texts[2]
            assert "change the arguments" in model.tool_texts[2]
        finally:
            assert (await instance.close())["complete"]

    asyncio.run(scenario())


class NoProgressModel:
    async def complete(self, messages, tools, settings):
        failures = len([row for row in messages if row.get("role") == "tool"])
        if failures < 4:
            return ModelReply(
                "",
                (
                    Invocation(
                        f"fail-{failures}",
                        "shell_execute",
                        {"argv": [sys.executable, "-I", "-c", f"raise SystemExit({failures + 1})"]},
                    ),
                ),
                cost_micro=0,
            )
        return ModelReply("should have stopped", cost_micro=0)


def test_repeated_distinct_failures_stop_with_an_explainable_reason(tmp_path):
    async def scenario():
        instance = await open_instance(tmp_path / "home", model=NoProgressModel())
        try:
            app = instance.application
            agent = await configure(app, instance._database)
            await workspace(instance, agent, tmp_path / "workspace", max_steps=10)
            await kernel_policy(instance, agent)
            turn = await app.submit_turn(agent, None, "noprogress", "Try the checks", mode="agent")
            final = await settle_turn(app, agent, turn["run_id"])
            assert final["state"] == "failed", final
            assert final["error_code"] == "repeated_no_progress", final
            advice = final["recovery"]
            assert advice["reason_code"] == "no_progress"
            assert advice["next_actions"] and advice["review_required"] is False
        finally:
            assert (await instance.close())["complete"]

    asyncio.run(scenario())


def test_interrupted_run_detail_exposes_unknown_effect_and_next_action(tmp_path):
    class Holder:
        async def complete(self, messages, tools, settings):
            return ModelReply(
                "", (Invocation("w1", "files_write", {"path": "answer.txt", "content": "x"}),), cost_micro=0
            )

    async def scenario():
        instance = await open_instance(tmp_path / "home", model=Holder())
        try:
            app = instance.application
            agent = await configure(app, instance._database)
            await workspace(instance, agent, tmp_path / "workspace", max_steps=6)
            await kernel_policy(instance, agent)
            turn = await app.submit_turn(agent, None, "interrupt", "Write the answer", mode="agent")
            run_id = turn["run_id"]
            await wait_state(app, agent, run_id, {"waiting_approval"}, timeout=20)

            def interrupt(unit):
                action = (
                    unit.connection.execute(
                        select(s.actions.c.id).where(s.actions.c.agent_id == agent, s.actions.c.run_id == run_id)
                    )
                    .scalars()
                    .first()
                )
                assert action
                unit.resolve_approval(
                    agent,
                    str(
                        unit.connection.execute(
                            select(s.approvals.c.id).where(s.approvals.c.action_id == action)
                        ).scalar_one()
                    ),
                    True,
                    unit.get_run(agent, run_id)["policy_epoch"],
                )
                unit.authorize_action(agent, action)
                unit.settle_action(
                    agent,
                    action,
                    ActionResult(
                        Outcome.UNKNOWN, "process died after dispatch", Effect.UNKNOWN, error_code="process_interrupted"
                    ),
                )
                unit.connection.execute(
                    update(s.work_items)
                    .where(s.work_items.c.agent_id == agent, s.work_items.c.run_id == run_id)
                    .values(
                        payload={
                            "decision": "review",
                            "reason": "tool_boundary_unconfirmed",
                            "resumes": 0,
                            "next_step": 2,
                        }
                    )
                )
                unit.transition(agent, run_id, "interrupted", "process_interrupted")

            await instance._database.write(interrupt)
            final = await app.get_run(agent, run_id)
            assert final["state"] == "interrupted", final
            assert final["continuation"]["decision"] == "review", final["continuation"]
            advice = final["recovery"]
            assert advice["reason_code"] == "unknown_effect"
            assert advice["review_required"] is True
            assert advice["next_actions"]
            assert "unknown_effect" in advice["missing_evidence"]
        finally:
            assert (await instance.close())["complete"]

    asyncio.run(scenario())
