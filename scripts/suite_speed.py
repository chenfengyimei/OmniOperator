"""Summarize suite runtime from a JUnit report and snapshot a speed baseline.

The JUnit file comes from ``coverage_full.py`` (or any full run). The baseline
captures the slowest tests and per-group totals so suite-speed work can compare
like-for-like later.

Usage:
    uv run --no-sync python scripts/suite_speed.py --write
    uv run --no-sync python scripts/suite_speed.py --check
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = Path("docs/v/index/suite-speed.json")
DEFAULT_JUNIT = Path("output/coverage-full/junit.xml")
GROUPS = {
    "v2/core": "agent/tests/v2/core/",
    "v2/http": "agent/tests/v2/http/",
    "v2/integrations": "agent/tests/v2/integrations/",
    "v2/operations": "agent/tests/v2/operations/",
    "v2/platforms": "agent/tests/v2/platforms/",
    "v2/ui": "agent/tests/v2/ui/",
    "top-level": "agent/tests/",
}
MAX_SINGLE_S = 240.0


def parse_junit(path: Path) -> list[dict]:
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    cases: list[dict] = []
    for suite in suites:
        for case in suite.iter("testcase"):
            classname = (case.get("classname") or "").replace(".", "/")
            outcome = "passed"
            for child in case:
                if child.tag in {"failure", "error"}:
                    outcome = child.tag
                    break
                if child.tag == "skipped":
                    outcome = "skipped"
                    break
            cases.append(
                {
                    "nodeid": f"{classname}::{case.get('name') or ''}",
                    "file": f"{classname}.py",
                    "seconds": float(case.get("time") or 0.0),
                    "outcome": outcome,
                }
            )
    return cases


def _group_of(file: str) -> str:
    for name, prefix in GROUPS.items():
        if file.startswith(prefix):
            return name
    return "other"


def summarize(cases: list[dict]) -> dict:
    groups: dict[str, dict] = {}
    for case in cases:
        group = _group_of(case["file"])
        entry = groups.setdefault(group, {"tests": 0, "seconds": 0.0, "failed": 0, "skipped": 0})
        entry["tests"] += 1
        entry["seconds"] = round(entry["seconds"] + case["seconds"], 2)
        if case["outcome"] in {"failure", "error"}:
            entry["failed"] += 1
        elif case["outcome"] == "skipped":
            entry["skipped"] += 1
    ranked = sorted(cases, key=lambda case: (-case["seconds"], case["nodeid"]))
    return {
        "tests": len(cases),
        "seconds": round(sum(case["seconds"] for case in cases), 2),
        "groups": dict(sorted(groups.items(), key=lambda item: -item[1]["seconds"])),
        "slowest": [
            {"nodeid": case["nodeid"], "seconds": round(case["seconds"], 2), "outcome": case["outcome"]}
            for case in ranked[:20]
        ],
    }


def build(root: Path, junit: Path) -> dict:
    cases = parse_junit(junit)
    summary = summarize(cases)
    return {
        "schema": 1,
        "junit": {"path": str(junit), "sha256": hashlib.sha256(junit.read_bytes()).hexdigest()},
        **summary,
    }


def compare(current: dict) -> list[str]:
    errors: list[str] = []
    if not current.get("tests"):
        errors.append("no tests parsed")
    slowest = current.get("slowest") or []
    if slowest and slowest[0]["seconds"] > MAX_SINGLE_S:
        errors.append(f"slowest test {slowest[0]['nodeid']} took {slowest[0]['seconds']}s > {MAX_SINGLE_S}s")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--junit", type=Path, default=DEFAULT_JUNIT)
    parser.add_argument("--baseline", type=Path, default=BASELINE)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--check", action="store_true", help="validate the baseline and, when --junit exists, compare")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    junit = args.junit if args.junit.is_absolute() else root / args.junit
    target = root / args.baseline
    if args.check:
        if not target.is_file():
            print(f"missing suite-speed baseline: {target}", file=sys.stderr)
            return 1
        baseline = json.loads(target.read_text(encoding="utf-8"))
        errors = compare(baseline)
        if junit.is_file():
            current = build(root, junit)
            if args.json:
                print(json.dumps(current, ensure_ascii=False, indent=1))
            if current["tests"] and current["seconds"] > baseline["seconds"] * 1.5:
                errors.append(f"suite took {current['seconds']}s, >150% of baseline {baseline['seconds']}s")
        if errors:
            for error in errors:
                print(f"error: {error}", file=sys.stderr)
            return 1
        print(
            f"suite speed: ok (baseline {baseline['tests']} tests / {baseline['seconds']}s, "
            f"slowest {baseline['slowest'][0]['seconds'] if baseline['slowest'] else 0}s)"
        )
        return 0
    if not junit.is_file():
        print(f"missing JUnit report: {junit}", file=sys.stderr)
        return 1
    payload = build(root, junit)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    if args.write:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"wrote {target}")
        return 0
    print(json.dumps(payload, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
