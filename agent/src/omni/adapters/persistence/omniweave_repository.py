"""Persist scoped OmniWeave admissions, execution plans and Worker dependencies."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import asdict
from datetime import datetime, timedelta
from typing import Literal, cast

from sqlalchemy import func, select, update

from ...application.ports import Record, TurnCancellation, UnitOfWork
from ...domain.contracts import JSON, BusinessError, ToolSpec
from ...domain.delegation import SUMMARY_CHARS, TREE_BUDGET, tool_hash
from ...domain.omniweave import (
    AUTO_DECISION,
    MAX_GOAL_VERSION,
    OBSERVE_DECISION,
    OWA_JOB_START,
    OWNER_WEB_SOURCE,
    REPLY_PEER,
    REQUEST_PEER,
    ROOT_CALL_LIMIT,
    ROOT_DEADLINE_S,
    TRIGGER_VERSION,
    WORKER_JOB_ONLY_TOOLS,
    WORKER_PROFILES,
    GoalUpdate,
    WorkerTask,
    checked_plan,
    goal_fingerprint,
    mandate_tool,
)
from ...domain.omniweave_artifacts import PUBLISH_ARTIFACT, READ_SHARED, SUBSCRIBE_ARTIFACTS
from . import schema as s
from .omniweave_attempts import latest_run_id
from .omniweave_authority import assert_mandate_action, evidence_authorized, mandate
from .omniweave_delivery import OmniWeaveDeliveryRepositories
from .omniweave_goals import current_goal, goal_job_runs, prior_goal_blocker
from .omniweave_mailbox import waiting_for_peer
from .omniweave_workspaces import workspace_binding_view


class OmniWeaveRepositories(OmniWeaveDeliveryRepositories):
    def omniweave_assert_model_tools(self, agent_id: str, run_id: str, tools: Sequence[ToolSpec]) -> None:
        captured = mandate(self, agent_id, run_id)
        if captured is None or captured["task_id"] is None:
            return
        grants = cast(Record, captured["tools"])
        if any(spec.name in WORKER_JOB_ONLY_TOOLS for spec in tools):
            raise BusinessError(
                "owa_mandate_tool_denied",
                "A job-only tool is granted to the managed-job executor, never offered to the Worker model",
            )
        if any(grants.get(spec.name) != mandate_tool(spec) for spec in tools):
            raise BusinessError("owa_mandate_tool_denied", "The Worker model tool surface exceeds its Mandate")

    def omniweave_assert_action(self, agent_id: str, run_id: str, spec: ToolSpec) -> None:
        assert_mandate_action(self, agent_id, run_id, spec)

    def _owa_owner(self) -> str:
        return cast(
            str, self.connection.execute(select(s.instances.c.owner_id).where(s.instances.c.slot == 1)).scalar_one()
        )

    def _owa_thread(self, agent_id: str, owner_id: str, session_id: str) -> str:
        thread_id = self.connection.execute(
            select(s.owa_threads.c.id).where(
                s.owa_threads.c.agent_id == agent_id,
                s.owa_threads.c.main_session_id == session_id,
                s.owa_threads.c.owner_id == owner_id,
            )
        ).scalar_one_or_none()
        if thread_id is None:
            return str(
                self._record(s.owa_threads, {"main_session_id": session_id, "owner_id": owner_id}, agent_id)["id"]
            )
        return cast(str, thread_id)

    def _owa_external_thread(
        self, agent_id: str, owner_id: str, session_id: str, source_key: str, external_thread_key: str
    ) -> str:
        """Resolve or bind the thread for one explicitly bound external conversation."""
        thread_id = self.connection.execute(
            select(s.owa_threads.c.id).where(
                s.owa_threads.c.agent_id == agent_id,
                s.owa_threads.c.source_key == source_key,
                s.owa_threads.c.external_thread_key == external_thread_key,
            )
        ).scalar_one_or_none()
        if thread_id is not None:
            return cast(str, thread_id)
        return str(
            self._record(
                s.owa_threads,
                {
                    "main_session_id": session_id,
                    "owner_id": owner_id,
                    "source_key": source_key,
                    "external_thread_key": external_thread_key,
                },
                agent_id,
            )["id"]
        )

    def omniweave_rule_put(self, agent_id: str, rule: Record) -> Record:
        """Owner-registered proactive admission gate for one external source scope."""
        prior = self.omniweave_rule_get(agent_id, str(rule["source"]), str(rule["source_key"]))
        row: Record = {
            "mode": rule["mode"],
            "source": rule["source"],
            "source_key": rule["source_key"],
            "external_thread_key": rule.get("external_thread_key"),
            "revision": 1 if prior is None else int(str(prior["revision"])) + 1,
        }
        if prior is None:
            stored = self._record(s.owa_proactive_rules, row, agent_id)
            self.audit(
                agent_id,
                "omniweave.rule_registered",
                str(stored["id"]),
                {"mode": row["mode"], "source": row["source"], "source_key": row["source_key"]},
            )
        else:
            self.connection.execute(
                update(s.owa_proactive_rules)
                .where(
                    s.owa_proactive_rules.c.agent_id == agent_id,
                    s.owa_proactive_rules.c.id == prior["id"],
                )
                .values(**row)
            )
            self.audit(
                agent_id,
                "omniweave.rule_mode",
                str(prior["id"]),
                {"mode": row["mode"], "revision": row["revision"]},
            )
            stored = {**prior, **row}
        return stored

    def omniweave_rule_get(self, agent_id: str, source: str, source_key: str) -> Record | None:
        row = (
            self.connection.execute(
                select(s.owa_proactive_rules).where(
                    s.owa_proactive_rules.c.agent_id == agent_id,
                    s.owa_proactive_rules.c.source == source,
                    s.owa_proactive_rules.c.source_key == source_key,
                )
            )
            .mappings()
            .first()
        )
        return dict(row) if row else None

    def omniweave_rules(self, agent_id: str) -> list[Record]:
        return [
            dict(row)
            for row in (
                self.connection.execute(
                    select(s.owa_proactive_rules)
                    .where(s.owa_proactive_rules.c.agent_id == agent_id)
                    .order_by(s.owa_proactive_rules.c.source_key)
                )
            )
            .mappings()
            .all()
        ]

    def omniweave_main_session(self, agent_id: str) -> str | None:
        if not self.connection.execute(select(s.agents.c.id).where(s.agents.c.id == agent_id)).first():
            raise BusinessError("not_found", "Agent space does not exist", status=404)
        return cast(
            str | None,
            self.connection.execute(
                select(s.owa_threads.c.main_session_id)
                .join(s.sessions, s.sessions.c.id == s.owa_threads.c.main_session_id)
                .join(s.instances, (s.instances.c.slot == 1) & (s.instances.c.owner_id == s.owa_threads.c.owner_id))
                .where(
                    s.owa_threads.c.agent_id == agent_id,
                    s.owa_threads.c.main_selected_at.is_not(None),
                    s.sessions.c.deleted_at.is_(None),
                )
            ).scalar_one_or_none(),
        )

    def omniweave_select_main(self, agent_id: str, session_id: str | None) -> str:
        current = self.omniweave_main_session(agent_id)
        if session_id is not None and session_id != current:
            eligible = self.connection.execute(
                select(s.sessions.c.id)
                .join(s.runs, s.runs.c.session_id == s.sessions.c.id)
                .join(s.inbox, s.inbox.c.run_id == s.runs.c.id)
                .where(
                    s.sessions.c.agent_id == agent_id,
                    s.sessions.c.id == session_id,
                    s.sessions.c.deleted_at.is_(None),
                    s.runs.c.parent_id.is_(None),
                    s.inbox.c.agent_id == agent_id,
                    s.inbox.c.channel == "chat",
                    ~select(s.qq_bindings.c.id).where(s.qq_bindings.c.session_id == session_id).exists(),
                    ~select(s.run_delegations.c.id).where(s.run_delegations.c.child_session_id == session_id).exists(),
                )
                .limit(1)
            ).first()
            if eligible is None:
                raise BusinessError(
                    "not_found", "Private Web conversation does not exist in this Agent space", status=404
                )
        if current is not None:
            if session_id is None or session_id == current:
                return current
            raise BusinessError(
                "owa_main_session_exists", "This Agent already has an active main conversation", status=409
            )
        if session_id is None:
            session_id = str(
                self._record(s.sessions, {"title": "OmniWeave", "revision": 1, "next_seq": 0}, agent_id)["id"]
            )
        thread_id = self._owa_thread(agent_id, self._owa_owner(), session_id)
        self.connection.execute(
            update(s.owa_threads)
            .where(s.owa_threads.c.agent_id == agent_id, s.owa_threads.c.main_selected_at.is_not(None))
            .values(main_selected_at=None)
        )
        self.connection.execute(
            update(s.owa_threads).where(s.owa_threads.c.id == thread_id).values(main_selected_at=self.clock.now())
        )
        self.audit(agent_id, "omniweave.main_session_selected", None, {"session_id": session_id})
        return session_id

    def omniweave_observe(
        self,
        agent_id: str,
        key: str,
        run_id: str,
        main_session_id: str,
        *,
        duplicate: bool,
        dispatch: bool = False,
        catalog: Mapping[str, ToolSpec] | None = None,
        goal_update: GoalUpdate | None = None,
        source: str = OWNER_WEB_SOURCE,
        source_key: str | None = None,
        external_thread_key: str | None = None,
        decision: str = OBSERVE_DECISION,
        rule_id: str | None = None,
    ) -> TurnCancellation | None:
        # Replays keep their original routing. Only explicit selections enable new Router turns.
        if duplicate:
            return None
        external = source != OWNER_WEB_SOURCE
        if external and (source_key is None or external_thread_key is None):
            raise BusinessError(
                "owa_thread_binding_missing", "External admissions require an explicit thread binding", status=422
            )
        if external and goal_update is not None:
            raise BusinessError(
                "owa_goal_update_owner_only", "Goal updates belong to the selected main conversation", status=422
            )
        selected = dispatch and not external and self.omniweave_main_session(agent_id) == main_session_id
        # A schedule occurrence taken over by an explicit auto rule keeps its own bound
        # session as the Ticket root: the same Run is dispatched once, driven by the OWA
        # Router instead of the legacy route (spec §8, single dispatch entry).
        takeover = dispatch and external and decision == AUTO_DECISION
        if goal_update is not None and not selected:
            raise BusinessError("not_found", "Goal updates belong to the selected main conversation", status=404)
        if dispatch and not selected and not takeover:
            return None
        if external:
            source_row = self.connection.execute(
                select(s.inbox.c.id, s.inbox.c.request_fingerprint, s.runs.c.policy_epoch, s.sessions.c.content_epoch)
                .join(s.runs, s.runs.c.id == s.inbox.c.run_id)
                .join(s.sessions, s.sessions.c.id == s.runs.c.session_id)
                .where(
                    s.inbox.c.agent_id == agent_id,
                    s.inbox.c.channel == source,
                    s.inbox.c.key == key,
                    s.inbox.c.run_id == run_id,
                    s.runs.c.agent_id == agent_id,
                    s.runs.c.session_id == main_session_id,
                    s.runs.c.parent_id.is_(None),
                    s.runs.c.execution_kind == "model",
                    s.sessions.c.agent_id == agent_id,
                )
            ).one_or_none()
            if source_row is None:
                raise BusinessError(
                    "owa_source_admission_missing",
                    "This external admission does not exist in this Agent space",
                    status=404,
                )
        else:
            private_session = select(s.run_delegations.c.id).where(
                s.run_delegations.c.child_session_id == main_session_id
            )
            channel_session = select(s.qq_bindings.c.id).where(s.qq_bindings.c.session_id == main_session_id)
            source_row = self.connection.execute(
                select(s.inbox.c.id, s.inbox.c.request_fingerprint, s.runs.c.policy_epoch, s.sessions.c.content_epoch)
                .join(s.runs, s.runs.c.id == s.inbox.c.run_id)
                .join(s.sessions, s.sessions.c.id == s.runs.c.session_id)
                .where(
                    s.inbox.c.agent_id == agent_id,
                    s.inbox.c.channel == "chat",
                    s.inbox.c.key == key,
                    s.inbox.c.run_id == run_id,
                    s.runs.c.agent_id == agent_id,
                    s.runs.c.session_id == main_session_id,
                    s.runs.c.parent_id.is_(None),
                    s.runs.c.execution_kind == "model",
                    s.sessions.c.agent_id == agent_id,
                    ~private_session.exists(),
                    ~channel_session.exists(),
                )
            ).one_or_none()
            if source_row is None:
                raise BusinessError("not_found", "Main Web conversation does not exist in this Agent space", status=404)
        owner_id = self._owa_owner()
        if external:
            thread_id = self._owa_external_thread(
                agent_id, owner_id, main_session_id, str(source_key), str(external_thread_key)
            )
        else:
            thread_id = self._owa_thread(agent_id, owner_id, main_session_id)
        unit = cast(UnitOfWork, self)
        goal: Record = {}
        cancellation = None
        goal_version, goal_sha256 = 1, source_row.request_fingerprint
        if goal_update is not None:
            prior = self._owa_goal(agent_id, thread_id, goal_update)
            prior_mandate = mandate(self, agent_id, str(prior["run_id"]))
            goal_version = goal_update.expected_goal_version + 1
            goal_sha256 = goal_fingerprint(
                [
                    prior_mandate["goal_sha256"] if prior_mandate else prior["payload_sha256"],
                    source_row.request_fingerprint,
                ]
            )
            goal = {
                "root_ticket_id": goal_update.ticket_id,
                "goal_version": goal_version,
            }
        else:
            prior = None
        # Multiple Triggers advance one Ticket (spec §8): when a Thread's root Ticket
        # already carries a submitted, live plan, a subsequent external admission also
        # delivers its event as supplementary context to that Ticket's authorized Worker
        # scope through the mailbox (read-only pilot cites the trigger; the formal
        # Ticket/Trigger records stay bound to their own admission runs per the frozen
        # owa_trigger_binding contract).
        continuation: Record | None = None
        if external and goal_update is None and decision != AUTO_DECISION:
            continuation = self._owa_live_continuation(agent_id, thread_id)
        ticket = self._record(s.owa_tickets, {"thread_id": thread_id, "run_id": run_id, **goal}, agent_id)
        trigger: Record = {
            "ticket_id": ticket["id"],
            "inbox_id": source_row.id,
            "source": source,
            "version": TRIGGER_VERSION,
            "payload_sha256": source_row.request_fingerprint,
            "decision": decision,
        }
        if rule_id is not None:
            trigger["rule_id"] = rule_id
        if external:
            # The source identity columns exist since v2_0066; older revisions in
            # upgrade scenarios take their owner_web defaults.
            trigger["source_key"] = str(source_key)
            trigger["external_thread_key"] = str(external_thread_key)
        self._record(s.owa_triggers, trigger, agent_id)
        if continuation is not None:
            self.omniweave_trigger_context_deliver(
                agent_id,
                str(continuation["ticket_id"]),
                [
                    {
                        "type": "trigger.context",
                        "source": source,
                        "source_key": str(source_key),
                    }
                ],
            )
        if prior is not None and goal_update is not None:
            prior_run = str(prior["run_id"])
            children = unit.delegation_children(agent_id, prior_run)
            # Managed jobs run on detached Runs outside the delegation tree; a
            # revision must cancel them in the same transaction or a superseded
            # job keeps executing against the old goal version.
            job_runs = goal_job_runs(self, agent_id, str(goal_update.ticket_id), before_version=goal_version)
            runs = [prior_run, *children, *job_runs]
            unit.cancel(agent_id, prior_run)
            for identity in job_runs:
                if identity != prior_run:
                    unit.cancel(agent_id, identity)
            outbound = [delivery for identity in runs for delivery in unit.delivery_cancel_run(agent_id, identity)]
            cancellation = (outbound, runs)
            unit.event(
                agent_id,
                run_id,
                "omniweave.goal_updated",
                {"ticket_id": goal_update.ticket_id, "goal_version": goal_version},
            )
        if catalog is not None:
            current = cast(Record, unit.settings(agent_id)["value"])
            disabled = set(cast(list[str], current["disabled_tools"]))
            self._record(
                s.owa_mandates,
                {
                    "ticket_id": ticket["id"],
                    "run_id": run_id,
                    "main_session_id": main_session_id,
                    "owner_id": owner_id,
                    "profile": "router",
                    "profile_version": 1,
                    "goal_version": goal_version,
                    "goal_sha256": goal_sha256,
                    "policy_epoch": source_row.policy_epoch,
                    "history_epoch": self.connection.execute(select(s.history_identity.c.epoch)).scalar_one(),
                    "session_epoch": source_row.content_epoch,
                    "expires_at": (
                        datetime.fromisoformat(self.clock.now()) + timedelta(seconds=ROOT_DEADLINE_S)
                    ).isoformat(timespec="microseconds"),
                    "tools": {name: mandate_tool(spec) for name, spec in catalog.items() if name not in disabled},
                    "budget_micro": min(
                        TREE_BUDGET, cast(int, unit.run_settings(agent_id, run_id)["daily_budget_micro"]) or TREE_BUDGET
                    ),
                    "max_calls": ROOT_CALL_LIMIT,
                },
                agent_id,
            )
        if dispatch:
            self._record(s.owa_executions, {"ticket_id": ticket["id"], "mandate_required": True}, agent_id)
        return cancellation

    def _owa_live_continuation(self, agent_id: str, thread_id: str) -> Record | None:
        """The Thread's latest root Ticket that already carries a submitted, live plan."""
        tickets = s.owa_tickets
        row = (
            self.connection.execute(
                select(
                    tickets.c.id.label("ticket_id"),
                    tickets.c.run_id,
                    tickets.c.goal_version,
                    s.owa_executions.c.plan_sha256,
                )
                .join(s.owa_executions, s.owa_executions.c.ticket_id == tickets.c.id)
                .where(
                    tickets.c.agent_id == agent_id,
                    tickets.c.thread_id == thread_id,
                    tickets.c.root_ticket_id.is_(None),
                    s.owa_executions.c.plan_sha256.is_not(None),
                    s.owa_executions.c.cancelled_at.is_(None),
                )
                .order_by(tickets.c.goal_version.desc())
                .limit(1)
            )
            .mappings()
            .first()
        )
        return cast(Record, dict(row)) if row is not None else None

    def _owa_goal(self, agent_id: str, thread_id: str, update: GoalUpdate) -> Record:
        tickets, root = s.owa_tickets, s.owa_tickets.alias("goal_origin")
        prior = (
            self.connection.execute(
                select(
                    tickets.c.run_id,
                    tickets.c.goal_version,
                    s.owa_executions.c.cancelled_at,
                    s.owa_triggers.c.payload_sha256,
                )
                .join(s.owa_executions, s.owa_executions.c.ticket_id == tickets.c.id)
                .join(s.owa_triggers, s.owa_triggers.c.ticket_id == tickets.c.id)
                .join(root, root.c.id == func.coalesce(tickets.c.root_ticket_id, tickets.c.id))
                .join(s.runs, s.runs.c.id == root.c.run_id)
                .join(s.messages, s.messages.c.id == s.runs.c.input_message_id)
                .where(
                    tickets.c.agent_id == agent_id,
                    tickets.c.thread_id == thread_id,
                    s.messages.c.deleted_at.is_(None),
                    ((tickets.c.id == update.ticket_id) & tickets.c.root_ticket_id.is_(None))
                    | (tickets.c.root_ticket_id == update.ticket_id),
                )
                .order_by(tickets.c.goal_version.desc())
                .limit(1)
            )
            .mappings()
            .first()
        )
        if prior is None:
            raise BusinessError("not_found", "Ticket does not exist in this main conversation", status=404)
        if prior["goal_version"] != update.expected_goal_version:
            raise BusinessError(
                "revision_conflict", "The Ticket goal has changed. Refresh before updating it.", status=409
            )
        if prior["cancelled_at"] is not None:
            raise BusinessError("owa_ticket_cancelled", "A cancelled Ticket requires a new request", status=409)
        if prior["goal_version"] >= MAX_GOAL_VERSION:
            raise BusinessError("owa_goal_limit", "This Ticket has reached its goal version limit", status=409)
        return cast(Record, dict(prior))

    def omniweave_router(self, agent_id: str, run_id: str) -> Record | None:
        row = (
            self.connection.execute(
                select(
                    s.owa_executions,
                    s.owa_threads.c.main_session_id,
                    s.owa_tickets.c.goal_version,
                    func.coalesce(s.owa_tickets.c.root_ticket_id, s.owa_tickets.c.id).label("root_ticket_id"),
                )
                .join(s.owa_tickets, s.owa_tickets.c.id == s.owa_executions.c.ticket_id)
                .join(s.owa_threads, s.owa_threads.c.id == s.owa_tickets.c.thread_id)
                .where(s.owa_tickets.c.agent_id == agent_id, s.owa_tickets.c.run_id == run_id)
            )
            .mappings()
            .first()
        )
        return cast(Record, dict(row)) if row else None

    def omniweave_plan(self, agent_id: str, run_id: str, arguments: Record, catalog: Mapping[str, ToolSpec]) -> Record:
        unit = cast(UnitOfWork, self)
        unit.assert_run_authorized(agent_id, run_id)
        execution = self.omniweave_router(agent_id, run_id)
        run = unit.get_run(agent_id, run_id)
        if execution is None or execution["cancelled_at"] or run["state"] != "running":
            raise BusinessError("owa_router_not_active", "This run cannot schedule an OmniWeave Ticket")
        tasks = checked_plan(arguments, cast(int, unit.run_settings(agent_id, run_id)["call_reservation_micro"]))
        fingerprint = goal_fingerprint(cast(list[JSON], [asdict(task) for task in tasks]))
        ticket_id, session_id = str(execution["ticket_id"]), str(execution["main_session_id"])
        root_id = str(execution["root_ticket_id"])
        if execution["plan_sha256"] == fingerprint:
            return self.omniweave_ticket(agent_id, session_id, root_id)
        if execution["plan_sha256"] is not None:
            raise BusinessError("owa_plan_conflict", "This Ticket already has a different Worker plan", status=409)
        root = mandate(self, agent_id, run_id)
        if root is None:
            raise BusinessError("owa_mandate_missing", "Submit a new owner turn to authorize a Worker plan")
        grants = cast(Record, root["tools"])
        workspace = ""
        if any(task.repo is not None for task in tasks) or any(task.verifies for task in tasks):
            workspace = str(unit.run_settings(agent_id, run_id).get("workspace") or "")
            if not workspace:
                raise BusinessError(
                    "owa_repo_workspace_missing",
                    "Select a repository workspace in this conversation before planning repository tasks",
                    status=422,
                )
        inbound = {peer for task in tasks for peer in task.peers}
        artifact_inbound = {reader for task in tasks for reader in task.artifact_readers}
        toolsets: dict[str, tuple[str, ...]] = {}
        for task in tasks:
            tools = task.tools
            if task.jobs:
                # A long check runs as a managed job; the job control is offered to the
                # Worker, while a job-only target (e.g. shell) is granted to the mandate
                # only when the root policy allows it. A disabled shell capability must
                # not block an ordinary file job that the mandate still authorizes.
                tools += (OWA_JOB_START.name,)
                tools += tuple(
                    name
                    for name in WORKER_JOB_ONLY_TOOLS
                    if name in catalog and grants.get(name) == mandate_tool(catalog[name])
                )
            if task.peers:
                tools += (REQUEST_PEER.name,)
            if task.key in inbound:
                tools += (REPLY_PEER.name,)
            if task.artifact_readers:
                tools += (PUBLISH_ARTIFACT.name,)
            if task.key in artifact_inbound:
                tools += (READ_SHARED.name, SUBSCRIBE_ARTIFACTS.name)
            toolsets[task.key] = tools
        unauthorized = sorted(
            {
                name
                for names in toolsets.values()
                for name in names
                if name not in catalog or grants.get(name) != mandate_tool(catalog[name])
            }
        )
        if unauthorized:
            raise BusinessError(
                "owa_worker_tool_not_authorized",
                "Worker tools must be allowed by the current Agent policy and root Mandate: " + ", ".join(unauthorized),
            )
        if any(cast(int, task.request["budget_micro"]) > cast(int, root["budget_micro"]) for task in tasks):
            raise BusinessError("owa_mandate_budget_denied", "Worker budget exceeds the root Mandate")
        unit.require_turn_capacity(len(tasks))
        self.connection.execute(
            update(s.owa_executions).where(s.owa_executions.c.id == execution["id"]).values(plan_sha256=fingerprint)
        )
        records: dict[str, Record] = {}
        retained = [task for task in tasks if task.reuse is not None]
        sources: dict[str, str] = {}
        for task in retained:
            sources[task.key] = self._owa_validate_reuse(
                agent_id, ticket_id, root_id, cast(int, execution["goal_version"]), task
            )
        now = datetime.fromisoformat(self.clock.now())
        version = cast(int, execution["goal_version"])
        prior_artifacts: dict[str, list[Record]] = {}
        if version > 1:
            rows = self.connection.execute(
                select(
                    s.owa_artifacts.c.name,
                    s.owa_artifacts.c.command_key,
                    s.owa_artifacts.c.version,
                    s.owa_tasks.c.task_key,
                )
                .join(s.owa_tasks, s.owa_tasks.c.id == s.owa_artifacts.c.producer_id)
                .join(s.owa_tickets, s.owa_tickets.c.id == s.owa_artifacts.c.ticket_id)
                .where(
                    s.owa_artifacts.c.agent_id == agent_id,
                    func.coalesce(s.owa_tickets.c.root_ticket_id, s.owa_tickets.c.id) == root_id,
                    s.owa_artifacts.c.goal_version == version - 1,
                )
            ).mappings()
            for row in rows:
                prior_artifacts.setdefault(str(row["task_key"]), []).append(
                    {"name": row["name"], "key": row["command_key"], "version": row["version"]}
                )
        for task in tasks:
            if task.reuse is not None:
                continue
            profile = WORKER_PROFILES[task.profile]
            child = unit.delegation_create(
                agent_id,
                run_id,
                task.request,
                worker_tools={name: tool_hash(catalog[name]) for name in toolsets[task.key]},
                worker_profile=profile,
                task_key=task.key,
                artifact_readers=task.artifact_readers,
                prior_artifacts=tuple(prior_artifacts.get(task.key, ())),
            )
            records[task.key] = self._record(
                s.owa_tasks, {"ticket_id": ticket_id, "run_id": child["run_id"], "task_key": task.key}, agent_id
            )
            deadline = str(root["expires_at"])
            if task.deadline_seconds is not None:
                deadline = min(
                    deadline, (now + timedelta(seconds=task.deadline_seconds)).isoformat(timespec="microseconds")
                )
            if deadline <= self.clock.now():
                raise BusinessError("owa_mandate_expired", "OmniWeave task authorization expired before admission")
            self._record(
                s.owa_mandates,
                {
                    **{
                        name: root[name]
                        for name in (
                            "main_session_id",
                            "owner_id",
                            "policy_epoch",
                            "history_epoch",
                            "session_epoch",
                            "goal_version",
                        )
                    },
                    "ticket_id": ticket_id,
                    "task_id": records[task.key]["id"],
                    "parent_id": root["id"],
                    "run_id": child["run_id"],
                    "profile": profile.name,
                    "profile_version": profile.version,
                    "goal_sha256": goal_fingerprint(task.request["goal"]),
                    "expires_at": deadline,
                    "tools": {name: grants[name] for name in toolsets[task.key]},
                    "budget_micro": task.request["budget_micro"],
                    "max_calls": task.request["max_calls"],
                },
                agent_id,
            )
        for task in tasks:
            for reader in task.artifact_readers:
                self._record(
                    s.owa_artifact_links,
                    {"producer_id": records[task.key]["id"], "reader_id": records[reader]["id"]},
                    agent_id,
                )
            for peer in task.peers:
                self._record(
                    s.owa_peer_links,
                    {"sender_id": records[task.key]["id"], "recipient_id": records[peer]["id"]},
                    agent_id,
                )
            for predecessor in task.needs:
                self._record(
                    s.owa_dependencies,
                    {"task_id": records[task.key]["id"], "needs_id": records[predecessor]["id"]},
                    agent_id,
                )
        for task in retained:
            prior_version = cast(tuple[str, int], task.reuse)[1]
            self._record(
                s.owa_task_reuse,
                {
                    "ticket_id": ticket_id,
                    "task_key": task.key,
                    "source_task_id": sources[task.key],
                    "source_goal_version": prior_version,
                },
                agent_id,
            )
        bases = {task.key: cast(str, task.repo.base) if task.repo is not None else "" for task in tasks}
        for task in tasks:
            if task.repo is None:
                continue
            self._record(
                s.owa_task_workspaces,
                {
                    "ticket_id": ticket_id,
                    "task_id": records[task.key]["id"],
                    "source_task_id": None,
                    "goal_version": version,
                    "mode": "isolated",
                    "repo": workspace[:1000],
                    "base": task.repo.base,
                    "detail": {"paths": cast(JSON, list(task.repo.paths)), "requested_by": run_id},
                    "updated_at": now.isoformat(timespec="microseconds"),
                },
                agent_id,
            )
        for task in tasks:
            if not task.verifies:
                continue
            source_ids = [records[key]["id"] for key in task.verifies]
            self._record(
                s.owa_task_workspaces,
                {
                    "ticket_id": ticket_id,
                    "task_id": records[task.key]["id"],
                    "source_task_id": source_ids[0],
                    "goal_version": version,
                    "mode": "verify",
                    "repo": workspace[:1000],
                    "base": bases[task.verifies[0]],
                    "detail": {
                        "sources": cast(JSON, source_ids),
                        "keys": cast(JSON, list(task.verifies)),
                    },
                    "updated_at": now.isoformat(timespec="microseconds"),
                },
                agent_id,
            )
        unit.event(
            agent_id,
            run_id,
            "omniweave.planned",
            {
                "ticket_id": root_id,
                "task_count": len(tasks),
                "goal_version": execution["goal_version"],
                "reuse_count": len(retained),
            },
        )
        return self.omniweave_ticket(agent_id, session_id, root_id)

    def _owa_validate_reuse(self, agent_id: str, ticket_id: str, root_id: str, version: int, task: WorkerTask) -> str:
        invalid = BusinessError(
            "owa_reuse_invalid",
            "Reused evidence must come from an accepted earlier goal version of this Ticket",
            status=422,
        )
        if task.reuse is None:
            raise invalid
        prior_key, prior_version = task.reuse
        source = self.connection.execute(
            select(s.owa_tasks.c.id)
            .join(s.owa_tickets, s.owa_tickets.c.id == s.owa_tasks.c.ticket_id)
            .where(
                s.owa_tickets.c.agent_id == agent_id,
                s.owa_tasks.c.task_key == prior_key,
                s.owa_tickets.c.goal_version == prior_version,
                func.coalesce(s.owa_tickets.c.root_ticket_id, s.owa_tickets.c.id) == root_id,
            )
        ).scalar_one_or_none()
        if source is None or prior_version >= version:
            raise invalid
        run_id = self.connection.execute(select(latest_run_id(str(source)))).scalar_one_or_none()
        if run_id is None:
            raise invalid
        run = self._one(s.runs, agent_id, run_id)
        completed = cast(UnitOfWork, self).run_completion(agent_id, run_id)["state"]
        if run["state"] != "succeeded" or completed not in ("verified", "not_required"):
            raise BusinessError("owa_reuse_unverified", "Reused Worker evidence has not passed acceptance", status=422)
        if not evidence_authorized(self, agent_id, run_id):
            raise BusinessError("owa_reuse_unverified", "Reused Worker evidence is no longer authorized", status=422)
        return str(source)

    def omniweave_ticket_options(self, agent_id: str, session_id: str) -> list[Record]:
        if self.omniweave_main_session(agent_id) != session_id:
            raise BusinessError("not_found", "Ticket options belong to the selected main conversation", status=404)
        tickets, root = s.owa_tickets, s.owa_tickets.alias("original_goal")
        root_id = func.coalesce(tickets.c.root_ticket_id, tickets.c.id)
        rows = self.connection.execute(
            select(
                root_id.label("ticket_id"),
                tickets.c.goal_version,
                func.substr(s.messages.c.content, 1, 80).label("title"),
            )
            .select_from(tickets)
            .join(s.owa_threads, s.owa_threads.c.id == tickets.c.thread_id)
            .join(s.owa_executions, s.owa_executions.c.ticket_id == tickets.c.id)
            .join(root, root.c.id == root_id)
            .join(s.runs, s.runs.c.id == root.c.run_id)
            .join(s.messages, s.messages.c.id == s.runs.c.input_message_id)
            .where(
                tickets.c.agent_id == agent_id,
                s.owa_threads.c.main_session_id == session_id,
                s.owa_executions.c.plan_sha256.is_not(None) | (tickets.c.goal_version > 1),
                s.owa_executions.c.cancelled_at.is_(None),
                s.messages.c.deleted_at.is_(None),
                current_goal(),
            )
            .order_by(tickets.c.created_at.desc(), tickets.c.id.desc())
            .limit(50)
        ).mappings()
        return [cast(Record, dict(row)) for row in rows]

    def omniweave_ticket(
        self, agent_id: str, session_id: str, ticket_id: str = "", *, include_results: bool = False, run_id: str = ""
    ) -> Record:
        tickets = s.owa_tickets
        root_id = func.coalesce(tickets.c.root_ticket_id, tickets.c.id)
        query = (
            select(tickets, s.owa_executions.c.plan_sha256, s.owa_executions.c.cancelled_at, root_id.label("public_id"))
            .join(s.owa_threads, s.owa_threads.c.id == s.owa_tickets.c.thread_id)
            .join(s.sessions, s.sessions.c.id == s.owa_threads.c.main_session_id)
            .outerjoin(s.owa_executions, s.owa_executions.c.ticket_id == s.owa_tickets.c.id)
            .where(
                s.owa_tickets.c.agent_id == agent_id,
                s.owa_threads.c.main_session_id == session_id,
                s.sessions.c.deleted_at.is_(None),
                current_goal(),
            )
        )
        if ticket_id:
            query = query.where(root_id == ticket_id)
        elif run_id:
            original = tickets.alias("requested_turn")
            query = query.where(
                root_id
                == select(func.coalesce(original.c.root_ticket_id, original.c.id))
                .where(original.c.agent_id == agent_id, original.c.run_id == run_id)
                .scalar_subquery()
            )
        else:
            query = query.where(s.owa_executions.c.plan_sha256.is_not(None) | (tickets.c.goal_version > 1)).order_by(
                s.owa_tickets.c.created_at.desc(), s.owa_tickets.c.id.desc()
            )
        ticket = self.connection.execute(query.limit(1)).mappings().first()
        if not ticket:
            raise BusinessError("not_found", "Ticket does not exist in this main conversation", status=404)

        delivery = (
            self.connection.execute(
                select(
                    s.owa_deliveries.c.run_id,
                    s.owa_deliveries.c.message_id,
                    s.owa_deliveries.c.outcome,
                    s.owa_deliveries.c.evidence,
                )
                .join(s.messages, s.messages.c.id == s.owa_deliveries.c.message_id)
                .where(s.owa_deliveries.c.ticket_id == ticket["id"], s.messages.c.deleted_at.is_(None))
            )
            .mappings()
            .first()
        )
        delivery_view: Record | None = None
        if delivery is not None:
            evidence = cast(Record, delivery["evidence"]) if isinstance(delivery["evidence"], dict) else {}
            delivery_view = {
                "run_id": delivery["run_id"],
                "message_id": delivery["message_id"],
                "outcome": delivery["outcome"],
                "patches": cast(JSON, evidence.get("patches") or []),
                "conflicts": cast(JSON, evidence.get("conflicts") or []),
                "owner_decisions": cast(JSON, evidence.get("owner_decisions") or []),
            }
        root_id = str(ticket["run_id"])
        unit = cast(UnitOfWork, self)
        rows = self.connection.execute(
            select(s.owa_tasks.c.id, s.owa_tasks.c.task_key, latest_run_id(s.owa_tasks.c.id))
            .where(s.owa_tasks.c.ticket_id == ticket["id"])
            .order_by(s.owa_tasks.c.task_key)
        ).all()
        tasks: list[JSON] = []
        summary_limit = SUMMARY_CHARS // max(1, len(rows))
        bindings: dict[str, Record] = {}
        for binding in self.omniweave_workspace_bindings(agent_id, str(ticket["id"])):
            bindings[str(binding["task_id"])] = binding
        for task_pk, key, child_id in rows:
            result = unit.delegation_result(agent_id, root_id, child_id)
            item: Record = {
                "key": key,
                "state": result["state"],
                "error_code": result["error_code"],
                "unknown_effect": result["unknown_effect"],
                "unknown_model_calls": result["unknown_model_calls"],
            }
            if captured := mandate(self, agent_id, child_id):
                item.update({name: captured[name] for name in ("profile", "profile_version", "goal_version")})
            if (binding := bindings.get(str(task_pk))) is not None:
                item["repository"] = cast(JSON, workspace_binding_view(binding))
            if item["state"] == "succeeded" and waiting_for_peer(self, agent_id, child_id):
                item["state"] = "waiting_peer"
                if include_results:
                    result["summary"] = ""
            job = (
                self.connection.execute(
                    select(s.owa_jobs)
                    .where(s.owa_jobs.c.agent_id == agent_id, s.owa_jobs.c.task_id == str(task_pk))
                    .order_by(s.owa_jobs.c.created_at.desc())
                    .limit(1)
                )
                .mappings()
                .first()
            )
            if job is not None:
                view = dict(job)
                item["job"] = {
                    "job_id": view["id"],
                    "tool": view["tool"],
                    "state": view["state"],
                    "cancel_requested": view["cancel_requested_at"] is not None,
                    "error_code": view["error_code"],
                }
                if view["state"] in ("queued", "running", "cancelling"):
                    item["state"] = "waiting_external"
            if include_results:
                summary = str(result["summary"])
                item["result"] = summary[:summary_limit]
                item["result_truncated"] = len(summary) > summary_limit or bool(result["summary_truncated"])
            tasks.append(item)
        for key, source_id, source_version, parent in self.connection.execute(
            select(
                s.owa_task_reuse.c.task_key,
                s.owa_task_reuse.c.source_task_id,
                s.owa_task_reuse.c.source_goal_version,
                s.owa_tickets.c.run_id,
            )
            .join(s.owa_tasks, s.owa_tasks.c.id == s.owa_task_reuse.c.source_task_id)
            .join(s.owa_tickets, s.owa_tickets.c.id == s.owa_tasks.c.ticket_id)
            .where(s.owa_task_reuse.c.agent_id == agent_id, s.owa_task_reuse.c.ticket_id == ticket["id"])
            .order_by(s.owa_task_reuse.c.task_key)
        ).all():
            child_id = self.connection.execute(select(latest_run_id(str(source_id)))).scalar_one_or_none()
            item: Record = {
                "key": key,
                "state": "succeeded",
                "error_code": "",
                "unknown_effect": False,
                "unknown_model_calls": False,
                "reused_from_version": source_version,
            }
            if (binding := bindings.get(str(source_id))) is not None:
                item["repository"] = cast(JSON, workspace_binding_view(binding))
            if child_id is not None:
                if captured := mandate(self, agent_id, child_id):
                    item.update({name: captured[name] for name in ("profile", "profile_version", "goal_version")})
                if include_results:
                    result = unit.delegation_result(agent_id, str(parent), child_id)
                    summary = str(result["summary"])
                    item["result"] = summary[:summary_limit]
                    item["result_truncated"] = len(summary) > summary_limit or bool(result["summary_truncated"])
            tasks.append(item)
        return {
            "ticket_id": ticket["public_id"],
            "run_id": root_id,
            "goal_version": ticket["goal_version"],
            "prior_work": prior_goal_blocker(
                self, agent_id, str(ticket["public_id"]), cast(int, ticket["goal_version"])
            ),
            "plan_submitted": ticket["plan_sha256"] is not None,
            "cancel_requested": ticket["cancelled_at"] is not None,
            "delivery": delivery_view,
            "tasks": tasks,
            "artifacts": self._owa_public_artifacts(agent_id, str(ticket["id"])),
        }

    def omniweave_private_scope(self, agent_id: str, field: str, identity: str) -> bool:
        statement = select(s.owa_task_attempts.c.id).where(s.owa_task_attempts.c.agent_id == agent_id)
        if field == "run_id":
            statement = statement.where(s.owa_task_attempts.c.run_id == identity)
        else:
            statement = statement.join(s.runs, s.runs.c.id == s.owa_task_attempts.c.run_id)
            if field == "session_id":
                statement = statement.where(s.runs.c.session_id == identity)
            else:
                source = {"message_id": s.messages, "summary_id": s.summaries}[field]
                statement = statement.join(source, source.c.session_id == s.runs.c.session_id).where(
                    source.c.id == identity, source.c.agent_id == agent_id
                )
        return self.connection.execute(statement.limit(1)).first() is not None

    def omniweave_worker_gate(self, agent_id: str, run_id: str) -> Literal["legacy", "waiting", "blocked", "ready"]:
        task = (
            self.connection.execute(
                select(
                    s.owa_tasks.c.id,
                    s.owa_tickets.c.run_id,
                    s.owa_executions.c.cancelled_at,
                    s.owa_tickets.c.root_ticket_id,
                    s.owa_tickets.c.goal_version,
                )
                .join(s.owa_tickets, s.owa_tickets.c.id == s.owa_tasks.c.ticket_id)
                .join(s.owa_executions, s.owa_executions.c.ticket_id == s.owa_tasks.c.ticket_id)
                .join(s.owa_task_attempts, s.owa_task_attempts.c.task_id == s.owa_tasks.c.id)
                .where(s.owa_tasks.c.agent_id == agent_id, s.owa_task_attempts.c.run_id == run_id)
            )
            .mappings()
            .first()
        )
        if task is None:
            return "legacy"
        if task["cancelled_at"] is not None:
            return "blocked"
        if task["root_ticket_id"] and prior_goal_blocker(
            self, agent_id, str(task["root_ticket_id"]), cast(int, task["goal_version"])
        ):
            return "waiting"
        predecessor = s.owa_tasks.alias()
        needs = self.connection.execute(
            select(s.runs.c.id, s.runs.c.state)
            .select_from(s.owa_dependencies)
            .join(predecessor, predecessor.c.id == s.owa_dependencies.c.needs_id)
            .join(s.runs, s.runs.c.id == latest_run_id(predecessor.c.id))
            .where(s.owa_dependencies.c.task_id == task["id"])
        ).all()
        unit = cast(UnitOfWork, self)
        if any(state in {"failed", "cancelled", "interrupted"} for _, state in needs):
            return "blocked"
        if any(state != "succeeded" for _, state in needs):
            return "waiting"
        if any(waiting_for_peer(self, agent_id, child_id) for child_id, _state in needs):
            return "waiting"
        if (
            self.connection.execute(
                select(s.owa_jobs.c.id)
                .where(
                    s.owa_jobs.c.agent_id == agent_id,
                    s.owa_jobs.c.task_id.in_([child_id for child_id, _state in needs]),
                    s.owa_jobs.c.state.in_(("queued", "running", "cancelling")),
                )
                .limit(1)
            ).first()
            is not None
        ):
            # A managed long job holds the task's external wait; dependents and
            # delivery must not read mid-flight results.
            return "waiting"
        for child_id, _state in needs:
            result = unit.delegation_result(agent_id, str(task["run_id"]), child_id)
            if result["unknown_effect"] or result["unknown_model_calls"]:
                return "blocked"
        return "ready"

    def omniweave_cancel(self, agent_id: str, run_id: str) -> None:
        self.connection.execute(
            update(s.owa_executions)
            .where(
                s.owa_executions.c.agent_id == agent_id,
                s.owa_executions.c.ticket_id.in_(select(s.owa_tickets.c.id).where(s.owa_tickets.c.run_id == run_id)),
                s.owa_executions.c.cancelled_at.is_(None),
            )
            .values(cancelled_at=self.clock.now())
        )
        pending = self.connection.execute(
            select(s.owa_deliveries.c.run_id)
            .join(s.owa_tickets, s.owa_tickets.c.id == s.owa_deliveries.c.ticket_id)
            .where(
                s.owa_deliveries.c.agent_id == agent_id,
                s.owa_tickets.c.run_id == run_id,
                s.owa_deliveries.c.message_id.is_(None),
            )
        ).scalar_one_or_none()
        if pending:
            cast(UnitOfWork, self).cancel(agent_id, pending)
