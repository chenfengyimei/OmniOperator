"""Durable dispatch permits and isolation jobs; validates the authorization generation before dispatch."""

from __future__ import annotations

from typing import cast

from sqlalchemy import func, select, update

from ...application.ports import Record
from ...domain.contracts import BusinessError
from ...domain.execution_isolation import (
    ACTIVE_JOB_STATES,
    CLEANUP_STATES,
    FORMAT_REPORT,
    JOB_STATES,
    OS_ISOLATED,
    TERMINAL_JOB_STATES,
    authorization_record,
    checked_receipt,
    digest,
    environment,
    permit_binding,
    scope_record,
    target_record,
    transition,
)
from . import schema as s
from .repository_base import RepositoryBase

PERMIT_COLUMNS = (
    "id",
    "agent_id",
    "run_id",
    "action_id",
    "tool",
    "environment",
    "arguments_sha256",
    "target",
    "scope",
    "authorization",
    "fingerprint",
    "state",
    "boot_id",
    "created_at",
    "dispatched_at",
    "ended_at",
)
JOB_COLUMNS = (
    "id",
    "agent_id",
    "created_at",
    "permit_id",
    "run_id",
    "action_id",
    "tool",
    "environment",
    "backend",
    "platform",
    "image",
    "target_sha256",
    "container_ref",
    "state",
    "cleanup_required",
    "cleanup_state",
    "cleanup_attempts",
    "resource_hold",
    "scope",
    "receipt",
    "reason_code",
    "boot_id",
    "dispatched_at",
    "ended_at",
    "updated_at",
)
MAX_PENDING_CLEANUP = 100
CAPACITY = 2


def _invalid(code: str, message: str) -> BusinessError:
    return BusinessError(code, message, status=409)


class IsolationRepositories(RepositoryBase):
    # ------------------------------------------------------------- permits

    def _isolation_permit(self, agent_id: str, action_id: str) -> Record | None:
        row = (
            self.connection.execute(
                select(s.isolation_permits).where(
                    s.isolation_permits.c.agent_id == agent_id,
                    s.isolation_permits.c.action_id == action_id,
                )
            )
            .mappings()
            .first()
        )
        return cast(Record, dict(row)) if row else None

    def _owner_id(self) -> str:
        return cast(str, self.connection.execute(select(s.instances.c.owner_id)).scalar_one())

    def isolation_authorization(self, agent_id: str, action_id: str) -> Record:
        """Current authorization generation for one action; never cached by the caller."""
        action = self._one(s.actions, agent_id, action_id)
        run = self._one(s.runs, agent_id, cast(str, action["run_id"]))
        if run["state"] != "running" or action["state"] != "executing":
            raise _invalid("isolation_not_executing", "The isolated action is not authorized for dispatch")
        approval = (
            self.connection.execute(
                select(s.approvals).where(s.approvals.c.agent_id == agent_id, s.approvals.c.action_id == action_id)
            )
            .mappings()
            .first()
        )
        if approval is None or approval["state"] != "approved" or cast(str, approval["expires_at"]) <= self.clock.now():
            raise _invalid("isolation_authorization_changed", "The approved authorization generation is not current")
        settings = self.settings(agent_id)
        if settings["policy_revision"] != action["policy_revision"]:
            raise _invalid("isolation_authorization_changed", "The policy generation changed after approval")
        return authorization_record(
            {
                "policy_revision": settings["policy_revision"],
                "settings_revision": self.connection.execute(
                    select(s.settings.c.revision).where(s.settings.c.agent_id == agent_id)
                ).scalar_one(),
                "approval_id": approval["id"],
                "approval_state": "approved",
                "approval_expires_at": approval["expires_at"],
                "boot_id": self.boot_id,
                "owner_id": self._owner_id(),
            }
        )

    def _isolation_expected_binding(
        self,
        *,
        agent_id: str,
        action_id: str,
        tool: str,
        environment_value: str,
        arguments_sha256: str,
        target: object,
        scope: object,
    ) -> Record:
        action = self._one(s.actions, agent_id, action_id)
        if action["tool"] != tool:
            raise _invalid("isolation_permit_stale", "The isolated operation changed")
        if action["arguments_sha256"] != arguments_sha256:
            raise _invalid("isolation_arguments_changed", "The isolated operation arguments changed")
        return permit_binding(
            agent_id=agent_id,
            run_id=cast(str, action["run_id"]),
            action_id=action_id,
            tool=tool,
            environment_value=environment_value,
            arguments_sha256=arguments_sha256,
            target=target,
            scope=scope,
            authorization=self.isolation_authorization(agent_id, action_id),
        )

    def isolation_permit_begin(
        self,
        agent_id: str,
        run_id: str,
        action_id: str,
        tool: str,
        environment_value: str,
        arguments_sha256: str,
        target: object,
        scope: object,
    ) -> Record:
        """Bind one dispatch; a changed approval, policy, arguments or target invalidates it."""
        if environment(environment_value) != OS_ISOLATED:
            raise _invalid("isolation_environment_changed", "Only OS-isolated operations may request a permit")
        action = self._one(s.actions, agent_id, action_id)
        if action["run_id"] != run_id or action["tool"] != tool:
            raise _invalid("isolation_permit_stale", "The permit does not belong to this operation")
        checked_target, checked_scope = target_record(target), scope_record(scope)
        binding = self._isolation_expected_binding(
            agent_id=agent_id,
            action_id=action_id,
            tool=tool,
            environment_value=environment_value,
            arguments_sha256=arguments_sha256,
            target=checked_target,
            scope=checked_scope,
        )
        existing = self._isolation_permit(agent_id, action_id)
        if existing is not None:
            if existing["fingerprint"] != binding["fingerprint"]:
                raise _invalid("isolation_permit_conflict", "A different dispatch permit already owns this action")
            return cast(Record, {**existing, "binding": binding})
        row = self._record(
            s.isolation_permits,
            {
                "run_id": run_id,
                "action_id": action_id,
                "tool": tool,
                "environment": binding["environment"],
                "arguments_sha256": arguments_sha256,
                "target": binding["target"],
                "scope": binding["scope"],
                "authorization": binding["authorization"],
                "fingerprint": binding["fingerprint"],
                "state": "authorized",
                "boot_id": self.boot_id,
            },
            agent_id,
        )
        self.audit(
            agent_id,
            "isolation.permit.authorized",
            action_id,
            {
                "permit_id": row["id"],
                "environment": binding["environment"],
                "fingerprint": binding["fingerprint"],
                "target_sha256": digest(binding["target"]),
                "scope_environment": scope_record(binding["scope"])["environment"],
            },
        )
        return cast(Record, {**row, "binding": binding})

    def isolation_permit_assert(self, agent_id: str, action_id: str, fingerprint: str) -> Record:
        """Revalidate immediately before dispatch; marks the permit dispatched once."""
        permit = self._isolation_permit(agent_id, action_id)
        if permit is None:
            raise _invalid("isolation_permit_missing", "The isolated action has no dispatch permit")
        if permit["state"] not in {"authorized", "dispatched"}:
            raise _invalid("isolation_permit_stale", "The dispatch permit is no longer authorized")
        if permit["fingerprint"] != fingerprint:
            raise _invalid("isolation_permit_conflict", "The dispatch permit identity changed")
        expected = self._isolation_expected_binding(
            agent_id=agent_id,
            action_id=action_id,
            tool=cast(str, permit["tool"]),
            environment_value=cast(str, permit["environment"]),
            arguments_sha256=cast(str, permit["arguments_sha256"]),
            target=permit["target"],
            scope=permit["scope"],
        )
        if expected["fingerprint"] != permit["fingerprint"]:
            self._isolation_permit_changed(permit, expected)
        if permit["state"] == "dispatched":
            return cast(Record, {**permit, "binding": expected})
        changed = self.connection.execute(
            update(s.isolation_permits)
            .where(
                s.isolation_permits.c.id == permit["id"],
                s.isolation_permits.c.state == "authorized",
                s.isolation_permits.c.fingerprint == fingerprint,
            )
            .values(state="dispatched", dispatched_at=self.clock.now())
        ).rowcount
        if changed != 1:
            raise _invalid("isolation_permit_conflict", "Another dispatch claimed this permit")
        self.audit(
            agent_id,
            "isolation.permit.dispatched",
            action_id,
            {"permit_id": permit["id"], "fingerprint": fingerprint},
        )
        fresh = self._isolation_permit(agent_id, action_id)
        if fresh is None:  # pragma: no cover - the row was just updated in this transaction
            raise _invalid("isolation_permit_missing", "The dispatch permit disappeared")
        return cast(Record, {**fresh, "binding": expected})

    def _isolation_permit_changed(self, permit: Record, expected: Record) -> None:
        for key, code in (
            ("environment", "isolation_environment_changed"),
            ("arguments_sha256", "isolation_arguments_changed"),
            ("target", "isolation_target_changed"),
            ("scope", "isolation_scope_changed"),
            ("authorization", "isolation_authorization_changed"),
        ):
            if permit.get(key) != expected.get(key):
                raise _invalid(code, "The permit no longer matches the current dispatch facts")
        raise _invalid("isolation_permit_stale", "The permit fingerprint changed")

    def isolation_permit_cancel(self, agent_id: str, action_id: str, reason: str) -> Record:
        permit = self._isolation_permit(agent_id, action_id)
        if permit is None:
            raise BusinessError("not_found", "Isolation permit does not exist", status=404)
        if permit["state"] == "dispatched":
            return permit
        self.connection.execute(
            update(s.isolation_permits)
            .where(
                s.isolation_permits.c.agent_id == agent_id,
                s.isolation_permits.c.id == permit["id"],
                s.isolation_permits.c.state == "authorized",
            )
            .values(state="cancelled", ended_at=self.clock.now())
        )
        self.audit(
            agent_id,
            "isolation.permit.cancelled",
            action_id,
            {"permit_id": permit["id"], "reason_code": reason[:80]},
        )
        return cast(Record, {**permit, "state": "cancelled"})

    def isolation_permits(self, agent_id: str, run_id: str = "") -> list[Record]:
        statement = select(s.isolation_permits).where(s.isolation_permits.c.agent_id == agent_id)
        if run_id:
            statement = statement.where(s.isolation_permits.c.run_id == run_id)
        rows = self.connection.execute(statement.order_by(s.isolation_permits.c.created_at)).mappings()
        return [cast(Record, dict(row)) for row in rows]

    # ----------------------------------------------------------------- jobs

    def isolation_job_get(self, agent_id: str, job_id: str) -> Record:
        return self._isolation_job_public(self._one(s.isolation_jobs, agent_id, job_id))

    def _isolation_job_public(self, job: Record) -> Record:
        action = self._one(s.actions, cast(str, job["agent_id"]), cast(str, job["action_id"]))
        head = (
            self.connection.execute(
                select(s.action_review_heads.c.state, s.action_review_heads.c.resolution).where(
                    s.action_review_heads.c.agent_id == job["agent_id"],
                    s.action_review_heads.c.action_id == job["action_id"],
                )
            )
            .mappings()
            .first()
        )
        review: Record = {
            "state": head["state"] if head else "none",
            "resolution": head["resolution"] if head else None,
            "requires_review": action["state"] == "unknown" or action["effect"] == "unknown",
        }
        return cast(
            Record,
            {
                **{key: job[key] for key in JOB_COLUMNS},
                "action_state": action["state"],
                "action_effect": action["effect"],
                "review": review,
            },
        )

    def isolation_jobs(self, agent_id: str, run_id: str = "", limit: int = 50) -> list[Record]:
        statement = select(s.isolation_jobs).where(s.isolation_jobs.c.agent_id == agent_id)
        if run_id:
            self._one(s.runs, agent_id, run_id)
            statement = statement.where(s.isolation_jobs.c.run_id == run_id)
        rows = self.connection.execute(
            statement.order_by(s.isolation_jobs.c.created_at, s.isolation_jobs.c.id).limit(min(100, max(1, limit)))
        ).mappings()
        return [self._isolation_job_public(cast(Record, dict(row))) for row in rows]

    def isolation_job_unavailable(
        self,
        agent_id: str,
        *,
        run_id: str,
        action_id: str,
        tool: str,
        environment_value: str,
        backend: str,
        platform: str,
        image: str,
        reason_code: str,
        scope: object,
    ) -> Record:
        """Record the fail-closed receipt; the original OS-isolation requirement stays visible."""
        now = self.clock.now()
        job = self._record(
            s.isolation_jobs,
            {
                "permit_id": None,
                "run_id": run_id,
                "action_id": action_id,
                "tool": tool,
                "environment": environment(environment_value),
                "backend": backend[:20],
                "platform": platform[:20],
                "image": image[:200],
                "target_sha256": "",
                "container_ref": None,
                "state": "unavailable",
                "cleanup_required": False,
                "cleanup_state": "not_required",
                "cleanup_attempts": 0,
                "resource_hold": False,
                "scope": scope_record(scope),
                "receipt": None,
                "reason_code": reason_code[:80],
                "boot_id": self.boot_id,
                "dispatched_at": None,
                "ended_at": now,
                "updated_at": now,
            },
            agent_id,
        )
        self.audit(
            agent_id,
            "isolation.unavailable",
            action_id,
            {"job_id": job["id"], "reason_code": reason_code[:80], "environment": environment_value},
        )
        return self._isolation_job_public(job)

    def isolation_job_begin(
        self,
        agent_id: str,
        *,
        permit_id: str,
        run_id: str,
        action_id: str,
        tool: str,
        environment_value: str,
        target: Record,
        scope: object,
        backend: str,
        platform: str,
    ) -> Record:
        """Durable dispatch intent before any container exists; recovery can clean by job identity."""
        checked_target = target_record(target)
        now = self.clock.now()
        job = self._record(
            s.isolation_jobs,
            {
                "permit_id": permit_id,
                "run_id": run_id,
                "action_id": action_id,
                "tool": tool,
                "environment": environment(environment_value),
                "backend": backend,
                "platform": platform,
                "image": cast(str, checked_target["image"]),
                "target_sha256": digest(checked_target),
                "container_ref": None,
                "state": "dispatched",
                "cleanup_required": True,
                "cleanup_state": "pending",
                "cleanup_attempts": 0,
                "resource_hold": True,
                "scope": scope_record(scope),
                "receipt": None,
                "reason_code": "",
                "boot_id": self.boot_id,
                "dispatched_at": now,
                "ended_at": None,
                "updated_at": now,
            },
            agent_id,
        )
        self.audit(
            agent_id,
            "isolation.dispatched",
            action_id,
            {
                "job_id": job["id"],
                "permit_id": permit_id,
                "target_sha256": job["target_sha256"],
                "backend": backend,
                "platform": platform,
            },
        )
        return job

    def isolation_job_running(self, agent_id: str, job_id: str, container_ref: str) -> Record:
        job = self._one(s.isolation_jobs, agent_id, job_id)
        transition(cast(str, job["state"]), "running")
        if not 1 <= len(container_ref) <= 200 or "\x00" in container_ref:
            raise BusinessError("isolation_container_invalid", "Container identity is outside its bound", status=422)
        self.connection.execute(
            update(s.isolation_jobs)
            .where(
                s.isolation_jobs.c.agent_id == agent_id,
                s.isolation_jobs.c.id == job_id,
                s.isolation_jobs.c.state == "dispatched",
            )
            .values(state="running", container_ref=container_ref, updated_at=self.clock.now())
        )
        self.audit(agent_id, "isolation.running", cast(str, job["action_id"]), {"job_id": job_id})
        return self._one(s.isolation_jobs, agent_id, job_id)

    def isolation_job_settle(
        self,
        agent_id: str,
        job_id: str,
        *,
        state: str,
        receipt: object | None,
        reason_code: str = "",
        container_ref: str | None = None,
    ) -> Record:
        job = self._one(s.isolation_jobs, agent_id, job_id)
        if state not in JOB_STATES or state == "unavailable":
            raise BusinessError("isolation_job_state_invalid", "Isolation job state is unsupported", status=422)
        transition(cast(str, job["state"]), state)
        stored_receipt = checked_receipt(receipt) if receipt is not None else None
        self.connection.execute(
            update(s.isolation_jobs)
            .where(
                s.isolation_jobs.c.agent_id == agent_id,
                s.isolation_jobs.c.id == job_id,
                s.isolation_jobs.c.state == job["state"],
            )
            .values(
                state=state,
                receipt=stored_receipt,
                reason_code=reason_code[:80],
                container_ref=container_ref or job["container_ref"],
                ended_at=self.clock.now(),
                updated_at=self.clock.now(),
            )
        )
        self.audit(
            agent_id,
            "isolation." + state,
            cast(str, job["action_id"]),
            {
                "job_id": job_id,
                "state": state,
                "exit_code": stored_receipt["exit_code"] if stored_receipt else None,
                "timed_out": stored_receipt["timed_out"] if stored_receipt else None,
                "cancelled": stored_receipt["cancelled"] if stored_receipt else None,
                "reason_code": reason_code[:80],
            },
        )
        return self._one(s.isolation_jobs, agent_id, job_id)

    def isolation_job_cleanup(
        self,
        agent_id: str,
        job_id: str,
        *,
        complete: bool,
        reason_code: str,
        container_ref: str | None = None,
    ) -> Record:
        """Release the resource hold only after cleanup is proven; otherwise keep it."""
        job = self._one(s.isolation_jobs, agent_id, job_id)
        attempts = cast(int, job["cleanup_attempts"]) + 1
        state = "complete" if complete else "failed"
        if state not in CLEANUP_STATES:
            raise BusinessError("isolation_cleanup_state_invalid", "Cleanup state is unsupported", status=422)
        self.connection.execute(
            update(s.isolation_jobs)
            .where(s.isolation_jobs.c.agent_id == agent_id, s.isolation_jobs.c.id == job_id)
            .values(
                cleanup_state=state,
                cleanup_attempts=attempts,
                resource_hold=not complete,
                container_ref=container_ref or job["container_ref"],
                # A successful cleanup keeps the original failure reason; a failed
                # cleanup keeps the cleanup failure so the operator sees both.
                reason_code=(cast(str, job["reason_code"]) or reason_code[:80]) if complete else reason_code[:80],
                updated_at=self.clock.now(),
            )
        )
        self.audit(
            agent_id,
            "isolation.cleanup_" + ("complete" if complete else "pending"),
            cast(str, job["action_id"]),
            {
                "job_id": job_id,
                "attempts": attempts,
                "reason_code": reason_code[:80],
                "resource_hold": not complete,
            },
        )
        return self._one(s.isolation_jobs, agent_id, job_id)

    # --------------------------------------------------------- diagnostics

    def isolation_occupancy(self, agent_id: str = "") -> Record:
        scope = (s.isolation_jobs.c.agent_id == agent_id,) if agent_id else ()
        active = self.connection.execute(
            select(func.count())
            .select_from(s.isolation_jobs)
            .where(*scope, s.isolation_jobs.c.state.in_(tuple(sorted(ACTIVE_JOB_STATES))))
        ).scalar_one()
        holds = self.connection.execute(
            select(func.count()).select_from(s.isolation_jobs).where(*scope, s.isolation_jobs.c.resource_hold.is_(True))
        ).scalar_one()
        pending = self.connection.execute(
            select(func.count())
            .select_from(s.isolation_jobs)
            .where(*scope, s.isolation_jobs.c.cleanup_state.in_(("pending", "failed")))
        ).scalar_one()
        return {
            "active": int(active),
            "holds": int(holds),
            "cleanup_pending": int(pending),
            "capacity": CAPACITY,
        }

    def isolation_run_report(self, agent_id: str, run_id: str) -> Record:
        permits = self.isolation_permits(agent_id, run_id)
        jobs = self.isolation_jobs(agent_id, run_id)
        environments = sorted(
            {str(job["environment"]) for job in jobs} | {str(permit["environment"]) for permit in permits}
        )
        occupancy = {
            "active": sum(1 for job in jobs if job["state"] in ACTIVE_JOB_STATES),
            "holds": sum(1 for job in jobs if job["resource_hold"]),
            "cleanup_pending": sum(1 for job in jobs if job["cleanup_state"] in {"pending", "failed"}),
            "capacity": CAPACITY,
        }
        return {
            "format": FORMAT_REPORT,
            "agent_id": agent_id,
            "run_id": run_id,
            "environment_requirements": environments,
            "permits": permits,
            "jobs": jobs,
            "occupancy": occupancy,
            "cleanup_pending": occupancy["cleanup_pending"],
        }

    def isolation_pending_cleanup(self, limit: int = MAX_PENDING_CLEANUP) -> list[Record]:
        rows = self.connection.execute(
            select(s.isolation_jobs)
            .where(
                s.isolation_jobs.c.cleanup_required.is_(True),
                s.isolation_jobs.c.cleanup_state.in_(("pending", "failed")),
                s.isolation_jobs.c.resource_hold.is_(True),
            )
            .order_by(s.isolation_jobs.c.created_at)
            .limit(min(MAX_PENDING_CLEANUP, max(1, limit)))
        ).mappings()
        return [cast(Record, dict(row)) for row in rows]

    def isolation_unsettled(self) -> list[Record]:
        rows = self.connection.execute(
            select(s.isolation_jobs)
            .where(s.isolation_jobs.c.state.in_(tuple(sorted(ACTIVE_JOB_STATES))))
            .order_by(s.isolation_jobs.c.created_at)
            .limit(MAX_PENDING_CLEANUP)
        ).mappings()
        return [cast(Record, dict(row)) for row in rows]

    def isolation_recover(self) -> Record:
        """A restart cannot prove a container stopped; keep the hold and require real cleanup."""
        now = self.clock.now()
        active = self.isolation_unsettled()
        recovered: list[str] = []
        for job in active:
            changed = self.connection.execute(
                update(s.isolation_jobs)
                .where(
                    s.isolation_jobs.c.agent_id == job["agent_id"],
                    s.isolation_jobs.c.id == job["id"],
                    s.isolation_jobs.c.state.in_(tuple(sorted(ACTIVE_JOB_STATES))),
                )
                .values(
                    state="unknown",
                    cleanup_required=True,
                    cleanup_state="pending",
                    resource_hold=True,
                    reason_code="isolation_process_restarted",
                    ended_at=now,
                    updated_at=now,
                )
            ).rowcount
            if changed == 1:
                recovered.append(cast(str, job["id"]))
                self.audit(
                    cast(str, job["agent_id"]),
                    "isolation.recovered",
                    cast(str, job["action_id"]),
                    {"job_id": job["id"], "reason_code": "isolation_process_restarted", "resource_hold": True},
                )
        cancelled = self.connection.execute(
            update(s.isolation_permits)
            .where(s.isolation_permits.c.state == "authorized")
            .values(state="cancelled", ended_at=now)
        ).rowcount
        return {"recovered_jobs": len(recovered), "cancelled_permits": int(cancelled)}

    def isolation_health(self, agent_id: str = "") -> Record:
        occupancy = self.isolation_occupancy(agent_id)
        scope = (s.isolation_jobs.c.agent_id == agent_id,) if agent_id else ()
        states: dict[str, int] = {}
        for state in self.connection.execute(select(s.isolation_jobs.c.state).where(*scope)).scalars():
            states[str(state)] = states.get(str(state), 0) + 1
        return {
            "ready": True,
            "closing": False,
            "active": occupancy["active"],
            "holds": occupancy["holds"],
            "cleanup_pending": occupancy["cleanup_pending"],
            "capacity": occupancy["capacity"],
            "unavailable": states.get("unavailable", 0),
            "unknown": states.get("unknown", 0),
            "error_code": "",
        }

    @staticmethod
    def isolation_terminal(job: Record) -> bool:
        return cast(str, job["state"]) in TERMINAL_JOB_STATES


__all__ = ["IsolationRepositories", "MAX_PENDING_CLEANUP", "JOB_COLUMNS", "PERMIT_COLUMNS"]
