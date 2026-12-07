"""Paired runner owner HTTP APIs against a real executor process over loopback."""

from __future__ import annotations

import json
import sys
import time
import uuid

from fastapi.testclient import TestClient
from omni_test_support.v2.paired_runner import (
    SECRET_CANARY,
    InMemorySecrets,
    LoopbackExecutor,
    LossyTransport,
    make_repo,
)

from omni.adapters.paired_runner.transport import HttpPairedRunnerTransport
from omni.composition.http import http_app
from omni.domain.contracts import Invocation, ModelReply
from omni.domain.paired_runner import pair_request_body, signed

REFERENCE = "paired-runner/tower-1"
ROTATED_REFERENCE = "paired-runner/tower-1-v2"
ROTATED_SECRET = "paired-runner-rotated-canary-9876543210"


class ScriptedModel:
    def __init__(self) -> None:
        self.replies: list[ModelReply] = []

    async def complete(self, messages, tools, settings):
        if self.replies and any(tool.name == "remote_runner_execute" for tool in tools):
            return self.replies.pop(0)
        return ModelReply("finished", cost_micro=0)


def authorize(client: TestClient, home) -> str:
    client.headers["Authorization"] = "Bearer " + (home / "run/owner.token").read_text(encoding="utf-8")
    return client.get("/api/v1/agents").json()["items"][0]["id"]


def model_base(client: TestClient, agent: str) -> str:
    base = f"/api/v1/agents/{agent}"
    settings = client.get(base + "/settings").json()
    url = base + "/configurations/" + settings["value"]["model_profile_id"]
    profile = client.get(url).json()
    response = client.put(
        url,
        json={
            "name": profile["name"],
            "enabled": True,
            "revision": profile["revision"],
            "value": {**profile["value"], "model": "fixture"},
        },
    )
    assert response.status_code == 200, response.text
    return base


def register_credential(client: TestClient, reference: str, value: str) -> None:
    response = client.post("/api/v1/credentials/register", json={"reference": reference})
    assert response.status_code == 200, response.text
    response = client.put("/api/v1/credentials", params={"reference": reference}, json={"value": value})
    assert response.status_code == 200, response.text


def pair(client: TestClient, base: str, endpoint: str, reference: str = REFERENCE) -> dict:
    response = client.post(
        base + "/paired-runner/machines",
        json={
            "machine_id": "tower-1",
            "name": "Tower",
            "endpoint": endpoint,
            "credential_reference": reference,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def run_check(client: TestClient, base: str, model: ScriptedModel, model_reply: ModelReply) -> tuple[dict, dict]:
    model.replies.append(model_reply)
    receipt = client.post(base + "/turns", json={"key": "rr-" + str(uuid.uuid4()), "message": "run paired check"})
    assert receipt.status_code == 202, receipt.text
    body = receipt.json()
    for _ in range(400):
        approvals = client.get(base + "/approvals").json()["items"]
        if approvals:
            break
        time.sleep(0.025)
    else:
        raise AssertionError("no approval appeared")
    approval = approvals[0]
    response = client.post(
        base + f"/approvals/{approval['id']}",
        json={"allowed": True, "policy_revision": approval["policy_revision"]},
    )
    assert response.status_code == 200, response.text
    for _ in range(600):
        run = client.get(base + f"/runs/{body['run_id']}")
        assert run.status_code == 200, run.text
        if run.json()["state"] in {"succeeded", "failed", "cancelled", "interrupted"}:
            return body, client.get(base + f"/runs/{body['run_id']}").json()
        time.sleep(0.025)
    raise AssertionError("run did not finish")


def check_call() -> ModelReply:
    return ModelReply(
        "",
        (
            Invocation(
                str(uuid.uuid4()),
                "remote_runner_execute",
                {
                    "runner_id": "tower-1",
                    "repo_key": "demo",
                    "operation": "repo_check",
                    "arguments": {
                        "argv": [
                            sys.executable,
                            "-c",
                            "open('README.md','a',encoding='utf-8').write('checked\\n')",
                        ],
                        "timeout_s": 30,
                    },
                },
            ),
        ),
        cost_micro=0,
    )


def counter(repo) -> int:
    return (repo / "README.md").read_text(encoding="utf-8").count("checked")


def test_owner_pairing_capability_discovery_dispatch_rotation_and_revocation(tmp_path):
    repo, _head = make_repo(tmp_path)
    executor = LoopbackExecutor(tmp_path, repo)
    executor.start()
    backend = InMemorySecrets()
    model = ScriptedModel()
    serialized: list[str] = []
    try:
        with TestClient(http_app(tmp_path / "home", model=model, credential_backend=backend)) as client:
            agent = authorize(client, tmp_path / "home")
            base = model_base(client, agent)
            register_credential(client, REFERENCE, SECRET_CANARY)

            paired = pair(client, base, executor.endpoint)
            serialized.append(json.dumps(paired))
            assert paired["state"] == "paired" and paired["pairing_epoch"] == 1
            assert paired["capabilities"]["repos"][0]["key"] == "demo"
            assert SECRET_CANARY not in serialized[-1]
            health = executor.health()
            assert health["paired"] is True and health["pairing_epoch"] == 1

            machines = client.get(base + "/paired-runner/machines")
            assert machines.status_code == 200
            serialized.append(machines.text)
            assert [row["machine_id"] for row in machines.json()["items"]] == ["tower-1"]

            refreshed = client.post(base + "/paired-runner/machines/tower-1/refresh")
            assert refreshed.status_code == 200 and refreshed.json()["refreshed"] is True

            body, run = run_check(client, base, model, check_call())
            assert run["state"] == "succeeded", run
            assert counter(repo) == 1
            report = client.get(base + f"/paired-runner/runs/{body['run_id']}")
            assert report.status_code == 200
            serialized.append(report.text)
            dispatch = report.json()["items"][0]
            assert dispatch["state"] == "succeeded" and dispatch["operation"] == "repo_check"
            assert dispatch["receipt_sha256"] and dispatch["baseline"]["head"]
            assert dispatch["artifacts"][0]["name"] == "patch"
            assert SECRET_CANARY not in report.text
            assert counter(repo) == 1

            reconcile = client.post(base + f"/paired-runner/dispatches/{dispatch['dispatch_id']}/reconcile")
            assert reconcile.status_code == 200
            assert reconcile.json()["state"] == "succeeded"
            assert counter(repo) == 1

            # Rotation keeps the machine paired but retires the old shared secret.
            register_credential(client, ROTATED_REFERENCE, ROTATED_SECRET)
            rotated = client.post(
                base + "/paired-runner/machines/tower-1/rotate",
                json={"credential_reference": ROTATED_REFERENCE},
            )
            assert rotated.status_code == 200, rotated.text
            rotated_body = rotated.json()
            serialized.append(rotated.text)
            assert rotated_body["credential_generation"] == 2
            assert rotated_body["credential_reference"] == ROTATED_REFERENCE
            assert SECRET_CANARY not in rotated.text and ROTATED_SECRET not in rotated.text
            health = executor.health()
            assert health["paired"] is True and health["pairing_epoch"] == rotated_body["pairing_epoch"]
            stale = signed(
                SECRET_CANARY,
                pair_request_body(
                    "tower-1",
                    "control-identity-not-used",
                    "a" * 32,
                    int(rotated_body["pairing_epoch"]),
                    "2026-12-07T00:00:00+00:00",
                    "b" * 16,
                ),
            )
            status, payload = executor.post("/v1/pair", stale)
            assert status == 401 and payload["error_code"] == "paired_runner_unauthenticated"

            # A dispatch after rotation proves the new generation is the live credential.
            _body, second_run = run_check(client, base, model, check_call())
            assert second_run["state"] == "succeeded"
            assert counter(repo) == 2

            disconnected = client.post(base + "/paired-runner/machines/tower-1/disconnect")
            assert disconnected.status_code == 200
            assert disconnected.json()["state"] == "disconnected"
            assert executor.health()["paired"] is False
            reconnected = pair(client, base, executor.endpoint, ROTATED_REFERENCE)
            assert reconnected["state"] == "paired"
            assert reconnected["pairing_epoch"] == rotated_body["pairing_epoch"] + 2
            assert executor.health()["paired"] is True

            revoked = client.post(base + "/paired-runner/machines/tower-1/revoke")
            assert revoked.status_code == 200
            assert revoked.json()["state"] == "revoked"
            assert ROTATED_REFERENCE not in backend.values
            assert executor.health()["paired"] is False
            denied, denied_run = run_check(client, base, model, check_call())
            assert counter(repo) == 2
            assert client.get(base + f"/paired-runner/runs/{denied['run_id']}").json()["items"] == []
            assert denied_run["state"] in {"succeeded", "failed"}

            removed = client.delete(base + "/paired-runner/machines/tower-1")
            assert removed.status_code == 204
            assert client.get(base + "/paired-runner/machines").json()["items"] == []
            assert SECRET_CANARY not in "".join(serialized)
    finally:
        executor.stop()


def test_lost_response_is_reconciled_through_the_owner_api_without_repeating_the_write(tmp_path):
    repo, _head = make_repo(tmp_path)
    executor = LoopbackExecutor(tmp_path, repo)
    executor.start()
    transport = LossyTransport(HttpPairedRunnerTransport(), mode="after", drops=1)
    model = ScriptedModel()
    try:
        with TestClient(
            http_app(
                tmp_path / "home",
                model=model,
                credential_backend=InMemorySecrets(),
                paired_runner_transport=transport,
            )
        ) as client:
            agent = authorize(client, tmp_path / "home")
            base = model_base(client, agent)
            register_credential(client, REFERENCE, SECRET_CANARY)
            pair(client, base, executor.endpoint)
            body, run = run_check(client, base, model, check_call())
            assert counter(repo) == 1
            assert len(transport.dispatches) == 1
            assert transport.status_queries
            assert run["state"] in {"succeeded", "failed"}
            report = client.get(base + f"/paired-runner/runs/{body['run_id']}").json()
            dispatch = report["items"][0]
            assert dispatch["state"] == "succeeded"
            assert dispatch["reconciled_at"] is not None
            assert counter(repo) == 1

            page = client.get(base + "/paired-runner/dispatches", params={"limit": 10})
            assert page.status_code == 200 and page.json()["items"]
            assert page.json()["items"][0]["dispatch_id"] == dispatch["dispatch_id"]
    finally:
        executor.stop()
