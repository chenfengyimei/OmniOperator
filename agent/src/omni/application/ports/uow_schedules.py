"""UnitOfWork protocol mixin: schedules methods."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Protocol

from .base import Record, TurnAdmissionObserver


class UowSchedules(Protocol):
    def schedule_get(self, agent_id: str, schedule_id: str) -> Record: ...

    def schedule_page(
        self, agent_id: str, after: str = "", limit: int = 100, include_archived: bool = False
    ) -> list[Record]: ...

    def schedule_save(
        self,
        agent_id: str,
        name: str,
        enabled: bool,
        value: dict[str, object],
        tzdb_version: str,
        next_at: str | None,
        schedule_id: str | None = None,
        revision: int = 0,
        *,
        platform: str = "",
    ) -> Record: ...

    def schedule_archive(self, agent_id: str, schedule_id: str, revision: int) -> None: ...

    def schedule_output_excerpts(
        self, agent_id: str, schedule_id: str, refs: list[str], continuity: bool
    ) -> list[Record]: ...

    def schedule_history(self, agent_id: str, schedule_id: str, after: int = 0, limit: int = 50) -> list[Record]: ...

    def schedule_occurrences(
        self, agent_id: str, schedule_id: str, after: int = 0, limit: int = 50
    ) -> list[Record]: ...

    def schedule_candidates(self, after: str = "", limit: int = 16) -> list[Record]: ...

    def schedule_materialize(
        self, captured: Mapping[str, object], selection: Mapping[str, object] | None, tzdb_version: str
    ) -> Record | None: ...

    def schedule_enqueue(
        self,
        occurrence: Mapping[str, object],
        accept: Callable[[Mapping[str, object], str], Record],
        admission_observer: TurnAdmissionObserver | None = None,
    ) -> Record | None: ...

    def schedule_error(self, agent_id: str, schedule_id: str, code: str) -> None: ...

    def schedule_review(self, agent_id: str, schedule_id: str, occurrence_id: str, fingerprint: str) -> None: ...

    def schedule_cancel(self, agent_id: str, schedule_id: str, occurrence_id: str) -> str | None: ...
