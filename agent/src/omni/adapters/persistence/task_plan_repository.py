"""Session engineering plans and their revisioned persistence.

The repository stores/reads plans only: model admission, revision conflict and the
acceptance/dependency rules live in ``domain.task_plan``. It never dispatches tools or
marks a plan item complete.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from typing import cast

from sqlalchemy import select, update

from ...application.ports import Record, UnitOfWork
from ...domain.contracts import JSON, BusinessError
from ...domain.task_plan import (
    TASK_PLAN,
    apply_items,
    encode,
    normalize_goal,
)
from ...domain.task_plan import (
    revision as checked_revision,
)
from . import schema as s
from .repository_base import RepositoryBase

MAX_LATEST_REQUEST = 600


class TaskPlanRepositories(RepositoryBase):
    def _plan_session(self, agent_id: str, session_id: str) -> Record:
        session = self._one(s.sessions, agent_id, session_id)
        if session["deleted_at"]:
            raise BusinessError("not_found", "Session no longer exists", status=404)
        return session

    def task_plan_get(self, agent_id: str, session_id: str) -> Record:
        """Read-only plan projection for one session; missing plan is revision 0."""
        session = self._plan_session(agent_id, session_id)
        self.connection.execute(select(s.agents.c.id).where(s.agents.c.id == agent_id)).first()
        row = (
            self.connection.execute(
                select(s.task_plans).where(s.task_plans.c.agent_id == agent_id, s.task_plans.c.session_id == session_id)
            )
            .mappings()
            .first()
        )
        if row is None:
            return {"session_id": session_id, "revision": 0, "goal_revision": 0, "goal": "", "items": []}
        if row["session_epoch"] != session["content_epoch"]:
            raise BusinessError("context_invalidated", "Plan source epoch changed")
        return {
            "session_id": session_id,
            "revision": row["revision"],
            "goal_revision": row["goal_revision"],
            "goal": row["goal"],
            "items": row["items"],
            "updated_at": row["updated_at"],
        }

    def task_plan_for_run(self, agent_id: str, run_id: str) -> Record:
        """Gate plan writes to an active, authorized model run like the task-plan control."""
        enabled = self.connection.execute(
            select(s.agents.c.enabled).where(s.agents.c.id == agent_id)
        ).scalar_one_or_none()
        if not enabled:
            raise BusinessError("agent_disabled", "Agent is disabled")
        unit = cast(UnitOfWork, self)
        unit.assert_context(agent_id, run_id)
        unit.assert_model_authorized(agent_id, run_id)
        run = self._one(s.runs, agent_id, run_id)
        if run["state"] != "running" or run.get("execution_kind") == "owner":
            raise BusinessError("run_not_running", "Task planning requires an active model run")
        settings = unit.settings(agent_id)
        if (
            run["policy_epoch"] != settings["policy_revision"]
            or TASK_PLAN.name in cast(list[JSON], cast(Record, settings["value"])["disabled_tools"])
            or unit.qq_run(agent_id, run_id)
            or unit.run_route(agent_id, run_id)["mode"] != "agent"
        ):
            raise BusinessError("task_plan_not_available", "Task planning is not available under this run's policy")
        return self.task_plan_get(agent_id, str(run["session_id"]))

    def session_latest_user_text(self, agent_id: str, session_id: str) -> str:
        """The owner's latest request in this session (bounded); the plan's goal source."""
        row = (
            self.connection.execute(
                select(s.messages.c.content)
                .where(
                    s.messages.c.agent_id == agent_id,
                    s.messages.c.session_id == session_id,
                    s.messages.c.role == "user",
                    s.messages.c.deleted_at.is_(None),
                )
                .order_by(s.messages.c.seq.desc())
                .limit(1)
            )
            .scalars()
            .first()
        )
        return (str(row) if row else "")[:MAX_LATEST_REQUEST]

    def task_plan_update(self, agent_id: str, run_id: str, request: Mapping[str, JSON]) -> Record:
        current = self.task_plan_for_run(agent_id, run_id)
        keys = set(request)
        if "revision" not in keys or keys - {"revision", "merge", "goal", "goal_revision", "items"}:
            raise BusinessError(
                "task_plan_revision_required", "Updating a task plan requires its observed revision", status=422
            )
        expected = checked_revision(request.get("revision"))
        if current["revision"] != expected:
            raise BusinessError("revision_conflict", "Read the current task plan before updating")
        if not ({"goal", "goal_revision", "items"} & keys):
            return current
        goal = normalize_goal(request["goal"]) if "goal" in keys else str(current["goal"])
        raw = request.get("goal_revision", current["goal_revision"])
        if type(raw) is not int or not 0 <= raw < 2**31:
            raise BusinessError("invalid_task_plan", "goal_revision must be a non-negative integer", status=422)
        merge = request.get("merge", False)
        if type(merge) is not bool:
            raise BusinessError("invalid_task_plan", "merge must be a boolean", status=422)
        items = (
            apply_items(cast(list[Mapping[str, JSON]], current["items"]), request["items"], merge=merge)
            if "items" in keys
            else [dict(item) for item in cast(list[Mapping[str, JSON]], current["items"])]
        )
        if goal == current["goal"] and raw == current["goal_revision"] and items == current["items"]:
            return current
        session_id = str(current["session_id"])
        session = self._plan_session(agent_id, session_id)
        stamp = self.clock.now()
        plan_sha256 = hashlib.sha256(encode({"goal": goal, "goal_revision": raw, "items": items}).encode()).hexdigest()
        values = {
            "goal_revision": raw,
            "goal": goal,
            "items": items,
            "plan_sha256": plan_sha256,
            "session_epoch": session["content_epoch"],
            "updated_at": stamp,
            "revision": expected + 1,
        }
        if expected:
            changed = self.connection.execute(
                update(s.task_plans)
                .where(
                    s.task_plans.c.agent_id == agent_id,
                    s.task_plans.c.session_id == session_id,
                    s.task_plans.c.revision == expected,
                )
                .values(**values)
            ).rowcount
            if changed != 1:
                raise BusinessError("revision_conflict", "Task plan changed while updating")
        else:
            self._record(s.task_plans, {**values, "session_id": session_id, "state": "active"}, agent_id)
        unit = cast(UnitOfWork, self)
        unit.audit(agent_id, "task_plan.updated", run_id, {"revision": expected + 1, "goal_revision": raw})
        unit.event(
            agent_id,
            run_id,
            "task_plan.updated",
            {"revision": expected + 1, "goal_revision": raw, "items": len(items)},
        )
        return {
            "session_id": session_id,
            "revision": expected + 1,
            "goal_revision": raw,
            "goal": goal,
            "items": items,
            "updated_at": stamp,
        }
