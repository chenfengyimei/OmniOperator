"""Architecture audit tests (offline helpers; committed audit runs via --check)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "architecture_audit.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("architecture_audit", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["architecture_audit"] = module
    spec.loader.exec_module(module)
    return module


architecture_audit = _load_module()


def _canonical(cycles: list[list[str]]) -> set[tuple[str, ...]]:
    return {architecture_audit._cycle_key(cycle) for cycle in cycles}


def test_find_cycles_detects_and_normalizes() -> None:
    imports = {"a": ["b"], "b": ["c"], "c": ["a", "d"], "d": []}
    cycles = architecture_audit.find_cycles(imports)
    assert len(cycles) == 1
    assert set(cycles[0]) == {"a", "b", "c"}
    # rotated/shifted definitions normalize to the same canonical key
    rotated = architecture_audit.find_cycles({"b": ["c"], "c": ["a"], "a": ["b"]})
    assert _canonical(rotated) == _canonical(cycles)


def test_compare_rejects_new_cycle_only() -> None:
    baseline = {"cycles": [["a", "b", "a"]]}
    stable = {"cycles": [["b", "a", "b"]]}
    assert architecture_audit.compare(stable, baseline) == []
    new = {"cycles": [["x", "y", "x"]]}
    errors = architecture_audit.compare(new, baseline)
    assert any("new import cycle" in error for error in errors)


def test_type_checking_imports_are_not_runtime_edges(tmp_path: Path) -> None:
    source = tmp_path / "m.py"
    source.write_text(
        "from typing import TYPE_CHECKING\n"
        "if TYPE_CHECKING:\n"
        "    from omni.domain.x import Y\n"
        "from omni.domain.x import Z\n",
        encoding="utf-8",
    )
    edges = architecture_audit.edges_for(source, Path("application/m.py"), {"omni.domain.x"})
    assert edges == {"omni.domain.x"}
    source.write_text(
        "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from omni.domain.x import Y\n",
        encoding="utf-8",
    )
    assert architecture_audit.edges_for(source, Path("application/m.py"), {"omni.domain.x"}) == set()


def test_committed_baseline_has_expected_shape() -> None:
    baseline = REPO / "docs/v/index/architecture-baseline.json"
    assert baseline.is_file(), "architecture baseline missing"
    payload = json.loads(baseline.read_text(encoding="utf-8"))
    assert payload["modules"] > 500
    assert payload["edges"] > 500
    assert isinstance(payload["cycles"], list)
    report = architecture_audit.build_report(REPO)
    assert architecture_audit.compare(report, payload) == []
