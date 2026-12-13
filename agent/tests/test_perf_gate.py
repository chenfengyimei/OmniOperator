"""Performance gate threshold tests (offline; no server is started)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "perf_gate.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("perf_gate", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["perf_gate"] = module
    spec.loader.exec_module(module)
    return module


perf_gate = _load_module()


def _metrics(**overrides) -> dict:
    metrics = {
        "process_ready_ms": 2000,
        "health_p95_ms": 20,
        "workweb_first_byte_p95_ms": 40,
        "rss_mb": 150,
        "handles": 400,
        "graceful_stop_ms": 250,
        "mixed_200": {"requests": 200, "errors": 0, "server_errors": 0},
        "port_released": True,
    }
    metrics.update(overrides)
    return metrics


def test_percentile_handles_empty_and_edges() -> None:
    assert perf_gate.percentile([], 0.95) == 0.0
    assert perf_gate.percentile([1.0], 0.95) == 1.0
    assert perf_gate.percentile([1.0, 2.0, 3.0, 4.0], 0.5) == 3.0
    assert perf_gate.percentile([1.0, 2.0, 3.0, 4.0], 0.0) == 1.0
    assert perf_gate.percentile([1.0, 2.0, 3.0, 4.0], 1.0) == 4.0


def test_thresholds_cover_required_metrics() -> None:
    assert set(perf_gate.THRESHOLDS) == {
        "process_ready_ms",
        "health_p95_ms",
        "workweb_first_byte_p95_ms",
        "rss_mb",
        "handles",
        "graceful_stop_ms",
    }


def test_compare_accepts_metrics_within_thresholds() -> None:
    assert perf_gate.compare(_metrics(), perf_gate.THRESHOLDS) == []


def test_compare_rejects_threshold_violation() -> None:
    errors = perf_gate.compare(_metrics(process_ready_ms=99999), perf_gate.THRESHOLDS)
    assert any("process_ready_ms" in error for error in errors)


def test_compare_rejects_server_errors_and_busy_port() -> None:
    errors = perf_gate.compare(
        _metrics(mixed_200={"requests": 200, "errors": 0, "server_errors": 1}, port_released=False),
        perf_gate.THRESHOLDS,
    )
    assert any("5xx" in error for error in errors)
    assert any("port" in error for error in errors)
