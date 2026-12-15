"""Soak archive helper tests (offline, synthetic campaign data)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "soak_archive.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("soak_archive", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["soak_archive"] = module
    spec.loader.exec_module(module)
    return module


soak_archive = _load_module()

PASSED = {
    "samples": 1440,
    "failed_samples": 0,
    "observed_seconds": 86400.0,
    "required_seconds": 86400,
    "blockers": [],
    "observational_soak_passed": True,
    "whole_v2_complete": True,
    "production_release_ready": False,
    "resource_maxima": {"main_rss_bytes": 1, "threads": 1, "descriptors": 1, "children": 0, "cleanup_pending": 0},
}


def test_summarize_requires_passed_and_no_blockers() -> None:
    assert soak_archive.summarize(PASSED)["passed"] is True
    incomplete = {**PASSED, "blockers": ["duration_below_24h"], "observational_soak_passed": False}
    assert soak_archive.summarize(incomplete)["passed"] is False
    blocked = {**PASSED, "blockers": ["failed_samples"]}
    assert soak_archive.summarize(blocked)["passed"] is False


def test_archive_receipt_marks_incomplete_without_passed_status() -> None:
    summary = soak_archive.summarize({**PASSED, "blockers": ["duration_below_24h"], "samples": 10})
    manifest = {"identity": {"instance_id": "i", "boot_id": "b", "schema_version": "v2_0075"}, "interval_s": 60}
    receipt = soak_archive.archive_receipt(summary, manifest, Path("D:/private/evidence"), "abc")
    assert receipt["passed"] is False
    assert receipt["status"] == "incomplete"
    assert "not a passed receipt" in receipt["note"]
    assert receipt["campaign"]["collector_sha256"] is None


def test_owner_waiver_requires_one_hour_and_zero_failures() -> None:
    summary = soak_archive.summarize({**PASSED, "blockers": ["duration_below_24h"], "observational_soak_passed": False})
    accepted = soak_archive.archive_receipt(
        summary, None, Path("D:/private/evidence"), "abc", owner_waiver="owner approved"
    )
    assert accepted["status"] == "owner_waived"
    assert accepted["stability_gate_satisfied"] is True
    assert accepted["passed"] is False
    assert accepted["observational_soak_passed"] is False
    assert accepted["owner_waiver"]["runtime_met"] is True
    short = soak_archive.summarize(
        {**PASSED, "observed_seconds": 3599.0, "blockers": ["duration_below_24h"], "observational_soak_passed": False}
    )
    rejected = soak_archive.archive_receipt(short, None, Path("D:/private/evidence"), "abc", owner_waiver="x")
    assert rejected["status"] == "incomplete"
    assert rejected["stability_gate_satisfied"] is False
    failed = soak_archive.summarize({**PASSED, "failed_samples": 1, "blockers": ["duration_below_24h"]})
    rejected = soak_archive.archive_receipt(failed, None, Path("D:/private/evidence"), "abc", owner_waiver="x")
    assert rejected["stability_gate_satisfied"] is False


def test_passed_receipt_carries_identity_and_summary() -> None:
    summary = soak_archive.summarize(PASSED)
    manifest = {
        "identity": {"instance_id": "i", "boot_id": "b", "schema_version": "v2_0075"},
        "collector_sha256": "c" * 64,
        "interval_s": 60,
        "created_at": "2026-12-15T03:14:55Z",
    }
    receipt = soak_archive.archive_receipt(summary, manifest, Path("D:/private/evidence"), "abc")
    assert receipt["passed"] is True
    assert receipt["status"] == "passed"
    assert receipt["candidate"]["instance_id"] == "i"
    assert receipt["campaign"]["collector_sha256"] == "c" * 64
    assert receipt["summary"]["samples"] == 1440
