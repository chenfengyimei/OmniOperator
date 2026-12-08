"""Owner browser commands on the managed body; schemas stay the single source for both dispatch paths."""

from __future__ import annotations

from typing import cast

from .contracts import JSON, ActionResult, BusinessError, Outcome, ToolSpec
from .terminals import identity as uuid_value


def invalid() -> BusinessError:
    return BusinessError("browser_invalid", "Use an exact, bounded owner browser command", status=422)


# The one normalized body resource key for the managed browser surface; the
# registration row, capabilities view and the dispatch epoch gate share it.
BROWSER_BODY_SCOPE = "browser/managed"
WRITES = ("browser_navigate", "browser_click", "browser_fill", "browser_dialog")

# The wire schemas of the managed browser writes. The worker registry
# (composition capabilities) and the owner-command arguments share this source
# so a body command can never carry arguments the worker itself would reject.
TOOL_PARAMETERS: dict[str, dict[str, object]] = {
    "browser_navigate": {
        "type": "object",
        "properties": {"url": {"type": "string"}},
        "required": ["url"],
        "additionalProperties": False,
    },
    "browser_click": {
        "type": "object",
        "properties": {"selector": {"type": "string"}, "expected_url": {"type": "string"}},
        "required": ["selector", "expected_url"],
        "additionalProperties": False,
    },
    "browser_fill": {
        "type": "object",
        "properties": {
            "selector": {"type": "string"},
            "text": {"type": "string"},
            "expected_url": {"type": "string"},
        },
        "required": ["selector", "text", "expected_url"],
        "additionalProperties": False,
    },
    "browser_dialog": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["accept", "dismiss"]},
            "prompt_text": {"type": "string", "maxLength": 2000},
            "dialog_id": {"type": "string"},
            "expected_url": {"type": "string"},
        },
        "required": ["action", "expected_url"],
        "additionalProperties": False,
    },
}

PAGE_TEXT_CHARS = 4_000
READ_PROPERTIES: dict[str, JSON] = {
    "offset": {"type": "integer", "minimum": 0},
    "limit": {"type": "integer", "minimum": 1, "maximum": PAGE_TEXT_CHARS},
    "expected_url": {"type": "string"},
}


def model_page_text(tool: str, result: ActionResult) -> str:
    """Keep the navigation receipt intact and make the model's preview actionable."""
    if result.status == Outcome.OK:
        if tool == "browser_navigate" and len(result.text) > PAGE_TEXT_CHARS:
            return (
                f"[Showing the first {PAGE_TEXT_CHARS} characters. "
                f"Continue with browser_read offset={PAGE_TEXT_CHARS} if needed.]\n" + result.text[:PAGE_TEXT_CHARS]
            )
        if tool == "browser_read" and type(offset := result.data.get("next_offset")) is int:
            return (
                f"[More page text is available. Continue with browser_read offset={offset} if needed.]\n{result.text}"
            )
    return result.text


MAX_ARGUMENTS_BYTES = 4096


def tool_arguments(tool: str, value: object) -> dict[str, object]:
    """Validate one browser write's arguments against its single-source schema."""
    if tool not in TOOL_PARAMETERS or not isinstance(value, dict):
        raise invalid()
    schema = TOOL_PARAMETERS[tool]
    properties = cast(dict[str, object], schema["properties"])
    required = cast(list[object], schema.get("required", []))
    fields = cast(dict[str, object], value)
    if not set(fields) <= set(properties) or not set(required) <= set(fields):
        raise invalid()
    for name, item in fields.items():
        bound = properties.get(name)
        enum = (
            cast(list[object] | None, cast(dict[str, object], bound).get("enum")) if isinstance(bound, dict) else None
        )
        if enum is None and not isinstance(item, str):
            raise invalid()
        if enum is not None and item not in enum:
            raise invalid()
        if isinstance(item, str):
            if len(item) > 2000 or any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in item):
                raise invalid()
            try:
                item.encode("utf-8")
            except UnicodeError:
                raise invalid() from None
    return fields


def browser_command(value: object) -> dict[str, object]:
    """One owner browser command: exact consent, session, request identity and a write tool."""
    if not isinstance(value, dict):
        raise invalid()
    checked = cast(dict[str, object], value)
    if set(checked) != {"consent", "session_id", "request_id", "tool", "arguments"} or checked["consent"] is not True:
        raise invalid()
    tool = checked["tool"]
    if not isinstance(tool, str) or tool not in WRITES:
        raise invalid()
    return {
        "consent": True,
        "session_id": uuid_value(checked["session_id"]),
        "request_id": uuid_value(checked["request_id"]),
        "tool": tool,
        "arguments": tool_arguments(tool, checked["arguments"]),
    }


BROWSER_SPEC = ToolSpec(
    "browser_command",
    "Owner-selected managed browser action; independent approval required",
    {
        "type": "object",
        "properties": {
            "binding_id": {"type": "string"},
            "tool": {"enum": list(WRITES)},
            "arguments": {"type": "object"},
            "body_epoch": {"type": "integer", "minimum": 1},
        },
        "required": ["binding_id", "tool", "arguments"],
        "additionalProperties": False,
    },
    writes=True,
    timeout_s=20,
    resource="browser",
)
