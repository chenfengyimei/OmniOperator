"""Install the shared owner Web and Router capability service."""

from __future__ import annotations

from ...application.body_runtime import BodyRuntime
from ...application.capabilities import RunCapabilityProvider
from ...application.omniweave import OmniWeaveService
from ...application.watchdog import Watchdog
from . import FeatureBinding, KernelFeatureContext


async def install_omniweave(context: KernelFeatureContext) -> FeatureBinding:
    # The body feature installs before omniweave; the runtime joins the worker plan
    # vocabulary only when its body pipelines are actually present.
    body = context.base.services.get("body")
    service = OmniWeaveService(
        context.omniweave_mode,
        context.base.database,
        context.notify_run,
        context.base.objects,
        context.cancel_run,
        context.worker_tool_specs,
        body=body if isinstance(body, BodyRuntime) else None,
        watchdog=Watchdog(context.base.database),
        checkouts=context.worker_checkouts,
    )
    return FeatureBinding(
        service,
        run_provider=RunCapabilityProvider("omniweave", service, lambda _: True),
        start=service.start_watchdog,
    )
