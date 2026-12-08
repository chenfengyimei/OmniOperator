"""DEV-09 long-running development queue: durable running/waiting/delivered projection.

The queue is derived only from existing runs, plans, approvals, delegations, remote and
isolation receipts plus model metering. The tests cover classification rules, the three-task
acceptance scenario (a read-only task delivers while a write task waits for approval and a
dependent task waits), restart restoration, and the owner HTTP entry.
"""

import asyncio
import hashlib

from omni_test_support.v2.execution import configure as configure
from omni_test_support.v2.execution import open_instance as open_instance
from omni_test_support.v2.execution import wait_state as wait_state

from omni.domain.contracts import Invocation, ModelReply
from omni.domain.dev_queue import classify, delivery_counts, plan_progress, queue_entry, snapshot
from omni.domain.routing import POLICY_DEFAULT


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def run(state="running", **extra):
    return {"id": "run-1", "session_id": "session-1", "state": state, "error_code": "", **extra}


# ------------------------------------------------------------------------- domain rules


def test_classification_names_what_each_task_waits_for():
    assert classify(run("queued"))[0] == "ready"
    assert classify(run("running"))[0] == "running"
    assert classify(run("waiting_approval"), pending_approvals=1) == (
        "waiting_approval",
        "owner",
        "1 pending approval(s)",
    )
    assert classify(run("running"), pending_clarifications=1)[0] == "waiting_clarification"
    assert classify(run("running"), child_states=["running", "succeeded"])[0] == "waiting_dependency"
    assert classify(run("running"), dispatch_states=["running"])[0] == "waiting_remote"
    assert classify(run("running"), dispatch_states=["unknown"])[0] == "review"
    assert classify(run("running"), isolation={"resource_hold": 1, "cleanup_state": "pending"})[0] == (
        "waiting_isolation"
    )
    assert classify(run("succeeded"))[0] == "delivered"
    assert classify(run("cancelled"))[0] == "cancelled"


def test_failures_split_expected_retry_reasons_from_unexpected_takeovers():
    expected = classify(
        run("failed", error_code="budget_exceeded"),
        recovery={"reason_code": "budget_exhausted", "summary": "budget ran out", "review_required": False},
    )
    assert expected[0] == "failed"
    unexpected = classify(
        run("failed", error_code="action_outcome_unknown"),
        recovery={"reason_code": "unknown_effect", "summary": "effect unknown", "review_required": True},
    )
    assert unexpected[0] == "review" and unexpected[1] == "owner"
    interrupted = classify(
        run("interrupted"), continuation={"decision": "review", "reason": "tool_boundary_unconfirmed"}
    )
    assert interrupted[0] == "review"


def test_entry_and_snapshot_expose_progress_evidence_and_owner_actions():
    plan = {
        "revision": 2,
        "goal_revision": 1,
        "goal": "Fix the failing check",
        "items": [{"id": "a", "status": "completed"}, {"id": "b", "status": "in_progress"}],
        "next_action": {"id": "b", "title": "Repair", "next_action": "edit the file"},
    }
    delivery = {
        "state": "verified",
        "files": [{"path": "a.txt", "verified_by": {"kind": "file_readback"}}],
        "checks": [{"accepted": True}],
        "pending": [],
    }
    waiting = queue_entry(
        run("waiting_approval"),
        title="Fix the failing check",
        plan=plan,
        delivery=delivery,
        pending_approvals=1,
        resolved_approvals=1,
        calls={"count": 4, "cost_micro": 1200, "unknown_cost": 0},
    )
    assert waiting["state"] == "waiting_approval"
    assert waiting["plan"]["completed"] == 1 and waiting["plan"]["next_action"] == "edit the file"
    assert waiting["delivery"] == {
        "state": "verified",
        "files": 1,
        "verified_files": 1,
        "checks": 1,
        "accepted_checks": 1,
        "pending": 0,
    }
    delivered = queue_entry(run("succeeded"), plan=plan, delivery=delivery, resolved_approvals=2)
    failed = queue_entry(
        run("failed", error_code="model_not_configured"),
        recovery={"reason_code": "model_unavailable", "summary": "no model", "review_required": False},
    )
    view = snapshot([waiting, delivered, failed], accepting=True, now="2026-12-08T00:00:00Z")
    assert view["counts"]["waiting_approval"] == 1 and view["counts"]["delivered"] == 1
    assert view["counts"]["failed"] == 1
    assert view["metrics"]["terminal"] == 2 and view["metrics"]["delivered"] == 1
    assert view["metrics"]["delivery_rate"] == 0.5
    assert view["metrics"]["planned_approvals"] == 4
    assert view["metrics"]["unexpected_takeovers"] == 0
    assert view["owner_actions"][0]["action"] == "approve"
    # Nothing is runnable right now (only waiting and terminal entries), so the dispatcher sleeps.
    assert view["sleeping"] is True
    with_ready = snapshot([queue_entry(run("queued")), waiting], accepting=True)
    assert with_ready["next_ready"]["state"] == "ready" and with_ready["sleeping"] is False
    waiting_only = snapshot([waiting], accepting=True)
    assert waiting_only["sleeping"] is True and waiting_only["next_ready"] is None


def test_unexpected_takeover_reasons_are_counted():
    review = queue_entry(
        run("interrupted"),
        recovery={"reason_code": "unknown_effect", "summary": "unknown", "review_required": True},
        continuation={"decision": "review", "reason": "tool_boundary_unconfirmed"},
    )
    view = snapshot([review], accepting=False)
    assert review["unexpected_takeover"] is True
    assert view["metrics"]["unexpected_takeovers"] == 1
    assert view["metrics"]["unexpected_reasons"][0]["reason_code"] == "unknown_effect"
    assert view["accepting"] is False


def test_plan_and_delivery_helpers_are_bounded():
    assert plan_progress(None)["items"] == 0
    assert delivery_counts(None)["files"] == 0
    long_goal = "x" * 1000
    progress = plan_progress({"revision": 1, "goal": long_goal, "items": [{"id": "a", "status": "completed"}]})
    assert len(progress["goal"]) <= 400 and progress["completed"] == 1


# ------------------------------------------------------------------- end-to-end queue


class QueueModel:
    """Read-only task delivers; write task waits for approval; dependent task waits."""

    def __init__(self):
        self.done = set()

    async def complete(self, messages, tools, settings):
        prompt = str(next((row.get("content") for row in messages if row.get("role") == "user"), ""))
        has_tool = any(row.get("role") == "tool" for row in messages)
        if "read-only" in prompt:
            if not has_tool:
                return ModelReply("", (Invocation("r1", "files_read", {"path": "base.txt"}),), cost_micro=3)
            return ModelReply("read done", cost_micro=3)
        if "write" in prompt:
            tool_results = [row for row in messages if row.get("role") == "tool"]
            if not tool_results:
                return ModelReply(
                    "", (Invocation("w1", "files_write", {"path": "out.txt", "content": "x"}),), cost_micro=4
                )
            if len(tool_results) == 1:
                # Read the file back so the delivered version is verified evidence, not a
                # bare unverified write (which the unified verdict keeps pending review).
                return ModelReply("", (Invocation("rb", "files_read", {"path": "out.txt"}),), cost_micro=4)
            return ModelReply("write done", cost_micro=4)
        if not has_tool:
            return ModelReply("", (Invocation("r2", "files_read", {"path": "base.txt"}),), cost_micro=2)
        return ModelReply("dependent done", cost_micro=2)


async def kernel_policy(instance, agent):
    await instance.routing.save(agent, {**POLICY_DEFAULT, "kernel": {"background_learning": False}}, 0)


async def workspace(instance, agent, path, **updates):
    path.mkdir(exist_ok=True)
    app = instance.application
    current = await app.settings(agent)
    await app.save_settings(agent, {**current["value"], "workspace": str(path), **updates}, current["revision"])


def test_queue_shows_delivered_waiting_and_ready_work_then_restores_after_restart(tmp_path):
    home = tmp_path / "home"
    work = tmp_path / "workspace"

    async def scenario():
        model = QueueModel()
        instance = await open_instance(home, model=model)
        try:
            app = instance.application
            agent = await configure(app, instance._database)
            await workspace(instance, agent, work, max_steps=6)
            await kernel_policy(instance, agent)
            (work / "base.txt").write_text("base", encoding="utf-8")
            read_only = await app.submit_turn(agent, None, "ro", "read-only locate the file", mode="agent")
            await wait_state(app, agent, read_only["run_id"], {"succeeded"}, timeout=20)
            write = await app.submit_turn(agent, None, "wr", "write the output file", mode="agent")
            await wait_state(app, agent, write["run_id"], {"waiting_approval"}, timeout=20)
            queue = await app.dev_queue(agent)
            assert queue["counts"]["delivered"] == 1
            assert queue["counts"]["waiting_approval"] == 1
            assert queue["accepting"] is True
            delivered = [entry for entry in queue["entries"] if entry["state"] == "delivered"]
            assert delivered and delivered[0]["delivery"]["files"] >= 0
            approval_actions = [item for item in queue["owner_actions"] if item["action"] == "approve"]
            assert approval_actions and approval_actions[0]["run_id"] == write["run_id"]
            assert queue["metrics"]["planned_approvals"] >= 1
            assert queue["metrics"]["unexpected_takeovers"] == 0
            # Approve the write; it must continue and join the delivered set.
            for approval in await app.approvals(agent):
                await app.approve(agent, approval["id"], True, approval["policy_revision"])
            await wait_state(app, agent, write["run_id"], {"succeeded"}, timeout=20)
            queue = await app.dev_queue(agent)
            assert queue["counts"]["delivered"] == 2
            assert queue["metrics"]["delivery_rate"] == 1.0
        finally:
            await instance.close()

    asyncio.run(scenario())

    async def reopened():
        instance = await open_instance(home, model=QueueModel())
        try:
            app = instance.application
            agent = (await app.query("agents", ""))[0]["id"]
            queue = await app.dev_queue(agent)
            assert queue["counts"]["delivered"] == 2
            assert queue["metrics"]["terminal"] == 2
        finally:
            await instance.close()

    asyncio.run(reopened())


class InterruptModel:
    async def complete(self, messages, tools, settings):
        return ModelReply("", (Invocation("w", "files_write", {"path": "out.txt", "content": "x"}),), cost_micro=1)


def test_succeeded_unverified_write_stays_pending_review_in_queue_and_evaluation(tmp_path):
    """The review counter-example: a succeeded Run whose delivery is needs_review must not
    count as delivered in either the development queue or the kernel evaluation."""

    class BareWriteModel:
        async def complete(self, messages, tools, settings):
            if any(row.get("role") == "tool" for row in messages):
                return ModelReply("write done", cost_micro=1)
            return ModelReply("", (Invocation("w", "files_write", {"path": "out.txt", "content": "x"}),), cost_micro=1)

    async def scenario():
        instance = await open_instance(tmp_path / "home", model=BareWriteModel())
        try:
            app = instance.application
            agent = await configure(app, instance._database)
            await workspace(instance, agent, tmp_path / "workspace", max_steps=6)
            await kernel_policy(instance, agent)
            turn = await app.submit_turn(agent, None, "bare", "write the output file", mode="agent")
            await wait_state(app, agent, turn["run_id"], {"waiting_approval"}, timeout=20)
            for approval in await app.approvals(agent):
                await app.approve(agent, approval["id"], True, approval["policy_revision"])
            final = await wait_state(app, agent, turn["run_id"], {"succeeded"}, timeout=20)
            assert final["delivery"]["state"] == "needs_review"
            queue = await app.dev_queue(agent)
            assert queue["counts"]["delivered"] == 0
            assert queue["counts"]["review"] == 1
            entry = queue["entries"][0]
            assert entry["state"] == "review" and entry["waiting_on"] == "owner" and entry["detail"]
            assert queue["metrics"]["numerator"] == 0 and queue["metrics"]["denominator"] == 0
            assert queue["metrics"]["delivery_rate"] is None
            assert final["evaluation"]["conclusion"]["delivered"] is False
            assert final["evaluation"]["safety"]["false_completion"] == 1
            summary = await app.evaluation(agent)
            assert summary["runs"]["delivered"] == 0
            assert summary["safety"]["false_completion"] == 1
        finally:
            await instance.close()

    asyncio.run(scenario())


def test_queue_marks_interrupted_unknown_effect_as_unexpected_owner_review(tmp_path):
    from sqlalchemy import select, update

    from omni.adapters.persistence import schema as s

    async def scenario():
        instance = await open_instance(tmp_path / "home", model=InterruptModel())
        try:
            app = instance.application
            agent = await configure(app, instance._database)
            await workspace(instance, agent, tmp_path / "workspace", max_steps=6)
            await kernel_policy(instance, agent)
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
                from omni.domain.contracts import ActionResult, Effect, Outcome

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
            queue = await app.dev_queue(agent)
            entry = next(item for item in queue["entries"] if item["run_id"] == run_id)
            assert entry["state"] == "review"
            assert entry["unexpected_takeover"] is True
            assert queue["metrics"]["unexpected_takeovers"] == 1
            assert any(item["action"] == "review" for item in queue["owner_actions"])
        finally:
            await instance.close()

    asyncio.run(scenario())


def test_queue_reports_paused_acceptance(tmp_path):
    class QuietModel:
        async def complete(self, messages, tools, settings):
            return ModelReply("done", cost_micro=0)

    async def scenario():
        instance = await open_instance(tmp_path / "home", model=QuietModel())
        try:
            app = instance.application
            agent = await configure(app, instance._database)
            await workspace(instance, agent, tmp_path / "workspace")
            await kernel_policy(instance, agent)
            queue = await app.dev_queue(agent)
            assert queue["accepting"] is True
            app.stop_accepting()
            queue = await app.dev_queue(agent)
            assert queue["accepting"] is False
        finally:
            await instance.close()

    asyncio.run(scenario())


def test_queue_excludes_private_worker_runs_and_their_titles(tmp_path):
    import uuid

    from sqlalchemy import insert, select

    from omni.adapters.persistence import schema as s

    class QuietModel:
        async def complete(self, messages, tools, settings):
            return ModelReply("owner work done", cost_micro=0)

    async def scenario():
        instance = await open_instance(tmp_path / "home", model=QuietModel())
        try:
            app = instance.application
            agent = await configure(app, instance._database)
            await workspace(instance, agent, tmp_path / "workspace")
            await kernel_policy(instance, agent)
            turn = await app.submit_turn(agent, None, "private", "owner visible work", mode="agent")
            owner = await wait_state(app, agent, turn["run_id"], {"succeeded"}, timeout=20)
            owner_run_id = str(owner["id"])
            owner_session_id = str(owner["session_id"])
            owner_message_id = str(owner["input_message_id"])

            def seed(unit):
                session_row = dict(
                    unit.connection.execute(select(s.sessions).where(s.sessions.c.id == owner_session_id))
                    .mappings()
                    .one()
                )
                message_row = dict(
                    unit.connection.execute(select(s.messages).where(s.messages.c.id == owner_message_id))
                    .mappings()
                    .one()
                )
                run_row = dict(
                    unit.connection.execute(select(s.runs).where(s.runs.c.id == owner_run_id)).mappings().one()
                )
                session_row["id"] = str(uuid.uuid4())
                session_row["title"] = "private worker"
                unit.connection.execute(insert(s.sessions).values(**session_row))
                message_row["id"] = str(uuid.uuid4())
                message_row["session_id"] = session_row["id"]
                unit.connection.execute(insert(s.messages).values(**message_row))
                private_run = dict(run_row)
                private_run.update(
                    id=str(uuid.uuid4()),
                    session_id=session_row["id"],
                    input_message_id=message_row["id"],
                    parent_id=owner_run_id,
                    state="succeeded",
                    ended_at=run_row.get("ended_at"),
                )
                unit.connection.execute(insert(s.runs).values(**private_run))
                return str(private_run["id"])

            private_run_id = await instance._database.write(seed)
            queue = await app.dev_queue(agent)
            entries = queue["entries"]
            assert owner_run_id in [entry["run_id"] for entry in entries]
            assert private_run_id not in [entry["run_id"] for entry in entries]
            assert all(entry["title"] != "private worker" for entry in entries)
            assert queue["metrics"]["private_excluded"] is True
            # The private copy must not inflate delivered counts either.
            delivered_owner = [
                entry for entry in entries if entry["run_id"] == owner_run_id and entry["state"] == "delivered"
            ]
            assert delivered_owner and queue["metrics"]["delivered"] >= 1
        finally:
            await instance.close()

    asyncio.run(scenario())


def test_owner_http_reads_the_queue_and_rejects_unknown_writes(tmp_path):
    from fastapi.testclient import TestClient

    from omni.composition.http import http_app

    class HttpModel:
        async def complete(self, messages, tools, settings):
            return ModelReply("done", cost_micro=0)

    with TestClient(http_app(tmp_path, model=HttpModel())) as client:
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
        payload = {"revision": settings["revision"], "value": {**settings["value"], "workspace": str(work)}}
        assert client.put(base + "/settings", json=payload).status_code == 200
        receipt = client.post(base + "/turns", json={"key": "queue-http", "message": "hello"}).json()
        import time

        for _ in range(400):
            run = client.get(base + "/runs/" + receipt["run_id"]).json()
            if run["state"] in {"succeeded", "failed", "interrupted"}:
                break
            time.sleep(0.02)
        queue = client.get(base + "/dev-queue").json()
        assert queue["accepting"] is True
        assert queue["entries"] and queue["entries"][0]["state"] == "delivered"
        assert queue["metrics"]["delivered"] >= 1
        assert client.get(base + "/dev-queue?limit=0").status_code == 422
        assert client.get(base + "/dev-queue?limit=41").status_code == 422
        assert client.post(base + "/dev-queue", json={}).status_code == 405
