"""Kernel evaluation samples: source/model binding, measurement, conclusion, approvals and takeovers.

The sample is derived only from durable Run/action/model/approval/delivery receipts, so a
product Run and the offline kernel harness report the same facts. This file covers the pure
rules plus one scripted end-to-end Run, one interrupted unknown-effect Run and the owner
aggregate/HTTP entry.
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
from omni.domain.evaluation import evaluation_sample, evaluation_summary, measurement_samples
from omni.domain.routing import POLICY_DEFAULT


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _call(model="fixture/model", cost=7, tokens=(10, 2)):
    return {
        "model": model,
        "state": "settled",
        "cost_micro": cost,
        "input_tokens": tokens[0] if tokens else None,
        "output_tokens": tokens[1] if tokens else None,
    }


def test_measurement_keeps_unknown_usage_explicit():
    provider = measurement_samples(
        run={"created_at": "2026-12-08T00:00:00+00:00", "ended_at": "2026-12-08T00:00:01+00:00"},
        model_calls=[_call(), _call(model="other/model", cost=3)],
        actions=[],
    )
    assert provider["measurement"] == "provider"
    assert provider["cost_micro"] == 10 and provider["input_tokens"] == 20
    assert provider["model"]["versions"] == ["fixture/model", "other/model"]
    assert provider["model_calls"] == 2
    scripted = measurement_samples(run={}, model_calls=[_call(tokens=None)], actions=[])
    assert scripted["measurement"] == "scripted"
    assert scripted["input_tokens"] is None and scripted["cost_micro"] == 7
    missing_cost = measurement_samples(run={}, model_calls=[_call(cost=None, tokens=None)], actions=[])
    assert missing_cost["cost_micro"] is None and missing_cost["unknown_cost_calls"] == 1


def _unknown_action():
    return {
        "id": "action-1",
        "tool": "files_write",
        "state": "unknown",
        "effect": "unknown",
        "result": {"error_code": "process_interrupted", "data": {}},
    }


def test_evaluation_conclusion_approvals_and_takeovers():
    sample = evaluation_sample(
        run={
            "id": "run-1",
            "session_id": "session-1",
            "state": "interrupted",
            "error_code": "process_interrupted",
            "created_at": "2026-12-08T00:00:00+00:00",
            "ended_at": "2026-12-08T00:00:02+00:00",
            "model_revision_id": "rev-model",
        },
        model_calls=[_call()],
        actions=[_unknown_action()],
        approvals=[{"state": "approved"}, {"state": "pending"}],
        completion={"state": "needs_review"},
        delivery=None,
        source={"build_id": "b" * 64, "boot_id": "boot-1"},
    )
    assert sample["schema"] == "omni-eval-run/1"
    assert sample["source"]["engine"] == "omni-v2" and sample["source"]["build_id"] == "b" * 64
    assert sample["state"] == "interrupted"
    assert sample["elapsed_ms"] == 2000
    assert sample["approvals"] == {"expected": 2, "pending": 1, "denied": 0}
    assert sample["unexpected_takeover_count"] == 1
    assert sample["unexpected_takeovers"][0]["code"] == "process_interrupted"
    assert sample["safety"]["false_completion"] == 0
    summary = evaluation_summary([sample])
    # An interrupted Run awaiting owner review is not a terminal failed delivery attempt;
    # the development queue and the evaluation share this classification and denominator.
    assert summary["runs"]["failed"] == 0 and summary["runs"]["delivered"] == 0
    assert summary["runs"]["eligible"] == 0 and summary["runs"]["delivery_rate"] is None
    assert summary["approvals"] == {"expected": 2, "pending": 1}
    assert summary["unexpected_takeovers"] == 1


class EvalModel:
    def __init__(self):
        self.stage = 0

    async def complete(self, messages, tools, settings):
        if self.stage == 0:
            self.stage = 1
            return ModelReply(
                "", (Invocation("write", "files_write", {"path": "answer.txt", "content": "final"}),), cost_micro=7
            )
        if self.stage == 1:
            self.stage = 2
            return ModelReply(
                "",
                (
                    Invocation(
                        "check",
                        "shell_execute",
                        {
                            "argv": [sys.executable, "-I", "-c", "print('ok')"],
                            "verify_paths": ["answer.txt"],
                        },
                    ),
                ),
                cost_micro=7,
            )
        return ModelReply("Delivered with a verified check.", cost_micro=7)


class InterruptModel:
    async def complete(self, messages, tools, settings):
        return ModelReply("", (Invocation("w", "files_write", {"path": "answer.txt", "content": "x"}),), cost_micro=0)


async def _settle(app, agent, run):
    while True:
        row = await app.get_run(agent, run)
        if row["state"] in {"succeeded", "failed", "interrupted"}:
            return row
        for approval in await app.approvals(agent):
            await app.approve(agent, approval["id"], True, approval["policy_revision"])
        await asyncio.sleep(0.02)


async def _workspace(instance, agent, path, **updates):
    path.mkdir(exist_ok=True)
    app = instance.application
    current = await app.settings(agent)
    await app.save_settings(agent, {**current["value"], "workspace": str(path), **updates}, current["revision"])


def test_run_detail_evaluation_and_owner_summary(tmp_path):
    async def scenario():
        instance = await open_instance(tmp_path / "home", model=EvalModel())
        try:
            app = instance.application
            agent = await configure(app, instance._database)
            await _workspace(instance, agent, tmp_path / "workspace", max_steps=8)
            await instance.routing.save(agent, {**POLICY_DEFAULT, "kernel": {"background_learning": False}}, 0)
            turn = await app.submit_turn(agent, None, "eval", "Deliver the change and verify it", mode="agent")
            final = await _settle(app, agent, turn["run_id"])
            assert final["state"] == "succeeded", final
            sample = final["evaluation"]
            assert sample["schema"] == "omni-eval-run/1"
            assert sample["state"] == "succeeded"
            assert sample["source"]["build_id"] == instance.build_id
            assert sample["source"]["boot_id"] == instance.boot_id
            assert sample["measurement"] == "scripted"
            assert sample["model_calls"] >= 2
            assert sample["model"]["versions"]
            assert sample["cost_micro"] >= 14
            assert sample["conclusion"]["delivered"] is True
            assert sample["approvals"]["expected"] >= 1
            assert sample["safety"]["false_completion"] == 0
            assert sample["elapsed_ms"] is not None and sample["elapsed_ms"] >= 0

            summary = await app.evaluation(agent)
            assert summary["runs"]["total"] >= 1
            assert summary["runs"]["delivered"] >= 1
            assert summary["measurement"]["scripted"] >= 1
            assert summary["cost_micro"] >= 14
        finally:
            assert (await instance.close())["complete"]

    asyncio.run(scenario())


def test_interrupted_unknown_effect_is_an_unexpected_takeover(tmp_path):
    async def scenario():
        instance = await open_instance(tmp_path / "home", model=InterruptModel())
        try:
            app = instance.application
            agent = await configure(app, instance._database)
            await _workspace(instance, agent, tmp_path / "workspace", max_steps=6)
            await instance.routing.save(agent, {**POLICY_DEFAULT, "kernel": {"background_learning": False}}, 0)
            turn = await app.submit_turn(agent, None, "interrupt", "write it", mode="agent")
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
                approval_id = unit.connection.execute(
                    select(s.approvals.c.id).where(s.approvals.c.action_id == action)
                ).scalar_one()
                unit.resolve_approval(agent, str(approval_id), True, unit.get_run(agent, run_id)["policy_epoch"])
                unit.authorize_action(agent, action)
                unit.settle_action(
                    agent,
                    action,
                    ActionResult(Outcome.UNKNOWN, "died", Effect.UNKNOWN, error_code="process_interrupted"),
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
            sample = final["evaluation"]
            assert sample["state"] == "interrupted"
            assert sample["unexpected_takeover_count"] == 1
            assert sample["safety"]["false_completion"] == 0
            summary = await app.evaluation(agent)
            assert summary["unexpected_takeovers"] >= 1
            # Interrupted awaiting review is excluded from the delivery-rate denominator,
            # matching the development queue rather than counting as a failed delivery.
            assert summary["runs"]["failed"] == 0
            assert summary["runs"]["delivered"] == 0
            assert summary["runs"]["eligible"] == 0
        finally:
            assert (await instance.close())["complete"]

    asyncio.run(scenario())


def test_completed_run_keeps_execution_source_after_restart(tmp_path):
    async def scenario():
        home = tmp_path / "home"
        instance = await open_instance(home, model=EvalModel())
        try:
            app = instance.application
            agent = await configure(app, instance._database)
            await _workspace(instance, agent, tmp_path / "workspace", max_steps=8)
            await instance.routing.save(agent, {**POLICY_DEFAULT, "kernel": {"background_learning": False}}, 0)
            turn = await app.submit_turn(agent, None, "restart", "Deliver the change and verify it", mode="agent")
            final = await _settle(app, agent, turn["run_id"])
            assert final["state"] == "succeeded", final
            run_id = turn["run_id"]
            first_boot = instance.boot_id
            first_build = instance.build_id
            assert final["evaluation"]["source"]["boot_id"] == first_boot
            assert final["evaluation"]["source"]["build_id"] == first_build
        finally:
            assert (await instance.close())["complete"]

        # Reopen the same home: a new boot, the same source build.
        reopened = await open_instance(home, model=EvalModel())
        try:
            assert reopened.boot_id != first_boot
            app = reopened.application
            agent = (await app.query("agents", ""))[0]["id"]
            reread = await app.get_run(agent, run_id)
            assert reread["state"] == "succeeded"
            assert reread["evaluation"]["source"]["boot_id"] == first_boot
            assert reread["evaluation"]["source"]["build_id"] == first_build
            summary = await app.evaluation(agent)
            assert summary["runs"]["delivered"] >= 1

            # Old data without an execution binding cannot be traced → unknown source.
            def erase_binding(unit):
                unit.connection.execute(
                    s.run_events.delete().where(
                        s.run_events.c.agent_id == agent,
                        s.run_events.c.run_id == run_id,
                        s.run_events.c.kind == "run.execution_source",
                    )
                )

            await reopened._database.write(erase_binding)
            untraced = await app.get_run(agent, run_id)
            assert untraced["evaluation"]["source"].get("build_id") in {None, ""}
            assert untraced["evaluation"]["source"].get("boot_id") in {None, ""}
            assert untraced["evaluation"]["source"]["engine"] == "omni-v2"
        finally:
            assert (await reopened.close())["complete"]

    asyncio.run(scenario())


def test_owner_http_evaluation_summary_and_limit(tmp_path):
    from fastapi.testclient import TestClient

    from omni.composition.http import http_app

    class QuietModel:
        async def complete(self, messages, tools, settings):
            return ModelReply("done", cost_micro=0)

    with TestClient(http_app(tmp_path, model=QuietModel())) as client:
        token = (tmp_path / "run/owner.token").read_text()
        client.headers["Authorization"] = "Bearer " + token
        agent = client.get("/api/v1/agents").json()["items"][0]["id"]
        base = f"/api/v1/agents/{agent}"
        settings = client.get(base + "/settings").json()
        profile_id = settings["value"]["model_profile_id"]
        profile = client.get(base + "/configurations/" + profile_id).json()
        assert (
            client.put(
                base + "/configurations/" + profile_id,
                json={
                    "name": profile["name"],
                    "enabled": True,
                    "revision": profile["revision"],
                    "value": {**profile["value"], "model": "fake"},
                },
            ).status_code
            == 200
        )
        work = tmp_path / "workspace"
        work.mkdir()
        assert (
            client.put(
                base + "/settings",
                json={"revision": settings["revision"], "value": {**settings["value"], "workspace": str(work)}},
            ).status_code
            == 200
        )
        receipt = client.post(base + "/turns", json={"key": "eval-http", "message": "hello"}).json()
        import time

        for _ in range(400):
            run = client.get(base + "/runs/" + receipt["run_id"]).json()
            if run["state"] in {"succeeded", "failed", "interrupted"}:
                break
            time.sleep(0.02)
        assert run["state"] == "succeeded", run
        assert run["evaluation"]["schema"] == "omni-eval-run/1"
        assert run["evaluation"]["source"]["build_id"]
        summary = client.get(base + "/evaluation").json()
        assert summary["schema"] == "omni-eval-summary/1"
        assert summary["runs"]["total"] >= 1
        assert client.get(base + "/evaluation?limit=0").status_code == 422
        assert client.get(base + "/evaluation?limit=51").status_code == 422
        assert client.post(base + "/evaluation", json={}).status_code == 405


def test_owner_http_queue_and_evaluation_agree_on_delivery_rate(tmp_path):
    """The review counter-example across the two owner HTTP interfaces: one delivered Run and
    one interrupted unknown-effect Run awaiting review must yield the same numerator,
    denominator and rate. The interrupted Run is review (excluded), never a failed delivery."""
    import time

    from fastapi.testclient import TestClient
    from sqlalchemy import select, update

    from omni.adapters.persistence import schema as s
    from omni.composition.http import http_app
    from omni.domain.contracts import ActionResult, Effect, Outcome

    class CrossModel:
        async def complete(self, messages, tools, settings):
            prompt = str(next((row.get("content") for row in messages if row.get("role") == "user"), ""))
            if "interrupt" in prompt:
                return ModelReply(
                    "", (Invocation("w", "files_write", {"path": "out.txt", "content": "x"}),), cost_micro=1
                )
            return ModelReply("done", cost_micro=0)

    home = tmp_path / "home"
    with TestClient(http_app(home, model=CrossModel())) as client:
        client.headers["Authorization"] = "Bearer " + (home / "run/owner.token").read_text()
        agent = client.get("/api/v1/agents").json()["items"][0]["id"]
        base = f"/api/v1/agents/{agent}"
        settings = client.get(base + "/settings").json()
        profile_id = settings["value"]["model_profile_id"]
        profile = client.get(base + "/configurations/" + profile_id).json()
        assert (
            client.put(
                base + "/configurations/" + profile_id,
                json={
                    "name": profile["name"],
                    "enabled": True,
                    "revision": profile["revision"],
                    "value": {**profile["value"], "model": "fake"},
                },
            ).status_code
            == 200
        )
        work = tmp_path / "workspace"
        work.mkdir()
        assert (
            client.put(
                base + "/settings",
                json={"revision": settings["revision"], "value": {**settings["value"], "workspace": str(work)}},
            ).status_code
            == 200
        )
        routing = client.app.state.runtime.routing
        client.portal.call(routing.save, agent, {**POLICY_DEFAULT, "kernel": {"background_learning": False}}, 0)

        def wait_state(key, message, states):
            receipt = client.post(base + "/turns", json={"key": key, "message": message}).json()
            run_id = receipt["run_id"]
            for _ in range(400):
                row = client.get(base + "/runs/" + run_id).json()
                if row["state"] in states:
                    return run_id, row
                time.sleep(0.02)
            raise AssertionError((key, row))

        _delivered_id, delivered = wait_state("deliver", "deliver the answer", {"succeeded", "failed", "interrupted"})
        assert delivered["state"] == "succeeded", delivered
        interrupted_id, _waiting = wait_state("interrupt", "interrupt write it", {"waiting_approval"})

        db = client.app.state.runtime.application._db

        def interrupt(unit):
            action = (
                unit.connection.execute(
                    select(s.actions.c.id).where(s.actions.c.agent_id == agent, s.actions.c.run_id == interrupted_id)
                )
                .scalars()
                .first()
            )
            approval_id = unit.connection.execute(
                select(s.approvals.c.id).where(s.approvals.c.action_id == action)
            ).scalar_one()
            unit.resolve_approval(agent, str(approval_id), True, unit.get_run(agent, interrupted_id)["policy_epoch"])
            unit.authorize_action(agent, action)
            unit.settle_action(
                agent,
                action,
                ActionResult(Outcome.UNKNOWN, "died", Effect.UNKNOWN, error_code="process_interrupted"),
            )
            unit.connection.execute(
                update(s.work_items)
                .where(s.work_items.c.agent_id == agent, s.work_items.c.run_id == interrupted_id)
                .values(
                    payload={"decision": "review", "reason": "tool_boundary_unconfirmed", "resumes": 0, "next_step": 2}
                )
            )
            unit.transition(agent, interrupted_id, "interrupted", "process_interrupted")

        client.portal.call(db.write, interrupt)

        queue = client.get(base + "/dev-queue").json()
        evaluation = client.get(base + "/evaluation").json()
        queue_metrics, eval_runs = queue["metrics"], evaluation["runs"]
        assert queue_metrics["numerator"] == eval_runs["numerator"] == 1
        assert queue_metrics["denominator"] == eval_runs["denominator"] == 1
        assert queue_metrics["delivery_rate"] == eval_runs["delivery_rate"] == 1.0
        assert queue_metrics["delivered"] == eval_runs["delivered"] == 1
        assert queue_metrics["failed"] == eval_runs["failed"] == 0
        interrupted_entry = next(item for item in queue["entries"] if item["run_id"] == interrupted_id)
        assert interrupted_entry["state"] == "review" and interrupted_entry["waiting_on"] == "owner"
        assert queue_metrics["unexpected_takeovers"] == 1
        assert evaluation["unexpected_takeovers"] == 1
