"""Bind owner browser actions to the managed browser worker."""

from __future__ import annotations

from ...application.browsers import BrowserActions
from ...application.capabilities import Capability
from ...application.ports import BrowserWorkerPort
from ...domain.browsers import BROWSER_SPEC
from . import FeatureBinding, FeatureContext


async def install_browser(context: FeatureContext) -> FeatureBinding:
    worker = context.services.get("browser_worker")
    if not isinstance(worker, BrowserWorkerPort):
        raise RuntimeError("The browser body requires the managed browser worker to install first")
    actions = BrowserActions(context.database, worker, context.clock, context.ids, accepting=context.accepting)
    # The worker stays owned by the capability registry when builtin plugins run;
    # an injected worker is lifetime-owned by the instance assembly.
    context.lifetime.own("browser_actions", 0, actions.close, actions.stop_accepting)
    return FeatureBinding(actions, owner_tools=(Capability(BROWSER_SPEC, actions, actions.quiescent),))
