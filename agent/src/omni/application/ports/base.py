"""Application ports split by domain; the package re-exports the public surface."""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import TYPE_CHECKING, Protocol, TypedDict, TypeVar

from ...domain.contracts import JSON, Outcome

if TYPE_CHECKING:
    from .uow import UnitOfWork

T = TypeVar("T")


Record = dict[str, JSON]

TurnCancellation = tuple[list[str], list[str]]
TurnAdmissionObserver = Callable[["UnitOfWork", Record], "TurnCancellation | None"]


class MessagePage(TypedDict):
    items: list[Record]
    next_before: int | None
    erasure_count: int


class MetricsPort(Protocol):
    def observe(self, operation: str, outcome: str, seconds: float) -> bool: ...
    def snapshot(self) -> Record: ...


class DiagnosticPort(Protocol):
    async def describe(self) -> Record: ...
    async def bundle(self, information: Record) -> bytes: ...
    async def log_page(self, filters: Record) -> Record: ...
    async def debug_snapshot(self) -> Record: ...
    async def debug_start(self, agent_id: str, operation_id: str, duration_s: int) -> Record: ...
    async def debug_stop(self, reason: str) -> Record: ...
    async def debug_maintenance(self) -> Record: ...
    async def debug_logs(self, agent_id: str, operation_id: str, filters: Record) -> Record: ...
    async def close(self, timeout_s: float) -> bool: ...


class Clock(Protocol):
    def now(self) -> str: ...
    def monotonic(self) -> float: ...


class Ids(Protocol):
    def new(self) -> str: ...


class Timezones(Protocol):
    version: str

    def resolve(self, key: str) -> dt.tzinfo: ...


class SpanReport(Protocol):
    def result(self, outcome: Outcome) -> None: ...


class Observer(Protocol):
    def context(self, **fields: str) -> AbstractContextManager[None]: ...
    def span(self, name: str) -> AbstractContextManager[SpanReport | None]: ...
