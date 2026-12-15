"""Audit generated baselines: exact index freshness and measurement commit drift.

- ``docs/v/index/project.json`` must match a fresh ``build_index`` of recorded
  source (source_sha256 and module/file/endpoint/tool counts);
- every baseline that records a ``source_commit``/``commit`` is reported as
  fresh or measured at an older commit (informational; ``--strict-freshness``
  turns stale measurement commits into failures).

Usage:
    uv run --no-sync python scripts/baseline_audit.py --check
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX = Path("docs/v/index")
COMMIT = re.compile(r"^[0-9a-f]{40}$")
COMMIT_KEYS = ("source_commit", "commit")


def head_commit(root: Path) -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=False
    ).stdout.strip()


def collect_commits(value: object, path: str = "") -> dict[str, list[str]]:
    result: dict[str, list[str]] = {}
    if isinstance(value, dict):
        for key, item in value.items():
            full = f"{path}.{key}" if path else key
            if key in COMMIT_KEYS and isinstance(item, str) and COMMIT.fullmatch(item):
                result.setdefault(full, []).append(item)
            else:
                for nested, commits in collect_commits(item, full).items():
                    result.setdefault(nested, []).extend(commits)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            for nested, commits in collect_commits(item, f"{path}[{index}]").items():
                result.setdefault(nested, []).extend(commits)
    return {key: sorted(set(commits)) for key, commits in result.items()}


def compare_project(stored: dict, fresh: dict) -> list[str]:
    errors: list[str] = []
    if stored.get("source_sha256") != fresh.get("source_sha256"):
        errors.append(
            f"project.json source_sha256 is stale: {stored.get('source_sha256')} != {fresh.get('source_sha256')}"
        )
    for key in ("modules", "files", "endpoints", "declared_tools"):
        old = len(stored.get(key) or [])
        new = len(fresh.get(key) or [])
        if old != new:
            errors.append(f"project.json {key} count is stale: {old} != fresh {new}")
    return errors


def freshness(index_dir: Path, head: str) -> dict:
    stale: dict[str, list[str]] = {}
    fresh: list[str] = []
    for path in sorted(index_dir.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        commits = collect_commits(payload)
        values = sorted({commit for found in commits.values() for commit in found})
        if not values:
            continue
        if all(value == head for value in values):
            fresh.append(path.name)
        else:
            stale[path.name] = values
    return {"fresh": fresh, "stale": stale, "head": head}


def audit(root: Path, *, strict_freshness: bool = False) -> dict:
    from omni.system.catalog import build_index

    index_dir = root / INDEX
    errors: list[str] = []
    project_path = index_dir / "project.json"
    if project_path.is_file():
        stored = json.loads(project_path.read_text(encoding="utf-8"))
        errors.extend(compare_project(stored, build_index(root)))
    else:
        errors.append("missing docs/v/index/project.json")
    info = freshness(index_dir, head_commit(root))
    if strict_freshness:
        for name, commits in info["stale"].items():
            errors.append(f"{name} measured at older commit(s): {commits}")
    return {"errors": errors, **info}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--strict-freshness", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    result = audit(root, strict_freshness=args.strict_freshness)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    if result["errors"]:
        for error in result["errors"]:
            print(f"error: {error}", file=sys.stderr)
        return 1
    if args.check:
        print(
            f"baseline audit: ok ({len(result['fresh'])} fresh-commit baselines, "
            f"{len(result['stale'])} measured at older commits)"
        )
        return 0
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
