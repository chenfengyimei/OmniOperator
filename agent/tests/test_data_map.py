"""Data-map guard tests (offline, synthetic tables)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "data_map.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("data_map", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["data_map"] = module
    spec.loader.exec_module(module)
    return module


data_map = _load_module()


def test_validate_reports_missing_and_unknown_tables() -> None:
    payload = {"tables": {"t1": {"category": "content", "sensitivity": "medium"}}}
    errors = data_map.validate(payload, {"t1", "t2"})
    assert any("unclassified" in error for error in errors)
    errors = data_map.validate(payload, set())
    assert any("unknown" in error for error in errors)


def test_validate_rejects_invalid_classification() -> None:
    payload = {"tables": {"t1": {"category": "mystery", "sensitivity": "extreme"}}}
    errors = data_map.validate(payload, {"t1"})
    assert any("sensitivity" in error for error in errors)
    assert any("category" in error for error in errors)


def test_committed_data_map_covers_every_table() -> None:
    from omni.adapters.persistence import schema

    baseline = REPO / "docs/v/index/data-map.json"
    assert baseline.is_file(), "data map missing"
    payload = json.loads(baseline.read_text(encoding="utf-8"))
    assert data_map.validate(payload, set(schema.metadata.tables)) == []
    live = data_map.build(REPO, payload)
    assert live["tables"] == payload["tables"]
