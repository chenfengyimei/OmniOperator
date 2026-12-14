"""Resource recovery gate tests (offline; no instance is started)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "resource_soak.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("resource_soak", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["resource_soak"] = module
    spec.loader.exec_module(module)
    return module


resource_soak = _load_module()


def _summary(**overrides) -> dict:
    summary = {
        "rss_growth_mb": 1.5,
        "handle_growth": 2,
        "thread_growth": 0,
        "max_ready_ms": 2600.0,
        "all_ports_released": True,
        "max_stop_ms": 400.0,
    }
    summary.update(overrides)
    return summary


def test_compare_accepts_stable_resources() -> None:
    assert resource_soak.compare(_summary()) == []


def test_compare_rejects_growth_and_busy_port() -> None:
    errors = resource_soak.compare(
        _summary(rss_growth_mb=100.0, handle_growth=50, thread_growth=20, all_ports_released=False)
    )
    assert any("RSS" in error for error in errors)
    assert any("handles" in error for error in errors)
    assert any("threads" in error for error in errors)
    assert any("port" in error for error in errors)


def test_committed_baseline_has_expected_shape() -> None:
    baseline = REPO / "docs/v/index/resource-baseline.json"
    assert baseline.is_file(), "resource baseline missing"
    payload = json.loads(baseline.read_text(encoding="utf-8"))
    assert payload["schema"] == 1
    assert len(payload["cycles"]) >= 4
    assert payload["summary"]["all_ports_released"] is True
