"""Run the privacy/retention/erasure drill and write a desensitized receipt.

The drill executes a curated set of offline V2 core tests (retention preview,
audit/event/execution pruning, persona growth erasure) against real SQLite
databases under temporary homes. Raw JUnit/logs stay in the local temp directory;
only counts/commands/hashes belong in the committed receipt.

Usage:
    uv run --no-sync python scripts/privacy_drill.py --output docs/v/evidence/privacy-drill-2026-12-15.json
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import shutil
import subprocess
import sys
import time
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = (
    "agent/tests/v2/core/test_v2_persona_growth_erasure.py",
    "agent/tests/v2/core/test_v2_retention_preview.py",
    "agent/tests/v2/core/test_v2_audit_pruning.py",
    "agent/tests/v2/core/test_v2_event_pruning.py",
    "agent/tests/v2/core/test_v2_execution_pruning.py",
)


def parse_junit(path: Path) -> dict:
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == "testsuite" else list(root.findall("testsuite"))
    totals = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    for suite in suites:
        for key in totals:
            totals[key] += int(suite.attrib.get(key) or 0)
    return {**totals, "passed": totals["tests"] - totals["failures"] - totals["errors"] - totals["skipped"]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--keep", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    work = root / "temp" / "privacy-drill" / uuid.uuid4().hex
    junit = work / "junit.xml"
    work.mkdir(parents=True, exist_ok=True)
    command = [sys.executable, "-m", "pytest", "-q", "-n", "0", *FILES, f"--junitxml={junit}"]
    started = time.monotonic()
    result = subprocess.run(
        command, check=False, cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    seconds = round(time.monotonic() - started, 2)
    counts = (
        parse_junit(junit) if junit.is_file() else {"tests": 0, "failures": 0, "errors": 0, "skipped": 0, "passed": 0}
    )
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=False
    ).stdout.strip()
    ok = result.returncode == 0 and counts["failures"] == 0 and counts["errors"] == 0 and counts["tests"] > 0
    receipt = {
        "format": "omni-privacy-drill-1",
        "date": dt.date.today().isoformat(),
        "scope": (
            "curated offline V2 retention/erasure/pruning tests against real SQLite temp homes; "
            "not a full suite; candidate 1.1.0 evidence unaffected"
        ),
        "commit": commit,
        "files": list(FILES),
        "command": ["pytest", "-q", "-n", "0", *FILES],
        "counts": counts,
        "seconds": seconds,
        "exit_code": result.returncode,
        "passed": ok,
        "raw_output": "kept under local temp/privacy-drill (not committed)" if args.keep else "removed after run",
        "known_open_items": [
            "180-day summary cleanup pending owner decision (12.3)",
            "backup encryption pending D-08 (12.4)",
            "classification precision pending 12.5 review",
        ],
    }
    if args.output is not None:
        target = args.output if args.output.is_absolute() else root / args.output
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(receipt, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"wrote {target}")
    print(
        f"privacy drill: {'ok' if ok else 'FAILED'} ({counts['tests']} tests, {counts['failures']} failed, {seconds}s)"
    )
    if not args.keep:
        shutil.rmtree(work, ignore_errors=True)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
