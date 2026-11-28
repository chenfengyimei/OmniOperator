"""Bind the OmniWeave body runtime to the registered desktop, terminal and browser bodies."""

from __future__ import annotations

from ...application.body_runtime import BodyRuntime
from ...application.browsers import BrowserActions
from ...application.desktop_services import DesktopServices
from ...application.terminal_services import TerminalServices
from . import FeatureBinding, FeatureContext


async def install_body(context: FeatureContext) -> FeatureBinding:
    desktop = context.services.get("desktop")
    terminals = context.services.get("terminals")
    browser = context.services.get("browser-actions")
    if not isinstance(desktop, DesktopServices) or not isinstance(terminals, TerminalServices):
        raise RuntimeError("The body runtime requires the desktop and terminal features to install first")
    if not isinstance(browser, BrowserActions):
        raise RuntimeError("The body runtime requires the browser feature to install first")
    runtime = BodyRuntime(
        context.database,
        context.platform.desktop,
        desktop,
        context.platform.terminal,
        terminals.terminals,
        browser,
        context.clock,
        accepting=context.accepting,
    )
    # The runtime owns no native resources; the desktop, terminal and browser
    # features retain them.
    context.lifetime.own("body_runtime", 0, runtime.close, runtime.stop_accepting)
    return FeatureBinding(runtime)
