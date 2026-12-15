"""Schema report tests (offline helpers; live check runs via --check)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "schema_report.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("schema_report", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["schema_report"] = module
    spec.loader.exec_module(module)
    return module


schema_report = _load_module()


def test_header_parser_reads_current_counts() -> None:
    text = "当前 **193 张业务表，迁移头 `v2_0075`**（以实测为准）"
    assert schema_report.data_model_header(text) == {"tables": 193, "head": "v2_0075"}
    assert schema_report.data_model_header("no header") is None


def test_audit_reports_header_and_integrity_mismatch() -> None:
    report = {
        "integrity": "corrupt",
        "head": "v2_0075",
        "tables": 193,
        "data_model_header": {"tables": 192, "head": "v2_0074"},
    }
    errors = schema_report.audit(report)
    assert any("integrity" in error for error in errors)
    assert any("DATA_MODEL tables" in error for error in errors)
    assert any("DATA_MODEL head" in error for error in errors)


def test_audit_accepts_matching_header() -> None:
    report = {
        "integrity": "ok",
        "head": "v2_0075",
        "tables": 193,
        "data_model_header": {"tables": 193, "head": "v2_0075"},
    }
    assert schema_report.audit(report) == []


def test_committed_baseline_has_expected_shape() -> None:
    baseline = REPO / "docs/v/index/schema-report.json"
    assert baseline.is_file(), "schema-report baseline missing"
    payload = json.loads(baseline.read_text(encoding="utf-8"))
    assert payload["tables"] >= 180
    assert payload["head"] == "v2_0075"
    assert payload["integrity"] == "ok"
    assert len(payload["table_names"]) == payload["tables"]
