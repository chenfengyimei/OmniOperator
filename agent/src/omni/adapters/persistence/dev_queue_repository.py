"""Aggregate the durable facts a long-running engineering queue needs; never dispatches."""

from __future__ import annotations

from typing import cast

from sqlalchemy import func, select

from ...application.ports import Record, UnitOfWork
from ...domain.contracts import JSON
from ...domain.dev_queue import MAX_ENTRIES
from . import schema as s
from .repository_base import RepositoryBase


class DevQueueRepositories(RepositoryBase):
    def dev_queue_bundle(self, agent_id: str, limit: int = 20) -> Record:
        """Recent runs plus their plans, approvals, waits, remote/isolation state and metering."""
        bounded = max(1, min(int(limit), MAX_ENTRIES))
        private_attempts = select(s.owa_task_attempts.c.run_id).where(s.owa_task_attempts.c.agent_id == agent_id)
        runs = [
            dict(row)
            for row in self.connection.execute(
                select(
                    s.runs.c.id,
                    s.runs.c.session_id,
                    s.runs.c.input_message_id,
                    s.runs.c.state,
                    s.runs.c.error_code,
                    s.runs.c.created_at,
                    s.runs.c.ended_at,
                )
                .where(
                    s.runs.c.agent_id == agent_id,
                    # Owner-visible work only: private Worker attempts and delegated
                    # child Runs never enter the development queue.
                    s.runs.c.parent_id.is_(None),
                    s.runs.c.id.not_in(private_attempts),
                )
                .order_by(s.runs.c.created_at.desc())
                .limit(bounded)
            ).mappings()
        ]
        run_ids = [str(run["id"]) for run in runs]
        if not run_ids:
            return {
                "runs": [],
                "plans": {},
                "titles": {},
                "approvals": {},
                "clarifications": {},
                "children": {},
                "dispatches": {},
                "isolation": {},
                "calls": {},
                "deliveries": {},
                "continuations": {},
            }
        session_ids = sorted({str(run["session_id"]) for run in runs})
        message_ids = sorted({str(run["input_message_id"]) for run in runs if run.get("input_message_id")})
        plans: dict[str, Record] = {}
        for row in self.connection.execute(
            select(
                s.task_plans.c.session_id,
                s.task_plans.c.revision,
                s.task_plans.c.goal_revision,
                s.task_plans.c.goal,
                s.task_plans.c["items"],
            ).where(s.task_plans.c.agent_id == agent_id, s.task_plans.c.session_id.in_(session_ids))
        ).mappings():
            plans[str(row["session_id"])] = dict(row)
        titles: dict[str, str] = {}
        for row in self.connection.execute(
            select(s.messages.c.id, s.messages.c.content).where(
                s.messages.c.agent_id == agent_id, s.messages.c.id.in_(message_ids)
            )
        ).mappings():
            titles[str(row["id"])] = str(row["content"])[:600]
        approvals: dict[str, dict[str, int]] = {}
        for row in self.connection.execute(
            select(s.actions.c.run_id, s.approvals.c.state)
            .join(s.approvals, s.approvals.c.action_id == s.actions.c.id)
            .where(s.actions.c.agent_id == agent_id, s.actions.c.run_id.in_(run_ids))
        ).mappings():
            bucket = approvals.setdefault(str(row["run_id"]), {"pending": 0, "resolved": 0})
            if row["state"] == "pending":
                bucket["pending"] += 1
            else:
                bucket["resolved"] += 1
        clarifications: dict[str, int] = {}
        for row in self.connection.execute(
            select(s.clarifications.c.run_id, func.count())
            .where(
                s.clarifications.c.agent_id == agent_id,
                s.clarifications.c.run_id.in_(run_ids),
                s.clarifications.c.state == "pending",
            )
            .group_by(s.clarifications.c.run_id)
        ):
            clarifications[str(row[0])] = int(row[1])
        children: dict[str, list[str]] = {}
        for row in self.connection.execute(
            select(s.run_delegations.c.parent_run_id, s.runs.c.state)
            .join(s.runs, s.runs.c.id == s.run_delegations.c.child_run_id)
            .where(s.run_delegations.c.agent_id == agent_id, s.run_delegations.c.parent_run_id.in_(run_ids))
        ).mappings():
            children.setdefault(str(row["parent_run_id"]), []).append(str(row["state"]))
        dispatches: dict[str, list[str]] = {}
        for row in self.connection.execute(
            select(s.paired_runner_dispatches.c.run_id, s.paired_runner_dispatches.c.state).where(
                s.paired_runner_dispatches.c.agent_id == agent_id,
                s.paired_runner_dispatches.c.run_id.in_(run_ids),
            )
        ).mappings():
            dispatches.setdefault(str(row["run_id"]), []).append(str(row["state"]))
        isolation: dict[str, Record] = {}
        for row in self.connection.execute(
            select(
                s.isolation_jobs.c.run_id,
                s.isolation_jobs.c.state,
                s.isolation_jobs.c.cleanup_state,
                s.isolation_jobs.c.resource_hold,
            ).where(s.isolation_jobs.c.agent_id == agent_id, s.isolation_jobs.c.run_id.in_(run_ids))
        ).mappings():
            current = isolation.get(str(row["run_id"]))
            hold = bool(row["resource_hold"]) or row["cleanup_state"] in {"pending", "failed"}
            if current is None or hold:
                isolation[str(row["run_id"])] = {
                    "state": row["state"],
                    "cleanup_state": row["cleanup_state"],
                    "resource_hold": 1 if hold else 0,
                }
        calls: dict[str, Record] = {}
        unknown_cost = func.sum(func.iif(s.model_calls.c.cost_micro.is_(None), 1, 0))
        for row in self.connection.execute(
            select(
                s.model_calls.c.run_id,
                func.count(),
                func.coalesce(func.sum(s.model_calls.c.cost_micro), 0),
                unknown_cost,
            )
            .where(s.model_calls.c.agent_id == agent_id, s.model_calls.c.run_id.in_(run_ids))
            .group_by(s.model_calls.c.run_id)
        ):
            calls[str(row[0])] = {"count": int(row[1]), "cost_micro": int(row[2]), "unknown_cost": int(row[3] or 0)}
        unit = cast(UnitOfWork, self)
        deliveries: dict[str, Record] = {}
        continuations: dict[str, Record] = {}
        for run in runs:
            run_id = str(run["id"])
            if run["state"] in {"succeeded", "failed", "cancelled", "interrupted"}:
                delivery = unit.run_delivery(agent_id, run_id)
                if delivery is not None:
                    deliveries[run_id] = delivery
                continuation = unit.run_continuation(agent_id, run_id)
                if continuation is not None:
                    continuations[run_id] = continuation
        return {
            "runs": cast(JSON, runs),
            "plans": cast(JSON, plans),
            "titles": cast(JSON, titles),
            "approvals": cast(JSON, approvals),
            "clarifications": cast(JSON, clarifications),
            "children": cast(JSON, children),
            "dispatches": cast(JSON, dispatches),
            "isolation": cast(JSON, isolation),
            "calls": cast(JSON, calls),
            "deliveries": cast(JSON, deliveries),
            "continuations": cast(JSON, continuations),
        }
