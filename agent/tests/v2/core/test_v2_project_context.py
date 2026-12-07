"""Project handoff derivation, persistence, staleness, isolation and erasure behavior.

The completion condition of DEV-04 is one cross-file project task whose goal, confirmed
decision, changed files, last valid check and open item can be recovered from persisted
sources after a process restart and by a new session, while changing the Agent/workspace or
erasing a source removes the old material from fresh handoffs and from persisted copies.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import json

from omni_test_support.v2.context import Clock, opened
from omni_test_support.v2.v2_configuration_helpers import model_uow
from sqlalchemy import select, update

from omni.adapters.persistence import schema as s
from omni.application.project_context import ProjectContextService
from omni.domain.delegation import DELEGATE_TASK, tool_hash

WORKSPACE = "D:/work/omnioperator"
OTHER_WORKSPACE = "D:/work/other-project"
FORWARD = "2999-01-01T00:00:00+00:00"


def configure_workspace(u, agent, workspace=WORKSPACE):
    cfg = u.settings(agent)
    u.settings_put(agent, {**cfg["value"], "workspace": workspace}, cfg["revision"])


def model_config(u, agent):
    model_uow(u, agent)
    cfg = u.settings(agent)
    u.settings_put(agent, {**cfg["value"], "call_reservation_micro": 100}, cfg["revision"])


def start_turn(u, agent, session_id, key, text):
    receipt = u.accept_turn(agent, session_id, key, text, {})
    u.transition(agent, receipt["run_id"], "running")
    return receipt


def finish_turn(u, agent, run_id, text="done"):
    u.finish(agent, run_id, text)


def record_action(u, agent, run_id, tool, arguments, data, *, state="ok", effect="applied", writes=True):
    payload = {
        "status": state,
        "text": "recorded",
        "effect": effect,
        "error_code": "",
        "retryable": False,
        "artifacts": [],
        "verification": "",
        "data": data,
        "images": [],
    }
    action = u._record(
        s.actions,
        {
            "run_id": run_id,
            "tool": tool,
            "arguments": arguments,
            "arguments_sha256": hashlib.sha256(json.dumps(arguments, sort_keys=True).encode("utf-8")).hexdigest(),
            "writes": writes,
            "state": state,
            "effect": effect,
            "policy_revision": u.settings(agent)["policy_revision"],
            "result": payload,
            "started_at": None,
            "ended_at": u.clock.now(),
        },
        agent,
    )
    return action["id"]


def record_todos(u, agent, session_id, items, revision=1):
    session = u.one(s.sessions, agent, session_id)
    return u._record(
        s.session_todos,
        {
            "session_id": session_id,
            "session_epoch": session["content_epoch"],
            "revision": revision,
            "items": items,
            "updated_at": u.clock.now(),
        },
        agent,
    )


def goal_message_id(u, agent, session_id):
    return u.connection.execute(
        select(s.messages.c.id)
        .where(
            s.messages.c.agent_id == agent,
            s.messages.c.session_id == session_id,
            s.messages.c.role == "user",
            s.messages.c.deleted_at.is_(None),
        )
        .order_by(s.messages.c.seq)
        .limit(1)
    ).scalar_one()


def seed_project(u, agent, *, workspace=WORKSPACE, goal="修复跨文件解析缺陷，必须保持向后兼容"):
    configure_workspace(u, agent, workspace)
    model_config(u, agent)
    turn = start_turn(u, agent, None, "project", goal)
    record_action(
        u,
        agent,
        turn["run_id"],
        "files_write",
        {"path": "src/parser.py", "content": "fixed"},
        {"workspace_path": "src/parser.py", "sha256": "a" * 64},
    )
    record_action(
        u,
        agent,
        turn["run_id"],
        "shell_execute",
        {"argv": ["python", "-m", "pytest", "-q", "tests/test_parser.py"], "verify_paths": ["src/parser.py"]},
        {"exit_code": 0, "verified_files": {"src/parser.py": "a" * 64}},
    )
    record_todos(
        u,
        agent,
        turn["session_id"],
        [{"id": "t1", "content": "补齐跨文件回归用例", "status": "in_progress"}],
    )
    finish_turn(u, agent, turn["run_id"], "parser fixed")
    return turn


def facts_of(handoff):
    return {entry["kind"]: entry for entry in handoff["facts"]}


def seed_worker_ticket(u, agent, *, root_goal="根目标：完成跨文件修复并给出检查证据", worker_expires=FORWARD):
    """Owner Router ticket, captured Ticket Mandate, one approved Worker attempt and artifact grant.

    The rows below are the same authority chain a real dispatch leaves: a parent context
    snapshot and one recorded call snapshot make the legacy delegation binding explicit,
    then the Ticket/attempt/Worker Mandate rows authorize exactly one task fragment.
    """
    configure_workspace(u, agent)
    model_config(u, agent)
    main = start_turn(u, agent, None, "main", root_goal)
    owner = u.connection.execute(select(s.instances.c.owner_id)).scalar_one()
    thread = u._record(
        s.owa_threads,
        {"main_session_id": main["session_id"], "owner_id": owner, "main_selected_at": u.clock.now()},
        agent,
    )
    ticket = u._record(
        s.owa_tickets,
        {"thread_id": thread["id"], "run_id": main["run_id"], "goal_version": 1},
        agent,
    )
    u._record(
        s.owa_executions,
        {"ticket_id": ticket["id"], "plan_sha256": "c" * 64, "mandate_required": True},
        agent,
    )
    main_session = u.one(s.sessions, agent, main["session_id"])
    settings = u.settings(agent)
    history_epoch = u.connection.execute(select(s.history_identity.c.epoch)).scalar_one()
    root_mandate = u._record(
        s.owa_mandates,
        {
            "ticket_id": ticket["id"],
            "task_id": None,
            "parent_id": None,
            "run_id": main["run_id"],
            "main_session_id": main["session_id"],
            "owner_id": owner,
            "profile": "router",
            "profile_version": 1,
            "goal_version": 1,
            "goal_sha256": "d" * 64,
            "policy_epoch": settings["policy_revision"],
            "history_epoch": history_epoch,
            "session_epoch": main_session["content_epoch"],
            "expires_at": FORWARD,
            "tools": {},
            "budget_micro": 1000,
            "max_calls": 4,
        },
        agent,
    )
    u._record(
        s.context_snapshots,
        {
            "ordinal": 1,
            "run_id": main["run_id"],
            "session_epoch": main_session["content_epoch"],
            "mode": "complete",
            "omitted_count": 0,
            "reason": "",
            "input_chars": 0,
        },
        agent,
    )
    route_id = u.connection.execute(
        select(s.run_routes.c.id).where(s.run_routes.c.agent_id == agent, s.run_routes.c.run_id == main["run_id"])
    ).scalar_one_or_none()
    if route_id is None:
        route_id = u._record(
            s.run_routes,
            {
                "run_id": main["run_id"],
                "kernel": {},
                "policy_id": None,
                "requested_mode": "agent",
                "initial_mode": "agent",
                "source": "baseline",
                "reason": "",
                "allow_escalation": False,
                "reservation_micro": 100,
            },
            agent,
        )["id"]
    call = u._record(
        s.model_calls,
        {
            "run_id": main["run_id"],
            "model": "fake",
            "day": u.clock.now()[:10],
            "state": "reserved",
            "reserved_micro": 0,
            "cost_micro": 0,
            "purpose": "turn",
        },
        agent,
    )
    snapshot = u._record(
        s.model_call_routes,
        {
            "model_revision_id": None,
            "call_id": call["id"],
            "route_id": route_id,
            "ordinal": 1,
            "mode": "agent",
            "tool_count": 1,
            "full_tool_count": 1,
            "tool_bytes": 64,
            "full_tool_bytes": 64,
            "manifest_sha256": "0" * 64,
        },
        agent,
    )
    u._record(
        s.model_call_route_tools,
        {
            "snapshot_id": snapshot["id"],
            "position": 0,
            "name": DELEGATE_TASK.name,
            "spec_sha256": tool_hash(DELEGATE_TASK),
        },
        agent,
    )
    u.connection.execute(
        update(s.model_calls).where(s.model_calls.c.id == call["id"]).values(state="settled", ended_at=u.clock.now())
    )
    producer = u.delegation_create(
        agent,
        main["run_id"],
        {"goal": "修改 parser", "context": "", "max_calls": 2, "budget_micro": 100},
    )
    producer_run = str(producer["run_id"])
    producer_task = u._record(
        s.owa_tasks,
        {"ticket_id": ticket["id"], "run_id": producer_run, "task_key": "producer"},
        agent,
    )
    u._record(
        s.owa_mandates,
        {
            "ticket_id": ticket["id"],
            "task_id": producer_task["id"],
            "parent_id": root_mandate["id"],
            "run_id": producer_run,
            "main_session_id": main["session_id"],
            "owner_id": owner,
            "profile": "worker",
            "profile_version": 1,
            "goal_version": 1,
            "goal_sha256": "d" * 64,
            "policy_epoch": settings["policy_revision"],
            "history_epoch": history_epoch,
            "session_epoch": main_session["content_epoch"],
            "expires_at": worker_expires,
            "tools": {},
            "budget_micro": 100,
            "max_calls": 2,
        },
        agent,
    )
    action_id = record_action(
        u,
        agent,
        producer_run,
        "publish_artifact",
        {"name": "patch", "key": "publish"},
        {"workspace_path": "src/parser.py", "sha256": "e" * 64},
        state="executing",
    )
    obj = u._record(
        s.objects,
        {
            "sha256": "f" * 64,
            "bytes": 10,
            "media_type": "application/vnd.omniweave.artifact+json",
            "pinned": False,
            "revision": 1,
        },
        agent,
    )
    artifact = u._record(
        s.owa_artifacts,
        {
            "ticket_id": ticket["id"],
            "producer_id": producer_task["id"],
            "producer_run_id": producer_run,
            "action_id": action_id,
            "goal_version": 1,
            "name": "patch",
            "version": 1,
            "command_key": "publish",
            "payload_sha256": "g" * 64,
            "object_id": obj["id"],
        },
        agent,
    )
    reader = u.delegation_create(
        agent,
        main["run_id"],
        {"goal": "核验补丁", "context": "", "max_calls": 2, "budget_micro": 100},
    )
    reader_run, reader_session = str(reader["run_id"]), str(reader["session_id"])
    reader_task = u._record(
        s.owa_tasks,
        {"ticket_id": ticket["id"], "run_id": reader_run, "task_key": "reader"},
        agent,
    )
    u._record(
        s.owa_mandates,
        {
            "ticket_id": ticket["id"],
            "task_id": reader_task["id"],
            "parent_id": root_mandate["id"],
            "run_id": reader_run,
            "main_session_id": main["session_id"],
            "owner_id": owner,
            "profile": "worker",
            "profile_version": 1,
            "goal_version": 1,
            "goal_sha256": "d" * 64,
            "policy_epoch": settings["policy_revision"],
            "history_epoch": history_epoch,
            "session_epoch": main_session["content_epoch"],
            "expires_at": worker_expires,
            "tools": {},
            "budget_micro": 100,
            "max_calls": 2,
        },
        agent,
    )
    link = u._record(
        s.owa_artifact_links,
        {
            "producer_id": producer_task["id"],
            "reader_id": reader_task["id"],
            "subscription_revision": 1,
            "subscribed": True,
        },
        agent,
    )
    grant = u._record(
        s.owa_artifact_grants,
        {"artifact_id": artifact["id"], "link_id": link["id"], "reader_version": 1, "subscription_revision": 1},
        agent,
    )
    return {
        "main_session": main["session_id"],
        "main_run": main["run_id"],
        "thread": thread["id"],
        "ticket": ticket["id"],
        "worker_run": reader_run,
        "worker_session": reader_session,
        "producer_run": producer_run,
        "producer_task": producer_task["id"],
        "reader_task": reader_task["id"],
        "artifact": artifact["id"],
        "grant": grant["id"],
    }


def test_handoff_projects_versioned_goal_baseline_files_checks_and_open_items(tmp_path):
    async def scenario():
        async with opened(tmp_path, Clock()) as (_, db, _, agent):
            await db.write(lambda u: seed_project(u, agent))
            handoff = await db.write(lambda u: u.project_handoff_refresh(agent, {"project_key": WORKSPACE}))
            assert handoff["revision"] == 1
            assert handoff["project_key"] == WORKSPACE
            facts = facts_of(handoff)
            assert {"goal", "baseline", "changed_file", "check", "open_item"} <= set(facts)
            assert "修复跨文件解析缺陷" in facts["goal"]["content"]
            assert "src/parser.py" in facts["changed_file"]["content"]
            assert "exit=0" in facts["check"]["content"]
            assert "补齐跨文件回归用例" in facts["open_item"]["content"]
            for entry in handoff["facts"]:
                assert entry["source"]["kind"] and entry["source"]["id"]
                assert entry["visibility"] in {"agent", "project"}
                assert len(entry["content"]) <= 360
            assert handoff["baseline_sha256"] and handoff["baseline_ref"].endswith(WORKSPACE)

    asyncio.run(scenario())


def test_baseline_and_goal_revision_mark_the_persisted_handoff_stale(tmp_path):
    async def scenario():
        async with opened(tmp_path, Clock()) as (_, db, _, agent):
            await db.write(lambda u: seed_project(u, agent))
            await db.write(lambda u: u.project_handoff_refresh(agent, {"project_key": WORKSPACE}))

            def rewrite(u):
                run = u.connection.execute(
                    select(s.runs.c.id).where(s.runs.c.agent_id == agent, s.runs.c.state == "succeeded")
                ).scalar_one()
                record_action(
                    u,
                    agent,
                    run,
                    "files_write",
                    {"path": "src/parser.py", "content": "revised"},
                    {"workspace_path": "src/parser.py", "sha256": "b" * 64},
                )

            await db.write(rewrite)
            stale = await db.read(lambda u: u.project_handoff_latest(agent, WORKSPACE))
            assert stale["state"] == "stale"
            assert "baseline_changed" in stale["stale"]
            # A frozen handoff never silently reports the new file version as its own.
            assert "b" * 12 not in json.dumps(stale["facts"], ensure_ascii=False)

    asyncio.run(scenario())


def test_goal_message_erasure_scrubs_persisted_handoff_copy(tmp_path):
    async def scenario():
        async with opened(tmp_path, Clock()) as (_, db, _, agent):
            seeded = {}
            await db.write(lambda u: seed_project(u, agent))
            await db.write(lambda u: u.project_handoff_refresh(agent, {"project_key": WORKSPACE}))
            seeded["message"] = await db.read(lambda u: goal_message_id(u, agent, u.query("sessions", agent)[0]["id"]))
            await db.write(lambda u: u.erase_message(agent, seeded["message"]))
            stored = await db.read(lambda u: list(u.connection.execute(select(s.project_handoffs.c.facts)).scalars()))
            assert all("修复跨文件解析缺陷" not in json.dumps(row, ensure_ascii=False) for row in stored)
            latest = await db.read(lambda u: u.project_handoff_latest(agent, WORKSPACE))
            assert latest["state"] == "invalidated" and latest["facts"] == []
            assert latest["error_code"] == "source_erased"

    asyncio.run(scenario())


def test_confirmed_decision_keeps_memory_revision_and_forgetting_scrubs_it(tmp_path):
    async def scenario():
        async with opened(tmp_path, Clock()) as (_, db, _, agent):
            await db.write(lambda u: seed_project(u, agent))
            memory = await db.write(lambda u: u.remember(agent, "已确认决策：保留旧解析器兼容层"))
            handoff = await db.write(lambda u: u.project_handoff_refresh(agent, {"project_key": WORKSPACE}))
            decisions = [entry for entry in handoff["facts"] if entry["kind"] == "decision"]
            assert decisions
            assert decisions[0]["source"]["kind"] == "memory"
            assert decisions[0]["source"]["version"] == "1"
            assert "保留旧解析器兼容层" in decisions[0]["content"]
            await db.write(lambda u: u.forget(agent, memory["id"], 1))
            stored = await db.read(lambda u: u.connection.execute(select(s.project_handoffs.c.facts)).scalars().all())
            assert all("保留旧解析器兼容层" not in json.dumps(row, ensure_ascii=False) for row in stored)
            latest = await db.read(lambda u: u.project_handoff_latest(agent, WORKSPACE))
            assert all("保留旧解析器兼容层" not in json.dumps(latest["facts"], ensure_ascii=False) for _ in [0])

    asyncio.run(scenario())


def test_credentials_never_enter_handoff_facts(tmp_path):
    async def scenario():
        async with opened(tmp_path, Clock()) as (_, db, _, agent):
            await db.write(lambda u: seed_project(u, agent))
            await db.write(lambda u: u.remember(agent, "部署令牌 api_key=ghp_abcdefghijklmnopqrstuvwxyz0123"))
            handoff = await db.write(lambda u: u.project_handoff_refresh(agent, {"project_key": WORKSPACE}))
            body = json.dumps(handoff["facts"], ensure_ascii=False)
            assert "ghp_abcdefghijklmnopqrstuvwxyz0123" not in body
            assert "[credential value redacted]" in body
            decision = next(entry for entry in handoff["facts"] if entry["kind"] == "decision")
            assert decision["redacted"] is True

    asyncio.run(scenario())


def test_worker_fragment_only_contains_approved_goal_and_live_artifact_grants(tmp_path):
    async def scenario():
        async with opened(tmp_path, Clock()) as (_, db, _, agent):
            seeded = await db.write(lambda u: seed_worker_ticket(u, agent))
            handoff = await db.write(lambda u: u.project_handoff_refresh(agent, {"project_key": WORKSPACE}))
            owner_kinds = {entry["kind"] for entry in handoff["facts"]}
            assert "goal" in owner_kinds
            fragment = await db.read(lambda u: u.project_handoff_worker_fragment(agent, seeded["worker_run"]))
            assert fragment["audience"] == "worker"
            assert fragment["state"] == "ready"
            worker_kinds = {entry["kind"] for entry in fragment["facts"]}
            assert worker_kinds <= {"goal", "artifact", "open_item"} and "artifact" in worker_kinds
            body = json.dumps(fragment["facts"], ensure_ascii=False)
            assert "根目标：完成跨文件修复" in body
            assert "已确认决策" not in body
            # The Worker's own private session never feeds the Owner project handoff.
            assert "编码任务：修改 parser" not in json.dumps(handoff["facts"], ensure_ascii=False)

            await db.write(
                lambda u: u.connection.execute(
                    update(s.owa_artifact_grants)
                    .where(s.owa_artifact_grants.c.id == seeded["grant"])
                    .values(revoked_at=u.clock.now())
                )
            )
            revoked = await db.read(lambda u: u.project_handoff_worker_fragment(agent, seeded["worker_run"]))
            assert "artifact" not in {entry["kind"] for entry in revoked["facts"]}

            await db.write(
                lambda u: u.connection.execute(
                    update(s.owa_executions)
                    .where(s.owa_executions.c.ticket_id == seeded["ticket"])
                    .values(cancelled_at=u.clock.now())
                )
            )
            cancelled = await db.read(lambda u: u.project_handoff_worker_fragment(agent, seeded["worker_run"]))
            assert cancelled["state"] == "invalidated" and cancelled["facts"] == []
            assert cancelled["error_code"] == "authorization_revoked"

    asyncio.run(scenario())


def test_worker_goal_revision_is_reported_for_recheck_and_revokes_the_old_fragment(tmp_path):
    async def scenario():
        async with opened(tmp_path, Clock()) as (_, db, _, agent):
            seeded = await db.write(lambda u: seed_worker_ticket(u, agent))
            await db.write(lambda u: u.project_handoff_refresh(agent, {"project_key": WORKSPACE}))

            def revise(u):
                # A new goal version arrives in the same main Session; the supersede
                # trigger cancels the prior Ticket execution and the old Worker authority.
                revision = u.accept_turn(agent, seeded["main_session"], "revision", "修订目标", {})
                u._record(
                    s.owa_tickets,
                    {
                        "thread_id": seeded["thread"],
                        "run_id": revision["run_id"],
                        "root_ticket_id": seeded["ticket"],
                        "goal_version": 2,
                    },
                    agent,
                )

            await db.write(revise)
            owner = await db.read(lambda u: u.project_handoff_latest(agent, WORKSPACE))
            assert "goal_revised" in owner["stale"] and owner["state"] == "stale"
            fragment = await db.read(lambda u: u.project_handoff_worker_fragment(agent, seeded["worker_run"]))
            assert fragment["state"] == "invalidated" and fragment["facts"] == []

    asyncio.run(scenario())


def test_new_session_recovers_project_facts_after_restart(tmp_path):
    async def scenario():
        async with opened(tmp_path, Clock()) as (_, db, _, agent):
            await db.write(lambda u: seed_project(u, agent))
            await db.write(lambda u: u.project_handoff_refresh(agent, {"project_key": WORKSPACE}))
        async with opened(tmp_path, Clock()) as (_, db, _, agent):
            service = ProjectContextService(db)
            latest = await db.read(lambda u: u.project_handoff_latest(agent, WORKSPACE))
            assert latest["state"] == "ready" and latest["fact_count"] >= 4
            receipt = await db.write(lambda u: u.accept_turn(agent, None, "resume", "接手继续修复", {}))
            notice = await service.notice_for_run(agent, receipt["run_id"])
            assert "Project handoff" in notice
            assert "修复跨文件解析缺陷" in notice
            assert "src/parser.py" in notice
            # A second turn of the same session already carries the live window.
            follow = await db.write(lambda u: u.accept_turn(agent, receipt["session_id"], "follow", "继续", {}))
            assert await service.notice_for_run(agent, follow["run_id"]) == ""

    asyncio.run(scenario())


def test_handoff_history_keeps_prior_revisions_and_other_workspace_is_isolated(tmp_path):
    async def scenario():
        async with opened(tmp_path, Clock()) as (_, db, _, agent):
            await db.write(lambda u: seed_project(u, agent))
            first = await db.write(lambda u: u.project_handoff_refresh(agent, {"project_key": WORKSPACE}))
            second = await db.write(lambda u: u.project_handoff_refresh(agent, {"project_key": WORKSPACE}))
            assert second["revision"] == first["revision"] + 1
            page = await db.read(lambda u: u.project_handoff_page(agent, WORKSPACE))
            assert [row["revision"] for row in page] == [1, 2]
            other = await db.read(lambda u: u.project_handoff_latest(agent, OTHER_WORKSPACE))
            assert other["state"] == "absent" and other["facts"] == []
            # Switching the project workspace never reuses the old project's handoff.
            await db.write(lambda u: configure_workspace(u, agent, OTHER_WORKSPACE))
            changed = await db.write(lambda u: u.project_handoff_refresh(agent, {"project_key": OTHER_WORKSPACE}))
            assert changed["revision"] == 1
            assert "修复跨文件解析缺陷" not in json.dumps(changed["facts"], ensure_ascii=False)

    asyncio.run(scenario())


def test_worker_authorization_expiry_is_marked_without_replaying_work(tmp_path):
    async def scenario():
        clock = Clock()
        async with opened(tmp_path, clock) as (_, db, _, agent):
            seeded = await db.write(lambda u: seed_worker_ticket(u, agent))
            # Move the injected clock past the captured Mandate expiry; captured rows stay.
            clock.current = dt.datetime(3000, 1, 1, tzinfo=dt.timezone.utc)
            fragment = await db.read(lambda u: u.project_handoff_worker_fragment(agent, seeded["worker_run"]))
            assert "mandate_expired" in fragment["stale"]
            assert fragment["facts"]

    asyncio.run(scenario())


def test_schema_head_declares_handoff_tables_and_summary_anchors(tmp_path):
    async def scenario():
        async with opened(tmp_path, Clock()) as (_, db, _, _):
            assert db.schema_version == "v2_0074"
            tables = {
                row[0]
                for row in await db.read(
                    lambda u: u.connection.exec_driver_sql("SELECT name FROM sqlite_master WHERE type='table'").all()
                )
            }
            assert {"project_handoffs", "project_handoff_sources"} <= tables
            columns = {
                row[1]
                for row in await db.read(lambda u: u.connection.exec_driver_sql("PRAGMA table_info(summaries)").all())
            }
            assert "anchors" in columns

    asyncio.run(scenario())
