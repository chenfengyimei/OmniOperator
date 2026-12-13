"""Validate the tracked release registry against git tags, evidence and artifacts.

The check is offline and read-only. It is the machine gate that keeps
``docs/v/releases.json``, the annotated tag, ``CHANGELOG.md``, ``README.md``,
``docs/v/STATUS.md`` and the evidence JSON from drifting apart.

Usage:
    uv run --no-sync python scripts/check_release_consistency.py
    uv run --no-sync python scripts/check_release_consistency.py --json out.json

Exit codes: 0 consistent, 1 inconsistent, 2 usage/registry error.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = Path("docs/v/releases.json")
REQUIRED_ARTIFACTS = (
    "wheel",
    "sdist",
    "dependencies_manifest",
    "package_evidence",
    "sha256sums",
)


class CheckError(Exception):
    """A release consistency violation."""


def run_git(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        raise CheckError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout.strip()


def read_json(path: Path) -> dict:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise CheckError(f"missing JSON file: {path}") from exc
    except json.JSONDecodeError as exc:
        raise CheckError(f"invalid JSON in {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise CheckError(f"expected a JSON object in {path}")
    return payload


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_registry(root: Path) -> dict:
    registry = read_json(root / REGISTRY)
    if registry.get("schema") != 1:
        raise CheckError("docs/v/releases.json schema must be 1")
    releases = registry.get("releases")
    if not isinstance(releases, list) or not releases:
        raise CheckError("docs/v/releases.json must list at least one release")
    versions: set[str] = set()
    tags: set[str] = set()
    for release in releases:
        if not isinstance(release, dict):
            raise CheckError("every release entry must be an object")
        version = release.get("version")
        tag = release.get("tag")
        if not isinstance(version, str) or not version:
            raise CheckError("release entry is missing a version")
        if not isinstance(tag, str) or not tag:
            raise CheckError(f"release {version} is missing a tag")
        if version in versions:
            raise CheckError(f"duplicate release version: {version}")
        if tag in tags:
            raise CheckError(f"duplicate release tag: {tag}")
        versions.add(version)
        tags.add(tag)
    return registry


def resolve_tag(root: Path, release: dict) -> dict:
    tag = release["tag"]
    ref = f"refs/tags/{tag}"
    kind = run_git(root, "cat-file", "-t", ref)
    resolved = run_git(root, "rev-list", "-n", "1", tag)
    expected_commit = release.get("commit")
    if resolved != expected_commit:
        raise CheckError(f"tag {tag} resolves to {resolved}, registry says {expected_commit}")
    ancestor = subprocess.run(
        ["git", "merge-base", "--is-ancestor", expected_commit, "HEAD"],
        cwd=root,
        capture_output=True,
        check=False,
    )
    if ancestor.returncode != 0:
        raise CheckError(f"release commit {expected_commit} is not an ancestor of HEAD")
    tree = run_git(root, "show", "-s", "--format=%T", expected_commit)
    if tree != release.get("tree"):
        raise CheckError(f"release tree {tree} does not match registry {release.get('tree')}")
    version_file = run_git(root, "show", f"{expected_commit}:agent/src/omni/__init__.py")
    match = re.search(r'__version__\s*=\s*"([^"]+)"', version_file)
    if not match:
        raise CheckError("agent/src/omni/__init__.py has no __version__ at the release commit")
    if match.group(1) != release["version"]:
        raise CheckError(f"package version {match.group(1)} does not match registry {release['version']}")
    result = {
        "kind": kind,
        "tag_object": run_git(root, "rev-parse", ref) if kind == "tag" else None,
        "commit": resolved,
        "tree": tree,
        "package_version": match.group(1),
    }
    if kind == "tag":
        body = run_git(root, "cat-file", "-p", ref)
        object_line = next((line for line in body.splitlines() if line.startswith("object ")), "")
        target = object_line.split(" ", 1)[1] if object_line else ""
        if target != expected_commit:
            raise CheckError(f"annotated tag {tag} targets {target}, registry says {expected_commit}")
    return result


def check_changelog(root: Path, release: dict) -> None:
    changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    pattern = rf"^## \[{re.escape(release['version'])}\]"
    if not re.search(pattern, changelog, re.MULTILINE):
        raise CheckError(f"CHANGELOG.md has no heading for {release['version']}")


def check_readme(root: Path, release: dict) -> None:
    readme = (root / "README.md").read_text(encoding="utf-8")
    if release["version"] not in readme:
        raise CheckError(f"README.md does not mention release version {release['version']}")


def check_status(root: Path, release: dict) -> None:
    status_path = root / "docs/v/STATUS.md"
    if not status_path.is_file():
        raise CheckError("docs/v/STATUS.md is missing")
    status = status_path.read_text(encoding="utf-8")
    if release["version"] not in status:
        raise CheckError(f"docs/v/STATUS.md does not mention release version {release['version']}")


def check_evidence(root: Path, release: dict, tag_info: dict) -> dict:
    evidence_path = root / "docs/v" / release["evidence"]
    evidence = read_json(evidence_path)
    if evidence.get("version") != release["version"]:
        raise CheckError(f"evidence version {evidence.get('version')} != {release['version']}")
    git_info = evidence.get("git") or {}
    if git_info.get("commit") != release["commit"]:
        raise CheckError("evidence commit does not match registry")
    tag_info_evidence = git_info.get("tag") or {}
    if tag_info_evidence.get("name") != release["tag"]:
        raise CheckError("evidence tag name does not match registry")
    if tag_info.get("tag_object") and tag_info_evidence.get("object") != tag_info["tag_object"]:
        raise CheckError("evidence tag object does not match the actual annotated tag")
    artifacts = evidence.get("artifacts") or {}
    mapping = {
        "wheel": artifacts.get("wheel") or {},
        "sdist": artifacts.get("sdist") or {},
        "dependencies_manifest": artifacts.get("dependency_bundle") or {},
        "package_evidence": artifacts.get("package_evidence") or {},
        "sha256sums": artifacts.get("sha256sums") or {},
    }
    for name in REQUIRED_ARTIFACTS:
        registry_artifact = (release.get("artifacts") or {}).get(name)
        if not isinstance(registry_artifact, dict):
            raise CheckError(f"registry release {release['version']} is missing artifact {name}")
        evidence_artifact = mapping[name]
        for field in ("file", "sha256"):
            if registry_artifact.get(field) != evidence_artifact.get(field):
                raise CheckError(f"artifact {name}.{field} differs between registry and evidence")
        if "bytes" in registry_artifact and registry_artifact.get("bytes") != evidence_artifact.get("bytes"):
            raise CheckError(f"artifact {name}.bytes differs between registry and evidence")
    return evidence


def check_artifacts(root: Path, release: dict, release_dir: Path | None) -> list[str]:
    warnings: list[str] = []
    directory = release_dir or root / "temp" / "release" / f"v{release['version']}"
    if not directory.is_dir():
        warnings.append(f"release artifacts not present at {directory} (gitignored); file hashes skipped")
        return warnings
    for name in REQUIRED_ARTIFACTS:
        artifact = release["artifacts"][name]
        path = directory / artifact["file"]
        if not path.is_file():
            raise CheckError(f"missing release artifact: {path}")
        expected = artifact["sha256"]
        actual = sha256_file(path)
        if actual != expected:
            raise CheckError(f"artifact {name} sha256 {actual} != {expected}")
        if "bytes" in artifact and path.stat().st_size != artifact["bytes"]:
            raise CheckError(f"artifact {name} size {path.stat().st_size} != {artifact['bytes']}")
    wheel = directory / release["artifacts"]["wheel"]["file"]
    with zipfile.ZipFile(wheel) as archive:
        metadata_name = next((name for name in archive.namelist() if name.endswith(".dist-info/METADATA")), None)
        if metadata_name is None:
            raise CheckError("wheel has no dist-info METADATA")
        metadata = archive.read(metadata_name).decode("utf-8", "replace")
    version_line = next((line for line in metadata.splitlines() if line.startswith("Version: ")), "")
    if version_line.strip() != f"Version: {release['version']}":
        raise CheckError(f"wheel metadata version {version_line!r} does not match {release['version']}")
    sums_path = directory / release["artifacts"]["sha256sums"]["file"]
    for line in sums_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            raise CheckError(f"invalid SHA256SUMS line: {line!r}")
        expected, name = parts[0], parts[1].lstrip("*")
        target = directory / name
        if not target.is_file():
            raise CheckError(f"SHA256SUMS references missing file: {name}")
        if sha256_file(target) != expected:
            raise CheckError(f"SHA256SUMS mismatch for {name}")
    return warnings


def check_release(root: Path, release: dict, release_dir: Path | None) -> list[str]:
    tag_info = resolve_tag(root, release)
    check_changelog(root, release)
    check_readme(root, release)
    check_status(root, release)
    check_evidence(root, release, tag_info)
    return check_artifacts(root, release, release_dir)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--json", type=Path, default=None, help="write a JSON report")
    parser.add_argument(
        "--release-dir",
        type=Path,
        default=None,
        help="override the per-release artifact directory (default temp/release/v<version>)",
    )
    args = parser.parse_args(argv)
    root = args.root.resolve()
    report: dict = {"ok": False, "root": str(root), "checked": [], "warnings": [], "errors": []}
    try:
        registry = load_registry(root)
        for release in registry["releases"]:
            warnings = check_release(root, release, args.release_dir)
            report["checked"].append(release["version"])
            report["warnings"].extend(warnings)
        report["ok"] = True
    except CheckError as exc:
        report["errors"].append(str(exc))
    except OSError as exc:
        report["errors"].append(f"I/O error: {exc}")
    if args.json is not None:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if report["ok"]:
        print(f"release consistency: ok ({', '.join(report['checked'])})")
        for warning in report["warnings"]:
            print(f"warning: {warning}")
        return 0
    for error in report["errors"]:
        print(f"error: {error}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
