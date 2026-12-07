"""Engineering plan control and model-facing hints; no execution or authorization changes."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from typing import cast

from jsonschema import Draft202012Validator

from ..domain.contracts import JSON, ActionResult, BusinessError, InvocationContext, Outcome
from ..domain.task_plan import TASK_PLAN, plan_status
from ..domain.task_plan import notice as render_notice
from .ports import Clock, DatabasePort, Record, UnitOfWork


class TaskPlanService:
    def __init__(self, database: DatabasePort, clock: Clock) -> None:
        self._db, self._clock = database, clock

    async def notice(self, agent_id: str, run_id: str) -> str:
        def read(unit: UnitOfWork) -> tuple[Record, str, Record | None]:
            plan = unit.task_plan_for_run(agent_id, run_id)
            session_id = str(unit.get_run(agent_id, run_id)["session_id"])
            return plan, unit.session_latest_user_text(agent_id, session_id), unit.run_delivery(agent_id, run_id)

        plan, goal_text, delivery = await self._db.read(read)
        if not plan["revision"] and not plan["goal"] and not plan["items"]:
            # No plan registered: never append plan guidance to ordinary user messages.
            return ""
        return render_notice(plan, goal_text=goal_text, delivery=delivery, now=self._clock.now())

    async def status(self, agent_id: str, session_id: str) -> Record:
        def read(unit: UnitOfWork) -> Record:
            plan = unit.task_plan_get(agent_id, session_id)
            latest = unit.session_latest_user_text(agent_id, session_id)
            return {
                "session_id": session_id,
                "revision": plan["revision"],
                "goal_revision": plan["goal_revision"],
                "goal": plan["goal"],
                "owner_latest_request": latest,
                "items": plan["items"],
                "status": plan_status(
                    cast(list[Mapping[str, JSON]], plan["items"]),
                    goal_revision=cast(int, plan["goal_revision"]),
                    now=self._clock.now(),
                ),
            }

        return await self._db.read(read)

    async def invoke(
        self, name: str, arguments: Mapping[str, JSON], *, operation_id: str, context: InvocationContext
    ) -> ActionResult:
        if name != TASK_PLAN.name:
            return ActionResult(Outcome.ERROR, "Unknown task-plan control", error_code="tool_not_found")
        validator = Draft202012Validator(TASK_PLAN.parameters)
        valid = cast(Callable[[object], bool], getattr(validator, "is_valid"))
        if not valid(arguments):
            return ActionResult(Outcome.ERROR, "Invalid task-plan arguments", error_code="invalid_task_plan")
        writes = any(key in arguments for key in ("goal", "goal_revision", "items"))

        def operate(unit: UnitOfWork) -> Record:
            current = unit.task_plan_for_run(context.agent_id, context.run_id)
            if str(current["session_id"]) != context.session_id:
                raise BusinessError("task_plan_scope_changed", "Task plan belongs to a different session")
            return unit.task_plan_update(context.agent_id, context.run_id, dict(arguments)) if writes else current

        try:
            result = await (self._db.write(operate) if writes else self._db.read(operate))
            return ActionResult(Outcome.OK, json.dumps(result, ensure_ascii=False), data=result)
        except BusinessError as exc:
            if exc.code in {
                "invalid_task_plan",
                "task_plan_revision_required",
                "task_plan_scope_changed",
                "revision_conflict",
                "task_plan_not_available",
            }:
                return ActionResult(Outcome.ERROR, exc.message, error_code=exc.code)
            raise

    async def close(self, timeout_s: float = 30) -> bool:
        return True
