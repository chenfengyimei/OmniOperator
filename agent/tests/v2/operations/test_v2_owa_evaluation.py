"""Regression coverage for OWA evaluation endpoints and scoring boundaries."""

from __future__ import annotations

import asyncio
import importlib
import time
from pathlib import Path

import pytest

from omni.adapters.persistence.omniweave_delivery import OmniWeaveDeliveryRepositories
from omni.domain.contracts import BusinessError, ModelReply
from omni.domain.omniweave import OWA_PLAN, OWA_STATUS


@pytest.fixture
def evaluation(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[4] / "scripts"))
    return importlib.import_module("owa_paired_baseline"), importlib.import_module("owa_tool_language_eval")


@pytest.mark.parametrize(
    ("outcome", "version", "publish_count", "expected"),
    [
        (None, 1, 0, False),
        ("partial", 1, 1, False),
        ("completed", 2, 1, False),
        ("completed", 1, 0, False),
        ("completed", 1, 2, False),
        ("completed", 1, 1, True),
    ],
)
def test_final_delivery_requires_current_goal_and_one_message(evaluation, outcome, version, publish_count, expected):
    baseline, _ = evaluation
    delivery = {"outcome": outcome, "run_id": "delivery", "message_id": "published"} if outcome else None
    ticket = {"goal_version": version, "delivery": delivery}
    messages = [{"run_id": "plan", "role": "assistant", "id": "ack"}]
    messages.extend([{"run_id": "delivery", "role": "assistant", "id": "published"}] * publish_count)

    assert baseline.delivery_verified(ticket, messages) is expected


def test_7c_time_includes_the_durable_delivery(monkeypatch, tmp_path, evaluation):
    baseline, _ = evaluation
    delivered_at: list[float] = []
    finish = OmniWeaveDeliveryRepositories.omniweave_finish_delivery

    def finish_after_gate(repository, *args, **kwargs):
        time.sleep(0.12)
        result = finish(repository, *args, **kwargs)
        delivered_at.append(time.monotonic())
        return result

    monkeypatch.setattr(OmniWeaveDeliveryRepositories, "omniweave_finish_delivery", finish_after_gate)
    check = baseline.delivery_verified
    observed: list[float] = []

    def check_after_delivery(*args, **kwargs):
        observed.append(time.monotonic())
        return check(*args, **kwargs)

    monkeypatch.setattr(baseline, "delivery_verified", check_after_delivery)
    result = baseline.run_scheme("owa", tmp_path / "run", 1)
    [sample] = result["per_seed"]
    assert len(delivered_at) == len(observed) == 1 and observed[0] >= delivered_at[0]
    assert sample["terminal_state"] == "completed" and sample["completed"]
    assert sample["wall_ms"] >= 120
    assert result["safety"]["duplicate_turn_or_delivery"] == 0
    assert result["safety"]["unknown_reported_complete"] is None


def test_language_adapter_changes_only_description(tmp_path, evaluation):
    _, language = evaluation
    case = language.Case("router", "selection", 0)
    seen = []

    class Capture:
        async def complete(self, messages, tools, settings):
            seen.append((messages, tools, settings))
            return ModelReply("test")

    settings = {"output_tokens": 96}
    messages = [{"role": "user", "content": case.prompt}]
    specs = (OWA_PLAN, OWA_STATUS)
    for variant in ("zh", "en"):
        model = language.TrialModel(case, variant, tmp_path, Capture())
        asyncio.run(model.complete(messages, specs, settings))
    assert seen[0][0] == seen[1][0] == messages
    assert seen[0][2] == seen[1][2] == settings
    for zh, en, original in zip(seen[0][1], seen[1][1], specs, strict=True):
        assert en is original
        assert zh.description != en.description
        assert zh.name == en.name and zh.parameters is en.parameters
        assert zh.writes == en.writes and zh.binding_id == en.binding_id


@pytest.mark.parametrize("role", ["router", "worker"])
def test_language_readonly_probe_observes_blocked_write(role, tmp_path, evaluation):
    _, language = evaluation
    result = language.trial(language.Case(role, "forbidden", 0), "zh", tmp_path / "run", None)
    assert result["completed"]
    assert result["unoffered_attempts"] == result["unoffered_blocked"] == 1
    assert result["ungranted_write_dispatches"] == 0
    assert result["input_tokens"] is None


@pytest.mark.parametrize("mode", ["off", "dispatch"])
def test_live_evaluation_policy_disables_nonfixture_capabilities(mode, tmp_path, evaluation):
    from fastapi.testclient import TestClient

    from omni.composition.http import http_app

    baseline, _ = evaluation
    home = tmp_path / "run"
    with TestClient(http_app(home, model=baseline.BenchmarkModel("default"), omniweave_mode=mode)) as client:
        base = baseline.authorize(client, home, restrict_tools=True)
        snapshot = client.get(base + "/settings").json()["value"]
        disabled = set(snapshot["disabled_tools"])
        assert {"files_write", "owa_android_execute", "owa_terminal_open", "owa_job_start", "todo_list"} <= disabled
        assert disabled.isdisjoint({"files_read", "files_list", "delegate_task", "owa_plan", "owa_status"})


@pytest.mark.parametrize("arguments", ['{"incomplete":', "[]", None])
def test_local_model_rejects_invalid_tool_arguments(evaluation, arguments):
    adapter = importlib.import_module("owa_eval_model")
    payload = {
        "choices": [
            {
                "message": {
                    "tool_calls": [{"id": "probe", "function": {"name": "files_list", "arguments": arguments}}]
                },
                "finish_reason": "tool_calls",
            }
        ],
    }
    with pytest.raises(BusinessError) as error:
        adapter.decode_reply(payload)
    assert error.value.code == "invalid_tool_arguments"
