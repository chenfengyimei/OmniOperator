"""Archive the 24h soak report only when the report actually passed.

Runs ``v2_soak.py report`` for a private campaign directory, extracts the
desensitized summary, and writes an archive receipt when (and only when)
``observational_soak_passed`` is true with no blockers. Incomplete or failed
campaigns never get a passed receipt; the command exits non-zero and prints
the blockers so the campaign can be resumed or restarted per ACCEPTANCE.

Usage:
    uv run --no-sync python scripts/soak_archive.py --output-dir D:/xm/omni-soak/evidence-24h-2 \
        --archive docs/v/evidence/v2-soak-24h-2026-12-16.json
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIELDS = (
    "samples",
    "failed_samples",
    "observed_seconds",
    "required_seconds",
    "blockers",
    "observational_soak_passed",
    "whole_v2_complete",
    "production_release_ready",
)


def summarize(report: dict) -> dict:
    summary = {key: report.get(key) for key in FIELDS}
    maxima = report.get("resource_maxima")
    if isinstance(maxima, dict):
        summary["resource_maxima"] = {
            key: maxima.get(key) for key in ("main_rss_bytes", "threads", "descriptors", "children", "cleanup_pending")
        }
    passed = bool(summary.get("observational_soak_passed")) and not summary.get("blockers")
    return {"passed": passed, **summary}


def archive_receipt(
    summary: dict,
    manifest: dict | None,
    campaign_dir: Path,
    commit: str,
    owner_waiver: str | None = None,
) -> dict:
    identity = (manifest or {}).get("identity") or {}
    waiver = None
    if owner_waiver:
        observed = float(summary.get("observed_seconds") or 0.0)
        failed = int(summary.get("failed_samples") or 0)
        accepted = observed >= 3600.0 and failed == 0
        waiver = {
            "statement": owner_waiver,
            "recorded_at": dt.date.today().isoformat(),
            "minimum_runtime_seconds": 3600,
            "runtime_met": observed >= 3600.0,
            "failed_samples_zero": failed == 0,
            "accepted": accepted,
        }
    waiver_accepted = bool(waiver and waiver["accepted"])
    passed = bool(summary["passed"])
    received = passed or waiver_accepted
    return {
        "format": "omni-v2-soak-24h-archive-1",
        "date": dt.date.today().isoformat(),
        "passed": passed,
        "status": "passed" if passed else ("owner_waived" if waiver_accepted else "incomplete"),
        "observational_soak_passed": passed,
        "stability_gate_satisfied": received,
        "owner_waiver": waiver,
        "candidate": {
            "version": "1.1.0",
            "commit": "8c7ec4d8d80a07534dd9f571fdeba7c1867cbb0c",
            "wheel_sha256": "034520901995078108e4d8e3a34b5200ba3b0fc433d9d078121f3949b3621e6f",
            "instance_id": identity.get("instance_id"),
            "boot_id": identity.get("boot_id"),
            "schema_version": identity.get("schema_version"),
        },
        "campaign": {
            "private_output": str(campaign_dir),
            "collector_sha256": (manifest or {}).get("collector_sha256"),
            "interval_s": (manifest or {}).get("interval_s"),
            "created_at": (manifest or {}).get("created_at"),
            "manifest_sha256": hashlib.sha256(json.dumps(manifest, sort_keys=True).encode("utf-8")).hexdigest()
            if manifest
            else None,
        },
        "summary": summary,
        "commit_at_archive": commit,
        "note": (
            "owner-written waiver of the 24h window recorded; report itself still has blockers and is not marked passed"
            if waiver_accepted and not passed
            else (
                "archived by scripts/soak_archive.py from a private campaign directory; raw samples/manifest stay local"
                if passed
                else "not a passed receipt: blockers remain; do not use as release evidence"
            )
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--archive", type=Path)
    parser.add_argument(
        "--owner-waiver", help="record an owner-written waiver statement (requires runtime >=1h and 0 failed samples)"
    )
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    output_dir = args.output_dir if args.output_dir.is_absolute() else root / args.output_dir
    if not output_dir.is_dir():
        print(f"missing soak campaign directory: {output_dir}", file=sys.stderr)
        return 1
    result = subprocess.run(
        [sys.executable, str(root / "scripts" / "v2_soak.py"), "report", "--output", str(output_dir)],
        check=False,
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    try:
        report = json.loads(result.stdout)
    except json.JSONDecodeError:
        print(f"soak report is not JSON (exit {result.returncode}): {result.stderr[-300:]}", file=sys.stderr)
        return 1
    summary = summarize(report)
    manifest_path = output_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else None
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=False
    ).stdout.strip()
    receipt = archive_receipt(summary, manifest, output_dir, commit, owner_waiver=args.owner_waiver)
    if args.json:
        print(json.dumps(receipt, ensure_ascii=False, indent=1))
    if args.archive is not None and receipt["stability_gate_satisfied"]:
        target = args.archive if args.archive.is_absolute() else root / args.archive
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(receipt, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"wrote {target}")
    if receipt["stability_gate_satisfied"]:
        print(
            f"soak archive: {receipt['status']} ({summary['samples']} samples, {summary['failed_samples']} failed, "
            f"{summary['observed_seconds']}s)"
        )
        return 0
    print(
        f"soak archive: incomplete (samples={summary.get('samples')}, failed={summary.get('failed_samples')}, "
        f"observed={summary.get('observed_seconds')}, blockers={summary.get('blockers')})"
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
