"""Bind the OmniWeave body runtime to the registered local desktop body."""

from __future__ import annotations

from ...application.body_runtime import BodyRuntime
from ...application.desktop_services import DesktopServices
from . import FeatureBinding, FeatureContext


async def install_body(context: FeatureContext) -> FeatureBinding:
    desktop = context.services.get("desktop")
    if not isinstance(desktop, DesktopServices):
        raise RuntimeError("The body runtime requires the desktop feature to install first")
    runtime = BodyRuntime(
        context.database,
        context.platform.desktop,
        desktop,
        context.clock,
        accepting=context.accepting,
    )
    # The runtime owns no native resources; the desktop feature retains them.
    context.lifetime.own("body_runtime", 0, runtime.close, runtime.stop_accepting)
    return FeatureBinding(runtime)
