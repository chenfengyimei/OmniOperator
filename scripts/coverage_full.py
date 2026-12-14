"""Run the full offline suite under coverage and snapshot overall + core coverage.

Unlike ``coverage_report.py`` (a fast scoped subset), this is a long run
(4 workers, tens of minutes). It records coverage together with the test
outcome so a partially red run is still auditable.

Usage:
    uv run --no-sync python scripts/coverage_full.py --write
    uv run --no-sync python scripts/coverage_full.py --check
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = Path("docs/v/index/coverage-full-baseline.json")
DATA_DIR = Path("output/coverage-full")
CORE_PREFIXES = (
    "agent/src/omni/domain/",
    "agent/src/omni/application/",
    "agent/src/omni/core/",
)
TOLERANCE_PP = 1.0
WORKERS = "4"


def _aggregate(files: dict, prefixes: tuple[str, ...]) -> dict:
    statements = 0
    covered = 0
    selected = 0
    for name, item in files.items():
        normalized = name.replace("\\", "/")
        if not normalized.startswith(prefixes):
            continue
        summary = item.get("summary") or {}
        statements += int(summary.get("num_statements") or 0)
        covered += int(summary.get("covered_lines") or 0)
        selected += 1
    percent = round(covered / statements * 100, 2) if statements else 0.0
    return {"files": selected, "num_statements": statements, "covered_lines": covered, "percent": percent}


def summarize(payload: dict) -> dict:
    totals = payload.get("totals") or {}
    files = payload.get("files") or {}
    return {
        "overall": {
            "percent": round(float(totals.get("percent_covered") or 0.0), 2),
            "num_statements": int(totals.get("num_statements") or 0),
            "covered_lines": int(totals.get("covered_lines") or 0),
            "missing_lines": int(totals.get("missing_lines") or 0),
            "files": len(files),
        },
        "core": _aggregate(files, CORE_PREFIXES),
    }


def _junit_counts(path: Path) -> dict:
    counts = {"tests": 0, "failed": 0, "errors": 0, "skipped": 0}
    if not path.is_file():
        return counts
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    for suite in suites:
        for case in suite.iter("testcase"):
            counts["tests"] += 1
            if any(child.tag == "failure" for child in case):
                counts["failed"] += 1
            elif any(child.tag == "error" for child in case):
                counts["errors"] += 1
            elif any(child.tag == "skipped" for child in case):
                counts["skipped"] += 1
    return counts


def measure(root: Path) -> dict:
    data_dir = root / DATA_DIR
    data_dir.mkdir(parents=True, exist_ok=True)
    coverage_json = data_dir / "coverage.json"
    junit = data_dir / "junit.xml"
    for stale in (coverage_json, junit):
        if stale.exists():
            stale.unlink()
    command = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "-n",
        WORKERS,
        "--dist=loadfile",
        "--cov=omni",
        f"--cov-report=json:{coverage_json}",
        "--junitxml",
        str(junit),
    ]
    started = time.monotonic()
    run = subprocess.run(command, cwd=root, check=False)
    seconds = round(time.monotonic() - started, 1)
    if not coverage_json.is_file():
        raise RuntimeError(f"coverage json was not produced (pytest exit {run.returncode})")
    payload = json.loads(coverage_json.read_text(encoding="utf-8"))
    summary = summarize(payload)
    return {
        "command": command,
        "seconds": seconds,
        "exit_code": run.returncode,
        "junit": _junit_counts(junit),
        **summary,
    }


def compare(current: dict, baseline: dict) -> list[str]:
    errors: list[str] = []
    for scope in ("overall", "core"):
        expected = (baseline.get(scope) or {}).get("percent")
        actual = (current.get(scope) or {}).get("percent")
        if not isinstance(expected, (int, float)):
            errors.append(f"baseline has no {scope} coverage")
            continue
        if not isinstance(actual, (int, float)):
            errors.append(f"current run has no {scope} coverage")
            continue
        drop = float(expected) - float(actual)
        if drop > TOLERANCE_PP:
            errors.append(f"{scope} coverage dropped {drop:.2f}pp ({actual} < {expected})")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--baseline", type=Path, default=BASELINE)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--no-run", action="store_true", help="with --check: only validate the baseline file")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    target = root / args.baseline
    if args.check and args.no_run:
        if not target.is_file():
            print(f"missing full coverage baseline: {target}", file=sys.stderr)
            return 1
        payload = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance((payload.get("overall") or {}).get("percent"), (int, float)):
            print("full coverage baseline is malformed", file=sys.stderr)
            return 1
        print(
            f"full coverage baseline: ok (overall {payload['overall']['percent']}%, core {payload['core']['percent']}%)"
        )
        return 0
    try:
        current = measure(root)
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(current, ensure_ascii=False, indent=1))
    if args.check:
        if not target.is_file():
            print(f"missing full coverage baseline: {target}", file=sys.stderr)
            return 1
        baseline = json.loads(target.read_text(encoding="utf-8"))
        errors = compare(current, baseline)
        if errors:
            for error in errors:
                print(f"error: {error}", file=sys.stderr)
            return 1
        print(f"full coverage gate: ok (overall {current['overall']['percent']}%, core {current['core']['percent']}%)")
        return 0
    if args.write:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(current, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"wrote {target}")
        return 0
    print(json.dumps(current, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
