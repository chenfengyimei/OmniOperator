"""Register OmniWeave body endpoints: identity, capabilities, epoch and mount exclusivity."""

from __future__ import annotations

from typing import cast

from sqlalchemy import select, update

from ...application.ports import Record
from ...domain.contracts import BusinessError
from . import schema as s
from .omniweave_authority import mandate
from .repository_base import RepositoryBase

_ENDPOINTS = s.owa_body_endpoints


class OmniWeaveBodyRepositories(RepositoryBase):
    def _body_by_id(self, agent_id: str, body_id: str) -> Record | None:
        row = (
            self.connection.execute(
                select(_ENDPOINTS).where(_ENDPOINTS.c.agent_id == agent_id, _ENDPOINTS.c.body_id == body_id)
            )
            .mappings()
            .first()
        )
        return cast(Record, dict(row)) if row else None

    def _body_view(self, row: Record) -> Record:
        return {
            "body_id": str(row["body_id"]),
            "kind": str(row["kind"]),
            "capability_version": int(str(row["capability_version"])),
            "capabilities": row["capabilities"],
            "physical_scope": str(row["physical_scope"]),
            "writable": bool(row["writable"]),
            "body_epoch": int(str(row["body_epoch"])),
            "online_state": row["online_state"],
            "online_observed_at": row["online_observed_at"],
        }

    def omniweave_body_register(
        self,
        agent_id: str,
        body_id: str,
        kind: str,
        capability_version: int,
        capabilities: Record,
        physical_scope: str,
        writable: bool,
    ) -> Record:
        prior = self._body_by_id(agent_id, body_id)
        if prior is not None:
            view = self._body_view(prior)
            if (
                view["kind"] != kind
                or view["capability_version"] != capability_version
                or view["physical_scope"] != physical_scope
                or view["writable"] != writable
            ):
                raise BusinessError(
                    "owa_body_conflict", "This body identity is registered with another shape", status=409
                )
            return {**view, "duplicate": True}
        if writable:
            held = self.connection.execute(
                select(_ENDPOINTS.c.agent_id).where(
                    _ENDPOINTS.c.physical_scope == physical_scope, _ENDPOINTS.c.writable == 1
                )
            ).first()
            if held is not None:
                raise BusinessError(
                    "owa_body_mount_conflict",
                    "This writable physical resource is already mounted by another control Agent",
                    status=409,
                )
        self._record(
            _ENDPOINTS,
            {
                "body_id": body_id,
                "kind": kind,
                "capability_version": capability_version,
                "capabilities": capabilities,
                "physical_scope": physical_scope,
                "writable": int(writable),
                "body_epoch": 1,
            },
            agent_id,
        )
        self.audit(agent_id, "owa_body.registered", body_id, {"scope": physical_scope, "writable": writable})
        return self._body_view(cast(Record, self._body_by_id(agent_id, body_id)))

    def omniweave_body_gate(self, agent_id: str, run_id: str) -> Record:
        """Pre-dispatch gate for a Worker body call: a live, authorized Worker task whose
        goal is still current (Agent, root Ticket, target version, mandate expiry)."""
        captured = mandate(self, agent_id, run_id)
        if captured is None or captured["task_id"] is None:
            raise BusinessError(
                "owa_body_denied", "Body dispatch is only available inside an authorized Worker task", status=403
            )
        if str(captured["expires_at"]) <= self.clock.now():
            raise BusinessError("owa_mandate_expired", "OmniWeave task authorization expired")
        current = self._job_current_goal_version(agent_id, str(captured["ticket_id"]))
        if int(str(captured["goal_version"])) != current:
            raise BusinessError("owa_goal_superseded", "A newer goal revision superseded this Worker task", status=409)
        return {"goal_version": current, "ticket_id": str(captured["ticket_id"])}

    def omniweave_body_public(self, agent_id: str, body_id: str) -> Record:
        row = self._body_by_id(agent_id, body_id)
        if row is None:
            raise BusinessError("owa_body_missing", "This body endpoint is not registered", status=404)
        return self._body_view(row)

    def omniweave_body_epoch_by_scope(self, agent_id: str, physical_scope: str) -> int | None:
        """Current writable-mount epoch for the normalized resource key, if the agent owns one."""
        row = self.connection.execute(
            select(_ENDPOINTS.c.body_epoch).where(
                _ENDPOINTS.c.agent_id == agent_id,
                _ENDPOINTS.c.physical_scope == physical_scope,
                _ENDPOINTS.c.writable == 1,
            )
        ).first()
        return int(row[0]) if row else None

    def omniweave_body_observe(self, agent_id: str, body_id: str, online_state: str) -> Record:
        """Record one time-limited online observation; staleness is judged by the reader."""
        row = self._body_by_id(agent_id, body_id)
        if row is None:
            raise BusinessError("owa_body_missing", "This body endpoint is not registered", status=404)
        self.connection.execute(
            update(_ENDPOINTS)
            .where(_ENDPOINTS.c.agent_id == agent_id, _ENDPOINTS.c.body_id == body_id)
            .values(online_state=online_state, online_observed_at=self.clock.now())
        )
        self.audit(agent_id, "owa_body.observed", body_id, {"state": online_state})
        return self._body_view(cast(Record, self._body_by_id(agent_id, body_id)))

    def omniweave_body_epoch_advance(self, agent_id: str, body_id: str) -> Record:
        """Close the dispatch gate of the previous body generation; epochs never move backwards."""
        row = self._body_by_id(agent_id, body_id)
        if row is None:
            raise BusinessError("owa_body_missing", "This body endpoint is not registered", status=404)
        self.connection.execute(
            update(_ENDPOINTS)
            .where(_ENDPOINTS.c.agent_id == agent_id, _ENDPOINTS.c.body_id == body_id)
            .values(body_epoch=_ENDPOINTS.c.body_epoch + 1)
        )
        self.audit(agent_id, "owa_body.epoch_advanced", body_id, {})
        return self._body_view(cast(Record, self._body_by_id(agent_id, body_id)))
