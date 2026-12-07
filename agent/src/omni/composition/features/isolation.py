"""Assemble the local isolation backend and expose its capabilities through the trusted registry."""

from __future__ import annotations

import getpass
import os
import sys

from ...adapters.platform.runtime.isolation import ContainerIsolationBackend
from ...application.capabilities import Capability
from ...application.isolation import IsolationService
from ...application.ports import IsolationBackendPort
from ...domain.execution_isolation import ISOLATED_EXECUTE, ISOLATION_STATUS
from . import FeatureBinding, FeatureContext


def host_identity() -> str:
    return os.environ.get("USERNAME") or os.environ.get("USER") or getpass.getuser() or "unknown"


def isolation_backend(context: FeatureContext) -> IsolationBackendPort:
    injected = context.isolation_backend
    if injected is not None:
        return injected
    return ContainerIsolationBackend(
        platform=sys.platform,
        output_root=str(context.paths.control / "isolation"),
        instance_id=context.boot_id,
    )


async def install_isolation(context: FeatureContext) -> FeatureBinding:
    backend = isolation_backend(context)
    service = IsolationService(
        context.database,
        context.clock,
        context.ids,
        backend,
        platform=sys.platform,
        boot_id=context.boot_id,
        instance_id=context.boot_id,
        output_root=str(context.paths.control / "isolation"),
        host_identity=host_identity(),
        redact=context.redact_text or (lambda value: value),
        workspace_validator=context.workspace_validator,
    )
    context.lifetime.own("isolation", 1, service.close, service.stop_accepting)
    tools = (
        (
            Capability(ISOLATION_STATUS, service.capabilities),
            Capability(ISOLATED_EXECUTE, service.capabilities),
        )
        if context.default_tools
        else ()
    )
    return FeatureBinding(service, tools, start=service.start)
