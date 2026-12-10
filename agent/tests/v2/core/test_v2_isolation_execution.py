"""Isolated execution through the real kernel: approval, permit, receipt, cancel, cleanup and fail-closed paths."""

from __future__ import annotations

import asyncio
import sys
import uuid

from fastapi.testclient import TestClient
from omni_test_support.v2.execution import wait_state
from omni_test_support.v2.isolation import FakeIsolationBackend, receipt_result
from omni_test_support.v2.v2_configuration_helpers import model_instance
from sqlalchemy import update

from omni.adapters.persistence import schema as s
from omni.application.capabilities import Capability
from omni.composition.http import http_app
from omni.composition.instance import open_instance
from omni.domain.contracts import (
    ActionResult,
    Invocation,
    ModelReply,
    Outcome,
    ToolSpec,
)
from omni.domain.execution_isolation import OS_ISOLATED, TOOL_ISOLATED_EXECUTE


class ScriptedModel:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.tool_names: list[set[str]] = []

    async def complete(self, messages, tools, settings):
        self.tool_names.append({tool.name for tool in tools})
        return self.replies.pop(0) if self.replies else ModelReply("done", cost_micro=0)


class HostAdapter:
    def __init__(self):
        self.invocations = 0

    async def invoke(self, name, arguments, *, operation_id, context):
        self.invocations += 1
        return ActionResult(Outcome.OK, "trusted host executed")

    async def close(self, timeout_s):
        return True


def isolate_call(arguments=None):
    return ModelReply(
        "",
        (
            Invocation(
                str(uuid.uuid4()),
                TOOL_ISOLATED_EXECUTE,
                arguments if arguments is not None else {"argv": ["python", "-V"], "timeout_s": 20},
            ),
        ),
        cost_micro=0,
    )


async def approve_and_finish(instance, model, agent, run_id):
    await wait_state(instance.application, agent, run_id, {"waiting_approval"})
    approval = (await instance.application.approvals(agent))[0]
    await instance.application.approve(agent, approval["id"], True, approval["policy_revision"])
    run = await wait_state(instance.application, agent, run_id, {"succeeded", "failed", "cancelled", "interrupted"})
    async with asyncio.timeout(10):
        while instance.application.health()["active_runs"]:
            await asyncio.sleep(0.01)
    return run, approval


async def run_once(tmp_path, backend, arguments=None):
    model = ScriptedModel(isolate_call(arguments), ModelReply("finished", cost_micro=0))
    instance = await open_instance(tmp_path / "home", model=model, isolation_backend=backend)
    agent = (await instance.application.query("agents", ""))[0]["id"]
    await model_instance(instance, agent)
    receipt = await instance.application.submit_turn(agent, None, "iso-" + str(uuid.uuid4()), "run the isolated check")
    run, approval = await approve_and_finish(instance, model, agent, receipt["run_id"])
    return instance, agent, receipt["run_id"], run, approval


def test_successful_isolated_run_is_queryable_from_the_run_action_and_audit(tmp_path):
    async def scenario():
        backend = FakeIsolationBackend()
        instance, agent, run_id, run, _approval = await run_once(tmp_path, backend)
        try:
            assert run["state"] == "succeeded", run
            action = (await instance.application.query("actions", agent, run_id=run_id))[0]
            assert action["tool"] == TOOL_ISOLATED_EXECUTE
            assert action["state"] == "ok" and action["effect"] == "applied"
            result = action["result"]
            assert result["data"]["isolation"]["state"] == "succeeded"
            assert result["data"]["isolation"]["receipt"]["exit_code"] == 0
            assert backend.executions and len(backend.executions) == 1
            request = backend.executions[0]
            assert request["target"]["image_id"] == "sha256:" + "a" * 64
            assert request["limits"]["pids"] == 64 and request["limits"]["memory_bytes"] == 512 * 1024 * 1024
            assert request["user"] == "10001:10001" and "workspace_root" in request
            assert request["argv"] == ["python", "-V"]

            detail = await instance.application.get_run(agent, run_id)
            report = detail["isolation"]
            assert report["environment_requirements"] == [OS_ISOLATED]
            assert len(report["permits"]) == 1 and report["permits"][0]["state"] == "dispatched"
            job = report["jobs"][0]
            assert job["state"] == "succeeded" and job["cleanup_state"] == "complete"
            assert job["resource_hold"] is False and job["environment"] == OS_ISOLATED
            assert job["action_id"] == action["id"] and job["permit_id"] == report["permits"][0]["id"]
            assert report["occupancy"]["holds"] == 0
            assert report["probe"]["state"] == "available"
            assert instance.health()["isolation"]["probe_state"] == "available"
            assert instance.health()["isolation"]["verified"] is False

            audit = await instance.database.read(
                lambda u: u.connection.execute(s.audit.select().where(s.audit.c.agent_id == agent)).mappings().all()
            )
            kinds = {row["kind"] for row in audit}
            assert {
                "action.prepared",
                "approval.approved",
                "isolation.permit.authorized",
                "isolation.permit.dispatched",
                "isolation.dispatched",
                "isolation.running",
                "isolation.succeeded",
                "isolation.cleanup_complete",
            } <= kinds
            prepared = next(row for row in audit if row["kind"] == "action.prepared")
            assert prepared["data"]["environment"] == OS_ISOLATED and prepared["data"]["network"] == "none"
        finally:
            assert (await instance.close())["complete"]

    asyncio.run(scenario())


def test_missing_engine_fails_closed_and_keeps_the_os_isolation_requirement(tmp_path):
    async def scenario():
        backend = FakeIsolationBackend(available=False, reason="container_engine_unavailable")
        instance, agent, run_id, _run, _approval = await run_once(tmp_path, backend)
        try:
            action = (await instance.application.query("actions", agent, run_id=run_id))[0]
            assert action["state"] == "error" and action["effect"] == "none"
            assert action["result"]["error_code"] == "isolation_unavailable"
            assert "隔离执行不可用" in action["result"]["text"]
            assert backend.executions == []
            report = (await instance.application.get_run(agent, run_id))["isolation"]
            assert report["environment_requirements"] == [OS_ISOLATED]
            job = report["jobs"][0]
            assert job["state"] == "unavailable" and job["reason_code"] == "container_engine_unavailable"
            assert job["environment"] == OS_ISOLATED and job["resource_hold"] is False
            assert job["cleanup_state"] == "not_required"
            assert report["permits"] == []
            assert instance.health()["isolation"]["probe_state"] == "unavailable"
        finally:
            assert (await instance.close())["complete"]

    asyncio.run(scenario())


def test_cancelling_the_run_cancels_the_container_and_records_reclamation(tmp_path):
    async def scenario():
        block = asyncio.Event()
        backend = FakeIsolationBackend(block=block)
        model = ScriptedModel(isolate_call(), ModelReply("finished", cost_micro=0))
        instance = await open_instance(tmp_path / "home", model=model, isolation_backend=backend)
        try:
            agent = (await instance.application.query("agents", ""))[0]["id"]
            await model_instance(instance, agent)
            receipt = await instance.application.submit_turn(agent, None, "cancel-run", "run and cancel")
            await wait_state(instance.application, agent, receipt["run_id"], {"waiting_approval"})
            approval = (await instance.application.approvals(agent))[0]
            await instance.application.approve(agent, approval["id"], True, approval["policy_revision"])
            async with asyncio.timeout(10):
                await backend.started.wait()
            await instance.application.cancel(agent, receipt["run_id"])
            await wait_state(
                instance.application, agent, receipt["run_id"], {"cancelled", "failed", "interrupted"}, timeout=20
            )
            async with asyncio.timeout(10):
                while not backend.cancel_calls:
                    await asyncio.sleep(0.01)
            report = (await instance.application.get_run(agent, receipt["run_id"]))["isolation"]
            job = report["jobs"][0]
            assert job["state"] == "unknown"
            assert job["cleanup_state"] == "complete" and job["resource_hold"] is False
            assert backend.cancel_calls == [job["id"]]
            action = (await instance.application.query("actions", agent, run_id=receipt["run_id"]))[0]
            assert action["effect"] == "unknown"
        finally:
            assert (await instance.close())["complete"]

    asyncio.run(scenario())


def test_cleanup_incomplete_keeps_the_hold_and_a_later_start_releases_it_after_proof(tmp_path):
    async def scenario():
        backend = FakeIsolationBackend(response=receipt_result(cleanup_complete=False))
        instance, agent, _, run, _ = await run_once(tmp_path, backend)
        try:
            report = (await instance.application.get_run(agent, run["id"]))["isolation"]
            job = report["jobs"][0]
            assert job["cleanup_state"] == "failed" and job["resource_hold"] is True
            assert report["occupancy"]["holds"] == 1
            assert instance.health()["isolation"]["holds"] == 1
        finally:
            assert (await instance.close())["complete"]

        recovered = FakeIsolationBackend(cleanup_complete=True)
        reopened = await open_instance(tmp_path / "home", model=ScriptedModel(), isolation_backend=recovered)
        try:
            assert recovered.cleanup_calls, "startup recovery must retry durable cleanups"
            report = (await reopened.application.get_run(agent, run["id"]))["isolation"]
            job = report["jobs"][0]
            assert job["cleanup_state"] == "complete" and job["resource_hold"] is False
            assert report["occupancy"]["holds"] == 0
        finally:
            assert (await reopened.close())["complete"]

    asyncio.run(scenario())


def test_authorization_generation_change_at_the_dispatch_gate_blocks_the_container(tmp_path):
    async def scenario():
        holder: dict[str, object] = {}

        async def on_gate(before_dispatch):
            def rotate(u):
                epoch = u.settings(str(holder["agent"]))["policy_revision"]
                u.connection.execute(
                    update(s.settings)
                    .where(s.settings.c.agent_id == str(holder["agent"]))
                    .values(permission_epoch=epoch + 1)
                )

            await instance.database.write(rotate)
            await before_dispatch()

        backend = FakeIsolationBackend(on_gate=on_gate)
        model = ScriptedModel(isolate_call(), ModelReply("finished", cost_micro=0))
        instance = await open_instance(tmp_path / "home", model=model, isolation_backend=backend)
        try:
            agent = (await instance.application.query("agents", ""))[0]["id"]
            holder["agent"] = agent
            await model_instance(instance, agent)
            receipt = await instance.application.submit_turn(agent, None, "gate-check", "run isolated check")
            run, _approval = await approve_and_finish(instance, model, agent, receipt["run_id"])
            action = (await instance.application.query("actions", agent, run_id=receipt["run_id"]))[0]
            assert action["state"] == "denied" and action["effect"] == "none"
            assert action["result"]["error_code"] == "isolation_authorization_changed"
            assert backend.executions
            report = (await instance.application.get_run(agent, receipt["run_id"]))["isolation"]
            assert report["jobs"][0]["cleanup_state"] == "complete" and report["jobs"][0]["resource_hold"] is False
            # A changing authorization generation must fail closed, never fall back to the host.
            assert run["state"] in {"succeeded", "failed"}
        finally:
            assert (await instance.close())["complete"]

    asyncio.run(scenario())


def test_a_capability_that_requires_isolation_is_never_dispatched_to_a_trusted_host_adapter(tmp_path):
    async def scenario():
        adapter = HostAdapter()
        guarded = Capability(
            ToolSpec("guarded_write", "Requires OS isolation", {}, writes=False, environment=OS_ISOLATED), adapter
        )
        model = ScriptedModel(
            ModelReply("", (Invocation(str(uuid.uuid4()), "guarded_write", {}),), cost_micro=0),
            ModelReply("finished", cost_micro=0),
        )
        instance = await open_instance(tmp_path / "home", model=model, capabilities=(guarded,))
        try:
            agent = (await instance.application.query("agents", ""))[0]["id"]
            await model_instance(instance, agent)
            receipt = await instance.application.submit_turn(agent, None, "guarded", "try the guarded capability")
            await wait_state(instance.application, agent, receipt["run_id"], {"succeeded", "failed"})
            assert adapter.invocations == 0
            assert (await instance.application.query("actions", agent, run_id=receipt["run_id"])) == []
            assert TOOL_ISOLATED_EXECUTE not in model.tool_names[0]
        finally:
            assert (await instance.close())["complete"]

    asyncio.run(scenario())


def test_capability_report_publishes_the_declared_platforms_and_probe_state_without_accepting_isolation(tmp_path):
    backend = FakeIsolationBackend()
    with TestClient(http_app(tmp_path / "http", isolation_backend=backend)) as client:
        token = (tmp_path / "http/run/owner.token").read_text(encoding="utf-8")
        response = client.get("/api/v1/capabilities", headers={"Authorization": "Bearer " + token})
        assert response.status_code == 200, response.text
        body = response.json()
        area = next(item for item in body["areas"] if item["id"] == "isolation")
        assert area["state"] == "available"
        # The report publishes the host platform (composition passes sys.platform); the
        # declared contract is platform-independent, so do not pin one host OS here.
        assert area["facts"]["backend"] == "container" and area["facts"]["platform"] == sys.platform
        assert area["facts"]["probe_state"] == "not_probed"
        assert "未验收" in area["limits"]
        assert body["v2_accepted"] is False
        assert "declared" not in response.text
