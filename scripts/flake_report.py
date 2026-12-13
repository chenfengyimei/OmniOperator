"""Summarize repeated JUnit runs into a flaky/slow report.

The report is offline and read-only. Flaky means a test that both passed and
failed/errored across the supplied runs; skipped-only tests are not flaky.

Usage:
    uv run --no-sync python scripts/flake_report.py --dir output/flaky-2026-12-14
    uv run --no-sync python scripts/flake_report.py --dir <dir> --output <json>
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def parse_junit(path: Path) -> dict:
    tree = ET.parse(path)
    root = tree.getroot()
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    cases: list[dict] = []
    for suite in suites:
        for case in suite.iter("testcase"):
            outcome = "passed"
            message = ""
            for child in case:
                if child.tag in {"failure", "error"}:
                    outcome = "failed" if child.tag == "failure" else "error"
                    message = (child.get("message") or child.text or "").strip().splitlines()[0:1]
                    message = message[0] if message else ""
                    break
                if child.tag == "skipped":
                    outcome = "skipped"
                    message = child.get("message") or ""
                    break
            cases.append(
                {
                    "nodeid": f"{case.get('classname') or ''}::{case.get('name') or ''}",
                    "time": float(case.get("time") or 0.0),
                    "outcome": outcome,
                    "message": message,
                }
            )
    return {"file": str(path), "cases": cases}


def summarize(runs: list[dict]) -> dict:
    observed: dict[str, dict] = {}
    for index, run in enumerate(runs):
        for case in run["cases"]:
            entry = observed.setdefault(
                case["nodeid"],
                {"nodeid": case["nodeid"], "runs": 0, "passed": 0, "failed": 0, "error": 0, "skipped": 0, "times": []},
            )
            entry["runs"] += 1
            entry[case["outcome"]] += 1
            entry["times"].append(case["time"])
    flaky = []
    slowest = []
    for entry in observed.values():
        failures = entry["failed"] + entry["error"]
        if entry["passed"] and failures:
            flaky.append(
                {
                    "nodeid": entry["nodeid"],
                    "runs": entry["runs"],
                    "passed": entry["passed"],
                    "failed": failures,
                    "skipped": entry["skipped"],
                }
            )
        entry["mean_seconds"] = round(statistics.fmean(entry["times"]), 3) if entry["times"] else 0.0
        slowest.append({"nodeid": entry["nodeid"], "mean_seconds": entry["mean_seconds"]})
    flaky.sort(key=lambda item: (-item["failed"], item["nodeid"]))
    slowest.sort(key=lambda item: (-item["mean_seconds"], item["nodeid"]))
    return {
        "schema": 1,
        "runs": len(runs),
        "cases": len(observed),
        "flaky": flaky,
        "slowest": slowest[:10],
        "run_totals": [
            {
                "file": Path(run["file"]).name,
                "cases": len(run["cases"]),
                "failed": sum(1 for case in run["cases"] if case["outcome"] in {"failed", "error"}),
                "skipped": sum(1 for case in run["cases"] if case["outcome"] == "skipped"),
            }
            for run in runs
        ],
    }


def discover(directory: Path, pattern: str = "*.xml") -> list[Path]:
    return sorted(directory.glob(pattern))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", type=Path, required=True)
    parser.add_argument("--pattern", default="*.xml")
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--max-flaky", type=int, default=None, help="exit 1 when flaky cases exceed this")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    paths = discover(args.dir, args.pattern)
    if not paths:
        print(f"no JUnit files under {args.dir}", file=sys.stderr)
        return 1
    report = summarize([parse_junit(path) for path in paths])
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    print(
        f"flake report: {report['runs']} runs, {report['cases']} cases, "
        f"{len(report['flaky'])} flaky, {len(report['slowest'])} slowest listed"
    )
    if args.max_flaky is not None and len(report["flaky"]) > args.max_flaky:
        print(f"flaky cases exceed limit {args.max_flaky}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
