"""Declarative hook and task-binding contracts: strict input, selection, dedupe and lifecycle bounds."""

import pytest

from omni.application.hooks import HookHandler, HookHandlerRegistry, builtin_handlers
from omni.domain.contracts import BusinessError
from omni.domain.hooks import (
    ACTION_SETTLED,
    EXTENSION,
    GUARD,
    MCP,
    OBSERVE,
    RUN_END,
    SKILL,
    TOOL_BEFORE_DISPATCH,
    binding_digest,
    binding_snapshot,
    dispatch_summary,
    event_identity,
    next_steps,
    parse_binding,
    parse_dry_run,
    parse_scope,
    parse_subscription,
    parse_subscription_update,
    selects,
    subscription_sha256,
)


def subscription(**changes):
    value = {
        "name": "pre-dispatch-observer",
        "event": TOOL_BEFORE_DISPATCH,
        "task_key": "",
        "handler_id": "observe.dispatch",
        "scope": {},
    }
    value.update(changes)
    return value


def test_subscription_requires_exact_declared_fields_and_bounded_names():
    parsed = parse_subscription(subscription())
    assert parsed["name"] == "pre-dispatch-observer" and parsed["event"] == TOOL_BEFORE_DISPATCH
    assert parsed["scope"] == {"tools": [], "denied_tools": [], "writes_only": False}
    for bad in (
        {**subscription(), "unknown": 1},
        subscription(name=""),
        subscription(name="UPPER NAME"),
        subscription(event="tool.after_dispatch"),
        subscription(event=None),
        subscription(task_key="../escape"),
        subscription(handler_id="observe.dispatch; rm"),
        subscription(scope=[]),
    ):
        with pytest.raises(BusinessError):
            parse_subscription(bad)


def test_scope_conditions_only_apply_before_dispatch_and_stay_bounded():
    scope = parse_scope({"tools": ["files_read"], "denied_tools": ["shell_execute"]}, TOOL_BEFORE_DISPATCH)
    assert scope["tools"] == ["files_read"] and scope["denied_tools"] == ["shell_execute"]
    scope = parse_scope({"writes_only": True, "max_arguments_bytes": 512}, TOOL_BEFORE_DISPATCH)
    assert scope["writes_only"] is True and scope["max_arguments_bytes"] == 512
    for bad in (
        ({"tools": ["a"]}, ACTION_SETTLED),
        ({"tools": ["a", "a"]}, TOOL_BEFORE_DISPATCH),
        ({"tools": ["a"], "denied_tools": ["a"]}, TOOL_BEFORE_DISPATCH),
        ({"writes_only": 1}, TOOL_BEFORE_DISPATCH),
        ({"max_arguments_bytes": -1}, TOOL_BEFORE_DISPATCH),
        ({"max_arguments_bytes": True}, TOOL_BEFORE_DISPATCH),
        ({"tools": ["../x"]}, TOOL_BEFORE_DISPATCH),
    ):
        with pytest.raises(BusinessError):
            parse_scope(*bad)


def test_selection_is_event_task_and_tool_scoped():
    snapshot = {
        "name": "scope",
        "event": TOOL_BEFORE_DISPATCH,
        "task_key": "dev-06",
        "handler_id": "observe.dispatch",
        "handler_revision": 1,
        "role": OBSERVE,
        "scope": {"tools": ["files_read"], "denied_tools": [], "writes_only": False},
    }
    assert selects(snapshot, event=TOOL_BEFORE_DISPATCH, task_key="dev-06", tool="files_read")
    assert not selects(snapshot, event=TOOL_BEFORE_DISPATCH, task_key="other", tool="files_read")
    assert not selects(snapshot, event=TOOL_BEFORE_DISPATCH, task_key="dev-06", tool="files_write")
    assert not selects(snapshot, event=ACTION_SETTLED, task_key="dev-06", tool="files_read")
    assert not selects(snapshot, event=RUN_END, task_key="dev-06")
    scoped = {**snapshot, "task_key": ""}
    assert selects(scoped, event=TOOL_BEFORE_DISPATCH, task_key="any-task", tool="files_read")
    assert selects(scoped, event=TOOL_BEFORE_DISPATCH, task_key="", tool="files_read")


def test_subscription_revision_digest_is_stable_and_change_sensitive():
    parsed = parse_subscription(subscription(scope={"tools": ["files_read"]}))
    snapshot = {**parsed, "handler_revision": 1, "role": OBSERVE}
    first = subscription_sha256(snapshot)
    assert len(first) == 64 and first == subscription_sha256(dict(snapshot))
    assert (
        subscription_sha256({**snapshot, "scope": {"tools": ["files_write"], "denied_tools": [], "writes_only": False}})
        != first
    )
    update = parse_subscription_update({**subscription(), "revision": 3})
    assert update["revision"] == 3 and update["snapshot"]["name"] == "pre-dispatch-observer"
    with pytest.raises(BusinessError):
        parse_subscription_update({**subscription(), "revision": 0})


def test_bindings_freeze_one_observed_revision_per_kind():
    skill = parse_binding(
        {
            "kind": SKILL,
            "skill_id": "0" * 8 + "-0000-0000-0000-" + "0" * 12,
            "revision_id": "1" * 8 + "-0000-0000-0000-" + "1" * 12,
        }
    )
    assert skill["kind"] == SKILL and skill["skill_id"].startswith("00000000")
    extension = parse_binding(
        {"kind": EXTENSION, "extension_id": "2" * 8 + "-0000-0000-0000-" + "2" * 12, "tool": "ext__fixture__echo"}
    )
    assert extension["tool"] == "ext__fixture__echo"
    mcp = parse_binding(
        {"kind": MCP, "config_id": "3" * 8 + "-0000-0000-0000-" + "3" * 12, "tool": "mcp__notes__search"}
    )
    assert mcp["kind"] == MCP
    for bad in (
        {"kind": SKILL},
        {"kind": EXTENSION, "extension_id": "bad", "tool": "ext__fixture__echo"},
        {"kind": MCP, "config_id": "3" * 8 + "-0000-0000-0000-" + "3" * 12, "tool": "../tool"},
        {"kind": "agent", "skill_id": "x"},
        {"kind": SKILL, "skill_id": "x", "revision_id": "y", "extra": True},
    ):
        with pytest.raises(BusinessError):
            parse_binding(bad)
    snapshot = binding_snapshot(
        EXTENSION,
        target_id="2" * 8 + "-0000-0000-0000-" + "2" * 12,
        target_revision_id="4" * 8 + "-0000-0000-0000-" + "4" * 12,
        target_sha256="a" * 64,
        tool_name="ext__fixture__echo",
        label="fixture",
    )
    assert binding_digest(snapshot) == binding_digest(dict(snapshot))
    assert binding_digest({**snapshot, "target_sha256": "b" * 64}) != binding_digest(snapshot)
    with pytest.raises(BusinessError):
        binding_snapshot(
            EXTENSION,
            target_id="2" * 8 + "-0000-0000-0000-" + "2" * 12,
            target_revision_id="4" * 8 + "-0000-0000-0000-" + "4" * 12,
            target_sha256="A" * 64,
            tool_name="ext__fixture__echo",
            label="fixture",
        )


def test_event_identity_deduplicates_replay_but_not_distinct_actions():
    dispatch = event_identity(TOOL_BEFORE_DISPATCH, run_id="run", tool="t", arguments_sha256="a" * 64)
    assert dispatch == event_identity(TOOL_BEFORE_DISPATCH, run_id="run", tool="t", arguments_sha256="a" * 64)
    assert dispatch != event_identity(TOOL_BEFORE_DISPATCH, run_id="run", tool="t2", arguments_sha256="a" * 64)
    assert dispatch != event_identity(TOOL_BEFORE_DISPATCH, run_id="run2", tool="t", arguments_sha256="a" * 64)
    settled = event_identity(ACTION_SETTLED, run_id="run", action_id="action")
    assert settled == event_identity(ACTION_SETTLED, run_id="run", action_id="action")
    assert settled != event_identity(ACTION_SETTLED, run_id="run", action_id="action2")
    assert event_identity(RUN_END, run_id="run") != event_identity(RUN_END, run_id="run2")


def test_summaries_and_follow_up_steps_are_read_only_projections():
    summary = dispatch_summary(
        tool="files_read", writes=False, task_key="dev-06", arguments_sha256="a" * 64, arguments_bytes=12
    )
    assert summary["task_key"] == "dev-06" and summary["arguments_bytes"] == 12
    assert all(step for step in next_steps(SKILL, "replaced"))
    assert any("插件" in step for step in next_steps(EXTENSION, "revoked"))
    assert any("MCP" in step for step in next_steps(MCP, "disconnected"))
    dry = parse_dry_run({"tool": "files_read", "writes": False, "arguments": {"path": "a.txt"}, "task_key": "t"})
    assert dry["tool"] == "files_read" and len(dry["arguments_sha256"]) == 64
    with pytest.raises(BusinessError):
        parse_dry_run({"tool": "../bad"})


def test_handler_registry_rejects_unknown_roles_and_guards_outside_dispatch():
    registry = HookHandlerRegistry(builtin_handlers())
    ids = {row["id"] for row in registry.public()}
    assert {"observe.dispatch", "observe.receipt", "observe.run", "guard.conditions"} <= ids
    assert registry.get("guard.conditions").role == GUARD

    async def check(event, context):
        return {}

    with pytest.raises(ValueError):
        HookHandlerRegistry((HookHandler("a.b", 1, (ACTION_SETTLED,), GUARD, "", check),))
    with pytest.raises(ValueError):
        HookHandlerRegistry(
            (
                HookHandler("a.b", 1, (TOOL_BEFORE_DISPATCH,), OBSERVE, "", check),
                HookHandler("a.b", 1, (RUN_END,), OBSERVE, "", check),
            )
        )
    with pytest.raises(ValueError):
        HookHandlerRegistry((HookHandler("a.b", 0, (RUN_END,), OBSERVE, "", check),))
