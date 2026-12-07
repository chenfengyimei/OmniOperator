"""Registered hook handlers, declarative subscriptions and task-scoped extension references.

The service owns three first-batch hook moments (before tool dispatch, after an
action receipt is persisted, and at Run end), the durable replay barrier (event id
+ subscription + pinned handler revision), bounded handler time and recursion, and
the reviewed references a development task freezes for one skill revision, one
plugin snapshot or one MCP tool authorization.

It never bypasses kernel authority: a handler that requests an action is routed
through ``Application._execute`` and therefore keeps the original approval, budget,
policy and action ledger. Observational handler failures are recorded and ignored;
guard handler failures stop dispatch and keep the attempted action undispatched.
"""

from __future__ import annotations

import asyncio
import contextvars
import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol, cast

from ..domain.contracts import JSON, ActionResult, BusinessError
from ..domain.hooks import (
    ACTION_SETTLED,
    DEFAULT_HANDLER_TIMEOUT_S,
    EXTENSION,
    GUARD,
    MAX_ACTION_ARGUMENTS,
    MAX_HANDLER_TIMEOUT_S,
    MAX_INVOCATION_PAGE,
    MCP,
    OBSERVE,
    RUN_END,
    SKILL,
    TOOL_BEFORE_DISPATCH,
    binding_digest,
    binding_snapshot,
    binding_state,
    bounded_summary,
    canonical,
    digest,
    dispatch_summary,
    event_identity,
    next_steps,
    parse_binding,
    parse_delete,
    parse_dry_run,
    parse_rollback,
    parse_state,
    parse_subscription,
    parse_subscription_update,
    receipt_summary,
    run_summary,
    selects,
    subscription_sha256,
    text,
)
from .ports import Clock, DatabasePort, Record, UnitOfWork

log = logging.getLogger("omni.v2.hooks")

KNOWN_EVENTS = (TOOL_BEFORE_DISPATCH, ACTION_SETTLED, RUN_END)


class HookActions(Protocol):
    """Kernel callback: a handler-requested action keeps approval, budget and ledger."""

    async def hook_request_action(
        self, agent_id: str, run_id: str, tool: str, arguments: Record, policy: int
    ) -> ActionResult: ...


@dataclass(frozen=True)
class HookEvent:
    """Bounded event face handed to a registered handler; never contains raw payloads."""

    event: str
    event_id: str
    agent_id: str
    run_id: str
    policy: int
    task_key: str = ""
    tool: str = ""
    writes: bool = False
    arguments_sha256: str = ""
    arguments_bytes: int = 0
    action_id: str = ""
    action_state: str = ""
    action_effect: str = ""
    error_code: str = ""
    run_state: str = ""
    depth: int = 0


@dataclass(frozen=True)
class HookHandler:
    """A handler registered by trusted composition code; subscriptions only select it."""

    id: str
    revision: int
    events: tuple[str, ...]
    role: str
    description: str
    check: Callable[["HookEvent", "HookContext"], Awaitable[Record | None]]
    timeout_s: float = DEFAULT_HANDLER_TIMEOUT_S


class HookContext:
    """Bounded handler face: declarative scope plus explicit kernel action requests."""

    def __init__(
        self,
        event: HookEvent,
        *,
        scope: Mapping[str, object],
        actions: HookActions | None,
        allow_effects: bool,
        max_effects: int = 2,
    ) -> None:
        self.event = event
        self.scope = scope
        self._actions = actions
        self._allow_effects = allow_effects
        self._max_effects = max(0, min(max_effects, 4))
        self.effects = 0

    async def request_action(self, tool: str, arguments: Record) -> ActionResult:
        if not self._allow_effects or self._actions is None:
            raise BusinessError(
                "hook_effect_forbidden", "This hook invocation may not perform side effects", status=409
            )
        if not isinstance(tool, str) or not tool or not isinstance(arguments, Mapping):
            raise BusinessError("invalid_hook_effect", "A public tool name and JSON arguments are required", status=422)
        if len(canonical(dict(arguments))) > MAX_ACTION_ARGUMENTS:
            raise BusinessError("invalid_hook_effect", "Hook action arguments exceed the bounded size", status=422)
        if self.effects >= self._max_effects:
            raise BusinessError("hook_effect_limit", "This hook event reached its side-effect bound", status=429)
        self.effects += 1
        return await self._actions.hook_request_action(
            self.event.agent_id, self.event.run_id, tool, dict(arguments), self.event.policy
        )


class HookHandlerRegistry:
    """Trusted, versioned handlers. A handler revision is pinned per subscription."""

    def __init__(self, handlers: Sequence[HookHandler] = ()) -> None:
        self._handlers: dict[str, HookHandler] = {}
        for handler in handlers:
            self.register(handler)

    def register(self, handler: HookHandler) -> None:
        if not isinstance(handler, HookHandler):
            raise ValueError("Only declared hook handlers may be registered")
        if handler.id in self._handlers:
            raise ValueError("Hook handler IDs must be unique")
        if not isinstance(handler.id, str) or not handler.id or handler.id != handler.id.lower():
            raise ValueError("Hook handler IDs must be bounded lowercase names")
        if type(handler.revision) is not int or handler.revision < 1:
            raise ValueError("Hook handler revisions must be positive integers")
        if handler.role not in (OBSERVE, GUARD):
            raise ValueError("Unknown hook handler role")
        if not handler.events or any(event not in KNOWN_EVENTS for event in handler.events):
            raise ValueError("Hook handlers must declare known events")
        if handler.role == GUARD and set(handler.events) != {TOOL_BEFORE_DISPATCH}:
            raise ValueError("Only pre-dispatch handlers may block a tool call")
        if not 0.05 <= float(handler.timeout_s) <= MAX_HANDLER_TIMEOUT_S:
            raise ValueError("Hook handler timeouts are bounded")
        self._handlers[handler.id] = handler

    def get(self, handler_id: str) -> HookHandler | None:
        return self._handlers.get(handler_id)

    def public(self) -> list[Record]:
        return [
            {
                "id": handler.id,
                "revision": handler.revision,
                "events": cast(JSON, list(handler.events)),
                "role": handler.role,
                "description": handler.description,
                "timeout_s": handler.timeout_s,
            }
            for handler in sorted(self._handlers.values(), key=lambda item: item.id)
        ]


# ---------- built-in read-only handlers ----------


async def _observe_dispatch(event: HookEvent, context: HookContext) -> Record:
    return {
        "summary": dispatch_summary(
            tool=event.tool,
            writes=event.writes,
            task_key=event.task_key,
            arguments_sha256=event.arguments_sha256,
            arguments_bytes=event.arguments_bytes,
        )
    }


async def _observe_receipt(event: HookEvent, context: HookContext) -> Record:
    return {
        "summary": receipt_summary(
            tool=event.tool,
            state=event.action_state,
            effect=event.action_effect,
            error_code=event.error_code,
            action_id=event.action_id,
        )
    }


async def _observe_run(event: HookEvent, context: HookContext) -> Record:
    return {"summary": run_summary(run_state=event.run_state, error_code=event.error_code, task_key=event.task_key)}


async def _guard_conditions(event: HookEvent, context: HookContext) -> Record:
    """Tighten dispatch conditions declared on the subscription; never executes anything."""
    summary = dispatch_summary(
        tool=event.tool,
        writes=event.writes,
        task_key=event.task_key,
        arguments_sha256=event.arguments_sha256,
        arguments_bytes=event.arguments_bytes,
    )
    denied = context.scope.get("denied_tools")
    if isinstance(denied, list) and event.tool in cast(list[object], denied):
        return {"summary": summary, "block": True, "reason": "tool_denied_by_subscription"}
    limit = context.scope.get("max_arguments_bytes")
    if type(limit) is int and event.arguments_bytes > limit:
        return {"summary": summary, "block": True, "reason": "arguments_exceed_subscription_bound"}
    if context.scope.get("writes_only") is True and not event.writes:
        return {"summary": summary, "block": True, "reason": "subscription_requires_write"}
    return {"summary": summary, "block": False, "reason": ""}


def builtin_handlers() -> tuple[HookHandler, ...]:
    return (
        HookHandler(
            "observe.dispatch",
            1,
            (TOOL_BEFORE_DISPATCH,),
            OBSERVE,
            "Read-only pre-dispatch check summary: tool, task scope, argument digest and size.",
            _observe_dispatch,
        ),
        HookHandler(
            "observe.receipt",
            1,
            (ACTION_SETTLED,),
            OBSERVE,
            "Read-only settled receipt summary: tool, state, effect and error code.",
            _observe_receipt,
        ),
        HookHandler(
            "observe.run",
            1,
            (RUN_END,),
            OBSERVE,
            "Read-only Run end summary: final state, error code and task scope.",
            _observe_run,
        ),
        HookHandler(
            "guard.conditions",
            1,
            (TOOL_BEFORE_DISPATCH,),
            GUARD,
            "Block a pre-dispatch call when the subscription's declared conditions are violated.",
            _guard_conditions,
        ),
    )


class HookService:
    def __init__(self, database: DatabasePort, clock: Clock, registry: HookHandlerRegistry) -> None:
        self._db, self._clock, self._registry = database, clock, registry
        self._actions: HookActions | None = None
        self._closing = False
        self._depth: contextvars.ContextVar[int] = contextvars.ContextVar("hook_depth", default=0)

    # ---------- lifecycle / wiring ----------

    def bind(self, actions: HookActions) -> None:
        self._actions = actions

    def recursion_limited(self) -> bool:
        return self._depth.get() > 0

    def health(self) -> Record:
        return {"closing": self._closing, "handlers": len(self._registry.public()), "depth": self._depth.get()}

    def stop_accepting(self) -> None:
        self._closing = True

    async def close(self, timeout_s: float = 5) -> bool:
        self.stop_accepting()
        return True

    def _check(self) -> None:
        if self._closing:
            raise BusinessError("hooks_closing", "Hook admission is draining", status=503)

    # ---------- owner surfaces ----------

    @staticmethod
    def _snapshot(row: Record) -> Record:
        return {
            "subscription_id": row["id"],
            "name": row["name"],
            "event": row["event"],
            "task_key": row["task_key"],
            "handler_id": row["handler_id"],
            "handler_revision": row["handler_revision"],
            "role": row["role"],
            "scope": row["scope"],
            "revision": row["revision"],
        }

    @classmethod
    def _public(cls, row: Record) -> Record:
        snapshot = cls._snapshot(row)
        return {
            "id": row["id"],
            "created_at": row["created_at"],
            "name": row["name"],
            "event": row["event"],
            "task_key": row["task_key"],
            "handler_id": row["handler_id"],
            "handler_revision": row["handler_revision"],
            "role": row["role"],
            "scope": row["scope"],
            "enabled": bool(row["enabled"]),
            "revision": int(cast(int, row["revision"])),
            "sha256": subscription_sha256(snapshot),
        }

    @staticmethod
    def _invocation(row: Record | None) -> Record | None:
        if row is None:
            return None
        summary = row.get("summary")
        return {
            "id": row["id"],
            "event": row["event"],
            "event_id": row["event_id"],
            "state": row["state"],
            "error_code": row["error_code"],
            "duration_ms": int(cast(int, row["duration_ms"])),
            "run_id": row["run_id"],
            "tool": row["tool"],
            "role": row["role"],
            "subscription_revision": int(cast(int, row["subscription_revision"])),
            "handler_revision": int(cast(int, row["handler_revision"])),
            "created_at": row["created_at"],
            "summary": summary if isinstance(summary, dict) else None,
        }

    @staticmethod
    def _handler_for(snapshot: Mapping[str, object], registry: HookHandlerRegistry) -> HookHandler:
        handler = registry.get(text(snapshot.get("handler_id"), 64))
        if handler is None:
            raise BusinessError("hook_handler_unavailable", "The selected handler is not registered", status=409)
        if handler.revision != snapshot.get("handler_revision"):
            raise BusinessError(
                "hook_handler_changed",
                "The handler revision changed; re-save the subscription after reviewing the new handler",
                status=409,
            )
        if text(snapshot.get("event"), 24) not in handler.events:
            raise BusinessError("hook_handler_event", "The handler does not serve this event", status=422)
        return handler

    async def handlers(self) -> Record:
        return {"items": cast(JSON, self._registry.public())}

    async def page(self, agent_id: str, after: str = "", limit: int = 20, *, with_last: bool = False) -> Record:
        self._check()

        def load(u: UnitOfWork) -> tuple[list[Record], tuple[Record | None, ...]]:
            rows = u.hook_subscription_page(agent_id, after, limit)
            lasts = tuple(u.hook_invocation_last(agent_id, str(row["id"])) for row in rows) if with_last else ()
            return rows, lasts

        rows, lasts = await self._db.read(load)
        items: list[Record] = []
        for index, row in enumerate(rows):
            item = self._public(row)
            if with_last:
                item["last_invocation"] = cast(JSON, self._invocation(lasts[index] if index < len(lasts) else None))
            items.append(item)
        return {
            "items": cast(JSON, items),
            "next_after": rows[-1]["id"] if len(rows) == limit else None,
        }

    async def get(self, agent_id: str, hook_id: str) -> Record:
        self._check()
        row, last = await self._db.read(
            lambda u: (u.hook_subscription_get(agent_id, hook_id), u.hook_invocation_last(agent_id, hook_id))
        )
        return {**self._public(row), "last_invocation": cast(JSON, self._invocation(last))}

    async def create(self, agent_id: str, request: Record) -> Record:
        self._check()
        parsed = parse_subscription(request)
        handler = self._registry.get(parsed["handler_id"])
        if handler is None:
            raise BusinessError("hook_handler_unavailable", "The selected handler is not registered", status=409)
        if parsed["event"] not in handler.events:
            raise BusinessError("hook_handler_event", "The handler does not serve this event", status=422)
        snapshot: Record = {
            "name": parsed["name"],
            "event": parsed["event"],
            "task_key": parsed["task_key"],
            "handler_id": handler.id,
            "handler_revision": handler.revision,
            "role": handler.role,
            "scope": parsed["scope"],
        }
        row = await self._db.write(lambda u: u.hook_subscription_create(agent_id, snapshot))
        await self._audit(agent_id, "hook.created", str(row["id"]), {"revision": row["revision"]})
        return self._public(row)

    async def update(self, agent_id: str, hook_id: str, request: Record) -> Record:
        self._check()
        parsed = parse_subscription_update(request)
        snapshot = cast(Record, parsed["snapshot"])
        handler = self._registry.get(cast(str, snapshot["handler_id"]))
        if handler is None:
            raise BusinessError("hook_handler_unavailable", "The selected handler is not registered", status=409)
        if snapshot["event"] not in handler.events:
            raise BusinessError("hook_handler_event", "The handler does not serve this event", status=422)
        snapshot["handler_revision"] = handler.revision
        snapshot["role"] = handler.role
        row = await self._db.write(
            lambda u: u.hook_subscription_update(agent_id, hook_id, cast(int, parsed["revision"]), snapshot)
        )
        await self._audit(agent_id, "hook.updated", hook_id, {"revision": row["revision"]})
        return self._public(row)

    async def set_state(self, agent_id: str, hook_id: str, request: Record) -> Record:
        self._check()
        parsed = parse_state(request)
        row = await self._db.write(
            lambda u: u.hook_subscription_state(
                agent_id, hook_id, cast(int, parsed["revision"]), cast(bool, parsed["enabled"])
            )
        )
        await self._audit(
            agent_id, "hook.enabled" if parsed["enabled"] else "hook.disabled", hook_id, {"revision": row["revision"]}
        )
        return self._public(row)

    async def rollback(self, agent_id: str, hook_id: str, request: Record) -> Record:
        self._check()
        parsed = parse_rollback(request)
        row = await self._db.write(
            lambda u: u.hook_subscription_rollback(
                agent_id, hook_id, cast(int, parsed["revision"]), cast(int, parsed["target_revision"])
            )
        )
        await self._audit(
            agent_id, "hook.rolled_back", hook_id, {"revision": row["revision"], "target": parsed["target_revision"]}
        )
        return self._public(row)

    async def delete(self, agent_id: str, hook_id: str, request: Record) -> Record:
        self._check()
        revision = parse_delete(request)
        await self._db.write(lambda u: u.hook_subscription_delete(agent_id, hook_id, revision))
        await self._audit(agent_id, "hook.deleted", hook_id, {"revision": revision})
        return {"id": hook_id, "deleted": True}

    async def history(self, agent_id: str, hook_id: str, after: int = 0, limit: int = 50) -> Record:
        self._check()
        rows = await self._db.read(lambda u: u.hook_subscription_history(agent_id, hook_id, after, limit))
        return {
            "items": cast(
                JSON,
                [
                    {
                        "revision": row["revision"],
                        "created_at": row["created_at"],
                        "enabled": bool(row["enabled"]),
                        "snapshot": row["snapshot"],
                        "sha256": subscription_sha256(cast(Mapping[str, object], row["snapshot"])),
                    }
                    for row in rows
                ],
            ),
            "next_after": rows[-1]["revision"] if len(rows) == limit else None,
        }

    async def invocations(
        self,
        agent_id: str,
        after: str = "",
        limit: int = MAX_INVOCATION_PAGE,
        *,
        hook_id: str = "",
        run_id: str = "",
    ) -> Record:
        self._check()
        rows = await self._db.read(
            lambda u: u.hook_invocation_page(agent_id, after, limit, hook_id=hook_id, run_id=run_id)
        )
        return {
            "items": cast(JSON, [self._invocation(row) for row in rows]),
            "next_after": rows[-1]["id"] if len(rows) == limit else None,
        }

    async def dry_run(self, agent_id: str, hook_id: str, request: Record) -> Record:
        """Read-only trial: select the handler, run it without effects and persist nothing."""
        self._check()
        parsed = parse_dry_run(request)
        row = await self._db.read(lambda u: u.hook_subscription_get(agent_id, hook_id))
        snapshot = self._snapshot(row)
        event_name = text(snapshot.get("event"), 24)
        task_key = text(parsed["task_key"], 100)
        selected = selects(
            snapshot,
            event=event_name,
            task_key=task_key,
            tool=text(parsed["tool"], 100),
            writes=bool(parsed["writes"]),
        )
        if not selected:
            return {
                "selected": False,
                "would_block": False,
                "reason": "该事件、任务范围或工具不满足订阅选择条件。",
                "summary": None,
            }
        handler = self._registry.get(text(snapshot.get("handler_id"), 64))
        if handler is None or handler.revision != snapshot.get("handler_revision"):
            raise BusinessError(
                "hook_handler_changed", "The handler revision changed; re-save the subscription", status=409
            )
        event = HookEvent(
            event=event_name,
            event_id=digest({"dry_run": row["id"], "event": event_name}),
            agent_id=agent_id,
            run_id="",
            policy=0,
            task_key=task_key,
            tool=text(parsed["tool"], 100),
            writes=bool(parsed["writes"]),
            arguments_sha256=text(parsed["arguments_sha256"], 64),
            arguments_bytes=int(cast(int, parsed["arguments_bytes"])),
        )
        context = HookContext(
            event,
            scope=cast(Mapping[str, object], snapshot.get("scope") or {}),
            actions=None,
            allow_effects=False,
        )
        blocked, reason, summary, error_code = await self._run_handler(handler, event, context)
        return {
            "selected": True,
            "would_block": blocked,
            "reason": reason or error_code,
            "handler_id": handler.id,
            "handler_revision": handler.revision,
            "role": handler.role,
            "summary": summary,
            "effects_allowed": False,
        }

    async def _audit(self, agent_id: str, kind: str, operation_id: str, data: Record) -> None:
        try:
            await self._db.write(lambda u: u.audit(agent_id, kind, operation_id, data))
        except BusinessError:
            # Audit is evidence; a failed append must not hide the completed lifecycle change.
            log.warning("Hook audit append failed", extra={"event": "hook.audit_failed", "error_code": "audit_failed"})

    # ---------- runtime moments ----------

    async def before_dispatch(
        self,
        agent_id: str,
        run_id: str,
        *,
        tool: str,
        writes: bool,
        arguments: Record,
        policy: int,
    ) -> Record:
        """Run selected pre-dispatch hooks. ``blocked``/``unavailable`` stop the dispatch."""
        if self.recursion_limited():
            return {"blocked": False, "unavailable": False, "summaries": [], "reason": "recursion_limited"}
        if self._closing:
            # Shutdown cancelled the run that owns this dispatch; hooks do not turn
            # that cancellation into a dispatch failure.
            return {"blocked": False, "unavailable": False, "summaries": [], "reason": "hooks_closing"}
        arguments_sha256 = digest(dict(arguments))
        arguments_bytes = len(canonical(dict(arguments)))
        task_key = await self._run_task_key(agent_id, run_id)
        rows = await self._db.read(lambda u: u.hook_subscription_page(agent_id, "", 50))
        candidates = [
            row
            for row in rows
            if row["enabled"]
            and selects(self._snapshot(row), event=TOOL_BEFORE_DISPATCH, task_key=task_key, tool=tool, writes=writes)
        ]
        event_id = event_identity(TOOL_BEFORE_DISPATCH, run_id=run_id, tool=tool, arguments_sha256=arguments_sha256)
        summaries: list[Record] = []
        for row in candidates:
            snapshot = self._snapshot(row)
            handler = self._registry.get(text(snapshot["handler_id"], 64))
            if handler is None or handler.revision != snapshot["handler_revision"]:
                await self._record_skipped(agent_id, snapshot, event_id, run_id, tool, "hook_handler_changed")
                continue
            event = HookEvent(
                event=TOOL_BEFORE_DISPATCH,
                event_id=event_id,
                agent_id=agent_id,
                run_id=run_id,
                policy=policy,
                task_key=task_key,
                tool=tool,
                writes=writes,
                arguments_sha256=arguments_sha256,
                arguments_bytes=arguments_bytes,
            )
            context = HookContext(
                event,
                scope=cast(Mapping[str, object], snapshot.get("scope") or {}),
                actions=self._actions,
                allow_effects=True,
            )
            blocked, reason, summary, error_code = await self._invoke(agent_id, snapshot, event, handler, context)
            if summary is not None:
                summaries.append(summary)
            if handler.role != GUARD:
                continue
            if blocked:
                return {
                    "blocked": True,
                    "unavailable": False,
                    "reason": reason or "hook_blocked",
                    "error_code": "hook_blocked",
                    "summaries": cast(JSON, summaries),
                    "hook_id": row["id"],
                }
            if error_code:
                # A guard that cannot decide keeps the attempted action undispatched.
                return {
                    "blocked": False,
                    "unavailable": True,
                    "reason": reason or error_code,
                    "error_code": "hook_guard_unavailable",
                    "summaries": cast(JSON, summaries),
                    "hook_id": row["id"],
                }
        return {"blocked": False, "unavailable": False, "summaries": cast(JSON, summaries), "reason": ""}

    async def after_receipt(
        self,
        agent_id: str,
        run_id: str,
        *,
        action_id: str,
        tool: str,
        state: str,
        effect: str,
        error_code: str,
        policy: int,
    ) -> Record:
        """Run settled-receipt hooks after the action row is durable; failures never change it."""
        if self.recursion_limited():
            return {"invoked": 0, "reason": "recursion_limited"}
        try:
            return await self._settled(
                agent_id,
                run_id,
                action_id=action_id,
                tool=tool,
                state=state,
                effect=effect,
                error_code=error_code,
                policy=policy,
            )
        except Exception:  # noqa: BLE001 -- an observation hook never rewrites a settled action
            log.exception("Settled-receipt hook failed", extra={"event": "hook.receipt_failed"})
            return {"invoked": 0, "reason": "hook_failed"}

    async def _settled(
        self,
        agent_id: str,
        run_id: str,
        *,
        action_id: str,
        tool: str,
        state: str,
        effect: str,
        error_code: str,
        policy: int,
    ) -> Record:
        task_key = await self._run_task_key(agent_id, run_id)
        rows = await self._db.read(lambda u: u.hook_subscription_page(agent_id, "", 50))
        candidates = [
            row
            for row in rows
            if row["enabled"] and selects(self._snapshot(row), event=ACTION_SETTLED, task_key=task_key, tool=tool)
        ]
        event_id = event_identity(ACTION_SETTLED, run_id=run_id, action_id=action_id)
        invoked = 0
        for row in candidates:
            snapshot = self._snapshot(row)
            handler = self._registry.get(text(snapshot["handler_id"], 64))
            if handler is None or handler.revision != snapshot["handler_revision"]:
                await self._record_skipped(agent_id, snapshot, event_id, run_id, tool, "hook_handler_changed")
                continue
            event = HookEvent(
                event=ACTION_SETTLED,
                event_id=event_id,
                agent_id=agent_id,
                run_id=run_id,
                policy=policy,
                task_key=task_key,
                tool=tool,
                action_id=action_id,
                action_state=state,
                action_effect=effect,
                error_code=error_code,
            )
            context = HookContext(
                event,
                scope=cast(Mapping[str, object], snapshot.get("scope") or {}),
                actions=self._actions,
                allow_effects=True,
            )
            await self._invoke(agent_id, snapshot, event, handler, context)
            invoked += 1
        return {"invoked": invoked}

    async def run_end(self, agent_id: str, run_id: str) -> Record:
        if self.recursion_limited():
            return {"invoked": 0, "reason": "recursion_limited"}
        try:
            return await self._run_end(agent_id, run_id)
        except Exception:  # noqa: BLE001 -- Run teardown must not fail because a hook failed
            log.exception("Run end hook failed", extra={"event": "hook.run_end_failed"})
            return {"invoked": 0, "reason": "hook_failed"}

    async def _run_end(self, agent_id: str, run_id: str) -> Record:
        run, link = await self._db.read(
            lambda u: (u.get_run(agent_id, run_id), u.run_task_binding_get(agent_id, run_id))
        )
        task_key = str(link["task_key"]) if link else ""
        rows = await self._db.read(lambda u: u.hook_subscription_page(agent_id, "", 50))
        candidates = [
            row for row in rows if row["enabled"] and selects(self._snapshot(row), event=RUN_END, task_key=task_key)
        ]
        event_id = event_identity(RUN_END, run_id=run_id)
        invoked = 0
        for row in candidates:
            snapshot = self._snapshot(row)
            handler = self._registry.get(text(snapshot["handler_id"], 64))
            if handler is None or handler.revision != snapshot["handler_revision"]:
                await self._record_skipped(agent_id, snapshot, event_id, run_id, "", "hook_handler_changed")
                continue
            event = HookEvent(
                event=RUN_END,
                event_id=event_id,
                agent_id=agent_id,
                run_id=run_id,
                policy=int(cast(int, run["policy_epoch"])),
                task_key=task_key,
                run_state=str(run["state"]),
                error_code=str(run["error_code"]),
            )
            context = HookContext(
                event,
                scope=cast(Mapping[str, object], snapshot.get("scope") or {}),
                actions=self._actions,
                allow_effects=True,
            )
            await self._invoke(agent_id, snapshot, event, handler, context)
            invoked += 1
        return {"invoked": invoked}

    async def _run_task_key(self, agent_id: str, run_id: str) -> str:
        link = await self._db.read(lambda u: u.run_task_binding_get(agent_id, run_id))
        return str(link["task_key"]) if link else ""

    # ---------- invocation machinery ----------

    async def _record_skipped(
        self, agent_id: str, snapshot: Record, event_id: str, run_id: str, tool: str, code: str
    ) -> None:
        try:
            claim = await self._db.write(
                lambda u: u.hook_invocation_claim(
                    agent_id,
                    snapshot,
                    event=text(snapshot.get("event"), 24),
                    event_id=event_id,
                    run_id=run_id,
                    tool=tool,
                )
            )
            if claim is not None:
                await self._db.write(
                    lambda u: u.hook_invocation_finish(
                        agent_id,
                        str(claim["id"]),
                        state="skipped",
                        summary=None,
                        error_code=code,
                        duration_ms=0,
                    )
                )
        except BusinessError:
            log.warning("Hook skip receipt failed", extra={"event": "hook.skip_failed", "error_code": code})

    async def _invoke(
        self,
        agent_id: str,
        snapshot: Record,
        event: HookEvent,
        handler: HookHandler,
        context: HookContext,
    ) -> tuple[bool, str, Record | None, str]:
        claim = await self._db.write(
            lambda u: u.hook_invocation_claim(
                agent_id,
                snapshot,
                event=event.event,
                event_id=event.event_id,
                run_id=event.run_id,
                tool=event.tool,
            )
        )
        if claim is None:
            # The replay barrier: this exact event already invoked this pinned
            # handler revision, so no second effect is produced.
            return False, "", None, ""
        started = self._clock.monotonic()
        blocked, reason, summary, error_code = await self._run_handler(handler, event, context)
        if handler.role == GUARD and error_code:
            # Preserve the attempted, still-undispatched action identity so the owner
            # can see what stays pending and retry it once the guard is repaired.
            summary = dispatch_summary(
                tool=event.tool,
                writes=event.writes,
                task_key=event.task_key,
                arguments_sha256=event.arguments_sha256,
                arguments_bytes=event.arguments_bytes,
            )
        duration_ms = int(max(0, (self._clock.monotonic() - started) * 1000))
        if handler.role == GUARD and error_code:
            state = "guard_failed"
        elif blocked:
            state = "blocked"
        elif error_code:
            state = "failed"
        else:
            state = "ok"
        await self._db.write(
            lambda u: u.hook_invocation_finish(
                agent_id,
                str(claim["id"]),
                state=state,
                summary=summary,
                error_code=error_code or (reason if state == "blocked" else ""),
                duration_ms=duration_ms,
            )
        )
        return blocked, reason, summary, error_code

    async def _run_handler(
        self, handler: HookHandler, event: HookEvent, context: HookContext
    ) -> tuple[bool, str, Record | None, str]:
        token = self._depth.set(self._depth.get() + 1)
        try:
            raw = await asyncio.wait_for(handler.check(event, context), handler.timeout_s)
        except TimeoutError:
            log.warning("Hook handler timed out", extra={"event": "hook.timeout", "hook_role": handler.role})
            return False, "hook_timeout", None, "hook_timeout"
        except BusinessError as exc:
            return False, exc.code, None, exc.code
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 -- a handler failure is a recorded receipt
            log.exception("Hook handler failed", extra={"event": "hook.handler_failed", "hook_role": handler.role})
            return False, "hook_handler_failed", None, "hook_handler_failed"
        finally:
            self._depth.reset(token)
        if raw is None:
            return False, "", None, ""
        if not isinstance(raw, Mapping):
            return False, "invalid_hook_result", None, "invalid_hook_result"
        checked = cast(Mapping[str, object], raw)
        try:
            summary = bounded_summary(checked.get("summary", {}))
        except BusinessError as exc:
            return False, exc.code, None, exc.code
        blocked = handler.role == GUARD and checked.get("block") is True
        return blocked, text(checked.get("reason"), 200), summary, ""


class TaskExtensionService:
    """Reviewed task references: one skill revision, one plugin snapshot, one MCP authorization.

    Preview and real dispatch both re-read the live grants; a stale reference never
    dispatches and always returns the follow-up steps that let the owner continue.
    """

    def __init__(self, database: DatabasePort, clock: Clock) -> None:
        self._db, self._clock = database, clock

    @staticmethod
    def _extension_identity(row: Mapping[str, object]) -> str:
        return digest(
            {
                "extension_id": row.get("extension_id"),
                "extension_revision_id": row.get("extension_revision_id"),
                "tool_id": row.get("tool_id"),
                "name": row.get("name"),
                "parameters": row.get("parameters"),
            }
        )

    @staticmethod
    def _mcp_identity(row: Mapping[str, object]) -> str:
        return digest(
            {
                "config_id": row.get("config_id"),
                "server_id": row.get("server_id"),
                "tool_id": row.get("tool_id"),
                "exposed_name": row.get("exposed_name"),
                "tool_fingerprint": row.get("tool_fingerprint"),
            }
        )

    async def _bind_snapshot(self, agent_id: str, parsed: Record) -> Record:
        kind = cast(str, parsed["kind"])
        if kind == SKILL:

            def skill(u: UnitOfWork) -> Record | None:
                try:
                    return u.skill_get(agent_id, cast(str, parsed["skill_id"]), cast(str, parsed["revision_id"]))
                except BusinessError:
                    return None

            detail = await self._db.read(skill)
            if detail is None or detail["revision_id"] != parsed["revision_id"]:
                raise BusinessError("task_skill_unavailable", "That reviewed skill revision does not exist", status=404)
            if detail["state"] != "enabled":
                raise BusinessError(
                    "task_skill_disabled", "Enable the reviewed skill revision before binding it", status=409
                )
            return binding_snapshot(
                SKILL,
                target_id=cast(str, parsed["skill_id"]),
                target_revision_id=cast(str, parsed["revision_id"]),
                target_sha256=str(detail["manifest_sha256"]),
                tool_name="",
                label=str(detail["name"]),
            )
        grants, mcp = await self._db.read(
            lambda u: (
                u.runtime_tools_extension_grants(agent_id) if kind == EXTENSION else [],
                u.runtime_tools_mcp_grants(agent_id) if kind == MCP else [],
            )
        )
        if kind == EXTENSION:
            row = next(
                (
                    item
                    for item in grants
                    if item["extension_id"] == parsed["extension_id"] and item["name"] == parsed["tool"]
                ),
                None,
            )
            if row is None:
                raise BusinessError(
                    "task_extension_not_authorized",
                    "Authorize and enable that plugin tool before binding it to a task",
                    status=409,
                )
            return binding_snapshot(
                EXTENSION,
                target_id=cast(str, parsed["extension_id"]),
                target_revision_id=str(row["extension_revision_id"]),
                target_sha256=self._extension_identity(row),
                tool_name=cast(str, parsed["tool"]),
                label=str(row["extension_name"]),
            )
        row = next(
            (
                item
                for item in mcp
                if item["config_id"] == parsed["config_id"] and item["exposed_name"] == parsed["tool"]
            ),
            None,
        )
        if row is None:
            raise BusinessError(
                "task_mcp_not_authorized",
                "Connect the server and authorize that tool before binding it to a task",
                status=409,
            )
        return binding_snapshot(
            MCP,
            target_id=cast(str, parsed["config_id"]),
            target_revision_id=str(row["tool_id"]),
            target_sha256=self._mcp_identity(row),
            tool_name=cast(str, parsed["tool"]),
            label=str(row["server_name"]),
        )

    async def bind(self, agent_id: str, task_key: str, request: Record) -> Record:
        parsed = parse_binding(request)
        snapshot = await self._bind_snapshot(agent_id, parsed)
        await self._db.write(lambda u: u.task_binding_put(agent_id, task_key, snapshot))
        return await self.detail(agent_id, task_key)

    async def unbind(self, agent_id: str, task_key: str, kind: str) -> Record:
        if kind not in (SKILL, EXTENSION, MCP):
            raise BusinessError("invalid_hook_request", "Unknown task extension kind", status=422)
        await self._db.write(lambda u: u.task_binding_delete(agent_id, task_key, kind))
        try:
            return await self.detail(agent_id, task_key)
        except BusinessError as exc:
            if exc.code != "task_not_found":
                raise
            # Removing the last reference leaves the task empty rather than deleted;
            # the owner sees an explicit empty state instead of a 404.
            return {"task_key": task_key, "state": "empty", "items": [], "blocked_tools": [], "binding_sha256": ""}

    async def task_keys(self, agent_id: str) -> Record:
        keys = await self._db.read(lambda u: u.task_binding_keys(agent_id))
        items: list[Record] = []
        for key in keys:
            verified = await self._verify(agent_id, key)
            items.append(
                {"task_key": key, "bindings": len(cast(list[Record], verified["items"])), "state": verified["state"]}
            )
        return {"items": cast(JSON, items)}

    async def detail(self, agent_id: str, task_key: str) -> Record:
        return await self._verify(agent_id, task_key)

    async def _verify(self, agent_id: str, task_key: str) -> Record:
        if not isinstance(task_key, str) or not task_key:
            raise BusinessError("invalid_hook_request", "A task identity is required", status=422)

        def load(u: UnitOfWork) -> tuple[list[Record], list[Record], list[Record], dict[str, Record]]:
            bindings = u.task_binding_get(agent_id, task_key)
            extensions = u.runtime_tools_extension_grants(agent_id)
            mcp = u.runtime_tools_mcp_grants(agent_id)
            skills: dict[str, Record] = {}
            for row in bindings:
                if row["kind"] != SKILL:
                    continue
                try:
                    skills[str(row["target_id"])] = u.skill_get(
                        agent_id, str(row["target_id"]), str(row["target_revision_id"])
                    )
                except BusinessError:
                    continue
            return bindings, extensions, mcp, skills

        bindings, extensions, mcp, skills = await self._db.read(load)
        if not bindings:
            raise BusinessError("task_not_found", "No extension binding exists for this task", status=404)
        items: list[Record] = []
        blocked: list[str] = []
        for row in bindings:
            kind = str(row["kind"])
            if kind == SKILL:
                state, reason = self._skill_state(row, skills)
            elif kind == EXTENSION:
                state, reason = self._extension_state(row, extensions)
            else:
                state, reason = self._mcp_state(row, mcp)
            entry = binding_state(kind, state, reason, row)
            items.append(entry)
            if state != "valid" and entry["tool_name"]:
                blocked.append(str(entry["tool_name"]))
        overall = "valid" if all(item["state"] == "valid" for item in items) else "attention"
        return {
            "task_key": task_key,
            "state": overall,
            "items": cast(JSON, items),
            "blocked_tools": cast(JSON, blocked),
            "binding_sha256": digest([binding_digest(row) for row in bindings]),
        }

    @staticmethod
    def _skill_state(row: Record, skills: Mapping[str, Record]) -> tuple[str, str]:
        detail = skills.get(str(row["target_id"]))
        if detail is None:
            return "missing", "该技能修订已不可读取，工程任务不能继续使用它。"
        if str(detail["manifest_sha256"]) != str(row["target_sha256"]):
            return "replaced", "技能修订内容已变化，原审阅结果不再适用。"
        if detail["state"] != "enabled":
            return "revoked", "技能修订当前未启用。"
        if str(detail["current_revision_id"]) != str(row["target_revision_id"]):
            return "replaced", "技能已启用更新的修订；请审阅新修订后重新绑定。"
        return "valid", ""

    @classmethod
    def _extension_state(cls, row: Record, grants: Sequence[Record]) -> tuple[str, str]:
        live = next(
            (item for item in grants if item["extension_id"] == row["target_id"] and item["name"] == row["tool_name"]),
            None,
        )
        if live is not None:
            if str(live["extension_revision_id"]) != str(row["target_revision_id"]):
                return "replaced", "插件已登记新版本，原快照不再对应当前授权。"
            if cls._extension_identity(live) != str(row["target_sha256"]):
                return "replaced", "插件工具定义已变化，原审阅授权不再适用。"
            return "valid", ""
        return "revoked", "插件当前未启用或未授权该工具。"

    @classmethod
    def _mcp_state(cls, row: Record, grants: Sequence[Record]) -> tuple[str, str]:
        live = next(
            (
                item
                for item in grants
                if item["config_id"] == row["target_id"] and item["exposed_name"] == row["tool_name"]
            ),
            None,
        )
        if live is None:
            return "disconnected", "MCP 服务器当前未连接或该工具未授权。"
        if str(live["tool_id"]) != str(row["target_revision_id"]):
            return "replaced", "MCP 工具目录已变化，原授权不再适用。"
        if cls._mcp_identity(live) != str(row["target_sha256"]):
            return "replaced", "MCP 工具参数指纹已变化，请重新核对该工具。"
        return "valid", ""

    async def guard_dispatch(self, agent_id: str, run_id: str, tool: str) -> Record | None:
        """Return a denial record when the Run's task no longer authorizes this tool."""
        kind = EXTENSION if tool.startswith("ext__") else MCP if tool.startswith("mcp__") else ""
        if not kind:
            return None

        def load(
            u: UnitOfWork,
        ) -> tuple[Record | None, list[Record], list[Record], list[Record]]:
            link = u.run_task_binding_get(agent_id, run_id)
            if link is None:
                return None, [], [], []
            bindings = u.task_binding_get(agent_id, str(link["task_key"]))
            extensions = u.runtime_tools_extension_grants(agent_id) if kind == EXTENSION else []
            mcp = u.runtime_tools_mcp_grants(agent_id) if kind == MCP else []
            return link, bindings, extensions, mcp

        link, bindings, extensions, mcp = await self._db.read(load)
        if link is None:
            return None
        bound = next((row for row in bindings if row["kind"] == kind and row["tool_name"] == tool), None)
        if bound is None:
            return {
                "code": "task_extension_not_bound",
                "state": "missing",
                "message": "该工程任务未登记这个扩展工具；已停止派发。",
                "next_steps": [
                    "在预览中确认当前已授权的插件或 MCP 工具。",
                    "把要用的工具绑定到工程任务后重新发送。",
                ],
            }
        state, reason = self._extension_state(bound, extensions) if kind == EXTENSION else self._mcp_state(bound, mcp)
        if state == "valid":
            return None
        return {
            "code": "task_extension_revoked"
            if state in {"revoked", "missing", "disconnected"}
            else "task_extension_changed",
            "state": state,
            "message": reason,
            "next_steps": next_steps(kind, state),
            "binding": binding_state(kind, state, reason, bound),
        }

    async def preview(self, agent_id: str, task_key: str) -> Record:
        return await self._verify(agent_id, task_key)

    async def assert_skill_selection(self, agent_id: str, task_key: str, skill_ids: Sequence[str]) -> None:
        if not skill_ids:
            return
        detail = await self._verify(agent_id, task_key)
        skill = next((item for item in cast(list[Record], detail["items"]) if item["kind"] == SKILL), None)
        if skill is None:
            raise BusinessError(
                "task_skill_not_bound", "The task has no reviewed skill binding; preview and bind one first", status=409
            )
        if skill["state"] != "valid":
            raise BusinessError(
                "task_skill_changed",
                "The bound skill revision no longer matches; review it and update the task binding first",
                status=409,
            )
        if skill["target_id"] not in tuple(skill_ids):
            raise BusinessError(
                "task_skill_not_selected",
                "The run must select the task's reviewed skill revision",
                status=409,
            )

    async def capture_facts(self, agent_id: str, task_key: str) -> Record:
        """Read-only pre-accept facts for a task-scoped Run; no write and no eager dispatch."""
        detail = await self._verify(agent_id, task_key)
        return {
            "task_key": task_key,
            "binding_sha256": str(detail["binding_sha256"]),
            "state": str(detail["state"]),
            "blocked_tools": detail["blocked_tools"],
        }

    async def run_task_key(self, agent_id: str, run_id: str) -> str:
        link = await self._db.read(lambda u: u.run_task_binding_get(agent_id, run_id))
        return str(link["task_key"]) if link else ""


@dataclass(frozen=True)
class HooksServices:
    """Feature container installed by composition: hook runtime plus task references."""

    hooks: HookService
    tasks: TaskExtensionService


__all__ = [
    "HookActions",
    "HookContext",
    "HookEvent",
    "HookHandler",
    "HookHandlerRegistry",
    "HookService",
    "HooksServices",
    "TaskExtensionService",
    "builtin_handlers",
]
