"""HTTP transport for signed paired-runner envelopes (loopback first).

The adapter owns the socket and timeout only. Canonicalization, HMAC signing, protocol
admission and receipt validation stay in :mod:`omni.domain.paired_runner` and the
application service, so an injected test transport applies the same rules.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import cast

import httpx

from ...application.ports import Record


class HttpPairedRunnerTransport:
    def __init__(self, *, verify: bool = True, max_connections: int = 8) -> None:
        # ``trust_env=False`` keeps proxy environment variables from rerouting the
        # explicit paired endpoint; protocol v1 targets loopback origins only.
        self._client = httpx.AsyncClient(
            timeout=30.0,
            follow_redirects=False,
            trust_env=False,
            limits=httpx.Limits(max_connections=max_connections, max_keepalive_connections=max_connections),
            verify=verify,
        )

    async def request(
        self, url: str, body: Record, headers: Mapping[str, str], *, timeout_s: float
    ) -> tuple[int, Record]:
        content = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        response = await self._client.post(
            url,
            content=content,
            headers={"content-type": "application/json", **dict(headers)},
            timeout=max(0.05, min(float(timeout_s), 900.0)),
        )
        try:
            value = response.json()
            payload = cast(Record, value) if isinstance(value, dict) else {}
        except ValueError:
            payload = {}
        return response.status_code, payload

    def health(self) -> Record:
        return {"kind": "http", "closed": self._client.is_closed}

    async def close(self, timeout_s: float = 5) -> bool:
        if self._client.is_closed:
            return True
        await self._client.aclose()
        return True


__all__ = ["HttpPairedRunnerTransport"]
