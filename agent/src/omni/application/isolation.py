"""Isolated execution use case: probe, scoped permit, bounded dispatch, receipt, cancel and cleanup.

The service never downgrades an OS-isolated task to the trusted host. A missing engine
or image produces an ``isolation_unavailable`` receipt and keeps the original isolation
requirement; the resource hold is released only after cleanup is proven.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from typing import cast

from ..domain.contracts import JSON, ActionResult, BusinessError, Effect, InvocationContext, Outcome
from ..domain.execution_isolation import (
    DEFAULT_CPU,
    DEFAULT_DISK,
    DEFAULT_MEMORY,
    DEFAULT_PIDS,
    FORMAT_REPORT,
    ISOLATED_EXECUTE,
    ISOLATION_STATUS,
    OS_ISOLATED,
    TOOL_ISOLATED_EXECUTE,
    TOOL_ISOLATION_STATUS,
    execution_scope,
    probe_declarations,
    probe_record,
    receipt_record,
    report_record,
    request_record,
)
from ..domain.run_recovery import arguments_digest
from .ports import Clock, DatabasePort, Ids, IsolationBackendPort, Record, UnitOfWork

CAPACITY = 2
CLEANUP_TIMEOUT_S = 30
CANCEL_TIMEOUT_S = 10
RECOVER_LIMIT = 100
CAPACITY_WAIT_S = 1.0


class IsolationCapabilities:
    """Model-facing capability adapter; the service owns its lifecycle."""

    def __init__(self, service: IsolationService) -> None:
        self._service = service

    async def invoke(
        self, name: str, arguments: Mapping[str, JSON], *, operation_id: str, context: InvocationContext
    ) -> ActionResult:
        return await self._service.invoke(name, arguments, operation_id=operation_id, context=context)

    async def close(self, timeout_s: float) -> bool:
        return await self._service.close(timeout_s)


class IsolationService:
    def __init__(
        self,
        database: DatabasePort,
        clock: Clock,
        ids: Ids,
        backend: IsolationBackendPort,
        *,
        platform: str,
        boot_id: str,
        instance_id: str,
        output_root: str,
        host_identity: str,
        redact: Callable[[str], str],
        workspace_validator: Callable[[str], None] | None = None,
    ) -> None:
        self._db, self._clock, self._ids = database, clock, ids
        self._backend = backend
        self._platform = platform
        self._boot_id = boot_id
        self._instance_id = instance_id
        self._output_root = output_root
        self._host_identity = host_identity
        self._redact = redact
        self._workspace_validator = workspace_validator
        self.capabilities = IsolationCapabilities(self)
        self._slots = asyncio.Semaphore(CAPACITY)
        self._closing = False
        self._probe: Record = _not_probed(platform)
        self._occupancy: Record = {"active": 0, "holds": 0, "cleanup_pending": 0, "capacity": CAPACITY}
        self._recovered = {"recovered_jobs": 0, "cleanup_complete": 0, "cleanup_pending": 0}
        self._error_code = ""

    # ------------------------------------------------------------- lifecycle

    async def start(self) -> None:
        """Retry durable cleanups left by a restart or restore; never release a hold without proof."""
        try:
            pending = await self._db.read(lambda u: u.isolation_pending_cleanup(RECOVER_LIMIT))
        except BusinessError as exc:
            if exc.code in {"not_found", "database_closed"}:
                return
            raise
        complete = pending_cleanup = 0
        for job in pending:
            try:
                outcome = await self._backend.cleanup(str(job["id"]), CLEANUP_TIMEOUT_S)
            except (OSError, BusinessError):
                outcome = {"complete": False, "reason_code": "isolation_cleanup_unproven", "container_ref": None}
            done = bool(outcome.get("complete"))
            reason = str(
                outcome.get("reason_code") or ("isolation_cleanup_complete" if done else "isolation_cleanup_unproven")
            )
            await self._db.write(
                lambda u, job=job, done=done, reason=reason: u.isolation_job_cleanup(
                    cast(str, job["agent_id"]),
                    cast(str, job["id"]),
                    complete=done,
                    reason_code=reason,
                )
            )
            complete += int(done)
            pending_cleanup += int(not done)
        self._recovered = {
            "recovered_jobs": len(pending),
            "cleanup_complete": complete,
            "cleanup_pending": pending_cleanup,
        }
        if pending_cleanup:
            self._set_error("isolation_cleanup_pending")
        await self._refresh_occupancy()

    def stop_accepting(self) -> None:
        self._closing = True

    async def close(self, timeout_s: float = 30) -> bool:
        self.stop_accepting()
        return True

    # -------------------------------------------------------------- reporting

    def health(self) -> Record:
        return {
            "ready": not self._closing,
            "closing": self._closing,
            "backend": self._backend.kind,
            "platform": self._platform,
            "probe_state": self._probe.get("state", "not_probed"),
            "probe_reason": self._probe.get("reason", ""),
            "engine_version": self._probe.get("engine_version", ""),
            "image": self._probe.get("image", ""),
            "verified": False,
            "active": self._occupancy.get("active", 0),
            "holds": self._occupancy.get("holds", 0),
            "cleanup_pending": self._occupancy.get("cleanup_pending", 0),
            "capacity": CAPACITY,
            "recovered_jobs": self._recovered["recovered_jobs"],
            "error_code": self._error_code,
        }

    def run_report(self, unit: UnitOfWork, agent_id: str, run_id: str) -> Record:
        try:
            report = unit.isolation_run_report(agent_id, run_id)
        except BusinessError:
            report = {
                "format": FORMAT_REPORT,
                "agent_id": agent_id,
                "run_id": run_id,
                "environment_requirements": [],
                "permits": [],
                "jobs": [],
                "occupancy": dict(self._occupancy),
                "cleanup_pending": 0,
            }
        report["probe"] = self._probe
        report["declared"] = list(probe_declarations())
        return report_record(report)

    async def diagnostics(self) -> Record:
        probe = await self._probe_backend()
        occupancy = await self._read_occupancy()
        return {
            "format": FORMAT_REPORT,
            "platform": self._platform,
            "backend": self._backend.kind,
            "probe": probe,
            "declared": list(probe_declarations()),
            "occupancy": occupancy,
            "capacity": CAPACITY,
            "recovered": dict(self._recovered),
            "verified_operating_system_boundary": False,
        }

    async def _read_occupancy(self) -> Record:
        try:
            return await self._db.read(lambda u: u.isolation_occupancy())
        except BusinessError:
            return dict(self._occupancy)

    async def _refresh_occupancy(self) -> None:
        self._occupancy = await self._read_occupancy()

    def _set_error(self, code: str) -> None:
        self._error_code = code[:80]

    # ---------------------------------------------------------------- probing

    async def _probe_backend(self) -> Record:
        try:
            probe = probe_record(await self._backend.probe())
        except (BusinessError, ValueError, TypeError):
            probe = _not_probed(self._platform)
        self._probe = probe
        return probe

    # ---------------------------------------------------------------- dispatch

    async def invoke(
        self, name: str, arguments: Mapping[str, JSON], *, operation_id: str, context: InvocationContext
    ) -> ActionResult:
        if name == TOOL_ISOLATION_STATUS:
            diagnostics = await self.diagnostics()
            return ActionResult(Outcome.OK, _status_text(diagnostics), data={"isolation": diagnostics})
        if name != TOOL_ISOLATED_EXECUTE:
            return ActionResult(Outcome.ERROR, "Unknown isolation capability", error_code="tool_not_found")
        try:
            checked = request_record(dict(arguments))
        except BusinessError as exc:
            return ActionResult(Outcome.ERROR, exc.message, error_code=exc.code)
        return await self._execute(context, operation_id, checked, dict(arguments))

    async def _execute(
        self, context: InvocationContext, action_id: str, request: Record, arguments: Record
    ) -> ActionResult:
        if self._closing:
            return ActionResult(Outcome.ERROR, "Isolation service is draining", error_code="isolation_closing")
        try:
            workspace = await self._workspace(context)
        except BusinessError as exc:
            return ActionResult(Outcome.DENIED, exc.message, error_code=exc.code)
        scope = execution_scope(
            OS_ISOLATED,
            workspace=workspace,
            identity=self._host_identity,
            timeout_s=float(cast(int, request["timeout_s"])),
        )
        probe = await self._probe_backend()
        if probe["state"] != "available":
            await self._record_unavailable(context, action_id, probe, scope)
            return ActionResult(
                Outcome.ERROR,
                "隔离执行不可用（isolation_unavailable）："
                + _probe_reason(probe)
                + "。任务仍保持 OS 隔离要求，未回退到可信宿主执行。",
                Effect.NONE,
                error_code="isolation_unavailable",
                data={"isolation": {"state": "unavailable", "reason": probe["reason"], "probe": probe}},
            )
        try:
            action = await self._db.read(lambda u: u.action(context.agent_id, action_id))
        except BusinessError as exc:
            return ActionResult(Outcome.DENIED, exc.message, error_code=exc.code)
        if action["tool"] != TOOL_ISOLATED_EXECUTE or action["state"] != "executing":
            return ActionResult(
                Outcome.DENIED,
                "The isolated action is no longer authorized for dispatch",
                error_code="isolation_not_executing",
            )
        if arguments_digest(arguments) != action["arguments_sha256"]:
            return ActionResult(
                Outcome.DENIED,
                "The isolated action arguments changed after approval",
                error_code="isolation_arguments_changed",
            )
        if self._closing:
            return ActionResult(Outcome.ERROR, "Isolation service is draining", error_code="isolation_closing")
        try:
            async with asyncio.timeout(CAPACITY_WAIT_S):
                await self._slots.acquire()
        except TimeoutError:
            return ActionResult(
                Outcome.ERROR,
                "Isolation capacity is full; retry after an active job settles",
                error_code="isolation_busy",
                retryable=True,
            )
        job_id = ""
        try:
            target = await self._target()
            permit = await self._db.write(
                lambda u: u.isolation_permit_begin(
                    context.agent_id,
                    context.run_id,
                    action_id,
                    TOOL_ISOLATED_EXECUTE,
                    OS_ISOLATED,
                    cast(str, action["arguments_sha256"]),
                    target,
                    scope,
                )
            )
            job = await self._db.write(
                lambda u: u.isolation_job_begin(
                    context.agent_id,
                    permit_id=cast(str, permit["id"]),
                    run_id=context.run_id,
                    action_id=action_id,
                    tool=TOOL_ISOLATED_EXECUTE,
                    environment_value=OS_ISOLATED,
                    target=target,
                    scope=scope,
                    backend=cast(str, target["backend"]),
                    platform=self._platform,
                )
            )
            job_id = cast(str, job["id"])
            fingerprint = cast(str, permit["fingerprint"])
            await self._db.write(lambda u: u.isolation_permit_assert(context.agent_id, action_id, fingerprint))

            async def on_started(update: Record) -> None:
                container_ref = str(update.get("container_ref") or "")
                if container_ref:
                    await self._db.write(lambda u: u.isolation_job_running(context.agent_id, job_id, container_ref))
                await self._refresh_occupancy()

            async def before_dispatch() -> None:
                await self._db.write(lambda u: u.isolation_permit_assert(context.agent_id, action_id, fingerprint))

            execution = await self._backend.execute(
                {
                    **request,
                    "job_id": job_id,
                    "instance_id": self._instance_id,
                    "target": cast(Record, target),
                    "workspace_root": workspace,
                    "limits": _limits(),
                    "user": "10001:10001",
                },
                on_started=on_started,
                before_dispatch=before_dispatch,
            )
        except asyncio.CancelledError:
            self._slots.release()
            await self._cancel_started(context, job_id)
            raise
        except BusinessError as exc:
            self._slots.release()
            await self._settle_not_dispatched(context, job_id, exc.code)
            return ActionResult(Outcome.DENIED, exc.message, Effect.NONE, error_code=exc.code)
        except (OSError, TypeError, ValueError) as exc:
            self._slots.release()
            await self._settle_not_dispatched(context, job_id, "isolation_engine_failed")
            return ActionResult(
                Outcome.ERROR,
                "Isolation dispatch failed before any external effect",
                Effect.NONE,
                error_code="isolation_engine_failed",
                data={"detail": type(exc).__name__},
            )
        self._slots.release()
        try:
            return await self._settle(context, action_id, job_id, execution, argv=cast(list[str], request["argv"]))
        finally:
            await self._refresh_occupancy()

    async def _workspace(self, context: InvocationContext) -> str:
        settings = await self._db.read(lambda u: u.run_settings(context.agent_id, context.run_id))
        workspace = str(settings.get("workspace", ""))
        if self._workspace_validator is not None and workspace:
            try:
                self._workspace_validator(workspace)
            except (OSError, BusinessError) as exc:
                raise BusinessError(
                    "isolation_workspace_denied", "The allowed workspace is no longer valid", status=409
                ) from exc
        return workspace

    async def _target(self) -> Record:
        target = getattr(self._backend, "target", None)
        if target is not None:
            return cast(Record, await target())
        probe = await self._probe_backend()
        if probe["state"] != "available":
            raise BusinessError("isolation_unavailable", "Isolated execution is unavailable", status=503)
        return cast(
            Record,
            {
                "backend": probe["backend"],
                "platform": self._platform,
                "image": probe["image"],
                "image_id": probe["image_id"],
                "engine_version": probe["engine_version"],
                "protocol": "container-cli-1",
            },
        )

    async def _record_unavailable(
        self, context: InvocationContext, action_id: str, probe: Record, scope: Record
    ) -> None:
        try:
            await self._db.write(
                lambda u: u.isolation_job_unavailable(
                    context.agent_id,
                    run_id=context.run_id,
                    action_id=action_id,
                    tool=TOOL_ISOLATED_EXECUTE,
                    environment_value=OS_ISOLATED,
                    backend=str(probe.get("backend") or "none"),
                    platform=self._platform,
                    image=str(probe.get("image") or ""),
                    reason_code=str(probe.get("reason") or "isolation_unavailable"),
                    scope=scope,
                )
            )
        except BusinessError as exc:
            self._set_error(exc.code)
        await self._refresh_occupancy()

    async def _settle_not_dispatched(self, context: InvocationContext, job_id: str, code: str) -> None:
        if not job_id:
            return
        try:
            await self._db.write(
                lambda u: u.isolation_job_settle(
                    context.agent_id, job_id, state="failed", receipt=None, reason_code=code
                )
            )
            await self._db.write(
                lambda u: u.isolation_job_cleanup(
                    context.agent_id, job_id, complete=True, reason_code="isolation_not_dispatched"
                )
            )
        except BusinessError as exc:
            self._set_error(exc.code)
        await self._refresh_occupancy()

    async def _cancel_started(self, context: InvocationContext, job_id: str) -> None:
        if not job_id:
            return
        try:
            outcome = await self._backend.cancel(job_id, CANCEL_TIMEOUT_S)
        except (OSError, BusinessError):
            outcome = {"complete": False, "reason_code": "isolation_cleanup_unproven", "container_ref": None}
        complete = bool(outcome.get("complete"))
        reason = str(outcome.get("reason_code") or "")
        receipt = receipt_record(
            argv=[],
            exit_code=None,
            timed_out=False,
            cancelled=True,
            stdout="",
            stderr="",
            outputs=[],
            duration_ms=0,
            cleanup="complete" if complete else "failed",
            error_code=reason or "isolation_cancelled",
        )
        try:
            await self._db.write(
                lambda u: u.isolation_job_settle(
                    context.agent_id, job_id, state="unknown", receipt=receipt, reason_code=reason
                )
            )
        except BusinessError as exc:
            # A concurrent settle is not proof that the container stopped; cleanup
            # still has to run and keep the hold when it cannot prove absence.
            self._set_error(exc.code)
        await self._cleanup(context, job_id, complete, reason)
        await self._refresh_occupancy()

    async def _cleanup(self, context: InvocationContext, job_id: str, complete: bool, reason: str) -> None:
        try:
            await self._db.write(
                lambda u: u.isolation_job_cleanup(
                    context.agent_id,
                    job_id,
                    complete=complete,
                    reason_code=reason or ("isolation_cleanup_complete" if complete else "isolation_cleanup_unproven"),
                )
            )
        except BusinessError as exc:
            self._set_error(exc.code)

    async def _settle(
        self, context: InvocationContext, action_id: str, job_id: str, execution: Record, *, argv: list[str]
    ) -> ActionResult:
        reason = str(execution.get("error_code") or "")
        if execution.get("dispatched") is False:
            await self._db.write(
                lambda u: u.isolation_job_settle(
                    context.agent_id, job_id, state="failed", receipt=None, reason_code=reason
                )
            )
            complete = bool(execution.get("cleanup_complete"))
            await self._cleanup(
                context, job_id, complete, str(execution.get("cleanup_reason") or "isolation_cleanup_unproven")
            )
            return self._result_from("failed", None, reason, execution, job_id=job_id)
        raw = execution.get("receipt")
        if not isinstance(raw, dict):
            reason = reason or "isolation_receipt_missing"
            complete = bool(execution.get("cleanup_complete"))
            unknown = receipt_record(
                argv=[self._redact(str(item)) for item in argv],
                exit_code=None,
                timed_out=False,
                cancelled=True,
                stdout="",
                stderr="",
                outputs=[],
                duration_ms=0,
                cleanup="complete" if complete else "failed",
                error_code=reason[:80],
            )
            await self._db.write(
                lambda u: u.isolation_job_settle(
                    context.agent_id, job_id, state="unknown", receipt=unknown, reason_code=reason[:80]
                )
            )
            await self._cleanup(
                context, job_id, complete, str(execution.get("cleanup_reason") or "isolation_cleanup_unproven")
            )
            return self._result_from("unknown", unknown, reason, execution, job_id=job_id)
        receipt_row = cast(Record, raw)
        timed_out = bool(receipt_row.get("timed_out"))
        cancelled = bool(receipt_row.get("cancelled"))
        exit_code = receipt_row.get("exit_code")
        receipt = receipt_record(
            argv=[self._redact(str(item)) for item in argv],
            exit_code=cast(int | None, exit_code),
            timed_out=timed_out,
            cancelled=cancelled,
            stdout=self._redact(str(receipt_row.get("stdout") or "")),
            stderr=self._redact(str(receipt_row.get("stderr") or "")),
            outputs=cast(list[dict[str, object]], receipt_row.get("outputs") or []),
            duration_ms=int(cast(int, receipt_row.get("duration_ms") or 0)),
            cleanup=str(receipt_row.get("cleanup") or "failed"),
            error_code=str(receipt_row.get("error_code") or reason)[:80],
        )
        if cancelled:
            state = "cancelled"
        elif timed_out or exit_code not in (0,):
            state = "failed"
        else:
            state = "succeeded"
        await self._db.write(
            lambda u: u.isolation_job_settle(
                context.agent_id,
                job_id,
                state=state,
                receipt=receipt,
                reason_code=str(receipt.get("error_code") or reason),
            )
        )
        complete = bool(execution.get("cleanup_complete"))
        await self._cleanup(
            context, job_id, complete, str(execution.get("cleanup_reason") or "isolation_cleanup_unproven")
        )
        return self._result_from(state, receipt, reason, execution, job_id=job_id)

    def _result_from(
        self,
        state: str,
        receipt: object | None,
        reason: str,
        execution: Record,
        *,
        job_id: str,
    ) -> ActionResult:
        data: Record = {
            "isolation": {
                "job_id": job_id,
                "state": state,
                "cleanup_complete": bool(execution.get("cleanup_complete")),
                "receipt": cast(JSON, receipt),
            }
        }
        if state == "succeeded":
            return ActionResult(Outcome.OK, _receipt_text(receipt), Effect.APPLIED, data=data)
        if state == "cancelled":
            return ActionResult(Outcome.CANCELLED, "Isolated execution was cancelled", Effect.NONE, data=data)
        if state == "unknown":
            return ActionResult(
                Outcome.UNKNOWN,
                "Isolated execution outcome is unknown; the resource hold remains until cleanup is proven",
                Effect.UNKNOWN,
                error_code=reason or "isolation_unknown",
                data=data,
            )
        if execution.get("dispatched") is False:
            return ActionResult(
                Outcome.ERROR,
                "Isolated execution was not dispatched: " + (reason or "isolation_unavailable"),
                Effect.NONE,
                error_code=(reason or "isolation_unavailable")[:80],
                data=data,
            )
        return ActionResult(
            Outcome.ERROR,
            _receipt_text(receipt) or "Isolated execution failed",
            Effect.APPLIED,
            error_code=(reason or "command_failed")[:80],
            data=data,
        )


def _limits() -> Record:
    return {
        "cpu": DEFAULT_CPU,
        "memory_bytes": DEFAULT_MEMORY,
        "pids": DEFAULT_PIDS,
        "disk_bytes": DEFAULT_DISK,
    }


def _not_probed(platform: str) -> Record:
    return {
        "format": "omni-isolation-probe-1",
        "platform": platform,
        "backend": None,
        "state": "not_probed",
        "engine_version": "",
        "image": "",
        "image_id": "",
        "reason": "probe_not_run",
        "limitations": [],
        "checked_at": "1970-01-01T00:00:00+00:00",
    }


def _probe_reason(probe: Record) -> str:
    return str(probe.get("reason") or "container_engine_unavailable")


def _status_text(diagnostics: Record) -> str:
    probe = cast(Record, diagnostics["probe"])
    if probe.get("state") == "available":
        state = f"容器隔离后端可用（{probe.get('backend')} {probe.get('engine_version')}，镜像 {probe.get('image')}）"
    else:
        state = f"容器隔离后端不可用（{_probe_reason(probe)}）"
    occupancy = cast(Record, diagnostics["occupancy"])
    declared = cast(list[Record], diagnostics["declared"])
    return (
        state
        + "。声明的平台："
        + "、".join(str(row["platform"]) for row in declared)
        + f"。活动作业 {occupancy.get('active', 0)}，资源占用 {occupancy.get('holds', 0)}，"
        + f"待清理 {occupancy.get('cleanup_pending', 0)}。真实 OS 隔离边界仍待有引擎平台验收。"
    )


def _receipt_text(receipt: object) -> str:
    if not isinstance(receipt, dict):
        return ""
    record = cast(Record, receipt)
    stdout = str(record.get("stdout_excerpt", ""))
    stderr = str(record.get("stderr_excerpt", ""))
    outputs = cast(list[Record], record.get("outputs", []))
    body = stdout + ("\n" + stderr if stderr else "")
    return (
        f"Isolated command exited with {record.get('exit_code')}. "
        f"{len(outputs)} output file(s); cleanup={record.get('cleanup')}." + ("\n" + body if body else "")
    ).strip()


__all__ = ["CAPACITY", "IsolationCapabilities", "IsolationService", "ISOLATED_EXECUTE", "ISOLATION_STATUS"]
