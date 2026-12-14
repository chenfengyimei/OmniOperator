"""DR drill gate tests (offline; no CLI is spawned)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "dr_drill.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("dr_drill", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["dr_drill"] = module
    spec.loader.exec_module(module)
    return module


dr_drill = _load_module()


def _summary(**overrides) -> dict:
    summary = {
        "all_ok": True,
        "schema": "v2_0074",
        "db_sha256": "a" * 64,
        "total_seconds": 12.5,
        "corrupt_business_error": True,
        "tampered_detected": True,
    }
    summary.update(overrides)
    return summary


def test_compare_accepts_healthy_drill() -> None:
    assert dr_drill.compare(_summary()) == []


def test_compare_rejects_failures_and_slow_drill() -> None:
    errors = dr_drill.compare(
        _summary(
            all_ok=False,
            schema="",
            total_seconds=500.0,
            corrupt_business_error=False,
            tampered_detected=False,
        )
    )
    assert any("steps failed" in error for error in errors)
    assert any("missing schema" in error for error in errors)
    assert any("took" in error for error in errors)
    assert any("traceback" in error for error in errors)
    assert any("tampered" in error for error in errors)


def test_json_reads_the_last_line() -> None:
    output = 'warning\n{"ok": true}\n'
    assert dr_drill._json(output) == {"ok": True}
    assert dr_drill._json("not json") == {}


def test_committed_baseline_has_expected_shape() -> None:
    baseline = REPO / "docs/v/index/dr-baseline.json"
    assert baseline.is_file(), "DR baseline missing"
    payload = json.loads(baseline.read_text(encoding="utf-8"))
    assert payload["summary"]["all_ok"] is True
    assert payload["summary"]["schema"]
    assert payload["steps"]["corrupt_doctor"]["detected"] is True
