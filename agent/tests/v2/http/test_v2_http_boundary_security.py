"""V2 HTTP boundary negatives: cross-origin write, security headers, auth errors."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from omni.composition.http import http_app


def _owner(client: TestClient, tmp_path) -> str:
    client.headers["Authorization"] = "Bearer " + (tmp_path / "run/owner.token").read_text()
    return client.get("/api/v1/agents").json()["items"][0]["id"]


def test_cross_origin_settings_write_is_rejected_without_side_effect(tmp_path):
    with TestClient(http_app(tmp_path)) as client:
        agent = _owner(client, tmp_path)
        base = f"/api/v1/agents/{agent}"
        before = client.get(base + "/settings").json()
        body = {"revision": before["revision"], "value": before["value"]}
        for origin in ("https://evil.example", "null"):
            response = client.put(
                base + "/settings",
                json=body,
                headers={"origin": origin},
            )
            assert response.status_code == 403
            payload = response.json()["error"]
            assert payload["code"] == "origin_denied"
            uuid.UUID(payload["request_id"])
        after = client.get(base + "/settings").json()
        assert after["revision"] == before["revision"]
        assert after["value"] == before["value"]


def test_cross_origin_get_is_rejected(tmp_path):
    with TestClient(http_app(tmp_path)) as client:
        _owner(client, tmp_path)
        response = client.get("/api/v1/agents", headers={"origin": "https://evil.example"})
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "origin_denied"


def test_same_origin_request_is_allowed(tmp_path):
    with TestClient(http_app(tmp_path)) as client:
        _owner(client, tmp_path)
        response = client.get("/api/v1/agents", headers={"origin": str(client.base_url).rstrip("/")})
        assert response.status_code == 200


def test_unauthenticated_request_has_correlated_error_and_no_token_echo(tmp_path):
    with TestClient(http_app(tmp_path)) as client:
        response = client.get("/api/v1/agents")
        assert response.status_code == 401
        payload = response.json()
        assert payload["error"]["code"] == "unauthenticated"
        assert "run/owner.token" not in response.text
        assert response.headers["X-Request-ID"]


def test_security_headers_are_present_on_public_health(tmp_path):
    with TestClient(http_app(tmp_path)) as client:
        response = client.get("/health/live")
        assert response.status_code == 200
        headers = {name.lower(): value for name, value in response.headers.items()}
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["referrer-policy"] == "no-referrer"
        assert headers["cache-control"] == "no-store"
        assert "default-src 'self'" in headers["content-security-policy"]
        assert headers["x-request-id"]


def test_unknown_route_is_404_without_internal_details(tmp_path):
    with TestClient(http_app(tmp_path)) as client:
        _owner(client, tmp_path)
        response = client.get("/api/v1/not-a-route")
        assert response.status_code == 404
        assert "Traceback" not in response.text
        assert "sqlite" not in response.text.lower()
