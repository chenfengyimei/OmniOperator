"""Spans export gate tests (offline; no server is started)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "spans_check.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("spans_check", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["spans_check"] = module
    spec.loader.exec_module(module)
    return module


spans_check = _load_module()


def _metrics(**overrides) -> dict:
    metrics = {
        "turn_status": 200,
        "span_count": 2,
        "names": ["agent.turn", "model.complete"],
        "canary_present": False,
        "token_present": False,
        "sample": {
            "name": "agent.turn",
            "trace_id": "a" * 32,
            "span_id": "b" * 16,
            "parent_span_id": None,
            "start_ns": 1,
            "end_ns": 2,
            "duration_ms": 0.001,
            "status": "OK",
            "attributes": {"omni.outcome": "ok"},
        },
    }
    metrics.update(overrides)
    return metrics


def test_compare_accepts_healthy_export() -> None:
    assert spans_check.compare(_metrics()) == []


def test_compare_rejects_leaks_and_bad_ids() -> None:
    bad = dict(_metrics()["sample"])
    bad["trace_id"] = "short"
    errors = spans_check.compare(
        _metrics(turn_status=503, names=[], canary_present=True, token_present=True, sample=bad)
    )
    assert any("did not reach the engine" in error for error in errors)
    assert any("agent.turn span missing" in error for error in errors)
    assert any("canary" in error for error in errors)
    assert any("token" in error for error in errors)
    assert any("32/16" in error for error in errors)


def test_committed_baseline_has_expected_shape() -> None:
    baseline = REPO / "docs/v/index/spans-baseline.json"
    assert baseline.is_file(), "spans baseline missing"
    payload = json.loads(baseline.read_text(encoding="utf-8"))
    assert payload["format"] == "omni-spans-check-1"
    assert payload["metrics"]["span_count"] > 0
    assert "agent.turn" in payload["metrics"]["names"]
    assert payload["metrics"]["canary_present"] is False
    assert payload["metrics"]["token_present"] is False
