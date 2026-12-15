"""Candidate preflight tests (offline, temporary artifact fixtures)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "candidate_preflight.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("candidate_preflight", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["candidate_preflight"] = module
    spec.loader.exec_module(module)
    return module


candidate_preflight = _load_module()
SHA = "a" * 64


def _junit(failures: int = 0) -> str:
    return (
        f'<testsuites><testsuite tests="3" failures="{failures}" errors="0" skipped="0" />'
        f'<testsuite tests="2" failures="0" errors="0" skipped="1" /></testsuites>'
    )


def _release(tmp_path: Path) -> tuple[Path, dict]:
    release = tmp_path / "release"
    (release / "dependency-bundle").mkdir(parents=True)
    (release / "install-check").mkdir()
    (release / "upgrade-rehearsal").mkdir()
    (release / "segmented").mkdir()
    (release / "segmented-native").mkdir()
    wheel = release / "pkg-1.0-py3-none-any.whl"
    wheel.write_bytes(b"wheel")
    sdist = release / "pkg-1.0.tar.gz"
    sdist.write_bytes(b"sdist")
    (release / "source.json").write_text("{}", encoding="utf-8")
    manifest = release / "dependency-bundle" / "manifest.json"
    manifest.write_text("{}", encoding="utf-8")
    (release / "dependency-bundle" / "dep-1.0-py3-none-any.whl").write_bytes(b"dep")
    (release / "install-check" / "report.json").write_text(
        json.dumps({"verified": True, "wheel_sha256": candidate_preflight.sha256_file(wheel)}), encoding="utf-8"
    )
    (release / "upgrade-rehearsal" / "report.json").write_text(json.dumps({"passed": True}), encoding="utf-8")
    (release / "segmented" / "pytest-n4.xml").write_text(_junit(), encoding="utf-8")
    (release / "segmented-native" / "pytest-windows-native.xml").write_text(_junit(), encoding="utf-8")
    evidence = {
        "version": "1.0",
        "candidate": {"snapshot_sha256": candidate_preflight.sha256_file(release / "source.json")},
        "artifacts": {
            "wheel": {
                "file": wheel.name,
                "sha256": candidate_preflight.sha256_file(wheel),
                "bytes": wheel.stat().st_size,
            },
            "sdist": {
                "file": sdist.name,
                "sha256": candidate_preflight.sha256_file(sdist),
                "bytes": sdist.stat().st_size,
            },
            "dependency_bundle": {
                "manifest_sha256": candidate_preflight.sha256_file(manifest),
                "wheels": 1,
                "bytes": (release / "dependency-bundle" / "dep-1.0-py3-none-any.whl").stat().st_size,
            },
        },
    }
    return release, evidence


def test_parse_junit_sums_suites(tmp_path: Path) -> None:
    file = tmp_path / "report.xml"
    file.write_text(_junit(failures=1), encoding="utf-8")
    counts = candidate_preflight.parse_junit(file)
    assert counts == {"tests": 5, "failures": 1, "errors": 0, "skipped": 1, "passed": 3}


def test_preflight_verifies_artifacts_and_reports_blockers(tmp_path: Path) -> None:
    release, evidence = _release(tmp_path)
    result = candidate_preflight.preflight(evidence, release, None)
    assert result["ready"] is False
    names = {check["name"]: check["ok"] for check in result["checks"]}
    assert names["artifact_wheel"] is True
    assert names["artifact_sdist"] is True
    assert names["dependency_bundle"] is True
    assert names["install_check"] is True
    assert names["upgrade_rehearsal"] is True
    assert names["segmented_remaining"] is True
    assert result["blockers"] == ["desktop_replay_pending", "soak_not_provided"]


def test_preflight_detects_mismatched_wheel(tmp_path: Path) -> None:
    release, evidence = _release(tmp_path)
    (release / "pkg-1.0-py3-none-any.whl").write_bytes(b"tampered")
    result = candidate_preflight.preflight(evidence, release, None)
    wheel = next(check for check in result["checks"] if check["name"] == "artifact_wheel")
    assert wheel["ok"] is False
    assert "wheel_mismatch" in result["blockers"]


def test_waiver_state_validates_candidate_and_stability_gate() -> None:
    evidence = {"candidate": {"commit": "abc"}}
    waiver = {
        "candidate": {"commit": "abc"},
        "status": "owner_waived",
        "stability_gate_satisfied": True,
        "owner_waiver": {"accepted": True},
    }
    assert candidate_preflight.waiver_state(evidence, waiver)[0] is True
    assert candidate_preflight.waiver_state(evidence, {**waiver, "candidate": {"commit": "other"}})[0] is False
    assert candidate_preflight.waiver_state(evidence, {**waiver, "status": "incomplete"})[0] is False
    assert candidate_preflight.waiver_state(evidence, {**waiver, "stability_gate_satisfied": False})[0] is False
    assert candidate_preflight.waiver_state(evidence, {**waiver, "owner_waiver": {"accepted": False}})[0] is False
    assert candidate_preflight.waiver_state(evidence, None)[0] is False


def test_preflight_detects_non_green_segmented_report(tmp_path: Path) -> None:
    release, evidence = _release(tmp_path)
    (release / "segmented" / "pytest-n4.xml").write_text(_junit(failures=1), encoding="utf-8")
    result = candidate_preflight.preflight(evidence, release, None)
    assert "segmented_remaining_not_green" in result["blockers"]
