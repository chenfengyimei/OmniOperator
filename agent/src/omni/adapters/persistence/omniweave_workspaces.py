"""Persist the DEV-05.1 engineering-split copies and pending patch bindings.

The domain plan decides *what* a coding Worker may work on (a revision of the root
Router run's repository) and which verification Worker receives the pending patches.
This module keeps those facts durable: the checkout path, the resolved baseline, the
captured unified patch fingerprint and the candidate list a verifier's own copy was
materialized from. Every read re-checks the current Ticket and goal version so an old
binding cannot leak into a revised goal.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import cast

from sqlalchemy import select, update

from ...application.ports import Record, UnitOfWork
from ...domain.contracts import JSON
from . import schema as s
from .omniweave_attempts import OmniWeaveAttemptRepositories

_bindings = s.owa_task_workspaces


def _json_object(value: object) -> dict[str, JSON]:
    return cast(dict[str, JSON], dict(value)) if isinstance(value, dict) else {}


def _source_ids(binding: Record) -> list[str]:
    detail = _json_object(binding.get("detail"))
    raw = detail.get("sources")
    if isinstance(raw, list):
        return [str(item) for item in raw if isinstance(item, str)]
    single = binding.get("source_task_id")
    return [str(single)] if single else []


def binding_source_ids(binding: Record) -> list[str]:
    """Task ids one verification binding covers (public helper for delivery reduction)."""
    return _source_ids(binding)


class OmniWeaveWorkspaceRepositories(OmniWeaveAttemptRepositories):
    def omniweave_workspace_binding(self, agent_id: str, task_run_id: str) -> Record | None:
        """Binding of the task owning this stable Worker run id (the run created by the plan)."""
        row = (
            self.connection.execute(
                select(_bindings, s.owa_tasks.c.run_id.label("task_run_id"))
                .join(s.owa_tasks, s.owa_tasks.c.id == _bindings.c.task_id)
                .where(
                    _bindings.c.agent_id == agent_id,
                    s.owa_tasks.c.run_id == task_run_id,
                )
                .order_by(_bindings.c.goal_version.desc())
                .limit(1)
            )
            .mappings()
            .first()
        )
        return cast(Record, dict(row)) if row is not None else None

    def omniweave_worker_workspace_binding(self, agent_id: str, run_id: str) -> Record | None:
        """Binding of the task attempt currently running (the attempt may be a later mailbox turn)."""
        row = (
            self.connection.execute(
                select(_bindings)
                .join(s.owa_task_attempts, s.owa_task_attempts.c.task_id == _bindings.c.task_id)
                .where(
                    _bindings.c.agent_id == agent_id,
                    s.owa_task_attempts.c.run_id == run_id,
                    s.owa_task_attempts.c.goal_version == _bindings.c.goal_version,
                )
                .limit(1)
            )
            .mappings()
            .first()
        )
        return cast(Record, dict(row)) if row is not None else None

    def omniweave_workspace_bindings(self, agent_id: str, ticket_id: str) -> list[Record]:
        rows = (
            self.connection.execute(
                select(_bindings, s.owa_tasks.c.task_key, s.owa_tasks.c.run_id.label("task_run_id"))
                .join(s.owa_tasks, s.owa_tasks.c.id == _bindings.c.task_id)
                .where(_bindings.c.agent_id == agent_id, _bindings.c.ticket_id == ticket_id)
                .order_by(_bindings.c.created_at, _bindings.c.id)
            )
            .mappings()
            .all()
        )
        return [cast(Record, dict(row)) for row in rows]

    def omniweave_family_workspace_bindings(self, agent_id: str, root_ticket_id: str) -> list[Record]:
        """Bindings of every goal version in one Ticket family (delivery/reuse reductions)."""
        tickets = s.owa_tickets
        family = select(tickets.c.id).where(
            tickets.c.agent_id == agent_id,
            (tickets.c.id == root_ticket_id) | (tickets.c.root_ticket_id == root_ticket_id),
        )
        rows = (
            self.connection.execute(
                select(_bindings, s.owa_tasks.c.task_key, s.owa_tasks.c.run_id.label("task_run_id"))
                .join(s.owa_tasks, s.owa_tasks.c.id == _bindings.c.task_id)
                .where(_bindings.c.agent_id == agent_id, _bindings.c.ticket_id.in_(family))
                .order_by(_bindings.c.created_at, _bindings.c.id)
            )
            .mappings()
            .all()
        )
        return [cast(Record, dict(row)) for row in rows]

    def omniweave_workspace_sources_for(self, agent_id: str, binding: Record) -> list[Record]:
        """The isolated coding bindings one verification binding covers."""
        if binding["mode"] != "verify":
            return []
        wanted = _source_ids(binding)
        if not wanted:
            return []
        rows = (
            self.connection.execute(
                select(_bindings, s.owa_tasks.c.task_key, s.owa_tasks.c.run_id.label("task_run_id"))
                .join(s.owa_tasks, s.owa_tasks.c.id == _bindings.c.task_id)
                .where(
                    _bindings.c.agent_id == agent_id,
                    _bindings.c.ticket_id == binding["ticket_id"],
                    _bindings.c.mode == "isolated",
                    _bindings.c.task_id.in_(wanted),
                    _bindings.c.goal_version == binding["goal_version"],
                )
                .order_by(_bindings.c.created_at, _bindings.c.id)
            )
            .mappings()
            .all()
        )
        return [cast(Record, dict(row)) for row in rows]

    def omniweave_workspace_prepared(
        self,
        agent_id: str,
        binding_id: str,
        *,
        workspace: str,
        baseline: str,
        detail: Mapping[str, JSON] | None = None,
    ) -> Record:
        current = self._one(_bindings, agent_id, binding_id)
        merged = {**_json_object(current["detail"]), **dict(detail or {})}
        self.connection.execute(
            update(_bindings)
            .where(_bindings.c.id == binding_id, _bindings.c.agent_id == agent_id)
            .values(
                workspace=workspace[:1000],
                baseline=baseline,
                status="prepared",
                detail=cast(JSON, merged),
                updated_at=self.clock.now(),
            )
        )
        return cast(Record, {**current, "workspace": workspace, "baseline": baseline, "status": "prepared"})

    def omniweave_workspace_captured(
        self,
        agent_id: str,
        binding_id: str,
        *,
        patch_sha256: str,
        changed_files: list[JSON],
        detail: Mapping[str, JSON] | None = None,
    ) -> Record:
        current = self._one(_bindings, agent_id, binding_id)
        merged = {**_json_object(current["detail"]), **dict(detail or {})}
        self.connection.execute(
            update(_bindings)
            .where(_bindings.c.id == binding_id, _bindings.c.agent_id == agent_id)
            .values(
                status="captured",
                patch_sha256=patch_sha256,
                changed_files=cast(JSON, changed_files),
                detail=cast(JSON, merged),
                updated_at=self.clock.now(),
            )
        )
        return cast(Record, {**current, "status": "captured", "patch_sha256": patch_sha256})

    def omniweave_workspace_detail(self, agent_id: str, binding_id: str, detail: Mapping[str, JSON]) -> None:
        current = self._one(_bindings, agent_id, binding_id)
        merged = {**_json_object(current["detail"]), **dict(detail)}
        self.connection.execute(
            update(_bindings)
            .where(_bindings.c.id == binding_id, _bindings.c.agent_id == agent_id)
            .values(detail=cast(JSON, merged), updated_at=self.clock.now())
        )

    def omniweave_workspace_failed(self, agent_id: str, binding_id: str, error_code: str) -> None:
        current = self._one(_bindings, agent_id, binding_id)
        merged = {**_json_object(current["detail"]), "error_code": error_code}
        self.connection.execute(
            update(_bindings)
            .where(_bindings.c.id == binding_id, _bindings.c.agent_id == agent_id)
            .values(status="failed", detail=cast(JSON, merged), updated_at=self.clock.now())
        )


def workspace_binding_view(binding: Record) -> Record:
    """Public projection of one binding: no host paths, only what the owner panel can show."""
    detail = _json_object(binding.get("detail"))
    view: Record = {
        "mode": binding["mode"],
        "base": binding["base"],
        "baseline": binding["baseline"],
        "status": binding["status"],
        "patch_sha256": binding["patch_sha256"],
        "changed_files": list(cast(list[JSON], binding["changed_files"])),
    }
    if binding["mode"] == "verify":
        applied = detail.get("applied")
        conflicts = detail.get("conflicts")
        if isinstance(applied, list):
            view["applied"] = cast(JSON, applied)
        if isinstance(conflicts, list) and conflicts:
            view["conflicts"] = cast(JSON, conflicts)
    return view


def candidate_view(binding: Record, task_key: str) -> Record:
    detail = _json_object(binding.get("detail"))
    return {
        "task_key": task_key,
        "run_id": binding["task_run_id"],
        "goal_version": binding["goal_version"],
        "baseline": binding["baseline"],
        "base": binding["base"],
        "patch_sha256": binding["patch_sha256"],
        "changed_files": list(cast(list[JSON], binding["changed_files"])),
        "status": binding["status"],
        "truncated": detail.get("truncated") is True,
    }


def patch_candidates(repo: UnitOfWork, agent_id: str, ticket_id: str) -> list[Record]:
    """Captured coding candidates that are still part of the current Ticket family."""
    rows = (
        repo.connection.execute(
            select(_bindings, s.owa_tasks.c.task_key, s.owa_tasks.c.run_id.label("task_run_id"))
            .join(s.owa_tasks, s.owa_tasks.c.id == _bindings.c.task_id)
            .where(
                _bindings.c.agent_id == agent_id,
                _bindings.c.ticket_id == ticket_id,
                _bindings.c.mode == "isolated",
                _bindings.c.status == "captured",
            )
            .order_by(s.owa_tasks.c.task_key)
        )
        .mappings()
        .all()
    )
    return [candidate_view(cast(Record, dict(row)), str(row["task_key"])) for row in rows if row["patch_sha256"]]


def verification_bindings(repo: UnitOfWork, agent_id: str, ticket_id: str) -> list[Record]:
    rows = (
        repo.connection.execute(
            select(_bindings, s.owa_tasks.c.task_key, s.owa_tasks.c.run_id.label("task_run_id"))
            .join(s.owa_tasks, s.owa_tasks.c.id == _bindings.c.task_id)
            .where(
                _bindings.c.agent_id == agent_id,
                _bindings.c.ticket_id == ticket_id,
                _bindings.c.mode == "verify",
            )
            .order_by(_bindings.c.created_at, _bindings.c.id)
        )
        .mappings()
        .all()
    )
    return [cast(Record, dict(row)) for row in rows]
