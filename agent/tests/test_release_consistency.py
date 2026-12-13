"""Release registry consistency gate tests (offline)."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import zipfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "check_release_consistency.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("check_release_consistency", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_release_consistency"] = module
    spec.loader.exec_module(module)
    return module


consistency = _load_module()


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_release_dir(root: Path, version: str = "9.9.9") -> Path:
    directory = root / "temp" / "release" / f"v{version}"
    directory.mkdir(parents=True)
    wheel = directory / f"omnioperator-{version}-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr(
            f"omnioperator-{version}.dist-info/METADATA",
            f"Metadata-Version: 2.5\nName: omnioperator\nVersion: {version}\n",
        )
    (directory / f"omnioperator-{version}.tar.gz").write_bytes(b"sdist")
    (directory / "dependencies").mkdir()
    (directory / "dependencies" / "manifest.json").write_bytes(b'{"format":"test"}')
    (directory / "package-evidence.json").write_bytes(b'{"assets": 1}')
    sums = directory / "SHA256SUMS"
    sums.write_text(
        f"{_sha256(wheel)} *{wheel.name}\n"
        f"{_sha256(directory / f'omnioperator-{version}.tar.gz')} *omnioperator-{version}.tar.gz\n",
        encoding="utf-8",
    )
    return directory


def _release(version: str = "9.9.9") -> dict:
    wheel = f"omnioperator-{version}-py3-none-any.whl"
    sdist = f"omnioperator-{version}.tar.gz"
    return {
        "version": version,
        "tag": f"v{version}",
        "artifacts": {
            "wheel": {"file": wheel, "sha256": ""},
            "sdist": {"file": sdist, "sha256": ""},
            "dependencies_manifest": {"file": "dependencies/manifest.json", "sha256": ""},
            "package_evidence": {"file": "package-evidence.json", "sha256": ""},
            "sha256sums": {"file": "SHA256SUMS", "sha256": ""},
        },
    }


def _fill_hashes(release: dict, directory: Path) -> None:
    for name, artifact in release["artifacts"].items():
        path = directory / artifact["file"]
        artifact["sha256"] = _sha256(path)
        if name in {"wheel", "sdist", "dependencies_manifest"}:
            artifact["bytes"] = path.stat().st_size


def test_current_repository_release_registry_is_consistent() -> None:
    assert consistency.main([]) == 0


def test_release_artifacts_hash_mismatch_is_rejected(tmp_path: Path) -> None:
    directory = _write_release_dir(tmp_path)
    release = _release()
    _fill_hashes(release, directory)
    consistency.check_artifacts(tmp_path, release, directory)
    release["artifacts"]["wheel"]["sha256"] = "0" * 64
    with pytest.raises(consistency.CheckError, match="wheel"):
        consistency.check_artifacts(tmp_path, release, directory)


def test_missing_release_artifacts_are_reported_as_warning(tmp_path: Path) -> None:
    release = _release()
    warnings = consistency.check_artifacts(tmp_path, release, tmp_path / "missing")
    assert warnings and "skipped" in warnings[0]


def test_changelog_heading_is_required(tmp_path: Path) -> None:
    (tmp_path / "CHANGELOG.md").write_text("# Changelog\n\n## [0.0.1]\n", encoding="utf-8")
    with pytest.raises(consistency.CheckError, match="CHANGELOG"):
        consistency.check_changelog(tmp_path, {"version": "1.2.3"})


def test_readme_and_status_must_mention_version(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("release 1.2.3\n", encoding="utf-8")
    consistency.check_readme(tmp_path, {"version": "1.2.3"})
    (tmp_path / "README.md").write_text("no version here\n", encoding="utf-8")
    with pytest.raises(consistency.CheckError, match="README"):
        consistency.check_readme(tmp_path, {"version": "1.2.3"})
    (tmp_path / "docs" / "v").mkdir(parents=True)
    (tmp_path / "docs" / "v" / "STATUS.md").write_text("release 1.2.3\n", encoding="utf-8")
    consistency.check_status(tmp_path, {"version": "1.2.3"})


def test_duplicate_versions_are_rejected(tmp_path: Path) -> None:
    registry = {
        "schema": 1,
        "releases": [
            {"version": "1.0.0", "tag": "v1.0.0"},
            {"version": "1.0.0", "tag": "v1.0.1"},
        ],
    }
    (tmp_path / "docs" / "v").mkdir(parents=True)
    (tmp_path / "docs" / "v" / "releases.json").write_text(json.dumps(registry), encoding="utf-8")
    with pytest.raises(consistency.CheckError, match="duplicate release version"):
        consistency.load_registry(tmp_path)


def test_evidence_must_match_registry_commit_and_hashes(tmp_path: Path) -> None:
    directory = _write_release_dir(tmp_path)
    release = _release()
    _fill_hashes(release, directory)
    release.update({"commit": "a" * 40, "tree": "b" * 40, "evidence": "evidence/release-9.9.9.json"})
    evidence = {
        "version": "9.9.9",
        "git": {"commit": "a" * 40, "tag": {"name": "v9.9.9", "object": "c" * 40}},
        "artifacts": {
            "wheel": {
                "file": release["artifacts"]["wheel"]["file"],
                "sha256": release["artifacts"]["wheel"]["sha256"],
                "bytes": release["artifacts"]["wheel"]["bytes"],
            },
            "sdist": {
                "file": release["artifacts"]["sdist"]["file"],
                "sha256": release["artifacts"]["sdist"]["sha256"],
                "bytes": release["artifacts"]["sdist"]["bytes"],
            },
            "dependency_bundle": {
                "file": release["artifacts"]["dependencies_manifest"]["file"],
                "sha256": release["artifacts"]["dependencies_manifest"]["sha256"],
                "bytes": release["artifacts"]["dependencies_manifest"]["bytes"],
            },
            "package_evidence": {
                "file": release["artifacts"]["package_evidence"]["file"],
                "sha256": release["artifacts"]["package_evidence"]["sha256"],
            },
            "sha256sums": {
                "file": release["artifacts"]["sha256sums"]["file"],
                "sha256": release["artifacts"]["sha256sums"]["sha256"],
            },
        },
    }
    (tmp_path / "docs" / "v" / "evidence").mkdir(parents=True)
    (tmp_path / "docs" / "v" / "evidence" / "release-9.9.9.json").write_text(json.dumps(evidence), encoding="utf-8")
    consistency.check_evidence(tmp_path, release, {"tag_object": "c" * 40})
    evidence["git"]["commit"] = "d" * 40
    (tmp_path / "docs" / "v" / "evidence" / "release-9.9.9.json").write_text(json.dumps(evidence), encoding="utf-8")
    with pytest.raises(consistency.CheckError, match="evidence commit"):
        consistency.check_evidence(tmp_path, release, {"tag_object": "c" * 40})
