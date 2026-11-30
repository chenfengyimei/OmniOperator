"""OmniWeave digital body runtime: typed capabilities over registered platform bodies.

Six capabilities per spec §13 — capabilities, health, observe, execute, cancel and
quiescent — wrapped per registered body. Authority, the action ledger, owner
approval and the (agent_id, resource) lease chain stay with each body's existing
pipeline; this runtime owns registration, the normalized resource keys and the
body epochs that close stale dispatch gates after a revoke or regeneration.

Desktop dispatch stamps the epoch into the action ledger (see
``DesktopActions._submit`` and the ``desktop_dispatch`` gate). The terminal body
opens through the managed-terminal review pipeline; its epoch gate lands with the
real-machine batch. The browser body dispatches owner commands through the
managed browser worker with the same lease chain and an epoch gate in
``browser_dispatch``. The Android body submits device inputs through
``AndroidService._submit`` with an epoch gate in ``android_dispatch`` and one
registered body row per granted device.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from ..domain.android import body_scope, body_scope_of
from ..domain.browsers import BROWSER_BODY_SCOPE
from ..domain.contracts import BusinessError
from ..domain.desktop_actions import DESKTOP_BODY_SCOPE
from ..domain.terminals import TERMINAL_BODY_SCOPE
from .desktop_services import DesktopServices
from .ports import Clock, DatabasePort, DesktopBackendPort, Record, TerminalBackendPort
from .terminals import TerminalService

if TYPE_CHECKING:
    from .android import AndroidService
    from .browsers import BrowserActions

DESKTOP_BODY_ID = DESKTOP_BODY_SCOPE
DESKTOP_KIND = "desktop"
DESKTOP_CAPABILITIES: Record = {
    "operations": ["observe", "capture", "execute", "cancel"],
    "resource": DESKTOP_BODY_SCOPE,
    "approval": "owner",
    "single_writer": True,
}

TERMINAL_BODY_ID = TERMINAL_BODY_SCOPE
TERMINAL_KIND = "terminal"
TERMINAL_CAPABILITIES: Record = {
    "operations": ["observe", "execute", "cancel"],
    "resource": TERMINAL_BODY_SCOPE,
    "admission": "review",
    "sessions": 4,
}

BROWSER_BODY_ID = BROWSER_BODY_SCOPE
BROWSER_KIND = "browser"
BROWSER_CAPABILITIES: Record = {
    "operations": ["execute", "cancel"],
    "resource": BROWSER_BODY_SCOPE,
    "admission": "review",
    "writes": ["browser_navigate", "browser_click", "browser_fill", "browser_dialog"],
}

ANDROID_KIND = "android"
ANDROID_CAPABILITIES: Record = {
    "operations": ["execute", "cancel"],
    "resource": "device",
    "admission": "owner",
    "per_device": True,
}


@dataclass(frozen=True)
class BodySpec:
    body_id: str
    kind: str
    capability_version: int
    capabilities: Record
    physical_scope: str
    writable: bool


DESKTOP_SPEC = BodySpec(DESKTOP_BODY_ID, DESKTOP_KIND, 1, DESKTOP_CAPABILITIES, DESKTOP_BODY_SCOPE, True)
TERMINAL_SPEC = BodySpec(TERMINAL_BODY_ID, TERMINAL_KIND, 1, TERMINAL_CAPABILITIES, TERMINAL_BODY_SCOPE, True)
BROWSER_SPEC = BodySpec(BROWSER_BODY_ID, BROWSER_KIND, 1, BROWSER_CAPABILITIES, BROWSER_BODY_SCOPE, True)

SPECS: dict[str, BodySpec] = {
    DESKTOP_BODY_ID: DESKTOP_SPEC,
    TERMINAL_BODY_ID: TERMINAL_SPEC,
    BROWSER_BODY_ID: BROWSER_SPEC,
}


class BodyRuntime:
    def __init__(
        self,
        db: DatabasePort,
        desktop_backend: DesktopBackendPort,
        desktop: DesktopServices,
        terminal_backend: TerminalBackendPort,
        terminals: TerminalService,
        browser_actions: BrowserActions,
        android: AndroidService,
        clock: Clock,
        *,
        accepting: Callable[[], bool],
    ) -> None:
        self._db = db
        self._desktop_backend = desktop_backend
        self._desktop = desktop
        self._terminal_backend = terminal_backend
        self._terminals = terminals
        self._browser_actions = browser_actions
        self._android = android
        self._clock = clock
        self._accepting = accepting
        self._closing = False

    async def ensure(self, agent_id: str, body_id: str = DESKTOP_BODY_ID) -> Record:
        """Idempotent writable registration of one platform body for this agent."""
        if self._closing:
            raise BusinessError("body_unavailable", "The body runtime is closing", status=503)
        spec = SPECS.get(body_id)
        if spec is None and body_scope_of(body_id) is not None:
            # Android devices register per physical resource: one body row per
            # granted device, its scope being the normalized device key.
            spec = BodySpec(body_id, ANDROID_KIND, 1, ANDROID_CAPABILITIES, body_id, True)
        if spec is None:
            raise BusinessError("owa_body_missing", "This body kind is not registered", status=404)
        return await self._db.write(
            lambda u: u.omniweave_body_register(
                agent_id,
                spec.body_id,
                spec.kind,
                spec.capability_version,
                cast(Record, spec.capabilities),
                spec.physical_scope,
                spec.writable,
            )
        )

    async def capabilities(self, agent_id: str, body_id: str = DESKTOP_BODY_ID) -> Record:
        return await self.ensure(agent_id, body_id)

    async def health(self, agent_id: str, body_id: str = DESKTOP_BODY_ID) -> Record:
        await self.ensure(agent_id, body_id)
        if body_id == TERMINAL_BODY_ID:
            backend, extra = self._terminal_backend, {"sessions": self._terminals.review_quiescent()}
        elif body_id == BROWSER_BODY_ID:
            backend, extra = self._browser_actions.worker, {"actions": self._browser_actions.health()}
        elif body_scope_of(body_id) is not None:
            backend, extra = self._android, {"actions": self._android.health()}
        else:
            backend, extra = self._desktop_backend, {"actions": self._desktop.actions.health()}
        try:
            backend_health = backend.health()
            state = "online"
        except Exception:  # noqa: BLE001 -- an unhealthy body is still an observable body
            backend_health = {}
            state = "offline"
        observed = await self._db.write(lambda u: u.omniweave_body_observe(agent_id, body_id, state))
        return {"body": observed, "backend": backend_health, **extra}

    async def observe(self, agent_id: str, request: object) -> Record:
        """Desktop observation goes through the observation contract; consent and TTL stay there."""
        await self.ensure(agent_id, DESKTOP_BODY_ID)
        return await self._desktop.observations.observe(agent_id, request)

    async def terminal_records(self, agent_id: str, after: int = 0, limit: int = 20) -> Record:
        """Terminal observation surface: the recorded managed-operation ledger page."""
        await self.ensure(agent_id, TERMINAL_BODY_ID)
        return await self._terminals.page(agent_id, after=after, limit=limit)

    async def execute(self, agent_id: str, request: object) -> Record:
        """Submit one desktop body write through the owner approval pipeline."""
        view = await self.ensure(agent_id, DESKTOP_BODY_ID)
        receipt = await self._desktop.actions.submit(agent_id, request)
        return {
            **receipt,
            "body_id": str(view["body_id"]),
            "body_epoch": int(str(view["body_epoch"])),
        }

    async def open_terminal(self, agent_id: str, request: Record) -> Record:
        """Open one managed terminal session through the review pipeline."""
        view = await self.ensure(agent_id, TERMINAL_BODY_ID)
        receipt = await self._terminals.open(agent_id, request)
        return {
            **receipt,
            "body_id": str(view["body_id"]),
            "body_epoch": int(str(view["body_epoch"])),
        }

    async def execute_browser(self, agent_id: str, request: Record) -> Record:
        """Submit one owner browser command through the shared approval pipeline."""
        view = await self.ensure(agent_id, BROWSER_BODY_ID)
        receipt = await self._browser_actions.submit(agent_id, request)
        return {
            **receipt,
            "body_id": str(view["body_id"]),
            "body_epoch": int(str(view["body_epoch"])),
        }

    async def execute_android(self, agent_id: str, request: Record) -> Record:
        """Submit one device input through the Android owner-approval pipeline.

        The request names the device grant; the per-device body row registers first so
        ``AndroidService._submit`` can stamp the current epoch into the accepted command
        and ``android_dispatch`` can close the gate of a revoked generation.
        """
        grant_id = str(request.get("grant_id") or "")
        authority = await self._db.read(lambda u: u.android_authorize(agent_id, grant_id))
        body_id = body_scope(cast(str, authority["grant"]["device_sha256"]))
        view = await self.ensure(agent_id, body_id)
        receipt = await self._android.submit(agent_id, request)
        return {
            **receipt,
            "body_id": str(view["body_id"]),
            "body_epoch": int(str(view["body_epoch"])),
        }

    async def cancel(self, agent_id: str, *, timeout_s: float = 5) -> Record:
        """Desktop best-effort in-flight cancel: reclaim native execution, then report."""
        reclaimed = await self._desktop_backend.reclaim(max(0, timeout_s))
        return {"cancelled": bool(reclaimed), "quiescent": self._desktop_backend.quiescent()}

    async def cancel_terminal(self, agent_id: str, identity: str, *, timeout_s: float = 5) -> Record:
        """Close one managed terminal session through the same native cleanup and record path."""
        return await self._terminals.cancel_session(agent_id, identity, max(0, timeout_s))

    async def cancel_browser(self, agent_id: str, *, timeout_s: float = 5) -> Record:
        """Reclaim the managed browser worker, then report actual quiescence."""
        return await self._browser_actions.cancel(agent_id, timeout_s=max(0, timeout_s))

    async def cancel_android(self, agent_id: str, body_id: str, *, timeout_s: float = 5) -> Record:
        """Release held device leases once the backend is actually quiescent."""
        await self.ensure(agent_id, body_id)
        return await self._android.cancel(agent_id, timeout_s=max(0, timeout_s))

    async def revoke(self, agent_id: str, body_id: str = DESKTOP_BODY_ID) -> Record:
        """Advance the body epoch: every previously captured dispatch gate closes."""
        await self.ensure(agent_id, body_id)
        return await self._db.write(lambda u: u.omniweave_body_epoch_advance(agent_id, body_id))

    def quiescent(self) -> bool:
        return (
            self._desktop_backend.quiescent()
            and self._desktop.actions.quiescent()
            and self._terminals.review_quiescent()
            and self._browser_actions.quiescent()
            and self._android.quiescent()
        )

    def summary(self) -> Record:
        """Instance-health hook: no per-agent observation, no I/O."""
        return cast(
            Record,
            {
                "closing": self._closing,
                "quiescent": self.quiescent(),
                "bodies": sorted(SPECS),
            },
        )

    def stop_accepting(self) -> None:
        self._closing = True

    async def close(self, timeout_s: float) -> bool:
        self.stop_accepting()
        return True
