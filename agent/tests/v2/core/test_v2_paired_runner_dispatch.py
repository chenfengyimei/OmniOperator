"""Paired-runner dispatch through the V2 kernel: approvals, receipts, baselines and reconnection."""

from __future__ import annotations

import asyncio
import json
import sys
import uuid

from omni_test_support.v2.paired_runner import (
    SECRET_CANARY,
    InMemorySecrets,
    LoopbackExecutor,
    LossyTransport,
    make_repo,
)
from omni_test_support.v2.v2_configuration_helpers import model_instance

from omni.adapters.paired_runner.transport import HttpPairedRunnerTransport
from omni.adapters.persistence.sqlite_access import sqlite_connection
from omni.composition.instance import open_instance
from omni.domain.contracts import Invocation, ModelReply

REFERENCE = "paired-runner/tower-1"
COUNTER = "README.md"


class ScriptedModel:
    def __init__(self, *replies: ModelReply) -> None:
        self.replies = list(replies)
        self.tool_names: list[set[str]] = []

    async def complete(self, messages, tools, settings):
        self.tool_names.append({tool.name for tool in tools})
        # Background review turns run with a different tool surface; they must not consume
        # a queued foreground invocation or the next turn would silently skip it.
        if self.replies and any(tool.name == "remote_runner_execute" for tool in tools):
            return self.replies.pop(0)
        return ModelReply("finished", cost_micro=0)


def remote_call(arguments: dict) -> ModelReply:
    return ModelReply(
        "",
        (Invocation(str(uuid.uuid4()), "remote_runner_execute", arguments),),
        cost_micro=0,
    )


class Harness:
    def __init__(self, tmp_path, executor, instance, agent, service, model):
        self.tmp_path = tmp_path
        self.executor = executor
        self.instance = instance
        self.agent = agent
        self.service = service
        self.model = model
        self.repo = executor.repo

    def rows(self, query: str, args: tuple = ()):
        with sqlite_connection(self.tmp_path / "home" / "data" / "omni.db") as connection:
            return connection.execute(query, args).fetchall()

    def counter(self) -> str:
        path = self.repo / COUNTER
        return path.read_text(encoding="utf-8") if path.exists() else ""

    async def pair(self):
        return await self.service.pair(
            self.agent,
            {
                "machine_id": "tower-1",
                "name": "Tower",
                "endpoint": self.executor.endpoint,
                "credential_reference": REFERENCE,
            },
        )

    async def run_tool(self, arguments: dict) -> tuple[dict, dict]:
        self.model.replies.append(remote_call(arguments))
        receipt = await self.instance.application.submit_turn(
            self.agent, None, "rr-" + str(uuid.uuid4()), "run the paired check"
        )
        run_id = receipt["run_id"]
        try:
            async with asyncio.timeout(30):
                while True:
                    approvals = await self.instance.application.approvals(self.agent)
                    if approvals:
                        break
                    await asyncio.sleep(0.01)
        except TimeoutError:
            run = await self.instance.application.get_run(self.agent, run_id)
            actions = await self.instance.application.query("actions", self.agent, run_id=run_id)
            raise AssertionError(
                json.dumps(
                    {
                        "run": run.get("state"),
                        "error": run.get("error_code"),
                        "actions": len(actions),
                        "approvals": await self.instance.application.approvals(self.agent),
                        "replies_left": len(self.model.replies),
                        "model_calls": len(self.model.tool_names),
                        "last_tools": sorted(self.model.tool_names[-1])[:5] if self.model.tool_names else [],
                    },
                    default=str,
                )
            ) from None
        approval = approvals[0]
        await self.instance.application.approve(self.agent, approval["id"], True, approval["policy_revision"])
        async with asyncio.timeout(60):
            while True:
                run = await self.instance.application.get_run(self.agent, run_id)
                if run["state"] in {"succeeded", "failed", "cancelled", "interrupted"}:
                    break
                await asyncio.sleep(0.01)
        async with asyncio.timeout(30):
            while self.instance.application.health()["active_runs"]:
                await asyncio.sleep(0.01)
        actions = await self.instance.application.query("actions", self.agent, run_id=run_id)
        return run, actions[0]

    async def close(self):
        await self.instance.close()
        await asyncio.to_thread(self.executor.stop)


async def harness(tmp_path, *, transport=None, model=None) -> Harness:
    repo, _head = make_repo(tmp_path)
    executor = LoopbackExecutor(tmp_path, repo)
    await asyncio.to_thread(executor.start)
    backend = InMemorySecrets()
    scripted = model or ScriptedModel()
    instance = await open_instance(
        tmp_path / "home",
        model=scripted,
        credential_backend=backend,
        paired_runner_transport=transport,
    )
    agent = (await instance.application.query("agents", ""))[0]["id"]
    await model_instance(instance, agent)
    await instance.credentials.register(REFERENCE)
    await instance.credentials.change(REFERENCE, SECRET_CANARY)
    service = instance.feature_services["paired-runner"]
    h = Harness(tmp_path, executor, instance, agent, service, scripted)
    await h.pair()
    return h


def check_arguments(argv: list[str]) -> dict:
    return {
        "runner_id": "tower-1",
        "repo_key": "demo",
        "operation": "repo_check",
        "arguments": {"argv": argv, "timeout_s": 30},
    }


def count_execution() -> list[str]:
    return [
        sys.executable,
        "-c",
        "open('README.md', 'a', encoding='utf-8').write('checked\\n')",
    ]


def test_dispatch_runs_approved_check_and_returns_fingerprinted_artifacts(tmp_path):
    async def scenario():
        h = await harness(tmp_path)
        try:
            run, action = await h.run_tool(check_arguments(count_execution()))
            assert run["state"] == "succeeded", json.dumps(action.get("result"), default=str)
            assert action["state"] == "ok" and action["effect"] == "applied", json.dumps(action, default=str)
            assert h.counter().count("checked") == 1
            dispatch = (await h.service.dispatches(h.agent, run["id"]))[0]
            assert dispatch["operation"] == "repo_check"
            assert dispatch["state"] == "succeeded"
            assert dispatch["machine_id"] == "tower-1"
            assert dispatch["receipt_sha256"] and dispatch["receipt"]["receipt_sha256"] == dispatch["receipt_sha256"]
            assert dispatch["request_sha256"] == dispatch["receipt"]["request_sha256"]
            assert dispatch["baseline"]["head"] and dispatch["baseline"]["branch"]
            artifacts = dispatch["artifacts"]
            assert [artifact["name"] for artifact in artifacts] == ["patch"]
            import hashlib

            assert hashlib.sha256(artifacts[0]["text"].encode()).hexdigest() == artifacts[0]["sha256"]
            report = await h.service.run_report(h.agent, run["id"])
            assert report["unresolved"] == 0
            # The action receipt carries the dispatch identity and the artifact fingerprints
            # while the host-managed secret never crosses into the model-facing result.
            assert dispatch["dispatch_id"] in json.dumps(action["result"]["data"])
            assert SECRET_CANARY not in json.dumps(action["result"])
            assert SECRET_CANARY not in json.dumps(await h.service.machines(h.agent))
        finally:
            await h.close()

    asyncio.run(scenario())


def test_lost_response_recovers_the_original_receipt_without_repeating_the_write(tmp_path):
    async def scenario():
        transport = LossyTransport(HttpPairedRunnerTransport(), mode="after", drops=1)
        h = await harness(tmp_path, transport=transport)
        try:
            run, action = await h.run_tool(check_arguments(count_execution()))
            assert run["state"] == "succeeded", json.dumps(action.get("result"), default=str)
            assert action["state"] == "ok" and action["effect"] == "applied", json.dumps(action, default=str)
            assert h.counter().count("checked") == 1
            assert len(transport.dispatches) == 1
            assert transport.status_queries
            dispatch = (await h.service.dispatches(h.agent, run["id"]))[0]
            assert dispatch["state"] == "succeeded"
            assert dispatch["reconciled_at"] is not None
        finally:
            await h.close()

    asyncio.run(scenario())


def test_lost_before_delivery_retries_the_same_envelope_after_not_seen(tmp_path):
    async def scenario():
        transport = LossyTransport(HttpPairedRunnerTransport(), mode="before", drops=1)
        h = await harness(tmp_path, transport=transport)
        try:
            run, _action = await h.run_tool(check_arguments(count_execution()))
            assert run["state"] == "succeeded", json.dumps(action.get("result"), default=str)
            assert h.counter().count("checked") == 1
            assert len(transport.dispatches) == 2
            first, second = transport.dispatches
            assert first["request_id"] == second["request_id"]
            assert first["action_id"] == second["action_id"]
            assert first["request_sha256"] == second["request_sha256"]
            dispatch = (await h.service.dispatches(h.agent, run["id"]))[0]
            assert dispatch["state"] == "succeeded"
            assert dispatch["attempts"] == 2
        finally:
            await h.close()

    asyncio.run(scenario())


def test_unprovable_outcome_enters_review_and_owner_reconcile_collects_the_receipt(tmp_path):
    async def scenario():
        transport = LossyTransport(HttpPairedRunnerTransport(), mode="after", drops=1, status_drops=1)
        h = await harness(tmp_path, transport=transport)
        try:
            run, action = await h.run_tool(check_arguments(count_execution()))
            assert action["state"] == "unknown" and action["effect"] == "unknown"
            assert run["state"] == "failed", run
            assert h.counter().count("checked") == 1
            dispatch = (await h.service.dispatches(h.agent, run["id"]))[0]
            assert dispatch["state"] == "unknown"
            assert len(transport.dispatches) == 1
            # The owner reconciliation asks the original action and recovers the receipt;
            # it never dispatches a second external write.
            reconciled = await h.service.reconcile(h.agent, dispatch["dispatch_id"])
            assert reconciled["state"] == "succeeded", json.dumps(reconciled, default=str)
            assert reconciled["receipt_sha256"]
            assert reconciled["reconciled_at"] is not None
            assert h.counter().count("checked") == 1
            assert len(transport.dispatches) == 1
            assert h.rows("SELECT state FROM actions WHERE state='unknown'")
            assert not h.rows("SELECT state FROM actions WHERE run_id=? AND state='ok'", (run["id"],))
        finally:
            await h.close()

    asyncio.run(scenario())


def test_apply_patch_verifies_the_repository_baseline_before_writing(tmp_path):
    async def scenario():
        h = await harness(tmp_path)
        try:
            from omni_test_support.v2.paired_runner import git

            head = git(h.repo, "rev-parse", "HEAD")
            patch = (
                "diff --git a/README.md b/README.md\n"
                "--- a/README.md\n"
                "+++ b/README.md\n"
                "@@ -1 +1,2 @@\n"
                " initial\n"
                "+paired patch\n"
            )
            first = {
                "runner_id": "tower-1",
                "repo_key": "demo",
                "operation": "repo_apply_patch",
                "arguments": {
                    "patch": patch,
                    "expected_baseline": head,
                    "paths": ["README.md"],
                },
            }
            run, action = await h.run_tool(first)
            assert run["state"] == "succeeded", json.dumps(action.get("result"), default=str)
            assert action["state"] == "ok" and action["effect"] == "applied", json.dumps(action, default=str)
            assert "paired patch" in (h.repo / "README.md").read_text(encoding="utf-8")
            dispatch = (await h.service.dispatches(h.agent, run["id"]))[0]
            assert dispatch["state"] == "succeeded"
            assert dispatch["baseline"]["head"] == head
            assert dispatch["receipt"]["result"]["changed_files"] == ["README.md"]
            # Commit the applied patch so the repository baseline actually moves.
            git(h.repo, "add", ".")
            git(h.repo, "commit", "-q", "-m", "paired patch")
            # A second patch against the now-stale baseline is refused before any write.
            second = {
                "runner_id": "tower-1",
                "repo_key": "demo",
                "operation": "repo_apply_patch",
                "arguments": {
                    "patch": patch,
                    "expected_baseline": head,
                    "paths": ["README.md"],
                },
            }
            run2, action2 = await h.run_tool(second)
            assert action2["state"] == "error" and action2["effect"] == "none"
            assert action2["result"]["error_code"] == "repo_baseline_changed"
            assert (h.repo / "README.md").read_text(encoding="utf-8").count("paired patch") == 1
            assert run2["state"] == "succeeded"
            dispatch2 = (await h.service.dispatches(h.agent, run2["id"]))[0]
            assert dispatch2["state"] == "failed" and dispatch2["error_code"] == "repo_baseline_changed"
        finally:
            await h.close()

    asyncio.run(scenario())


def test_duplicate_replay_after_an_executor_restart_never_repeats_the_write(tmp_path):
    async def scenario():
        h = await harness(tmp_path)
        try:
            run, _action = await h.run_tool(check_arguments(count_execution()))
            assert run["state"] == "succeeded"
            assert h.counter().count("checked") == 1
            dispatch = (await h.service.dispatches(h.agent, run["id"]))[0]
            [(stored,)] = h.rows("SELECT request FROM paired_runner_dispatches WHERE id=?", (dispatch["dispatch_id"],))
            envelope = json.loads(stored) if isinstance(stored, str) else stored
            assert isinstance(envelope, dict) and envelope["request_id"] == dispatch["dispatch_id"]
            await asyncio.to_thread(h.executor.restart)
            status, replayed = await asyncio.to_thread(h.executor.post, "/v1/dispatch", envelope)
            assert status == 200
            assert replayed["receipt_sha256"] == dispatch["receipt_sha256"]
            assert h.counter().count("checked") == 1
            tampered = dict(envelope)
            tampered["arguments"] = {**envelope["arguments"], "timeout_s": 5}
            from omni.domain.paired_runner import digest, operation_arguments, sign

            normalized = operation_arguments(str(tampered["operation"]), tampered["arguments"])
            tampered = {
                **tampered,
                "request_sha256": digest(
                    {
                        "operation": tampered["operation"],
                        "repo_key": tampered["repo_key"],
                        "arguments": normalized,
                    }
                ),
            }
            tampered = {**tampered, "signature": sign(SECRET_CANARY, tampered)}
            status, conflict = await asyncio.to_thread(h.executor.post, "/v1/dispatch", tampered)
            assert status == 409
            assert conflict["error_code"] == "idempotency_conflict"
            assert h.counter().count("checked") == 1
        finally:
            await h.close()

    asyncio.run(scenario())


def test_revoked_machine_refuses_new_dispatch_and_unknown_actions_are_queryable(tmp_path):
    async def scenario():
        h = await harness(tmp_path)
        try:
            await h.service.revoke(h.agent, "tower-1")
            run, action = await h.run_tool(check_arguments(count_execution()))
            assert action["state"] == "denied" and action["effect"] == "none"
            assert action["result"]["error_code"] == "paired_runner_machine_unavailable"
            assert "checked" not in h.counter()
            assert await h.service.dispatches(h.agent, run["id"]) == []
        finally:
            await h.close()

    asyncio.run(scenario())
