"""Failure-path regressions for the OmniWeave engineering-copy bindings.

The strict type gate flagged ``except BusinessError:`` blocks that referenced the
unbound name ``exc`` while recording a workspace failure or capture detail. Those
paths must persist the original business code and re-raise (or record the capture
error) instead of raising ``NameError`` and hiding the real failure.
"""

from __future__ import annotations

import asyncio
from typing import Any, cast

import pytest

from omni.application.omniweave import OmniWeaveService
from omni.domain.contracts import BusinessError


class _Unit:
    def __init__(
        self, calls: list[tuple[str, tuple[Any, ...]]], sources: list[dict[str, Any]], binding: dict[str, Any] | None
    ) -> None:
        self.calls = calls
        self.sources = sources
        self.binding = binding

    def omniweave_workspace_sources_for(self, agent_id: str, binding: dict[str, Any]) -> list[dict[str, Any]]:
        return self.sources

    def omniweave_worker_workspace_binding(self, agent_id: str, run_id: str) -> dict[str, Any] | None:
        return self.binding

    def omniweave_workspace_captured(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("captured", (*args, kwargs)))
        return {
            "patch_sha256": kwargs.get("patch_sha256", ""),
            "changed_files": kwargs.get("changed_files", []),
            "detail": kwargs.get("detail", {}),
            "baseline": "base",
        }

    def omniweave_workspace_failed(self, agent_id: str, binding_id: str, error_code: str) -> None:
        self.calls.append(("failed", (agent_id, binding_id, error_code)))

    def omniweave_workspace_detail(self, agent_id: str, binding_id: str, detail: dict[str, Any]) -> None:
        self.calls.append(("detail", (agent_id, binding_id, detail)))


class _Database:
    def __init__(
        self,
        calls: list[tuple[str, tuple[Any, ...]]],
        *,
        sources: list[dict[str, Any]] | None = None,
        binding: dict[str, Any] | None = None,
    ) -> None:
        self.unit = _Unit(calls, sources or [], binding)

    async def write(self, operation: Any) -> Any:
        return operation(self.unit)

    async def read(self, operation: Any) -> Any:
        return operation(self.unit)

    async def close(self) -> None:
        return None


class _Checkouts:
    def __init__(
        self,
        *,
        capture_error: BusinessError | None = None,
        materialize_error: BusinessError | None = None,
        captured: dict[str, Any] | None = None,
    ) -> None:
        self.capture_error = capture_error
        self.materialize_error = materialize_error
        self.captured = captured or {
            "patch_sha256": "sha",
            "changed_files": [],
            "baseline": "base",
            "detail": {"patch": ""},
        }

    def prepare(self, run_id: str) -> str:
        return "workspace"

    async def prepare_repository(self, run_id: str, repo: str, base: str) -> dict[str, Any]:
        return {"workspace": "workspace", "baseline": base}

    async def capture_patch(self, workspace: str, baseline: str) -> dict[str, Any]:
        if self.capture_error is not None:
            raise self.capture_error
        return self.captured

    async def materialize_verification(self, run_id: str, repo: str, baseline: str, patches: Any) -> dict[str, Any]:
        if self.materialize_error is not None:
            raise self.materialize_error
        return {"workspace": "copy", "baseline": baseline, "applied": [], "conflicts": []}


async def _cancel(agent_id: str, run_id: str) -> None:
    return None


def _service(database: _Database, checkouts: _Checkouts) -> OmniWeaveService:
    return OmniWeaveService(
        mode="dispatch",
        database=cast(Any, database),
        notify=lambda: None,
        objects=cast(Any, None),
        cancel_run=_cancel,
        checkouts=cast(Any, checkouts),
    )


def _binding(**changes: Any) -> dict[str, Any]:
    value: dict[str, Any] = {
        "id": "binding-1",
        "status": "prepared",
        "workspace": "workspace",
        "baseline": "base",
        "task_run_id": "run-1",
        "repo": "repo",
        "base": "base",
    }
    value.update(changes)
    return value


def test_capture_failure_records_code_and_reraises_the_business_error():
    calls: list[tuple[str, tuple[Any, ...]]] = []
    failure = BusinessError("worker_capture_failed", "capture failed", status=409)
    service = _service(_Database(calls), _Checkouts(capture_error=failure))

    with pytest.raises(BusinessError) as caught:
        asyncio.run(service._capture_isolated("agent-1", _binding()))

    assert caught.value is failure
    assert calls == [("failed", ("agent-1", "binding-1", "worker_capture_failed"))]


def test_retryable_capture_failure_keeps_binding_usable_and_reraises():
    calls: list[tuple[str, tuple[Any, ...]]] = []
    failure = BusinessError("worker_capture_busy", "index locked", retryable=True)
    service = _service(_Database(calls), _Checkouts(capture_error=failure))

    with pytest.raises(BusinessError) as caught:
        asyncio.run(service._capture_isolated("agent-1", _binding()))

    assert caught.value is failure
    assert calls == []


def test_verification_source_capture_failure_records_failed_verification_binding():
    calls: list[tuple[str, tuple[Any, ...]]] = []
    failure = BusinessError("worker_capture_failed", "capture failed", status=409)
    source = _binding(id="source-1", task_key="alpha")
    database = _Database(calls, sources=[source])
    service = _service(database, _Checkouts(capture_error=failure))

    with pytest.raises(BusinessError) as caught:
        asyncio.run(service._materialize_verification("agent-1", _binding(id="verify-1", mode="verify")))

    assert caught.value is failure
    assert ("failed", ("agent-1", "verify-1", "worker_capture_failed")) in calls


def test_materialize_failure_records_failed_binding_and_preserves_the_error():
    calls: list[tuple[str, tuple[Any, ...]]] = []
    failure = BusinessError("worker_verify_materialize_failed", "copy failed", status=503)
    source = _binding(id="source-1", task_key="alpha")
    database = _Database(calls, sources=[source])
    service = _service(database, _Checkouts(materialize_error=failure))

    with pytest.raises(BusinessError) as caught:
        asyncio.run(service._materialize_verification("agent-1", _binding(id="verify-1", mode="verify")))

    assert caught.value is failure
    assert ("failed", ("agent-1", "verify-1", "worker_verify_materialize_failed")) in calls


def test_finish_worker_turn_records_capture_error_in_binding_detail():
    calls: list[tuple[str, tuple[Any, ...]]] = []
    failure = BusinessError("worker_capture_failed", "capture failed", status=409)
    database = _Database(calls, binding=_binding(mode="isolated"))
    service = _service(database, _Checkouts(capture_error=failure))

    asyncio.run(service.finish_worker_turn("agent-1", "run-1"))

    assert ("failed", ("agent-1", "binding-1", "worker_capture_failed")) in calls
    details = [call for call in calls if call[0] == "detail"]
    assert details[-1][1][2] == {"capture_error": "worker_capture_failed", "capture_run": "run-1"}
