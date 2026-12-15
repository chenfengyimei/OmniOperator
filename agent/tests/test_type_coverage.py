"""Type-coverage inventory tests (offline)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "type_coverage.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("type_coverage", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["type_coverage"] = module
    spec.loader.exec_module(module)
    return module


type_coverage = _load_module()


def test_directory_grouping() -> None:
    assert type_coverage.directory_of("agent/src/omni/adapters/http.py") == "adapters"
    assert type_coverage.directory_of("agent/src/omni/__init__.py") == "(root)"


def test_compare_accepts_stable_and_rejects_regressions() -> None:
    baseline = {"strict_files": 522, "percent": 61.56, "v2": {"strict_files": 522, "percent": 88.3}}
    stable = {
        "strict_files": 522,
        "percent": 61.56,
        "v2": {"strict_files": 522, "percent": 88.3},
        "missing_files": [],
    }
    assert type_coverage.compare(stable, baseline) == []
    shrunk = {"strict_files": 500, "percent": 61.56, "v2": {"strict_files": 500, "percent": 88.3}, "missing_files": []}
    assert any("decreased" in error for error in type_coverage.compare(shrunk, baseline))
    dropped = {"strict_files": 522, "percent": 50.0, "v2": {"strict_files": 522, "percent": 88.3}, "missing_files": []}
    assert any("dropped" in error for error in type_coverage.compare(dropped, baseline))
    v2_dropped = {
        "strict_files": 522,
        "percent": 61.56,
        "v2": {"strict_files": 522, "percent": 80.0},
        "missing_files": [],
    }
    assert any("V2 strict coverage dropped" in error for error in type_coverage.compare(v2_dropped, baseline))
    missing = {
        "strict_files": 522,
        "percent": 61.56,
        "v2": {"strict_files": 522, "percent": 88.3},
        "missing_files": ["agent/src/omni/nope.py"],
    }
    assert any("missing files" in error for error in type_coverage.compare(missing, baseline))


def test_v2_layers_are_the_four_v2_packages() -> None:
    assert type_coverage.V2_LAYERS == ("domain", "application", "adapters", "composition")
    assert type_coverage.V2_PREFIXES == tuple(f"agent/src/omni/{layer}/" for layer in type_coverage.V2_LAYERS)


def test_committed_baseline_has_expected_shape() -> None:
    baseline = REPO / "docs/v/index/type-coverage.json"
    assert baseline.is_file(), "type-coverage baseline missing"
    payload = json.loads(baseline.read_text(encoding="utf-8"))
    assert payload["source_files"] > 800
    assert payload["strict_files"] > 500
    assert 0 < payload["percent"] < 100
    assert payload["missing_files"] == []
    v2 = payload["v2"]
    assert v2["layers"] == ["domain", "application", "adapters", "composition"]
    assert v2["source_files"] < payload["source_files"]
    assert 0 < v2["percent"] < 100
    assert 0 < v2["strict_files"] <= payload["strict_files"]
