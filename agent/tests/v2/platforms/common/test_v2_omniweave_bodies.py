"""OmniWeave body runtime: mount exclusivity, epoch-gated dispatch, lease contention and quiescence."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from contextlib import asynccontextmanager

import pytest
from fastapi.testclient import TestClient
from omni_test_support.v2.android import SERIAL, fake_server, request_for
from omni_test_support.v2.desktop import begin, listed, verification
from omni_test_support.v2.desktop_actions import (
    ActionsBackend,
    approve,
    open_instance,
    prepared,
    queued,
    wait_state,
)
from omni_test_support.v2.mcp_flow import wait_run
from omni_test_support.v2.v2_terminal_helpers import FixtureTerminalBackend, configure_workspace, open_request
from sqlalchemy import select

from omni.adapters.persistence import schema as s
from omni.adapters.persistence.sqlite_access import sqlite_connection
from omni.application.body_runtime import BROWSER_BODY_ID, DESKTOP_BODY_ID, TERMINAL_BODY_ID
from omni.composition.capabilities import BROWSER_TOOLS
from omni.composition.http import http_app
from omni.domain.contracts import (
    ActionResult,
    BusinessError,
    Effect,
    Invocation,
    ModelReply,
    Outcome,
)
from omni.domain.omniweave import checked_plan


async def _second_session(instance, agent):
    def setup(u):
        row = u._record(s.sessions, {"title": "Second body writer", "revision": 1, "next_seq": 0}, agent)
        return row["id"]

    return await instance._database.write(setup)


async def _observe(instance, agent):
    owner = await begin(instance.desktop, agent)
    snapshot = await listed(instance.desktop, agent, owner)
    observed = await instance.desktop.observe(agent, verification(owner, snapshot))
    return owner, snapshot, observed


def _request(owner, snapshot, observed, session, text):
    return {
        **verification(owner, snapshot),
        "observation_id": observed["observation_id"],
        "node_id": observed["nodes"][0]["node_id"],
        "session_id": session,
        "request_id": str(uuid.uuid4()),
        "kind": "set_text",
        "text": text,
    }


async def _action_of(instance, run_id):
    rows = await instance._database.read(
        lambda u: (
            u.connection.execute(select(s.actions.c.state, s.actions.c.result).where(s.actions.c.run_id == run_id))
            .mappings()
            .all()
        )
    )
    assert len(rows) == 1
    return rows[0]["state"], rows[0]["result"]


def test_body_registration_is_idempotent_and_rejects_a_second_writable_mount(tmp_path):
    """One writable physical resource belongs to one control Agent per instance (T07)."""

    async def scenario():
        async with prepared(tmp_path) as (instance, _backend, agent, _request):
            body = instance.body
            first = await body.capabilities(agent)
            assert first["body_id"] == "desktop/semantic" and first["kind"] == "desktop"
            assert first["writable"] is True and first["physical_scope"] == "desktop/semantic"
            assert first["body_epoch"] == 1 and first["online_state"] is None
            again = await body.capabilities(agent)
            assert again["duplicate"] is True and again["body_epoch"] == 1

            def new_agent(u):
                return u.create_agent("Second control agent")["id"]

            second = await instance._database.write(new_agent)
            with pytest.raises(BusinessError, match="already mounted by another control Agent"):
                await body.capabilities(second)
            # The first agent keeps the sole writable registration of the scope.
            held = await instance._database.read(
                lambda u: u.connection.execute(
                    select(s.owa_body_endpoints.c.agent_id).where(s.owa_body_endpoints.c.writable == 1)
                ).fetchall()
            )
            assert len(held) == 1 and str(held[0][0]) == agent

    asyncio.run(scenario())


def test_body_execute_gates_dispatch_on_the_body_epoch(tmp_path):
    """A revoke between approval and dispatch closes the gate; the late command never dispatches (T12)."""

    async def scenario():
        async with prepared(tmp_path) as (instance, backend, agent, request):
            body = instance.body
            receipt = await body.execute(agent, request)
            assert receipt["body_id"] == "desktop/semantic" and receipt["body_epoch"] == 1
            _, approval = await queued(instance, agent, request)
            await approve(instance, agent, approval)
            run = await wait_state(instance.application, agent, receipt["run_id"], {"succeeded", "failed"})
            assert run["state"] == "succeeded", run
            assert len(backend.action_calls) == 1

            # A fresh command is captured at epoch 1; the revoke advances the body
            # before its dispatch, so the approval can no longer open the gate.
            stale_request = _request(*await _observe(instance, agent), request["session_id"], "stale")
            stale = await body.execute(agent, stale_request)
            assert stale["body_epoch"] == 1
            _, stale_approval = await queued(instance, agent, stale_request)
            revoked = await body.revoke(agent)
            assert revoked["body_epoch"] == 2
            await approve(instance, agent, stale_approval)
            await wait_state(instance.application, agent, stale["run_id"], {"succeeded", "failed"})
            state, result = await _action_of(instance, stale["run_id"])
            assert state == "denied", (state, result)
            assert result["error_code"] == "owa_body_epoch_stale", result
            assert len(backend.action_calls) == 1, "a stale-epoch command must never reach the native body"

    asyncio.run(scenario())


def test_body_health_records_time_limited_observations(tmp_path):
    """Online state is a time-stamped observation, refreshed on every probe (spec §13/§14)."""

    async def scenario():
        async with prepared(tmp_path) as (instance, backend, agent, request):
            body = instance.body
            first = await body.health(agent)
            assert first["body"]["online_state"] == "online" and first["body"]["online_observed_at"]
            second = await body.health(agent)
            assert second["body"]["online_observed_at"] >= first["body"]["online_observed_at"]
            assert body.quiescent() is True
            health_request = _request(*await _observe(instance, agent), request["session_id"], "h")
            receipt = await body.execute(agent, health_request)
            _, approval = await queued(instance, agent, health_request)
            backend.after_gate.clear()
            await approve(instance, agent, approval)
            while not backend.action_entered.is_set():
                await asyncio.sleep(0.025)
            assert body.quiescent() is False
            backend.after_gate.set()
            await wait_state(instance.application, agent, receipt["run_id"], {"succeeded", "failed"})
            assert body.quiescent() is True

    asyncio.run(scenario())


def test_two_writers_contend_on_one_body_lease(tmp_path):
    """The held body lease keeps later writers out with a reason; release frees the resource (T07)."""

    async def scenario():
        async with prepared(tmp_path) as (instance, backend, agent, request):
            body = instance.body
            session_b = await _second_session(instance, agent)
            # Both writers propose against the same live observation: the view
            # keeps a single current observation, and the body lease decides
            # which proposal may actually attempt its write.
            owner, snapshot, observed = await _observe(instance, agent)
            first_request = _request(owner, snapshot, observed, request["session_id"], "first writer")
            second_request = _request(owner, snapshot, observed, session_b, "second writer")
            first = await body.execute(agent, first_request)
            second = await body.execute(agent, second_request)
            _, first_approval = await queued(instance, agent, first_request)
            backend.after_gate.clear()
            await approve(instance, agent, first_approval)
            while not backend.action_entered.is_set():
                await asyncio.sleep(0.025)

            # The second writer is approved while the body lease is held: its
            # dispatch is denied with a reason and nothing reaches the body.
            _, second_approval = await queued(instance, agent, second_request)
            await approve(instance, agent, second_approval)
            await wait_state(instance.application, agent, second["run_id"], {"succeeded", "failed"})
            state, result = await _action_of(instance, second["run_id"])
            assert state == "denied", (state, result)
            assert result["error_code"] == "desktop_cleanup_pending", result
            assert len(backend.action_calls) == 1

            # Releasing the first writer frees the body for the next dispatch.
            backend.after_gate.set()
            await wait_state(instance.application, agent, first["run_id"], {"succeeded", "failed"})
            assert len(backend.action_calls) == 1 and backend.action_calls[0]["text"] == "first writer"
            health = await body.health(agent)
            assert health["actions"]["leases"] == 0
            assert await instance.body.cancel(agent) == {"cancelled": True, "quiescent": True}

    asyncio.run(scenario())


def test_terminal_body_registration_and_capabilities(tmp_path):
    """The managed terminal surface registers as a second writable body; scopes stay exclusive."""

    async def scenario():
        async with prepared(tmp_path) as (instance, _backend, agent, _request):
            body = instance.body
            terminal = await body.capabilities(agent, TERMINAL_BODY_ID)
            assert terminal["body_id"] == "terminal/managed" and terminal["kind"] == "terminal"
            assert terminal["writable"] is True and terminal["body_epoch"] == 1
            await body.capabilities(agent, DESKTOP_BODY_ID)
            desktop = await body.capabilities(agent, DESKTOP_BODY_ID)
            assert desktop["duplicate"] is True and desktop["body_epoch"] == 1

            def new_agent(u):
                return u.create_agent("Third control agent")["id"]

            second = await instance._database.write(new_agent)
            with pytest.raises(BusinessError, match="already mounted by another control Agent"):
                await body.capabilities(second, TERMINAL_BODY_ID)

    asyncio.run(scenario())


def test_terminal_body_execute_and_cancel(tmp_path):
    """Terminal execute opens through the review pipeline; cancel reclaims via the recorded close path."""

    async def scenario():
        terminal_backend = FixtureTerminalBackend()
        home = tmp_path / "home"
        instance = await open_instance(
            home,
            capabilities=(),
            desktop_backend=ActionsBackend(),
            terminal_backend=terminal_backend,
        )
        agent = (await instance.application.query("agents", ""))[0]["id"]
        try:

            def setup(u):
                u._record(s.sessions, {"title": "Terminal body fixture", "revision": 1, "next_seq": 0}, agent)
                configure_workspace(u, agent, tmp_path / "workspace")

            await instance._database.write(setup)
            body = instance.body
            assert body.quiescent() is True
            receipt = await body.open_terminal(agent, open_request())
            assert receipt["body_id"] == "terminal/managed" and receipt["body_epoch"] == 1
            identity = str(receipt["id"])
            [session] = await instance._database.read(
                lambda u: (
                    u.connection.execute(
                        select(s.terminal_sessions.c.state).where(s.terminal_sessions.c.id == identity)
                    )
                    .mappings()
                    .all()
                )
            )
            assert session["state"] == "running", session
            records = await body.terminal_records(agent)
            assert records["items"], records
            cancelled = await body.cancel_terminal(agent, identity)
            assert cancelled["cancelled"] is True and cancelled["quiescent"] is True
            [closed] = await instance._database.read(
                lambda u: (
                    u.connection.execute(
                        select(s.terminal_sessions.c.state).where(s.terminal_sessions.c.id == identity)
                    )
                    .mappings()
                    .all()
                )
            )
            assert closed["state"] == "exited", closed
            assert body.quiescent() is True
        finally:
            assert (await instance.close())["complete"]

    asyncio.run(scenario())


class FixtureBrowserWorker:
    """Offline managed browser worker: approved dispatches park behind one gate."""

    def __init__(self):
        self.calls: list[tuple[str, dict[str, object]]] = []
        self.entered, self.after_gate = asyncio.Event(), asyncio.Event()
        self.after_gate.set()
        self.closed = False

    async def invoke(self, name, arguments, *, operation_id, context):
        self.entered.set()
        self.calls.append((name, dict(arguments)))
        await self.after_gate.wait()
        return ActionResult(Outcome.OK, "Managed browser command applied", Effect.APPLIED)

    def health(self):
        return {"running": True, "cleanup_pending": False, "closed": self.closed}

    def review_quiescent(self):
        return self.after_gate.is_set() and not self.closed

    async def reclaim(self, timeout_s):
        return self.review_quiescent()

    async def close(self, timeout_s=5):
        self.closed = True
        return True


@asynccontextmanager
async def prepared_browser(tmp_path):
    backend = ActionsBackend()
    worker = FixtureBrowserWorker()
    instance = await open_instance(tmp_path / "home", capabilities=(), desktop_backend=backend, browser_worker=worker)
    agent = (await instance.application.query("agents", ""))[0]["id"]
    try:

        def setup(u):
            session = u._record(s.sessions, {"title": "Browser body fixture", "revision": 1, "next_seq": 0}, agent)
            # Native owner commands must work even with no authorized model.
            model = u.configuration_get(agent, u.settings(agent)["value"]["model_profile_id"])
            u.configuration_put(agent, model["id"], model["name"], False, model["value"], model["revision"])
            return session["id"]

        session = await instance._database.write(setup)
        yield instance, backend, worker, agent, session
    finally:
        worker.after_gate.set()
        assert (await instance.close())["complete"]


def _browser_request(session, arguments=None):
    return {
        "consent": True,
        "session_id": session,
        "request_id": str(uuid.uuid4()),
        "tool": "browser_navigate",
        "arguments": arguments if arguments is not None else {"url": "https://example.test/"},
    }


async def _browser_queued(instance, agent, request):
    receipt = await instance.body.execute_browser(agent, request)
    instance.application.notify()
    run = await wait_state(instance.application, agent, receipt["run_id"], {"waiting_approval", "failed"})
    assert run["state"] == "waiting_approval", run
    approval = next(a for a in await instance.application.approvals(agent) if a["run_id"] == receipt["run_id"])
    return receipt, approval


def test_browser_body_registration_and_capabilities(tmp_path):
    """The managed browser registers as a third writable body; all three scopes stay exclusive."""

    async def scenario():
        async with prepared(tmp_path) as (instance, _backend, agent, _request):
            body = instance.body
            browser = await body.capabilities(agent, BROWSER_BODY_ID)
            assert browser["body_id"] == "browser/managed" and browser["kind"] == "browser"
            assert browser["writable"] is True and browser["physical_scope"] == "browser/managed"
            assert browser["body_epoch"] == 1 and browser["online_state"] is None
            again = await body.capabilities(agent, BROWSER_BODY_ID)
            assert again["duplicate"] is True and again["body_epoch"] == 1
            await body.capabilities(agent, DESKTOP_BODY_ID)
            await body.capabilities(agent, TERMINAL_BODY_ID)

            def new_agent(u):
                return u.create_agent("Fourth control agent")["id"]

            second = await instance._database.write(new_agent)
            for body_id in (BROWSER_BODY_ID, DESKTOP_BODY_ID, TERMINAL_BODY_ID):
                with pytest.raises(BusinessError, match="already mounted by another control Agent"):
                    await body.capabilities(second, body_id)
            held = await instance._database.read(
                lambda u: u.connection.execute(
                    select(s.owa_body_endpoints.c.physical_scope).where(s.owa_body_endpoints.c.writable == 1)
                ).fetchall()
            )
            assert sorted(str(row[0]) for row in held) == [
                "browser/managed",
                "desktop/semantic",
                "terminal/managed",
            ]

    asyncio.run(scenario())


def test_browser_body_execute_and_cancel(tmp_path):
    """Browser execute dispatches the approved command through the worker; cancel reclaims it."""

    async def scenario():
        async with prepared_browser(tmp_path) as (instance, _backend, worker, agent, session):
            body = instance.body
            assert body.quiescent() is True
            request = _browser_request(session)
            receipt = await body.execute_browser(agent, request)
            assert receipt["body_id"] == "browser/managed" and receipt["body_epoch"] == 1
            _, approval = await _browser_queued(instance, agent, request)
            worker.after_gate.clear()
            await approve(instance, agent, approval)
            while not worker.entered.is_set():
                await asyncio.sleep(0.025)
            assert body.quiescent() is False
            worker.after_gate.set()
            run = await wait_state(instance.application, agent, receipt["run_id"], {"succeeded", "failed"})
            assert run["state"] == "succeeded", run
            assert worker.calls == [("browser_navigate", {"url": "https://example.test/"})], worker.calls
            health = await body.health(agent, BROWSER_BODY_ID)
            assert health["body"]["online_state"] == "online" and health["actions"]["pending"] == 0
            assert body.quiescent() is True
            cancelled = await body.cancel_browser(agent)
            assert cancelled == {"cancelled": True, "quiescent": True}

    asyncio.run(scenario())


def test_two_writers_contend_on_one_browser_body_lease(tmp_path):
    """The held browser lease keeps later writers out with a reason; release frees the worker (T07)."""

    async def scenario():
        async with prepared_browser(tmp_path) as (instance, _backend, worker, agent, session):
            body = instance.body
            first_request = _browser_request(session, {"url": "https://example.test/first"})
            second_request = _browser_request(session, {"url": "https://example.test/second"})
            first = await body.execute_browser(agent, first_request)
            second = await body.execute_browser(agent, second_request)
            _, first_approval = await _browser_queued(instance, agent, first_request)
            worker.after_gate.clear()
            await approve(instance, agent, first_approval)
            while not worker.entered.is_set():
                await asyncio.sleep(0.025)

            # The second writer is approved while the body lease is held: its
            # dispatch is denied with a reason and nothing reaches the worker.
            _, second_approval = await _browser_queued(instance, agent, second_request)
            await approve(instance, agent, second_approval)
            await wait_state(instance.application, agent, second["run_id"], {"succeeded", "failed"})
            state, result = await _action_of(instance, second["run_id"])
            assert state == "denied", (state, result)
            assert result["error_code"] == "browser_cleanup_pending", result
            assert len(worker.calls) == 1

            # Releasing the first writer frees the browser for the next dispatch.
            worker.after_gate.set()
            await wait_state(instance.application, agent, first["run_id"], {"succeeded", "failed"})
            assert worker.calls == [("browser_navigate", {"url": "https://example.test/first"})], worker.calls
            health = await body.health(agent, BROWSER_BODY_ID)
            assert health["actions"]["leases"] == 0
            assert await body.cancel_browser(agent) == {"cancelled": True, "quiescent": True}

    asyncio.run(scenario())


def _owner_base(client, home):
    client.headers["Authorization"] = "Bearer " + (home / "run/owner.token").read_text(encoding="utf-8")
    agent = client.get("/api/v1/agents").json()["items"][0]["id"]
    base = f"/api/v1/agents/{agent}"
    settings = client.get(base + "/settings").json()
    url = base + "/configurations/" + settings["value"]["model_profile_id"]
    profile = client.get(url).json()
    response = client.put(
        url,
        json={
            "name": profile["name"],
            "enabled": True,
            "revision": profile["revision"],
            "value": {**profile["value"], "model": "fixture"},
        },
    )
    assert response.status_code == 200, response.text
    return base


def _body_rows(home, query, args=()):
    with sqlite_connection(home / "data/omni.db") as connection:
        return connection.execute(query, args).fetchall()


def test_body_tools_require_a_write_capable_profile():
    """Body dispatch is a write: read-only Worker Profiles cannot declare the body tools."""

    good = {"tasks": [{"key": "writer", "goal": "g", "profile": "coding", "tools": ["owa_body_execute"]}]}
    assert checked_plan(good, 1)
    bad = {"tasks": [{"key": "watcher", "goal": "g", "profile": "research", "tools": ["owa_body_execute"]}]}
    with pytest.raises(BusinessError, match="does not allow these tools"):
        checked_plan(bad, 1)


@pytest.mark.parametrize("scenario", ["approved", "denied", "cancelled", "unknown"])
def test_worker_body_dispatch_waits_for_the_native_receipt(tmp_path, scenario):
    """Worker→Body vertical chain (spec §13): the accepted desktop dispatch parks the
    Worker at a safe boundary (waiting_external), and the ticket only completes when the
    native outcome is settled from the desktop action ledger — approved, denied, cancelled
    or result-unknown alike."""

    class Model:
        def __init__(self):
            self.verification = None
            self.session = None
            self.execute_request = None
            self.job_receipts: list[dict] = []

        async def complete(self, messages, tools, settings):
            current = str(next((row["content"] for row in reversed(messages) if row["role"] == "user"), ""))
            if current.startswith("OmniWeave Worker."):
                if messages[-1]["role"] == "tool":
                    content = str(messages[-1]["content"])
                    if content.startswith("{") and "observation_id" in content:
                        pointers = json.loads(content)
                        request = {
                            **self.verification,
                            "observation_id": pointers["observation_id"],
                            "node_id": pointers["node_ids"][0],
                            "session_id": self.session,
                            "request_id": str(uuid.uuid4()),
                            "kind": "set_text",
                            "text": "worker body write",
                        }
                        self.execute_request = request
                        return ModelReply("dispatch", (Invocation("write", "owa_body_execute", request),), cost_micro=0)
                    return ModelReply("body dispatch accepted; waiting at the safe boundary", cost_micro=0)
                payload = json.loads(current.split("\n", 1)[1])
                for event in payload.get("events", []):
                    if event.get("type") == "job.receipt":
                        self.job_receipts.append(event)
                if payload.get("events"):
                    return ModelReply("native receipt recorded", cost_micro=0)
                return ModelReply("observe", (Invocation("obs", "owa_body_observe", self.verification),), cost_micro=0)
            if any(row["role"] == "tool" for row in messages):
                return ModelReply("Plan queued", cost_micro=0)
            tasks = [
                {
                    "key": "writer",
                    "goal": "write through the body",
                    "profile": "coding",
                    "tools": ["owa_body_observe", "owa_body_execute"],
                }
            ]
            return ModelReply("Plan", (Invocation("plan", "owa_plan", {"tasks": tasks}),), cost_micro=0)

    backend = ActionsBackend()
    if scenario == "unknown":
        backend.outcome = {"status": "ok", "effect": "unknown", "error_code": "", "verification": "indeterminate"}
    model = Model()
    with TestClient(http_app(tmp_path, model=model, omniweave_mode="dispatch", desktop_backend=backend)) as client:
        base = _owner_base(client, tmp_path)
        desktop = client.app.state.runtime.feature_services.get("desktop").observations
        view = client.portal.call(begin, desktop, base.split("/")[-1])
        snapshot = client.portal.call(listed, desktop, base.split("/")[-1], view)
        model.verification = verification(view, snapshot)
        selection = client.put(base + "/omniweave/main-session", json={"session_id": None})
        assert selection.status_code == 200, selection.text
        selected = selection.json()["session_id"]
        model.session = selected

        receipt = client.post(
            base + "/turns", json={"key": "chain", "message": "Write through the body", "session_id": selected}
        )
        assert receipt.status_code == 202, receipt.text
        worker_rows: list = []
        for _ in range(400):
            worker_rows = _body_rows(
                tmp_path,
                "SELECT a.run_id FROM owa_task_attempts a JOIN owa_tasks t ON t.id=a.task_id WHERE t.task_key='writer'",
            )
            if worker_rows:
                break
            time.sleep(0.025)
        [(worker_run,)] = worker_rows

        def pending():
            return client.get(base + "/approvals").json()["items"]

        engine_approval = None
        for _ in range(400):
            engine_approval = next((item for item in pending() if item["run_id"] == worker_run), None)
            if engine_approval is not None:
                break
            time.sleep(0.025)
        assert engine_approval is not None, "the engine never gated the body write"
        allowed = client.post(
            base + f"/approvals/{engine_approval['id']}",
            json={"allowed": True, "policy_revision": engine_approval["policy_revision"]},
        )
        assert allowed.status_code == 200, allowed.text

        desktop_approval = None
        for _ in range(400):
            desktop_approval = next((item for item in pending() if item["run_id"] != worker_run), None)
            if desktop_approval is not None:
                break
            time.sleep(0.025)
        assert desktop_approval is not None, "the desktop pipeline never requested its owner approval"
        desktop_run = desktop_approval["run_id"]

        # The accepted dispatch parks the task: the body slot is live and the ticket
        # projection waits instead of completing on the submission receipt alone.
        [(job_id, job_state)] = _body_rows(
            tmp_path, "SELECT id, state FROM owa_jobs WHERE tool='owa_body_execute' AND run_id IS NULL"
        )
        assert job_state == "running"
        task_state = ""
        for _ in range(400):
            response = client.get(
                base + f"/omniweave/sessions/{selected}/tickets", params={"run_id": receipt.json()["run_id"]}
            )
            assert response.status_code == 200, response.text
            states = {task["key"]: task["state"] for task in response.json()["tasks"]}
            task_state = states.get("writer", "")
            if task_state == "waiting_external":
                break
            time.sleep(0.025)
        assert task_state == "waiting_external", task_state

        if scenario == "cancelled":
            cancelled = client.post(base + f"/runs/{desktop_run}/cancel")
            assert cancelled.status_code == 200, cancelled.text
        else:
            allowed = client.post(
                base + f"/approvals/{desktop_approval['id']}",
                json={"allowed": scenario != "denied", "policy_revision": desktop_approval["policy_revision"]},
            )
            assert allowed.status_code == 200, allowed.text

        expected_job = {
            "approved": "succeeded",
            "denied": "cancelled",
            "cancelled": "cancelled",
            "unknown": "interrupted",
        }[scenario]
        job_state = ""
        for _ in range(400):
            [(job_state,)] = _body_rows(
                tmp_path, "SELECT state FROM owa_jobs WHERE tool='owa_body_execute' AND run_id IS NULL"
            )
            if job_state == expected_job:
                break
            time.sleep(0.025)
        assert job_state == expected_job, job_state

        if scenario == "approved":
            assert wait_run(client, base, desktop_run)["state"] == "succeeded"
            assert len(backend.action_calls) == 1, backend.action_calls
            assert "worker body write" in json.dumps(backend.action_calls), backend.action_calls
            [(epoch,)] = _body_rows(
                tmp_path,
                "SELECT json_extract(arguments,'$.body_epoch') FROM actions WHERE run_id=?",
                (desktop_run,),
            )
            assert epoch == 1

        # The mailbox delivers the actual native outcome; the second Worker turn records it.
        # An unresolved outcome never auto-continues: the slot parks as interrupted and the
        # owner review entry carries it (jobs contract for unknown effects).
        if scenario == "unknown":
            for _ in range(120):
                assert model.job_receipts == [], model.job_receipts
                time.sleep(0.025)
            detail = client.get(base + f"/omniweave/jobs/{job_id}")
            assert detail.status_code == 200, detail.text
            body = detail.json()
            assert body["state"] == "interrupted" and body["phase"] == "needs_review", body
            assert body["review"] and body["review"]["tool"] == "desktop_semantic", body
            [(attempts,)] = _body_rows(
                tmp_path,
                "SELECT count(*) FROM owa_task_attempts a JOIN owa_tasks t ON t.id=a.task_id WHERE t.task_key='writer'",
            )
            assert attempts == 1
        else:
            for _ in range(400):
                if model.job_receipts and model.job_receipts[0].get("state") == expected_job:
                    break
                time.sleep(0.025)
            assert model.job_receipts and model.job_receipts[0].get("state") == expected_job, model.job_receipts
            [(attempts,)] = _body_rows(
                tmp_path,
                "SELECT count(*) FROM owa_task_attempts a JOIN owa_tasks t ON t.id=a.task_id WHERE t.task_key='writer'",
            )
            assert attempts == 2
        view = None
        for _ in range(400):
            response = client.get(
                base + f"/omniweave/sessions/{selected}/tickets", params={"run_id": receipt.json()["run_id"]}
            )
            assert response.status_code == 200, response.text
            view = response.json()
            if {task["key"]: task["state"] for task in view["tasks"]} == {"writer": "succeeded"}:
                break
            time.sleep(0.025)
        assert {task["key"]: task["state"] for task in view["tasks"]} == {"writer": "succeeded"}


def test_worker_plan_dispatches_one_managed_browser_command(tmp_path):
    """Worker→Browser vertical chain (spec §13): a planned Worker submits one managed
    browser command; the accepted dispatch parks the task at waiting_external and the
    mailbox delivers the settled native receipt (fixture worker)."""

    class Model:
        def __init__(self):
            self.session = None
            self.job_receipts: list[dict] = []

        async def complete(self, messages, tools, settings):
            current = str(next((row["content"] for row in reversed(messages) if row["role"] == "user"), ""))
            if current.startswith("OmniWeave Worker."):
                if messages[-1]["role"] == "tool":
                    return ModelReply("browser dispatch accepted; waiting at the safe boundary", cost_micro=0)
                payload = json.loads(current.split("\n", 1)[1])
                for event in payload.get("events", []):
                    if event.get("type") == "job.receipt":
                        self.job_receipts.append(event)
                if payload.get("events"):
                    return ModelReply("native receipt recorded", cost_micro=0)
                request = {
                    "consent": True,
                    "session_id": self.session,
                    "request_id": str(uuid.uuid4()),
                    "tool": "browser_navigate",
                    "arguments": {"url": "https://example.test/worker"},
                }
                return ModelReply("navigate", (Invocation("nav", "owa_browser_execute", request),), cost_micro=0)
            if any(row["role"] == "tool" for row in messages):
                return ModelReply("Plan queued", cost_micro=0)
            tasks = [
                {
                    "key": "browsing",
                    "goal": "open the worker page",
                    "profile": "coding",
                    "tools": ["owa_browser_execute"],
                }
            ]
            return ModelReply("Plan", (Invocation("plan", "owa_plan", {"tasks": tasks}),), cost_micro=0)

    class BrowserStub(FixtureBrowserWorker):
        """The fixture face of the managed browser worker manifest."""

        kind = "browser"
        tool_writes = dict(BROWSER_TOOLS)

    browser_worker = BrowserStub()
    model = Model()
    with TestClient(
        http_app(tmp_path, model=model, omniweave_mode="dispatch", browser_worker=browser_worker)
    ) as client:
        base = _owner_base(client, tmp_path)
        selection = client.put(base + "/omniweave/main-session", json={"session_id": None})
        assert selection.status_code == 200, selection.text
        selected = selection.json()["session_id"]
        model.session = selected

        receipt = client.post(
            base + "/turns", json={"key": "browser", "message": "Open the page", "session_id": selected}
        )
        assert receipt.status_code == 202, receipt.text
        worker_rows: list = []
        for _ in range(400):
            worker_rows = _body_rows(
                tmp_path,
                "SELECT a.run_id FROM owa_task_attempts a JOIN owa_tasks t ON t.id=a.task_id "
                "WHERE t.task_key='browsing'",
            )
            if worker_rows:
                break
            time.sleep(0.025)
        [(worker_run,)] = worker_rows

        def pending():
            return client.get(base + "/approvals").json()["items"]

        engine_approval = None
        for _ in range(400):
            engine_approval = next((item for item in pending() if item["run_id"] == worker_run), None)
            if engine_approval is not None:
                break
            time.sleep(0.025)
        assert engine_approval is not None, "the engine never gated the browser command"
        allowed = client.post(
            base + f"/approvals/{engine_approval['id']}",
            json={"allowed": True, "policy_revision": engine_approval["policy_revision"]},
        )
        assert allowed.status_code == 200, allowed.text

        browser_approval = None
        for _ in range(400):
            browser_approval = next((item for item in pending() if item["run_id"] != worker_run), None)
            if browser_approval is not None:
                break
            time.sleep(0.025)
        assert browser_approval is not None, "the browser pipeline never requested its owner approval"
        [(job_id, job_state)] = _body_rows(
            tmp_path, "SELECT id, state FROM owa_jobs WHERE tool='owa_browser_execute' AND run_id IS NULL"
        )
        assert job_state == "running"
        task_state = ""
        for _ in range(400):
            response = client.get(
                base + f"/omniweave/sessions/{selected}/tickets", params={"run_id": receipt.json()["run_id"]}
            )
            assert response.status_code == 200, response.text
            task_state = {task["key"]: task["state"] for task in response.json()["tasks"]}.get("browsing", "")
            if task_state == "waiting_external":
                break
            time.sleep(0.025)
        assert task_state == "waiting_external", task_state

        allowed = client.post(
            base + f"/approvals/{browser_approval['id']}",
            json={"allowed": True, "policy_revision": browser_approval["policy_revision"]},
        )
        assert allowed.status_code == 200, allowed.text

        [(job_state,)] = _body_rows(tmp_path, "SELECT state FROM owa_jobs WHERE id=?", (job_id,))
        for _ in range(400):
            [(job_state,)] = _body_rows(tmp_path, "SELECT state FROM owa_jobs WHERE id=?", (job_id,))
            if job_state == "succeeded":
                break
            time.sleep(0.025)
        assert job_state == "succeeded", job_state
        assert browser_worker.calls and browser_worker.calls[0][0] == "browser_navigate", browser_worker.calls
        for _ in range(400):
            if model.job_receipts and model.job_receipts[0].get("state") == "succeeded":
                break
            time.sleep(0.025)
        assert model.job_receipts and model.job_receipts[0].get("state") == "succeeded", model.job_receipts
        [(attempts,)] = _body_rows(
            tmp_path,
            "SELECT count(*) FROM owa_task_attempts a JOIN owa_tasks t ON t.id=a.task_id WHERE t.task_key='browsing'",
        )
        assert attempts == 2
        view = None
        for _ in range(400):
            response = client.get(
                base + f"/omniweave/sessions/{selected}/tickets", params={"run_id": receipt.json()["run_id"]}
            )
            assert response.status_code == 200, response.text
            view = response.json()
            if {task["key"]: task["state"] for task in view["tasks"]} == {"browsing": "succeeded"}:
                break
            time.sleep(0.025)
        assert {task["key"]: task["state"] for task in view["tasks"]} == {"browsing": "succeeded"}


def test_worker_plan_opens_one_managed_terminal_session(tmp_path):
    """Worker→Terminal vertical chain (spec §13): a planned Worker opens one managed
    terminal session through the review pipeline; the terminal_sessions record is the
    executed receipt, so the tool result judges from the actual ledger state."""

    class Model:
        def __init__(self):
            self.session_receipt = None
            self.raw_tool_text = None

        async def complete(self, messages, tools, settings):
            current = str(next((row["content"] for row in reversed(messages) if row["role"] == "user"), ""))
            if current.startswith("OmniWeave Worker."):
                if messages[-1]["role"] == "tool":
                    content = str(messages[-1]["content"])
                    if content.startswith("Terminal session recorded:"):
                        self.session_receipt = json.loads(content.removeprefix("Terminal session recorded:"))
                    return ModelReply("terminal session receipt recorded", cost_micro=0)
                request = {
                    "operation_id": str(uuid.uuid4()),
                    "shell": "bash",
                    "cols": 100,
                    "rows": 30,
                    "trust": True,
                }
                return ModelReply("open", (Invocation("term", "owa_terminal_open", request),), cost_micro=0)
            if any(row["role"] == "tool" for row in messages):
                return ModelReply("Plan queued", cost_micro=0)
            tasks = [
                {
                    "key": "shelling",
                    "goal": "open the managed terminal",
                    "profile": "coding",
                    "tools": ["owa_terminal_open"],
                }
            ]
            return ModelReply("Plan", (Invocation("plan", "owa_plan", {"tasks": tasks}),), cost_micro=0)

    terminal_backend = FixtureTerminalBackend()
    model = Model()
    with TestClient(
        http_app(tmp_path, model=model, omniweave_mode="dispatch", terminal_backend=terminal_backend)
    ) as client:
        base = _owner_base(client, tmp_path)
        import tempfile as _tempfile
        from pathlib import Path as _Path

        workspace = _Path(_tempfile.mkdtemp(prefix="owa-terminal-ws-"))
        settings = client.get(base + "/settings").json()
        application = client.app.state.runtime.application
        client.portal.call(
            application.save_settings,
            base.split("/")[-1],
            {**settings["value"], "workspace": str(workspace)},
            settings["revision"],
        )
        selection = client.put(base + "/omniweave/main-session", json={"session_id": None})
        assert selection.status_code == 200, selection.text
        selected = selection.json()["session_id"]

        receipt = client.post(
            base + "/turns", json={"key": "terminal", "message": "Open a terminal", "session_id": selected}
        )
        assert receipt.status_code == 202, receipt.text
        worker_rows: list = []
        for _ in range(400):
            worker_rows = _body_rows(
                tmp_path,
                "SELECT a.run_id FROM owa_task_attempts a JOIN owa_tasks t ON t.id=a.task_id "
                "WHERE t.task_key='shelling'",
            )
            if worker_rows:
                break
            time.sleep(0.025)
        [(worker_run,)] = worker_rows

        engine_approval = None
        for _ in range(400):
            engine_approval = next(
                (item for item in client.get(base + "/approvals").json()["items"] if item["run_id"] == worker_run),
                None,
            )
            if engine_approval is not None:
                break
            time.sleep(0.025)
        assert engine_approval is not None, "the engine never gated the terminal open"
        allowed = client.post(
            base + f"/approvals/{engine_approval['id']}",
            json={"allowed": True, "policy_revision": engine_approval["policy_revision"]},
        )
        assert allowed.status_code == 200, allowed.text

        view = None
        for _ in range(400):
            response = client.get(
                base + f"/omniweave/sessions/{selected}/tickets", params={"run_id": receipt.json()["run_id"]}
            )
            assert response.status_code == 200, response.text
            view = response.json()
            if {task["key"]: task["state"] for task in view["tasks"]} == {"shelling": "succeeded"}:
                break
            time.sleep(0.025)
        assert {task["key"]: task["state"] for task in view["tasks"]} == {"shelling": "succeeded"}
        assert model.session_receipt is not None and model.session_receipt["state"] == "running"
        [(session_state,)] = _body_rows(
            tmp_path,
            "SELECT state FROM terminal_sessions WHERE id=?",
            (model.session_receipt["id"],),
        )
        assert session_state == "running"
        assert _body_rows(
            tmp_path,
            "SELECT tool, state FROM actions WHERE run_id=? ORDER BY created_at",
            (worker_run,),
        ) == [("owa_terminal_open", "ok")]
        [(epoch,)] = _body_rows(
            tmp_path,
            "SELECT body_epoch FROM owa_body_endpoints WHERE body_id='terminal/managed'",
        )
        assert epoch == 1


@pytest.mark.parametrize("scenario", ["denied", "cancelled", "unknown"])
def test_worker_android_receipt_settles_denied_cancelled_or_unknown(tmp_path, scenario):
    """Worker→Android vertical chain (spec §13): denied, cancelled and result-unknown
    device outcomes settle the receipt slot from the Android action ledger — denied and
    cancelled deliver the receipt through the mailbox, an unresolved outcome parks for
    the owner review flow without continuing the Worker."""

    class Model:
        def __init__(self):
            self.session = None
            self.request: dict | None = None
            self.job_receipts: list[dict] = []

        async def complete(self, messages, tools, settings):
            current = str(next((row["content"] for row in reversed(messages) if row["role"] == "user"), ""))
            if current.startswith("OmniWeave Worker."):
                if messages[-1]["role"] == "tool":
                    return ModelReply("android dispatch accepted; waiting at the safe boundary", cost_micro=0)
                payload = json.loads(current.split("\n", 1)[1])
                for event in payload.get("events", []):
                    if event.get("type") == "job.receipt":
                        self.job_receipts.append(event)
                if payload.get("events"):
                    return ModelReply("native receipt recorded", cost_micro=0)
                return ModelReply("type", (Invocation("type", "owa_android_execute", self.request),), cost_micro=0)
            if any(row["role"] == "tool" for row in messages):
                return ModelReply("Plan queued", cost_micro=0)
            tasks = [
                {
                    "key": "typing",
                    "goal": "type into the focused editor",
                    "profile": "coding",
                    "tools": ["owa_android_execute"],
                }
            ]
            return ModelReply("Plan", (Invocation("plan", "owa_plan", {"tasks": tasks}),), cost_micro=0)

    model = Model()
    with TestClient(http_app(tmp_path, model=model, omniweave_mode="dispatch")) as client:
        runtime = client.app.state.runtime
        base = _owner_base(client, tmp_path)
        agent = client.get("/api/v1/agents").json()["items"][0]["id"]
        selection = client.put(base + "/omniweave/main-session", json={"session_id": None})
        assert selection.status_code == 200, selection.text
        selected = selection.json()["session_id"]
        model.session = selected

        holder: dict = {}

        async def serve():
            async with fake_server() as (fake, port):
                holder["fake"], holder["port"] = fake, port
                await holder.setdefault("closed", asyncio.Event()).wait()

        try:
            server_task = client.portal.start_task_soon(serve)
            for _ in range(400):
                if "port" in holder:
                    break
                time.sleep(0.025)
            assert "port" in holder, "the isolated fake ADB server never started"
            created = client.post(
                base + "/configurations",
                json={
                    "kind": "channel",
                    "name": "Isolated Android",
                    "enabled": True,
                    "value": {
                        "driver": "android",
                        "endpoint": f"http://127.0.0.1:{holder['port']}",
                        "account": SERIAL,
                    },
                },
            )
            assert created.status_code == 201, created.text
            config = created.json()
            probe = client.portal.call(runtime.android.probe, agent, config["id"], True)
            grant = client.portal.call(runtime.android.grant, agent, probe["probe_id"], True)
            model.request = client.portal.call(request_for, runtime, agent, selected, grant)[0]

            receipt = client.post(
                base + "/turns", json={"key": "android", "message": "Type into the editor", "session_id": selected}
            )
            assert receipt.status_code == 202, receipt.text
            worker_rows: list = []
            for _ in range(400):
                worker_rows = _body_rows(
                    tmp_path,
                    "SELECT a.run_id FROM owa_task_attempts a JOIN owa_tasks t ON t.id=a.task_id "
                    "WHERE t.task_key='typing'",
                )
                if worker_rows:
                    break
                time.sleep(0.025)
            [(worker_run,)] = worker_rows

            engine_approval = None
            for _ in range(400):
                engine_approval = next(
                    (item for item in client.get(base + "/approvals").json()["items"] if item["run_id"] == worker_run),
                    None,
                )
                if engine_approval is not None:
                    break
                time.sleep(0.025)
            assert engine_approval is not None, "the engine never gated the android command"
            allowed = client.post(
                base + f"/approvals/{engine_approval['id']}",
                json={"allowed": True, "policy_revision": engine_approval["policy_revision"]},
            )
            assert allowed.status_code == 200, allowed.text

            device_approval = None
            for _ in range(400):
                device_approval = next(
                    (
                        item
                        for item in client.get(base + "/approvals").json()["items"]
                        if item["run_id"] != worker_run and item["tool"] == "android_input"
                    ),
                    None,
                )
                if device_approval is not None:
                    break
                time.sleep(0.025)
            assert device_approval is not None, "the android pipeline never requested its owner approval"
            assert device_approval["arguments"]["target_serial"] == SERIAL
            [(job_id, job_state)] = _body_rows(
                tmp_path, "SELECT id, state FROM owa_jobs WHERE tool='owa_android_execute' AND run_id IS NULL"
            )
            assert job_state == "running"
            task_state = ""
            for _ in range(400):
                response = client.get(
                    base + f"/omniweave/sessions/{selected}/tickets", params={"run_id": receipt.json()["run_id"]}
                )
                assert response.status_code == 200, response.text
                task_state = {task["key"]: task["state"] for task in response.json()["tasks"]}.get("typing", "")
                if task_state == "waiting_external":
                    break
                time.sleep(0.025)
            assert task_state == "waiting_external", task_state

            if scenario == "unknown":
                holder["fake"].drop_after_input = True
            if scenario == "cancelled":
                cancelled = client.post(base + f"/runs/{device_approval['run_id']}/cancel")
                assert cancelled.status_code == 200, cancelled.text
            else:
                allowed = client.post(
                    base + f"/approvals/{device_approval['id']}",
                    json={"allowed": scenario != "denied", "policy_revision": device_approval["policy_revision"]},
                )
                assert allowed.status_code == 200, allowed.text

            expected_job = {"denied": "cancelled", "cancelled": "cancelled", "unknown": "interrupted"}[scenario]
            for _ in range(400):
                [(job_state,)] = _body_rows(tmp_path, "SELECT state FROM owa_jobs WHERE id=?", (job_id,))
                if job_state == expected_job:
                    break
                time.sleep(0.025)
            assert job_state == expected_job, job_state

            # An unresolved outcome never auto-continues: the slot parks as interrupted
            # and the owner review entry carries it (jobs contract for unknown effects).
            if scenario == "unknown":
                for _ in range(120):
                    assert model.job_receipts == [], model.job_receipts
                    time.sleep(0.025)
                detail = client.get(base + f"/omniweave/jobs/{job_id}")
                assert detail.status_code == 200, detail.text
                body = detail.json()
                assert body["state"] == "interrupted" and body["phase"] == "needs_review", body
                assert body["review"] and body["review"]["tool"] == "android_input", body
                [(attempts,)] = _body_rows(
                    tmp_path,
                    "SELECT count(*) FROM owa_task_attempts a JOIN owa_tasks t ON t.id=a.task_id "
                    "WHERE t.task_key='typing'",
                )
                assert attempts == 1
            else:
                for _ in range(400):
                    if model.job_receipts and model.job_receipts[0].get("state") == "cancelled":
                        break
                    time.sleep(0.025)
                assert model.job_receipts and model.job_receipts[0].get("state") == "cancelled", model.job_receipts
                [(attempts,)] = _body_rows(
                    tmp_path,
                    "SELECT count(*) FROM owa_task_attempts a JOIN owa_tasks t ON t.id=a.task_id "
                    "WHERE t.task_key='typing'",
                )
                assert attempts == 2
            view = None
            for _ in range(400):
                response = client.get(
                    base + f"/omniweave/sessions/{selected}/tickets", params={"run_id": receipt.json()["run_id"]}
                )
                assert response.status_code == 200, response.text
                view = response.json()
                if {task["key"]: task["state"] for task in view["tasks"]} == {"typing": "succeeded"}:
                    break
                time.sleep(0.025)
            assert {task["key"]: task["state"] for task in view["tasks"]} == {"typing": "succeeded"}
        finally:
            if "closed" in holder:

                async def stop():
                    holder["closed"].set()

                client.portal.call(stop)
                server_task.result(timeout=15)


def test_worker_plan_dispatches_one_managed_android_command(tmp_path):
    """Worker→Android vertical chain (spec §13): a planned Worker submits one managed
    device input against an isolated fake ADB device; the per-device body registers on
    dispatch, the accepted command parks the task at waiting_external, the android_input
    owner approval executes against the device and the mailbox delivers the settled
    native receipt (fixture worker)."""

    class Model:
        def __init__(self):
            self.session = None
            self.request: dict | None = None
            self.job_receipts: list[dict] = []

        async def complete(self, messages, tools, settings):
            current = str(next((row["content"] for row in reversed(messages) if row["role"] == "user"), ""))
            if current.startswith("OmniWeave Worker."):
                if messages[-1]["role"] == "tool":
                    return ModelReply("android dispatch accepted; waiting at the safe boundary", cost_micro=0)
                payload = json.loads(current.split("\n", 1)[1])
                for event in payload.get("events", []):
                    if event.get("type") == "job.receipt":
                        self.job_receipts.append(event)
                if payload.get("events"):
                    return ModelReply("native receipt recorded", cost_micro=0)
                return ModelReply("type", (Invocation("type", "owa_android_execute", self.request),), cost_micro=0)
            if any(row["role"] == "tool" for row in messages):
                return ModelReply("Plan queued", cost_micro=0)
            tasks = [
                {
                    "key": "typing",
                    "goal": "type into the focused editor",
                    "profile": "coding",
                    "tools": ["owa_android_execute"],
                }
            ]
            return ModelReply("Plan", (Invocation("plan", "owa_plan", {"tasks": tasks}),), cost_micro=0)

    model = Model()
    with TestClient(http_app(tmp_path, model=model, omniweave_mode="dispatch")) as client:
        runtime = client.app.state.runtime
        base = _owner_base(client, tmp_path)
        agent = client.get("/api/v1/agents").json()["items"][0]["id"]
        selection = client.put(base + "/omniweave/main-session", json={"session_id": None})
        assert selection.status_code == 200, selection.text
        selected = selection.json()["session_id"]
        model.session = selected

        holder: dict = {}

        async def serve():
            async with fake_server() as (fake, port):
                holder["fake"], holder["port"] = fake, port
                await holder.setdefault("closed", asyncio.Event()).wait()

        try:
            server_task = client.portal.start_task_soon(serve)
            for _ in range(400):
                if "port" in holder:
                    break
                time.sleep(0.025)
            assert "port" in holder, "the isolated fake ADB server never started"

            created = client.post(
                base + "/configurations",
                json={
                    "kind": "channel",
                    "name": "Isolated Android",
                    "enabled": True,
                    "value": {
                        "driver": "android",
                        "endpoint": f"http://127.0.0.1:{holder['port']}",
                        "account": SERIAL,
                    },
                },
            )
            assert created.status_code == 201, created.text
            config = created.json()
            probe = client.portal.call(runtime.android.probe, agent, config["id"], True)
            grant = client.portal.call(runtime.android.grant, agent, probe["probe_id"], True)
            # The observation carries the actionable nodes; the Worker request reuses
            # the exact action_request field set of the owner command path.
            model.request = client.portal.call(request_for, runtime, agent, selected, grant)[0]

            receipt = client.post(
                base + "/turns", json={"key": "android", "message": "Type into the editor", "session_id": selected}
            )
            assert receipt.status_code == 202, receipt.text
            worker_rows: list = []
            for _ in range(400):
                worker_rows = _body_rows(
                    tmp_path,
                    "SELECT a.run_id FROM owa_task_attempts a JOIN owa_tasks t ON t.id=a.task_id "
                    "WHERE t.task_key='typing'",
                )
                if worker_rows:
                    break
                time.sleep(0.025)
            [(worker_run,)] = worker_rows

            engine_approval = None
            for _ in range(400):
                engine_approval = next(
                    (item for item in client.get(base + "/approvals").json()["items"] if item["run_id"] == worker_run),
                    None,
                )
                if engine_approval is not None:
                    break
                time.sleep(0.025)
            assert engine_approval is not None, "the engine never gated the android command"
            allowed = client.post(
                base + f"/approvals/{engine_approval['id']}",
                json={"allowed": True, "policy_revision": engine_approval["policy_revision"]},
            )
            assert allowed.status_code == 200, allowed.text

            device_approval = None
            for _ in range(400):
                device_approval = next(
                    (
                        item
                        for item in client.get(base + "/approvals").json()["items"]
                        if item["run_id"] != worker_run and item["tool"] == "android_input"
                    ),
                    None,
                )
                if device_approval is not None:
                    break
                time.sleep(0.025)
            assert device_approval is not None, "the android pipeline never requested its owner approval"
            assert device_approval["arguments"]["target_serial"] == SERIAL
            [(job_id, job_state)] = _body_rows(
                tmp_path, "SELECT id, state FROM owa_jobs WHERE tool='owa_android_execute' AND run_id IS NULL"
            )
            assert job_state == "running"
            task_state = ""
            for _ in range(400):
                response = client.get(
                    base + f"/omniweave/sessions/{selected}/tickets", params={"run_id": receipt.json()["run_id"]}
                )
                assert response.status_code == 200, response.text
                task_state = {task["key"]: task["state"] for task in response.json()["tasks"]}.get("typing", "")
                if task_state == "waiting_external":
                    break
                time.sleep(0.025)
            assert task_state == "waiting_external", task_state

            allowed = client.post(
                base + f"/approvals/{device_approval['id']}",
                json={"allowed": True, "policy_revision": device_approval["policy_revision"]},
            )
            assert allowed.status_code == 200, allowed.text

            for _ in range(400):
                if holder["fake"].text == "hello world":
                    break
                time.sleep(0.025)
            assert holder["fake"].text == "hello world", holder["fake"].writes
            [(job_state,)] = _body_rows(tmp_path, "SELECT state FROM owa_jobs WHERE id=?", (job_id,))
            for _ in range(400):
                [(job_state,)] = _body_rows(tmp_path, "SELECT state FROM owa_jobs WHERE id=?", (job_id,))
                if job_state == "succeeded":
                    break
                time.sleep(0.025)
            assert job_state == "succeeded", job_state
            for _ in range(400):
                if model.job_receipts and model.job_receipts[0].get("state") == "succeeded":
                    break
                time.sleep(0.025)
            assert model.job_receipts and model.job_receipts[0].get("state") == "succeeded", model.job_receipts
            [(attempts,)] = _body_rows(
                tmp_path,
                "SELECT count(*) FROM owa_task_attempts a JOIN owa_tasks t ON t.id=a.task_id WHERE t.task_key='typing'",
            )
            assert attempts == 2
            view = None
            for _ in range(400):
                response = client.get(
                    base + f"/omniweave/sessions/{selected}/tickets", params={"run_id": receipt.json()["run_id"]}
                )
                assert response.status_code == 200, response.text
                view = response.json()
                if {task["key"]: task["state"] for task in view["tasks"]} == {"typing": "succeeded"}:
                    break
                time.sleep(0.025)
            assert {task["key"]: task["state"] for task in view["tasks"]} == {"typing": "succeeded"}
            assert _body_rows(
                tmp_path,
                "SELECT tool, state FROM actions WHERE run_id=? ORDER BY created_at",
                (worker_run,),
            ) == [("owa_android_execute", "ok")]
            [(body_id, epoch, scope)] = _body_rows(
                tmp_path,
                "SELECT body_id, body_epoch, physical_scope FROM owa_body_endpoints WHERE kind='android'",
            )
            assert body_id.startswith("android/") and len(body_id) == len("android/") + 64
            assert body_id == scope and epoch == 1
        finally:
            if "closed" in holder:

                async def stop():
                    holder["closed"].set()

                client.portal.call(stop)
                server_task.result(timeout=15)


def test_worker_plan_reads_the_terminal_ledger(tmp_path):
    """Worker→Terminal observe (spec §13): a planned Worker reads the recorded terminal
    ledger page as a direct body read — the ledger rows are the receipt and the task
    completes without a receipt slot."""

    class Model:
        def __init__(self):
            self.page: dict | None = None

        async def complete(self, messages, tools, settings):
            current = str(next((row["content"] for row in reversed(messages) if row["role"] == "user"), ""))
            if current.startswith("OmniWeave Worker."):
                if messages[-1]["role"] == "tool":
                    self.page = json.loads(str(messages[-1]["content"]))
                    return ModelReply("ledger page recorded", cost_micro=0)
                return ModelReply("observe", (Invocation("page", "owa_terminal_observe", {}),), cost_micro=0)
            if any(row["role"] == "tool" for row in messages):
                return ModelReply("Plan queued", cost_micro=0)
            tasks = [
                {
                    "key": "watching",
                    "goal": "read the terminal ledger",
                    "profile": "coding",
                    "tools": ["owa_terminal_observe"],
                }
            ]
            return ModelReply("Plan", (Invocation("plan", "owa_plan", {"tasks": tasks}),), cost_micro=0)

    terminal_backend = FixtureTerminalBackend()
    model = Model()
    with TestClient(
        http_app(tmp_path, model=model, omniweave_mode="dispatch", terminal_backend=terminal_backend)
    ) as client:
        runtime = client.app.state.runtime
        base = _owner_base(client, tmp_path)
        agent = client.get("/api/v1/agents").json()["items"][0]["id"]
        import tempfile as _tempfile
        from pathlib import Path as _Path

        workspace = _Path(_tempfile.mkdtemp(prefix="owa-terminal-ws-"))
        settings = client.get(base + "/settings").json()
        client.portal.call(
            runtime.application.save_settings,
            agent,
            {**settings["value"], "workspace": str(workspace)},
            settings["revision"],
        )
        selection = client.put(base + "/omniweave/main-session", json={"session_id": None})
        assert selection.status_code == 200, selection.text
        selected = selection.json()["session_id"]

        opened = client.post(base + "/terminals", json=open_request())
        assert opened.status_code == 201, opened.text
        identity = str(opened.json()["id"])

        receipt = client.post(
            base + "/turns", json={"key": "observe", "message": "Read the terminal ledger", "session_id": selected}
        )
        assert receipt.status_code == 202, receipt.text
        view = None
        for _ in range(400):
            response = client.get(
                base + f"/omniweave/sessions/{selected}/tickets", params={"run_id": receipt.json()["run_id"]}
            )
            assert response.status_code == 200, response.text
            view = response.json()
            if {task["key"]: task["state"] for task in view["tasks"]} == {"watching": "succeeded"}:
                break
            time.sleep(0.025)
        assert {task["key"]: task["state"] for task in view["tasks"]} == {"watching": "succeeded"}
        assert model.page is not None and model.page.get("items"), model.page
        assert [str(row["id"]) for row in model.page["items"]] == [identity]
        assert model.page["items"][0]["state"] == "running"
        [(worker_run,)] = _body_rows(
            tmp_path,
            "SELECT a.run_id FROM owa_task_attempts a JOIN owa_tasks t ON t.id=a.task_id WHERE t.task_key='watching'",
        )
        assert _body_rows(
            tmp_path,
            "SELECT tool, state FROM actions WHERE run_id=? ORDER BY created_at",
            (worker_run,),
        ) == [("owa_terminal_observe", "ok")]


def test_worker_plan_closes_one_managed_terminal_session(tmp_path):
    """Worker→Terminal cancel (spec §13): a planned Worker closes one managed session
    through the same review pipeline; terminal_mark_closed is the executed receipt and
    the ledger state proves the native cleanup."""

    class Model:
        def __init__(self):
            self.identity = ""
            self.receipt: dict | None = None

        async def complete(self, messages, tools, settings):
            current = str(next((row["content"] for row in reversed(messages) if row["role"] == "user"), ""))
            if current.startswith("OmniWeave Worker."):
                if messages[-1]["role"] == "tool":
                    content = str(messages[-1]["content"])
                    if content.startswith("Terminal session close recorded:"):
                        self.receipt = json.loads(content.removeprefix("Terminal session close recorded:"))
                    return ModelReply("close receipt recorded", cost_micro=0)
                request = {"identity": self.identity}
                return ModelReply("close", (Invocation("close", "owa_terminal_cancel", request),), cost_micro=0)
            if any(row["role"] == "tool" for row in messages):
                return ModelReply("Plan queued", cost_micro=0)
            tasks = [
                {
                    "key": "closing",
                    "goal": "close the managed terminal",
                    "profile": "coding",
                    "tools": ["owa_terminal_cancel"],
                }
            ]
            return ModelReply("Plan", (Invocation("plan", "owa_plan", {"tasks": tasks}),), cost_micro=0)

    terminal_backend = FixtureTerminalBackend()
    model = Model()
    with TestClient(
        http_app(tmp_path, model=model, omniweave_mode="dispatch", terminal_backend=terminal_backend)
    ) as client:
        runtime = client.app.state.runtime
        base = _owner_base(client, tmp_path)
        agent = client.get("/api/v1/agents").json()["items"][0]["id"]
        import tempfile as _tempfile
        from pathlib import Path as _Path

        workspace = _Path(_tempfile.mkdtemp(prefix="owa-terminal-ws-"))
        settings = client.get(base + "/settings").json()
        client.portal.call(
            runtime.application.save_settings,
            agent,
            {**settings["value"], "workspace": str(workspace)},
            settings["revision"],
        )
        selection = client.put(base + "/omniweave/main-session", json={"session_id": None})
        assert selection.status_code == 200, selection.text
        selected = selection.json()["session_id"]

        opened = client.post(base + "/terminals", json=open_request())
        assert opened.status_code == 201, opened.text
        model.identity = str(opened.json()["id"])

        receipt = client.post(
            base + "/turns", json={"key": "cancel", "message": "Close the terminal", "session_id": selected}
        )
        assert receipt.status_code == 202, receipt.text
        worker_rows: list = []
        for _ in range(400):
            worker_rows = _body_rows(
                tmp_path,
                "SELECT a.run_id FROM owa_task_attempts a JOIN owa_tasks t ON t.id=a.task_id "
                "WHERE t.task_key='closing'",
            )
            if worker_rows:
                break
            time.sleep(0.025)
        [(worker_run,)] = worker_rows

        engine_approval = None
        for _ in range(400):
            engine_approval = next(
                (item for item in client.get(base + "/approvals").json()["items"] if item["run_id"] == worker_run),
                None,
            )
            if engine_approval is not None:
                break
            time.sleep(0.025)
        assert engine_approval is not None, "the engine never gated the terminal cancel"
        allowed = client.post(
            base + f"/approvals/{engine_approval['id']}",
            json={"allowed": True, "policy_revision": engine_approval["policy_revision"]},
        )
        assert allowed.status_code == 200, allowed.text

        view = None
        for _ in range(400):
            response = client.get(
                base + f"/omniweave/sessions/{selected}/tickets", params={"run_id": receipt.json()["run_id"]}
            )
            assert response.status_code == 200, response.text
            view = response.json()
            if {task["key"]: task["state"] for task in view["tasks"]} == {"closing": "succeeded"}:
                break
            time.sleep(0.025)
        assert {task["key"]: task["state"] for task in view["tasks"]} == {"closing": "succeeded"}
        assert model.receipt is not None and model.receipt["cancelled"] is True, model.receipt
        [(session_state,)] = _body_rows(
            tmp_path,
            "SELECT state FROM terminal_sessions WHERE id=?",
            (model.identity,),
        )
        assert session_state == "exited"
        assert _body_rows(
            tmp_path,
            "SELECT tool, state FROM actions WHERE run_id=? ORDER BY created_at",
            (worker_run,),
        ) == [("owa_terminal_cancel", "ok")]
