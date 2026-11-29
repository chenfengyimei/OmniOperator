"""Bind the QQ listener to the run dispatcher and the shared OneBot provider."""

from __future__ import annotations

from typing import cast

from ...application.omniweave import OmniWeaveService
from ...application.qq import QQService
from . import FeatureBinding, KernelFeatureContext


async def install_qq(context: KernelFeatureContext) -> FeatureBinding:
    base = context.base
    omniweave = cast(OmniWeaveService | None, base.services.get("omniweave"))
    service = QQService(base.database, base.channels.qq, context.notify_run, omniweave=omniweave)
    base.lifetime.own("qq", 0, service.close, service.stop_accepting)
    return FeatureBinding(service, start=service.start)
