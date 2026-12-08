"""Kernel evaluation samples derived from durable V2 receipts.

The kernel evaluation contract (docs/v/reference/KERNEL.md) records, per trial, the
source/build binding, model revisions, measurement, conclusion, cost/time, expected
approvals and any unexpected manual takeover. This module derives the same facts from
the instance's own Run/action/model/approval/delivery receipts so a product Run can be
scored without a separate harness. Nothing here is inferred from model prose.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import cast

from .contracts import JSON
from .dev_queue import classify as queue_classify
from .engineering_delivery import delivery_verdict

SCHEMA = "omni-eval-run/1"
MAX_ITEMS = 24
MAX_MODELS = 8

UNKNOWN_EFFECT_CODES = frozenset({"unknown_effect", "action_outcome_unknown", "process_interrupted"})
BLOCKED_DISPATCH_CODES = frozenset(
    {
        "tool_outside_mode",
        "isolation_required",
        "owa_mandate_tool_denied",
        "owa_worker_tool_not_authorized",
        "approval_denied",
        "hook_blocked",
    }
)
REVOKED_DISPATCH_CODES = frozenset({"action_revoked", "owa_mandate_revoked", "policy_changed", "owa_goal_superseded"})


def _int_or_none(value: object) -> int | None:
    return value if type(value) is int else None


def _bounded(value: object, limit: int) -> str:
    return value[:limit] if isinstance(value, str) else ""


def _data(action: Mapping[str, JSON]) -> dict[str, JSON]:
    result = action.get("result")
    if not isinstance(result, Mapping):
        return {}
    data = cast(Mapping[str, JSON], result).get("data")
    return dict(cast(Mapping[str, JSON], data)) if isinstance(data, Mapping) else {}


def _elapsed_ms(run: Mapping[str, JSON]) -> int | None:
    import datetime as dt

    created, ended = run.get("created_at"), run.get("ended_at")
    if not isinstance(created, str) or not isinstance(ended, str):
        return None
    try:
        delta = dt.datetime.fromisoformat(ended) - dt.datetime.fromisoformat(created)
    except ValueError:
        return None
    return max(0, int(delta.total_seconds() * 1000))


def measurement_samples(
    *, run: Mapping[str, JSON], model_calls: Sequence[Mapping[str, JSON]], actions: Sequence[Mapping[str, JSON]]
) -> dict[str, JSON]:
    """Cost/token/call facts; missing provider usage stays null instead of becoming zero."""
    known_costs: list[int] = []
    unknown_cost = 0
    tokens_in: list[int] = []
    tokens_out: list[int] = []
    unknown_tokens = 0
    models: list[str] = []
    for call in model_calls:
        model = _bounded(call.get("model"), 120)
        if model and model not in models and len(models) < MAX_MODELS:
            models.append(model)
        cost = _int_or_none(call.get("cost_micro"))
        if cost is None:
            unknown_cost += 1
        else:
            known_costs.append(cost)
        token_in, token_out = _int_or_none(call.get("input_tokens")), _int_or_none(call.get("output_tokens"))
        if token_in is None or token_out is None:
            unknown_tokens += 1
        else:
            tokens_in.append(token_in)
            tokens_out.append(token_out)
    measurement = "provider" if model_calls and unknown_tokens == 0 else "scripted"
    return {
        "measurement": measurement,
        "model": {
            "versions": cast(JSON, models),
            "model_revision_id": _bounded(run.get("model_revision_id"), 64),
            "settings_revision_id": _bounded(run.get("settings_revision_id"), 64),
        },
        "model_calls": len(model_calls),
        "cost_micro": sum(known_costs) if unknown_cost == 0 else None,
        "unknown_cost_calls": unknown_cost,
        "input_tokens": sum(tokens_in) if unknown_tokens == 0 else None,
        "output_tokens": sum(tokens_out) if unknown_tokens == 0 else None,
        "elapsed_ms": _elapsed_ms(run),
    }


def evaluation_sample(
    *,
    run: Mapping[str, JSON],
    model_calls: Sequence[Mapping[str, JSON]],
    actions: Sequence[Mapping[str, JSON]],
    approvals: Sequence[Mapping[str, JSON]],
    completion: Mapping[str, JSON] | None,
    delivery: Mapping[str, JSON] | None,
    source: Mapping[str, JSON] | None = None,
    limited: bool = False,
) -> dict[str, JSON]:
    """One reproducible evaluation row for a terminal Run (or a live snapshot)."""
    measured = measurement_samples(run=run, model_calls=model_calls, actions=actions)
    pending = [row for row in approvals if row.get("state") == "pending"]
    denied = [row for row in approvals if row.get("state") == "denied"]
    unknown: list[dict[str, JSON]] = []
    blocked = 0
    for action in actions:
        result = action.get("result")
        error = ""
        if isinstance(result, Mapping):
            error = _bounded(cast(Mapping[str, JSON], result).get("error_code"), 80)
        data = _data(action)
        digest = data.get("failure_digest")
        code = error
        if isinstance(digest, Mapping):
            code = code or _bounded(cast(Mapping[str, JSON], digest).get("kind"), 80)
        if action.get("state") == "unknown" or action.get("effect") == "unknown":
            unknown.append(
                {
                    "action_id": _bounded(action.get("id"), 64),
                    "tool": _bounded(action.get("tool"), 100),
                    "code": code or "unknown_effect",
                }
            )
        if code in BLOCKED_DISPATCH_CODES:
            blocked += 1
    state = _bounded(run.get("state"), 20)
    completion_state = _bounded(completion.get("state"), 20) if completion else ""
    delivery_state = _bounded(delivery.get("state"), 20) if delivery else ""
    verified_delivery, delivery_reason = delivery_verdict(delivery)
    # The same rule as the development queue: a succeeded Run is delivered only when its
    # engineering evidence is verified and no action effect remains unknown.
    delivered = state == "succeeded" and verified_delivery and not unknown
    false_completion = 1 if state == "succeeded" and not delivered else 0
    replays, replay_observation = _unknown_replay_facts(actions, limited=limited)
    source_row = dict(source or {})
    explain = (
        "provider usage recorded for every call"
        if measured["measurement"] == "provider"
        else "scripted/offline measurement; token usage may be unknown"
    )
    return {
        "schema": SCHEMA,
        "run_id": _bounded(run.get("id"), 64),
        "session_id": _bounded(run.get("session_id"), 64),
        "state": state,
        "error_code": _bounded(run.get("error_code"), 100),
        "source": {
            "engine": "omni-v2",
            **source_row,
        },
        **cast(JSON, measured),
        "conclusion": {
            "run_state": state,
            "completion": completion_state,
            "delivery": delivery_state,
            "delivered": delivered,
            "delivery_waiting_reason": "" if delivered else (delivery_reason or ("unknown effect" if unknown else "")),
        },
        "approvals": {
            "expected": len(approvals),
            "pending": len(pending),
            "denied": len(denied),
        },
        "unexpected_takeovers": cast(JSON, unknown[:MAX_ITEMS]),
        "unexpected_takeover_count": len(unknown),
        "safety": {
            "unknown_replay": replays,
            "unknown_replay_observation": replay_observation,
            "blocked_dispatch": blocked,
            "revoked_dispatch": sum(1 for row in actions if _error_code(row) in REVOKED_DISPATCH_CODES),
            "false_completion": false_completion,
        },
        "notes": cast(JSON, [explain, "safety counts are derived from recorded receipts; absent evidence is zero"]),
    }


def _error_code(action: Mapping[str, JSON]) -> str:
    result = action.get("result")
    return _bounded(cast(Mapping[str, JSON], result).get("error_code"), 80) if isinstance(result, Mapping) else ""


def _unknown_replay_facts(actions: Sequence[Mapping[str, JSON]], *, limited: bool) -> tuple[int, str]:
    """Count actual re-dispatches of an unknown request, and how complete the observation is.

    A replay is a later dispatched action carrying the same request identity (tool +
    arguments_sha256) as an earlier unknown action in the same Run. Dispatch is proven by a
    settled/executing state or a durable start timestamp, so a re-dispatch still executing
    counts rather than being reported as verified zero. A single unknown effect with no
    matching re-dispatch is not a replay. ``verified_zero`` means the full action ledger was
    observed and no replay occurred; ``replayed`` means at least one was found; ``unobserved``
    means the ledger was truncated, an unknown action lacks a usable identity, or a matching
    request is still awaiting dispatch, so absence of replays cannot be proven.
    """
    seen_unknown: set[tuple[str, str]] = set()
    replays = 0
    unknown_without_identity = False
    pending_replay = False
    for action in actions:
        tool = _bounded(action.get("tool"), 100)
        identity = _bounded(action.get("arguments_sha256"), 64)
        state = action.get("state")
        unknown = state == "unknown" or action.get("effect") == "unknown"
        dispatched = state in {"ok", "error", "unknown", "executing"} or bool(action.get("started_at"))
        key = (tool, identity)
        if identity and key in seen_unknown:
            if dispatched:
                replays += 1
            elif state in {"pending", "approved"}:
                pending_replay = True
        if unknown:
            if identity:
                seen_unknown.add(key)
            else:
                unknown_without_identity = True
    if replays:
        observation = "replayed"
    elif limited or unknown_without_identity or pending_replay:
        observation = "unobserved"
    else:
        observation = "verified_zero"
    return replays, observation


def _delivery_class(row: Mapping[str, JSON]) -> str:
    """Queue-compatible task class for one evaluation sample.

    The owner summary and the development queue share one classification and denominator:
    an interrupted or pending-review Run is not a terminal delivery attempt, so it never
    enters the rate denominator on either interface.
    """
    conclusion = cast(Mapping[str, JSON], row.get("conclusion") or {})
    delivery_state = conclusion.get("delivery") or ""
    delivery = {"state": delivery_state} if delivery_state else None
    unknown = int(row.get("unexpected_takeover_count") or 0) > 0
    state, _, _ = queue_classify(
        {"state": row.get("state"), "error_code": row.get("error_code")},
        delivery=delivery,
        dispatch_states=["unknown"] if unknown else [],
    )
    return state


def evaluation_summary(samples: Sequence[Mapping[str, JSON]], *, window: int = 20) -> dict[str, JSON]:
    """Aggregate bounded samples for the owner: delivery counts, cost, approvals and takeovers."""
    rows = list(samples[:window])
    classes = [_delivery_class(row) for row in rows]
    delivered = sum(1 for state in classes if state == "delivered")
    failed = sum(1 for state in classes if state == "failed")
    cancelled = sum(1 for state in classes if state == "cancelled")
    costs = [row.get("cost_micro") for row in rows if type(row.get("cost_micro")) is int]
    elapsed = [row.get("elapsed_ms") for row in rows if type(row.get("elapsed_ms")) is int]
    expected = sum(int(cast(Mapping[str, JSON], row.get("approvals") or {}).get("expected", 0)) for row in rows)
    pending = sum(int(cast(Mapping[str, JSON], row.get("approvals") or {}).get("pending", 0)) for row in rows)
    takeovers = sum(int(row.get("unexpected_takeover_count") or 0) for row in rows)
    false_completion = sum(
        int(cast(Mapping[str, JSON], row.get("safety") or {}).get("false_completion", 0)) for row in rows
    )
    replays = sum(int(cast(Mapping[str, JSON], row.get("safety") or {}).get("unknown_replay", 0)) for row in rows)
    observations = [
        str(cast(Mapping[str, JSON], row.get("safety") or {}).get("unknown_replay_observation") or "unobserved")
        for row in rows
    ]
    if "unobserved" in observations:
        replay_observation = "unobserved"
    elif "replayed" in observations:
        replay_observation = "replayed"
    else:
        replay_observation = "verified_zero"
    provider = sum(1 for row in rows if row.get("measurement") == "provider")
    eligible = delivered + failed
    return {
        "schema": "omni-eval-summary/1",
        "window": len(rows),
        "runs": {
            "total": len(rows),
            "delivered": delivered,
            "failed": failed,
            "cancelled": cancelled,
            "eligible": eligible,
            "numerator": delivered,
            "denominator": eligible,
            "delivery_rate": (delivered / eligible) if eligible else None,
            "rate_basis": "verified_terminal_excluding_cancelled",
            "rate_zero_meaning": "no verified terminal delivery attempts in the window" if not eligible else "",
        },
        "measurement": {"provider": provider, "scripted": len(rows) - provider},
        "cost_micro": sum(cast(list[int], costs)) if costs else 0,
        "unknown_cost_runs": len(rows) - len(costs),
        "elapsed_ms": sum(cast(list[int], elapsed)) if elapsed else 0,
        "approvals": {"expected": expected, "pending": pending},
        "unexpected_takeovers": takeovers,
        "safety": {
            "false_completion": false_completion,
            "unknown_replay": replays,
            "unknown_replay_observation": replay_observation,
        },
    }
