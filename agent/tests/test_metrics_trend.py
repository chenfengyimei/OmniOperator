"""Metrics trend gate tests (offline; no server is started)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "metrics_trend.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("metrics_trend", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["metrics_trend"] = module
    spec.loader.exec_module(module)
    return module


metrics_trend = _load_module()


def _samples() -> list[dict]:
    return [
        {"index": 0, "status": 200, "dropped": 0, "counters": {"request/ok": 1, "database_read/ok": 2}},
        {"index": 1, "status": 200, "dropped": 0, "counters": {"request/ok": 2, "database_read/ok": 3}},
        {"index": 2, "status": 200, "dropped": 0, "counters": {"request/ok": 3, "database_read/ok": 4}},
    ]


def test_verify_accepts_monotonic_samples() -> None:
    summary = metrics_trend._verify(_samples())
    assert summary["problems"] == []
    assert summary["monotonic"] is True
    assert summary["request_growth"] == 2


def test_verify_rejects_reset_and_dropped() -> None:
    bad = _samples()
    bad[1]["dropped"] = 1
    bad[2]["counters"]["request/ok"] = 0
    summary = metrics_trend._verify(bad)
    assert any("dropped" in problem for problem in summary["problems"])
    assert any("decreased" in problem for problem in summary["problems"])
    assert metrics_trend.compare(summary)


def test_compare_accepts_healthy_summary() -> None:
    assert metrics_trend.compare(metrics_trend._verify(_samples())) == []


def test_committed_baseline_has_expected_shape() -> None:
    baseline = REPO / "docs/v/index/metrics-trend-baseline.json"
    assert baseline.is_file(), "metrics trend baseline missing"
    payload = json.loads(baseline.read_text(encoding="utf-8"))
    assert payload["summary"]["sample_count"] >= 2
    assert payload["summary"]["monotonic"] is True
    assert payload["summary"]["request_growth"] >= 1
    assert "request/ok" in payload["summary"]["series_keys"]
