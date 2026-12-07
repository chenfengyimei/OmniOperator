"""Shared owner accessor and identity check for the extension management entry."""

from __future__ import annotations

import re
from collections.abc import Mapping

from ...application.hooks import HooksServices
from ...domain.contracts import BusinessError

_TASK_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$")


def require_hooks(services: Mapping[str, object]) -> HooksServices:
    service = services.get("hooks")
    if not isinstance(service, HooksServices):
        raise BusinessError("hooks_unavailable", "Hook service is unavailable", status=503)
    return service


def task_key_value(raw: str) -> str:
    if _TASK_KEY.fullmatch(raw) is None:
        raise BusinessError("invalid_hook_request", "A bounded task identity is required", status=422)
    return raw


__all__ = ["require_hooks", "task_key_value"]
