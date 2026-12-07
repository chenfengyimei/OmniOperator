"""Derive, persist and validate source-tagged project handoffs in short transactions.

Derivation only reads already persisted facts: versioned goals, captured settings/workspace,
owner memory revisions, context summaries, action receipts, session task plans and shared
OmniWeave artifacts. A persisted handoff keeps its sources so owner erasure can scrub copied
fact bodies and a Worker only ever receives its own approved ticket fragment.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping, Sequence
from typing import cast

from sqlalchemy import Select, delete, func, literal_column, or_, select, update

from ...application.ports import Record
from ...domain.project_context import (
    HANDOFF_FACT_CHARS,
    build_handoff,
    fact,
    handoff_summary,
    stale_codes,
)
from . import schema as s
from .omniweave_artifacts import current_artifact_version
from .omniweave_attempts import task_for_run
from .omniweave_authority import mandate
from .repository_base import RepositoryBase

LIVE_JOB_STATES = ("queued", "running", "cancelling")
UNRESOLVED_ACTION_STATES = ("pending", "approved", "executing", "unknown")
OPEN_TODO_STATES = ("pending", "in_progress")
DECISION_MEMORY_KINDS = ("fact", "resident", "profile")
PROJECT_HANDOFF_LIMIT = 200
NEW_SESSION_MESSAGES = 1


def _document(value: object) -> Mapping[str, object]:
    return cast(Mapping[str, object], value) if isinstance(value, dict) else {}


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _excerpt(value: object, limit: int = HANDOFF_FACT_CHARS) -> str:
    text = _text(value).strip()
    return text[:limit]


class ProjectContextRepositories(RepositoryBase):
    # ---------------------------------------------------------------- scope helpers

    def _private_sessions(self, agent_id: str) -> Select[tuple[str]]:
        """Worker attempt Sessions are internal scope; they never feed an owner handoff."""
        return (
            select(s.runs.c.session_id)
            .join(s.owa_task_attempts, s.owa_task_attempts.c.run_id == s.runs.c.id)
            .where(s.runs.c.agent_id == agent_id, s.owa_task_attempts.c.agent_id == agent_id)
        )

    def _captured_workspace(self, agent_id: str, session_id: str = "") -> str:
        if session_id:
            self._one(s.sessions, agent_id, session_id)
            row = self.connection.execute(
                select(s.settings_revisions.c.workspace)
                .join(s.runs, s.runs.c.settings_revision_id == s.settings_revisions.c.id)
                .where(
                    s.runs.c.agent_id == agent_id,
                    s.runs.c.session_id == session_id,
                    s.settings_revisions.c.agent_id == agent_id,
                )
                .order_by(literal_column("runs.rowid").desc())
                .limit(1)
            ).first()
            if row is not None:
                return str(row[0])
        settings = cast(Record, self.settings(agent_id)["value"])
        return str(settings.get("workspace") or "")

    def project_handoff_workspace(self, agent_id: str, session_id: str = "") -> str:
        return self._captured_workspace(agent_id, session_id)

    def _project_runs(
        self, agent_id: str, project_key: str, exclude_run_id: str = ""
    ) -> Select[tuple[str, str, str, str]]:
        private = self._private_sessions(agent_id)
        conditions = [
            s.runs.c.agent_id == agent_id,
            s.settings_revisions.c.agent_id == agent_id,
            s.settings_revisions.c.workspace == project_key,
            ~s.runs.c.session_id.in_(private),
        ]
        if exclude_run_id:
            # A brand-new session already carries its own request; the handoff retrieves
            # the project state that existed *before* this turn started.
            conditions.append(s.runs.c.id != exclude_run_id)
        return (
            select(s.runs.c.id, s.runs.c.session_id, s.runs.c.created_at, s.runs.c.input_message_id)
            .join(s.settings_revisions, s.settings_revisions.c.id == s.runs.c.settings_revision_id)
            .where(*conditions)
        )

    def _project_run_ids(self, agent_id: str, project_key: str, exclude_run_id: str = "") -> Select[tuple[str]]:
        return self._project_runs(agent_id, project_key, exclude_run_id).with_only_columns(s.runs.c.id)

    def _project_sessions(self, agent_id: str, project_key: str, exclude_run_id: str = "") -> list[str]:
        rows = self.connection.execute(
            self._project_runs(agent_id, project_key, exclude_run_id).with_only_columns(s.runs.c.session_id).distinct()
        ).scalars()
        return [str(row) for row in rows]

    # ---------------------------------------------------------------- derivation

    def _goal(self, agent_id: str, project_key: str, exclude_run_id: str = "") -> Record | None:
        """Current versioned OWA goal in this project, else the latest captured request."""
        private = self._private_sessions(agent_id)
        conditions = [
            s.owa_tickets.c.agent_id == agent_id,
            s.runs.c.agent_id == agent_id,
            s.settings_revisions.c.agent_id == agent_id,
            s.settings_revisions.c.workspace == project_key,
            ~s.runs.c.session_id.in_(private),
        ]
        if exclude_run_id:
            conditions.append(s.runs.c.id != exclude_run_id)
        ticket = (
            self.connection.execute(
                select(s.owa_tickets.c.id, s.owa_tickets.c.root_ticket_id, s.owa_tickets.c.goal_version)
                .join(s.runs, s.runs.c.id == s.owa_tickets.c.run_id)
                .join(s.settings_revisions, s.settings_revisions.c.id == s.runs.c.settings_revision_id)
                .where(*conditions)
                .order_by(literal_column("owa_tickets.rowid").desc())
                .limit(1)
            )
            .mappings()
            .first()
        )
        if ticket is not None:
            root = str(ticket["root_ticket_id"] or ticket["id"])
            current = (
                self.connection.execute(
                    select(s.owa_tickets)
                    .where(
                        s.owa_tickets.c.agent_id == agent_id,
                        or_(s.owa_tickets.c.id == root, s.owa_tickets.c.root_ticket_id == root),
                    )
                    .order_by(s.owa_tickets.c.goal_version.desc())
                    .limit(1)
                )
                .mappings()
                .one()
            )
            run = self._one(s.runs, agent_id, str(current["run_id"]))
            message = self._one(s.messages, agent_id, str(run["input_message_id"]))
            content = "" if message["deleted_at"] else _excerpt(message["content"])
            if content:
                return {
                    "content": content,
                    # The goal body is copied text, so its erasure witness is the message;
                    # the Goal version/ticket identity remain handoff-level metadata.
                    "source_kind": "message",
                    "source_id": str(message["id"]),
                    "source_version": str(message["seq"]),
                    "goal_version": int(current["goal_version"]),
                    "ticket_version": int(current["goal_version"]),
                    "ticket_id": str(current["id"]),
                    "run_id": str(current["run_id"]),
                    "session_id": str(run["session_id"]),
                }
        latest = (
            self.connection.execute(
                self._project_runs(agent_id, project_key, exclude_run_id)
                .order_by(literal_column("runs.rowid").desc())
                .limit(1)
            )
            .mappings()
            .first()
        )
        if latest is None:
            return None
        message = self._one(s.messages, agent_id, str(latest["input_message_id"]))
        if message["deleted_at"]:
            return None
        content = _excerpt(message["content"])
        if not content:
            return None
        return {
            "content": content,
            "source_kind": "message",
            "source_id": str(message["id"]),
            "source_version": str(message["seq"]),
            "goal_version": 0,
            "ticket_id": "",
            "run_id": str(latest["id"]),
            "session_id": str(latest["session_id"]),
        }

    def _decision_facts(self, agent_id: str, project_key: str, sessions: Sequence[str]) -> list[dict[str, object]]:
        decisions: list[dict[str, object]] = []
        if sessions:
            summaries = self.connection.execute(
                select(
                    s.summaries.c.id,
                    s.summaries.c.revision,
                    s.summaries.c.content,
                    s.summaries.c.session_id,
                    s.summaries.c.first_seq,
                    s.summaries.c.last_seq,
                )
                .join(s.sessions, s.sessions.c.id == s.summaries.c.session_id)
                .where(
                    s.summaries.c.agent_id == agent_id,
                    s.summaries.c.session_id.in_(sessions),
                    s.summaries.c.state == "ready",
                    s.summaries.c.session_epoch == s.sessions.c.content_epoch,
                )
                .order_by(s.summaries.c.created_at.desc(), literal_column("summaries.rowid").desc())
                .limit(3)
            ).mappings()
            for row in summaries:
                decisions.append(
                    fact(
                        "decision",
                        f"持久摘要覆盖序列 {row['first_seq']}–{row['last_seq']}：" + _text(row["content"]),
                        source_kind="summary",
                        source_id=str(row["id"]),
                        source_version=str(row["revision"]),
                        visibility="project",
                        session_id=str(row["session_id"]),
                        origin="summary",
                    )
                )
        memories = self.connection.execute(
            select(
                s.memory_entries.c.id,
                s.memory_entries.c.kind,
                s.memory_entries.c.revision,
                s.memory_entries.c.session_id,
                s.memory_revisions.c.content,
            )
            .join(
                s.memory_revisions,
                (s.memory_revisions.c.memory_id == s.memory_entries.c.id)
                & (s.memory_revisions.c.revision == s.memory_entries.c.revision),
            )
            .where(
                s.memory_entries.c.agent_id == agent_id,
                s.memory_entries.c.deleted_at.is_(None),
                s.memory_entries.c.kind.in_(DECISION_MEMORY_KINDS),
            )
            .order_by(s.memory_entries.c.created_at.desc(), literal_column("memory_entries.rowid").desc())
            .limit(8)
        ).mappings()
        for row in memories:
            session_id = str(row["session_id"] or "")
            decisions.append(
                fact(
                    "decision",
                    f"{row['kind']}（修订 {row['revision']}）：" + _text(row["content"]),
                    source_kind="memory",
                    source_id=str(row["id"]),
                    source_version=str(row["revision"]),
                    visibility="private" if session_id else "agent",
                    session_id=session_id,
                    origin="memory",
                )
            )
        return decisions

    def _file_versions(self, actions: Iterable[Mapping[str, object]]) -> dict[str, str]:
        versions: dict[str, str] = {}
        for row in actions:
            result = _document(row.get("result"))
            data = _document(result.get("data"))
            path, digest = _text(data.get("workspace_path")), _text(data.get("sha256"))
            if path and len(digest) == 64 and path not in versions:
                versions[path] = digest
        return versions

    def _changed_files(
        self, agent_id: str, project_key: str, exclude_run_id: str = ""
    ) -> tuple[list[dict[str, object]], dict[str, str]]:
        conditions = [
            s.actions.c.agent_id == agent_id,
            s.runs.c.agent_id == agent_id,
            s.settings_revisions.c.agent_id == agent_id,
            s.settings_revisions.c.workspace == project_key,
            s.actions.c.writes.is_(True),
            s.actions.c.state == "ok",
            s.actions.c.effect == "applied",
            s.actions.c.tool.in_(("files_write", "files_patch")),
            s.actions.c.body_pruned_at.is_(None),
        ]
        if exclude_run_id:
            conditions.append(s.runs.c.id != exclude_run_id)
        rows = (
            self.connection.execute(
                select(
                    s.actions.c.id,
                    s.actions.c.tool,
                    s.actions.c.result,
                    s.actions.c.run_id,
                    s.actions.c.created_at,
                    s.actions.c.body_pruned_at,
                    s.runs.c.session_id,
                )
                .join(s.runs, s.runs.c.id == s.actions.c.run_id)
                .join(s.settings_revisions, s.settings_revisions.c.id == s.runs.c.settings_revision_id)
                .where(*conditions)
                .order_by(literal_column("actions.rowid").desc())
                .limit(60)
            )
            .mappings()
            .all()
        )
        versions = self._file_versions(rows)
        facts: list[dict[str, object]] = []
        seen: set[str] = set()
        for row in rows:
            data = _document(_document(row["result"]).get("data"))
            path, digest = _text(data.get("workspace_path")), _text(data.get("sha256"))
            if not path or len(digest) != 64 or path in seen:
                continue
            seen.add(path)
            facts.append(
                fact(
                    "changed_file",
                    f"{path} · sha256:{digest[:16]}",
                    source_kind="action",
                    source_id=str(row["id"]),
                    source_version=digest,
                    visibility="project",
                    session_id=str(row["session_id"]),
                )
            )
        return facts, versions

    def _checks(
        self, agent_id: str, project_key: str, exclude_run_id: str = ""
    ) -> tuple[list[dict[str, object]], dict[str, str]]:
        conditions = [
            s.actions.c.agent_id == agent_id,
            s.runs.c.agent_id == agent_id,
            s.settings_revisions.c.agent_id == agent_id,
            s.settings_revisions.c.workspace == project_key,
            s.actions.c.tool == "shell_execute",
            s.actions.c.effect == "applied",
            s.actions.c.state.in_(("ok", "error")),
            s.actions.c.body_pruned_at.is_(None),
        ]
        if exclude_run_id:
            conditions.append(s.runs.c.id != exclude_run_id)
        rows = (
            self.connection.execute(
                select(
                    s.actions.c.id,
                    s.actions.c.arguments,
                    s.actions.c.result,
                    s.actions.c.run_id,
                    s.actions.c.created_at,
                    s.actions.c.body_pruned_at,
                    s.runs.c.session_id,
                )
                .join(s.runs, s.runs.c.id == s.actions.c.run_id)
                .join(s.settings_revisions, s.settings_revisions.c.id == s.runs.c.settings_revision_id)
                .where(*conditions)
                .order_by(literal_column("actions.rowid").desc())
                .limit(20)
            )
            .mappings()
            .all()
        )
        verified: dict[str, str] = {}
        facts: list[dict[str, object]] = []
        for row in rows:
            result = _document(row["result"])
            data = _document(result.get("data"))
            exit_code = data.get("exit_code")
            if type(exit_code) is not int:
                continue
            files = data.get("verified_files")
            if isinstance(files, dict):
                for path, digest in cast(dict[str, object], files).items():
                    if isinstance(path, str) and isinstance(digest, str) and len(digest) == 64:
                        verified.setdefault(path, digest)
            if len(facts) >= 6:
                continue
            arguments = _document(row["arguments"])
            argv = arguments.get("argv")
            command = " ".join(str(item) for item in cast(Sequence[object], argv)) if isinstance(argv, list) else ""
            state = "通过" if exit_code == 0 else "失败"
            facts.append(
                fact(
                    "check",
                    f"`{command}` → {state} exit={exit_code} · 核对文件 {len(cast(dict[str, object], files)) if isinstance(files, dict) else 0} 个",
                    source_kind="action",
                    source_id=str(row["id"]),
                    source_version=str(exit_code),
                    visibility="project",
                    session_id=str(row["session_id"]),
                    origin="verified" if exit_code == 0 else "failed",
                )
            )
        return facts, verified

    def _baseline(self, project_key: str, versions: Mapping[str, str]) -> tuple[str, str]:
        baseline_ref = "workspace:" + project_key
        baseline_sha256 = _digest(json.dumps(sorted(versions.items()), ensure_ascii=False, separators=(",", ":")))
        return baseline_ref, baseline_sha256

    def _baseline_fact(self, versions: Mapping[str, str], baseline_sha256: str) -> dict[str, object] | None:
        if not versions:
            return None
        listed = "；".join(f"{path} sha256:{digest[:12]}" for path, digest in list(sorted(versions.items()))[:4])
        more = f" 等 {len(versions)} 个文件" if len(versions) > 4 else ""
        return fact(
            "baseline",
            f"{len(versions)} 个已核对文件版本：{listed}{more}",
            source_kind="workspace",
            source_id=_digest(json.dumps(sorted(versions.items())))[:36],
            source_version=baseline_sha256,
            visibility="project",
        )

    def _open_items(
        self, agent_id: str, project_key: str, sessions: Sequence[str], exclude_run_id: str = ""
    ) -> list[dict[str, object]]:
        items: list[dict[str, object]] = []
        for session_id in sessions[:8]:
            session = self._one(s.sessions, agent_id, session_id)
            if session["deleted_at"] is not None:
                continue
            row = (
                self.connection.execute(
                    select(s.session_todos).where(
                        s.session_todos.c.agent_id == agent_id,
                        s.session_todos.c.session_id == session_id,
                    )
                )
                .mappings()
                .first()
            )
            if row is None or row["session_epoch"] != session["content_epoch"]:
                continue
            for todo in cast(Sequence[Mapping[str, object]], row["items"])[:8]:
                status = _text(todo.get("status"))
                if status not in OPEN_TODO_STATES:
                    continue
                items.append(
                    fact(
                        "open_item",
                        f"待办（{status}）：{_text(todo.get('content'))}",
                        source_kind="session_todos",
                        source_id=str(row["id"]),
                        source_version=str(row["revision"]),
                        visibility="project",
                        session_id=session_id,
                        origin="todo",
                    )
                )
        run_ids = self._project_run_ids(agent_id, project_key, exclude_run_id)
        actions = self.connection.execute(
            select(
                s.actions.c.id,
                s.actions.c.tool,
                s.actions.c.state,
                s.actions.c.run_id,
                s.runs.c.session_id,
            )
            .join(s.runs, s.runs.c.id == s.actions.c.run_id)
            .where(
                s.actions.c.agent_id == agent_id,
                s.actions.c.run_id.in_(run_ids),
                s.actions.c.state.in_(UNRESOLVED_ACTION_STATES),
            )
            .order_by(literal_column("actions.rowid").desc())
            .limit(8)
        ).mappings()
        for row in actions:
            items.append(
                fact(
                    "open_item",
                    f"未关闭动作 {row['tool']}（{row['state']}）需要核查后才能重试",
                    source_kind="action",
                    source_id=str(row["id"]),
                    source_version=str(row["state"]),
                    visibility="project",
                    session_id=str(row["session_id"]),
                    origin="action",
                )
            )
        return items

    def _artifacts(self, agent_id: str, project_key: str, exclude_run_id: str = "") -> list[dict[str, object]]:
        conditions = [
            s.owa_artifacts.c.agent_id == agent_id,
            s.runs.c.agent_id == agent_id,
            s.settings_revisions.c.agent_id == agent_id,
            s.settings_revisions.c.workspace == project_key,
            current_artifact_version(),
        ]
        if exclude_run_id:
            conditions.append(s.runs.c.id != exclude_run_id)
        rows = self.connection.execute(
            select(
                s.owa_artifacts.c.id,
                s.owa_artifacts.c.name,
                s.owa_artifacts.c.version,
                s.owa_artifacts.c.payload_sha256,
                s.owa_artifacts.c.object_id,
                s.owa_artifacts.c.ticket_id,
                s.owa_artifacts.c.goal_version,
                s.runs.c.session_id,
            )
            .join(s.owa_tickets, s.owa_tickets.c.id == s.owa_artifacts.c.ticket_id)
            .join(s.runs, s.runs.c.id == s.owa_tickets.c.run_id)
            .join(s.settings_revisions, s.settings_revisions.c.id == s.runs.c.settings_revision_id)
            .where(*conditions)
            .order_by(s.owa_artifacts.c.created_at.desc(), literal_column("owa_artifacts.rowid").desc())
            .limit(8)
        ).mappings()
        return [
            fact(
                "artifact",
                f"产物 {row['name']} v{row['version']} · sha256:{str(row['payload_sha256'])[:16]}",
                source_kind="artifact",
                source_id=str(row["id"]),
                source_version=str(row["version"]),
                visibility="project",
                session_id=str(row["session_id"]),
                origin="owa_artifact",
            )
            for row in rows
        ]

    def _project_raw(self, agent_id: str, project_key: str, exclude_run_id: str = "") -> Record:
        sessions = self._project_sessions(agent_id, project_key, exclude_run_id)
        goal = self._goal(agent_id, project_key, exclude_run_id)
        changed, written = self._changed_files(agent_id, project_key, exclude_run_id)
        checks, verified = self._checks(agent_id, project_key, exclude_run_id)
        versions = {**verified, **written}
        baseline_ref, baseline_sha256 = self._baseline(project_key, versions)
        facts: list[dict[str, object]] = []
        if goal is not None:
            ticket_version = int(cast(int, goal.get("ticket_version") or 0))
            prefix = f"目标版本 v{ticket_version}：" if ticket_version else "当前请求："
            facts.append(
                fact(
                    "goal",
                    prefix + _text(goal["content"]),
                    source_kind=_text(goal["source_kind"]),
                    source_id=_text(goal["source_id"]),
                    source_version=_text(goal["source_version"]),
                    visibility="project",
                    session_id=_text(goal["session_id"]),
                    origin="cwd_goal",
                )
            )
        baseline_fact = self._baseline_fact(versions, baseline_sha256)
        if baseline_fact is not None:
            facts.append(baseline_fact)
        facts.extend(self._decision_facts(agent_id, project_key, sessions))
        facts.extend(changed)
        facts.extend(checks)
        facts.extend(self._open_items(agent_id, project_key, sessions, exclude_run_id))
        facts.extend(self._artifacts(agent_id, project_key, exclude_run_id))
        return {
            "project_key": project_key,
            "goal_version": int(goal["goal_version"]) if goal else 0,
            "goal_ticket_id": str(goal["ticket_id"]) if goal else "",
            "goal_run_id": str(goal["run_id"]) if goal else "",
            "goal_sha256": _digest(_text(goal["content"])) if goal else "",
            "baseline_ref": baseline_ref,
            "baseline_sha256": baseline_sha256,
            "facts": facts,
            "stale": [],
            "state": "ready",
        }

    # ---------------------------------------------------------------- persistence

    def project_handoff_refresh(self, agent_id: str, request: Record) -> Record:
        project_key = str(request.get("project_key") or "")
        if not project_key and request.get("session_id"):
            project_key = self._captured_workspace(agent_id, str(request["session_id"]))
        raw = self._project_raw(agent_id, project_key, str(request.get("exclude_run_id") or ""))
        handoff = build_handoff(
            agent_id=agent_id,
            kind="workspace",
            scope_id=project_key,
            project_key=project_key,
            raw=raw,
            audience="owner",
        )
        revision = (
            self.connection.execute(
                select(func.coalesce(func.max(s.project_handoffs.c.revision), 0)).where(
                    s.project_handoffs.c.agent_id == agent_id,
                    s.project_handoffs.c.project_key == project_key,
                )
            ).scalar_one()
            + 1
        )
        row = self._record(
            s.project_handoffs,
            {
                "project_key": project_key,
                "kind": "workspace",
                "scope_id": project_key,
                "revision": revision,
                "state": "ready",
                "error_code": "",
                "session_epoch": 0,
                "goal_version": handoff["goal_version"],
                "goal_ticket_id": handoff["goal_ticket_id"] or None,
                "goal_run_id": handoff["goal_run_id"] or None,
                "goal_sha256": handoff["goal_sha256"],
                "baseline_ref": handoff["baseline_ref"],
                "baseline_sha256": handoff["baseline_sha256"],
                "facts": handoff["facts"],
                "chars": handoff["chars"],
                "fact_count": handoff["fact_count"],
                "stale": handoff["stale"],
                "audience": "owner",
            },
            agent_id,
        )
        self._register_sources(agent_id, str(row["id"]), cast(list[Mapping[str, object]], handoff["facts"]))
        self.audit(
            agent_id,
            "project.handoff_refreshed",
            str(row["id"]),
            {
                "project_key": project_key,
                "revision": revision,
                "fact_count": handoff["fact_count"],
                "omitted": handoff["omitted"],
            },
        )
        return {**row, "omitted": handoff["omitted"], "stale": handoff["stale"]}

    def _register_sources(self, agent_id: str, handoff_id: str, facts: Sequence[Mapping[str, object]]) -> None:
        seen: set[tuple[str, str, str]] = set()
        position = 0
        for entry in facts:
            source = _document(entry.get("source"))
            identity = (
                _text(source.get("kind")),
                _text(source.get("id")),
                _text(source.get("version")),
            )
            if not identity[0] or not identity[1] or identity in seen:
                continue
            seen.add(identity)
            self._record(
                s.project_handoff_sources,
                {
                    "handoff_id": handoff_id,
                    "position": position,
                    "source_kind": identity[0],
                    "source_id": identity[1],
                    "source_version": identity[2],
                },
                agent_id,
            )
            position += 1

    def _latest_goal_version(self, agent_id: str, project_key: str) -> int:
        goal = self._goal(agent_id, project_key)
        return int(goal["goal_version"]) if goal and goal["goal_version"] else 0

    def _current_baseline(self, agent_id: str, project_key: str) -> str:
        _, written = self._changed_files(agent_id, project_key)
        _, verified = self._checks(agent_id, project_key)
        # The newest applied write owns the current file version; a check only vouches for
        # versions it observed after that write.
        return self._baseline(project_key, {**verified, **written})[1]

    def _source_state(self, agent_id: str, row: Mapping[str, object]) -> tuple[list[str], bool]:
        """Return dead source labels and whether a live source was revised after capture."""
        identity, kind, version = (
            _text(row.get("source_id")),
            _text(row.get("source_kind")),
            _text(row.get("source_version")),
        )
        dead: list[str] = []
        revised = False
        if kind == "message":
            message = (
                self.connection.execute(
                    select(s.messages.c.id, s.messages.c.deleted_at).where(
                        s.messages.c.agent_id == agent_id, s.messages.c.id == identity
                    )
                )
                .mappings()
                .first()
            )
            if message is None or message["deleted_at"] is not None:
                dead.append("message")
        elif kind == "summary":
            summary = (
                self.connection.execute(
                    select(s.summaries.c.id, s.summaries.c.state, s.summaries.c.revision, s.summaries.c.content).where(
                        s.summaries.c.agent_id == agent_id, s.summaries.c.id == identity
                    )
                )
                .mappings()
                .first()
            )
            if summary is None or summary["state"] != "ready" or not _text(summary["content"]):
                dead.append("summary")
            elif str(summary["revision"]) != version:
                revised = True
        elif kind == "memory":
            memory = (
                self.connection.execute(
                    select(s.memory_entries.c.id, s.memory_entries.c.revision, s.memory_entries.c.deleted_at).where(
                        s.memory_entries.c.agent_id == agent_id, s.memory_entries.c.id == identity
                    )
                )
                .mappings()
                .first()
            )
            if memory is None or memory["deleted_at"] is not None:
                dead.append("memory")
            elif str(memory["revision"]) != version:
                revised = True
        elif kind == "action":
            action = (
                self.connection.execute(
                    select(s.actions.c.id, s.actions.c.body_pruned_at).where(
                        s.actions.c.agent_id == agent_id, s.actions.c.id == identity
                    )
                )
                .mappings()
                .first()
            )
            if action is None or action["body_pruned_at"] is not None:
                dead.append("action")
        elif kind == "artifact":
            artifact = (
                self.connection.execute(
                    select(
                        s.owa_artifacts.c.id,
                        s.owa_artifacts.c.producer_id,
                        s.owa_artifacts.c.goal_version,
                        s.owa_artifacts.c.name,
                        s.owa_artifacts.c.version,
                    ).where(s.owa_artifacts.c.agent_id == agent_id, s.owa_artifacts.c.id == identity)
                )
                .mappings()
                .first()
            )
            if artifact is None or str(artifact["version"]) != version:
                dead.append("artifact")
            else:
                later = self.connection.execute(
                    select(s.owa_artifacts.c.id)
                    .where(
                        s.owa_artifacts.c.agent_id == agent_id,
                        s.owa_artifacts.c.producer_id == artifact["producer_id"],
                        s.owa_artifacts.c.goal_version == artifact["goal_version"],
                        s.owa_artifacts.c.name == artifact["name"],
                        s.owa_artifacts.c.version > artifact["version"],
                    )
                    .limit(1)
                ).first()
                if later is not None:
                    dead.append("artifact_superseded")
        elif kind == "ticket":
            ticket = (
                self.connection.execute(
                    select(s.owa_tickets.c.id, s.owa_tickets.c.goal_version).where(
                        s.owa_tickets.c.agent_id == agent_id, s.owa_tickets.c.id == identity
                    )
                )
                .mappings()
                .first()
            )
            if ticket is None:
                dead.append("ticket")
            elif str(ticket["goal_version"]) != version:
                revised = True
        elif kind == "session_todos":
            todo = (
                self.connection.execute(
                    select(s.session_todos.c.id, s.session_todos.c.revision).where(
                        s.session_todos.c.agent_id == agent_id, s.session_todos.c.id == identity
                    )
                )
                .mappings()
                .first()
            )
            if todo is None:
                dead.append("session_todos")
            elif str(todo["revision"]) != version:
                revised = True
        return dead, revised

    def _validated(self, agent_id: str, project_key: str, row: Mapping[str, object]) -> Record:
        if row["state"] == "invalidated":
            # A scrubbed revision keeps its invalidation verdict; its fact bodies are gone.
            return {
                **dict(row),
                "facts": [],
                "fact_count": 0,
                "state": "invalidated",
                "error_code": _text(row["error_code"]) or "source_erased",
                "stale": [],
            }
        sources = self.connection.execute(
            select(s.project_handoff_sources)
            .where(
                s.project_handoff_sources.c.agent_id == agent_id,
                s.project_handoff_sources.c.handoff_id == row["id"],
            )
            .order_by(s.project_handoff_sources.c.position)
        ).mappings()
        dead: list[str] = []
        revised = False
        for source in sources:
            source_dead, source_revised = self._source_state(agent_id, source)
            dead.extend(source_dead)
            revised = revised or source_revised
        stale = stale_codes(
            goal_version=int(row["goal_version"]),
            current_goal_version=self._latest_goal_version(agent_id, project_key),
            baseline_sha256=_text(row["baseline_sha256"]),
            current_baseline_sha256=self._current_baseline(agent_id, project_key),
            source_revised=revised,
        )
        if dead:
            # A hard-dead source must never leak its copied body: suppress all facts and
            # surface the invalidation instead of returning partial old material.
            return {
                **dict(row),
                "facts": [],
                "fact_count": 0,
                "state": "invalidated",
                "error_code": "source_erased",
                "stale": [],
                "dead_sources": sorted(set(dead)),
            }
        return {
            **dict(row),
            "state": "stale" if stale else "ready",
            "error_code": "",
            "stale": stale,
        }

    def project_handoff_latest(self, agent_id: str, project_key: str) -> Record:
        row = (
            self.connection.execute(
                select(s.project_handoffs)
                .where(
                    s.project_handoffs.c.agent_id == agent_id,
                    s.project_handoffs.c.project_key == project_key,
                    s.project_handoffs.c.audience == "owner",
                )
                .order_by(s.project_handoffs.c.revision.desc())
                .limit(1)
            )
            .mappings()
            .first()
        )
        if row is None:
            return {
                "agent_id": agent_id,
                "project_key": project_key,
                "audience": "owner",
                "state": "absent",
                "error_code": "",
                "stale": [],
                "facts": [],
                "fact_count": 0,
                "revision": 0,
            }
        return self._validated(agent_id, project_key, row)

    def project_handoff_page(self, agent_id: str, project_key: str, after: int = 0, limit: int = 20) -> list[Record]:
        rows = self.connection.execute(
            select(
                s.project_handoffs.c.id,
                s.project_handoffs.c.revision,
                s.project_handoffs.c.state,
                s.project_handoffs.c.error_code,
                s.project_handoffs.c.goal_version,
                s.project_handoffs.c.baseline_ref,
                s.project_handoffs.c.baseline_sha256,
                s.project_handoffs.c.fact_count,
                s.project_handoffs.c.stale,
                s.project_handoffs.c.created_at,
            )
            .where(
                s.project_handoffs.c.agent_id == agent_id,
                s.project_handoffs.c.project_key == project_key,
                s.project_handoffs.c.audience == "owner",
                s.project_handoffs.c.revision > after,
            )
            .order_by(s.project_handoffs.c.revision)
            .limit(min(100, max(1, limit)))
        ).mappings()
        return [dict(row) for row in rows]

    # ---------------------------------------------------------------- scrubbing

    def _scrub(self, agent_id: str, *, session_ids: frozenset[str], memory_ids: frozenset[str]) -> int:
        rows = (
            self.connection.execute(
                select(s.project_handoffs)
                .where(
                    s.project_handoffs.c.agent_id == agent_id,
                    s.project_handoffs.c.state != "invalidated",
                )
                .limit(PROJECT_HANDOFF_LIMIT)
            )
            .mappings()
            .all()
        )
        scrubbed = 0
        for row in rows:
            facts = [dict(entry) for entry in cast(Iterable[Mapping[str, object]], row["facts"])]
            kept: list[dict[str, object]] = []
            removed = False
            for entry in facts:
                source = _document(entry.get("source"))
                if _text(entry.get("session_id")) in session_ids:
                    removed = True
                    continue
                if _text(source.get("kind")) == "memory" and _text(source.get("id")) in memory_ids:
                    removed = True
                    continue
                kept.append(entry)
            if not removed:
                continue
            scrubbed += 1
            chars = sum(len(_text(entry.get("content"))) + 96 for entry in kept)
            self.connection.execute(
                update(s.project_handoffs)
                .where(s.project_handoffs.c.id == row["id"])
                .values(
                    facts=kept,
                    chars=chars,
                    fact_count=len(kept),
                    # A revision whose accepted source was erased is no longer a complete
                    # handoff; keep the remaining bodies for audit but refuse to serve them
                    # until the owner refreshes from live sources.
                    state="invalidated",
                    error_code="source_erased",
                )
            )
            self.connection.execute(
                delete(s.project_handoff_sources).where(
                    s.project_handoff_sources.c.agent_id == agent_id,
                    s.project_handoff_sources.c.handoff_id == row["id"],
                )
            )
            if kept:
                self._register_sources(agent_id, str(row["id"]), kept)
            self.audit(agent_id, "project.handoff_scrubbed", str(row["id"]), {"removed": len(facts) - len(kept)})
        return scrubbed

    def project_handoff_scrub_sessions(self, agent_id: str, session_ids: Iterable[str]) -> int:
        return self._scrub(agent_id, session_ids=frozenset(session_ids), memory_ids=frozenset())

    def project_handoff_scrub_memories(self, agent_id: str, memory_ids: Iterable[str]) -> int:
        return self._scrub(agent_id, session_ids=frozenset(), memory_ids=frozenset(memory_ids))

    # ---------------------------------------------------------------- run scoped reads

    def project_handoff_scope(self, agent_id: str, run_id: str) -> Record:
        run = self._one(s.runs, agent_id, run_id)
        session_id = str(run["session_id"])
        delegated = self.delegation_link(agent_id, run_id)
        private = self.omniweave_private_scope(agent_id, "run_id", run_id)
        if delegated is not None or private:
            return {"kind": "worker", "run_id": run_id, "session_id": session_id, "project_key": ""}
        messages = self.connection.execute(
            select(func.count())
            .select_from(s.messages)
            .where(
                s.messages.c.agent_id == agent_id,
                s.messages.c.session_id == session_id,
                s.messages.c.deleted_at.is_(None),
            )
        ).scalar_one()
        session = self._one(s.sessions, agent_id, session_id)
        if session["deleted_at"] is not None or messages > NEW_SESSION_MESSAGES:
            return {"kind": "none", "run_id": run_id, "session_id": session_id, "project_key": ""}
        workspace = self._captured_workspace(agent_id, session_id)
        if not workspace:
            # An unbound Agent has no project scope to inherit; never widen a new session
            # into every historical conversation of the Agent space.
            return {"kind": "none", "run_id": run_id, "session_id": session_id, "project_key": ""}
        return {
            "kind": "new_session",
            "run_id": run_id,
            "session_id": session_id,
            "project_key": workspace,
        }

    def _run_goal_message(self, agent_id: str, run: Mapping[str, object]) -> str:
        message = self._one(s.messages, agent_id, str(run["input_message_id"]))
        return "" if message["deleted_at"] else _excerpt(message["content"])

    def project_handoff_worker_fragment(self, agent_id: str, run_id: str) -> Record:
        """Only the approved goal slice, live artifact grants and the task's own open work."""
        run = self._one(s.runs, agent_id, run_id)
        task = task_for_run(self, agent_id, run_id)
        captured = mandate(self, agent_id, run_id)
        if task is None or captured is None or captured["task_id"] is None:
            return {
                "agent_id": agent_id,
                "project_key": "",
                "audience": "worker",
                "state": "unavailable",
                "error_code": "authorization_missing",
                "stale": [],
                "facts": [],
                "fact_count": 0,
                "goal_version": 0,
            }
        ticket_id = str(captured["ticket_id"])
        goal_version = int(captured["goal_version"])
        authorization_revoked = False
        mandate_expired = str(captured["expires_at"]) <= self.clock.now()
        execution = (
            self.connection.execute(
                select(s.owa_executions.c.ticket_id, s.owa_executions.c.cancelled_at).where(
                    s.owa_executions.c.agent_id == agent_id,
                    s.owa_executions.c.ticket_id == ticket_id,
                )
            )
            .mappings()
            .first()
        )
        main_session = self._one(s.sessions, agent_id, str(captured["main_session_id"]))
        if (
            execution is None
            or execution["cancelled_at"] is not None
            or main_session["deleted_at"] is not None
            or int(captured["session_epoch"]) != int(main_session["content_epoch"])
        ):
            authorization_revoked = True
        current_goal = self.connection.execute(
            select(func.max(s.owa_tickets.c.goal_version)).where(
                s.owa_tickets.c.agent_id == agent_id,
                or_(
                    s.owa_tickets.c.id == ticket_id,
                    s.owa_tickets.c.root_ticket_id == ticket_id,
                ),
            )
        ).scalar_one_or_none()
        ticket = (
            self.connection.execute(
                select(s.owa_tickets)
                .where(
                    s.owa_tickets.c.agent_id == agent_id,
                    or_(
                        s.owa_tickets.c.id == ticket_id,
                        s.owa_tickets.c.root_ticket_id == ticket_id,
                    ),
                    s.owa_tickets.c.goal_version == goal_version,
                )
                .limit(1)
            )
            .mappings()
            .first()
        )
        facts: list[dict[str, object]] = []
        if ticket is not None:
            goal_run = self._one(s.runs, agent_id, str(ticket["run_id"]))
            goal_text = self._run_goal_message(agent_id, goal_run)
            if goal_text:
                facts.append(
                    fact(
                        "goal",
                        f"任务 {task['task_key']} 获准目标 v{goal_version}：" + goal_text,
                        source_kind="ticket",
                        source_id=str(ticket["id"]),
                        source_version=str(goal_version),
                        visibility="worker",
                        session_id=str(goal_run["session_id"]),
                        audience_ticket=ticket_id,
                        audience_goal_version=goal_version,
                        origin="owa_ticket",
                    )
                )
        artifacts = self.connection.execute(
            select(
                s.owa_artifacts.c.id,
                s.owa_artifacts.c.name,
                s.owa_artifacts.c.version,
                s.owa_artifacts.c.payload_sha256,
                s.owa_artifacts.c.object_id,
            )
            .join(s.owa_artifact_grants, s.owa_artifact_grants.c.artifact_id == s.owa_artifacts.c.id)
            .join(s.owa_artifact_links, s.owa_artifact_links.c.id == s.owa_artifact_grants.c.link_id)
            .where(
                s.owa_artifacts.c.agent_id == agent_id,
                s.owa_artifact_links.c.reader_id == str(task["id"]),
                s.owa_artifact_grants.c.revoked_at.is_(None),
                s.owa_artifacts.c.goal_version == goal_version,
                s.owa_artifact_grants.c.reader_version == goal_version,
                current_artifact_version(),
            )
            .order_by(s.owa_artifacts.c.created_at, literal_column("owa_artifacts.rowid"))
            .limit(8)
        ).mappings()
        for row in artifacts:
            facts.append(
                fact(
                    "artifact",
                    f"获准产物 {row['name']} v{row['version']} · sha256:{str(row['payload_sha256'])[:16]} · object:{row['object_id']}",
                    source_kind="artifact",
                    source_id=str(row["id"]),
                    source_version=str(row["version"]),
                    visibility="worker",
                    session_id=str(run["session_id"]),
                    audience_ticket=ticket_id,
                    audience_goal_version=goal_version,
                    origin="owa_grant",
                )
            )
        jobs = self.connection.execute(
            select(s.owa_jobs.c.id, s.owa_jobs.c.tool, s.owa_jobs.c.state).where(
                s.owa_jobs.c.agent_id == agent_id,
                s.owa_jobs.c.task_id == str(task["id"]),
                s.owa_jobs.c.state.in_(LIVE_JOB_STATES),
            )
        ).mappings()
        for row in jobs:
            facts.append(
                fact(
                    "open_item",
                    f"外部作业 {row['tool']}（{row['state']}）仍在运行，先核查再重试",
                    source_kind="job",
                    source_id=str(row["id"]),
                    source_version=str(row["state"]),
                    visibility="worker",
                    session_id=str(run["session_id"]),
                    audience_ticket=ticket_id,
                    audience_goal_version=goal_version,
                    origin="owa_job",
                )
            )
        stale = stale_codes(
            goal_version=goal_version,
            current_goal_version=int(current_goal or 0),
            authorization_revoked=authorization_revoked,
            mandate_expired=mandate_expired,
        )
        handoff = build_handoff(
            agent_id=agent_id,
            kind="ticket",
            scope_id=ticket_id,
            project_key="ticket:" + ticket_id,
            raw={"facts": facts, "goal_version": goal_version, "stale": stale},
            audience="worker",
            ticket_id=ticket_id,
            goal_version=goal_version,
        )
        if authorization_revoked:
            handoff.update(state="invalidated", error_code="authorization_revoked", facts=[], fact_count=0)
        return handoff

    def project_handoff_carry(self, agent_id: str, run_id: str) -> Record:
        """Persisted anchors for in-run window compression: original goal, constraints, open work."""
        run = self._one(s.runs, agent_id, run_id)
        session_id = str(run["session_id"])
        goal = ""
        try:
            goal = self._run_goal_message(agent_id, run)
        except Exception:  # noqa: BLE001 - a missing input never blocks compaction
            goal = ""
        constraints: list[str] = []
        snapshot = (
            self.connection.execute(
                select(s.context_snapshots.c.id)
                .where(s.context_snapshots.c.agent_id == agent_id, s.context_snapshots.c.run_id == run_id)
                .order_by(s.context_snapshots.c.ordinal.desc())
                .limit(1)
            )
            .scalars()
            .first()
        )
        if snapshot is not None:
            rows = self.connection.execute(
                select(s.memory_entries.c.kind, s.memory_revisions.c.content)
                .select_from(s.context_memories)
                .join(s.memory_entries, s.memory_entries.c.id == s.context_memories.c.memory_id)
                .join(
                    s.memory_revisions,
                    s.memory_revisions.c.id == s.context_memories.c.memory_revision_id,
                )
                .where(
                    s.context_memories.c.agent_id == agent_id,
                    s.context_memories.c.snapshot_id == snapshot,
                    s.memory_entries.c.deleted_at.is_(None),
                    s.memory_entries.c.kind.in_(("profile", "resident")),
                )
                .order_by(s.memory_entries.c.kind)
                .limit(6)
            ).all()
            constraints = [f"{kind}：{_excerpt(content, 240)}" for kind, content in rows if _text(content).strip()]
        todos: list[str] = []
        session = self._one(s.sessions, agent_id, session_id)
        row = (
            self.connection.execute(
                select(s.session_todos).where(
                    s.session_todos.c.agent_id == agent_id,
                    s.session_todos.c.session_id == session_id,
                )
            )
            .mappings()
            .first()
        )
        if row is not None and row["session_epoch"] == session["content_epoch"]:
            for todo in cast(Sequence[Mapping[str, object]], row["items"])[:8]:
                status = _text(todo.get("status"))
                if status in OPEN_TODO_STATES:
                    todos.append(f"[{status}] {_excerpt(todo.get('content'), 240)}")
        return {"goal": goal, "constraints": constraints, "open_items": todos}

    # ---------------------------------------------------------------- worker audiences

    def project_handoff_overview(self, agent_id: str, project_key: str) -> Record:
        return handoff_summary(self.project_handoff_latest(agent_id, project_key))


__all__ = ["ProjectContextRepositories"]
