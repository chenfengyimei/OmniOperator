"""One bounded scheduler; durable identities and admission are committed together."""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
from collections.abc import Awaitable, Callable, Mapping
from hashlib import sha256
from typing import cast

from ..domain.contracts import BusinessError
from ..domain.omniweave import AUTO_DECISION
from ..domain.scheduling import (
    CONTEXT_MISSING,
    CONTEXT_UNAVAILABLE,
    context_text,
    due_selection,
    excerpt,
    instant,
    next_due,
    schedule_value,
    timestamp,
)
from .omniweave import OmniWeaveService
from .ports import Clock, DatabasePort, Record, Timezones, TurnAdmissionObserver, TurnCancellation, UnitOfWork

log = logging.getLogger("omni.v2.scheduling")


class SchedulingService:
    def __init__(
        self,
        database: DatabasePort,
        clock: Clock,
        zones: Timezones,
        notify: Callable[[], None],
        cancel: Callable[[str, str], Awaitable[None]],
        platform: str = "",
        *,
        redact: Callable[[str], str],
        omniweave: OmniWeaveService | None = None,
    ) -> None:
        self._db, self._clock, self._zones = database, clock, zones
        self._notify, self._cancel = notify, cancel
        # Injected from composition; inner layers may not import the observability sink.
        self._redact = redact
        # Bound skill guidance is resolved against the same platform the run activates on.
        self._platform = platform
        self._omniweave = omniweave
        self._worker: asyncio.Task[None] | None = None
        self._wake = asyncio.Event()
        self._closing = False
        self._error = ""
        self._cursor = ""
        self._ticks = self._enqueued = 0
        self._last_tick: str | None = None

    async def save(
        self,
        agent_id: str,
        name: str,
        enabled: bool,
        value: dict[str, object],
        schedule_id: str | None = None,
        revision: int = 0,
    ) -> Record:
        if self._closing:
            raise BusinessError("scheduler_closing", "Scheduling is draining", status=503)
        value = schedule_value(value)
        zone = self._zones.resolve(str(value["timezone"]))
        now = self._clock.now()
        old = await self.get(agent_id, schedule_id) if schedule_id else None
        if value["kind"] == "interval" and value["start_at"] is None:
            value["start_at"] = timestamp(instant(now) + dt.timedelta(seconds=cast(float, value["interval_seconds"])))
        previous = cast(dict[str, object], old["progress"]) if old else {}
        boundary = max(now, str(previous.get("last_scheduled_at") or now))
        due = next_due(value, boundary, zone)
        if enabled and value["kind"] == "once" and due is None:
            raise BusinessError("schedule_in_past", "An enabled one-time schedule must be in the future", status=422)

        def persist(u: UnitOfWork) -> Record:
            if schedule_id:
                current = u.schedule_get(agent_id, schedule_id)
                progress = cast(dict[str, object], current["progress"])
                last = progress.get("last_scheduled_at")
                if last and str(last) > boundary:
                    raise BusinessError("revision_conflict", "Schedule advanced while editing; load it again")
            return u.schedule_save(
                agent_id, name, enabled, value, self._zones.version, due, schedule_id, revision, platform=self._platform
            )

        result = await self._db.write(persist)
        self._wake.set()
        return result

    async def get(self, agent_id: str, schedule_id: str) -> Record:
        return await self._db.read(lambda u: u.schedule_get(agent_id, schedule_id))

    async def page(
        self, agent_id: str, after: str = "", limit: int = 100, include_archived: bool = False
    ) -> list[Record]:
        return await self._db.read(lambda u: u.schedule_page(agent_id, after, limit, include_archived))

    async def history(self, agent_id: str, schedule_id: str, after: int = 0, limit: int = 50) -> list[Record]:
        return await self._db.read(lambda u: u.schedule_history(agent_id, schedule_id, after, limit))

    async def occurrences(self, agent_id: str, schedule_id: str, after: int = 0, limit: int = 50) -> list[Record]:
        return await self._db.read(lambda u: u.schedule_occurrences(agent_id, schedule_id, after, limit))

    async def archive(self, agent_id: str, schedule_id: str, revision: int) -> None:
        await self._db.write(lambda u: u.schedule_archive(agent_id, schedule_id, revision))
        self._wake.set()

    async def review(self, agent_id: str, schedule_id: str, occurrence_id: str, fingerprint: str) -> None:
        await self._db.write(lambda u: u.schedule_review(agent_id, schedule_id, occurrence_id, fingerprint))
        self._wake.set()

    async def cancel(self, agent_id: str, schedule_id: str, occurrence_id: str) -> None:
        run_id = await self._db.write(lambda u: u.schedule_cancel(agent_id, schedule_id, occurrence_id))
        if run_id:
            await self._cancel(agent_id, str(run_id))
        self._wake.set()

    async def tick(self) -> int:
        if self._closing:
            return 0
        rows = await self._db.read(lambda u: u.schedule_candidates(self._cursor))
        self._cursor = str(rows[-1]["id"]) if len(rows) == 16 else ""
        count = 0
        for row in rows:
            if self._closing:
                break
            agent, key = str(row["agent_id"]), str(row["id"])
            try:
                selection: dict[str, object] | None = None
                progress = cast(dict[str, object], row["progress"])
                definition = cast(dict[str, object], row["value"])
                next_at = progress.get("next_at")
                if next_at and str(next_at) <= self._clock.now():
                    selection = due_selection(
                        definition,
                        str(next_at),
                        self._clock.now(),
                        self._zones.resolve(str(definition["timezone"])),
                    )

                def admit(u: UnitOfWork) -> Record | None:
                    occurrence = u.schedule_materialize(row, selection, self._zones.version)
                    if occurrence is None:
                        return None

                    def accept(definition: Mapping[str, object], token: str) -> Record:
                        session = definition.get("session_id")
                        return u.accept_turn(
                            agent,
                            None if session is None else str(session),
                            token,
                            self._context_text(u, agent, key, definition),
                            {},
                            origin="schedule",
                            skill_ids=tuple(cast(list[str], definition.get("skills") or [])),
                            skill_platform=self._platform,
                        )

                    admission = (
                        self._schedule_admission(agent, key, str(occurrence["id"]))
                        if self._omniweave is not None
                        else None
                    )
                    return u.schedule_enqueue(occurrence, accept, admission_observer=admission)

                receipt = await self._db.write(admit)
                if receipt:
                    count += 1
                    self._notify()
            except BusinessError as exc:
                if exc.status >= 500:
                    raise
                await self._db.write(lambda u: u.schedule_error(agent, key, exc.code))
                log.warning(
                    "Schedule is blocked",
                    extra={"event": "schedule.blocked", "agent_id": agent, "operation_id": key, "error_code": exc.code},
                )
        self._ticks += 1
        self._enqueued += count
        self._last_tick = self._clock.now()
        return count

    def _context_text(self, unit: UnitOfWork, agent: str, key: str, definition: Mapping[str, object]) -> str:
        """Prefix the task with referenced job outputs; a plain schedule keeps its prompt verbatim."""
        prompt = str(definition["prompt"])
        refs = cast(list[str], definition.get("context_from") or [])
        continuity = bool(definition.get("continuity"))
        if not refs and not continuity:
            return prompt
        entries: list[tuple[str, str]] = []
        for row in unit.schedule_output_excerpts(agent, key, refs, continuity):
            text = row.get("text")
            if row["archived"]:
                value = CONTEXT_UNAVAILABLE
            elif not text:
                value = CONTEXT_MISSING
            else:
                # Redact before truncating: cutting first could leave a partial secret
                # that no longer matches the credential patterns.
                value = excerpt(self._redact(str(text)))
            entries.append((str(row["name"]) or str(row["id"]), value))
        return context_text(entries, prompt)

    async def _loop(self) -> None:
        while not self._closing:
            try:
                await self.tick()
                self._error = ""
            except asyncio.CancelledError:
                raise
            except Exception:
                self._error = "scheduler_failed"
                log.exception("Scheduler iteration failed", extra={"event": "worker.failed", "error_code": self._error})
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=0.5)
            except TimeoutError:
                pass
            self._wake.clear()

    def notify(self) -> None:
        self._wake.set()

    def start(self) -> None:
        if self._worker or self._closing:
            raise BusinessError("already_started", "Scheduler cannot start twice")
        self._worker = asyncio.create_task(self._loop(), name="omni-scheduler")

    def health(self) -> Record:
        return {
            "ready": bool(self._worker and not self._worker.done() and not self._closing and not self._error),
            "closing": self._closing,
            "error_code": self._error,
            "ticks": self._ticks,
            "enqueued": self._enqueued,
            "last_tick_at": self._last_tick,
            "batch_limit": 16,
            "tzdb_version": self._zones.version,
        }

    def _schedule_admission(self, agent_id: str, schedule_id: str, occurrence_id: str) -> TurnAdmissionObserver | None:
        """Rule-driven admission for schedule occurrences, decoupled from the OWA mode (spec §8).

        An explicit proactive rule for ``schedule:<id>`` decides on its own
        (``off`` never observes; ``observe``/``auto`` record with that decision).
        Without a rule the legacy OWA observe/dispatch behavior stands.
        """
        omniweave = self._omniweave
        if omniweave is None:
            return None
        owa_mode = omniweave.mode
        source_key = "schedule:" + schedule_id
        external_thread_key = sha256(f"schedule|{schedule_id}".encode()).hexdigest()

        def observe(unit: UnitOfWork, receipt: Record) -> TurnCancellation | None:
            rule = unit.omniweave_rule_get(agent_id, "schedule", source_key)
            if rule is not None:
                if rule["mode"] == "off":
                    return None
                # Takeover conditions (spec §8): an explicitly enabled auto rule on a
                # trusted registered source, a valid target session, the schedule's own
                # frequency and the source's read-only admission authority, with the OWA
                # mode able to dispatch. The decision is written inside the enqueue
                # transaction, so the occurrence runs through exactly one dispatch entry.
                takeover = str(rule["mode"]) == AUTO_DECISION and owa_mode == "dispatch"
                # The inbox key matches the enqueue token: one stable key per occurrence.
                return unit.omniweave_observe(
                    agent_id,
                    "schedule:" + occurrence_id,
                    str(receipt["run_id"]),
                    str(receipt["session_id"]),
                    duplicate=receipt.get("duplicate") is True,
                    dispatch=takeover,
                    source="schedule",
                    source_key=source_key,
                    external_thread_key=external_thread_key,
                    decision=str(rule["mode"]),
                    rule_id=str(rule["id"]),
                    catalog=omniweave.worker_readonly_catalog() if takeover else None,
                )
            if owa_mode == "off":
                return None
            # The inbox key matches the enqueue token: one stable key per occurrence.
            return unit.omniweave_observe(
                agent_id,
                "schedule:" + occurrence_id,
                str(receipt["run_id"]),
                str(receipt["session_id"]),
                duplicate=receipt.get("duplicate") is True,
                dispatch=False,
                source="schedule",
                source_key=source_key,
                external_thread_key=external_thread_key,
            )

        return observe

    def stop_accepting(self) -> None:
        self._closing = True
        self._wake.set()

    async def close(self, timeout_s: float = 5) -> bool:
        self.stop_accepting()
        if self._worker:
            done, pending = await asyncio.wait((self._worker,), timeout=max(0, timeout_s))
            if pending:
                return False
            for task in done:
                if not task.cancelled():
                    task.exception()
        return True
