"""Frontend performance gate tests (offline; no browser is launched)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "frontend_perf.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("frontend_perf", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["frontend_perf"] = module
    spec.loader.exec_module(module)
    return module


frontend_perf = _load_module()


def _metrics(**overrides) -> dict:
    metrics = {
        "load_ms": 400,
        "dom_content_loaded_ms": 380,
        "load_event_ms": 390,
        "dom_nodes": 2400,
        "heap_mb": 3.0,
        "page_errors": 0,
    }
    metrics.update(overrides)
    return metrics


def test_thresholds_cover_required_metrics() -> None:
    assert set(frontend_perf.THRESHOLDS) == {
        "load_ms",
        "dom_content_loaded_ms",
        "load_event_ms",
        "dom_nodes",
        "heap_mb",
        "page_errors",
    }


def test_compare_accepts_metrics_within_thresholds() -> None:
    assert frontend_perf.compare(_metrics(), frontend_perf.THRESHOLDS) == []


def test_compare_rejects_slow_or_erroring_page() -> None:
    errors = frontend_perf.compare(
        _metrics(load_ms=99999, dom_nodes=99999, page_errors=2),
        frontend_perf.THRESHOLDS,
    )
    assert any("load_ms" in error for error in errors)
    assert any("dom_nodes" in error for error in errors)
    assert any("page_errors" in error for error in errors)


def test_committed_baseline_has_expected_shape() -> None:
    baseline = REPO / "docs/v/index/frontend-baseline.json"
    assert baseline.is_file(), "frontend baseline missing"
    payload = json.loads(baseline.read_text(encoding="utf-8"))
    assert payload["schema"] == 1
    assert set(payload["thresholds"]) == set(frontend_perf.THRESHOLDS)
    metrics = payload["metrics"]
    for name in frontend_perf.THRESHOLDS:
        assert isinstance(metrics[name], (int, float))
    assert metrics["page_errors"] == 0
