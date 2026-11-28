"""Owner browser commands using the shared run, approval and action ledger on the managed body."""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Callable, Coroutine, Mapping
from typing import Any, TypeVar, cast

from ..domain.browsers import BROWSER_BODY_SCOPE, BROWSER_SPEC, browser_command, tool_arguments
from ..domain.contracts import JSON, ActionResult, BusinessError, InvocationContext, Outcome
from .ports import BrowserWorkerPort, Clock, DatabasePort, Ids, Record

T = TypeVar("T")
BINDING_SECONDS = 600


class BrowserActions:
    def __init__(
        self,
        db: DatabasePort,
        worker: BrowserWorkerPort,
        clock: Clock,
        ids: Ids,
        *,
        accepting: Callable[[], bool],
    ) -> None:
        self._db, self._worker, self._clock, self._ids = db, worker, clock, ids
        self._accepting = accepting
        self._bindings: dict[str, dict[str, object]] = {}
        self._pending: set[asyncio.Task[Any]] = set()
        self._leases: list[Record] = []
        self._closing = False
        self._admission = asyncio.Lock()

    @property
    def worker(self) -> BrowserWorkerPort:
        """The managed browser worker port, for body health and quiescence."""
        return self._worker

    async def _owned(self, coroutine: Coroutine[Any, Any, T]) -> T:
        if self._closing or len(self._pending) >= 4:
            coroutine.close()
            raise BusinessError("browser_busy", "Browser action admission is closed or busy", status=503)
        task = asyncio.create_task(coroutine, name="browser-action")
        self._pending.add(task)

        def done(future: asyncio.Task[Any]) -> None:
            self._pending.discard(future)
            if not future.cancelled():
                future.exception()

        task.add_done_callback(done)
        return await asyncio.shield(task)

    async def submit(self, agent_id: str, data: object) -> Record:
        if not self._accepting():
            raise BusinessError("not_ready", "Application is not accepting work", status=503)
        request = browser_command(data)
        return await self._owned(self._submit(agent_id, request))

    async def _submit(self, agent_id: str, request: dict[str, object]) -> Record:
        fingerprint = hashlib.sha256(
            json.dumps(request, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
        ).hexdigest()
        async with self._admission:
            replay = await self._db.read(
                lambda u: u.owner_command_replay(agent_id, str(request["request_id"]), fingerprint)
            )
            if replay:
                return replay
            if self._closing or not self._accepting():
                raise BusinessError("browser_closing", "Browser action admission is closed")
            self._bindings = {
                key: value
                for key, value in self._bindings.items()
                if cast(float, value["expires"]) > self._clock.monotonic()
            }
            if len(self._bindings) >= 64:
                raise BusinessError("browser_busy", "Browser action bindings are full")
            identity = self._ids.new()
            # Stamp the current body epoch so the dispatch gate can close a
            # generation that was revoked between approval and dispatch.
            body_epoch = await self._db.read(lambda u: u.omniweave_body_epoch_by_scope(agent_id, BROWSER_BODY_SCOPE))
            arguments: Record = {
                "binding_id": identity,
                "tool": str(request["tool"]),
                "arguments": cast(dict[str, JSON], request["arguments"]),
            }
            if body_epoch is not None:
                arguments["body_epoch"] = body_epoch
            self._bindings[identity] = {
                "agent_id": agent_id,
                "tool": request["tool"],
                "arguments": request["arguments"],
                "expires": self._clock.monotonic() + BINDING_SECONDS,
            }
            try:
                return await self._db.write(
                    lambda u: u.accept_owner_command(
                        agent_id,
                        str(request["session_id"]),
                        str(request["request_id"]),
                        fingerprint,
                        arguments,
                        tool="browser_command",
                    )
                )
            except BaseException:
                self._bindings.pop(identity, None)
                raise

    async def invoke(
        self, name: str, arguments: Mapping[str, JSON], *, operation_id: str, context: InvocationContext
    ) -> ActionResult:
        if self._closing or len(self._pending) >= 4:
            return ActionResult(Outcome.DENIED, "Browser action was not dispatched", error_code="browser_busy")
        return await self._owned(self._invoke(name, dict(arguments), operation_id, context))

    async def _invoke(
        self, name: str, arguments: Record, operation_id: str, context: InvocationContext
    ) -> ActionResult:
        binding = self._bindings.get(str(arguments.get("binding_id")))
        if name != BROWSER_SPEC.name or binding is None or binding["agent_id"] != context.agent_id:
            return ActionResult(Outcome.DENIED, "Browser binding expired", error_code="browser_binding_expired")
        if self._leases:
            await self._release(0)
            if self._leases:
                return ActionResult(Outcome.DENIED, "Native cleanup is pending", error_code="browser_cleanup_pending")

        async def guard() -> None:
            if self._closing:
                raise BusinessError("browser_action_revoked", "Browser action admission was revoked")
            # The binding stays authoritative: revalidate the stored command so an
            # approved action can never dispatch arguments it was not approved with.
            tool_arguments(str(binding["tool"]), binding["arguments"])
            await self._db.read(lambda u: u.browser_dispatch(context.agent_id, context.run_id, operation_id, arguments))

        try:
            await guard()
            lease = await self._db.write(
                lambda u: u.lease_acquire(context.agent_id, BROWSER_BODY_SCOPE, context.run_id)
            )
        except BusinessError as error:
            return ActionResult(Outcome.DENIED, "Browser action was not dispatched", error_code=error.code)
        if lease is None:
            return ActionResult(Outcome.DENIED, "Browser lease is held", error_code="browser_busy")
        self._leases.append(lease)
        try:
            return await self._worker.invoke(
                str(binding["tool"]),
                cast(dict[str, JSON], binding["arguments"]),
                operation_id=operation_id,
                context=context,
            )
        finally:
            self._bindings.pop(str(arguments["binding_id"]), None)
            await self._release(0.2)

    async def _release(self, timeout_s: float) -> None:
        if not self._leases:
            return
        if not await self._worker.reclaim(timeout_s):
            return
        for lease in list(self._leases):
            await self._db.write(
                lambda u: u.lease_release(
                    str(lease["agent_id"]), str(lease["resource"]), str(lease["token"]), int(str(lease["fence"]))
                )
            )
            self._leases.remove(lease)

    async def cancel(self, agent_id: str, *, timeout_s: float = 5) -> Record:
        """Best-effort in-flight cancel: reclaim the worker, then report actual quiescence."""
        reclaimed = await self._worker.reclaim(max(0, timeout_s))
        return {"cancelled": bool(reclaimed), "quiescent": self._worker.review_quiescent()}

    def health(self) -> Record:
        return {
            "closing": self._closing,
            "pending": len(self._pending),
            "bindings": len(self._bindings),
            "leases": len(self._leases),
            "worker": self._worker.health(),
        }

    def quiescent(self) -> bool:
        return not self._pending and self._worker.review_quiescent()

    def stop_accepting(self) -> None:
        self._closing = True
        self._bindings.clear()

    async def close(self, timeout_s: float) -> bool:
        self.stop_accepting()
        deadline = self._clock.monotonic() + max(0, timeout_s)
        if self._pending:
            await asyncio.wait(self._pending, timeout=max(0, deadline - self._clock.monotonic()))
        await self._release(max(0, deadline - self._clock.monotonic()))
        return not self._pending and not self._leases
