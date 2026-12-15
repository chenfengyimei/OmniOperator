"""UnitOfWork composite protocol and DatabasePort; mixins live in uow_*.py."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from .base import T, TurnAdmissionObserver, TurnCancellation
from .uow_actions import UowActions
from .uow_core import UowCore
from .uow_delivery import UowDelivery
from .uow_execution import UowExecution
from .uow_extensions import UowExtensions
from .uow_memory import UowMemory
from .uow_omniweave import UowOmniweave
from .uow_platform import UowPlatform
from .uow_retention import UowRetention
from .uow_schedules import UowSchedules


class UnitOfWork(
    UowActions,
    UowCore,
    UowDelivery,
    UowExecution,
    UowExtensions,
    UowMemory,
    UowOmniweave,
    UowPlatform,
    UowRetention,
    UowSchedules,
    Protocol,
):
    pass


class DatabasePort(Protocol):
    async def write(self, operation: Callable[[UnitOfWork], T]) -> T: ...
    async def read(self, operation: Callable[[UnitOfWork], T]) -> T: ...
    async def close(self) -> None: ...


__all__ = [
    "DatabasePort",
    "T",
    "TurnAdmissionObserver",
    "TurnCancellation",
    "UnitOfWork",
]
