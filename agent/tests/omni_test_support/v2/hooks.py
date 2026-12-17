"""Reusable hook fixtures: trusted handlers, deterministic models and fixture capabilities."""

import asyncio

from omni.application.capabilities import Capability, CapabilityPlugin
from omni.application.hooks import HookHandler
from omni.composition.instance import open_instance
from omni.domain.contracts import JSON, ActionResult, ModelReply, Outcome, ToolSpec
from omni.domain.hooks import ACTION_SETTLED, GUARD, OBSERVE, RUN_END, TOOL_BEFORE_DISPATCH
from omni_test_support.v2.v2_configuration_helpers import model_instance

HOOK_READ = ToolSpec(
    "hook_probe",
    "Return a bounded probe result; read-only fixture capability",
    {
        "type": "object",
        "properties": {"value": {"type": "string", "maxLength": 200}},
        "required": ["value"],
        "additionalProperties": False,
    },
    writes=False,
    timeout_s=10,
)
HOOK_WRITE = ToolSpec(
    "hook_apply",
    "Apply a bounded value; write fixture capability that still requires owner approval",
    {
        "type": "object",
        "properties": {"value": {"type": "string", "maxLength": 200}},
        "required": ["value"],
        "additionalProperties": False,
    },
    writes=True,
    timeout_s=10,
)


class ProbeAdapter:
    def __init__(self) -> None:
        self.calls = []

    async def invoke(self, name, arguments, *, operation_id, context) -> ActionResult:
        self.calls.append((name, dict(arguments)))
        return ActionResult(Outcome.OK, f"{name}:{arguments.get('value')}", data={"value": arguments.get("value")})

    async def close(self, timeout_s: float) -> bool:
        return True


def fixture_capabilities():
    read = ProbeAdapter()
    write = ProbeAdapter()
    plugin = CapabilityPlugin("hooks-fixture", (Capability(HOOK_READ, read), Capability(HOOK_WRITE, write)))
    return plugin, read, write


class ToolModel:
    """Deterministic scripted model: issue the given calls once, then finish."""

    def __init__(self, calls=()):
        self.calls = tuple(calls)
        self.catalogs = []

    async def complete(self, messages, tools, settings):
        self.catalogs.append(tuple(spec.name for spec in tools))
        if self.calls and not any(message["role"] == "tool" for message in messages):
            return ModelReply("", self.calls, cost_micro=2)
        return ModelReply("done", cost_micro=2)


class ScriptModel:
    """One scripted call group per model step, keyed by settled tool messages."""

    def __init__(self, script):
        self.script = tuple(tuple(step) for step in script)
        self.catalogs = []

    async def complete(self, messages, tools, settings):
        self.catalogs.append(tuple(spec.name for spec in tools))
        settled = sum(1 for message in messages if message["role"] == "tool")
        if settled < len(self.script):
            return ModelReply("", self.script[settled], cost_micro=2)
        return ModelReply("done", cost_micro=2)


async def run_events(instance, agent, run_id):
    from sqlalchemy import select

    from omni.adapters.persistence import schema as s

    rows = await instance.database.read(
        lambda u: (
            u.connection.execute(
                select(s.run_events)
                .where(s.run_events.c.agent_id == agent, s.run_events.c.run_id == run_id)
                .order_by(s.run_events.c.seq)
            )
            .mappings()
            .all()
        )
    )
    return [dict(row) for row in rows]


def failing_receipt_handler() -> HookHandler:
    async def check(event, context) -> dict[str, JSON] | None:
        raise RuntimeError("fixture observational failure")

    return HookHandler(
        "observe.failing", 1, (ACTION_SETTLED,), OBSERVE, "Fixture observing handler that always fails", check
    )


def failing_guard_handler() -> HookHandler:
    async def check(event, context) -> dict[str, JSON] | None:
        raise RuntimeError("fixture guard failure")

    return HookHandler("guard.failing", 1, (TOOL_BEFORE_DISPATCH,), GUARD, "Fixture guard that cannot decide", check)


def slow_receipt_handler() -> HookHandler:
    async def check(event, context) -> dict[str, JSON] | None:
        await asyncio.sleep(0.5)
        return {"summary": {"late": True}}

    return HookHandler(
        "observe.slow",
        1,
        (ACTION_SETTLED,),
        OBSERVE,
        "Fixture observer that exceeds the bounded handler time",
        check,
        timeout_s=0.1,
    )


def side_effect_receipt_handler(tool: str = "hook_apply", value: str = "hooked") -> HookHandler:
    async def check(event, context) -> dict[str, JSON] | None:
        result = await context.request_action(tool, {"value": value})
        return {
            "summary": {
                "effect_tool": tool,
                "status": result.status.value,
                "error_code": result.error_code,
                "effect": result.effect.value,
            }
        }

    return HookHandler(
        "observe.apply", 1, (ACTION_SETTLED,), OBSERVE, "Fixture observer that requests one approved write", check
    )


async def open_hooks_instance(tmp_path, model=None, handlers=()):
    plugin, read, write = fixture_capabilities()
    instance = await open_instance(
        tmp_path / "home",
        model=model or ToolModel(),
        capabilities=(),
        capability_plugins=(plugin,),
        hook_handlers=tuple(handlers),
    )
    agent = (await instance.application.query("agents", ""))[0]["id"]
    await model_instance(instance, agent)
    return instance, agent, read, write


def subscription(name, event, handler_id, *, task_key="", scope=None, enabled=True):
    return {
        "name": name,
        "event": event,
        "task_key": task_key,
        "handler_id": handler_id,
        "scope": scope or {},
    }


async def enable_hook(instance, agent, hook_id):
    current = await instance.hooks.hooks.get(agent, hook_id)
    return await instance.hooks.hooks.set_state(agent, hook_id, {"revision": current["revision"], "enabled": True})


async def create_hook(instance, agent, body, *, enable=True):
    created = await instance.hooks.hooks.create(agent, body)
    if enable:
        created = await enable_hook(instance, agent, created["id"])
    return created


async def wait_run(instance, agent, run_id, states=("succeeded", "failed", "interrupted", "cancelled")):
    async with asyncio.timeout(120):
        while True:
            run = await instance.application.get_run(agent, run_id)
            if run["state"] in states:
                return run
            await asyncio.sleep(0.01)


def approve_all(instance, agent):
    return instance.application.approvals(agent)


__all__ = [
    "ACTION_SETTLED",
    "GUARD",
    "HOOK_READ",
    "HOOK_WRITE",
    "OBSERVE",
    "RUN_END",
    "TOOL_BEFORE_DISPATCH",
    "ProbeAdapter",
    "ScriptModel",
    "ToolModel",
    "approve_all",
    "create_hook",
    "enable_hook",
    "failing_guard_handler",
    "failing_receipt_handler",
    "fixture_capabilities",
    "open_hooks_instance",
    "run_events",
    "side_effect_receipt_handler",
    "slow_receipt_handler",
    "subscription",
    "wait_run",
]
