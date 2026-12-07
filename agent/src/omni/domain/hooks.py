"""Declarative hook subscriptions and task-extension bindings: pure validation and bounded projections.

This module owns the vocabulary and limits shared by the application service, the
persistence adapter and the HTTP entry: which events exist, which handler roles may
block dispatch, how a subscription pins an event and a handler revision for dedupe,
how a development task freezes one reviewed skill revision / plugin snapshot / MCP
tool authorization, and which bounded summaries and follow-up steps are produced.

It performs no I/O, stores no state and never invokes a handler. Subscriptions are
declarative: the application layer selects registered handlers, and the persistence
layer only stores revisions, invocation receipts and run-task links.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from collections.abc import Mapping
from typing import cast

from .contracts import JSON, BusinessError

Record = dict[str, JSON]

TOOL_BEFORE_DISPATCH = "tool.before_dispatch"
ACTION_SETTLED = "action.settled"
RUN_END = "run.end"
EVENTS = (TOOL_BEFORE_DISPATCH, ACTION_SETTLED, RUN_END)

OBSERVE = "observe"
GUARD = "guard"
ROLES = (OBSERVE, GUARD)

SKILL = "skill"
EXTENSION = "extension"
MCP = "mcp"
KINDS = (SKILL, EXTENSION, MCP)

# Invocation receipts are bounded per subscription and in the returned page.
MAX_INVOCATIONS_PER_HOOK = 200
MAX_INVOCATION_PAGE = 50
MAX_SUMMARY_BYTES = 4096
MAX_HANDLER_TIMEOUT_S = 5.0
DEFAULT_HANDLER_TIMEOUT_S = 2.0
MAX_SCOPE_TOOLS = 16
MAX_TASK_KEY = 100
MAX_HOOK_NAME = 64
MAX_HANDLER_ID = 64
MAX_LABEL = 160
MAX_DRY_RUN_ARGUMENTS = 65536
MAX_ACTION_ARGUMENTS = 262144

_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
_HANDLER = re.compile(r"^[a-z][a-z0-9_-]*(?:\.[a-z][a-z0-9_-]*){0,3}$")
_TOOL = re.compile(r"^[A-Za-z0-9_-]{1,100}$")
_TASK_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$")
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_INVOCATION_STATES = ("ok", "failed", "blocked", "guard_failed", "skipped")


def reject(code: str, message: str) -> BusinessError:
    return BusinessError(code, message, status=422)


def _uuid(value: object, field: str) -> str:
    if not isinstance(value, str) or _UUID.fullmatch(value) is None:
        raise reject("invalid_hook_request", f"{field} must be a canonical UUID")
    try:
        parsed = uuid.UUID(value)
    except ValueError as exc:  # pragma: no cover - regex already rejects malformed text
        raise reject("invalid_hook_request", f"{field} must be a canonical UUID") from exc
    if str(parsed) != value:
        raise reject("invalid_hook_request", f"{field} must be a canonical UUID")
    return value


def canonical(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def digest(value: object) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def text(value: object, limit: int) -> str:
    return value[:limit] if isinstance(value, str) else ""


def _strict_keys(value: object, allowed: set[str]) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise reject("invalid_hook_request", "A JSON object is required")
    checked = cast(Mapping[object, object], value)
    keys = {key for key in checked if isinstance(key, str)}
    if len(keys) != len(checked) or not set(keys) <= allowed:
        raise reject("invalid_hook_request", "The request contains unsupported fields")
    return cast(Mapping[str, object], value)


def _tool_list(value: object, field: str) -> list[str]:
    if not isinstance(value, list) or len(value) > MAX_SCOPE_TOOLS:
        raise reject("invalid_hook_request", f"{field} must be a bounded list of tool names")
    names: list[str] = []
    for item in cast(list[object], value):
        if not isinstance(item, str) or _TOOL.fullmatch(item) is None:
            raise reject("invalid_hook_request", f"{field} must contain public tool names")
        if item in names:
            raise reject("invalid_hook_request", f"{field} contains a duplicate tool name")
        names.append(item)
    return names


def parse_scope(value: object, event: str) -> Record:
    """Normalize declarative pre-dispatch conditions; non-dispatch events take no tool scope."""
    checked = _strict_keys(value, {"tools", "denied_tools", "writes_only", "max_arguments_bytes"})
    tools = _tool_list(checked.get("tools", []), "scope.tools")
    denied = _tool_list(checked.get("denied_tools", []), "scope.denied_tools")
    if set(tools) & set(denied):
        raise reject("invalid_hook_request", "scope.tools and scope.denied_tools must not overlap")
    writes_only = checked.get("writes_only", False)
    if type(writes_only) is not bool:
        raise reject("invalid_hook_request", "scope.writes_only must be a boolean")
    raw_limit = checked.get("max_arguments_bytes")
    if raw_limit is not None and (type(raw_limit) is not int or not 0 <= raw_limit <= MAX_ACTION_ARGUMENTS):
        raise reject("invalid_hook_request", "scope.max_arguments_bytes is out of range")
    if (tools or denied or writes_only or raw_limit is not None) and event != TOOL_BEFORE_DISPATCH:
        raise reject("invalid_hook_request", "Only pre-dispatch subscriptions may tighten tool conditions")
    scope: Record = {"tools": cast(JSON, tools), "denied_tools": cast(JSON, denied), "writes_only": writes_only}
    if raw_limit is not None:
        scope["max_arguments_bytes"] = cast(int, raw_limit)
    return scope


def parse_subscription(value: object) -> Record:
    checked = _strict_keys(value, {"name", "event", "task_key", "handler_id", "scope"})
    name = checked.get("name")
    if not isinstance(name, str) or _NAME.fullmatch(name) is None:
        raise reject("invalid_hook_request", "name must be 1-64 readable characters")
    event = checked.get("event")
    if event not in EVENTS:
        raise reject("invalid_hook_request", "event must be one of the declared hook events")
    task_key = checked.get("task_key", "")
    if not isinstance(task_key, str) or (task_key and _TASK_KEY.fullmatch(task_key) is None):
        raise reject("invalid_hook_request", "task_key must be empty or a bounded task identity")
    handler_id = checked.get("handler_id")
    if not isinstance(handler_id, str) or _HANDLER.fullmatch(handler_id) is None:
        raise reject("invalid_hook_request", "handler_id must name a registered handler")
    return {
        "name": name,
        "event": cast(str, event),
        "task_key": task_key,
        "handler_id": handler_id,
        "scope": parse_scope(checked.get("scope", {}), cast(str, event)),
    }


def parse_revision(value: object) -> int:
    if type(value) is not int or not 1 <= value <= 10**9:
        raise reject("invalid_hook_request", "revision must be the observed positive revision")
    return value


def parse_subscription_update(value: object) -> Record:
    checked = _strict_keys(value, {"revision", "name", "event", "task_key", "handler_id", "scope"})
    revision = parse_revision(checked.get("revision"))
    snapshot = parse_subscription({key: item for key, item in checked.items() if key != "revision"})
    return {"revision": revision, "snapshot": snapshot}


def parse_state(value: object) -> Record:
    checked = _strict_keys(value, {"revision", "enabled"})
    return {"revision": parse_revision(checked.get("revision")), "enabled": parse_enabled(checked.get("enabled"))}


def parse_rollback(value: object) -> Record:
    checked = _strict_keys(value, {"revision", "target_revision"})
    target = checked.get("target_revision")
    if type(target) is not int or not 1 <= target <= 10**9:
        raise reject("invalid_hook_request", "target_revision must be an observed revision")
    return {"revision": parse_revision(checked.get("revision")), "target_revision": target}


def parse_delete(value: object) -> int:
    checked = _strict_keys(value, {"revision"})
    return parse_revision(checked.get("revision"))


def parse_enabled(value: object) -> bool:
    if type(value) is not bool:
        raise reject("invalid_hook_request", "enabled must be a boolean")
    return value


def parse_binding(value: object) -> Record:
    checked = _strict_keys(value, {"kind", "skill_id", "revision_id", "extension_id", "config_id", "tool"})
    kind = checked.get("kind")
    if kind == SKILL:
        _strict_keys(checked, {"kind", "skill_id", "revision_id"})
        return {
            "kind": SKILL,
            "skill_id": _uuid(checked.get("skill_id"), "skill_id"),
            "revision_id": _uuid(checked.get("revision_id"), "revision_id"),
        }
    if kind == EXTENSION:
        _strict_keys(checked, {"kind", "extension_id", "tool"})
        tool = checked.get("tool")
        if not isinstance(tool, str) or _TOOL.fullmatch(tool) is None:
            raise reject("invalid_hook_request", "tool must be the public plugin tool name")
        return {
            "kind": EXTENSION,
            "extension_id": _uuid(checked.get("extension_id"), "extension_id"),
            "tool": tool,
        }
    if kind == MCP:
        _strict_keys(checked, {"kind", "config_id", "tool"})
        tool = checked.get("tool")
        if not isinstance(tool, str) or _TOOL.fullmatch(tool) is None:
            raise reject("invalid_hook_request", "tool must be the public MCP tool name")
        return {"kind": MCP, "config_id": _uuid(checked.get("config_id"), "config_id"), "tool": tool}
    raise reject("invalid_hook_request", "kind must be skill, extension or mcp")


def parse_run_binding(value: object) -> Record:
    checked = _strict_keys(value, {"task_key", "skill_revision_ids"})
    task_key = checked.get("task_key")
    if not isinstance(task_key, str) or _TASK_KEY.fullmatch(task_key) is None:
        raise reject("invalid_hook_request", "task_key must be a bounded task identity")
    raw = checked.get("skill_revision_ids", [])
    if not isinstance(raw, list) or len(raw) > 4:
        raise reject("invalid_hook_request", "skill_revision_ids must be a bounded list")
    revisions = [_uuid(item, "skill_revision_ids") for item in cast(list[object], raw)]
    return {"task_key": task_key, "skill_revision_ids": cast(JSON, revisions)}


def parse_dry_run(value: object) -> Record:
    checked = _strict_keys(value, {"tool", "writes", "arguments", "task_key"})
    tool = checked.get("tool", "")
    if not isinstance(tool, str) or (tool and _TOOL.fullmatch(tool) is None):
        raise reject("invalid_hook_request", "tool must be empty or a public tool name")
    writes = checked.get("writes", False)
    if type(writes) is not bool:
        raise reject("invalid_hook_request", "writes must be a boolean")
    arguments = checked.get("arguments", {})
    if not isinstance(arguments, Mapping):
        raise reject("invalid_hook_request", "arguments must be a JSON object")
    encoded = canonical(cast(dict[str, JSON], arguments))
    if len(encoded) > MAX_DRY_RUN_ARGUMENTS:
        raise reject("invalid_hook_request", "Dry-run arguments are bounded")
    task_key = checked.get("task_key", "")
    if not isinstance(task_key, str) or (task_key and _TASK_KEY.fullmatch(task_key) is None):
        raise reject("invalid_hook_request", "task_key must be empty or a bounded task identity")
    return {
        "tool": tool,
        "writes": writes,
        "arguments_sha256": hashlib.sha256(encoded).hexdigest(),
        "arguments_bytes": len(encoded),
        "task_key": task_key,
    }


def event_identity(event: str, *, run_id: str, tool: str = "", arguments_sha256: str = "", action_id: str = "") -> str:
    """Stable event id: replaying one event can never invoke the same handler revision twice."""
    if event == TOOL_BEFORE_DISPATCH:
        return digest({"event": event, "run_id": run_id, "tool": tool, "arguments_sha256": arguments_sha256})
    if event == ACTION_SETTLED:
        return digest({"event": event, "action_id": action_id})
    return digest({"event": event, "run_id": run_id})


def selects(snapshot: Mapping[str, object], *, event: str, task_key: str, tool: str = "", writes: bool = False) -> bool:
    """Declarative selection: event, task scope and optional tool list must all match."""
    if snapshot.get("event") != event:
        return False
    scope_task = snapshot.get("task_key") if isinstance(snapshot.get("task_key"), str) else ""
    if scope_task and scope_task != task_key:
        return False
    scope = snapshot.get("scope")
    checked = cast(Mapping[str, object], scope) if isinstance(scope, Mapping) else {}
    tools = checked.get("tools")
    if isinstance(tools, list) and cast(list[object], tools) and tool not in cast(list[object], tools):
        return False
    # ``denied_tools`` is a dispatch condition enforced by the guard handler, not a
    # selection filter: a guard must still run so it can block the call.
    writes_only = checked.get("writes_only")
    if event == TOOL_BEFORE_DISPATCH and writes_only is True and not writes:
        return False
    return True


def dispatch_summary(*, tool: str, writes: bool, task_key: str, arguments_sha256: str, arguments_bytes: int) -> Record:
    return {
        "event": TOOL_BEFORE_DISPATCH,
        "tool": tool[:100],
        "writes": writes,
        "task_key": task_key[:MAX_TASK_KEY],
        "arguments_sha256": arguments_sha256[:64],
        "arguments_bytes": max(0, min(arguments_bytes, MAX_ACTION_ARGUMENTS)),
    }


def receipt_summary(*, tool: str, state: str, effect: str, error_code: str, action_id: str) -> Record:
    return {
        "event": ACTION_SETTLED,
        "action_id": action_id[:36],
        "tool": tool[:100],
        "state": state[:20],
        "effect": effect[:20],
        "error_code": error_code[:64],
    }


def run_summary(*, run_state: str, error_code: str, task_key: str) -> Record:
    return {
        "event": RUN_END,
        "run_state": run_state[:20],
        "error_code": error_code[:64],
        "task_key": task_key[:MAX_TASK_KEY],
    }


def bounded_summary(value: object) -> Record:
    """Owner-visible summary: JSON object only, bounded in bytes and depth."""
    if not isinstance(value, Mapping):
        raise reject("invalid_hook_result", "A hook handler must return a JSON object summary")
    checked = cast(Mapping[object, object], value)
    if not all(isinstance(key, str) for key in checked):
        raise reject("invalid_hook_result", "Hook summary keys must be strings")
    bounded: dict[str, JSON] = {}
    for key, item in cast(Mapping[str, object], value).items():
        if isinstance(item, (str, int, float, bool)) or item is None:
            bounded[key] = item[:400] if isinstance(item, str) else item
        elif (
            isinstance(item, list)
            and len(item) <= 32
            and all(isinstance(entry, (str, int, float, bool)) or entry is None for entry in cast(list[object], item))
        ):
            bounded[key] = cast(
                JSON, [entry[:200] if isinstance(entry, str) else entry for entry in cast(list[object], item)]
            )
        else:
            raise reject("invalid_hook_result", "Hook summary values must be scalar or a bounded list")
    if len(canonical(bounded)) > MAX_SUMMARY_BYTES:
        raise reject("invalid_hook_result", "Hook summary exceeds the bounded size")
    return cast(Record, bounded)


def subscription_sha256(snapshot: Mapping[str, object]) -> str:
    """Revision digest of one subscription snapshot; used for run capture and history."""
    return digest(
        {
            "name": snapshot.get("name"),
            "event": snapshot.get("event"),
            "task_key": snapshot.get("task_key"),
            "handler_id": snapshot.get("handler_id"),
            "handler_revision": snapshot.get("handler_revision"),
            "role": snapshot.get("role"),
            "scope": snapshot.get("scope"),
        }
    )


def binding_digest(row: Mapping[str, object]) -> str:
    return digest(
        {
            "kind": row.get("kind"),
            "target_id": row.get("target_id"),
            "target_revision_id": row.get("target_revision_id"),
            "target_sha256": row.get("target_sha256"),
            "tool_name": row.get("tool_name"),
        }
    )


def binding_state(kind: str, state: str, reason: str, row: Mapping[str, object]) -> Record:
    return {
        "kind": kind,
        "state": state,
        "reason": reason[:400],
        "target_id": text(row.get("target_id"), 36),
        "target_revision_id": text(row.get("target_revision_id"), 36),
        "tool_name": text(row.get("tool_name"), 100),
        "label": text(row.get("label"), MAX_LABEL),
        "revision": int(cast(int, row.get("revision") or 0)),
        "next_steps": cast(JSON, [] if state == "valid" else next_steps(kind, state)),
    }


def next_steps(kind: str, state: str) -> list[str]:
    """Concrete actions an owner can take instead of retrying a revoked reference."""
    if kind == SKILL:
        if state == "replaced":
            return ["到技能系统审阅最新修订并启用。", "用已启用的修订更新工程任务的技能绑定，再发起新回合。"]
        if state == "revoked":
            return ["到技能系统重新审阅并启用该技能修订。", "确认启用后用当前修订更新工程任务的技能绑定。"]
        return ["到技能系统核对技能修订是否仍启用。", "用当前已启用修订更新工程任务的技能绑定。"]
    if kind == EXTENSION:
        if state == "replaced":
            return [
                "到「可信插件」面板重新扫描并登记新版本。",
                "核对新指纹与工具后重新勾选授权。",
                "用当前插件版本更新工程任务的扩展绑定。",
            ]
        if state == "revoked":
            return ["到「可信插件」面板重新审阅并授权当前版本。", "授权后用当前版本更新工程任务的扩展绑定。"]
        return ["到「可信插件」面板核对插件是否已启用、已授权。", "恢复授权后重新更新工程任务的扩展绑定。"]
    if state == "disconnected":
        return ["到 MCP 面板重新连接服务器并核对工具目录。", "重新授权所用工具后更新工程任务的 MCP 绑定。"]
    if state == "replaced":
        return ["到 MCP 面板重新核对该工具的参数指纹。", "重新授权后更新工程任务的 MCP 绑定。"]
    return ["到 MCP 面板核对服务器连接与工具授权。", "恢复连接与授权后更新工程任务的 MCP 绑定。"]


def binding_facts(row: Mapping[str, object]) -> Record:
    return {
        "kind": text(row.get("kind"), 12),
        "target_id": text(row.get("target_id"), 36),
        "target_revision_id": text(row.get("target_revision_id"), 36),
        "target_sha256": text(row.get("target_sha256"), 64),
        "tool_name": text(row.get("tool_name"), 100),
        "label": text(row.get("label"), MAX_LABEL),
    }


def binding_snapshot(
    kind: str,
    *,
    target_id: str,
    target_revision_id: str,
    target_sha256: str,
    tool_name: str,
    label: str,
) -> Record:
    if kind not in KINDS:
        raise reject("invalid_hook_request", "Unknown task extension kind")
    for value, field in (
        (target_id, "target_id"),
        (target_revision_id, "target_revision_id"),
    ):
        if not isinstance(value, str) or not value:
            raise reject("invalid_hook_request", f"{field} is required")
    if not isinstance(target_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", target_sha256):
        raise reject("invalid_hook_request", "target_sha256 must be a SHA-256 hex digest")
    if kind == MCP and tool_name and not _TOOL.fullmatch(tool_name):
        raise reject("invalid_hook_request", "tool_name must be a public tool name")
    if kind == SKILL and tool_name:
        raise reject("invalid_hook_request", "Skill bindings do not carry a tool name")
    return {
        "kind": kind,
        "target_id": target_id,
        "target_revision_id": target_revision_id,
        "target_sha256": target_sha256,
        "tool_name": tool_name,
        "label": text(label, MAX_LABEL),
    }


def invocation_state(state: str) -> bool:
    return state in _INVOCATION_STATES


def invocation_summary(value: object) -> Record:
    if not isinstance(value, Mapping):
        raise reject("invalid_hook_result", "Invocation summaries must be JSON objects")
    encoded = canonical(cast(dict[str, JSON], value))
    if len(encoded) > MAX_SUMMARY_BYTES:
        raise reject("invalid_hook_result", "Invocation summary exceeds the bounded size")
    return cast(Record, dict(cast(dict[str, JSON], value)))


__all__ = [
    "ACTION_SETTLED",
    "DEFAULT_HANDLER_TIMEOUT_S",
    "EVENTS",
    "EXTENSION",
    "GUARD",
    "KINDS",
    "MAX_ACTION_ARGUMENTS",
    "MAX_HANDLER_TIMEOUT_S",
    "MAX_INVOCATION_PAGE",
    "MAX_INVOCATIONS_PER_HOOK",
    "MAX_SCOPE_TOOLS",
    "MAX_SUMMARY_BYTES",
    "MAX_TASK_KEY",
    "MCP",
    "OBSERVE",
    "ROLES",
    "RUN_END",
    "SKILL",
    "TOOL_BEFORE_DISPATCH",
    "binding_digest",
    "binding_facts",
    "binding_snapshot",
    "binding_state",
    "bounded_summary",
    "canonical",
    "digest",
    "dispatch_summary",
    "event_identity",
    "invocation_state",
    "invocation_summary",
    "next_steps",
    "parse_binding",
    "parse_delete",
    "parse_dry_run",
    "parse_enabled",
    "parse_revision",
    "parse_rollback",
    "parse_run_binding",
    "parse_scope",
    "parse_state",
    "parse_subscription",
    "parse_subscription_update",
    "receipt_summary",
    "reject",
    "run_summary",
    "selects",
    "subscription_sha256",
    "text",
]
