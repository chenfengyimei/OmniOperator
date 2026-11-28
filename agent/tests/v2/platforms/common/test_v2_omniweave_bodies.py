"""OmniWeave body runtime: mount exclusivity, epoch-gated dispatch, lease contention and quiescence."""

from __future__ import annotations

import asyncio
import uuid
from contextlib import asynccontextmanager

import pytest
from omni_test_support.v2.desktop import begin, listed, verification
from omni_test_support.v2.desktop_actions import (
    ActionsBackend,
    approve,
    open_instance,
    prepared,
    queued,
    wait_state,
)
from omni_test_support.v2.v2_terminal_helpers import FixtureTerminalBackend, configure_workspace, open_request
from sqlalchemy import select

from omni.adapters.persistence import schema as s
from omni.application.body_runtime import BROWSER_BODY_ID, DESKTOP_BODY_ID, TERMINAL_BODY_ID
from omni.domain.contracts import ActionResult, BusinessError, Effect, Outcome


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
