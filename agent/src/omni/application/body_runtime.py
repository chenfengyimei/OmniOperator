"""OmniWeave digital body runtime: typed capabilities over the registered desktop body.

Six capabilities per spec §13 — capabilities, health, observe, execute, cancel and
quiescent — wrapping the local desktop body. Authority, the action ledger, owner
approval and the (agent_id, resource) lease chain stay with the existing desktop
pipeline; this runtime owns registration, the normalized resource key and the
body epoch that closes stale dispatch gates after a revoke or regeneration.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import cast

from ..domain.contracts import BusinessError
from ..domain.desktop_actions import DESKTOP_BODY_SCOPE
from .desktop_services import DesktopServices
from .ports import Clock, DatabasePort, DesktopBackendPort, Record

BODY_ID = DESKTOP_BODY_SCOPE
BODY_KIND = "desktop"
CAPABILITY_VERSION = 1
CAPABILITIES: Record = {
    "operations": ("observe", "capture", "execute", "cancel"),
    "resource": DESKTOP_BODY_SCOPE,
    "approval": "owner",
    "single_writer": True,
}


class BodyRuntime:
    def __init__(
        self,
        db: DatabasePort,
        backend: DesktopBackendPort,
        desktop: DesktopServices,
        clock: Clock,
        *,
        accepting: Callable[[], bool],
    ) -> None:
        self._db, self._backend, self._desktop, self._clock = db, backend, desktop, clock
        self._accepting = accepting
        self._closing = False

    async def ensure(self, agent_id: str) -> Record:
        """Idempotent writable registration of the local desktop body for this agent."""
        if self._closing:
            raise BusinessError("body_unavailable", "The body runtime is closing", status=503)
        return await self._db.write(
            lambda u: u.omniweave_body_register(
                agent_id, BODY_ID, BODY_KIND, CAPABILITY_VERSION, cast(Record, CAPABILITIES), DESKTOP_BODY_SCOPE, True
            )
        )

    async def capabilities(self, agent_id: str) -> Record:
        return await self.ensure(agent_id)

    async def health(self, agent_id: str) -> Record:
        await self.ensure(agent_id)
        try:
            backend_health = self._backend.health()
            state = "online"
        except Exception:  # noqa: BLE001 -- an unhealthy body is still an observable body
            backend_health = {}
            state = "offline"
        view = await self._db.write(lambda u: u.omniweave_body_observe(agent_id, BODY_ID, state))
        return {"body": view, "backend": backend_health, "actions": self._desktop.actions.health()}

    async def observe(self, agent_id: str, request: object) -> Record:
        """Observation goes through the desktop observation contract; consent and TTL stay there."""
        await self.ensure(agent_id)
        return await self._desktop.observations.observe(agent_id, request)

    async def execute(self, agent_id: str, request: object) -> Record:
        """Submit one body write through the owner approval pipeline with the current body epoch."""
        view = await self.ensure(agent_id)
        receipt = await self._desktop.actions.submit(agent_id, request)
        return {
            **receipt,
            "body_id": str(view["body_id"]),
            "body_epoch": int(str(view["body_epoch"])),
        }

    async def cancel(self, agent_id: str, *, timeout_s: float = 5) -> Record:
        """Best-effort in-flight cancel: reclaim native execution, then report the residual."""
        reclaimed = await self._backend.reclaim(max(0, timeout_s))
        return {"cancelled": bool(reclaimed), "quiescent": self._backend.quiescent()}

    async def revoke(self, agent_id: str) -> Record:
        """Advance the body epoch: every previously captured dispatch gate closes."""
        await self.ensure(agent_id)
        return await self._db.write(lambda u: u.omniweave_body_epoch_advance(agent_id, BODY_ID))

    def quiescent(self) -> bool:
        return self._backend.quiescent() and self._desktop.actions.quiescent()

    def summary(self) -> Record:
        """Instance-health hook: no per-agent observation, no I/O."""
        return {"closing": self._closing, "quiescent": self.quiescent(), "body_id": BODY_ID}

    def stop_accepting(self) -> None:
        self._closing = True

    async def close(self, timeout_s: float) -> bool:
        self.stop_accepting()
        return True
