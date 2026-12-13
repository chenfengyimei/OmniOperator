"""Code-health ratchet for ``agent/src``.

Rules (ratchet: existing debt may only shrink):
- no file above 2,000 lines unless listed as a frozen exception whose baseline
  line count must not grow;
- no function above 300 lines unless listed as a frozen exception;
- no ``TODO``/``FIXME``/``HACK`` marker comments (case-sensitive, ``TODO_LIST``
  constants are not markers).

Usage:
    uv run --no-sync python scripts/code_health.py           # write baseline
    uv run --no-sync python scripts/code_health.py --check   # CI gate
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = Path("docs/v/index/code-health.json")
SOURCE_PREFIX = "agent/src/omni/"
FILE_LIMIT = 2000
FUNCTION_LIMIT = 300
MARKER_PATTERN = re.compile(r"\b(TODO|FIXME|HACK)\b")


def tracked_source_files(root: Path) -> list[str]:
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


def line_count(path: Path) -> int:
    with path.open("rb") as handle:
        return sum(1 for _ in handle)


def function_spans(text: str, filename: str = "<memory>") -> list[tuple[str, int, int]]:
    """Return ``(qualified_name, line, span)`` for every function/method."""
    try:
        tree = ast.parse(text, filename=filename)
    except SyntaxError:
        return []

    spans: list[tuple[str, int, int]] = []

    def visit(node: ast.AST, prefix: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                name = f"{prefix}{child.name}"
                end = child.end_lineno or child.lineno
                spans.append((name, child.lineno, end - child.lineno + 1))
                visit(child, f"{name}.")
            elif isinstance(child, ast.ClassDef):
                visit(child, f"{prefix}{child.name}.")

    visit(tree, "")
    return spans


def count_markers(text: str) -> int:
    total = 0
    for line in text.splitlines():
        if "TODO_LIST" in line:
            continue
        total += len(MARKER_PATTERN.findall(line))
    return total


def scan(root: Path) -> dict:
    files = tracked_source_files(root)
    file_lines: dict[str, int] = {}
    function_violations: list[dict] = []
    markers = 0
    for name in files:
        path = root / name
        text = path.read_text(encoding="utf-8", errors="ignore")
        lines = line_count(path)
        file_lines[name] = lines
        markers += count_markers(text)
        for qualified, start, span in function_spans(text, name):
            if span > FUNCTION_LIMIT:
                function_violations.append({"file": name, "function": qualified, "line": start, "lines": span})
    return {
        "schema": 1,
        "limits": {"file_lines": FILE_LIMIT, "function_lines": FUNCTION_LIMIT},
        "source": {"files": len(files), "lines": sum(file_lines.values())},
        "file_exceptions": {},
        "function_exceptions": [],
        "markers": markers,
        "file_lines": {name: count for name, count in sorted(file_lines.items()) if count > 1000},
        "function_violations": function_violations,
    }


def build_baseline(report: dict) -> dict:
    baseline = {
        "schema": 1,
        "limits": report["limits"],
        "source": report["source"],
        "markers": report["markers"],
        "file_exceptions": {name: count for name, count in report["file_lines"].items() if count > FILE_LIMIT},
        "function_exceptions": [
            {"file": item["file"], "function": item["function"], "lines": item["lines"]}
            for item in report["function_violations"]
        ],
        "file_lines": {
            name: count
            for name, count in report["file_lines"].items()
            if name in {item["file"] for item in report["function_violations"]} or count > FILE_LIMIT
        },
    }
    return baseline


def compare(report: dict, baseline: dict) -> list[str]:
    errors: list[str] = []
    if baseline.get("limits") != report["limits"]:
        errors.append("limits changed; update the baseline deliberately")
    exceptions = baseline.get("file_exceptions") or {}
    for name, count in report["file_lines"].items():
        if count > FILE_LIMIT and name not in exceptions:
            errors.append(f"file exceeds {FILE_LIMIT} lines: {name} ({count})")
        elif name in exceptions and count > exceptions[name]:
            errors.append(f"frozen exception grew: {name} ({count} > {exceptions[name]})")
    function_exceptions = {
        (item["file"], item["function"]): item["lines"] for item in baseline.get("function_exceptions") or []
    }
    for item in report["function_violations"]:
        key = (item["file"], item["function"])
        if key not in function_exceptions:
            errors.append(
                f"function exceeds {FUNCTION_LIMIT} lines: {item['file']}::{item['function']} ({item['lines']})"
            )
        elif item["lines"] > function_exceptions[key]:
            errors.append(
                f"frozen function exception grew: {item['file']}::{item['function']} "
                f"({item['lines']} > {function_exceptions[key]})"
            )
    if report["markers"] > (baseline.get("markers") or 0):
        errors.append(f"TODO/FIXME/HACK markers increased: {report['markers']} > {baseline.get('markers')}")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--baseline", type=Path, default=BASELINE)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    target = root / args.baseline
    report = scan(root)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    if args.check:
        if not target.is_file():
            print(f"missing code-health baseline: {target}", file=sys.stderr)
            return 1
        baseline = json.loads(target.read_text(encoding="utf-8"))
        errors = compare(report, baseline)
        if errors:
            for error in errors:
                print(f"error: {error}", file=sys.stderr)
            return 1
        print(
            f"code health: ok ({report['source']['files']} files, "
            f"{len(report['file_lines'])} tracked files >1000 lines, {report['markers']} markers)"
        )
        return 0
    baseline = build_baseline(report)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(baseline, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
