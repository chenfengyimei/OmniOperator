"""Paired remote runner use case: owner pairing, signed dispatch, receipts and reconciliation.

The control side is authoritative: the V2 action ledger binds the owner approval, this
service records one dispatch per action and keeps the only business outcome, while the
remote executor keeps a minimal dedupe/receipt record. Pairing secrets stay in the
host-managed credential store; the model only ever receives capability references.

Disconnect rule (spec §13): before re-dispatching anything, ask the executor about the
original action. ``not_seen`` proves no external write and the same envelope may be sent
again; a completed record returns its original receipt; an unprovable state becomes
``unknown`` and enters the existing action-review flow. Reusing one action id can never
repeat an external write because the executor answers duplicates from its own record.
"""

from __future__ import annotations

import hashlib
import secrets
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from typing import cast

from ..domain.contracts import (
    JSON,
    ActionResult,
    BusinessError,
    Effect,
    InvocationContext,
    Outcome,
    ToolSpec,
)
from ..domain.paired_runner import (
    DISPATCH_FAILED,
    DISPATCH_PENDING,
    DISPATCH_SENT,
    DISPATCH_SUCCEEDED,
    DISPATCH_UNKNOWN,
    FORMAT_RECEIPT,
    MACHINE_PAIRED,
    MACHINE_REVOKED,
    MAX_DEADLINE_S,
    OS_ISOLATED,
    REMOTE_COMPLETED,
    REMOTE_NOT_SEEN,
    REMOTE_RUNNING,
    SETTLED_DISPATCH_STATES,
    TRUSTED_HOST,
    dispatch_body,
    fresh_enough,
    now_text,
    pair_request_body,
    rotate_body,
    signed,
    status_request_body,
    validate_capabilities,
    validate_endpoint,
    validate_identity,
    validate_name,
    validate_pair_response,
    validate_receipt,
    validate_remote_status,
    validate_secret,
    verify_signed,
)
from .ports import AsyncSecretPort, Clock, DatabasePort, Ids, PairedRunnerTransportPort, Record

TOOL_REMOTE_EXECUTE = "remote_runner_execute"
TOOL_REMOTE_STATUS = "remote_runner_status"
PAIR_TIMEOUT_S = 15.0
TRANSPORT_SLACK_S = 5.0

REMOTE_RUNNER_EXECUTE = ToolSpec(
    TOOL_REMOTE_EXECUTE,
    "Execute one engineering operation on an owner-paired remote machine through its signed "
    "executor: choose a registered runner id, repository capability key and operation "
    "(repo_status, repo_check, repo_diff, repo_apply_patch). The owner approves the action; "
    "credentials and pairing secrets stay with the host and are never returned. Receipts "
    "carry repository baselines, bounded logs and patch artifacts by sha256 fingerprint. "
    "A connection loss is reported as an unknown outcome with the dispatch id; reconcile it "
    "instead of repeating the write.",
    {
        "type": "object",
        "properties": {
            "runner_id": {"type": "string", "minLength": 1, "maxLength": 80},
            "repo_key": {"type": "string", "minLength": 1, "maxLength": 64},
            "operation": {
                "type": "string",
                "enum": ["repo_status", "repo_check", "repo_diff", "repo_apply_patch"],
            },
            "arguments": {"type": "object"},
            "isolation": {"type": "string", "enum": [TRUSTED_HOST, OS_ISOLATED]},
            "deadline_seconds": {"type": "integer", "minimum": 1, "maximum": MAX_DEADLINE_S},
        },
        "required": ["runner_id", "repo_key", "operation", "arguments"],
        "additionalProperties": False,
    },
    writes=True,
    timeout_s=620,
    resource="paired-runner",
)

REMOTE_RUNNER_STATUS = ToolSpec(
    TOOL_REMOTE_STATUS,
    "List owner-paired remote machines as capability references only: runner id, name, state, "
    "registered repository keys, allowed engineering operations and isolation tiers. Never "
    "returns endpoints, credential references or secrets.",
    {"type": "object", "properties": {}, "additionalProperties": False},
    resource="paired-runner",
)


def control_identity(instance_home: str) -> str:
    """Stable non-secret identity of this control instance, bound to its V2 home."""
    return hashlib.sha256(("omni-paired-runner-control/1:" + instance_home).encode("utf-8")).hexdigest()[:40]


def _deadline(now: str, seconds: int) -> str:
    moment = datetime.fromisoformat(now) + timedelta(seconds=seconds)
    return moment.astimezone(UTC).isoformat()


def _remaining(deadline_at: str, now: str) -> float:
    try:
        return (datetime.fromisoformat(deadline_at) - datetime.fromisoformat(now)).total_seconds()
    except ValueError:
        return 0.0


def _machine_reference(row: Mapping[str, object]) -> Record:
    """Model-facing capability reference: no endpoint, credential name or fingerprint."""
    capabilities = cast(Mapping[str, object], row["capabilities"])
    return cast(
        Record,
        {
            "runner_id": row["machine_id"],
            "name": row["name"],
            "state": row["state"],
            "platform": row["platform"],
            "operations": capabilities.get("operations", []),
            "isolation_tiers": capabilities.get("isolation_tiers", []),
            "repos": capabilities.get("repos", []),
            "capabilities_sha256": row["capabilities_sha256"],
            "last_seen_at": row["last_seen_at"],
        },
    )


class PairedRunnerService:
    def __init__(
        self,
        database: DatabasePort,
        clock: Clock,
        ids: Ids,
        secrets_store: AsyncSecretPort,
        transport: PairedRunnerTransportPort,
        *,
        control_identity: str,
        redact: Callable[[str], str],
        accepting: Callable[[], bool] | None = None,
    ) -> None:
        self._db, self._clock, self._ids = database, clock, ids
        self._secrets = secrets_store
        self._transport = transport
        self._control_identity = validate_identity(control_identity, field="control_identity")
        self._redact = redact
        self._accepting = accepting
        self._closing = False

    # --------------------------------------------------------------- lifecycle

    async def start(self) -> None:
        """Settle dispatches whose paired machine was withdrawn while this boot was down."""
        pending = await self._db.read(lambda u: u.paired_runner_unsettled())
        for row in pending:
            if str(row["state"]) != DISPATCH_SENT:
                continue
            machine = await self._db.read(
                lambda u: u.paired_runner_machine(str(row["agent_id"]), str(row["machine_id"]))
            )
            if machine is None or machine["state"] != MACHINE_PAIRED:
                await self._db.write(
                    lambda u, row=row: u.paired_runner_dispatch_unknown(
                        str(row["agent_id"]),
                        str(row["dispatch_id"]),
                        error_code="paired_runner_machine_unavailable",
                        now=self._clock.now(),
                    )
                )

    def stop_accepting(self) -> None:
        self._closing = True

    def health(self) -> Record:
        return {"closing": self._closing, "control_identity": self._control_identity}

    def quiescent(self) -> bool:
        return True

    async def close(self, timeout_s: float = 5) -> bool:
        self.stop_accepting()
        return await self._transport.close(timeout_s)

    # ------------------------------------------------------------- owner: pairing

    async def machines(self, agent_id: str) -> list[Record]:
        return await self._db.read(lambda u: u.paired_runner_machines(agent_id))

    async def machine(self, agent_id: str, machine_id: str) -> Record:
        view = await self._db.read(lambda u: u.paired_runner_machine(agent_id, machine_id))
        if view is None:
            raise BusinessError("paired_runner_machine_missing", "Unknown paired machine", status=404)
        return view

    async def _credential(self, reference: str) -> str:
        """Read one host-managed pairing secret; the reference must be owner-registered."""
        await self._db.read(lambda u: u.credential_authorize(reference))
        value = await self._secrets.get(reference)
        if value is None:
            raise BusinessError(
                "paired_runner_credential_missing",
                "The host-managed pairing credential has no stored value",
                status=409,
            )
        return validate_secret(value)

    async def pair(self, agent_id: str, request: Mapping[str, object]) -> Record:
        machine_id = validate_identity(request.get("machine_id"))
        name = validate_name(request.get("name"))
        endpoint = validate_endpoint(request.get("endpoint"))
        credential_reference = str(request.get("credential_reference") or "")
        prior = await self._db.read(lambda u: u.paired_runner_machine(agent_id, machine_id))
        epoch = 1
        if prior is not None:
            if prior["state"] == MACHINE_REVOKED:
                raise BusinessError(
                    "paired_runner_revoked",
                    "A revoked pairing is terminal; remove the record before pairing this machine again",
                    status=409,
                )
            if prior["state"] == MACHINE_PAIRED:
                raise BusinessError(
                    "paired_runner_already_paired",
                    "This machine is already paired; disconnect or revoke it first",
                    status=409,
                )
            epoch = int(prior["pairing_epoch"]) + 1
        secret = await self._credential(credential_reference)
        challenge = secrets.token_hex(32)
        body = pair_request_body(
            machine_id,
            self._control_identity,
            challenge,
            epoch,
            self._clock.now(),
            secrets.token_hex(16),
        )
        status, response = await self._post(endpoint + "/v1/pair", signed(secret, body), PAIR_TIMEOUT_S)
        if status != 200:
            raise self._transport_error(response, status, "pairing")
        verify_signed(secret, response)
        declared = validate_capabilities(response.get("capabilities"))
        checked = validate_pair_response(
            response,
            machine_id=machine_id,
            control_challenge=challenge,
            capabilities=declared,
        )
        now = self._clock.now()
        view = await self._db.write(
            lambda u: u.paired_runner_machine_put(
                agent_id,
                machine_id=machine_id,
                name=name,
                endpoint=endpoint,
                credential_reference=credential_reference,
                credential_sha256=hashlib.sha256(secret.encode("utf-8")).hexdigest(),
                control_identity=self._control_identity,
                capabilities=cast(Mapping[str, object], checked["capabilities"]),
                capabilities_sha256=cast(str, checked["capabilities_sha256"]),
                platform=cast(str, checked["platform"]),
                now=now,
            )
        )
        return {**view, "paired": True, "missing": []}

    async def refresh(self, agent_id: str, machine_id: str) -> Record:
        """Re-run the mutual handshake with the stored generation to refresh capabilities."""
        machine = await self.machine(agent_id, machine_id)
        if machine["state"] != MACHINE_PAIRED:
            raise BusinessError("paired_runner_machine_not_paired", "Machine is not paired", status=409)
        secret = await self._credential(str(machine["credential_reference"]))
        if hashlib.sha256(secret.encode("utf-8")).hexdigest() != machine["credential_sha256"]:
            raise BusinessError(
                "paired_runner_credential_changed",
                "The host-managed pairing credential changed; rotate or re-pair this machine",
                status=409,
            )
        challenge = secrets.token_hex(32)
        body = pair_request_body(
            machine_id,
            self._control_identity,
            challenge,
            int(machine["pairing_epoch"]),
            self._clock.now(),
            secrets.token_hex(16),
        )
        status, response = await self._post(str(machine["endpoint"]) + "/v1/pair", signed(secret, body), PAIR_TIMEOUT_S)
        if status != 200:
            raise self._transport_error(response, status, "refresh")
        verify_signed(secret, response)
        declared = validate_capabilities(response.get("capabilities"))
        checked = validate_pair_response(
            response, machine_id=machine_id, control_challenge=challenge, capabilities=declared
        )
        now = self._clock.now()
        await self._db.write(lambda u: u.paired_runner_machine_observe(agent_id, machine_id, now=now))
        # Capabilities may legitimately change on the paired host; the refresh is the only
        # place that adopts a new declaration, and it keeps the same credential generation.
        return {
            **machine,
            "capabilities": checked["capabilities"],
            "capabilities_sha256": checked["capabilities_sha256"],
            "platform": checked["platform"],
            "last_seen_at": now,
            "refreshed": True,
        }

    async def disconnect(self, agent_id: str, machine_id: str) -> Record:
        machine = await self.machine(agent_id, machine_id)
        if machine["state"] != MACHINE_PAIRED:
            return machine
        await self._notice(machine, "/v1/disconnect", "disconnect")
        view = await self._db.write(
            lambda u: u.paired_runner_machine_disconnect(agent_id, machine_id, now=self._clock.now())
        )
        return {**view, "notice": "sent"}

    async def revoke(self, agent_id: str, machine_id: str) -> Record:
        """Terminal owner withdrawal: local generation closes first, remote notice is best effort."""
        machine = await self.machine(agent_id, machine_id)
        if machine["state"] == MACHINE_REVOKED:
            return machine
        await self._notice(machine, "/v1/revoke", "revoke")
        view = await self._db.write(
            lambda u: u.paired_runner_machine_revoke(agent_id, machine_id, now=self._clock.now())
        )
        try:
            await self._secrets.delete(str(machine["credential_reference"]))
        except BusinessError:
            # The pairing is already revoked; a stubborn host store must not resurrect it.
            pass
        return {**view, "secret_removed": True}

    async def remove(self, agent_id: str, machine_id: str) -> None:
        await self._db.write(lambda u: u.paired_runner_machine_remove(agent_id, machine_id))

    async def rotate(self, agent_id: str, machine_id: str, request: Mapping[str, object]) -> Record:
        """Rotate the shared pairing secret: old generation signs, new generation is stored."""
        machine = await self.machine(agent_id, machine_id)
        if machine["state"] != MACHINE_PAIRED:
            raise BusinessError("paired_runner_machine_not_paired", "Only a paired machine can rotate", status=409)
        new_reference = str(request.get("credential_reference") or "")
        old_secret = await self._credential(str(machine["credential_reference"]))
        if hashlib.sha256(old_secret.encode("utf-8")).hexdigest() != machine["credential_sha256"]:
            raise BusinessError(
                "paired_runner_credential_changed",
                "The current host-managed credential no longer matches the pairing",
                status=409,
            )
        new_secret = await self._credential(new_reference)
        if hashlib.sha256(new_secret.encode("utf-8")).hexdigest() == machine["credential_sha256"]:
            raise BusinessError("paired_runner_secret_unchanged", "Choose a different pairing secret", status=422)
        new_epoch = int(machine["pairing_epoch"]) + 1
        body = rotate_body(
            machine_id=machine_id,
            pairing_epoch=int(machine["pairing_epoch"]),
            new_secret=new_secret,
            new_pairing_epoch=new_epoch,
            issued_at=self._clock.now(),
            nonce=secrets.token_hex(16),
        )
        status, response = await self._post(
            str(machine["endpoint"]) + "/v1/rotate", signed(old_secret, body), PAIR_TIMEOUT_S
        )
        if status != 200:
            raise self._transport_error(response, status, "rotation")
        verify_signed(new_secret, response)
        if response.get("rotated") is not True:
            raise BusinessError("paired_runner_rotation_rejected", "Executor did not confirm rotation", status=409)
        return await self._db.write(
            lambda u: u.paired_runner_machine_rotate(
                agent_id,
                machine_id,
                credential_reference=new_reference,
                credential_sha256=hashlib.sha256(new_secret.encode("utf-8")).hexdigest(),
                capabilities=cast(Mapping[str, object], machine["capabilities"]),
                capabilities_sha256=cast(str, machine["capabilities_sha256"]),
                platform=cast(str, machine["platform"]),
                now=self._clock.now(),
            )
        )

    # ----------------------------------------------------------- owner: receipts

    async def dispatches(self, agent_id: str, run_id: str) -> list[Record]:
        return await self._db.read(lambda u: u.paired_runner_dispatches_for_run(agent_id, run_id))

    async def dispatch_page(self, agent_id: str, after: int = 0, limit: int = 50) -> list[Record]:
        return await self._db.read(lambda u: u.paired_runner_dispatch_page(agent_id, after, limit))

    async def dispatch(self, agent_id: str, dispatch_id: str) -> Record:
        view = await self._db.read(lambda u: u.paired_runner_dispatch(agent_id, dispatch_id))
        if view is None:
            raise BusinessError("paired_runner_dispatch_missing", "Unknown paired-runner dispatch", status=404)
        return view

    async def run_report(self, agent_id: str, run_id: str) -> Record:
        rows = await self.dispatches(agent_id, run_id)
        return {
            "run_id": run_id,
            "items": rows,
            "unresolved": sum(1 for row in rows if row["state"] in {"sent", "unknown"}),
        }

    async def reconcile(self, agent_id: str, dispatch_id: str) -> Record:
        """Ask the original action on the executor; never dispatch a second external write."""
        row = await self.dispatch(agent_id, dispatch_id)
        if str(row["state"]) in SETTLED_DISPATCH_STATES:
            return row
        machine = await self._db.read(lambda u: u.paired_runner_machine(agent_id, str(row["machine_id"])))
        if machine is None:
            return await self._settle_unknown(agent_id, dispatch_id, "paired_runner_machine_missing")
        if machine["state"] != MACHINE_PAIRED:
            return await self._settle_unknown(agent_id, dispatch_id, "paired_runner_machine_unavailable")
        try:
            secret = await self._credential(str(machine["credential_reference"]))
        except BusinessError as exc:
            return await self._settle_unknown(agent_id, dispatch_id, exc.code)
        if hashlib.sha256(secret.encode("utf-8")).hexdigest() != machine["credential_sha256"]:
            return await self._settle_unknown(agent_id, dispatch_id, "paired_runner_credential_changed")
        if str(row["state"]) == DISPATCH_PENDING:
            # Never dispatched: the original envelope may be claimed and sent, which cannot
            # repeat an external write.
            await self._send_and_settle(
                agent_id, row, machine, retry_on_not_seen=False, timeout_s=PAIR_TIMEOUT_S + 30.0
            )
            return await self.dispatch(agent_id, dispatch_id)
        outcome = await self._reconcile_remote(agent_id, row, machine, secret)
        if outcome is None:
            # ``not_seen`` re-opened the same envelope; the retry is provably safe.
            fresh = await self.dispatch(agent_id, dispatch_id)
            if str(fresh["state"]) == DISPATCH_PENDING:
                await self._send_and_settle(
                    agent_id, fresh, machine, retry_on_not_seen=False, timeout_s=PAIR_TIMEOUT_S + 30.0
                )
        return await self.dispatch(agent_id, dispatch_id)

    # ------------------------------------------------------------------ tools

    async def invoke(
        self, name: str, arguments: Mapping[str, JSON], *, operation_id: str, context: InvocationContext
    ) -> ActionResult:
        if name == TOOL_REMOTE_STATUS:
            return await self._catalog(context.agent_id)
        if name != TOOL_REMOTE_EXECUTE:
            return ActionResult(Outcome.ERROR, "Unknown paired-runner capability", error_code="tool_not_found")
        try:
            return await self._execute_tool(context.agent_id, context.run_id, operation_id, dict(arguments))
        except BusinessError as exc:
            status = Outcome.DENIED if exc.status in (401, 403) else Outcome.ERROR
            return ActionResult(status, exc.message, Effect.NONE, error_code=exc.code)

    async def _catalog(self, agent_id: str) -> ActionResult:
        machines = await self.machines(agent_id)
        items = [_machine_reference(machine) for machine in machines if machine["state"] == MACHINE_PAIRED]
        data = cast(Record, {"machines": items, "count": len(items)})
        return ActionResult(
            Outcome.OK,
            "Paired remote machines: " + ", ".join(str(item["runner_id"]) for item in items)
            if items
            else "No paired remote machines are available",
            data=data,
        )

    async def _execute_tool(self, agent_id: str, run_id: str, action_id: str, arguments: Record) -> ActionResult:
        machine_id = validate_identity(arguments.get("runner_id"))
        repo_key = str(arguments.get("repo_key") or "")
        operation = str(arguments.get("operation") or "")
        operation_arguments = arguments.get("arguments")
        if not isinstance(operation_arguments, Mapping):
            raise BusinessError("paired_runner_request_invalid", "Operation arguments must be an object", status=422)
        raw_deadline = arguments.get("deadline_seconds", 300)
        if (
            not isinstance(raw_deadline, int)
            or isinstance(raw_deadline, bool)
            or not 1 <= raw_deadline <= MAX_DEADLINE_S
        ):
            raise BusinessError("paired_runner_request_invalid", "deadline_seconds is out of bounds", status=422)
        deadline_seconds = raw_deadline
        machine = await self._db.read(lambda u: u.paired_runner_machine(agent_id, machine_id))
        if machine is None:
            raise BusinessError("paired_runner_machine_missing", "This runner is not paired", status=404)
        if machine["state"] != MACHINE_PAIRED:
            raise BusinessError("paired_runner_machine_unavailable", "This paired machine is not available", status=403)
        capabilities = cast(Mapping[str, object], machine["capabilities"])
        isolation = str(arguments.get("isolation") or TRUSTED_HOST)
        row = await self._begin_dispatch(
            agent_id,
            run_id,
            action_id,
            machine,
            capabilities,
            repo_key,
            operation,
            isolation,
            cast(Mapping[str, object], operation_arguments),
            deadline_seconds,
        )
        return await self._send_and_settle(
            agent_id,
            row,
            machine,
            retry_on_not_seen=True,
            timeout_s=min(float(deadline_seconds) + TRANSPORT_SLACK_S, 620.0),
        )

    async def _begin_dispatch(
        self,
        agent_id: str,
        run_id: str,
        action_id: str,
        machine: Mapping[str, object],
        capabilities: Mapping[str, object],
        repo_key: str,
        operation: str,
        isolation: str,
        operation_arguments: Mapping[str, object],
        deadline_seconds: int,
    ) -> Record:
        from ..domain.paired_runner import operation_arguments as normalize_operation

        normalized = normalize_operation(operation, operation_arguments)
        repos = {str(row["key"]): row for row in cast(list[dict[str, object]], capabilities["repos"])}
        repo = repos.get(repo_key)
        if repo is None:
            raise BusinessError(
                "paired_runner_repo_unknown", "This repository is not registered on the runner", status=404
            )
        if operation not in cast(list[str], repo["operations"]):
            raise BusinessError(
                "paired_runner_operation_denied", "This operation is not registered for the repository", status=403
            )
        if isolation not in cast(list[str], repo["isolation_tiers"]):
            raise BusinessError(
                "paired_runner_isolation_unavailable", "This isolation tier is not registered on the runner", status=409
            )
        machine_id = cast(str, machine["machine_id"])
        live = await self._db.read(lambda u: u.paired_runner_live_dispatch(agent_id, machine_id))
        if live is not None:
            raise BusinessError(
                "paired_runner_busy",
                "Another dispatch still owns this machine; reconcile it before dispatching again",
                status=409,
                retryable=True,
            )
        now = self._clock.now()
        deadline_at = _deadline(now, max(1, min(deadline_seconds, MAX_DEADLINE_S)))
        secret = await self._credential(str(machine["credential_reference"]))
        if hashlib.sha256(secret.encode("utf-8")).hexdigest() != machine["credential_sha256"]:
            raise BusinessError(
                "paired_runner_credential_changed",
                "The host-managed pairing credential changed; rotate or re-pair this machine",
                status=409,
            )
        envelope = dispatch_body(
            request_id=self._ids.new(),
            action_id=action_id,
            run_id=run_id,
            machine_id=machine_id,
            pairing_epoch=int(machine["pairing_epoch"]),
            fence=await self._db.read(lambda u: u.paired_runner_next_fence(agent_id, machine_id)),
            lease_token=self._ids.new(),
            deadline_at=deadline_at,
            operation=operation,
            repo_key=repo_key,
            isolation=isolation,
            arguments=normalized,
            issued_at=now,
            nonce=secrets.token_hex(16),
        )
        # The stored envelope is the signed form: retries and reconciliation replay the
        # exact same bytes so the executor's duplicate barrier answers the original receipt.
        stored_envelope = signed(secret, envelope)
        view = await self._db.write(
            lambda u: u.paired_runner_dispatch_begin(
                agent_id,
                dispatch_id=cast(str, envelope["request_id"]),
                machine_id=machine_id,
                pairing_epoch=int(machine["pairing_epoch"]),
                action_id=action_id,
                run_id=run_id,
                request_sha256=cast(str, envelope["request_sha256"]),
                operation=operation,
                repo_key=repo_key,
                fence=int(cast(int, envelope["fence"])),
                lease_token=cast(str, envelope["lease_token"]),
                deadline_at=deadline_at,
                request=stored_envelope,
                now=now,
            )
        )
        return {**view, "request": stored_envelope}

    async def _send_and_settle(
        self,
        agent_id: str,
        row: Mapping[str, object],
        machine: Mapping[str, object],
        *,
        retry_on_not_seen: bool,
        timeout_s: float,
    ) -> ActionResult:
        dispatch_id = str(row["dispatch_id"])
        envelope = row.get("request")
        if not isinstance(envelope, dict):
            envelope = await self._db.read(lambda u: u.paired_runner_dispatch_envelope(agent_id, dispatch_id))
        if not isinstance(envelope, dict):
            return await self._unknown_action(
                agent_id, dispatch_id, "paired_runner_dispatch_missing", "The recorded dispatch envelope is missing"
            )
        secret = await self._credential(str(machine["credential_reference"]))
        signed_envelope = cast(Record, envelope)
        claimed = await self._db.write(
            lambda u: u.paired_runner_dispatch_sent(agent_id, dispatch_id, now=self._clock.now())
        )
        del claimed
        try:
            status, response = await self._post(
                str(machine["endpoint"]) + "/v1/dispatch",
                signed_envelope,
                timeout_s,
                headers={"x-omni-runner-request-id": dispatch_id},
            )
        except BusinessError as exc:
            if exc.code in {"paired_runner_unreachable", "paired_runner_timeout"}:
                return await self._after_loss(agent_id, row, machine, secret, retry_on_not_seen=retry_on_not_seen)
            return await self._unknown_action(agent_id, dispatch_id, exc.code, exc.message)
        return await self._settle_response(
            agent_id, row, machine, secret, status, response, retry_on_not_seen=retry_on_not_seen
        )

    async def _settle_response(
        self,
        agent_id: str,
        row: Mapping[str, object],
        machine: Mapping[str, object],
        secret: str,
        status: int,
        response: Mapping[str, object],
        *,
        retry_on_not_seen: bool,
    ) -> ActionResult:
        dispatch_id = str(row["dispatch_id"])
        if status != 200:
            code = str(response.get("error_code") or f"paired_runner_http_{status}")
            return await self._unknown_action(agent_id, dispatch_id, code, "Executor rejected the dispatch")
        try:
            verify_signed(secret, response)
        except BusinessError:
            return await self._unknown_action(
                agent_id, dispatch_id, "paired_runner_response_unverified", "Executor response did not verify"
            )
        if response.get("format") == FORMAT_RECEIPT:
            return await self._settle_receipt(agent_id, row, machine, response, reconciled=False)
        try:
            remote = validate_remote_status(
                response, request_id=str(row["dispatch_id"]), action_id=str(row["action_id"])
            )
        except BusinessError as exc:
            return await self._unknown_action(agent_id, dispatch_id, exc.code, exc.message)
        if remote["state"] == REMOTE_COMPLETED and isinstance(remote["receipt"], Mapping):
            return await self._settle_receipt(
                agent_id, row, machine, cast(Mapping[str, object], remote["receipt"]), reconciled=True
            )
        if remote["state"] == REMOTE_NOT_SEEN:
            if retry_on_not_seen:
                reset = await self._db.write(
                    lambda u: u.paired_runner_dispatch_reset(agent_id, dispatch_id, now=self._clock.now())
                )
                del reset
                return await self._send_and_settle(agent_id, row, machine, retry_on_not_seen=False, timeout_s=60.0)
            return await self._unknown_action(
                agent_id, dispatch_id, "paired_runner_not_dispatched", "The executor never saw this dispatch"
            )
        if remote["state"] == REMOTE_RUNNING:
            # The executor is working; the control keeps the dispatch as sent and the
            # action enters review. Reconciliation later reads the original receipt.
            return ActionResult(
                Outcome.UNKNOWN,
                "The paired executor is still running this dispatch; reconcile the original action "
                "instead of dispatching it again.",
                Effect.UNKNOWN,
                error_code="paired_runner_outcome_pending",
                data={"dispatch": await self._public_dispatch(agent_id, dispatch_id)},
            )
        return await self._unknown_action(
            agent_id,
            dispatch_id,
            str(remote["error_code"] or "paired_runner_outcome_unknown"),
            "Remote outcome is unknown",
        )

    async def _settle_receipt(
        self,
        agent_id: str,
        row: Mapping[str, object],
        machine: Mapping[str, object],
        receipt: Mapping[str, object],
        *,
        reconciled: bool,
    ) -> ActionResult:
        dispatch_id = str(row["dispatch_id"])
        request = row.get("request")
        if not isinstance(request, dict):
            request = await self._db.read(lambda u: u.paired_runner_dispatch_envelope(agent_id, dispatch_id))
        if not isinstance(request, dict):
            return await self._unknown_action(
                agent_id, dispatch_id, "paired_runner_dispatch_missing", "The recorded dispatch envelope is missing"
            )
        capabilities = cast(Mapping[str, object], machine["capabilities"])
        try:
            checked = validate_receipt(
                receipt,
                request=request,
                machine_id=str(machine["machine_id"]),
                capabilities=capabilities,
            )
        except BusinessError as exc:
            return await self._unknown_action(agent_id, dispatch_id, exc.code, exc.message)
        state = str(checked["state"])
        error_code = str(checked["error_code"])
        artifacts = cast(list[dict[str, object]], checked["artifacts"])
        baseline = cast(Mapping[str, object], checked["baseline"])
        result = cast(Mapping[str, object], checked["result"])
        target_state = {
            DISPATCH_SUCCEEDED: DISPATCH_SUCCEEDED,
            DISPATCH_FAILED: DISPATCH_FAILED,
            DISPATCH_UNKNOWN: DISPATCH_UNKNOWN,
        }.get(state, DISPATCH_UNKNOWN)
        view = await self._db.write(
            lambda u: u.paired_runner_dispatch_settle(
                agent_id,
                dispatch_id,
                state=target_state,
                receipt=checked,
                receipt_sha256=cast(str, checked["receipt_sha256"]),
                artifacts=artifacts,
                baseline=baseline,
                error_code=error_code,
                reconciled=reconciled,
                now=self._clock.now(),
            )
        )
        data = cast(Record, {"dispatch": view})
        if target_state == DISPATCH_SUCCEEDED:
            effect = Effect.APPLIED if str(row["operation"]) in {"repo_check", "repo_apply_patch"} else Effect.NONE
            return ActionResult(
                Outcome.OK,
                _receipt_text(checked, view),
                effect,
                data=data,
            )
        if target_state == DISPATCH_FAILED:
            changed = bool(result.get("changed_files"))
            return ActionResult(
                Outcome.ERROR,
                _receipt_text(checked, view),
                Effect.APPLIED if changed else Effect.NONE,
                error_code=error_code or "remote_operation_failed",
                data=data,
            )
        return ActionResult(
            Outcome.UNKNOWN,
            "The paired executor could not prove this operation's outcome; reconcile or review it.",
            Effect.UNKNOWN,
            error_code=error_code or "paired_runner_outcome_unknown",
            data=data,
        )

    async def _after_loss(
        self,
        agent_id: str,
        row: Mapping[str, object],
        machine: Mapping[str, object],
        secret: str,
        *,
        retry_on_not_seen: bool,
    ) -> ActionResult:
        """Lost connection: first ask the original action, then decide retry vs review."""
        outcome = await self._reconcile_remote(agent_id, row, machine, secret)
        if outcome is not None:
            return outcome
        fresh = await self.dispatch(agent_id, str(row["dispatch_id"]))
        if retry_on_not_seen and str(fresh["state"]) == DISPATCH_PENDING:
            # ``not_seen`` proves no external effect; the stored envelope may be resent.
            return await self._send_and_settle(
                agent_id,
                fresh,
                machine,
                retry_on_not_seen=False,
                timeout_s=min(
                    PAIR_TIMEOUT_S + 45.0,
                    max(5.0, _remaining(str(fresh["deadline_at"]), self._clock.now()) + TRANSPORT_SLACK_S),
                ),
            )
        return await self._unknown_action(
            agent_id,
            str(row["dispatch_id"]),
            "paired_runner_transport_lost",
            "The paired connection was lost; reconcile the original action before retrying",
        )

    async def _reconcile_remote(
        self,
        agent_id: str,
        row: Mapping[str, object],
        machine: Mapping[str, object],
        secret: str,
    ) -> ActionResult | None:
        """Return a settled action result when the original receipt was recovered."""
        remote = await self._remote_status(row, machine, secret)
        dispatch_id = str(row["dispatch_id"])
        if remote is None:
            return None
        if remote["state"] == REMOTE_COMPLETED and isinstance(remote["receipt"], Mapping):
            return await self._settle_receipt(
                agent_id, row, machine, cast(Mapping[str, object], remote["receipt"]), reconciled=True
            )
        if remote["state"] == REMOTE_NOT_SEEN:
            await self._db.write(lambda u: u.paired_runner_dispatch_reset(agent_id, dispatch_id, now=self._clock.now()))
            return None
        if remote["state"] == REMOTE_RUNNING:
            return ActionResult(
                Outcome.UNKNOWN,
                "The paired executor is still running the original action; reconcile it later.",
                Effect.UNKNOWN,
                error_code="paired_runner_outcome_pending",
                data={"dispatch": await self._public_dispatch(agent_id, dispatch_id)},
            )
        await self._db.write(
            lambda u: u.paired_runner_dispatch_unknown(
                agent_id,
                dispatch_id,
                error_code=str(remote["error_code"] or "runner_execution_unknown"),
                now=self._clock.now(),
            )
        )
        return ActionResult(
            Outcome.UNKNOWN,
            "The remote outcome is unknown; the original action enters review instead of being repeated.",
            Effect.UNKNOWN,
            error_code="paired_runner_outcome_unknown",
            data={"dispatch": await self._public_dispatch(agent_id, dispatch_id)},
        )

    async def _remote_status(
        self, row: Mapping[str, object], machine: Mapping[str, object], secret: str
    ) -> Record | None:
        now = self._clock.now()
        body = status_request_body(
            machine_id=str(machine["machine_id"]),
            request_id=str(row["dispatch_id"]),
            action_id=str(row["action_id"]),
            issued_at=now,
            nonce=secrets.token_hex(16),
        )
        try:
            status, response = await self._post(
                str(machine["endpoint"]) + "/v1/status", signed(secret, body), PAIR_TIMEOUT_S
            )
        except BusinessError:
            return None
        if status != 200:
            return None
        try:
            verify_signed(secret, response)
            return validate_remote_status(response, request_id=str(row["dispatch_id"]), action_id=str(row["action_id"]))
        except BusinessError:
            return None

    async def _unknown_action(self, agent_id: str, dispatch_id: str, code: str, message: str) -> ActionResult:
        view = await self._db.write(
            lambda u: u.paired_runner_dispatch_unknown(agent_id, dispatch_id, error_code=code, now=self._clock.now())
        )
        return ActionResult(
            Outcome.UNKNOWN,
            f"{message} Reconcile the original action (dispatch {dispatch_id}); repeating the write is unsafe.",
            Effect.UNKNOWN,
            error_code=code[:80],
            data=cast(Record, {"dispatch": view}),
        )

    async def _settle_unknown(self, agent_id: str, dispatch_id: str, code: str) -> Record:
        await self._db.write(
            lambda u: u.paired_runner_dispatch_unknown(agent_id, dispatch_id, error_code=code, now=self._clock.now())
        )
        return await self.dispatch(agent_id, dispatch_id)

    async def _public_dispatch(self, agent_id: str, dispatch_id: str) -> Record:
        return await self.dispatch(agent_id, dispatch_id)

    # ---------------------------------------------------------------- transport

    async def _post(
        self,
        url: str,
        body: Record,
        timeout_s: float,
        *,
        headers: Mapping[str, str] | None = None,
    ) -> tuple[int, Record]:
        if self._closing:
            raise BusinessError("paired_runner_closing", "Paired runner service is draining", status=503)
        fresh_enough(body.get("issued_at"), now=now_text(), window_s=300)
        try:
            return await self._transport.request(
                url, body, headers or {}, timeout_s=max(0.1, min(float(timeout_s), 900.0))
            )
        except TimeoutError as exc:
            raise BusinessError(
                "paired_runner_timeout", "The paired executor did not answer in time", status=504
            ) from exc
        except (OSError, ValueError) as exc:
            raise BusinessError("paired_runner_unreachable", "The paired executor is unreachable", status=503) from exc
        except Exception as exc:  # noqa: BLE001 -- transport adapters raise their own request errors
            raise BusinessError("paired_runner_unreachable", "The paired executor is unreachable", status=503) from exc

    async def _notice(self, machine: Mapping[str, object], path: str, label: str) -> None:
        try:
            secret = await self._credential(str(machine["credential_reference"]))
        except BusinessError:
            return
        from ..domain.paired_runner import control_notice_body

        body = control_notice_body(
            machine_id=str(machine["machine_id"]),
            pairing_epoch=int(machine["pairing_epoch"]),
            issued_at=self._clock.now(),
            nonce=secrets.token_hex(16),
        )
        try:
            await self._post(str(machine["endpoint"]) + path, signed(secret, body), PAIR_TIMEOUT_S)
        except BusinessError:
            # The local generation still closes; the remote notice is best effort and the
            # next signed envelope would be rejected anyway once the epoch advances.
            return

    @staticmethod
    def _transport_error(response: Mapping[str, object], status: int, operation: str) -> BusinessError:
        code = str(response.get("error_code") or f"paired_runner_http_{status}")
        message = str(response.get("message") or f"Executor rejected {operation}")
        return BusinessError(code, message, status=409 if status in (401, 403, 409, 422) else 503)


def _receipt_text(receipt: Mapping[str, object], view: Mapping[str, object]) -> str:
    result = cast(Mapping[str, object], receipt["result"])
    artifacts = cast(list[dict[str, object]], receipt["artifacts"])
    baseline = cast(Mapping[str, object], receipt["baseline"])
    lines = [
        f"Paired runner {view['machine_id']} finished {view['operation']} on {view['repo_key']}:"
        f" state={receipt['state']} exit={result.get('exit_code')}."
    ]
    if baseline.get("head"):
        lines.append(f"Baseline {baseline.get('head')} (branch {baseline.get('branch') or 'detached'}).")
    changed = cast(list[str], result.get("changed_files") or [])
    if changed:
        lines.append("Changed files: " + ", ".join(changed[:16]) + ".")
    for artifact in artifacts:
        lines.append(f"Artifact {artifact['name']} sha256={artifact['sha256']} bytes={artifact['bytes']}.")
    stdout = str(result.get("stdout_excerpt") or "")
    stderr = str(result.get("stderr_excerpt") or "")
    if stdout:
        lines.append(stdout)
    if stderr:
        lines.append(stderr)
    return "\n".join(lines)


__all__ = [
    "control_identity",
    "PairedRunnerService",
    "REMOTE_RUNNER_EXECUTE",
    "REMOTE_RUNNER_STATUS",
    "TOOL_REMOTE_EXECUTE",
    "TOOL_REMOTE_STATUS",
]
