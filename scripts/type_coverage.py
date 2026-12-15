"""Track strict-Pyright coverage of agent/src without running a type check.

The strict config lists files explicitly; this script reports how much of
``agent/src/omni`` is covered, ratchets the covered count/percentage against a
baseline, and fails when included paths no longer exist.

Usage:
    uv run --no-sync python scripts/type_coverage.py --write
    uv run --no-sync python scripts/type_coverage.py --check
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = Path("docs/v/index/type-coverage.json")
CONFIG = Path("pyrightconfig.strict.json")
SOURCE_PREFIX = "agent/src/omni/"
V2_LAYERS = ("domain", "application", "adapters", "composition")
V2_PREFIXES = tuple(f"{SOURCE_PREFIX}{layer}/" for layer in V2_LAYERS)


def tracked_sources(root: Path) -> list[str]:
    result = subprocess.run(
        ["git", "ls-files", "-z", SOURCE_PREFIX],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        raise SystemExit(f"git ls-files failed: {result.stderr.strip()}")
    return sorted(name for name in result.stdout.split("\0") if name.endswith(".py"))


def strict_includes(root: Path) -> list[str]:
    payload = json.loads((root / CONFIG).read_text(encoding="utf-8"))
    include = payload.get("include") or []
    if not isinstance(include, list):
        raise SystemExit("pyrightconfig.strict.json include must be a list")
    return sorted(str(name).replace("\\", "/") for name in include)


def directory_of(path: str) -> str:
    relative = path.removeprefix(SOURCE_PREFIX)
    return relative.split("/", 1)[0] if "/" in relative else "(root)"


def build_report(root: Path) -> dict:
    sources = tracked_sources(root)
    includes = strict_includes(root)
    source_set = set(sources)
    covered = [name for name in includes if name in source_set]
    missing = [name for name in includes if name not in source_set]
    covered_set = set(covered)
    uncovered = [name for name in sources if name not in covered_set]
    by_dir: dict[str, dict] = {}
    for name in uncovered:
        entry = by_dir.setdefault(directory_of(name), {"uncovered": 0, "total": 0})
        entry["uncovered"] += 1
    for name in sources:
        entry = by_dir.setdefault(directory_of(name), {"uncovered": 0, "total": 0})
        entry["total"] += 1
    percent = round(len(covered) / len(sources) * 100, 2) if sources else 0.0
    v2_sources = [name for name in sources if name.startswith(V2_PREFIXES)]
    v2_covered = [name for name in covered if name.startswith(V2_PREFIXES)]
    v2_percent = round(len(v2_covered) / len(v2_sources) * 100, 2) if v2_sources else 0.0
    return {
        "schema": 1,
        "config": {"path": str(CONFIG), "sha256": hashlib.sha256((root / CONFIG).read_bytes()).hexdigest()},
        "source_files": len(sources),
        "strict_files": len(covered),
        "percent": percent,
        "v2": {
            "layers": list(V2_LAYERS),
            "source_files": len(v2_sources),
            "strict_files": len(v2_covered),
            "percent": v2_percent,
        },
        "missing_files": missing,
        "by_directory": dict(sorted(by_dir.items(), key=lambda item: -item[1]["uncovered"])),
    }


def compare(current: dict, baseline: dict) -> list[str]:
    errors: list[str] = []
    if current.get("missing_files"):
        errors.append(f"strict include references missing files: {current['missing_files'][:3]}")
    expected_files = int(baseline.get("strict_files") or 0)
    if current.get("strict_files", 0) < expected_files:
        errors.append(f"strict file count decreased: {current['strict_files']} < {expected_files}")
    expected_percent = float(baseline.get("percent") or 0.0)
    if float(current.get("percent") or 0.0) < expected_percent - 0.5:
        errors.append(f"strict coverage dropped: {current['percent']}% < {expected_percent}%")
    expected_v2 = baseline.get("v2") or {}
    current_v2 = current.get("v2") or {}
    if expected_v2:
        if int(current_v2.get("strict_files") or 0) < int(expected_v2.get("strict_files") or 0):
            errors.append(
                f"V2 strict file count decreased: {current_v2.get('strict_files')} < {expected_v2.get('strict_files')}"
            )
        if float(current_v2.get("percent") or 0.0) < float(expected_v2.get("percent") or 0.0) - 1.0:
            errors.append(f"V2 strict coverage dropped: {current_v2.get('percent')}% < {expected_v2.get('percent')}%")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--baseline", type=Path, default=BASELINE)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    target = root / args.baseline
    report = build_report(root)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    if args.check:
        if not target.is_file():
            print(f"missing type-coverage baseline: {target}", file=sys.stderr)
            return 1
        baseline = json.loads(target.read_text(encoding="utf-8"))
        errors = compare(report, baseline)
        if errors:
            for error in errors:
                print(f"error: {error}", file=sys.stderr)
            return 1
        print(
            f"type coverage: ok ({report['strict_files']}/{report['source_files']} files, {report['percent']}%; "
            f"V2 {report['v2']['strict_files']}/{report['v2']['source_files']} = {report['v2']['percent']}%)"
        )
        return 0
    if args.write:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"wrote {target}")
        return 0
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
