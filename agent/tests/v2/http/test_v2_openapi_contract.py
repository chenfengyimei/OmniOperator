"""V2 OpenAPI contract snapshot: path/operation surface and fingerprint.

The snapshot is intentional: adding, removing or renaming an HTTP operation
requires updating this test together with the WorkWeb API map and the
`/openapi.json` consumers. Fingerprint = sha256 of sorted ``METHOD path`` lines.
"""

from __future__ import annotations

import hashlib

from fastapi.testclient import TestClient

from omni.composition.http import http_app

PATHS = 250
OPERATIONS = 308
FINGERPRINT = "55a4964c3f84274b916d36bd1b6c9bd91c8cb2a47316f72478ac16b976eca434"
INFO_VERSION = "2.0.0-alpha"
CRITICAL_PATHS = (
    "/health/live",
    "/health/ready",
    "/api/v1/agents",
    "/api/v1/agents/{agent_id}/settings",
    "/api/v1/agents/{agent_id}/configurations",
    "/api/v1/system/metrics",
    "/api/v1/system/logs",
    "/api/v1/system/diagnostics",
    "/api/v1/agents/{agent_id}/runs/{run_id}",
    "/api/v1/agents/{agent_id}/sessions/{session_id}/messages",
)


def operation_lines(document: dict) -> list[str]:
    operations = [f"{method.upper()} {path}" for path, methods in document["paths"].items() for method in methods]
    return sorted(operations)


def test_openapi_surface_matches_the_snapshot(tmp_path) -> None:
    with TestClient(http_app(tmp_path)) as client:
        document = client.get("/openapi.json").json()
    operations = operation_lines(document)
    assert len(document["paths"]) == PATHS
    assert len(operations) == OPERATIONS
    digest = hashlib.sha256("\n".join(operations).encode("utf-8")).hexdigest()
    assert digest == FINGERPRINT, "OpenAPI surface changed; update WorkWeb API map and this snapshot"
    assert document["info"]["version"] == INFO_VERSION


def test_critical_paths_remain_registered(tmp_path) -> None:
    with TestClient(http_app(tmp_path)) as client:
        document = client.get("/openapi.json").json()
    missing = [path for path in CRITICAL_PATHS if path not in document["paths"]]
    assert missing == []
