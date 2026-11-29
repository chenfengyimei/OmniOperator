"""Immutable schedule definitions, durable due cursors and atomic occurrence admission."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import cast

from sqlalchemy import and_, func, insert, literal, or_, select, update

from ...application.ports import Record, TurnAdmissionObserver, UnitOfWork
from ...domain.contracts import BusinessError
from ...domain.scheduling import MAX_CONTEXT_DEPTH, MAX_CONTEXT_NODES
from ...domain.skills import PLATFORMS
from . import schema as s
from .delivery_predicates import pending_for_run
from .lease_repository import LeaseRepositories

FIELDS = ("kind", "timezone", "expression", "interval_seconds", "start_at", "session_id", "prompt", "misfire")


class ScheduleRepositories(LeaseRepositories):
    def _schedule_agent(self, agent_id: str) -> Record:
        row = self.connection.execute(select(s.agents).where(s.agents.c.id == agent_id)).mappings().first()
        if not row:
            raise BusinessError("agent_not_found", "Agent does not exist", status=404)
        return cast(Record, dict(row))

    def schedule_get(self, agent_id: str, schedule_id: str) -> Record:
        root = self._one(s.schedules, agent_id, schedule_id)
        revision = (
            self.connection.execute(
                select(s.schedule_revisions).where(
                    s.schedule_revisions.c.schedule_id == schedule_id,
                    s.schedule_revisions.c.revision == root["revision"],
                )
            )
            .mappings()
            .one()
        )
        progress = (
            self.connection.execute(
                select(s.schedule_progress).where(
                    s.schedule_progress.c.schedule_id == schedule_id,
                )
            )
            .mappings()
            .one()
        )
        return cast(
            Record,
            {
                **root,
                "value": {
                    **{k: revision[k] for k in FIELDS},
                    "continuity": bool(revision["continuity"]),
                    "skills": self._schedule_skills(agent_id, schedule_id, cast(int, revision["revision"])),
                    "context_from": self._schedule_context(agent_id, schedule_id, cast(int, revision["revision"])),
                },
                "tzdb_version": revision["tzdb_version"],
                "progress": dict(progress),
                "blocker": self.schedule_blocker(agent_id, schedule_id),
            },
        )

    def _schedule_skills(self, agent_id: str, schedule_id: str, revision: int) -> list[str]:
        return [
            str(row)
            for row in self.connection.execute(
                select(s.schedule_skills.c.skill_id)
                .where(
                    s.schedule_skills.c.agent_id == agent_id,
                    s.schedule_skills.c.schedule_id == schedule_id,
                    s.schedule_skills.c.revision == revision,
                )
                .order_by(s.schedule_skills.c.position)
            ).scalars()
        ]

    def _schedule_context(self, agent_id: str, schedule_id: str, revision: int) -> list[str]:
        return [
            str(row)
            for row in self.connection.execute(
                select(s.schedule_context_refs.c.ref_schedule_id)
                .where(
                    s.schedule_context_refs.c.agent_id == agent_id,
                    s.schedule_context_refs.c.schedule_id == schedule_id,
                    s.schedule_context_refs.c.revision == revision,
                )
                .order_by(s.schedule_context_refs.c.position)
            ).scalars()
        ]

    def schedule_output_excerpts(
        self, agent_id: str, schedule_id: str, refs: list[str], continuity: bool
    ) -> list[Record]:
        """Latest finished assistant output per referenced job, in position order.

        Only ``succeeded`` runs contribute: ``failed/cancelled/unknown/blocked`` outputs are never
        replayed into a new run's context. Missing and archived jobs stay listed so the caller can
        label them instead of silently dropping a declared dependency.
        """
        ids = [*refs, *(position for position in [schedule_id] if continuity)]
        if not ids:
            return []
        roots = {
            str(row["id"]): row
            for row in self.connection.execute(
                select(s.schedules.c.id, s.schedules.c.name, s.schedules.c.deleted_at).where(
                    s.schedules.c.agent_id == agent_id, s.schedules.c.id.in_(ids)
                )
            ).mappings()
        }
        latest: dict[str, str] = {}
        for owner, content in self.connection.execute(
            select(s.occurrences.c.schedule_id, s.messages.c.content)
            .select_from(s.occurrences)
            .join(s.runs, s.runs.c.id == s.occurrences.c.run_id)
            .join(s.messages, s.messages.c.run_id == s.runs.c.id)
            .where(
                s.occurrences.c.agent_id == agent_id,
                s.occurrences.c.schedule_id.in_(ids),
                s.runs.c.state == "succeeded",
                s.messages.c.role == "assistant",
                s.messages.c.deleted_at.is_(None),
            )
            .order_by(
                s.occurrences.c.schedule_id,
                s.occurrences.c.scheduled_at.desc(),
                s.messages.c.seq.desc(),
            )
        ).all():
            latest.setdefault(str(owner), str(content))
        return [
            {
                "id": key,
                "name": str(roots[key]["name"]) if key in roots else "",
                "text": latest.get(key),
                "archived": bool(roots[key]["deleted_at"]) if key in roots else True,
            }
            for key in ids
        ]

    def _current_context(self, agent_id: str, schedule_ids: list[str]) -> dict[str, list[str]]:
        """References of each live schedule at its current revision; bindings belong to a revision."""
        result: dict[str, list[str]] = {key: [] for key in schedule_ids}
        for owner, reference in self.connection.execute(
            select(s.schedule_context_refs.c.schedule_id, s.schedule_context_refs.c.ref_schedule_id)
            .join(
                s.schedules,
                and_(
                    s.schedules.c.id == s.schedule_context_refs.c.schedule_id,
                    s.schedules.c.agent_id == s.schedule_context_refs.c.agent_id,
                ),
            )
            .where(
                s.schedule_context_refs.c.agent_id == agent_id,
                s.schedule_context_refs.c.schedule_id.in_(schedule_ids),
                s.schedule_context_refs.c.revision == s.schedules.c.revision,
            )
            .order_by(s.schedule_context_refs.c.schedule_id, s.schedule_context_refs.c.position)
        ).all():
            result.setdefault(str(owner), []).append(str(reference))
        return result

    def _schedule_bindings(
        self, agent_id: str, schedule_id: str | None, skills: list[str], refs: list[str], platform: str
    ) -> dict[str, str]:
        """A binding must resolve before it is stored; cycles would feed outputs back into themselves."""
        revisions = self._checked_skills(agent_id, skills, platform)
        if refs:
            if schedule_id is not None and schedule_id in refs:
                raise BusinessError(
                    "invalid_context_ref", "A schedule cannot reference itself; use continuity", status=422
                )
            live = {
                str(row)
                for row in self.connection.execute(
                    select(s.schedules.c.id).where(
                        s.schedules.c.agent_id == agent_id,
                        s.schedules.c.id.in_(refs),
                        s.schedules.c.deleted_at.is_(None),
                    )
                ).scalars()
            }
            if live != set(refs):
                raise BusinessError(
                    "invalid_context_ref", "Context references must be live schedules of this agent", status=422
                )
            if schedule_id is not None:
                self._reject_context_cycle(agent_id, schedule_id, refs)
        return revisions

    def _checked_skills(self, agent_id: str, skills: list[str], platform: str) -> dict[str, str]:
        if not skills:
            return {}
        if platform not in PLATFORMS:
            raise BusinessError("skill_channel_unsupported", "This host cannot activate skills", status=422)
        rows = self.connection.execute(
            select(s.skills.c.id, s.skills.c.current_revision_id)
            .join(s.skill_manifests, s.skill_manifests.c.revision_id == s.skills.c.current_revision_id)
            .where(
                s.skills.c.agent_id == agent_id,
                s.skills.c.id.in_(skills),
                s.skills.c.state == "enabled",
                s.skill_manifests.c[platform].is_(True),
            )
        ).all()
        found = {str(row[0]): str(row[1]) for row in rows}
        if set(found) != set(skills):
            raise BusinessError(
                "invalid_skill", "Bindings require enabled skills that support this platform", status=422
            )
        return found

    def _reject_context_cycle(self, agent_id: str, schedule_id: str, refs: list[str]) -> None:
        """Bounded DFS; the saved schedule must not appear among its own transitive references."""
        frontier, seen, depth = list(refs), set[str](), 0
        while frontier and depth < MAX_CONTEXT_DEPTH and len(seen) < MAX_CONTEXT_NODES:
            if schedule_id in frontier:
                raise BusinessError(
                    "invalid_context_cycle", "Scheduled output references must not form a cycle", status=422
                )
            seen.update(frontier)
            frontier = [
                item
                for values in self._current_context(agent_id, frontier).values()
                for item in values
                if item not in seen
            ]
            depth += 1

    def schedule_page(
        self, agent_id: str, after: str = "", limit: int = 100, include_archived: bool = False
    ) -> list[Record]:
        self._schedule_agent(agent_id)
        ids = self.connection.execute(
            select(s.schedules.c.id)
            .where(
                s.schedules.c.agent_id == agent_id,
                s.schedules.c.id > after,
                or_(s.schedules.c.deleted_at.is_(None), literal(include_archived)),
            )
            .order_by(s.schedules.c.id)
            .limit(max(1, min(200, limit)))
        ).scalars()
        return [self.schedule_get(agent_id, cast(str, key)) for key in ids]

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
    ) -> Record:
        self._schedule_agent(agent_id)
        if not name.strip() or len(name) > 100 or type(enabled) is not bool:
            raise BusinessError("invalid_schedule", "A name and explicit enabled state are required", status=422)
        old = self.schedule_get(agent_id, schedule_id) if schedule_id else None
        if old and (old["revision"] != revision or old["deleted_at"]):
            raise BusinessError("revision_conflict", "Schedule changed or was archived")
        if not old and revision != 0:
            raise BusinessError("revision_conflict", "A new schedule requires revision zero")
        if not old and self.connection.execute(select(func.count()).select_from(s.schedules)).scalar_one() >= 4096:
            raise BusinessError("schedule_limit", "Schedule storage limit reached", status=429)
        active = (
            select(func.count())
            .select_from(s.schedules)
            .where(s.schedules.c.enabled.is_(True), s.schedules.c.deleted_at.is_(None))
        )
        if enabled and not (old and old["enabled"]) and self.connection.execute(active).scalar_one() >= 256:
            raise BusinessError("schedule_limit", "At most 256 schedules may be enabled", status=429)
        value = dict(value)
        skills = cast(list[str], value.pop("skills", []))
        refs = cast(list[str], value.pop("context_from", []))
        continuity = 1 if value.pop("continuity", False) else 0
        skill_revisions = self._schedule_bindings(agent_id, schedule_id, skills, refs, platform)
        session_id = cast(str | None, value["session_id"]) or (
            cast(str | None, cast(Record, old["value"])["session_id"]) if old else None
        )
        if session_id:
            if self._one(s.sessions, agent_id, session_id)["deleted_at"]:
                raise BusinessError("session_deleted", "Schedule target session was erased")
        else:
            session_id = self._record(s.sessions, {"title": name, "revision": 1, "next_seq": 0}, agent_id)["id"]
        value["session_id"] = session_id
        if old:
            self.connection.execute(
                update(s.schedules)
                .where(s.schedules.c.id == schedule_id)
                .values(
                    name=name,
                    enabled=enabled,
                    revision=revision + 1,
                )
            )
        else:
            root = self._record(s.schedules, {"name": name, "enabled": enabled, "revision": 1}, agent_id)
            schedule_id = cast(str, root["id"])
        definition = self._record(
            s.schedule_revisions,
            {
                "schedule_id": schedule_id,
                "revision": revision + 1,
                "name": name,
                "enabled": enabled,
                "tzdb_version": tzdb_version,
                "continuity": continuity,
                **value,
            },
            agent_id,
        )
        for position, skill_id in enumerate(skills, start=1):
            self._record(
                s.schedule_skills,
                {
                    "schedule_id": schedule_id,
                    "revision": revision + 1,
                    "position": position,
                    "skill_id": skill_id,
                    "revision_id": skill_revisions[skill_id],
                },
                agent_id,
            )
        for position, ref_schedule_id in enumerate(refs, start=1):
            self._record(
                s.schedule_context_refs,
                {
                    "schedule_id": schedule_id,
                    "revision": revision + 1,
                    "position": position,
                    "ref_schedule_id": ref_schedule_id,
                },
                agent_id,
            )
        progress = {
            "revision_id": definition["id"],
            "next_at": next_at if enabled else None,
            "error_code": "",
            "updated_at": self.clock.now(),
        }
        if old:
            self.connection.execute(
                update(s.schedule_progress)
                .where(s.schedule_progress.c.schedule_id == schedule_id)
                .values(**progress, revision=s.schedule_progress.c.revision + 1)
            )
        else:
            self.connection.execute(
                insert(s.schedule_progress).values(
                    schedule_id=schedule_id, agent_id=agent_id, sequence=0, reviewed_sequence=0, revision=1, **progress
                )
            )
        if not enabled:
            self.connection.execute(
                update(s.occurrences)
                .where(
                    s.occurrences.c.schedule_id == schedule_id,
                    s.occurrences.c.run_id.is_(None),
                    s.occurrences.c.state.in_(("pending", "blocked")),
                )
                .values(state="cancelled", error_code="schedule_disabled", updated_at=self.clock.now())
            )
        self.audit(agent_id, "schedule.saved", schedule_id, {"revision": revision + 1, "enabled": enabled})
        assert schedule_id is not None
        return self.schedule_get(agent_id, schedule_id)

    def schedule_archive(self, agent_id: str, schedule_id: str, revision: int) -> None:
        row = self.schedule_get(agent_id, schedule_id)
        if row["revision"] != revision or row["deleted_at"]:
            raise BusinessError("revision_conflict", "Schedule changed or was archived")
        self.connection.execute(
            update(s.schedules).where(s.schedules.c.id == schedule_id).values(deleted_at=self.clock.now())
        )
        self.connection.execute(
            update(s.schedule_progress)
            .where(s.schedule_progress.c.schedule_id == schedule_id)
            .values(
                next_at=None, error_code="", revision=s.schedule_progress.c.revision + 1, updated_at=self.clock.now()
            )
        )
        self.connection.execute(
            update(s.occurrences)
            .where(
                s.occurrences.c.schedule_id == schedule_id,
                s.occurrences.c.run_id.is_(None),
                s.occurrences.c.state.in_(("pending", "blocked")),
            )
            .values(state="cancelled", error_code="schedule_archived", updated_at=self.clock.now())
        )
        self.audit(agent_id, "schedule.archived", schedule_id, {"revision": revision})

    def schedule_history(self, agent_id: str, schedule_id: str, after: int = 0, limit: int = 50) -> list[Record]:
        self._one(s.schedules, agent_id, schedule_id)
        return [
            cast(Record, dict(r))
            for r in self.connection.execute(
                select(s.schedule_revisions)
                .where(
                    s.schedule_revisions.c.schedule_id == schedule_id,
                    s.schedule_revisions.c.revision > after,
                )
                .order_by(s.schedule_revisions.c.revision)
                .limit(min(200, max(1, limit)))
            ).mappings()
        ]

    def schedule_occurrences(self, agent_id: str, schedule_id: str, after: int = 0, limit: int = 50) -> list[Record]:
        self._one(s.schedules, agent_id, schedule_id)
        return [
            cast(Record, dict(r))
            for r in self.connection.execute(
                select(
                    s.occurrences,
                    s.runs.c.state.label("run_state"),
                    s.runs.c.error_code.label("run_error_code"),
                    s.schedule_revisions.c.revision.label("definition_revision"),
                    pending_for_run(cast(str, s.occurrences.c.run_id)).label("delivery_pending"),
                )
                .join(s.schedule_revisions, s.schedule_revisions.c.id == s.occurrences.c.revision_id)
                .outerjoin(s.runs, s.runs.c.id == s.occurrences.c.run_id)
                .where(
                    s.occurrences.c.schedule_id == schedule_id,
                    s.occurrences.c.sequence > after,
                )
                .order_by(s.occurrences.c.sequence)
                .limit(min(200, max(1, limit)))
            ).mappings()
        ]

    def schedule_candidates(self, after: str = "", limit: int = 16) -> list[Record]:
        pending = (
            select(s.occurrences.c.id)
            .where(
                s.occurrences.c.schedule_id == s.schedules.c.id,
                s.occurrences.c.state.in_(("pending", "blocked")),
                s.occurrences.c.run_id.is_(None),
            )
            .exists()
        )
        ids = self.connection.execute(
            select(s.schedules.c.agent_id, s.schedules.c.id)
            .join(
                s.schedule_progress,
                s.schedule_progress.c.schedule_id == s.schedules.c.id,
            )
            .join(s.agents, s.agents.c.id == s.schedules.c.agent_id)
            .where(
                s.schedules.c.id > after,
                s.schedules.c.enabled.is_(True),
                s.schedules.c.deleted_at.is_(None),
                s.agents.c.enabled.is_(True),
                or_(s.schedule_progress.c.next_at <= self.clock.now(), pending),
            )
            .order_by(s.schedules.c.id)
            .limit(min(16, max(1, limit)))
        ).all()
        return [self.schedule_get(cast(str, agent), cast(str, key)) for agent, key in ids]

    def schedule_materialize(
        self, captured: Mapping[str, object], selection: Mapping[str, object] | None, tzdb_version: str
    ) -> Record | None:
        agent, key = cast(str, captured["agent_id"]), cast(str, captured["id"])
        row = self.schedule_get(agent, key)
        if row["deleted_at"] or not row["enabled"] or row["revision"] != captured["revision"]:
            return None
        progress = cast(Record, row["progress"])
        if progress["error_code"] == "restored_schedule_paused":
            return None
        if not self._schedule_agent(agent)["enabled"]:
            return None
        error = "timezone_data_changed" if row["tzdb_version"] != tzdb_version else ""
        blocker = cast(Record | None, row["blocker"])
        if blocker and blocker["reason"] == "unknown":
            error = "previous_outcome_unknown"
        if error:
            self.schedule_error(agent, key, error)
            return None
        if blocker:
            if blocker["run_id"]:
                return None
            pending = self._one(s.occurrences, agent, cast(str, blocker["id"]))
            return cast(
                Record,
                {
                    **pending,
                    "value": dict(self._one(s.schedule_revisions, agent, cast(str, pending["revision_id"]))),
                },
            )
        if selection is None or progress["revision"] != cast(Record, captured["progress"])["revision"]:
            return None
        if progress["next_at"] is None or cast(str, progress["next_at"]) > self.clock.now():
            return None
        if cast(str, selection["scheduled_at"]) > self.clock.now():
            return None
        if progress["last_scheduled_at"] and cast(str, selection["scheduled_at"]) <= cast(
            str, progress["last_scheduled_at"]
        ):
            raise BusinessError("invalid_schedule_cursor", "Schedule cannot repeat a previous due identity")
        occurrence = self._record(
            s.occurrences,
            {
                "schedule_id": key,
                "revision_id": progress["revision_id"],
                "sequence": cast(int, progress["sequence"]) + 1,
                "state": "pending",
                "error_code": "",
                "updated_at": self.clock.now(),
                **{k: selection[k] for k in ("scheduled_at", "local_time", "coalesced_from")},
            },
            agent,
        )
        self.connection.execute(
            update(s.schedule_progress)
            .where(s.schedule_progress.c.schedule_id == key)
            .values(
                next_at=selection["next_at"],
                last_scheduled_at=selection["scheduled_at"],
                sequence=occurrence["sequence"],
                revision=s.schedule_progress.c.revision + 1,
                error_code="",
                updated_at=self.clock.now(),
            )
        )
        self.audit(
            agent,
            "schedule.due",
            cast(str, occurrence["id"]),
            {"schedule_id": key, "sequence": occurrence["sequence"]},
        )
        return {**occurrence, "value": row["value"]}

    def schedule_error(self, agent_id: str, schedule_id: str, code: str) -> None:
        self._one(s.schedules, agent_id, schedule_id)
        self.connection.execute(
            update(s.schedule_progress)
            .where(s.schedule_progress.c.schedule_id == schedule_id)
            .values(error_code=code, updated_at=self.clock.now())
        )

    def schedule_enqueue(
        self,
        occurrence: Mapping[str, object],
        accept: Callable[[Mapping[str, object], str], Record],
        admission_observer: TurnAdmissionObserver | None = None,
    ) -> Record | None:
        """A savepoint keeps the due ledger even when admission fails before commit."""
        agent, key = cast(str, occurrence["agent_id"]), cast(str, occurrence["id"])
        try:
            with self.connection.begin_nested():
                receipt = accept(cast(Mapping[str, object], occurrence["value"]), "schedule:" + key)
                if admission_observer is not None:
                    cancellation = admission_observer(cast(UnitOfWork, self), receipt)
                    # Scheduled observations never carry goal updates, so no cancellation follows.
                    if cancellation is not None:
                        raise BusinessError(
                            "owa_schedule_cancellation_unsupported", "Scheduled admissions cannot cancel runs"
                        )
                self.connection.execute(
                    update(s.occurrences)
                    .where(s.occurrences.c.id == key)
                    .values(
                        state="enqueued",
                        run_id=receipt["run_id"],
                        error_code="",
                        updated_at=self.clock.now(),
                    )
                )
                self.schedule_error(agent, cast(str, occurrence["schedule_id"]), "")
                self.audit(agent, "schedule.enqueued", key, {"run_id": receipt["run_id"]})
                return receipt
        except BusinessError as exc:
            self.connection.execute(
                update(s.occurrences)
                .where(s.occurrences.c.id == key)
                .values(
                    state="blocked",
                    error_code=exc.code,
                    updated_at=self.clock.now(),
                )
            )
            self.schedule_error(agent, cast(str, occurrence["schedule_id"]), exc.code)
            return None

    def schedule_review(self, agent_id: str, schedule_id: str, occurrence_id: str, fingerprint: str) -> None:
        row = self.schedule_get(agent_id, schedule_id)
        blocker = cast(Record | None, row["blocker"])
        if (
            not blocker
            or blocker["id"] != occurrence_id
            or blocker["reason"] != "unknown"
            or blocker["fingerprint"] != fingerprint
        ):
            raise BusinessError("review_conflict", "Unknown outcome changed; inspect the current records again")
        for item in cast(list[Record], blocker["items"]):
            column = {"model_calls": "model_call_id", "actions": "action_id", "outbox": "delivery_id"}[
                cast(str, item["kind"])
            ]
            self._record(
                s.schedule_reviews,
                {
                    "occurrence_id": occurrence_id,
                    column: item["id"],
                    "state": item["state"],
                    "delivery_revision": item["revision"] if item["kind"] == "outbox" else None,
                    "fingerprint": fingerprint,
                    "review_epoch": cast(Record, row["progress"])["review_epoch"],
                },
                agent_id,
            )
        self.connection.execute(
            update(s.schedule_progress)
            .where(s.schedule_progress.c.schedule_id == schedule_id)
            .values(
                reviewed_sequence=max(
                    cast(int, cast(Record, row["progress"])["reviewed_sequence"]),
                    cast(int, blocker["sequence"]),
                ),
                revision=s.schedule_progress.c.revision + 1,
                error_code="",
                updated_at=self.clock.now(),
            )
        )
        self.audit(
            agent_id,
            "schedule.continuation_reviewed",
            occurrence_id,
            {"fingerprint": fingerprint, "sequence": blocker["sequence"], "unknown_records_preserved": True},
        )

    def schedule_cancel(self, agent_id: str, schedule_id: str, occurrence_id: str) -> str | None:
        self._one(s.schedules, agent_id, schedule_id)
        row = self._one(s.occurrences, agent_id, occurrence_id)
        if row["schedule_id"] != schedule_id:
            raise BusinessError("not_found", "Occurrence does not belong to this schedule", status=404)
        if not row["run_id"] and row["state"] in {"pending", "blocked"}:
            self.connection.execute(
                update(s.occurrences)
                .where(s.occurrences.c.id == occurrence_id)
                .values(state="cancelled", error_code="owner_cancelled", updated_at=self.clock.now())
            )
        self.audit(agent_id, "schedule.occurrence_cancel_requested", occurrence_id, {"run_id": row["run_id"]})
        return cast(str | None, row["run_id"])
