"""Terminal body generation gate at the native shell-launch boundary (spec §13).

The server captures the ``terminal/managed`` epoch when an open is admitted and
re-checks it in the ``before_dispatch`` boundary right before the shell starts.
A revoke between admission and the launch refuses the start with no shell;
requests captured after the revoke start normally; replays of already accepted
opens stay historical; a revoke after the launch leaves the running session
untouched and its cleanup explicit.
"""

from __future__ import annotations

import asyncio

import pytest
from omni_test_support.v2.desktop_actions import ActionsBackend
from omni_test_support.v2.v2_terminal_helpers import (
    FixtureTerminalBackend,
    configure_workspace,
    open_request,
)
from sqlalchemy import select

from omni.adapters.persistence import schema as s
from omni.composition.instance import open_instance
from omni.domain.contracts import BusinessError
from omni.domain.terminals import TERMINAL_BODY_SCOPE


def instance_of(tmp_path, terminal_backend):
    return open_instance(
        tmp_path / "home",
        capabilities=(),
        desktop_backend=ActionsBackend(),
        terminal_backend=terminal_backend,
    )


def workspace_of(instance, agent, tmp_path):
    def setup(u):
        u._record(s.sessions, {"title": "Terminal epoch fixture", "revision": 1, "next_seq": 0}, agent)
        configure_workspace(u, agent, tmp_path / "workspace")

    return instance._database.write(setup)


async def session_row(instance, identity):
    rows = await instance._database.read(
        lambda u: (
            u.connection.execute(
                select(s.terminal_sessions.c.state, s.terminal_sessions.c.error_code).where(
                    s.terminal_sessions.c.id == identity
                )
            )
            .mappings()
            .all()
        )
    )
    assert len(rows) == 1
    return dict(rows[0])


def test_revoke_between_admission_and_launch_refuses_the_native_start(tmp_path):
    async def scenario():
        backend = FixtureTerminalBackend()
        instance = await instance_of(tmp_path, backend)
        try:
            agent = (await instance.application.query("agents", ""))[0]["id"]
            await workspace_of(instance, agent, tmp_path)
            body = instance.body

            backend.open_gate = asyncio.Event()
            pending = asyncio.create_task(body.open_terminal(agent, open_request()))
            await backend.open_started.wait()
            revoked = await body.revoke(agent, TERMINAL_BODY_SCOPE)
            assert revoked["body_epoch"] == 2
            backend.open_gate.set()
            with pytest.raises(BusinessError) as refused:
                await pending
            assert refused.value.code == "terminal_start_unknown", refused.value

            assert backend.processes == [], "no shell may start under a stale generation"
            assert body.quiescent() is True
        finally:
            assert (await instance.close())["complete"]

    asyncio.run(scenario())


def test_stale_generation_settles_unknown_with_the_epoch_code_in_the_ledger(tmp_path):
    async def scenario():
        backend = FixtureTerminalBackend()
        instance = await instance_of(tmp_path, backend)
        try:
            agent = (await instance.application.query("agents", ""))[0]["id"]
            await workspace_of(instance, agent, tmp_path)
            body = instance.body

            request = open_request()
            backend.open_gate = asyncio.Event()
            pending = asyncio.create_task(body.open_terminal(agent, request))
            await backend.open_started.wait()
            await body.revoke(agent, TERMINAL_BODY_SCOPE)
            backend.open_gate.set()
            with pytest.raises(BusinessError):
                await pending

            rows = await instance._database.read(
                lambda u: (
                    u.connection.execute(
                        select(
                            s.terminal_sessions.c.id,
                            s.terminal_sessions.c.state,
                            s.terminal_sessions.c.error_code,
                        ).where(s.terminal_sessions.c.boot_id.isnot(None))
                    )
                    .mappings()
                    .all()
                )
            )
            assert rows, rows
            [session] = rows
            assert session["state"] != "running", session
            assert session["error_code"] == "owa_body_epoch_stale", session
            operations = await instance._database.read(
                lambda u: (
                    u.connection.execute(
                        select(s.terminal_operations.c.state, s.terminal_operations.c.error_code).where(
                            s.terminal_operations.c.session_id == session["id"],
                            s.terminal_operations.c.kind == "open",
                        )
                    )
                    .mappings()
                    .all()
                )
            )
            assert operations and operations[0]["state"] == "unknown", operations
            assert operations[0]["error_code"] == "owa_body_epoch_stale", operations
        finally:
            assert (await instance.close())["complete"]

    asyncio.run(scenario())


def test_request_captured_after_the_revoke_starts_and_replays_stay_historical(tmp_path):
    async def scenario():
        backend = FixtureTerminalBackend()
        instance = await instance_of(tmp_path, backend)
        try:
            agent = (await instance.application.query("agents", ""))[0]["id"]
            await workspace_of(instance, agent, tmp_path)
            body = instance.body
            await body.revoke(agent, TERMINAL_BODY_SCOPE)

            request = open_request()
            receipt = await body.open_terminal(agent, request)
            assert receipt["body_epoch"] == 2, receipt
            identity = str(receipt["id"])
            assert (await session_row(instance, identity))["state"] == "running"

            replay = await body.open_terminal(agent, request)
            assert str(replay["id"]) == identity, replay
            assert len(backend.processes) == 1, "a replay must not start another shell"

            await body.revoke(agent, TERMINAL_BODY_SCOPE)
            replay_after_revoke = await body.open_terminal(agent, request)
            assert str(replay_after_revoke["id"]) == identity
            assert len(backend.processes) == 1, "a replay stays historical across a revoke"

            cancelled = await body.cancel_terminal(agent, identity)
            assert cancelled["cancelled"] is True and cancelled["quiescent"] is True
        finally:
            assert (await instance.close())["complete"]

    asyncio.run(scenario())


def test_revocation_after_launch_leaves_the_running_session_explicitly_cleanable(tmp_path):
    async def scenario():
        backend = FixtureTerminalBackend()
        instance = await instance_of(tmp_path, backend)
        try:
            agent = (await instance.application.query("agents", ""))[0]["id"]
            await workspace_of(instance, agent, tmp_path)
            body = instance.body

            receipt = await body.open_terminal(agent, open_request())
            identity = str(receipt["id"])
            assert receipt["body_epoch"] == 1
            await body.revoke(agent, TERMINAL_BODY_SCOPE)
            assert (await session_row(instance, identity))["state"] == "running", (
                "the generation gate guards new starts, not running sessions"
            )
            cancelled = await body.cancel_terminal(agent, identity)
            assert cancelled["cancelled"] is True
            assert (await session_row(instance, identity))["state"] == "exited"
            assert body.quiescent() is True
        finally:
            assert (await instance.close())["complete"]

    asyncio.run(scenario())
