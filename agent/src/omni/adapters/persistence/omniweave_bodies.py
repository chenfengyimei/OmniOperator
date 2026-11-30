"""Register OmniWeave body endpoints: identity, capabilities, epoch and mount exclusivity."""

from __future__ import annotations

from typing import cast

from sqlalchemy import select, update

from ...application.ports import Record
from ...domain.contracts import BusinessError
from . import schema as s
from .omniweave_authority import mandate
from .omniweave_jobs import JOB_LIVE_STATES, _jobs, goal_fingerprint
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

    def omniweave_body_action_register(
        self, agent_id: str, run_id: str, tool: str, request_key: str, receipt: Record
    ) -> Record:
        """Record an accepted Body dispatch as a managed receipt slot for the Worker task.

        The desktop pipeline owns execution, approval and its own Run; this row only
        carries the pending external receipt so the Worker waits at a safe boundary and
        the mailbox delivers the actual outcome (job receipts mechanism, spec §9/§13).
        """
        captured = mandate(self, agent_id, run_id)
        if captured is None or captured["task_id"] is None:
            raise BusinessError("owa_body_denied", "Body dispatch requires an authorized Worker task", status=403)
        task_id = str(captured["task_id"])
        sha = goal_fingerprint(receipt)
        prior = (
            self.connection.execute(
                select(_jobs).where(
                    _jobs.c.agent_id == agent_id, _jobs.c.task_id == task_id, _jobs.c.request_key == request_key
                )
            )
            .mappings()
            .first()
        )
        if prior is not None:
            job = cast(Record, dict(prior))
            if job["request_sha256"] != sha:
                raise BusinessError("idempotency_conflict", "This key already identifies another Body dispatch")
            return {**job, "duplicate": True}
        desktop_run = str(receipt["run_id"])
        action_id = self.connection.execute(
            select(s.actions.c.id).where(s.actions.c.run_id == desktop_run, s.actions.c.agent_id == agent_id)
        ).scalar_one_or_none()
        self._record(
            _jobs,
            {
                "ticket_id": captured["ticket_id"],
                "task_id": task_id,
                "goal_version": captured["goal_version"],
                "request_key": request_key,
                "request_sha256": sha,
                "tool": tool,
                "arguments": receipt,
                "action_id": action_id,
                "state": "running",
                "deadline_at": str(captured["expires_at"]),
                "resumes": 0,
                "updated_at": self.clock.now(),
                "error_code": "",
            },
            agent_id,
        )
        self.audit(agent_id, "owa_body.dispatch_accepted", request_key, {"run_id": desktop_run})
        row = (
            self.connection.execute(
                select(_jobs).where(
                    _jobs.c.agent_id == agent_id, _jobs.c.task_id == task_id, _jobs.c.request_key == request_key
                )
            )
            .mappings()
            .first()
        )
        return cast(Record, dict(row))

    def omniweave_body_actions_settle(self) -> list[str]:
        """Settle accepted Body dispatches from the desktop action ledger.

        The desktop Run and its action row are the authoritative outcome: an applied or
        failed native result settles the slot, a denial or cancel settles as cancelled,
        an unresolved effect settles as interrupted for the existing review flow. Still
        pending slots wait; a lapsed deadline settles interrupted so the wait stays bounded.
        """
        settled: list[str] = []
        rows = (
            self.connection.execute(
                select(_jobs)
                .where(
                    _jobs.c.run_id.is_(None),
                    _jobs.c.tool.in_(("owa_body_execute", "owa_browser_execute", "owa_android_execute")),
                    _jobs.c.state.in_(JOB_LIVE_STATES),
                )
                .order_by(_jobs.c.created_at, _jobs.c.id)
                .limit(32)
            )
            .mappings()
            .all()
        )
        for row in rows:
            job = cast(Record, dict(row))
            receipt = cast(Record, job["arguments"])
            desktop_run = str(receipt.get("run_id") or "")
            if not desktop_run:
                continue
            run_row = self.connection.execute(
                select(s.runs.c.state, s.runs.c.error_code).where(
                    s.runs.c.id == desktop_run, s.runs.c.agent_id == job["agent_id"]
                )
            )
            run_row = run_row.mappings().first()
            if run_row is None:
                continue
            run, run_error = str(run_row["state"]), str(run_row["error_code"] or "")
            action = (
                self.connection.execute(
                    select(s.actions.c.state, s.actions.c.result).where(s.actions.c.id == job["action_id"])
                )
                .mappings()
                .first()
                if job["action_id"]
                else None
            )
            if action is None:
                # The desktop action row appears with the approved command; bind it on sight.
                action = (
                    self.connection.execute(
                        select(s.actions.c.id, s.actions.c.state, s.actions.c.result).where(
                            s.actions.c.run_id == desktop_run, s.actions.c.agent_id == job["agent_id"]
                        )
                    )
                    .mappings()
                    .first()
                )
                if action is not None:
                    self.connection.execute(
                        update(_jobs)
                        .where(_jobs.c.id == job["id"], _jobs.c.agent_id == job["agent_id"])
                        .values(action_id=str(action["id"]), updated_at=self.clock.now())
                    )
            action_state = str(action["state"]) if action else ""
            result = cast(Record, action["result"]) if action and isinstance(action["result"], dict) else {}
            if action_state in ("", "pending", "approved", "executing") and run in (
                "queued",
                "running",
                "waiting_approval",
                "cancelling",
            ):
                continue
            if run == "cancelled":
                state, error = "cancelled", "owa_job_cancelled"
            elif action_state == "denied" or (run == "failed" and run_error == "approval_denied"):
                state, error = "cancelled", "approval_denied"
            elif action_state == "unknown" or run == "waiting_approval":
                state, error = "interrupted", "owa_job_outcome_unknown"
            elif action_state == "ok" or run == "succeeded":
                state, error = "succeeded", ""
            elif run == "failed" or action_state == "error":
                state, error = "failed", str(result.get("error_code") or run_error or "desktop_action_failed")
            elif str(job["deadline_at"] or "") <= self.clock.now():
                state, error = "interrupted", "owa_job_deadline"
            else:
                continue
            outcome = {
                "status": action_state or str(run),
                "effect": str(result.get("effect") or ""),
                "error_code": error,
                "desktop_run_id": desktop_run,
                "body_id": receipt.get("body_id"),
                "body_epoch": receipt.get("body_epoch"),
            }
            self._job_terminal(job, state, {**outcome, "outcome": state, "error_code": error}, error)
            self.audit(job["agent_id"], "owa_body.dispatch_settled", str(job["id"]), {"state": state, "by": "ledger"})
            settled.append(str(job["id"]))
        return settled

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
