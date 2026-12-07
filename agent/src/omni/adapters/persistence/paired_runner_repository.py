"""Persist paired runner machines and the authoritative control-side dispatch ledger.

The control-side database is the only business truth: the remote executor keeps a minimal
dedupe/receipt record of its own. Credential material never enters these rows; only the
host-managed credential reference, its sha256 fingerprint and the rotated generation.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import cast

from sqlalchemy import func, select, update

from ...application.ports import Record
from ...domain.contracts import BusinessError
from ...domain.paired_runner import (
    ACTIVE_DISPATCH_STATES,
    DISPATCH_PENDING,
    DISPATCH_SENT,
    MACHINE_DISCONNECTED,
    MACHINE_PAIRED,
    MACHINE_REVOKED,
    SETTLED_DISPATCH_STATES,
)
from . import schema as s
from .repository_base import RepositoryBase

_MACHINES = s.paired_runner_machines
_DISPATCHES = s.paired_runner_dispatches


class PairedRunnerRepositories(RepositoryBase):
    # ------------------------------------------------------------------ helpers

    def _machine_row(self, agent_id: str, machine_id: str) -> Record | None:
        row = (
            self.connection.execute(
                select(_MACHINES).where(_MACHINES.c.agent_id == agent_id, _MACHINES.c.machine_id == machine_id)
            )
            .mappings()
            .first()
        )
        return cast(Record, dict(row)) if row is not None else None

    def _machine_view(self, row: Record) -> Record:
        """Owner view: the credential reference is a host-managed name, never a secret."""
        return {
            "machine_id": str(row["machine_id"]),
            "name": str(row["name"]),
            "endpoint": str(row["endpoint"]),
            "credential_reference": str(row["credential_reference"]),
            "credential_sha256": str(row["credential_sha256"]),
            "credential_generation": int(str(row["credential_generation"])),
            "pairing_epoch": int(str(row["pairing_epoch"])),
            "state": str(row["state"]),
            "control_identity": str(row["control_identity"]),
            "capabilities": row["capabilities"],
            "capabilities_sha256": str(row["capabilities_sha256"]),
            "platform": str(row["platform"]),
            "last_seen_at": row["last_seen_at"],
            "revision": int(str(row["revision"])),
            "created_at": str(row["created_at"]),
            "updated_at": str(row["updated_at"]),
        }

    def _dispatch_view(self, row: Record) -> Record:
        return {
            "dispatch_id": str(row["id"]),
            "machine_id": str(row["machine_id"]),
            "pairing_epoch": int(str(row["pairing_epoch"])),
            "action_id": str(row["action_id"]),
            "run_id": str(row["run_id"]),
            "request_sha256": str(row["request_sha256"]),
            "operation": str(row["operation"]),
            "repo_key": str(row["repo_key"]),
            "state": str(row["state"]),
            "fence": int(str(row["fence"])),
            "lease_token": str(row["lease_token"]),
            "deadline_at": str(row["deadline_at"]),
            "attempts": int(str(row["attempts"])),
            "receipt": row["receipt"],
            "receipt_sha256": row["receipt_sha256"],
            "artifacts": row["artifacts"],
            "baseline": row["baseline"],
            "reconciled_at": row["reconciled_at"],
            "error_code": str(row["error_code"]),
            "created_at": str(row["created_at"]),
            "updated_at": str(row["updated_at"]),
        }

    def _dispatch_row(self, agent_id: str, dispatch_id: str) -> Record:
        row = (
            self.connection.execute(
                select(_DISPATCHES).where(_DISPATCHES.c.id == dispatch_id, _DISPATCHES.c.agent_id == agent_id)
            )
            .mappings()
            .first()
        )
        if row is None:
            raise BusinessError("paired_runner_dispatch_missing", "Unknown paired-runner dispatch", status=404)
        return cast(Record, dict(row))

    # ----------------------------------------------------------------- machines

    def paired_runner_machine(self, agent_id: str, machine_id: str) -> Record | None:
        row = self._machine_row(agent_id, machine_id)
        return self._machine_view(row) if row is not None else None

    def paired_runner_machines(self, agent_id: str) -> list[Record]:
        rows = (
            self.connection.execute(
                select(_MACHINES)
                .where(_MACHINES.c.agent_id == agent_id)
                .order_by(_MACHINES.c.created_at, _MACHINES.c.id)
            )
            .mappings()
            .all()
        )
        return [self._machine_view(cast(Record, dict(row))) for row in rows]

    def paired_runner_machine_put(
        self,
        agent_id: str,
        *,
        machine_id: str,
        name: str,
        endpoint: str,
        credential_reference: str,
        credential_sha256: str,
        control_identity: str,
        capabilities: Mapping[str, object],
        capabilities_sha256: str,
        platform: str,
        now: str,
    ) -> Record:
        """Insert a new pairing or reconnect a disconnected one; revoked rows stay terminal."""
        prior = self._machine_row(agent_id, machine_id)
        if prior is not None:
            view = self._machine_view(prior)
            if view["state"] == MACHINE_PAIRED:
                raise BusinessError(
                    "paired_runner_already_paired",
                    "This machine is already paired; disconnect or revoke it first",
                    status=409,
                )
            if view["state"] == MACHINE_REVOKED:
                raise BusinessError(
                    "paired_runner_revoked",
                    "A revoked pairing is terminal; remove the record before pairing this machine again",
                    status=409,
                )
            self.connection.execute(
                update(_MACHINES)
                .where(_MACHINES.c.id == prior["id"], _MACHINES.c.agent_id == agent_id)
                .values(
                    name=name,
                    endpoint=endpoint,
                    credential_reference=credential_reference,
                    credential_sha256=credential_sha256,
                    pairing_epoch=view["pairing_epoch"] + 1,
                    state=MACHINE_PAIRED,
                    control_identity=control_identity,
                    capabilities=dict(capabilities),
                    capabilities_sha256=capabilities_sha256,
                    platform=platform,
                    last_seen_at=now,
                    revision=view["revision"] + 1,
                    updated_at=now,
                )
            )
            self.audit(agent_id, "paired_runner.reconnected", machine_id, {"epoch": view["pairing_epoch"] + 1})
            return self._machine_view(cast(Record, self._machine_row(agent_id, machine_id)))
        self._record(
            _MACHINES,
            {
                "machine_id": machine_id,
                "name": name,
                "endpoint": endpoint,
                "credential_reference": credential_reference,
                "credential_sha256": credential_sha256,
                "credential_generation": 1,
                "pairing_epoch": 1,
                "state": MACHINE_PAIRED,
                "control_identity": control_identity,
                "capabilities": dict(capabilities),
                "capabilities_sha256": capabilities_sha256,
                "platform": platform,
                "last_seen_at": now,
                "revision": 1,
                "updated_at": now,
            },
            agent_id,
        )
        self.audit(agent_id, "paired_runner.paired", machine_id, {"capabilities_sha256": capabilities_sha256})
        return self._machine_view(cast(Record, self._machine_row(agent_id, machine_id)))

    def paired_runner_machine_rotate(
        self,
        agent_id: str,
        machine_id: str,
        *,
        credential_reference: str,
        credential_sha256: str,
        capabilities: Mapping[str, object],
        capabilities_sha256: str,
        platform: str,
        now: str,
    ) -> Record:
        """Record a successful credential rotation; the previous generation closes at once."""
        row = self._machine_row(agent_id, machine_id)
        if row is None:
            raise BusinessError("paired_runner_machine_missing", "Unknown paired machine", status=404)
        view = self._machine_view(row)
        if view["state"] != MACHINE_PAIRED:
            raise BusinessError(
                "paired_runner_machine_not_paired", "Only a paired machine can rotate credentials", status=409
            )
        self.connection.execute(
            update(_MACHINES)
            .where(_MACHINES.c.id == row["id"], _MACHINES.c.agent_id == agent_id)
            .values(
                credential_reference=credential_reference,
                credential_sha256=credential_sha256,
                credential_generation=view["credential_generation"] + 1,
                pairing_epoch=view["pairing_epoch"] + 1,
                capabilities=dict(capabilities),
                capabilities_sha256=capabilities_sha256,
                platform=platform,
                last_seen_at=now,
                revision=view["revision"] + 1,
                updated_at=now,
            )
        )
        self.audit(
            agent_id,
            "paired_runner.rotated",
            machine_id,
            {"generation": view["credential_generation"] + 1, "epoch": view["pairing_epoch"] + 1},
        )
        return self._machine_view(cast(Record, self._machine_row(agent_id, machine_id)))

    def paired_runner_machine_disconnect(self, agent_id: str, machine_id: str, *, now: str) -> Record:
        return self._machine_transition(agent_id, machine_id, target=MACHINE_DISCONNECTED, now=now)

    def paired_runner_machine_revoke(self, agent_id: str, machine_id: str, *, now: str) -> Record:
        return self._machine_transition(agent_id, machine_id, target=MACHINE_REVOKED, now=now)

    def _machine_transition(self, agent_id: str, machine_id: str, *, target: str, now: str) -> Record:
        row = self._machine_row(agent_id, machine_id)
        if row is None:
            raise BusinessError("paired_runner_machine_missing", "Unknown paired machine", status=404)
        view = self._machine_view(row)
        if view["state"] == MACHINE_REVOKED:
            if target == MACHINE_REVOKED:
                return view
            raise BusinessError("paired_runner_revoked", "A revoked pairing is terminal", status=409)
        if view["state"] == target:
            return view
        if target == MACHINE_DISCONNECTED and view["state"] != MACHINE_PAIRED:
            raise BusinessError("paired_runner_machine_not_paired", "Only a paired machine can disconnect", status=409)
        self.connection.execute(
            update(_MACHINES)
            .where(_MACHINES.c.id == row["id"], _MACHINES.c.agent_id == agent_id)
            .values(
                state=target,
                pairing_epoch=view["pairing_epoch"] + 1,
                revision=view["revision"] + 1,
                updated_at=now,
            )
        )
        self.audit(agent_id, f"paired_runner.{target}", machine_id, {"epoch": view["pairing_epoch"] + 1})
        return self._machine_view(cast(Record, self._machine_row(agent_id, machine_id)))

    def paired_runner_machine_remove(self, agent_id: str, machine_id: str) -> None:
        """Remove a terminal pairing record; audit keeps the history of the pairing itself."""
        row = self._machine_row(agent_id, machine_id)
        if row is None:
            raise BusinessError("paired_runner_machine_missing", "Unknown paired machine", status=404)
        view = self._machine_view(row)
        if view["state"] == MACHINE_PAIRED:
            raise BusinessError(
                "paired_runner_machine_paired",
                "Disconnect or revoke the machine before removing the record",
                status=409,
            )
        if self.connection.execute(
            select(func.count())
            .select_from(_DISPATCHES)
            .where(
                _DISPATCHES.c.agent_id == agent_id,
                _DISPATCHES.c.machine_id == machine_id,
                _DISPATCHES.c.state.in_(tuple(ACTIVE_DISPATCH_STATES)),
            )
        ).scalar_one():
            raise BusinessError(
                "paired_runner_dispatch_active", "An unsettled dispatch still owns this machine", status=409
            )
        self.connection.execute(
            update(_MACHINES)
            .where(_MACHINES.c.id == row["id"], _MACHINES.c.agent_id == agent_id)
            .values(state=MACHINE_REVOKED, revision=view["revision"] + 1, updated_at=self.clock.now())
        )
        self.connection.execute(_MACHINES.delete().where(_MACHINES.c.id == row["id"], _MACHINES.c.agent_id == agent_id))
        self.audit(agent_id, "paired_runner.removed", machine_id, {"name": view["name"]})

    def paired_runner_machine_observe(self, agent_id: str, machine_id: str, *, now: str) -> None:
        self.connection.execute(
            update(_MACHINES)
            .where(_MACHINES.c.agent_id == agent_id, _MACHINES.c.machine_id == machine_id)
            .values(last_seen_at=now)
        )

    # ---------------------------------------------------------------- dispatches

    def paired_runner_next_fence(self, agent_id: str, machine_id: str) -> int:
        value = self.connection.execute(
            select(func.max(_DISPATCHES.c.fence)).where(
                _DISPATCHES.c.agent_id == agent_id, _DISPATCHES.c.machine_id == machine_id
            )
        ).scalar_one_or_none()
        return int(value or 0) + 1

    def paired_runner_live_dispatch(self, agent_id: str, machine_id: str) -> Record | None:
        row = (
            self.connection.execute(
                select(_DISPATCHES)
                .where(
                    _DISPATCHES.c.agent_id == agent_id,
                    _DISPATCHES.c.machine_id == machine_id,
                    _DISPATCHES.c.state.in_(tuple(ACTIVE_DISPATCH_STATES)),
                )
                .order_by(_DISPATCHES.c.created_at, _DISPATCHES.c.id)
                .limit(1)
            )
            .mappings()
            .first()
        )
        return self._dispatch_view(cast(Record, dict(row))) if row is not None else None

    def paired_runner_dispatch_begin(
        self,
        agent_id: str,
        *,
        dispatch_id: str,
        machine_id: str,
        pairing_epoch: int,
        action_id: str,
        run_id: str,
        request_sha256: str,
        operation: str,
        repo_key: str,
        fence: int,
        lease_token: str,
        deadline_at: str,
        request: Mapping[str, object],
        now: str,
    ) -> Record:
        """One dispatch per action; a retried action with its recorded envelope replays."""
        prior = (
            self.connection.execute(
                select(_DISPATCHES).where(_DISPATCHES.c.agent_id == agent_id, _DISPATCHES.c.action_id == action_id)
            )
            .mappings()
            .first()
        )
        if prior is not None:
            row = cast(Record, dict(prior))
            if str(row["request_sha256"]) != request_sha256:
                raise BusinessError("idempotency_conflict", "This action already identifies another runner dispatch")
            return {**self._dispatch_view(row), "dispatch_id": str(row["id"]), "duplicate": True}
        prior_id = self.connection.execute(
            select(_DISPATCHES.c.action_id).where(_DISPATCHES.c.id == dispatch_id, _DISPATCHES.c.agent_id == agent_id)
        ).scalar_one_or_none()
        if prior_id is not None:
            raise BusinessError("idempotency_conflict", "This dispatch identity already answers another action")
        self._record(
            _DISPATCHES,
            {
                "id": dispatch_id,
                "machine_id": machine_id,
                "pairing_epoch": pairing_epoch,
                "action_id": action_id,
                "run_id": run_id,
                "request_sha256": request_sha256,
                "operation": operation,
                "repo_key": repo_key,
                "state": DISPATCH_PENDING,
                "fence": fence,
                "lease_token": lease_token,
                "deadline_at": deadline_at,
                "attempts": 1,
                "request": dict(request),
                "receipt": None,
                "receipt_sha256": None,
                "artifacts": [],
                "baseline": None,
                "reconciled_at": None,
                "error_code": "",
                "updated_at": now,
            },
            agent_id,
        )
        self.audit(
            agent_id,
            "paired_runner.dispatch_queued",
            dispatch_id,
            {"machine_id": machine_id, "operation": operation, "action_id": action_id},
        )
        return self._dispatch_view(self._dispatch_row(agent_id, dispatch_id))

    def paired_runner_dispatch(self, agent_id: str, dispatch_id: str) -> Record | None:
        row = (
            self.connection.execute(
                select(_DISPATCHES).where(_DISPATCHES.c.id == dispatch_id, _DISPATCHES.c.agent_id == agent_id)
            )
            .mappings()
            .first()
        )
        return self._dispatch_view(cast(Record, dict(row))) if row is not None else None

    def paired_runner_dispatch_envelope(self, agent_id: str, dispatch_id: str) -> Record | None:
        """The exact signed envelope recorded for one dispatch (retry/replay input only)."""
        row = (
            self.connection.execute(
                select(_DISPATCHES.c.request).where(_DISPATCHES.c.id == dispatch_id, _DISPATCHES.c.agent_id == agent_id)
            )
            .mappings()
            .first()
        )
        return cast(Record, dict(row["request"])) if row is not None and isinstance(row["request"], dict) else None

    def paired_runner_dispatches_for_run(self, agent_id: str, run_id: str) -> list[Record]:
        rows = (
            self.connection.execute(
                select(_DISPATCHES)
                .where(_DISPATCHES.c.agent_id == agent_id, _DISPATCHES.c.run_id == run_id)
                .order_by(_DISPATCHES.c.created_at, _DISPATCHES.c.id)
            )
            .mappings()
            .all()
        )
        return [self._dispatch_view(cast(Record, dict(row))) for row in rows]

    def paired_runner_dispatch_page(self, agent_id: str, after: int = 0, limit: int = 50) -> list[Record]:
        rows = (
            self.connection.execute(
                select(_DISPATCHES)
                .where(_DISPATCHES.c.agent_id == agent_id)
                .order_by(_DISPATCHES.c.created_at, _DISPATCHES.c.id)
                .offset(max(0, after))
                .limit(min(100, max(1, limit)))
            )
            .mappings()
            .all()
        )
        return [self._dispatch_view(cast(Record, dict(row))) for row in rows]

    def paired_runner_dispatch_sent(self, agent_id: str, dispatch_id: str, *, now: str) -> Record:
        """CAS pending/sent -> sent with the attempt count advancing; replay keeps the envelope."""
        row = self._dispatch_row(agent_id, dispatch_id)
        view = self._dispatch_view(row)
        if view["state"] in SETTLED_DISPATCH_STATES:
            raise BusinessError("paired_runner_dispatch_settled", "A settled dispatch cannot be resent", status=409)
        self.connection.execute(
            update(_DISPATCHES)
            .where(_DISPATCHES.c.id == dispatch_id, _DISPATCHES.c.agent_id == agent_id)
            .values(
                state=DISPATCH_SENT,
                attempts=view["attempts"] + 1 if view["state"] == DISPATCH_SENT else view["attempts"],
                updated_at=now,
            )
        )
        return self._dispatch_row(agent_id, dispatch_id)

    def paired_runner_dispatch_settle(
        self,
        agent_id: str,
        dispatch_id: str,
        *,
        state: str,
        receipt: Mapping[str, object] | None,
        receipt_sha256: str | None,
        artifacts: list[Mapping[str, object]],
        baseline: Mapping[str, object] | None,
        error_code: str,
        reconciled: bool,
        now: str,
    ) -> Record:
        row = self._dispatch_row(agent_id, dispatch_id)
        view = self._dispatch_view(row)
        if view["state"] in SETTLED_DISPATCH_STATES:
            # A late duplicate receipt never rewrites the first terminal outcome.
            if view["receipt_sha256"] and receipt_sha256 and view["receipt_sha256"] != receipt_sha256:
                raise BusinessError(
                    "paired_runner_receipt_conflict", "A dispatch already settled with another receipt", status=409
                )
            return view
        self.connection.execute(
            update(_DISPATCHES)
            .where(_DISPATCHES.c.id == dispatch_id, _DISPATCHES.c.agent_id == agent_id)
            .values(
                state=state,
                receipt=dict(receipt) if receipt is not None else None,
                receipt_sha256=receipt_sha256,
                artifacts=[dict(item) for item in artifacts],
                baseline=dict(baseline) if baseline is not None else None,
                error_code=error_code[:80],
                reconciled_at=now if reconciled else view["reconciled_at"],
                updated_at=now,
            )
        )
        self.audit(
            agent_id,
            "paired_runner.dispatch_settled",
            dispatch_id,
            {"state": state, "reconciled": reconciled, "error_code": error_code[:80]},
        )
        return self._dispatch_view(self._dispatch_row(agent_id, dispatch_id))

    def paired_runner_dispatch_unknown(self, agent_id: str, dispatch_id: str, *, error_code: str, now: str) -> Record:
        """Record an unconfirmed external effect; only reconciliation or a new action may move it."""
        return self.paired_runner_dispatch_settle(
            agent_id,
            dispatch_id,
            state="unknown",
            receipt=None,
            receipt_sha256=None,
            artifacts=[],
            baseline=None,
            error_code=error_code,
            reconciled=False,
            now=now,
        )

    def paired_runner_dispatch_reset(self, agent_id: str, dispatch_id: str, *, now: str) -> Record:
        """A proven ``not_seen`` answer re-opens the same envelope for one safe retry."""
        row = self._dispatch_row(agent_id, dispatch_id)
        view = self._dispatch_view(row)
        if view["state"] != DISPATCH_SENT:
            raise BusinessError("paired_runner_dispatch_not_sent", "Only a sent dispatch can be retried", status=409)
        self.connection.execute(
            update(_DISPATCHES)
            .where(_DISPATCHES.c.id == dispatch_id, _DISPATCHES.c.agent_id == agent_id)
            .values(state=DISPATCH_PENDING, attempts=view["attempts"] + 1, error_code="", updated_at=now)
        )
        self.audit(agent_id, "paired_runner.dispatch_reopened", dispatch_id, {})
        return self._dispatch_view(self._dispatch_row(agent_id, dispatch_id))

    def paired_runner_dispatch_reconciled(
        self, agent_id: str, dispatch_id: str, *, state: str, error_code: str, now: str
    ) -> Record:
        """Reconcile without a new external write: the original receipt or a confirmed unknown."""
        row = self._dispatch_row(agent_id, dispatch_id)
        view = self._dispatch_view(row)
        if view["state"] in SETTLED_DISPATCH_STATES:
            return view
        self.connection.execute(
            update(_DISPATCHES)
            .where(_DISPATCHES.c.id == dispatch_id, _DISPATCHES.c.agent_id == agent_id)
            .values(
                state=state,
                error_code=error_code[:80],
                reconciled_at=now,
                updated_at=now,
            )
        )
        self.audit(
            agent_id, "paired_runner.dispatch_reconciled", dispatch_id, {"state": state, "error_code": error_code[:80]}
        )
        return self._dispatch_view(self._dispatch_row(agent_id, dispatch_id))

    def paired_runner_unsettled(self) -> list[Record]:
        """Startup reconciliation candidates: sent/pending rows authored by an earlier boot."""
        rows = (
            self.connection.execute(
                select(_DISPATCHES)
                .where(_DISPATCHES.c.state.in_(tuple(ACTIVE_DISPATCH_STATES)))
                .order_by(_DISPATCHES.c.created_at, _DISPATCHES.c.id)
            )
            .mappings()
            .all()
        )
        return [self._dispatch_view(cast(Record, dict(row))) for row in rows]

    def paired_runner_run_active(self, agent_id: str, run_id: str) -> int:
        return int(
            self.connection.execute(
                select(func.count())
                .select_from(_DISPATCHES)
                .where(
                    _DISPATCHES.c.agent_id == agent_id,
                    _DISPATCHES.c.run_id == run_id,
                    _DISPATCHES.c.state.in_(tuple(ACTIVE_DISPATCH_STATES)),
                )
            ).scalar_one()
        )

    def paired_runner_run_unresolved(self, agent_id: str, run_id: str) -> int:
        return int(
            self.connection.execute(
                select(func.count())
                .select_from(_DISPATCHES)
                .where(
                    _DISPATCHES.c.agent_id == agent_id,
                    _DISPATCHES.c.run_id == run_id,
                    _DISPATCHES.c.state.in_(("sent", "unknown")),
                )
            ).scalar_one()
        )
