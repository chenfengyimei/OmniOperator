"""Paired-runner persistence: additive migration, lifecycle rules, dispatch ledger and retention."""

from __future__ import annotations

import asyncio
import hashlib
import uuid

import pytest
from alembic import command
from omni_test_support.v2.objects import Clock, opened
from omni_test_support.v2.v2_configuration_helpers import model_uow
from sqlalchemy import insert, select, update

from omni.adapters.persistence import maintenance
from omni.adapters.persistence import schema as s
from omni.adapters.persistence.database import Database
from omni.adapters.persistence.migration_config import configuration
from omni.adapters.persistence.migration_config import head as migration_head
from omni.adapters.persistence.sqlalchemy_access import database_engine
from omni.adapters.platform.runtime.paths import InstancePaths
from omni.adapters.primitives import SystemClock, UUIDs
from omni.domain.contracts import ActionResult, BusinessError, Effect, Outcome, ToolSpec
from omni.domain.paired_runner import artifact_record, dispatch_body, now_text, receipt_body, signed

TOOL = "remote_runner_execute"
EPOCH = "2026-12-07T00:00:00.000000+00:00"
DEADLINE = "2026-12-08T00:00:00.000000+00:00"
SECRET = "paid-runner-secret-canary-0123456789"


def capabilities() -> dict:
    return {
        "format": "omni-paired-capabilities/1",
        "operations": ["repo_check", "repo_status"],
        "isolation_tiers": ["trusted_host"],
        "repos": [{"key": "demo", "operations": ["repo_check", "repo_status"], "isolation_tiers": ["trusted_host"]}],
        "platform": "win32",
        "runner_version": "1",
        "max_timeout_s": 300,
    }


async def seed_machine(database, agent, *, machine_id="tower-1"):
    return await database.write(
        lambda u: u.paired_runner_machine_put(
            agent,
            machine_id=machine_id,
            name="Tower",
            endpoint="http://127.0.0.1:9000",
            credential_reference="paired-runner/tower-1",
            credential_sha256=hashlib.sha256(SECRET.encode()).hexdigest(),
            control_identity="control-1",
            capabilities=capabilities(),
            capabilities_sha256=hashlib.sha256(b"caps").hexdigest(),
            platform="win32",
            now=EPOCH,
        )
    )


async def seed_action(database, agent):
    await database.write(lambda u: model_uow(u, agent))

    def prepare(u):
        turn = u.accept_turn(agent, None, str(uuid.uuid4()), "run the paired check", {})
        u.transition(agent, turn["run_id"], "running")
        policy = u.settings(agent)["policy_revision"]
        action = u.prepare_action(
            agent,
            turn["run_id"],
            ToolSpec(TOOL, "Paired test operation", {}, writes=True),
            {"runner_id": "tower-1"},
            policy,
        )
        approval = next(row for row in u.pending_approvals(agent) if row["action_id"] == action["id"])
        u.resolve_approval(agent, approval["id"], True, policy)
        u.authorize_action(agent, action["id"])
        return turn["run_id"], action["id"]

    return await database.write(prepare)


async def seed_dispatch(database, agent, run_id, action_id, *, request_sha="a" * 64):
    dispatch_id = str(uuid.uuid4())
    envelope = dispatch_body(
        request_id=dispatch_id,
        action_id=action_id,
        run_id=run_id,
        machine_id="tower-1",
        pairing_epoch=1,
        fence=1,
        lease_token=str(uuid.uuid4()),
        deadline_at=DEADLINE,
        operation="repo_check",
        repo_key="demo",
        isolation="trusted_host",
        arguments={"argv": ["python", "-V"], "timeout_s": 30},
        issued_at=EPOCH,
        nonce="b" * 16,
    )
    signed_envelope = signed(SECRET, envelope)
    return await database.write(
        lambda u: u.paired_runner_dispatch_begin(
            agent,
            dispatch_id=dispatch_id,
            machine_id="tower-1",
            pairing_epoch=1,
            action_id=action_id,
            run_id=run_id,
            request_sha256=request_sha if request_sha != "a" * 64 else envelope["request_sha256"],
            operation="repo_check",
            repo_key="demo",
            fence=1,
            lease_token=str(uuid.uuid4()),
            deadline_at=DEADLINE,
            request=signed_envelope,
            now=EPOCH,
        )
    )


def receipt(request_sha: str) -> dict:
    return receipt_body(
        request_id=str(uuid.uuid4()),
        action_id=str(uuid.uuid4()),
        machine_id="tower-1",
        request_sha256=request_sha,
        state="succeeded",
        operation="repo_check",
        repo_key="demo",
        baseline={"head": "a" * 40, "branch": "main", "dirty": False, "diff_sha256": ""},
        result={"exit_code": 0, "changed_files": ["README.md"]},
        artifacts=[artifact_record("patch", "diff")],
        error_code="",
        duration_ms=1,
        finished_at=now_text(),
    )


def test_migration_is_additive_and_reopenable(tmp_path):
    async def scenario():
        async with opened(tmp_path, Clock()) as (paths, database, _, agent):
            assert database.schema_version == migration_head() == "v2_0074"
            tables = {
                row[0]
                for row in await database.read(
                    lambda u: u.connection.exec_driver_sql("SELECT name FROM sqlite_master WHERE type='table'").all()
                )
            }
            assert {"paired_runner_machines", "paired_runner_dispatches"} <= tables
            assert len(s.metadata.tables) == 182
            report = maintenance.inspect_database(paths.database)
            assert report["integrity"] == "ok" and report["foreign_key_errors"] == 0
            assert report["schema"] == "v2_0074" and report["tables"] >= 180
            assert (await seed_machine(database, agent))["pairing_epoch"] == 1
        # Reopening the same home applies no further migration and keeps the row.
        async with opened(tmp_path, Clock()) as (_, database, _, agent):
            assert database.schema_version == "v2_0074"
            assert (await database.read(lambda u: u.paired_runner_machines(agent)))[0]["machine_id"] == "tower-1"

    asyncio.run(scenario())


def test_additive_migration_keeps_existing_rows(tmp_path):
    paths = InstancePaths.resolve(tmp_path / "legacy")
    paths.initialize()
    engine = database_engine(paths.database)
    principal, instance, agent = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
    now = "2026-12-07T00:00:00.000000+00:00"
    try:
        with engine.begin() as connection:
            cfg = configuration()
            cfg.attributes["connection"] = connection
            command.upgrade(cfg, "v2_0072")
            connection.execute(insert(s.principals).values(id=principal, created_at=now, role="owner", name="Owner"))
            connection.execute(insert(s.instances).values(id=instance, created_at=now, slot=1, owner_id=principal))
            connection.execute(
                insert(s.agents).values(id=agent, created_at=now, name="Default", enabled=True, revision=1)
            )
            assert "paired_runner_machines" not in {
                row[0] for row in connection.exec_driver_sql("SELECT name FROM sqlite_master").fetchall()
            }
    finally:
        engine.dispose()

    async def upgraded():
        database = Database(paths.database, SystemClock(), UUIDs(), objects_root=paths.objects)
        try:
            assert database.schema_version == "v2_0074"

            def checked(u):
                assert u.connection.exec_driver_sql("SELECT count(*) FROM agents").scalar() == 1
                assert u.connection.execute(select(s.paired_runner_machines)).all() == []
                assert not u.connection.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
                return u.paired_runner_machines(agent)

            assert await database.read(checked) == []
        finally:
            await database.close()

    asyncio.run(upgraded())


def test_machine_lifecycle_conflicts_and_audit(tmp_path):
    async def scenario():
        async with opened(tmp_path, Clock()) as (_, database, _, agent):
            machine = await seed_machine(database, agent)
            assert machine["state"] == "paired" and machine["revision"] == 1
            with pytest.raises(BusinessError) as conflict:
                await seed_machine(database, agent)
            assert conflict.value.code == "paired_runner_already_paired"
            connected = await database.read(lambda u: u.paired_runner_machine(agent, "tower-1"))
            disconnected = await database.write(
                lambda u: u.paired_runner_machine_disconnect(agent, "tower-1", now=EPOCH)
            )
            assert disconnected["state"] == "disconnected" and disconnected["pairing_epoch"] == 2
            reconnected = await seed_machine(database, agent)
            assert reconnected["state"] == "paired" and reconnected["pairing_epoch"] == 3
            assert reconnected["machine_id"] == connected["machine_id"]
            with pytest.raises(BusinessError) as remove_paired:
                await database.write(lambda u: u.paired_runner_machine_remove(agent, "tower-1"))
            assert remove_paired.value.code == "paired_runner_machine_paired"
            revoked = await database.write(lambda u: u.paired_runner_machine_revoke(agent, "tower-1", now=EPOCH))
            assert revoked["state"] == "revoked"
            with pytest.raises(BusinessError) as terminal:
                await seed_machine(database, agent)
            assert terminal.value.code == "paired_runner_revoked"
            await database.write(lambda u: u.paired_runner_machine_remove(agent, "tower-1"))
            assert await database.read(lambda u: u.paired_runner_machines(agent)) == []
            audit = await database.read(lambda u: u.query("audit", agent, limit=40))
            kinds = {row["kind"] for row in audit}
            assert {
                "paired_runner.paired",
                "paired_runner.disconnected",
                "paired_runner.reconnected",
                "paired_runner.revoked",
                "paired_runner.removed",
            } <= kinds

    asyncio.run(scenario())


def test_dispatch_ledger_dedupe_fence_and_reconciliation(tmp_path):
    async def scenario():
        async with opened(tmp_path, Clock()) as (_, database, _, agent):
            await seed_machine(database, agent)
            run_id, action_id = await seed_action(database, agent)
            first = await seed_dispatch(database, agent, run_id, action_id)
            assert first["state"] == "pending" and first["attempts"] == 1
            duplicate = await seed_dispatch(database, agent, run_id, action_id)
            assert duplicate["duplicate"] is True and duplicate["dispatch_id"] == first["dispatch_id"]
            with pytest.raises(BusinessError) as conflict:
                await database.write(
                    lambda u: u.paired_runner_dispatch_begin(
                        agent,
                        dispatch_id=str(uuid.uuid4()),
                        machine_id="tower-1",
                        pairing_epoch=1,
                        action_id=action_id,
                        run_id=run_id,
                        request_sha256="f" * 64,
                        operation="repo_check",
                        repo_key="demo",
                        fence=2,
                        lease_token=str(uuid.uuid4()),
                        deadline_at=DEADLINE,
                        request={},
                        now=EPOCH,
                    )
                )
            assert conflict.value.code == "idempotency_conflict"
            assert await database.read(lambda u: u.paired_runner_next_fence(agent, "tower-1")) == 2
            sent = await database.write(lambda u: u.paired_runner_dispatch_sent(agent, first["dispatch_id"], now=EPOCH))
            assert sent["state"] == "sent"
            assert [row["dispatch_id"] for row in await database.read(lambda u: u.paired_runner_unsettled())] == [
                first["dispatch_id"]
            ]
            assert await database.read(lambda u: u.paired_runner_run_active(agent, run_id)) == 1
            unknown = await database.write(
                lambda u: u.paired_runner_dispatch_unknown(
                    agent, first["dispatch_id"], error_code="paired_runner_transport_lost", now=EPOCH
                )
            )
            assert unknown["state"] == "unknown"
            # ``unknown`` stays reconcilable until a signed original receipt settles it.
            original = receipt(first["request_sha256"])
            settled = await database.write(
                lambda u: u.paired_runner_dispatch_settle(
                    agent,
                    first["dispatch_id"],
                    state="succeeded",
                    receipt=original,
                    receipt_sha256=original["receipt_sha256"],
                    artifacts=original["artifacts"],
                    baseline=original["baseline"],
                    error_code="",
                    reconciled=True,
                    now=EPOCH,
                )
            )
            assert settled["state"] == "succeeded"
            assert settled["receipt_sha256"] == original["receipt_sha256"]
            assert settled["reconciled_at"] == EPOCH
            late = await database.write(
                lambda u: u.paired_runner_dispatch_settle(
                    agent,
                    first["dispatch_id"],
                    state="failed",
                    receipt=None,
                    receipt_sha256=None,
                    artifacts=[],
                    baseline=None,
                    error_code="late",
                    reconciled=False,
                    now=EPOCH,
                )
            )
            assert late["state"] == "succeeded"
            with pytest.raises(BusinessError) as settled_error:
                await database.write(lambda u: u.paired_runner_dispatch_sent(agent, first["dispatch_id"], now=EPOCH))
            assert settled_error.value.code == "paired_runner_dispatch_settled"
            assert await database.read(lambda u: u.paired_runner_run_active(agent, run_id)) == 0
            assert await database.read(lambda u: u.paired_runner_run_unresolved(agent, run_id)) == 0

    asyncio.run(scenario())


def test_retention_protects_and_redacts_paired_runner_bodies(tmp_path):
    async def scenario():
        async with opened(tmp_path, Clock()) as (paths, database, _, agent):
            await seed_machine(database, agent)
            run_id, action_id = await seed_action(database, agent)
            dispatch = await seed_dispatch(database, agent, run_id, action_id)
            await database.write(lambda u: u.paired_runner_dispatch_sent(agent, dispatch["dispatch_id"], now=EPOCH))

            def finish_run(u):
                u.settle_action(agent, action_id, ActionResult(Outcome.OK, "paired check passed", Effect.APPLIED))
                u.transition(agent, run_id, "succeeded")
                u.connection.execute(
                    update(s.runs).where(s.runs.c.id == run_id).values(ended_at="2024-01-01T00:00:00.000000+00:00")
                )

            await database.write(finish_run)
            protected = await database.read(lambda u: u.retention_inspect(agent, run_id))
            assert "paired_runner_unresolved" in protected["protected_reasons"]
            assert protected["eligible"] is False

            original = receipt(dispatch["request_sha256"])
            await database.write(
                lambda u: u.paired_runner_dispatch_settle(
                    agent,
                    dispatch["dispatch_id"],
                    state="succeeded",
                    receipt=original,
                    receipt_sha256=original["receipt_sha256"],
                    artifacts=original["artifacts"],
                    baseline=original["baseline"],
                    error_code="",
                    reconciled=True,
                    now=EPOCH,
                )
            )
            eligible = await database.read(lambda u: u.retention_inspect(agent, run_id))
            assert eligible["eligible"] is True, eligible["protected_reasons"]
            snapshot = tmp_path.with_name(tmp_path.name + "-retention-backup")
            maintenance.create_snapshot(paths.database, paths.objects, snapshot)
            plan = await database.read(lambda u: u.retention_plan())
            await database.write(
                lambda u: u.retention_prepare(plan, str(snapshot), maintenance.fingerprint(snapshot / "manifest.json"))
            )
            await database.write(lambda u: u.retention_prune(plan, plan["targets"][0]))
            pruned = await database.read(lambda u: u.paired_runner_dispatch(agent, dispatch["dispatch_id"]))
            assert pruned["state"] == "succeeded"
            assert pruned["artifacts"] == []
            assert pruned["receipt"]["body_pruned"] is True
            assert "diff" not in str(pruned["receipt"])
            stored = await database.read(
                lambda u: u.connection.execute(
                    select(s.paired_runner_dispatches.c.request).where(
                        s.paired_runner_dispatches.c.id == dispatch["dispatch_id"]
                    )
                ).scalar_one()
            )
            assert stored["body_pruned"] is True and "signature" not in stored
            report = maintenance.inspect_database(paths.database)
            assert report["paired_runner_attention"] == 0
            await database.write(lambda u: u.retention_complete(plan["id"]))

    asyncio.run(scenario())


def test_backup_attention_reports_unsettled_dispatches(tmp_path):
    async def scenario():
        async with opened(tmp_path, Clock()) as (paths, database, _, agent):
            await seed_machine(database, agent)
            run_id, action_id = await seed_action(database, agent)
            dispatch = await seed_dispatch(database, agent, run_id, action_id)
            await database.write(lambda u: u.paired_runner_dispatch_sent(agent, dispatch["dispatch_id"], now=EPOCH))
            report = maintenance.inspect_database(paths.database)
            assert report["paired_runner_attention"] == 1
            assert report["integrity"] == "ok"

    asyncio.run(scenario())
