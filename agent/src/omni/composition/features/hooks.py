"""Bind registered hook handlers plus task-scoped extension references.

Handlers are trusted composition code and are versioned; subscriptions only select
an existing handler revision. The task service never executes plugin code: it
re-reads the live grants that the plugin and MCP features already maintain.
"""

from __future__ import annotations

from ...application.hooks import (
    HookHandlerRegistry,
    HookService,
    HooksServices,
    TaskExtensionService,
    builtin_handlers,
)
from . import FeatureBinding, FeatureContext

__all__ = ["HooksServices", "install_hooks"]


async def install_hooks(context: FeatureContext) -> FeatureBinding:
    registry = HookHandlerRegistry((*builtin_handlers(), *context.hook_handlers))
    service = HookService(context.database, context.clock, registry)
    context.lifetime.own("hooks", 0, service.close, service.stop_accepting)
    return FeatureBinding(HooksServices(service, TaskExtensionService(context.database, context.clock)))
