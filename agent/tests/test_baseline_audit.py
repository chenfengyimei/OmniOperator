"""Baseline audit tests (offline helpers; live check runs via --check)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "baseline_audit.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("baseline_audit", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["baseline_audit"] = module
    spec.loader.exec_module(module)
    return module


baseline_audit = _load_module()


def test_compare_project_detects_stale_sha_and_counts() -> None:
    stored = {
        "source_sha256": "a" * 64,
        "modules": [1],
        "files": [1, 2],
        "endpoints": [1],
        "declared_tools": [1],
    }
    fresh = {
        "source_sha256": "b" * 64,
        "modules": [1],
        "files": [1],
        "endpoints": [1, 2],
        "declared_tools": [1],
    }
    errors = baseline_audit.compare_project(stored, fresh)
    assert any("source_sha256" in error for error in errors)
    assert any("files count" in error for error in errors)
    assert any("endpoints count" in error for error in errors)


def test_compare_project_accepts_matching() -> None:
    payload = {
        "source_sha256": "c" * 64,
        "modules": [1],
        "files": [1],
        "endpoints": [1],
        "declared_tools": [1],
    }
    assert baseline_audit.compare_project(payload, dict(payload)) == []


def test_collect_commits_finds_nested_source_commit() -> None:
    head = "a" * 40
    payload = {"metrics": {"source_commit": head}, "other": {"commit": "b" * 40}}
    commits = baseline_audit.collect_commits(payload)
    assert commits["metrics.source_commit"] == [head]
    assert commits["other.commit"] == ["b" * 40]


def test_committed_project_index_matches_source() -> None:
    result = baseline_audit.audit(REPO)
    assert result["errors"] == []
