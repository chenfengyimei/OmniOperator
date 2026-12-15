"""Generate deterministic documentation metrics from the tracked worktree.

The metrics are the single source for counts quoted in docs (pages, features,
tests, migrations, source size). ``--check`` fails when the committed JSON is
stale, so docs cannot silently drift from the code.

Usage:
    uv run --no-sync python scripts/doc_metrics.py
    uv run --no-sync python scripts/doc_metrics.py --check
    uv run --no-sync python scripts/doc_metrics.py --json

Only tracked files are counted (``git ls-files``); untracked in-flight work is
excluded so a metrics baseline can be committed on a task branch.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = Path("docs/v/index/doc-metrics.json")
TEST_PATTERN = re.compile(r"^\s*(?:async\s+)?def\s+test_", re.MULTILINE)
DATA_PAGE_PATTERN = re.compile(r'data-page="([^"]+)"')


def tracked_files(root: Path) -> list[str]:
    result = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        raise SystemExit(f"git ls-files failed: {result.stderr.strip()}")
    return [name for name in result.stdout.split("\0") if name]


def summarize_python(root: Path, files: list[str], prefix: str) -> dict:
    selected = [name for name in files if name.startswith(prefix) and name.endswith(".py")]
    return {"files": len(selected)}


def summarize_tests(root: Path, files: list[str]) -> dict:
    selected = [
        name
        for name in files
        if name.startswith("agent/tests/") and Path(name).name.startswith("test_") and name.endswith(".py")
    ]
    functions = 0
    for name in selected:
        functions += len(TEST_PATTERN.findall((root / name).read_text(encoding="utf-8", errors="ignore")))
    return {"files": len(selected), "functions": functions}


def summarize_migrations(root: Path, files: list[str]) -> dict:
    selected = sorted(
        name
        for name in files
        if name.startswith("agent/src/omni/adapters/persistence/migrations/versions/") and name.endswith(".py")
    )
    head = Path(selected[-1]).stem if selected else ""
    return {"count": len(selected), "head": head}


def summarize_workweb(root: Path, files: list[str]) -> dict:
    directory = "WorkWeb/ui/"
    selected = [name for name in files if name.startswith(directory)]
    index = root / "WorkWeb/ui/index.html"
    pages = len(set(DATA_PAGE_PATTERN.findall(index.read_text(encoding="utf-8")))) if index.is_file() else 0
    directory_json = root / "WorkWeb/ui/feature-directory.json"
    features = groups = legacy = 0
    if directory_json.is_file():
        payload = json.loads(directory_json.read_text(encoding="utf-8"))
        features = len(payload.get("features") or [])
        groups = len(payload.get("groups") or [])
        legacy = len(payload.get("legacy_pages") or [])
    return {
        "ui_files": len(selected),
        "pages": pages,
        "features": features,
        "groups": groups,
        "legacy_pages": legacy,
    }


def summarize_docs(root: Path, files: list[str]) -> dict:
    selected = [name for name in files if name.startswith("docs/v/")]
    evidence = [name for name in selected if name.startswith("docs/v/evidence/")]
    return {
        "files": len(selected),
        "evidence_files": len(evidence),
    }


def summarize_project_index(root: Path) -> dict:
    """Build the index form source instead of reading a possibly dirty project.json.

    The committed project.json belongs to the indexed worktree and can be stale
    or modified by another session; deriving counts here keeps doc metrics tied
    to the tracked source.
    """
    from omni.system.catalog import build_index

    payload = build_index(root)
    return {
        "modules": len(payload.get("modules") or []),
        "files": len(payload.get("files") or []),
        "endpoints": len(payload.get("endpoints") or []),
        "declared_tools": len(payload.get("declared_tools") or []),
    }


def collect(root: Path) -> dict:
    files = tracked_files(root)
    return {
        "schema": 1,
        "source": summarize_python(root, files, "agent/src/"),
        "tests": summarize_tests(root, files),
        "migrations": summarize_migrations(root, files),
        "workweb": summarize_workweb(root, files),
        "docs": summarize_docs(root, files),
        "project_index": summarize_project_index(root),
    }


def render(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--check", action="store_true", help="fail when the committed metrics are stale")
    parser.add_argument("--json", action="store_true", help="print the metrics JSON to stdout")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    target = root / args.output
    payload = collect(root)
    text = render(payload)
    if args.json:
        print(text, end="")
    if args.check:
        if not target.is_file():
            print(f"missing metrics baseline: {target}", file=sys.stderr)
            return 1
        if target.read_text(encoding="utf-8") != text:
            print(f"stale metrics baseline: {target}", file=sys.stderr)
            return 1
        print(f"doc metrics: ok ({payload['source']['files']} source files, {payload['tests']['functions']} tests)")
        return 0
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
