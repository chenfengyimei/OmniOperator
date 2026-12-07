"""Durable permits, jobs, recovery, retention and old-database compatibility for OS-isolated execution."""

from __future__ import annotations

import asyncio
import uuid

import pytest
from alembic import command
from omni_test_support.v2.isolation import FakeIsolationBackend
from omni_test_support.v2.objects import Clock, opened
from omni_test_support.v2.v2_configuration_helpers import model_uow
from sqlalchemy import insert, select, update

from omni.adapters.persistence import maintenance
from omni.adapters.persistence import schema as s
from omni.adapters.persistence.database import Database
from omni.adapters.persistence.migration_config import configuration
from omni.adapters.persistence.migration_config import head as migration_head
from omni.adapters.persistence.sqlalchemy_access import database_engine
from omni.adapters.persistence.sqlite_access import sqlite_connection
from omni.adapters.platform.runtime.paths import InstancePaths
from omni.adapters.primitives import SystemClock, UUIDs
from omni.application.isolation import IsolationService
from omni.composition.instance import open_instance
from omni.domain.contracts import ActionResult, BusinessError, Effect, ModelReply, Outcome, ToolSpec
from omni.domain.execution_isolation import (
    OS_ISOLATED,
    receipt_record,
    target_record,
)
from omni.domain.execution_isolation import execution_scope as make_scope

TOOL = "isolated_execute"


class NoModel:
    async def complete(self, messages, tools, settings):
        return ModelReply("done", cost_micro=0)


def target():
    return target_record(
        {
            "backend": "docker",
            "platform": "win32",
            "image": "omnioperator:v2-local",
            "image_id": "sha256:" + "a" * 64,
            "engine_version": "27.1.0",
            "protocol": "container-cli-1",
        }
    )


def scope():
    return make_scope(OS_ISOLATED, workspace="D:/work", identity="owner", timeout_s=30)


async def seed_action(database, agent):
    await database.write(lambda u: model_uow(u, agent))

    def prepare(u):
        turn = u.accept_turn(agent, None, str(uuid.uuid4()), "run the isolated check", {})
        u.transition(agent, turn["run_id"], "running")
        policy = u.settings(agent)["policy_revision"]
        action = u.prepare_action(
            agent,
            turn["run_id"],
            ToolSpec(TOOL, "Isolated test operation", {}, writes=True, environment=OS_ISOLATED),
            {"argv": ["python", "-V"]},
            policy,
        )
        approval = next(row for row in u.pending_approvals(agent) if row["action_id"] == action["id"])
        u.resolve_approval(agent, approval["id"], True, policy)
        u.authorize_action(agent, action["id"])
        return turn["run_id"], action["id"], approval["id"], action["arguments_sha256"]

    return await database.write(prepare)


async def begin_permit(database, agent, run_id, action_id, arguments_sha256):
    return await database.write(
        lambda u: u.isolation_permit_begin(
            agent, run_id, action_id, TOOL, OS_ISOLATED, arguments_sha256, target(), scope()
        )
    )


def test_permit_revalidation_rejects_every_changed_binding_fact(tmp_path):
    async def scenario():
        async with opened(tmp_path, Clock()) as (_, database, _, agent):
            run_id, action_id, approval_id, sha = await seed_action(database, agent)
            permit = await begin_permit(database, agent, run_id, action_id, sha)
            assert permit["state"] == "authorized" and permit["binding"]["environment"] == OS_ISOLATED
            again = await begin_permit(database, agent, run_id, action_id, sha)
            assert again["id"] == permit["id"] and again["fingerprint"] == permit["fingerprint"]
            dispatched = await database.write(
                lambda u: u.isolation_permit_assert(agent, action_id, permit["fingerprint"])
            )
            assert dispatched["state"] == "dispatched" and dispatched["dispatched_at"]

            # A second assert is idempotent while the facts stay current.
            assert (await database.write(lambda u: u.isolation_permit_assert(agent, action_id, permit["fingerprint"])))[
                "state"
            ] == "dispatched"

            def tamper_arguments(u):
                u.connection.execute(
                    update(s.actions).where(s.actions.c.id == action_id).values(arguments_sha256="b" * 64)
                )

            await database.write(tamper_arguments)
            with pytest.raises(BusinessError) as failure:
                await database.write(lambda u: u.isolation_permit_assert(agent, action_id, permit["fingerprint"]))
            assert failure.value.code == "isolation_arguments_changed"

        async with opened(tmp_path / "policy", Clock()) as (_, database, _, agent):
            run_id, action_id, approval_id, sha = await seed_action(database, agent)
            permit = await begin_permit(database, agent, run_id, action_id, sha)

            def rotate_policy(u):
                epoch = u.settings(agent)["policy_revision"]
                u.connection.execute(
                    update(s.settings).where(s.settings.c.agent_id == agent).values(permission_epoch=epoch + 1)
                )
                u.connection.execute(
                    update(s.actions).where(s.actions.c.id == action_id).values(policy_revision=epoch + 1)
                )

            await database.write(rotate_policy)
            with pytest.raises(BusinessError) as failure:
                await database.write(lambda u: u.isolation_permit_assert(agent, action_id, permit["fingerprint"]))
            assert failure.value.code == "isolation_authorization_changed"

        async with opened(tmp_path / "expired", Clock()) as (_, database, _, agent):
            run_id, action_id, approval_id, sha = await seed_action(database, agent)
            permit = await begin_permit(database, agent, run_id, action_id, sha)

            def expire(u):
                u.connection.execute(
                    update(s.approvals)
                    .where(s.approvals.c.id == approval_id)
                    .values(expires_at="2000-01-01T00:00:00+00:00")
                )

            await database.write(expire)
            with pytest.raises(BusinessError) as failure:
                await database.write(lambda u: u.isolation_permit_assert(agent, action_id, permit["fingerprint"]))
            assert failure.value.code == "isolation_authorization_changed"

    asyncio.run(scenario())


def test_job_holds_resources_until_cleanup_is_proven_and_reports_the_review_link(tmp_path):
    async def scenario():
        async with opened(tmp_path, Clock()) as (_, database, _, agent):
            run_id, action_id, _, sha = await seed_action(database, agent)
            permit = await begin_permit(database, agent, run_id, action_id, sha)
            await database.write(lambda u: u.isolation_permit_assert(agent, action_id, permit["fingerprint"]))

            def begin(u):
                return u.isolation_job_begin(
                    agent,
                    permit_id=permit["id"],
                    run_id=run_id,
                    action_id=action_id,
                    tool=TOOL,
                    environment_value=OS_ISOLATED,
                    target=target(),
                    scope=scope(),
                    backend="docker",
                    platform="win32",
                )

            job = await database.write(begin)
            assert job["state"] == "dispatched" and job["resource_hold"] is True
            await database.write(lambda u: u.isolation_job_running(agent, job["id"], "container-1"))
            receipt = receipt_record(
                argv=["python", "-V"],
                exit_code=1,
                timed_out=False,
                cancelled=False,
                stdout="failed check",
                stderr="",
                outputs=[],
                duration_ms=8,
                cleanup="failed",
                error_code="command_failed",
            )
            settled = await database.write(
                lambda u: u.isolation_job_settle(
                    agent, job["id"], state="failed", receipt=receipt, reason_code="command_failed"
                )
            )
            assert settled["receipt"]["stdout_excerpt"] == "failed check"
            held = await database.write(
                lambda u: u.isolation_job_cleanup(
                    agent, job["id"], complete=False, reason_code="isolation_cleanup_failed"
                )
            )
            assert held["cleanup_state"] == "failed" and held["resource_hold"] is True
            occupancy = await database.read(lambda u: u.isolation_occupancy(agent))
            assert occupancy["holds"] == 1 and occupancy["cleanup_pending"] == 1

            report = await database.read(lambda u: u.isolation_run_report(agent, run_id))
            assert report["environment_requirements"] == [OS_ISOLATED]
            assert len(report["jobs"]) == 1 and report["jobs"][0]["environment"] == OS_ISOLATED
            assert report["cleanup_pending"] == 1
            assert "permit" not in report["jobs"][0]  # no raw permit bodies leak into the job view

            released = await database.write(
                lambda u: u.isolation_job_cleanup(
                    agent, job["id"], complete=True, reason_code="isolation_container_absent"
                )
            )
            assert released["cleanup_state"] == "complete" and released["resource_hold"] is False
            health = await database.read(lambda u: u.isolation_health(agent))
            assert health["holds"] == 0 and health["cleanup_pending"] == 0
            audit_kinds = {
                row[0]
                for row in await database.read(
                    lambda u: u.connection.execute(select(s.audit.c.kind).where(s.audit.c.agent_id == agent)).all()
                )
            }
            assert {
                "action.prepared",
                "isolation.permit.authorized",
                "isolation.permit.dispatched",
                "isolation.dispatched",
                "isolation.running",
                "isolation.failed",
                "isolation.cleanup_pending",
                "isolation.cleanup_complete",
            } <= audit_kinds

    asyncio.run(scenario())


def test_restart_recovery_keeps_the_hold_until_a_later_cleanup_proves_absence(tmp_path):
    async def scenario():
        async with opened(tmp_path, Clock()) as (paths, database, _, agent):
            run_id, action_id, _, sha = await seed_action(database, agent)
            permit = await begin_permit(database, agent, run_id, action_id, sha)
            await database.write(lambda u: u.isolation_permit_assert(agent, action_id, permit["fingerprint"]))
            job = await database.write(
                lambda u: u.isolation_job_begin(
                    agent,
                    permit_id=permit["id"],
                    run_id=run_id,
                    action_id=action_id,
                    tool=TOOL,
                    environment_value=OS_ISOLATED,
                    target=target(),
                    scope=scope(),
                    backend="docker",
                    platform="win32",
                )
            )
            await database.write(lambda u: u.isolation_job_running(agent, job["id"], "container-1"))
            recovered = await database.write(lambda u: u.isolation_recover())
            assert recovered["recovered_jobs"] == 1
            unknown = await database.read(lambda u: u.isolation_job_get(agent, job["id"]))
            assert unknown["state"] == "unknown" and unknown["resource_hold"] is True
            assert unknown["reason_code"] == "isolation_process_restarted"
            pending = await database.read(lambda u: u.isolation_pending_cleanup())
            assert [row["id"] for row in pending] == [job["id"]]

            backend = FakeIsolationBackend(cleanup_complete=True)
            service = IsolationService(
                database,
                SystemClock(),
                UUIDs(),
                backend,
                platform="win32",
                boot_id=UUIDs().new(),
                instance_id="instance",
                output_root=str(paths.control / "isolation"),
                host_identity="owner",
                redact=lambda value: value,
            )
            await service.start()
            assert backend.cleanup_calls == [job["id"]]
            cleaned = await database.read(lambda u: u.isolation_job_get(agent, job["id"]))
            assert cleaned["cleanup_state"] == "complete" and cleaned["resource_hold"] is False
            assert (await database.read(lambda u: u.isolation_pending_cleanup())) == []
            assert service.health()["cleanup_pending"] == 0

        # The same home can be reopened repeatedly; the additive migration is idempotent.
        async with opened(tmp_path, Clock()) as (_, database, _, agent):
            assert database.schema_version == migration_head()
            reopened = await database.read(lambda u: u.isolation_job_get(agent, job["id"]))
            assert reopened["cleanup_state"] == "complete" and reopened["resource_hold"] is False

    asyncio.run(scenario())


def test_retention_protects_unreclaimed_isolation_and_prunes_receipt_bodies(tmp_path):
    async def scenario():
        async with opened(tmp_path, Clock()) as (paths, database, _, agent):
            run_id, action_id, _, sha = await seed_action(database, agent)
            permit = await begin_permit(database, agent, run_id, action_id, sha)
            await database.write(lambda u: u.isolation_permit_assert(agent, action_id, permit["fingerprint"]))
            job = await database.write(
                lambda u: u.isolation_job_begin(
                    agent,
                    permit_id=permit["id"],
                    run_id=run_id,
                    action_id=action_id,
                    tool=TOOL,
                    environment_value=OS_ISOLATED,
                    target=target(),
                    scope=scope(),
                    backend="docker",
                    platform="win32",
                )
            )
            await database.write(lambda u: u.isolation_job_running(agent, job["id"], "container-1"))
            await database.write(
                lambda u: u.isolation_job_settle(
                    agent,
                    job["id"],
                    state="succeeded",
                    receipt=receipt_record(
                        argv=["python", "-V"],
                        exit_code=0,
                        timed_out=False,
                        cancelled=False,
                        stdout="private stdout body",
                        stderr="",
                        outputs=[],
                        duration_ms=3,
                        cleanup="failed",
                    ),
                )
            )

            def finish_run(u):
                u.isolation_job_cleanup(agent, job["id"], complete=False, reason_code="isolation_cleanup_failed")
                u.settle_action(agent, action_id, ActionResult(Outcome.OK, "isolated check passed", Effect.APPLIED))
                u.transition(agent, run_id, "succeeded")
                u.connection.execute(
                    update(s.runs).where(s.runs.c.id == run_id).values(ended_at="2024-01-01T00:00:00.000000+00:00")
                )

            await database.write(finish_run)
            pinned = await database.read(lambda u: u.retention_inspect(agent, run_id))
            assert "isolation_cleanup_pending" in pinned["protected_reasons"]
            assert pinned["eligible"] is False

            await database.write(
                lambda u: u.isolation_job_cleanup(
                    agent, job["id"], complete=True, reason_code="isolation_container_absent"
                )
            )
            eligible = await database.read(lambda u: u.retention_inspect(agent, run_id))
            assert eligible["eligible"] is True, eligible["protected_reasons"]
            snapshot = tmp_path.with_name(tmp_path.name + "-retention-backup")
            maintenance.create_snapshot(paths.database, paths.objects, snapshot)
            plan = await database.read(lambda u: u.retention_plan())
            assert [row["run_id"] for row in plan["targets"]] == [run_id]
            prepared = await database.write(
                lambda u: u.retention_prepare(plan, str(snapshot), maintenance.fingerprint(snapshot / "manifest.json"))
            )
            assert prepared["state"] == "prepared"
            await database.write(lambda u: u.retention_prune(plan, plan["targets"][0]))
            pruned = await database.read(lambda u: u.isolation_job_get(agent, job["id"]))
            assert pruned["receipt"]["body_pruned"] is True
            assert "private stdout body" not in str(pruned["receipt"])
            await database.write(lambda u: u.retention_complete(plan["id"]))

    asyncio.run(scenario())


def test_additive_migration_keeps_v68_rows_and_creates_empty_isolation_tables(tmp_path):
    paths = InstancePaths.resolve(tmp_path / "legacy")
    paths.initialize()
    engine = database_engine(paths.database)
    principal = str(uuid.uuid4())
    instance = str(uuid.uuid4())
    agent = str(uuid.uuid4())
    now = "2026-12-07T00:00:00.000000+00:00"
    try:
        with engine.begin() as connection:
            cfg = configuration()
            cfg.attributes["connection"] = connection
            command.upgrade(cfg, "v2_0068")
            connection.execute(insert(s.principals).values(id=principal, created_at=now, role="owner", name="Owner"))
            connection.execute(insert(s.instances).values(id=instance, created_at=now, slot=1, owner_id=principal))
            connection.execute(
                insert(s.agents).values(id=agent, created_at=now, name="Default", enabled=True, revision=1)
            )
            tables = {
                row[0]
                for row in connection.exec_driver_sql("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            assert "isolation_jobs" not in tables and "isolation_permits" not in tables
            assert connection.exec_driver_sql("SELECT version_num FROM alembic_version").scalar() == "v2_0068"
    finally:
        engine.dispose()

    async def read_after_upgrade():
        database = Database(paths.database, SystemClock(), UUIDs(), objects_root=paths.objects)
        try:
            assert database.schema_version == "v2_0069"
            assert len(s.metadata.tables) == 171

            def checked(u):
                assert dict(u.connection.execute(select(s.principals)).mappings().one())["id"] == principal
                assert dict(u.connection.execute(select(s.instances)).mappings().one())["id"] == instance
                assert dict(u.connection.execute(select(s.agents)).mappings().one())["id"] == agent
                assert u.connection.execute(select(s.isolation_permits)).all() == []
                assert u.connection.execute(select(s.isolation_jobs)).all() == []
                assert not u.connection.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
                return u.isolation_health(agent)

            health = await database.read(checked)
            assert health["active"] == 0 and health["holds"] == 0 and health["cleanup_pending"] == 0
            report = maintenance.inspect_database(paths.database)
            assert report["integrity"] == "ok" and report["foreign_key_errors"] == 0
            assert report["isolation_cleanup_pending"] == 0 and report["isolation_unknown_jobs"] == 0
        finally:
            await database.close()

    asyncio.run(read_after_upgrade())


def test_backup_restore_quarantines_unproven_isolation_until_a_verified_cleanup(tmp_path):
    async def seed():
        async with opened(tmp_path / "instance", Clock()) as (paths, database, _, agent):
            run_id, action_id, _, sha = await seed_action(database, agent)
            permit = await begin_permit(database, agent, run_id, action_id, sha)
            await database.write(lambda u: u.isolation_permit_assert(agent, action_id, permit["fingerprint"]))
            job = await database.write(
                lambda u: u.isolation_job_begin(
                    agent,
                    permit_id=permit["id"],
                    run_id=run_id,
                    action_id=action_id,
                    tool=TOOL,
                    environment_value=OS_ISOLATED,
                    target=target(),
                    scope=scope(),
                    backend="docker",
                    platform="win32",
                )
            )
            await database.write(lambda u: u.isolation_job_running(agent, job["id"], "container-1"))
            return paths, agent, job["id"]

    paths, agent, job_id = asyncio.run(seed())
    snapshot, destination = tmp_path / "snapshot", tmp_path / "restored"
    maintenance.backup(paths, snapshot)
    report = maintenance.restore(snapshot, destination)
    assert report["quarantine"]["isolation_quarantined"] == 1
    restored_database = destination / "data/omni.db"
    with sqlite_connection(restored_database) as connection:
        assert connection.execute(
            "SELECT state,cleanup_state,resource_hold,reason_code FROM isolation_jobs"
        ).fetchone() == ("unknown", "pending", 1, "backup_restored_requires_review")
        assert (
            connection.execute(
                "SELECT COUNT(*) FROM audit WHERE kind='isolation.restored_requires_cleanup'"
            ).fetchone()[0]
            == 1
        )
    inspected = maintenance.inspect_database(restored_database)
    assert inspected["isolation_cleanup_pending"] == 1 and inspected["isolation_unknown_jobs"] == 1

    async def reopen():
        backend = FakeIsolationBackend(cleanup_complete=True)
        instance = await open_instance(destination, model=NoModel(), isolation_backend=backend)
        try:
            reopened_job = await instance.database.read(lambda u: u.isolation_job_get(agent, job_id))
            assert reopened_job["state"] == "unknown"
            assert reopened_job["cleanup_state"] == "complete" and reopened_job["resource_hold"] is False
            assert backend.cleanup_calls == [job_id]
        finally:
            assert (await instance.close())["complete"]

    asyncio.run(reopen())
