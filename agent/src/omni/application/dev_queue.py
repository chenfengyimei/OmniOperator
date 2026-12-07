"""Long-running development queue snapshot derived from durable receipts; read-only."""

from __future__ import annotations

from collections.abc import Mapping
from typing import cast

from ..domain.contracts import JSON
from ..domain.dev_queue import queue_entry, snapshot
from ..domain.task_plan import recovery_advice
from .ports import Clock, DatabasePort, Record


class DevQueueService:
    def __init__(self, database: DatabasePort, clock: Clock) -> None:
        self._db, self._clock = database, clock

    async def snapshot(self, agent_id: str, *, accepting: bool = True, limit: int = 20) -> Record:
        bundle = cast(Record, await self._db.read(lambda u: u.dev_queue_bundle(agent_id, limit)))
        plans = cast(dict[str, Record], bundle["plans"])
        titles = cast(dict[str, str], bundle["titles"])
        approvals = cast(dict[str, Record], bundle["approvals"])
        clarifications = cast(dict[str, int], bundle["clarifications"])
        children = cast(dict[str, list[str]], bundle["children"])
        dispatches = cast(dict[str, list[str]], bundle["dispatches"])
        isolation = cast(dict[str, Record], bundle["isolation"])
        calls = cast(dict[str, Record], bundle["calls"])
        deliveries = cast(dict[str, Record], bundle["deliveries"])
        continuations = cast(dict[str, Record], bundle["continuations"])
        now = self._clock.now()
        entries: list[dict[str, JSON]] = []
        for run in cast(list[Mapping[str, JSON]], bundle["runs"]):
            run_id = str(run["id"])
            session_id = str(run["session_id"])
            delivery = deliveries.get(run_id)
            continuation = continuations.get(run_id)
            advice = recovery_advice(str(run.get("error_code") or ""), continuation, delivery)
            approval = approvals.get(run_id, {})
            entries.append(
                queue_entry(
                    run,
                    title=titles.get(str(run.get("input_message_id") or ""), ""),
                    plan=plans.get(session_id),
                    delivery=delivery,
                    recovery=advice if advice["reason_code"] or advice["missing_evidence"] else None,
                    continuation=continuation,
                    pending_approvals=int(cast(int, approval.get("pending", 0))),
                    resolved_approvals=int(cast(int, approval.get("resolved", 0))),
                    pending_clarifications=clarifications.get(run_id, 0),
                    child_states=children.get(run_id, []),
                    dispatch_states=dispatches.get(run_id, []),
                    isolation=isolation.get(run_id),
                    calls=calls.get(run_id),
                )
            )
        return snapshot(entries, accepting=accepting, now=now)

    async def close(self, timeout_s: float = 30) -> bool:
        return True
