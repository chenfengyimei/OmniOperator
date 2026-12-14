"""Coverage baseline report tests (offline; no coverage run)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "coverage_report.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("coverage_report", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["coverage_report"] = module
    spec.loader.exec_module(module)
    return module


coverage_report = _load_module()


def _payload(percent: float = 42.5, statements: int = 1000) -> dict:
    return {
        "totals": {
            "percent_covered": percent,
            "covered_lines": statements - 100,
            "num_statements": statements,
            "missing_lines": 100,
        },
        "files": {
            "omni/domain/a.py": {"summary": {"missing_lines": 10, "num_statements": 100, "percent_covered": 90.0}},
            "omni/domain/b.py": {"summary": {"missing_lines": 90, "num_statements": 900, "percent_covered": 30.0}},
        },
    }


def test_summarize_reports_totals_and_top_missing() -> None:
    summary = coverage_report.summarize(_payload())
    assert summary["percent"] == 42.5
    assert summary["num_statements"] == 1000
    assert summary["files"] == 2
    assert summary["top_missing"][0]["file"] == "omni/domain/b.py"


def test_compare_accepts_stable_and_rejects_drops() -> None:
    baseline = {"percent": 42.5, "num_statements": 1000}
    assert coverage_report.compare({"percent": 42.5, "num_statements": 1000}, baseline) == []
    errors = coverage_report.compare({"percent": 30.0, "num_statements": 1000}, baseline)
    assert any("dropped" in error for error in errors)
    errors = coverage_report.compare({"percent": 42.5, "num_statements": 10}, baseline)
    assert any("statement count" in error for error in errors)


def test_committed_baseline_has_expected_shape() -> None:
    baseline = REPO / "docs/v/index/coverage-baseline.json"
    assert baseline.is_file(), "coverage baseline missing"
    payload = json.loads(baseline.read_text(encoding="utf-8"))
    assert payload["percent"] > 0
    assert payload["num_statements"] > 0
    assert len(payload["targets"]) == len(coverage_report.TARGETS)
    assert payload["source"] == "agent/src/omni"
