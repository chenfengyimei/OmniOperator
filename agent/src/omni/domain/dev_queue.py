"""Long-running engineering queue projection; pure rules over durable run/plan receipts.

DEV-09 uses this module to answer, from existing records only: what is running, who or
what a task is waiting for, what else can be delivered now, what was delivered with which
evidence, and where the owner had to take over unexpectedly. It never dispatches, approves
or re-executes anything.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import cast

from .contracts import JSON
from .engineering_delivery import delivery_verdict

MAX_ENTRIES = 40
MAX_TITLE = 200
MAX_DETAIL = 400

QUEUE_STATES = (
    "running",
    "waiting_approval",
    "waiting_clarification",
    "waiting_dependency",
    "waiting_remote",
    "waiting_isolation",
    "review",
    "ready",
    "delivered",
    "failed",
    "cancelled",
)
WAITING_STATES = frozenset(
    {"waiting_approval", "waiting_clarification", "waiting_dependency", "waiting_remote", "waiting_isolation", "review"}
)
TERMINAL_STATES = frozenset({"delivered", "failed", "cancelled"})
EXPECTED_REVIEW_REASONS = frozenset(
    {
        "approval_review",
        "unknown_effect",
        "source_changed",
        "authorization_revoked",
        "model_unavailable",
        "context_overflow",
        "budget_exhausted",
        "timeout_unknown",
        "no_progress",
        "restart_limit",
        "process_interrupted",
    }
)


def _bounded(value: object, limit: int) -> str:
    return str(value)[:limit] if value is not None else ""


def delivery_counts(delivery: Mapping[str, JSON] | None) -> dict[str, JSON]:
    if not delivery:
        return {"state": "", "files": 0, "verified_files": 0, "checks": 0, "accepted_checks": 0, "pending": 0}
    files = [row for row in cast(list[Mapping[str, JSON]], delivery.get("files") or []) if isinstance(row, dict)]
    checks = [row for row in cast(list[Mapping[str, JSON]], delivery.get("checks") or []) if isinstance(row, dict)]
    pending = cast(list[object], delivery.get("pending") or [])
    return {
        "state": _bounded(delivery.get("state"), 40),
        "files": len(files),
        "verified_files": sum(1 for row in files if row.get("verified_by")),
        "checks": len(checks),
        "accepted_checks": sum(1 for row in checks if row.get("accepted")),
        "pending": len(pending),
    }


def plan_progress(plan: Mapping[str, JSON] | None) -> dict[str, JSON]:
    if not plan:
        return {
            "revision": 0,
            "goal_revision": 0,
            "goal": "",
            "items": 0,
            "completed": 0,
            "in_progress": 0,
            "next_action": "",
        }
    items = [row for row in cast(list[Mapping[str, JSON]], plan.get("items") or []) if isinstance(row, dict)]
    next_action = plan.get("next_action")
    next_text = ""
    if isinstance(next_action, dict):
        next_text = _bounded(next_action.get("next_action") or next_action.get("title"), MAX_TITLE)
    return {
        "revision": plan.get("revision", 0),
        "goal_revision": plan.get("goal_revision", 0),
        "goal": _bounded(plan.get("goal"), MAX_DETAIL),
        "items": len(items),
        "completed": sum(1 for row in items if row.get("status") == "completed"),
        "in_progress": sum(1 for row in items if row.get("status") == "in_progress"),
        "next_action": next_text,
    }


def classify(
    run: Mapping[str, JSON],
    *,
    pending_approvals: int = 0,
    pending_clarifications: int = 0,
    child_states: Sequence[str] = (),
    dispatch_states: Sequence[str] = (),
    isolation: Mapping[str, JSON] | None = None,
    recovery: Mapping[str, JSON] | None = None,
    continuation: Mapping[str, JSON] | None = None,
    delivery: Mapping[str, JSON] | None = None,
) -> tuple[str, str, str]:
    """Return (queue_state, waiting_on, detail) for one run."""
    state = str(run.get("state") or "")
    if state == "succeeded":
        # A succeeded Run is delivered only when no remote effect is unknown and its
        # engineering evidence is verified; otherwise it stays pending review with the
        # recorded waiting reason instead of inflating the delivery rate.
        if "unknown" in dispatch_states:
            return "review", "owner", "remote action outcome unknown"
        delivered, reason = delivery_verdict(delivery)
        if delivered:
            return "delivered", "", ""
        return "review", "owner", reason
    if state == "failed":
        advice = recovery or {}
        reason = str(advice.get("reason_code") or run.get("error_code") or "")
        if advice.get("review_required") or reason not in EXPECTED_REVIEW_REASONS:
            return "review", "owner", _bounded(advice.get("summary") or run.get("error_code"), MAX_DETAIL)
        return "failed", "", _bounded(advice.get("summary") or run.get("error_code"), MAX_DETAIL)
    if state == "interrupted":
        reason = str((continuation or {}).get("reason") or "")
        return "review", "owner", _bounded(reason or "interrupted", MAX_DETAIL)
    if state == "cancelled":
        return "cancelled", "", ""
    if state == "queued":
        return "ready", "", ""
    if state == "waiting_approval" or pending_approvals:
        return "waiting_approval", "owner", f"{pending_approvals or 1} pending approval(s)"
    if pending_clarifications:
        return "waiting_clarification", "owner", f"{pending_clarifications} pending clarification(s)"
    active_children = [
        child for child in child_states if child not in {"succeeded", "failed", "cancelled", "interrupted"}
    ]
    if active_children:
        return "waiting_dependency", "children", f"{len(active_children)} child run(s) still active"
    unknown_remote = [item for item in dispatch_states if item in {"unknown", "running", "pending"}]
    if unknown_remote:
        waiting = "unknown" in unknown_remote
        return (
            ("review", "owner", "remote action outcome unknown")
            if waiting
            else (
                "waiting_remote",
                "remote",
                f"{len(unknown_remote)} remote dispatch(es) outstanding",
            )
        )
    if isolation and (bool(isolation.get("resource_hold")) or isolation.get("cleanup_state") in {"pending", "failed"}):
        return "waiting_isolation", "cleanup", "isolation resource cleanup is not proven yet"
    return "running", "", ""


def queue_entry(
    run: Mapping[str, JSON],
    *,
    title: str = "",
    plan: Mapping[str, JSON] | None = None,
    delivery: Mapping[str, JSON] | None = None,
    recovery: Mapping[str, JSON] | None = None,
    continuation: Mapping[str, JSON] | None = None,
    pending_approvals: int = 0,
    resolved_approvals: int = 0,
    pending_clarifications: int = 0,
    child_states: Sequence[str] = (),
    dispatch_states: Sequence[str] = (),
    isolation: Mapping[str, JSON] | None = None,
    calls: Mapping[str, JSON] | None = None,
) -> dict[str, JSON]:
    state, waiting_on, detail = classify(
        run,
        pending_approvals=pending_approvals,
        pending_clarifications=pending_clarifications,
        child_states=child_states,
        dispatch_states=dispatch_states,
        isolation=isolation,
        recovery=recovery,
        continuation=continuation,
        delivery=delivery,
    )
    evidence = delivery_counts(delivery)
    progress = plan_progress(plan)
    advice = recovery or {}
    reason = str(advice.get("reason_code") or (continuation or {}).get("reason") or "")
    unexpected = state == "review" or (state == "failed" and reason not in EXPECTED_REVIEW_REASONS)
    call_facts = calls or {}
    cost = call_facts.get("cost_micro")
    unknown_cost = call_facts.get("unknown_cost", 0)
    return {
        "run_id": _bounded(run.get("id"), 64),
        "session_id": _bounded(run.get("session_id"), 64),
        "title": _bounded(progress["goal"] or title or "会话中的工作", MAX_TITLE),
        "state": state,
        "waiting_on": waiting_on,
        "detail": detail,
        "created_at": _bounded(run.get("created_at"), 40),
        "ended_at": _bounded(run.get("ended_at"), 40),
        "error_code": _bounded(run.get("error_code"), 100),
        "plan": progress,
        "delivery": evidence,
        "recovery": {
            "reason_code": _bounded(advice.get("reason_code"), 60),
            "summary": _bounded(advice.get("summary"), MAX_DETAIL),
            "next_actions": cast(JSON, list(cast(list[object], advice.get("next_actions") or []))[:3]),
        },
        "approvals": {"pending": pending_approvals, "resolved": resolved_approvals},
        "calls": {
            "count": call_facts.get("count", 0),
            "cost_micro": cast(JSON, cost),
            "unknown_cost": unknown_cost,
        },
        "unexpected_takeover": unexpected,
    }


def snapshot(
    entries: Sequence[Mapping[str, JSON]],
    *,
    accepting: bool,
    now: str = "",
) -> dict[str, JSON]:
    """Queue view with per-class counts, delivery rate and the owner's next actions."""
    ordered = list(entries[:MAX_ENTRIES])
    counts = {state: 0 for state in QUEUE_STATES}
    for entry in ordered:
        state = str(entry.get("state") or "")
        if state in counts:
            counts[state] += 1
    active = [entry for entry in ordered if entry.get("state") in {"running", "ready"}]
    waiting = [entry for entry in ordered if entry.get("state") in WAITING_STATES]
    delivered = [entry for entry in ordered if entry.get("state") == "delivered"]
    terminal = [entry for entry in ordered if entry.get("state") in TERMINAL_STATES]
    failed = counts["failed"]
    completed = len(delivered)
    # Owner-visible terminal work only: an owner-requested cancellation is not a
    # delivery attempt, so it must not lower the rate. The basis is explicit.
    eligible = completed + failed
    rate = (completed / eligible) if eligible else None
    owner_actions: list[dict[str, JSON]] = []
    for entry in waiting:
        if entry.get("state") == "waiting_approval":
            owner_actions.append({"run_id": entry.get("run_id"), "action": "approve", "detail": entry.get("detail")})
        elif entry.get("state") == "review" or entry.get("unexpected_takeover"):
            owner_actions.append(
                {
                    "run_id": entry.get("run_id"),
                    "action": "review",
                    "detail": _bounded(entry.get("recovery"), MAX_DETAIL)
                    if isinstance(entry.get("recovery"), str)
                    else entry.get("detail") or "review the recorded receipts",
                }
            )
        elif entry.get("state") == "waiting_remote":
            owner_actions.append(
                {"run_id": entry.get("run_id"), "action": "wait_remote", "detail": entry.get("detail")}
            )
    next_ready = next((entry for entry in ordered if entry.get("state") == "ready"), None)
    expected_approvals = sum(
        int(cast(int, (entry.get("approvals") or {}).get("resolved", 0)))
        + int(cast(int, (entry.get("approvals") or {}).get("pending", 0)))
        for entry in ordered
    )
    unexpected = [entry for entry in ordered if entry.get("unexpected_takeover")]
    return {
        "accepting": bool(accepting),
        "now": now,
        "counts": cast(JSON, counts),
        "entries": cast(JSON, ordered),
        "next_ready": cast(JSON, next_ready),
        "active_count": len(active),
        "waiting_count": len(waiting),
        "sleeping": bool(ordered) and not active and bool(waiting),
        "owner_actions": cast(JSON, owner_actions[:8]),
        "metrics": {
            "delivered": completed,
            "failed": failed,
            "cancelled": counts["cancelled"],
            "terminal": len(terminal),
            "delivery_rate": cast(JSON, rate),
            "rate_basis": "owner_terminal_excluding_cancelled",
            "numerator": completed,
            "denominator": eligible,
            "rate_zero_meaning": "no verified terminal delivery attempts in the window" if not eligible else "",
            "eligible": eligible,
            "cancelled_excluded": counts["cancelled"],
            "window_runs": len(ordered),
            "private_excluded": True,
            "planned_approvals": expected_approvals,
            "unexpected_takeovers": len(unexpected),
            "unexpected_reasons": cast(
                JSON,
                [
                    {
                        "run_id": entry.get("run_id"),
                        "reason_code": (entry.get("recovery") or {}).get("reason_code", ""),
                        "error_code": entry.get("error_code", ""),
                    }
                    for entry in unexpected[:8]
                ],
            ),
        },
        "truncated": len(entries) > MAX_ENTRIES,
    }
