"""Project handoff use cases: refresh, read, revision history and model-facing injection.

The projection itself lives in the persistence adapter (a short read transaction over already
persisted facts); this service decides the project scope, persists owner revisions and renders
the bounded notice that a new session or a Worker receives. It never grants authority.
"""

from __future__ import annotations

from typing import cast

from ..domain.project_context import (
    render_notice,
)
from .ports import DatabasePort, Record


class ProjectContextService:
    def __init__(self, database: DatabasePort) -> None:
        self._db = database

    async def _project_key(self, agent_id: str, session_id: str = "", project_key: str = "") -> str:
        # Always resolve the Agent's captured workspace: this both picks the project and
        # rejects an unknown Agent before any persisted handoff can be read.
        workspace = str(await self._db.read(lambda u: u.project_handoff_workspace(agent_id, session_id)))
        return project_key or workspace

    async def current(self, agent_id: str, *, session_id: str = "", project_key: str = "") -> Record:
        key = await self._project_key(agent_id, session_id, project_key)
        return await self._db.read(lambda u: u.project_handoff_latest(agent_id, key))

    async def refresh(
        self,
        agent_id: str,
        *,
        session_id: str = "",
        project_key: str = "",
        exclude_run_id: str = "",
    ) -> Record:
        key = await self._project_key(agent_id, session_id, project_key)
        request = cast(
            Record,
            {"project_key": key, "session_id": session_id, "exclude_run_id": exclude_run_id},
        )
        return await self._db.write(lambda u: u.project_handoff_refresh(agent_id, request))

    async def history(
        self, agent_id: str, *, session_id: str = "", project_key: str = "", after: int = 0, limit: int = 20
    ) -> Record:
        key = await self._project_key(agent_id, session_id, project_key)
        rows = await self._db.read(lambda u: u.project_handoff_page(agent_id, key, after, limit))
        return {
            "project_key": key,
            "items": rows,
            "next_after": rows[-1]["revision"] if len(rows) == limit else None,
        }

    async def overview(self, agent_id: str, session_id: str) -> Record:
        key = await self._project_key(agent_id, session_id)
        return await self._db.read(lambda u: u.project_handoff_overview(agent_id, key))

    async def notice_for_run(self, agent_id: str, run_id: str) -> str:
        """Bounded handoff notice for a brand-new owner session or an approved Worker turn."""
        scope = await self._db.read(lambda u: u.project_handoff_scope(agent_id, run_id))
        kind = str(scope.get("kind") or "none")
        if kind == "none":
            return ""
        if kind == "worker":
            handoff = await self._db.read(lambda u: u.project_handoff_worker_fragment(agent_id, run_id))
            if not handoff.get("facts") or handoff.get("state") == "invalidated":
                return ""
            return render_notice(handoff)
        project_key = str(scope.get("project_key") or "")
        handoff = await self.refresh(agent_id, project_key=project_key, exclude_run_id=run_id)
        if not handoff.get("facts"):
            return ""
        return render_notice(
            {**handoff, "project_key": project_key, "audience": "owner"},
        )
