"""Run a representative offline test subset under coverage and snapshot the baseline.

The baseline is deliberately scoped: it covers domain/application paths exercised
by a curated subset, not the full 9k-test suite. ``--check`` re-runs the same
subset and fails when coverage drops by more than the tolerance.

Usage:
    uv run --no-sync python scripts/coverage_report.py --write
    uv run --no-sync python scripts/coverage_report.py --check
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = Path("docs/v/index/coverage-baseline.json")
DATA_DIR = Path("output/coverage")
SOURCE = "agent/src/omni"
TARGETS = (
    "agent/tests/v2/core/test_v2_task_plan.py",
    "agent/tests/v2/core/test_v2_engineering_delivery.py",
    "agent/tests/v2/core/test_v2_dev_queue.py",
    "agent/tests/v2/core/test_v2_project_context.py",
    "agent/tests/v2/core/test_v2_memory_decay.py",
    "agent/tests/v2/core/test_v2_tool_discovery_domain.py",
    "agent/tests/v2/integrations/test_v2_hooks.py",
)
TOLERANCE_PP = 1.0


def summarize(payload: dict) -> dict:
    totals = payload.get("totals") or {}
    files = payload.get("files") or {}
    ranking = []
    for name, item in files.items():
        summary = item.get("summary") or {}
        ranking.append(
            {
                "file": name,
                "missing_lines": int(summary.get("missing_lines") or 0),
                "num_statements": int(summary.get("num_statements") or 0),
                "percent_covered": round(float(summary.get("percent_covered") or 0.0), 2),
            }
        )
    ranking.sort(key=lambda entry: (-entry["missing_lines"], entry["file"]))
    return {
        "percent": round(float(totals.get("percent_covered") or 0.0), 2),
        "covered_lines": int(totals.get("covered_lines") or 0),
        "num_statements": int(totals.get("num_statements") or 0),
        "missing_lines": int(totals.get("missing_lines") or 0),
        "files": len(files),
        "top_missing": ranking[:10],
    }


def measure(root: Path) -> dict:
    data_dir = root / DATA_DIR
    data_dir.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["COVERAGE_FILE"] = str(data_dir / ".coverage")
    run = subprocess.run(
        [
            sys.executable,
            "-m",
            "coverage",
            "run",
            "--branch",
            f"--source={SOURCE}",
            "-m",
            "pytest",
            "-q",
            "-n",
            "0",
            *TARGETS,
        ],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if run.returncode != 0:
        tail = (run.stdout + run.stderr).strip().splitlines()[-5:]
        raise RuntimeError("coverage test run failed: " + " | ".join(tail))
    json_path = data_dir / "coverage.json"
    report = subprocess.run(
        [sys.executable, "-m", "coverage", "json", "-o", str(json_path), "--pretty-print"],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if report.returncode != 0:
        raise RuntimeError(f"coverage json failed: {report.stderr.strip()[-500:]}")
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    summary = summarize(payload)
    summary.update({"source": SOURCE, "targets": list(TARGETS)})
    return summary


def compare(current: dict, baseline: dict) -> list[str]:
    errors: list[str] = []
    expected = baseline.get("percent")
    if not isinstance(expected, (int, float)):
        return ["baseline has no coverage percentage"]
    drop = float(expected) - float(current.get("percent") or 0.0)
    if drop > TOLERANCE_PP:
        errors.append(f"coverage dropped {drop:.2f}pp ({current.get('percent')} < {expected})")
    if current.get("num_statements", 0) < int(baseline.get("num_statements") or 0):
        errors.append("measured statement count decreased")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--baseline", type=Path, default=BASELINE)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--check", action="store_true", help="re-run the subset and compare with the baseline")
    parser.add_argument("--no-run", action="store_true", help="with --check: only validate the baseline file")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    target = root / args.baseline
    if args.check and args.no_run:
        if not target.is_file():
            print(f"missing coverage baseline: {target}", file=sys.stderr)
            return 1
        payload = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(payload.get("percent"), (int, float)) or not payload.get("targets"):
            print("coverage baseline is malformed", file=sys.stderr)
            return 1
        print(f"coverage baseline: ok ({payload['percent']}% of {payload['num_statements']} statements)")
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
            print(f"missing coverage baseline: {target}", file=sys.stderr)
            return 1
        baseline = json.loads(target.read_text(encoding="utf-8"))
        errors = compare(current, baseline)
        if errors:
            for error in errors:
                print(f"error: {error}", file=sys.stderr)
            return 1
        print(f"coverage gate: ok ({current['percent']}% vs baseline {baseline['percent']}%)")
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
