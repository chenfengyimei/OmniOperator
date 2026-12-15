"""Verify a candidate's local artifacts and summarize remaining release blockers.

Reads the candidate evidence receipt, re-hashes wheel/sdist/dependency bundle
and source snapshot, checks install/upgrade/segmented reports under the private
release directory, and optionally summarizes the 24h soak report. It never
claims a release is ready: blockers are reported and ``--require-ready`` turns
any blocker into a non-zero exit.

Usage:
    uv run --no-sync python scripts/candidate_preflight.py --release-dir temp/release/v1.1.0 \
        --soak-output D:/xm/omni-soak/evidence-24h-2 --output docs/v/evidence/candidate-1.1.0-preflight-2026-12-15.json
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_EVIDENCE = Path("docs/v/evidence/candidate-1.1.0-2026-12-14.json")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def waiver_state(evidence: dict, waiver: dict | None) -> tuple[bool, str]:
    """Validate an owner-written 24h waiver receipt against the candidate evidence."""
    if not isinstance(waiver, dict):
        return False, "waiver receipt is not a JSON object"
    candidate = (waiver.get("candidate") or {}).get("commit")
    expected = (evidence.get("candidate") or {}).get("commit")
    if candidate != expected:
        return False, f"waiver candidate {candidate} != evidence candidate {expected}"
    status = waiver.get("status")
    if status != "owner_waived":
        return False, f"waiver status is {status!r}, expected 'owner_waived'"
    if waiver.get("stability_gate_satisfied") is not True:
        return False, "waiver stability_gate_satisfied is not true"
    accepted = (waiver.get("owner_waiver") or {}).get("accepted")
    if accepted is not True:
        return False, "waiver owner_waiver.accepted is not true"
    return True, "owner waiver accepted (candidate/stability/statement checks pass)"


def parse_junit(path: Path) -> dict:
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == "testsuite" else list(root.findall("testsuite"))
    totals = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    for suite in suites:
        for key in totals:
            totals[key] += int(suite.attrib.get(key) or 0)
    return {**totals, "passed": totals["tests"] - totals["failures"] - totals["errors"] - totals["skipped"]}


def artifact_check(release_dir: Path, filename: str, sha256: str, size: int) -> tuple[bool, str]:
    candidates = sorted(release_dir.rglob(filename))
    if not candidates:
        return False, f"{filename} not found under {release_dir}"
    matches = [path for path in candidates if path.stat().st_size == size and sha256_file(path) == sha256]
    if matches:
        return True, f"{len(matches)} matching copy(ies) of {filename}"
    path = candidates[0]
    return False, f"{filename} mismatch: {path} size={path.stat().st_size} sha256={sha256_file(path)}"


def bundle_check(release_dir: Path, expected: dict) -> tuple[bool, str]:
    directory = release_dir / "dependency-bundle"
    manifest = directory / "manifest.json"
    if not manifest.is_file():
        return False, "dependency bundle manifest.json missing"
    wheels = sorted(directory.glob("*.whl"))
    total_bytes = sum(path.stat().st_size for path in wheels)
    digest = sha256_file(manifest)
    ok = (
        digest == expected.get("manifest_sha256")
        and len(wheels) == expected.get("wheels")
        and total_bytes == expected.get("bytes")
    )
    detail = f"{len(wheels)} wheels, {total_bytes} bytes, manifest {digest}"
    return ok, detail


def preflight(
    evidence: dict,
    release_dir: Path,
    soak_output: Path | None,
    soak_waiver: dict | None = None,
) -> dict:
    checks: list[dict] = []
    blockers: list[str] = []

    def record(name: str, ok: bool, detail: str) -> None:
        checks.append({"name": name, "ok": ok, "detail": detail})

    artifacts = evidence.get("artifacts", {})
    for key in ("wheel", "sdist"):
        item = artifacts.get(key, {})
        ok, detail = artifact_check(
            release_dir, item.get("file", ""), item.get("sha256", ""), int(item.get("bytes") or -1)
        )
        record(f"artifact_{key}", ok, detail)
        if not ok:
            blockers.append(f"{key}_mismatch")
    ok, detail = bundle_check(release_dir, artifacts.get("dependency_bundle", {}))
    record("dependency_bundle", ok, detail)
    if not ok:
        blockers.append("dependency_bundle_mismatch")

    source_path = release_dir / "source.json"
    expected_source = str((evidence.get("candidate") or {}).get("snapshot_sha256") or "")
    if source_path.is_file() and expected_source:
        actual = sha256_file(source_path)
        ok = actual == expected_source
        record("source_snapshot", ok, f"source.json sha256 {actual}")
        if not ok:
            blockers.append("source_snapshot_mismatch")
    else:
        record("source_snapshot", False, "source.json or expected snapshot sha256 missing")
        blockers.append("source_snapshot_missing")

    install_path = release_dir / "install-check" / "report.json"
    if install_path.is_file():
        install = json.loads(install_path.read_text(encoding="utf-8"))
        ok = bool(install.get("verified")) and install.get("wheel_sha256") == artifacts.get("wheel", {}).get("sha256")
        record("install_check", ok, f"verified={install.get('verified')} wheel={install.get('wheel_sha256')}")
        if not ok:
            blockers.append("install_not_verified")
    else:
        record("install_check", False, "install-check/report.json missing")
        blockers.append("install_report_missing")

    upgrade_path = release_dir / "upgrade-rehearsal" / "report.json"
    if upgrade_path.is_file():
        upgrade = json.loads(upgrade_path.read_text(encoding="utf-8"))
        ok = bool(upgrade.get("passed"))
        record("upgrade_rehearsal", ok, f"passed={upgrade.get('passed')}")
        if not ok:
            blockers.append("upgrade_rehearsal_failed")
    else:
        record("upgrade_rehearsal", False, "upgrade-rehearsal/report.json missing")
        blockers.append("upgrade_report_missing")

    remaining = release_dir / "segmented" / "pytest-n4.xml"
    if remaining.is_file():
        counts = parse_junit(remaining)
        ok = counts["failures"] == 0 and counts["errors"] == 0
        record(
            "segmented_remaining",
            ok,
            f"{counts['tests']} tests, {counts['failures']} failed, {counts['errors']} errors",
        )
        if not ok:
            blockers.append("segmented_remaining_not_green")
    else:
        record("segmented_remaining", False, "segmented/pytest-n4.xml missing")
        blockers.append("segmented_remaining_missing")

    native = release_dir / "segmented-native" / "pytest-windows-native.xml"
    if native.is_file():
        counts = parse_junit(native)
        ok = counts["failures"] == 0 and counts["errors"] == 0
        record(
            "segmented_native", ok, f"{counts['tests']} tests, {counts['failures']} failed, {counts['errors']} errors"
        )
        if not ok:
            blockers.append("segmented_native_not_green")
    else:
        record("segmented_native", False, "segmented-native/pytest-windows-native.xml missing")
        blockers.append("segmented_native_missing")

    record("desktop_replay", False, "requires owner interactive desktop session (not checked by preflight)")
    blockers.append("desktop_replay_pending")

    if soak_output is not None:
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "v2_soak.py"), "report", "--output", str(soak_output)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        try:
            report = json.loads(result.stdout)
        except json.JSONDecodeError:
            ok, detail = False, f"soak report not JSON (exit {result.returncode}): {result.stderr[-200:]}"
            record("soak_24h", ok, detail)
            blockers.append("soak_report_unavailable")
        else:
            ok = bool(report.get("observational_soak_passed")) and not report.get("blockers")
            detail = (
                f"samples={report.get('samples')} failed={report.get('failed_samples')} "
                f"observed={report.get('observed_seconds')} blockers={report.get('blockers')}"
            )
            record("soak_24h", ok, detail)
            waiver_ok, waiver_detail = (False, "no --soak-waiver provided")
            if soak_waiver is not None:
                waiver_ok, waiver_detail = waiver_state(evidence, soak_waiver)
            if not ok and soak_waiver is not None and waiver_ok:
                record(
                    "soak_owner_waiver",
                    True,
                    f"{waiver_detail}; report itself remains not passed (blockers={report.get('blockers')})",
                )
            elif not ok:
                blockers.append("soak_24h_not_passed")
                if soak_waiver is not None:
                    record("soak_owner_waiver", False, waiver_detail)
    else:
        record("soak_24h", False, "no --soak-output provided")
        blockers.append("soak_not_provided")

    return {
        "format": "omni-candidate-preflight-1",
        "candidate": evidence.get("candidate"),
        "version": evidence.get("version"),
        "release_dir": str(release_dir),
        "checks": checks,
        "blockers": sorted(set(blockers)),
        "ready": not blockers,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, default=DEFAULT_EVIDENCE)
    parser.add_argument("--release-dir", type=Path, required=True)
    parser.add_argument("--soak-output", type=Path)
    parser.add_argument(
        "--soak-waiver",
        type=Path,
        help="owner-written 24h waiver receipt; accept it only when the soak report is otherwise not passed",
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument("--require-ready", action="store_true")
    args = parser.parse_args(argv)
    root = ROOT
    evidence_path = args.evidence if args.evidence.is_absolute() else root / args.evidence
    if not evidence_path.is_file():
        print(f"missing candidate evidence: {evidence_path}", file=sys.stderr)
        return 1
    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    release_dir = args.release_dir if args.release_dir.is_absolute() else root / args.release_dir
    if not release_dir.is_dir():
        print(f"missing release directory: {release_dir}", file=sys.stderr)
        return 1
    soak_output = args.soak_output
    if soak_output is not None and not soak_output.is_absolute():
        soak_output = root / soak_output
    soak_waiver = None
    if args.soak_waiver is not None:
        waiver_path = args.soak_waiver if args.soak_waiver.is_absolute() else root / args.soak_waiver
        if not waiver_path.is_file():
            print(f"missing soak waiver receipt: {waiver_path}", file=sys.stderr)
            return 1
        soak_waiver = json.loads(waiver_path.read_text(encoding="utf-8"))
    result = preflight(evidence, release_dir, soak_output, soak_waiver=soak_waiver)
    result["date"] = dt.date.today().isoformat()
    text = json.dumps(result, ensure_ascii=False, indent=1) + "\n"
    if args.output is not None:
        target = args.output if args.output.is_absolute() else root / args.output
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {target}")
    else:
        print(text, end="")
    integrity_failed = any(
        not check["ok"]
        and check["name"]
        in {
            "artifact_wheel",
            "artifact_sdist",
            "dependency_bundle",
            "source_snapshot",
            "install_check",
            "upgrade_rehearsal",
        }
        for check in result["checks"]
    )
    if integrity_failed or (args.require_ready and result["blockers"]):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
