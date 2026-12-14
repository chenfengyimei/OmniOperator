"""Offline supply-chain inventory: SBOM from ``uv.lock`` plus installed-vs-lock check.

No network and no external scanner is required. The check verifies that every
installed distribution is pinned in ``uv.lock`` at the same version; packages
present only in the lock (optional extras not installed) are reported as info,
not drift.

Usage:
    uv run --no-sync python scripts/supply_chain.py --check
    uv run --no-sync python scripts/supply_chain.py --write --sbom output/sbom.json
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCK = Path("uv.lock")
BASELINE = Path("docs/v/index/supply-chain.json")
IGNORED_INSTALLED = {"pip", "setuptools", "wheel"}


def normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def load_lock(path: Path) -> dict:
    if not path.is_file():
        raise SystemExit(f"missing lock file: {path}")
    # Hash the LF-normalized content so the baseline does not depend on the
    # checkout's CRLF/LF working-copy convention.
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    payload = tomllib.loads(raw.decode("utf-8"))
    packages: dict[str, dict] = {}
    for package in payload.get("package", []):
        name = normalize(str(package.get("name") or ""))
        version = str(package.get("version") or "")
        if not name or not version:
            continue
        hashes: set[str] = set()
        sdist = package.get("sdist") or {}
        if isinstance(sdist.get("hash"), str):
            hashes.add(sdist["hash"])
        for wheel in package.get("wheels") or []:
            if isinstance(wheel.get("hash"), str):
                hashes.add(wheel["hash"])
        packages[name] = {"name": name, "version": version, "hashes": sorted(hashes)}
    if not packages:
        raise SystemExit("lock file has no packages")
    return {"packages": packages, "sha256": hashlib.sha256(raw).hexdigest()}


def installed_packages() -> dict[str, str]:
    installed: dict[str, str] = {}
    for distribution in importlib.metadata.distributions():
        name = normalize(distribution.metadata["Name"] or "")
        version = distribution.version or ""
        if not name or not version:
            continue
        installed[name] = version
    return installed


def compare_installed(installed: dict[str, str], locked: dict[str, dict]) -> dict:
    missing = sorted(name for name in installed if name not in locked)
    mismatched = sorted(name for name in installed if name in locked and installed[name] != locked[name]["version"])
    info_only = sorted(name for name in locked if name not in installed)
    return {
        "checked": len(installed),
        "missing_from_lock": missing,
        "version_mismatch": [
            {"name": name, "installed": installed[name], "locked": locked[name]["version"]} for name in mismatched
        ],
        "lock_only": info_only,
    }


def project_info(root: Path) -> tuple[str, str]:
    pyproject = tomllib.loads((root / "agent" / "pyproject.toml").read_text(encoding="utf-8"))
    name = normalize(str(pyproject.get("project", {}).get("name") or "omnioperator"))
    version_file = root / "agent" / "src" / "omni" / "__init__.py"
    match = re.search(r'__version__\s*=\s*"([^"]+)"', version_file.read_text(encoding="utf-8"))
    return name, (match.group(1) if match else "")


def sbom(locked: dict[str, dict], version: str) -> dict:
    components = []
    for name in sorted(locked):
        package = locked[name]
        hashes = package["hashes"]
        entry: dict = {
            "type": "library",
            "bom-ref": f"pkg:pypi/{name}@{package['version']}",
            "name": name,
            "version": package["version"],
            "purl": f"pkg:pypi/{name}@{package['version']}",
        }
        if len(hashes) == 1:
            digest = hashes[0]
            if digest.startswith("sha256:"):
                entry["hashes"] = [{"alg": "SHA-256", "content": digest.split(":", 1)[1]}]
        components.append(entry)
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "version": 1,
        "metadata": {
            "tools": {"components": [{"type": "application", "name": "omnioperator-supply-chain", "version": "1"}]},
            "component": {
                "type": "application",
                "bom-ref": f"pkg:pypi/omnioperator@{version}",
                "name": "omnioperator",
                "version": version,
                "purl": f"pkg:pypi/omnioperator@{version}",
            },
        },
        "components": components,
    }


def build_report(root: Path) -> dict:
    lock = load_lock(root / LOCK)
    project_name, version = project_info(root)
    installed = {
        name: installed_version
        for name, installed_version in installed_packages().items()
        if name not in IGNORED_INSTALLED and name != project_name
    }
    drift = compare_installed(installed, lock["packages"])
    return {
        "schema": 1,
        "lock": {"path": str(LOCK), "sha256": lock["sha256"], "packages": len(lock["packages"])},
        "project": {"name": project_name, "version": version},
        "installed": drift["checked"],
        "missing_from_lock": drift["missing_from_lock"],
        "version_mismatch": drift["version_mismatch"],
        "lock_only": drift["lock_only"],
        "project_version": version,
        "sbom_components": len(lock["packages"]),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--baseline", type=Path, default=BASELINE)
    parser.add_argument("--sbom", type=Path, default=None)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    target = root / args.baseline
    report = build_report(root)
    if args.sbom is not None:
        lock = load_lock(root / LOCK)
        payload = sbom(lock["packages"], report["project_version"])
        args.sbom.parent.mkdir(parents=True, exist_ok=True)
        args.sbom.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    errors: list[str] = []
    if report["missing_from_lock"]:
        errors.append(f"installed packages missing from lock: {', '.join(report['missing_from_lock'])}")
    if report["version_mismatch"]:
        errors.append(
            "installed versions differ from lock: "
            + ", ".join(f"{item['name']} {item['installed']}!={item['locked']}" for item in report["version_mismatch"])
        )
    if args.check:
        if target.is_file():
            baseline = json.loads(target.read_text(encoding="utf-8"))
            if baseline.get("lock", {}).get("sha256") not in {None, report["lock"]["sha256"]}:
                errors.append("uv.lock changed; regenerate the supply-chain baseline")
        else:
            errors.append(f"missing supply-chain baseline: {target}")
        if errors:
            for error in errors:
                print(f"error: {error}", file=sys.stderr)
            return 1
        print(
            f"supply chain: ok ({report['lock']['packages']} locked, {report['installed']} installed, "
            f"lock {report['lock']['sha256'][:12]}…)"
        )
        return 0
    if args.write:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"wrote {target}")
        return 0
    for error in errors:
        print(f"error: {error}", file=sys.stderr)
    print(f"lock_packages={report['lock']['packages']} installed={report['installed']}")
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
