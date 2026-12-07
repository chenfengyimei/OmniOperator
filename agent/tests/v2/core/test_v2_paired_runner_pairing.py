"""Owner pairing, capability discovery, disconnect/revoke and credential rotation over loopback."""

from __future__ import annotations

import asyncio
import json
import uuid

import pytest
from omni_test_support.v2.paired_runner import (
    SECRET_CANARY,
    InMemorySecrets,
    LoopbackExecutor,
    make_repo,
)

from omni.composition.instance import open_instance
from omni.domain.contracts import BusinessError, InvocationContext, ModelReply
from omni.domain.paired_runner import (
    pair_request_body,
    signed,
)

REFERENCE = "paired-runner/tower-1"
ROTATED_REFERENCE = "paired-runner/tower-1-v2"
ROTATED_SECRET = "paired-runner-rotated-canary-9876543210"


class NoModel:
    async def complete(self, messages, tools, settings):
        return ModelReply("done", cost_micro=0)


class Harness:
    def __init__(self, tmp_path, executor, instance, agent, service, backend):
        self.tmp_path = tmp_path
        self.executor = executor
        self.instance = instance
        self.agent = agent
        self.service = service
        self.backend = backend

    async def pair(self, **overrides):
        payload = {
            "machine_id": "tower-1",
            "name": "Tower",
            "endpoint": self.executor.endpoint,
            "credential_reference": REFERENCE,
        }
        payload.update(overrides)
        return await self.service.pair(self.agent, payload)

    async def close(self):
        await self.instance.close()
        await asyncio.to_thread(self.executor.stop)


async def harness(tmp_path, *, transport=None) -> Harness:
    repo, _head = make_repo(tmp_path)
    executor = LoopbackExecutor(tmp_path, repo)
    await asyncio.to_thread(executor.start)
    backend = InMemorySecrets()
    instance = await open_instance(
        tmp_path / "home",
        model=NoModel(),
        credential_backend=backend,
        paired_runner_transport=transport,
    )
    agent = (await instance.application.query("agents", ""))[0]["id"]
    await instance.credentials.register(REFERENCE)
    await instance.credentials.change(REFERENCE, SECRET_CANARY)
    service = instance.feature_services["paired-runner"]
    return Harness(tmp_path, executor, instance, agent, service, backend)


def context(agent: str) -> InvocationContext:
    return InvocationContext(agent, str(uuid.uuid4()), str(uuid.uuid4()), 1)


def test_pair_discovers_capabilities_and_returns_no_secret(tmp_path):
    async def scenario():
        h = await harness(tmp_path)
        try:
            view = await h.pair()
            assert view["state"] == "paired"
            assert view["machine_id"] == "tower-1"
            assert view["pairing_epoch"] == 1
            assert view["endpoint"] == h.executor.endpoint
            assert view["credential_reference"] == REFERENCE
            capabilities = view["capabilities"]
            assert [repo["key"] for repo in capabilities["repos"]] == ["demo"]
            assert set(capabilities["repos"][0]["operations"]) == {
                "repo_status",
                "repo_check",
                "repo_diff",
                "repo_apply_patch",
            }
            assert capabilities["isolation_tiers"] == ["trusted_host"]
            serialized = json.dumps(view)
            assert SECRET_CANARY not in serialized
            assert h.backend.values[REFERENCE] == SECRET_CANARY
            health = await asyncio.to_thread(h.executor.health)
            assert health["paired"] is True
            assert health["pairing_epoch"] == 1
            result = await h.service.invoke(
                "remote_runner_status", {}, operation_id=str(uuid.uuid4()), context=context(h.agent)
            )
            assert result.status.value == "ok"
            reference = result.data["machines"][0]
            assert reference["runner_id"] == "tower-1"
            assert "endpoint" not in reference and "credential_reference" not in reference
            assert SECRET_CANARY not in json.dumps(result.data)
            # Pairing twice is a conflict; the owner must disconnect or revoke first.
            with pytest.raises(BusinessError) as conflict:
                await h.pair()
            assert conflict.value.code == "paired_runner_already_paired"
        finally:
            await h.close()

    asyncio.run(scenario())


def test_pair_requires_a_host_managed_credential_and_an_unreachable_executor_writes_nothing(tmp_path):
    async def scenario():
        h = await harness(tmp_path)
        try:
            with pytest.raises(BusinessError) as missing:
                await h.pair(credential_reference="paired-runner/unregistered")
            assert missing.value.code == "credential_unregistered"
            # Registered but never written: the host store has no value to pair with.
            await h.instance.credentials.register("paired-runner/empty")
            with pytest.raises(BusinessError) as empty:
                await h.pair(credential_reference="paired-runner/empty")
            assert empty.value.code == "paired_runner_credential_missing"
            # Reachability failure leaves no pairing record behind.
            await asyncio.to_thread(h.executor.stop)
            with pytest.raises(BusinessError) as unreachable:
                await h.pair()
            assert unreachable.value.code == "paired_runner_unreachable"
            assert await h.service.machines(h.agent) == []
            audit = await h.instance.database.read(lambda u: u.query("audit", h.agent, limit=20))
            assert not [row for row in audit if row["kind"].startswith("paired_runner.paired")]
        finally:
            await h.close()

    asyncio.run(scenario())


def test_disconnect_reconnect_revoke_and_remove_generations(tmp_path):
    async def scenario():
        h = await harness(tmp_path)
        try:
            await h.pair()
            disconnected = await h.service.disconnect(h.agent, "tower-1")
            assert disconnected["state"] == "disconnected"
            assert disconnected["pairing_epoch"] == 2
            health = await asyncio.to_thread(h.executor.health)
            assert health["paired"] is False
            # Reconnecting is an explicit new owner action and advances the generation.
            reconnected = await h.pair()
            assert reconnected["state"] == "paired"
            assert reconnected["pairing_epoch"] == 3
            health = await asyncio.to_thread(h.executor.health)
            assert health["pairing_epoch"] == 3
            revoked = await h.service.revoke(h.agent, "tower-1")
            assert revoked["state"] == "revoked"
            assert revoked["secret_removed"] is True
            assert REFERENCE not in h.backend.values
            health = await asyncio.to_thread(h.executor.health)
            assert health["paired"] is False
            # Revocation is terminal: no re-pair until the owner removes the record.
            with pytest.raises(BusinessError) as terminal:
                await h.pair()
            assert terminal.value.code == "paired_runner_revoked"
            again = await h.service.revoke(h.agent, "tower-1")
            assert again["state"] == "revoked"
            await h.service.remove(h.agent, "tower-1")
            assert await h.service.machines(h.agent) == []
            audit = await h.instance.database.read(lambda u: u.query("audit", h.agent, limit=40))
            kinds = [row["kind"] for row in audit]
            assert "paired_runner.paired" in kinds
            assert "paired_runner.disconnected" in kinds
            assert "paired_runner.reconnected" in kinds
            assert "paired_runner.revoked" in kinds
            assert "paired_runner.removed" in kinds
        finally:
            await h.close()

    asyncio.run(scenario())


def test_credential_rotation_advances_generation_and_retires_the_old_secret(tmp_path):
    async def scenario():
        h = await harness(tmp_path)
        try:
            first = await h.pair()
            await h.instance.credentials.register(ROTATED_REFERENCE)
            await h.instance.credentials.change(ROTATED_REFERENCE, ROTATED_SECRET)
            with pytest.raises(BusinessError) as unchanged:
                await h.service.rotate(h.agent, "tower-1", {"credential_reference": REFERENCE})
            assert unchanged.value.code == "paired_runner_secret_unchanged"
            rotated = await h.service.rotate(h.agent, "tower-1", {"credential_reference": ROTATED_REFERENCE})
            assert rotated["credential_generation"] == 2
            assert rotated["pairing_epoch"] == first["pairing_epoch"] + 1
            assert rotated["credential_reference"] == ROTATED_REFERENCE
            health = await asyncio.to_thread(h.executor.health)
            assert health["paired"] is True
            assert health["pairing_epoch"] == rotated["pairing_epoch"]
            # The old generation can no longer authenticate against the executor.
            old_secret = SECRET_CANARY
            from omni.domain.paired_runner import now_text

            stale_body = signed(
                old_secret,
                pair_request_body(
                    "tower-1",
                    h.service._control_identity,
                    "a" * 32,
                    int(rotated["pairing_epoch"]),
                    now_text(),
                    "b" * 16,
                ),
            )
            status, payload = await asyncio.to_thread(h.executor.post, "/v1/pair", stale_body)
            assert status == 401
            assert payload["error_code"] == "paired_runner_unauthenticated"
            # A refresh proves the new generation still completes the mutual handshake.
            refreshed = await h.service.refresh(h.agent, "tower-1")
            assert refreshed["refreshed"] is True
            assert SECRET_CANARY not in json.dumps(rotated)
            assert ROTATED_SECRET not in json.dumps(rotated)
        finally:
            await h.close()

    asyncio.run(scenario())
