"""Persistent engineering plans and bounded recovery rules; no I/O or authorization.

DEV-03 keeps one plan per session: a goal version, items with acceptance criteria,
dependencies, the next concrete action, an optional budget and deadline, and reuse
references to already verified receipts. The plan is model bookkeeping, never success
evidence: a checked item still needs a structured verification receipt.

The same module classifies failed checks (failing test ids, related files, diagnostic
excerpt), decides which failures may be retried at all, and derives an owner-visible
recovery advice for failed or interrupted runs.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from typing import cast

from .contracts import JSON, BusinessError, ToolSpec

MAX_ITEMS = 32
MAX_ITEMS_BYTES = 48000
MAX_ACCEPTANCE = 8
MAX_ACCEPTANCE_CHARS = 500
MAX_GOAL_CHARS = 4000
MAX_TITLE_CHARS = 500
MAX_ACTION_CHARS = 500
MAX_DEADLINE_CHARS = 40
MAX_REFS = 8
MAX_TOP_ACTIONS = 3
MAX_DIGEST_EXCERPT = 300
MAX_IDENTICAL_FAILURES = 2
MAX_CONSECUTIVE_FAILURES = 4

STATUSES = ("pending", "in_progress", "completed", "cancelled", "blocked")
REUSE_KINDS = ("file", "check", "patch", "receipt")
_ID = re.compile(r"[A-Za-z0-9_.:-]{1,100}")
_DEADLINE = re.compile(r"\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}(:\d{2})?(Z|[+-]\d{2}:\d{2})?)?")
_NODEID = re.compile(r"(FAILED|ERROR)\s+([^\s:]+(?:::[^\s]+)?)")
_PATH = re.compile(
    r"(?:^|[\s('\"`])((?:[A-Za-z0-9_.-]+/)*[A-Za-z0-9_.-]+\.(?:py|ts|tsx|js|mjs|md|json|toml|ya?ml|cs|go|rs|java|kt|sql|c|cc|cpp|h|hpp))(?::(\d+))?"
)
_EXIT = re.compile(r"(?:exit code|退出码)\s*[:=]?\s*(-?\d{1,4})", re.IGNORECASE)

TASK_PLAN = ToolSpec(
    "task_plan",
    "Read or revise this session's engineering plan. Omit goal/items to read. Writing requires the "
    "observed integer revision; provide goal_revision (bump it when the owner's goal changed), items "
    "with acceptance criteria, depends_on ids, next_action, optional budget_micro/deadline, and reuse "
    "references to receipts that still apply. The plan is bookkeeping, not success evidence: completed "
    "items still need a structured readback or check receipt.",
    {
        "type": "object",
        "properties": {
            "revision": {"type": "integer", "minimum": 0},
            "merge": {"type": "boolean"},
            "goal_revision": {"type": "integer", "minimum": 0},
            "goal": {"type": "string", "minLength": 1, "maxLength": MAX_GOAL_CHARS},
            "items": {
                "type": "array",
                "maxItems": MAX_ITEMS,
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string", "pattern": "^[A-Za-z0-9_.:-]{1,100}$"},
                        "title": {"type": "string", "minLength": 1, "maxLength": MAX_TITLE_CHARS},
                        "status": {"type": "string", "enum": list(STATUSES)},
                        "acceptance": {
                            "type": "array",
                            "maxItems": MAX_ACCEPTANCE,
                            "items": {"type": "string", "minLength": 1, "maxLength": MAX_ACCEPTANCE_CHARS},
                        },
                        "depends_on": {
                            "type": "array",
                            "maxItems": MAX_REFS,
                            "items": {"type": "string", "maxLength": 100},
                        },
                        "next_action": {"type": "string", "maxLength": MAX_ACTION_CHARS},
                        "budget_micro": {"type": "integer", "minimum": 0, "maximum": 1000000000000},
                        "deadline": {"type": "string", "maxLength": MAX_DEADLINE_CHARS},
                        "goal_revision": {"type": "integer", "minimum": 0},
                        "reuse": {
                            "type": "array",
                            "maxItems": MAX_REFS,
                            "items": {
                                "type": "object",
                                "properties": {
                                    "kind": {"type": "string", "enum": list(REUSE_KINDS)},
                                    "id": {"type": "string", "minLength": 1, "maxLength": 200},
                                    "version": {"type": "string", "maxLength": 200},
                                },
                                "required": ["kind", "id"],
                                "additionalProperties": False,
                            },
                        },
                    },
                    "required": ["id", "title"],
                    "additionalProperties": False,
                },
            },
        },
        "additionalProperties": False,
    },
)

_ITEM_KEYS = {
    "id",
    "title",
    "status",
    "acceptance",
    "depends_on",
    "next_action",
    "budget_micro",
    "deadline",
    "goal_revision",
    "reuse",
}


def invalid(message: str = "Task plan shape, dependencies or size is invalid") -> BusinessError:
    return BusinessError("invalid_task_plan", message, status=422)


def revision(value: object) -> int:
    if type(value) is not int or not 0 <= value < 2**63 - 1:
        raise BusinessError(
            "task_plan_revision_required", "Updating a task plan requires its observed integer revision", status=422
        )
    return value


def encode(value: object) -> str:
    return json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(",", ":"))


def _text(value: object, limit: int, *, required: bool = False) -> str:
    if value is None and not required:
        return ""
    if not isinstance(value, str) or "\x00" in value or len(value) > limit:
        raise invalid()
    text = value.strip()
    if required and not text:
        raise invalid()
    return text


def normalize_goal(value: object) -> str:
    return _text(value, MAX_GOAL_CHARS)


def _item(raw: object) -> dict[str, JSON]:
    if not isinstance(raw, dict):
        raise invalid()
    patch = cast(dict[str, object], raw)
    if set(patch) - _ITEM_KEYS:
        raise invalid()
    identity = patch.get("id")
    if not isinstance(identity, str) or not _ID.fullmatch(identity):
        raise invalid()
    title = _text(patch.get("title"), MAX_TITLE_CHARS, required=True)
    status = patch.get("status", "pending")
    if not isinstance(status, str) or status not in STATUSES:
        raise invalid()
    acceptance_raw = patch.get("acceptance", [])
    if not isinstance(acceptance_raw, list) or len(cast(list[object], acceptance_raw)) > MAX_ACCEPTANCE:
        raise invalid()
    acceptance = [_text(entry, MAX_ACCEPTANCE_CHARS, required=True) for entry in cast(list[object], acceptance_raw)]
    depends_raw = patch.get("depends_on", [])
    if not isinstance(depends_raw, list) or len(cast(list[object], depends_raw)) > MAX_REFS:
        raise invalid()
    depends: list[str] = []
    for entry in cast(list[object], depends_raw):
        candidate = _text(entry, 100, required=True)
        if not _ID.fullmatch(candidate) or candidate == identity or candidate in depends:
            raise invalid()
        depends.append(candidate)
    next_action = _text(patch.get("next_action"), MAX_ACTION_CHARS)
    budget = patch.get("budget_micro")
    if budget is not None and (type(budget) is not int or not 0 <= budget <= 10**12):
        raise invalid()
    deadline = _text(patch.get("deadline"), MAX_DEADLINE_CHARS)
    if deadline and not _DEADLINE.fullmatch(deadline):
        raise invalid()
    goal_revision = patch.get("goal_revision")
    if goal_revision is not None and (type(goal_revision) is not int or not 0 <= goal_revision < 2**31):
        raise invalid()
    reuse_raw = patch.get("reuse", [])
    if not isinstance(reuse_raw, list) or len(cast(list[object], reuse_raw)) > MAX_REFS:
        raise invalid()
    reuse: list[dict[str, JSON]] = []
    for entry in cast(list[object], reuse_raw):
        if not isinstance(entry, dict):
            raise invalid()
        ref = cast(dict[str, object], entry)
        kind = ref.get("kind")
        if set(ref) - {"kind", "id", "version"} or kind not in REUSE_KINDS:
            raise invalid()
        reuse.append(
            {
                "kind": cast(JSON, kind),
                "id": _text(ref.get("id"), 200, required=True),
                "version": _text(ref.get("version"), 200),
            }
        )
    item: dict[str, JSON] = {"id": identity, "title": title, "status": status}
    if acceptance:
        item["acceptance"] = cast(JSON, acceptance)
    if depends:
        item["depends_on"] = cast(JSON, depends)
    if next_action:
        item["next_action"] = next_action
    if budget is not None:
        item["budget_micro"] = budget
    if deadline:
        item["deadline"] = deadline
    if goal_revision is not None:
        item["goal_revision"] = goal_revision
    if reuse:
        item["reuse"] = cast(JSON, reuse)
    return item


def _check_dependencies(items: Sequence[Mapping[str, JSON]]) -> None:
    by_id = {str(item["id"]): item for item in items}
    for item in items:
        visited: set[str] = set()
        stack = [str(item["id"])]
        while stack:
            current = stack.pop()
            if current in visited or len(visited) > 16:
                raise invalid("Task plan dependencies contain a cycle")
            visited.add(current)
            for dependency in cast(list[object], by_id[current].get("depends_on") or []):
                name = str(dependency)
                if name not in by_id:
                    raise invalid("Task plan depends on an unknown item")
                stack.append(name)


def normalize_items(proposed: object) -> list[dict[str, JSON]]:
    if not isinstance(proposed, list) or len(cast(list[object], proposed)) > MAX_ITEMS:
        raise invalid()
    items = [_item(entry) for entry in cast(list[object], proposed)]
    identities = [str(item["id"]) for item in items]
    if len(set(identities)) != len(identities):
        raise invalid("Task plan item ids must be unique")
    _check_dependencies(items)
    if len(encode(items)) > MAX_ITEMS_BYTES:
        raise invalid("Task plan exceeds the stored size limit")
    return items


def apply_items(
    current: Sequence[Mapping[str, JSON]], proposed: object, *, merge: bool = False
) -> list[dict[str, JSON]]:
    """Replace the plan, or merge by id (unmentioned items keep their structured fields)."""
    incoming = normalize_items(proposed)
    if not merge:
        return incoming
    result = [dict(item) for item in current]
    positions = {str(item["id"]): index for index, item in enumerate(result)}
    for patch in incoming:
        identity = str(patch["id"])
        if identity in positions:
            result[positions[identity]] = patch
        else:
            positions[identity] = len(result)
            result.append(patch)
    _check_dependencies(result)
    if len(result) > MAX_ITEMS or len(encode(result)) > MAX_ITEMS_BYTES:
        raise invalid("Task plan exceeds the stored size limit")
    return result


def _deadline_key(item: Mapping[str, JSON]) -> str:
    return str(item.get("deadline") or "")


def plan_status(
    items: Sequence[Mapping[str, JSON]],
    *,
    goal_revision: int,
    now: str = "",
    remaining_budget_micro: int | None = None,
) -> dict[str, JSON]:
    """Derive readiness, the next concrete action and stale/blocked reasons."""
    by_id = {str(item["id"]): item for item in items}
    completed = {identity for identity, item in by_id.items() if item["status"] == "completed"}
    rows: list[dict[str, JSON]] = []
    ready: list[str] = []
    for item in items:
        identity, status = str(item["id"]), str(item["status"])
        dependencies = [str(value) for value in cast(list[object], item.get("depends_on") or [])]
        blocked_by = [dep for dep in dependencies if dep not in completed]
        item_revision = item.get("goal_revision")
        stale = (
            status in {"pending", "in_progress", "blocked"}
            and type(item_revision) is int
            and item_revision < goal_revision
        )
        deadline = _deadline_key(item)
        overdue = bool(deadline and now and deadline < now and status in {"pending", "in_progress", "blocked"})
        budget = item.get("budget_micro")
        budget_short = (
            remaining_budget_micro is not None
            and type(budget) is int
            and budget > remaining_budget_micro
            and status in {"pending", "in_progress", "blocked"}
        )
        waiting = status == "blocked" or bool(blocked_by)
        startable = status == "pending" and not waiting and not stale and not overdue and not budget_short
        if status == "in_progress" and not waiting and not stale and not overdue and not budget_short:
            startable = True
        if startable:
            ready.append(identity)
        row: dict[str, JSON] = {
            "id": identity,
            "title": item["title"],
            "status": status,
            "acceptance": cast(JSON, list(cast(list[object], item.get("acceptance") or []))),
            "depends_on": cast(JSON, dependencies),
            "next_action": item.get("next_action") or "",
            "reuse": cast(JSON, list(cast(list[object], item.get("reuse") or []))),
        }
        if blocked_by:
            row["blocked_by"] = cast(JSON, blocked_by)
            row["reason"] = "dependency_pending"
        elif status == "blocked":
            row["reason"] = "marked_blocked"
        elif stale:
            row["reason"] = "goal_revised"
        elif overdue:
            row["reason"] = "deadline_passed"
        elif budget_short:
            row["reason"] = "budget_insufficient"
        else:
            row["reason"] = ""
        if deadline:
            row["deadline"] = deadline
        if type(budget) is int:
            row["budget_micro"] = budget
        rows.append(row)
    next_item = next(
        (row for row in rows if row["status"] == "in_progress" and str(row["reason"]) == ""),
        None,
    ) or next((row for row in rows if row["id"] in ready), None)
    counts = {status: sum(1 for item in items if item["status"] == status) for status in STATUSES}
    counts["stale"] = sum(1 for row in rows if row["reason"] == "goal_revised")
    counts["overdue"] = sum(1 for row in rows if row["reason"] == "deadline_passed")
    return {
        "goal_revision": goal_revision,
        "counts": cast(JSON, counts),
        "next_action": cast(JSON, next_item),
        "ready": cast(JSON, ready),
        "items": cast(JSON, rows),
    }


def notice(
    plan: Mapping[str, JSON],
    *,
    goal_text: str,
    delivery: Mapping[str, JSON] | None,
    now: str = "",
    remaining_budget_micro: int | None = None,
) -> str:
    """Bounded model-facing plan hint: goal, next action, acceptance and recent evidence."""
    items = cast(list[Mapping[str, JSON]], plan.get("items") or [])
    revision_value = plan.get("revision", 0)
    goal_revision = plan.get("goal_revision", 0)
    if not items and not plan.get("goal") and not goal_text:
        return ""
    status = plan_status(
        items,
        goal_revision=cast(int, goal_revision) if type(goal_revision) is int else 0,
        now=now,
        remaining_budget_micro=remaining_budget_micro,
    )
    payload: dict[str, JSON] = {
        "revision": revision_value,
        "goal_revision": goal_revision,
        "goal": str(plan.get("goal") or "")[:400],
        "owner_latest_request": goal_text[:400],
        "plan_status": status,
    }
    if delivery:
        files = [row for row in cast(list[Mapping[str, JSON]], delivery.get("files") or []) if row.get("verified_by")]
        checks = [pair for pair in cast(list[Mapping[str, JSON]], delivery.get("checks") or []) if pair.get("accepted")]
        pending = [row.get("code") for row in cast(list[Mapping[str, JSON]], delivery.get("pending") or [])]
        payload["verified_so_far"] = {
            "files": [{"path": row.get("path"), "version": str(row.get("version") or "")[:12]} for row in files[:8]],
            "accepted_checks": [str(pair.get("command") or "")[:160] for pair in checks[:4]],
            "still_missing": cast(JSON, pending[:8]),
        }
    encoded = encode(payload)
    if len(encoded) > 6000:
        payload.pop("plan_status", None)
        encoded = encode(payload)
    return (
        "\nEngineering plan (model bookkeeping; checked items are not success evidence). "
        "Follow next_action, keep acceptance criteria, and revise goal_revision when the owner's "
        "requirements changed; mark reusable receipts instead of repeating verified work. Use "
        "task_plan to read or update:\n" + encoded
    )


FAILURE_KINDS = (
    "test_failed",
    "command_failed",
    "command_unavailable",
    "timeout",
    "unknown_effect",
    "denied",
    "invalid_arguments",
    "tool_unavailable",
    "rejected",
)


def classify_failure(*, state: str, effect: str, error_code: str = "", exit_code: object = None, text: str = "") -> str:
    code = error_code or ""
    if state == "denied" or code in {"approval_denied", "action_revoked", "isolation_required", "hook_blocked"}:
        return "denied"
    if code in {"command_timeout", "capability_timeout"}:
        return "timeout"
    if code in {"command_unavailable", "unsupported_capability", "tool_not_found"}:
        return "tool_unavailable"
    if code in {"invalid_tool_arguments"}:
        return "invalid_arguments"
    if state == "unknown" or effect == "unknown":
        return "unknown_effect"
    if type(exit_code) is int and exit_code != 0:
        return (
            "test_failed"
            if re.search(r"(FAILED|failed|assert|Traceback|错误)", text, re.IGNORECASE)
            else "command_failed"
        )
    if state == "error":
        return "command_failed"
    return "rejected"


def failure_digest(
    *,
    tool: str,
    state: str,
    effect: str,
    error_code: str = "",
    exit_code: object = None,
    text: str = "",
    limit: int = 8,
) -> dict[str, JSON]:
    """Bounded diagnostics extracted from a failed tool receipt for the next repair step."""
    nodes: list[str] = []
    paths: list[str] = []
    for match in _NODEID.finditer(text):
        candidate = match.group(2)[:200]
        if candidate not in nodes:
            nodes.append(candidate)
    for match in _PATH.finditer(text):
        candidate = match.group(1)[:200]
        if candidate not in paths:
            paths.append(candidate)
    exit_match = _EXIT.search(text)
    parsed_exit = int(exit_match.group(1)) if exit_match else exit_code if type(exit_code) is int else None
    excerpt_lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip() and not line.startswith(("diff --git", "@@", "---", "+++"))
    ]
    excerpt = "\n".join(excerpt_lines[-6:])[:MAX_DIGEST_EXCERPT]
    kind = classify_failure(state=state, effect=effect, error_code=error_code, exit_code=parsed_exit, text=text)
    return {
        "tool": tool[:100],
        "kind": kind,
        "nodeids": cast(JSON, nodes[:limit]),
        "files": cast(JSON, paths[:limit]),
        "exit_code": cast(JSON, parsed_exit),
        "excerpt": excerpt,
        "retryable_before_dispatch": effect == "none" and kind in {"tool_unavailable", "invalid_arguments"},
    }


def digest_line(digest: Mapping[str, JSON]) -> str:
    parts = [f"class={digest.get('kind')}"]
    nodes = cast(list[object], digest.get("nodeids") or [])
    files = cast(list[object], digest.get("files") or [])
    if nodes:
        parts.append("failing=" + ", ".join(str(value) for value in nodes[:4]))
    if files:
        parts.append("files=" + ", ".join(str(value) for value in files[:4]))
    if digest.get("exit_code") is not None:
        parts.append(f"exit={digest.get('exit_code')}")
    if digest.get("excerpt"):
        parts.append("excerpt=" + str(digest["excerpt"]))
    return "[failure digest] " + " · ".join(parts)


RETRYABLE_ERRORS = frozenset(
    {
        "command_unavailable",
        "invalid_tool_arguments",
        "tool_not_found",
        "unsupported_capability",
        "hook_guard_unavailable",
    }
)

_ADVICE = {
    "budget_exceeded": (
        "budget_exhausted",
        "预算不足，Run 已停止",
        ["提高或重置当日预算后重新发起", "缩小任务范围或改用只读定位"],
    ),
    "delegation_budget_exceeded": ("budget_exhausted", "委派预算不足", ["提高委派预算后重新发起", "减少子任务数量"]),
    "command_timeout": (
        "timeout_unknown",
        "命令超时，外部效果需要核对",
        ["检查残留进程与实际文件/仓库状态", "确认后缩小检查范围重跑"],
    ),
    "capability_timeout": ("timeout_unknown", "工具调用超时，外部效果需要核对", ["核对实际结果后再重试"]),
    "action_outcome_unknown": (
        "unknown_effect",
        "动作效果未知，需要人工核查",
        ["在动作核查确认结果后再继续", "不要自动重放未知写操作"],
    ),
    "repeated_no_progress": (
        "no_progress",
        "连续多次失败且没有进展",
        ["查看失败诊断并更换策略", "拆分任务或转人工接手"],
    ),
    "model_not_configured": ("model_unavailable", "没有可用模型", ["配置模型与凭据后重新发起"]),
    "credential_unavailable": ("model_unavailable", "凭据不可用", ["核对凭据引用与授权"]),
    "context_budget_exceeded": ("context_overflow", "上下文超出窗口", ["依靠已持久摘要重试或拆分任务"]),
    "token_budget_exceeded": ("context_overflow", "上下文预算不足", ["压缩历史后重试或拆分任务"]),
    "step_budget_exceeded": ("step_budget", "步数预算耗尽", ["拆分为更小的任务后重新发起"]),
    "approval_expired": ("approval_expired", "审批已过期，动作未执行", ["重新发起并再次审批"]),
    "action_revoked": ("authorization_revoked", "动作授权已撤销", ["重新核对当前授权后发起新回合"]),
    "policy_changed": ("authorization_revoked", "执行期间授权代次变化", ["重新核对设置与授权后发起"]),
}

_CONTINUATION_ADVICE = {
    "approval_must_be_reviewed_again": ("approval_review", "中断前有待审批动作，需要重新核对后审批"),
    "uncertain_or_unsupported_step": ("unknown_effect", "中断点包含无法自动恢复的动作，需要核查"),
    "source_changed": ("source_changed", "来源消息或会话已变化，旧现场不能直接续跑"),
    "owner_policy_changed": ("authorization_revoked", "所有者策略已变化，旧执行授权失效"),
    "model_authority_changed": ("authorization_revoked", "模型授权已变化，旧执行授权失效"),
    "model_boundary_unconfirmed": ("unknown_effect", "模型调用边界未证实，需要核查"),
    "other_operation_requires_review": ("other_operation", "还有其它待处理操作，需要核查"),
    "tool_boundary_unconfirmed": ("unknown_effect", "工具边界未证实，不能自动重放"),
    "restart_limit": ("restart_limit", "自动续跑次数已达上限"),
    "process_interrupted": ("process_interrupted", "进程中断，运行已停止"),
}


def recovery_advice(
    error_code: str, continuation: Mapping[str, JSON] | None = None, delivery: Mapping[str, JSON] | None = None
) -> dict[str, JSON]:
    """Owner-visible reason and next actions for a failed or interrupted run."""
    code = error_code or ""
    reason = continuation.get("reason") if isinstance(continuation, Mapping) else ""
    if code in _ADVICE:
        reason_code, summary, actions = _ADVICE[code]
    elif reason and str(reason) in _CONTINUATION_ADVICE:
        reason_code, summary = _CONTINUATION_ADVICE[str(reason)]
        actions = ["核对动作回执与审批记录后再决定是否续跑"]
    elif continuation and continuation.get("decision") == "review":
        reason_code, summary, actions = (
            "review_required",
            "中断现场需要人工核对",
            ["核对动作回执、审批与文件版本后再决定"],
        )
    else:
        reason_code, summary, actions = "", "", []
    pending = [row.get("code") for row in (delivery or {}).get("pending") or [] if isinstance(row, dict)]
    return {
        "reason_code": reason_code,
        "summary": summary,
        "next_actions": cast(JSON, actions[:MAX_TOP_ACTIONS]),
        "review_required": reason_code
        in {
            "unknown_effect",
            "approval_review",
            "source_changed",
            "other_operation",
            "review_required",
        },
        "missing_evidence": cast(JSON, pending[:MAX_REFS]),
    }
