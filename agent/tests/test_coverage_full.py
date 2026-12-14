"""Full coverage baseline tests (offline; no long run)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "coverage_full.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("coverage_full", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["coverage_full"] = module
    spec.loader.exec_module(module)
    return module


coverage_full = _load_module()


def _payload() -> dict:
    return {
        "totals": {"percent_covered": 50.0, "num_statements": 1000, "covered_lines": 500, "missing_lines": 500},
        "files": {
            "agent/src/omni/domain/a.py": {
                "summary": {"num_statements": 100, "covered_lines": 90, "percent_covered": 90.0}
            },
            "agent/src/omni/application/b.py": {
                "summary": {"num_statements": 100, "covered_lines": 40, "percent_covered": 40.0}
            },
            "agent/src/omni/adapters/c.py": {
                "summary": {"num_statements": 800, "covered_lines": 370, "percent_covered": 46.25}
            },
        },
    }


def test_summarize_splits_overall_and_core() -> None:
    summary = coverage_full.summarize(_payload())
    assert summary["overall"]["percent"] == 50.0
    assert summary["core"]["files"] == 2
    assert summary["core"]["num_statements"] == 200
    assert summary["core"]["percent"] == 65.0


def test_compare_accepts_stable_and_rejects_drops() -> None:
    baseline = {"overall": {"percent": 50.0}, "core": {"percent": 65.0}}
    assert coverage_full.compare({"overall": {"percent": 50.0}, "core": {"percent": 65.0}}, baseline) == []
    errors = coverage_full.compare({"overall": {"percent": 40.0}, "core": {"percent": 60.0}}, baseline)
    assert any("overall coverage dropped" in error for error in errors)
    assert any("core coverage dropped" in error for error in errors)


def test_core_prefixes_are_explicit() -> None:
    assert coverage_full.CORE_PREFIXES == (
        "agent/src/omni/domain/",
        "agent/src/omni/application/",
        "agent/src/omni/core/",
    )
