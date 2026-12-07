"""Bind the paired remote runner service and its signed transport to the instance."""

from __future__ import annotations

from ...adapters.paired_runner.transport import HttpPairedRunnerTransport
from ...application.capabilities import Capability
from ...application.paired_runner import (
    REMOTE_RUNNER_EXECUTE,
    REMOTE_RUNNER_STATUS,
    PairedRunnerService,
    control_identity,
)
from . import FeatureBinding, FeatureContext


async def install_paired_runner(context: FeatureContext) -> FeatureBinding:
    transport = context.paired_runner_transport
    if transport is None:
        transport = HttpPairedRunnerTransport()
    service = PairedRunnerService(
        context.database,
        context.clock,
        context.ids,
        context.secrets,
        transport,
        control_identity=control_identity(str(context.home)),
        redact=context.redact_text or (lambda value: value),
        accepting=context.accepting,
    )
    context.lifetime.own("paired_runner", 0, service.close, service.stop_accepting)
    tools = (
        (
            Capability(REMOTE_RUNNER_STATUS, service),
            Capability(REMOTE_RUNNER_EXECUTE, service),
        )
        if context.default_tools
        else ()
    )
    return FeatureBinding(service, tools, start=service.start)
