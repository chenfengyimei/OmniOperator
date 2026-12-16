"""Injected-fixture tests for the read-only macOS candidate preflight."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[4] / "scripts" / "preflight_macos_candidate.py"
_spec = importlib.util.spec_from_file_location("preflight_macos_candidate", SCRIPT)
assert _spec is not None and _spec.loader is not None
preflight_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(preflight_module)

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="macOS candidate preflight")


def manifest_of(directory: Path, executable: Path) -> dict:
    return {
        "format": "omni-macos-helper-build-1",
        "protocol": "omni-desktop-ipc-6",
        "bundle_id": "org.omnioperator.desktophelper",
        "architectures": ["arm64"],
        "toolchain": {"swift": "fixture"},
        "dependency_lock_sha256": "0" * 64,
        "signing": "ad_hoc",
        "signature_verified": True,
        "foreground_core_tests": {"passed": 9, "sha256": "1" * 64},
        "registration_path_tests": {"passed": 8, "sha256": "2" * 64},
        "created_at": "2026-11-29T00:00:00+00:00",
        "source_files": {"Fixture.swift": "3" * 64},
        "executable_sha256": hashlib.sha256(executable.read_bytes()).hexdigest(),
        "platform_acceptance": "pending",
    }


def build_directory(tmp_path: Path) -> Path:
    import plistlib

    directory = tmp_path / "build"
    bundle = directory / "OmniOperator Desktop Helper.app"
    executable = bundle / "Contents/MacOS" / "OmniDesktopHelper"
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b"fixture helper binary")
    (bundle / "Contents/Info.plist").write_bytes(
        plistlib.dumps(
            {
                "CFBundleIdentifier": "org.omnioperator.desktophelper",
                "CFBundleExecutable": "OmniDesktopHelper",
                "CFBundleName": "OmniOperator Desktop Helper",
            }
        )
    )
    (directory / "OmniOperator Desktop Helper.app.build.json").write_text(
        json.dumps(manifest_of(directory, executable)), encoding="utf-8"
    )
    # A real ad-hoc signature so the preflight's strict verification is genuine.
    subprocess.run(
        ["/usr/bin/codesign", "--force", "--sign", "-", str(bundle)],
        capture_output=True,
        timeout=60,
        check=True,
    )
    return directory


def dependency_bundle(tmp_path: Path) -> Path:
    directory = tmp_path / "deps"
    directory.mkdir()
    rows = []
    for name, content in (("omni-1.0-py3-none-any.whl", b"wheel one"), ("lib-2.0.whl", b"wheel two")):
        (directory / name).write_bytes(content)
        rows.append({"file": name, "bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()})
    (directory / "manifest.json").write_text(
        json.dumps(
            {
                "format": "omni-dependency-bundle-1",
                "platform": "macos",
                "python": "3.12",
                "machine": "arm64",
                "wheels": rows,
            }
        ),
        encoding="utf-8",
    )
    return directory


def installation_home(tmp_path: Path, schema_version: str | None = None, wheel_sha256: str | None = None) -> Path:
    home = tmp_path / "home"
    (home / "runtime").mkdir(parents=True)
    from omni.domain.installation import make_installation

    head = preflight_module._migration_head() or "v2_0066"
    receipt = make_installation("2026-11-29T00:00:00+00:00", schema_version or head, head)
    (home / "installation.json").write_text(json.dumps(receipt), encoding="utf-8")
    (home / "runtime" / "current.json").write_text(
        json.dumps(
            {
                "format": "omni-runtime-1",
                "wheel_sha256": wheel_sha256 or "f" * 64,
                "schema_version": schema_version or head,
                "mode": "venv",
                "python_version": "3.12.16",
                "activated_at": "2026-11-29T00:00:00+00:00",
            }
        ),
        encoding="utf-8",
    )
    return home


def test_preflight_reports_ok_facts_for_a_coherent_candidate(tmp_path, monkeypatch):
    # The fixed installation location is a host prerequisite; its presence is
    # covered by the dedicated fixed-helper tests, so keep this happy path isolated.
    monkeypatch.setattr(preflight_module, "check_fixed_helper", lambda _facts: {"status": "ok", "facts": {}})
    report = preflight_module.preflight(
        build_directory(tmp_path), None, dependency_bundle(tmp_path), installation_home(tmp_path)
    )
    checks = report["checks"]
    assert checks["helper_build"]["status"] == "ok"
    assert checks["helper_build"]["facts"]["architectures"] == ["arm64"]
    assert checks["wheel"]["status"] == "missing"
    assert checks["dependency_bundle"]["status"] == "ok"
    assert checks["dependency_bundle"]["facts"]["wheel_count"] == 2
    assert checks["installation"]["status"] == "ok"
    assert checks["installation"]["facts"]["schema_aligned_with_repo"] is True
    assert checks["runtime"]["status"] == "ok"
    assert checks["runtime"]["facts"]["mode"] == "venv"
    assert report["pending"] == ["--wheel 未提供；提供候选 wheel 以登记其指纹"]


def test_preflight_aligns_the_deployed_runtime_with_the_candidate_wheel(tmp_path):
    wheel = tmp_path / "omnioperator-0.1.0-py3-none-any.whl"
    wheel.write_bytes(b"candidate wheel bytes")
    recorded = hashlib.sha256(wheel.read_bytes()).hexdigest()
    home = installation_home(tmp_path, wheel_sha256=recorded)
    report = preflight_module.preflight(None, wheel, None, home)
    runtime = report["checks"]["runtime"]
    assert runtime["status"] == "ok"
    assert runtime["facts"]["same_wheel_as_candidate"] is True

    other = tmp_path / "other.whl"
    other.write_bytes(b"a different candidate")
    report = preflight_module.preflight(None, other, None, home)
    assert report["checks"]["runtime"]["facts"]["same_wheel_as_candidate"] is False
    assert report["checks"]["runtime"]["status"] == "ok", "a different wheel is a fact, not a schema mismatch"

    stale = installation_home(tmp_path / "stale", schema_version="v2_0001", wheel_sha256=recorded)
    report = preflight_module.preflight(None, wheel, None, stale)
    assert report["checks"]["runtime"]["status"] == "mismatch"
    assert report["checks"]["runtime"]["facts"]["schema_aligned_with_repo"] is False


def test_preflight_distinguishes_mismatch_unreadable_and_missing(tmp_path):
    build = build_directory(tmp_path)
    executable = build / "OmniOperator Desktop Helper.app" / "Contents/MacOS" / "OmniDesktopHelper"
    executable.write_bytes(b"tampered binary")
    report = preflight_module.preflight(build, None, None, None)
    assert report["checks"]["helper_build"]["status"] == "mismatch"
    assert (
        report["checks"]["helper_build"]["facts"]["actual_sha256"]
        != report["checks"]["helper_build"]["facts"]["executable_sha256"]
    )

    broken = tmp_path / "broken"
    broken.mkdir()
    (broken / "OmniOperator Desktop Helper.app.build.json").write_text("{not json", encoding="utf-8")
    report = preflight_module.preflight(broken, None, None, None)
    assert report["checks"]["helper_build"]["status"] == "unreadable"

    empty = tmp_path / "empty"
    empty.mkdir()
    report = preflight_module.preflight(empty, None, None, None)
    assert report["checks"]["helper_build"]["status"] == "missing"
    assert report["checks"]["helper_build"]["status"] in report["pending"] or report["pending"]


def test_preflight_reports_permission_denial_distinctly(tmp_path):
    build = build_directory(tmp_path)
    executable = build / "OmniOperator Desktop Helper.app" / "Contents/MacOS" / "OmniDesktopHelper"
    executable.chmod(0o000)
    try:
        report = preflight_module.preflight(build, None, None, None)
    finally:
        executable.chmod(0o700)
    assert report["checks"]["helper_build"]["status"] == "denied"


def test_preflight_flags_dependency_and_installation_mismatches(tmp_path):
    deps = dependency_bundle(tmp_path)
    wheel = deps / "omni-1.0-py3-none-any.whl"
    wheel.write_bytes(b"tampered wheel")
    report = preflight_module.preflight(None, None, deps, None)
    assert report["checks"]["dependency_bundle"]["status"] == "mismatch"
    assert report["checks"]["dependency_bundle"]["facts"]["mismatched_wheel"] == wheel.name

    home = installation_home(tmp_path, schema_version="v2_0001")
    report = preflight_module.preflight(None, None, None, home)
    assert report["checks"]["installation"]["status"] == "mismatch"
    assert report["checks"]["installation"]["facts"]["schema_aligned_with_repo"] is False


def test_preflight_reports_missing_fixed_helper_with_precondition(monkeypatch, tmp_path):
    monkeypatch.setattr(preflight_module.macos_helper, "bundle_path", lambda: tmp_path / "absent" / "helper.app")
    report = preflight_module.preflight(None, None, None, None)
    assert report["checks"]["fixed_helper"]["status"] == "missing"
    assert "显式归档旧候选" in report["checks"]["fixed_helper"]["detail"]
    assert report["pending"], report


def test_preflight_reports_invalid_fixed_installation_as_mismatch(monkeypatch, tmp_path):
    root = tmp_path / "helper.app"
    (root / "Contents/MacOS").mkdir(parents=True)
    (root / "Contents/MacOS/OmniDesktopHelper").write_bytes(b"broken")
    (root.parent / "OmniOperator Desktop Helper.app.build.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(preflight_module.macos_helper, "bundle_path", lambda: root)
    report = preflight_module.preflight(None, None, None, None)
    assert report["checks"]["fixed_helper"]["status"] == "mismatch"
    assert "互证拒绝" in report["checks"]["fixed_helper"]["detail"]


def test_preflight_cli_writes_a_private_report(tmp_path):
    build = build_directory(tmp_path)
    output = tmp_path / "report" / "preflight.json"
    completed = subprocess.run(
        [sys.executable, str(Path(preflight_module.__file__)), "--build", str(build), "--output", str(output)],
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    )
    report = json.loads(completed.stdout)
    assert report["format"] == "omni-macos-preflight-1"
    assert report["platform"]["machine"] == "arm64"
    assert output.is_file()
    assert json.loads(output.read_text(encoding="utf-8"))["format"] == "omni-macos-preflight-1"
