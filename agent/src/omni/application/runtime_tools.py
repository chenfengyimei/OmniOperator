"""Read-only pre-send tool preview (W22–W25).

The preview projects what the next turn could offer under the current Agent,
session scope, routing tier and live authorizations. It never creates a session
or Run, never calls a model/provider, and never performs a write. The actual turn
still re-checks grants, tiers, budgets, approvals and execution.

W23 adds a bounded, public draft projection for plugin/MCP tools and an exact
lookup used by the confirmation step. W24 adds a list version so callers can
detect authorization/tool-set changes between pages. W25's snapshot check lives in
the extension service and is attached by the HTTP adapter.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import cast

from ..domain.contracts import JSON, ToolSpec
from ..domain.routing import MODES, REQUEST_MODE, select_tools
from .ports import Record

MAX_QUERY = 200
MAX_DESCRIPTION = 280
MAX_PARAMETERS = 12
MAX_PARAM_DESCRIPTION = 160
MAX_CHOICES = 8
MAX_CONSTRAINT = 10**9
MODE_LABELS = {"chat": "聊天", "retrieval": "检索", "agent": "完整", "auto": "自动"}
SOURCE_ORDER = {"builtin": 0, "control": 1, "extension": 2, "mcp": 3}
SOURCE_LABELS = {"builtin": "内置", "control": "回合控制", "extension": "插件", "mcp": "MCP"}
# 已有公开业务字段、能复用既有会话预填表单的工具；动态草稿只用于插件与 MCP。
PREFILLABLE = frozenset(
    {
        "files_read",
        "files_write",
        "files_search",
        "browser_navigate",
        "browser_click",
        "browser_fill",
        "browser_read",
        "browser_dialog",
        "visual_subagent",
    }
)
_NAME = re.compile(r"^[A-Za-z0-9_-]{1,100}$")
_PARAM = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")
_TYPES = frozenset({"string", "number", "integer", "boolean", "array", "object"})
_DRAFT_TYPES = frozenset({"string", "number", "integer", "boolean"})
_IGNORED_FIELD_KEYS = frozenset({"title", "description", "default", "examples"})
_UNSUPPORTED_FIELD_KEYS = frozenset(
    {
        "pattern",
        "format",
        "const",
        "multipleOf",
        "exclusiveMinimum",
        "exclusiveMaximum",
        "items",
        "oneOf",
        "anyOf",
        "allOf",
        "$ref",
        "properties",
        "required",
        "additionalProperties",
    }
)


@dataclass(frozen=True)
class Candidate:
    """One tool that could be offered to the next turn."""

    spec: ToolSpec
    source: str
    source_label: str
    condition: str
    identity: str = ""


def _text(value: object, limit: int) -> str:
    return value[:limit] if isinstance(value, str) else ""


def _digest(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    ).hexdigest()


def _parameters(schema: Mapping[str, object]) -> list[dict[str, JSON]]:
    """Bounded display projection; complex fields stay as a short type hint."""
    properties = schema.get("properties")
    if not isinstance(properties, Mapping):
        return []
    required_raw = schema.get("required")
    required = {item for item in required_raw if isinstance(item, str)} if isinstance(required_raw, list) else set()
    result: list[dict[str, JSON]] = []
    for name, field in cast(Mapping[object, object], properties).items():
        if not isinstance(name, str) or _PARAM.fullmatch(name) is None or not isinstance(field, Mapping):
            continue
        checked = cast(Mapping[object, object], field)
        kind = checked.get("type")
        if isinstance(kind, list):
            kind = next((item for item in kind if isinstance(item, str)), "json")
        entry: dict[str, JSON] = {
            "name": name,
            "type": kind if isinstance(kind, str) and kind in _TYPES else "json",
            "required": name in required,
        }
        description = _text(checked.get("description"), MAX_PARAM_DESCRIPTION)
        if description:
            entry["description"] = description
        choices = checked.get("enum")
        if isinstance(choices, list) and 0 < len(choices) <= MAX_CHOICES:
            bounded = [item for item in choices if isinstance(item, (str, int, float, bool))]
            if len(bounded) == len(choices):
                entry["choices"] = cast(JSON, bounded)
        result.append(entry)
        if len(result) >= MAX_PARAMETERS:
            break
    return result


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def _editable_field(name: str, field: Mapping[object, object], required: bool) -> dict[str, JSON] | str:
    """Return one supported form field, or a short reason when it cannot be expressed safely."""
    raw_type = field.get("type")
    kinds = (
        [raw_type]
        if isinstance(raw_type, str)
        else [item for item in raw_type if isinstance(item, str)]
        if isinstance(raw_type, list)
        else []
    )
    kinds = [item for item in kinds if item != "null"]
    if len(kinds) != 1 or kinds[0] not in _DRAFT_TYPES:
        return "部分参数不是可表单化的单一基础类型"
    kind = kinds[0]
    unknown = set(field) - {"type", "enum", "minimum", "maximum", "minLength", "maxLength"} - _IGNORED_FIELD_KEYS
    if unknown & _UNSUPPORTED_FIELD_KEYS:
        return "部分参数带有无法用公开表单准确表达的约束"
    entry: dict[str, JSON] = {"name": name, "type": kind, "required": required}
    description = _text(field.get("description"), MAX_PARAM_DESCRIPTION)
    if description:
        entry["description"] = description
    choices = field.get("enum")
    if choices is not None:
        if not isinstance(choices, list) or not 1 <= len(choices) <= MAX_CHOICES:
            return "部分参数的枚举选项无法有界展示"
        values: list[JSON] = []
        for choice in choices:
            if kind == "string" and isinstance(choice, str):
                values.append(choice)
            elif kind in {"integer", "number"} and _number(choice) is not None:
                values.append(cast(JSON, choice))
            elif kind == "boolean" and isinstance(choice, bool):
                values.append(choice)
            else:
                return "部分参数的枚举选项类型不一致"
        entry["control"] = "select"
        entry["choices"] = cast(JSON, values)
        return entry
    if kind == "string":
        low = field.get("minLength", 0)
        high = field.get("maxLength")
        if type(low) is not int or not 0 <= low <= MAX_CONSTRAINT:
            return "部分参数的长度下限无效"
        if high is not None and (type(high) is not int or not 0 <= high <= MAX_CONSTRAINT):
            return "部分参数的长度上限无效"
        if high is not None and high < low:
            return "部分参数的长度范围无效"
        entry["control"] = "text"
        entry["minLength"] = low
        if high is not None:
            entry["maxLength"] = high
    elif kind in {"integer", "number"}:
        entry["control"] = "integer" if kind == "integer" else "number"
        for key in ("minimum", "maximum"):
            value = field.get(key)
            if value is None:
                continue
            number = _number(value)
            if number is None or abs(number) > MAX_CONSTRAINT:
                return "部分参数的数值范围无效"
            entry[key] = cast(JSON, value)
        low, high = _number(entry.get("minimum")), _number(entry.get("maximum"))
        if low is not None and high is not None and low > high:
            return "部分参数的数值范围无效"
    else:
        entry["control"] = "checkbox"
    return entry


def _editable_fields(schema: Mapping[str, object]) -> tuple[bool, str, list[dict[str, JSON]]]:
    properties = schema.get("properties")
    if not isinstance(properties, Mapping):
        return False, "该工具没有公开可填参数。", []
    if not properties:
        return False, "该工具没有公开可填参数。", []
    if len(properties) > MAX_PARAMETERS:
        return False, "参数过多，无法用公开表单可靠填写。", []
    required_raw = schema.get("required")
    if required_raw is not None and not isinstance(required_raw, list):
        return False, "必填参数定义无法读取。", []
    required = {item for item in required_raw if isinstance(item, str)} if isinstance(required_raw, list) else set()
    names = {name for name in cast(Mapping[object, object], properties) if isinstance(name, str)}
    if required - names:
        return False, "必填参数定义与字段不一致。", []
    fields: list[dict[str, JSON]] = []
    for name, field in cast(Mapping[object, object], properties).items():
        if not isinstance(name, str) or _PARAM.fullmatch(name) is None or not isinstance(field, Mapping):
            return False, "部分参数字段名或定义无法安全展示。", []
        result = _editable_field(name, cast(Mapping[object, object], field), name in required)
        if isinstance(result, str):
            return False, result + "。", []
        fields.append(result)
    return True, "", fields


def _definition(candidate: Candidate) -> str:
    return _digest(
        {
            "source": candidate.source,
            "name": candidate.spec.name,
            "identity": candidate.identity or candidate.spec.name,
            "parameters": candidate.spec.parameters,
            "writes": candidate.spec.writes,
        }
    )


def _draft(candidate: Candidate) -> dict[str, JSON]:
    if candidate.source not in {"extension", "mcp"}:
        return {
            "available": False,
            "reason": "内置工具使用专用业务表单或回合控制入口。"
            if candidate.source != "control"
            else "回合控制由 Run 提供，不是可填写的工具。",
            "fields": [],
        }
    schema = candidate.spec.parameters if isinstance(candidate.spec.parameters, Mapping) else {}
    available, reason, fields = _editable_fields(schema)
    return {"available": available, "reason": "" if available else reason, "fields": cast(JSON, fields)}


def _item(candidate: Candidate, modes: list[str]) -> dict[str, JSON]:
    spec = candidate.spec
    return {
        "name": spec.name,
        "description": spec.description[:MAX_DESCRIPTION],
        "source": candidate.source,
        "source_label": candidate.source_label or SOURCE_LABELS.get(candidate.source, candidate.source),
        "writes": spec.writes,
        "modes": cast(JSON, modes),
        "parameters": cast(JSON, _parameters(spec.parameters)),
        "prefill": spec.name in PREFILLABLE,
        "condition": candidate.condition[:MAX_DESCRIPTION],
        "definition": _definition(candidate),
        "draft": _draft(candidate),
    }


def _request_mode(modes: list[str], condition: str) -> dict[str, JSON]:
    candidate = Candidate(REQUEST_MODE, "control", SOURCE_LABELS["control"], condition)
    return {
        "name": REQUEST_MODE.name,
        "description": REQUEST_MODE.description,
        "source": "control",
        "source_label": SOURCE_LABELS["control"],
        "writes": False,
        "modes": cast(JSON, modes),
        "parameters": cast(JSON, _parameters(REQUEST_MODE.parameters)),
        "prefill": False,
        "condition": condition,
        "definition": _definition(candidate),
        "draft": _draft(candidate),
    }


def _list_version(scope: Mapping[str, JSON], query: str, items: Sequence[Mapping[str, JSON]]) -> str:
    return _digest(
        {
            "agent": scope.get("agent_id"),
            "session": scope.get("session_id"),
            "session_kind": scope.get("session_kind"),
            "channel": scope.get("channel"),
            "requested": scope.get("mode_requested"),
            "default": scope.get("default_mode"),
            "effective": scope.get("mode_effective"),
            "query": query,
            "items": [
                {
                    "name": item.get("name"),
                    "source": item.get("source"),
                    "definition": item.get("definition"),
                    "writes": item.get("writes"),
                    "draft": (item.get("draft") or {}).get("available"),
                }
                for item in items
            ],
        }
    )


def preview(
    candidates: Sequence[Candidate],
    *,
    scope: Mapping[str, JSON],
    extra_notes: Sequence[str],
    requested_mode: str,
    default_mode: str,
    allow_escalation: bool,
    readonly: bool,
    query: str,
    cursor: int,
    limit: int,
    lookup: str = "",
) -> Record:
    """Project the pre-send tool list for one already-validated scope."""
    specs = tuple(candidate.spec for candidate in candidates)
    by_mode = {mode: {spec.name for spec in select_tools(mode, specs, escalate=False)} for mode in MODES}
    if requested_mode == "auto" or (requested_mode == "default" and default_mode == "auto"):
        effective: str | None = None
    elif requested_mode == "default":
        effective = default_mode if default_mode in MODES else None
    else:
        effective = requested_mode if requested_mode in MODES else None
    escalation = bool(
        effective is not None
        and effective != "agent"
        and allow_escalation
        and len(by_mode[effective]) < len(specs)
        and not readonly
    )
    visible = {spec.name for spec in specs}
    allowed = set(by_mode[effective]) if effective is not None else set().union(*by_mode.values())

    items: list[dict[str, JSON]] = []
    for candidate in candidates:
        name = candidate.spec.name
        if name not in visible or name not in allowed:
            continue
        modes = [mode for mode in MODES if name in by_mode[mode]]
        items.append(_item(candidate, modes))
    if escalation:
        items.append(
            _request_mode(
                [effective] if effective is not None else [],
                "当前档位隐藏了可写或更高档工具；发送后 Run 若仍受限，可请求一次提升。",
            )
        )

    needle = query.strip().casefold()
    if needle:
        items = [
            item
            for item in items
            if needle in str(item["name"]).casefold()
            or needle in str(item["description"]).casefold()
            or needle in str(item["source_label"]).casefold()
        ]
    if lookup:
        items = [item for item in items if item["name"] == lookup]
    items.sort(key=lambda item: (SOURCE_ORDER.get(str(item["source"]), 9), str(item["name"])))

    list_version = _list_version(scope, needle, items)
    total = len(items)
    start = min(max(cursor, 0), total)
    page = items[start : start + limit]
    next_cursor = start + limit if start + limit < total else None

    labels = MODE_LABELS
    if readonly:
        notes = ["该会话只读（QQ 通道），不能在这里生成草稿；可用工具仅供了解。"]
    elif effective is None:
        notes = [
            "档位为自动／跟随设置：发送后按内容选择实际档位，这里是三个档位都可能出现的工具并集。",
            "实际档位、工具窗口和 discover_tools 展开由发送后的 Run 决定。",
        ]
    else:
        notes = [
            f"当前按「{labels.get(effective, effective)}」档位预览；发送后 Run 会重新校验授权与档位。",
            "工具窗口和 discover_tools 展开由发送后的 Run 决定。",
        ]
    if escalation:
        notes.append("受限档位可在 Run 中请求一次提升（request_mode）；是否提供由发送时决定。")
    notes.extend(extra_notes)
    return {
        "scope": cast(JSON, {**scope, "mode_effective": effective, "available": not readonly}),
        "notes": cast(JSON, notes),
        "items": cast(JSON, page),
        "next_cursor": next_cursor,
        "total": total,
        "list_version": list_version,
    }
