"""Injectable isolation backend and container-engine runner for offline tests; never starts a container."""

from __future__ import annotations

import asyncio
import copy
from collections.abc import Awaitable, Callable
from typing import cast

from omni.adapters.platform.runtime.isolation import CommandResult, EngineCommandError
from omni.application.ports import Record
from omni.domain.contracts import BusinessError
from omni.domain.execution_isolation import probe_declarations, probe_limitations, target_record

IMAGE = "omnioperator:v2-local"
IMAGE_ID = "sha256:" + "a" * 64


def isolate_probe(*, available: bool = True, reason: str = "container_engine_unavailable") -> Record:
    return {
        "format": "omni-isolation-probe-1",
        "platform": "win32",
        "backend": "docker",
        "state": "available" if available else "unavailable",
        "engine_version": "27.1.0" if available else "",
        "image": IMAGE if available else "",
        "image_id": IMAGE_ID if available else "",
        "reason": "" if available else reason,
        "limitations": list(probe_limitations()),
        "checked_at": "2026-12-07T00:00:00+00:00",
    }


def isolate_target() -> Record:
    return target_record(
        {
            "backend": "docker",
            "platform": "win32",
            "image": IMAGE,
            "image_id": IMAGE_ID,
            "engine_version": "27.1.0",
            "protocol": "container-cli-1",
        }
    )


def isolate_receipt(
    *,
    exit_code: int | None = 0,
    timed_out: bool = False,
    cancelled: bool = False,
    stdout: str = "isolated output",
    stderr: str = "",
    outputs: list[Record] | None = None,
    duration_ms: int = 12,
    cleanup: str = "complete",
    error_code: str = "",
) -> Record:
    return {
        "exit_code": exit_code,
        "timed_out": timed_out,
        "cancelled": cancelled,
        "stdout": stdout,
        "stderr": stderr,
        "outputs": outputs or [{"name": "result.txt", "bytes": 8, "sha256": "b" * 64}],
        "duration_ms": duration_ms,
        "cleanup": cleanup,
        "error_code": error_code,
    }


class FakeIsolationBackend:
    """A test backend that records the protocol; no engine command or container is ever run."""

    kind = "container"

    def __init__(
        self,
        *,
        available: bool = True,
        reason: str = "container_engine_unavailable",
        response: Record | None = None,
        cleanup_complete: bool = True,
        cancel_complete: bool = True,
        block: asyncio.Event | None = None,
        on_gate: Callable[[Callable[[], Awaitable[None]]], Awaitable[None]] | None = None,
    ) -> None:
        self.available = available
        self.reason = reason
        self.response_template = response or {
            "dispatched": True,
            "error_code": "",
            "container_ref": "c" * 64,
            "cleanup_complete": cleanup_complete,
            "cleanup_reason": "" if cleanup_complete else "isolation_cleanup_unproven",
            "receipt": isolate_receipt(cleanup="complete" if cleanup_complete else "failed"),
        }
        self.cleanup_complete = cleanup_complete
        self.cancel_complete = cancel_complete
        self.block = block
        self.on_gate = on_gate
        self.probe_calls = 0
        self.executions: list[Record] = []
        self.cancel_calls: list[str] = []
        self.cleanup_calls: list[str] = []
        self.started = asyncio.Event()
        self.closed = False

    def declaration(self) -> Record:
        return {
            "kind": "container",
            "platform": "win32",
            "declared": list(probe_declarations()),
            "limitations": list(probe_limitations()),
            "verified": False,
        }

    async def probe(self) -> Record:
        self.probe_calls += 1
        return isolate_probe(available=self.available, reason=self.reason)

    async def target(self) -> Record:
        if not self.available:
            raise BusinessError("isolation_unavailable", "Isolated execution is unavailable", status=503)
        return isolate_target()

    async def execute(
        self,
        request: Record,
        *,
        on_started: Callable[[Record], Awaitable[None]],
        before_dispatch: Callable[[], Awaitable[None]],
    ) -> Record:
        self.executions.append(copy.deepcopy(request))
        await before_dispatch()
        if self.on_gate is not None:
            await self.on_gate(before_dispatch)
        await on_started({"container_ref": "c" * 64})
        self.started.set()
        if self.block is not None:
            await self.block.wait()
        return copy.deepcopy(self.response_template)

    async def cancel(self, job_id: str, timeout_s: float = 10) -> Record:
        self.cancel_calls.append(job_id)
        return {
            "complete": self.cancel_complete,
            "reason_code": "isolation_cancelled" if self.cancel_complete else "isolation_cleanup_unproven",
            "container_ref": "c" * 64,
        }

    async def cleanup(self, job_id: str, timeout_s: float = 30) -> Record:
        self.cleanup_calls.append(job_id)
        return {
            "complete": self.cleanup_complete,
            "reason_code": "isolation_container_absent" if self.cleanup_complete else "isolation_cleanup_unproven",
            "container_ref": "c" * 64,
        }

    async def close(self, timeout_s: float) -> bool:
        self.closed = True
        return True


class FakeEngine:
    """Deterministic local container-engine command contract with recorded argv."""

    def __init__(
        self,
        *,
        daemon: bool = True,
        image_present: bool = True,
        wait_error: str = "",
        rm_fails: bool = False,
        create_fails: bool = False,
    ) -> None:
        self.daemon = daemon
        self.image_present = image_present
        self.wait_error = wait_error
        self.rm_fails = rm_fails
        self.create_fails = create_fails
        self.calls: list[list[str]] = []
        self.containers: set[str] = set()

    async def __call__(self, argv: list[str], timeout: float) -> CommandResult:
        self.calls.append(list(argv))
        sub = argv[1:]
        if sub[:1] == ["version"]:
            return CommandResult(0, "27.1.0\n", "") if self.daemon else CommandResult(1, "", "daemon down")
        if sub[:2] == ["image", "inspect"]:
            return CommandResult(0, IMAGE_ID + "\n", "") if self.image_present else CommandResult(1, "", "no image")
        if sub[:1] == ["create"]:
            if self.create_fails:
                return CommandResult(1, "", "create failed")
            name = sub[sub.index("--name") + 1]
            self.containers.update({name, "c" * 64})
            return CommandResult(0, "c" * 64 + "\n", "")
        if sub[:1] == ["start"] and sub[1] in self.containers:
            return CommandResult(0, "", "")
        if sub[:1] == ["wait"]:
            if self.wait_error:
                raise EngineCommandError(self.wait_error)
            return CommandResult(0, "0\n", "")
        if sub[:1] == ["kill"] or sub[:1] == ["stop"]:
            return CommandResult(0, "", "")
        if sub[:1] == ["logs"]:
            return CommandResult(0, "isolated output\n", "")
        if sub[:1] == ["cp"]:
            return CommandResult(0, "", "")
        if sub[:1] == ["rm"]:
            if self.rm_fails:
                return CommandResult(1, "", "daemon failure")
            name = sub[-1]
            if name not in self.containers:
                return CommandResult(1, "", "Error: No such container: " + name)
            self.containers.discard(name)
            return CommandResult(0, name + "\n", "")
        if sub[:1] == ["inspect"]:
            if "{{.State.ExitCode}}" in sub:
                return CommandResult(0, "137\n", "")
            name = sub[-1]
            if name in self.containers:
                return CommandResult(0, "c" * 64 + "\n", "")
            return CommandResult(1, "", "Error: No such object: " + name)
        raise AssertionError(f"unexpected engine command: {argv}")

    def create_call(self) -> list[str]:
        return next(call for call in self.calls if call[1:2] == ["create"])


def receipt_result(**changes: object) -> Record:
    response: Record = {
        "dispatched": True,
        "error_code": "",
        "container_ref": "c" * 64,
        "cleanup_complete": True,
        "cleanup_reason": "",
        "receipt": isolate_receipt(),
    }
    response.update(cast(Record, changes))
    return response
