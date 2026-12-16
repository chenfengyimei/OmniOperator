"""Lint Alembic migrations: naming, single head, frozen history, destructive-change approval.

Rules:
- files match ``vNNNN.py`` and ``revision == "v2_NNNN"`` with matching digits;
- every migration has ``revision``/``down_revision``; no duplicate revisions;
- exactly one head; all ``down_revision`` references resolve;
- baseline files are immutable (sha256 unchanged, none missing);
- new migrations must not contain destructive operations unless marked with
  ``migration-lint: destructive-approved=<reason>``.

Usage:
    uv run --no-sync python scripts/migration_lint.py --check
    uv run --no-sync python scripts/migration_lint.py --write
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = Path("docs/v/index/migration-baseline.json")
VERSIONS = Path("agent/src/omni/adapters/persistence/migrations/versions")
NAME = re.compile(r"^v(\d{4})\.py$")
REVISION = re.compile(r"^v2_(\d{4})$")
APPROVAL = re.compile(r"migration-lint:\s*destructive-approved", re.IGNORECASE)
DESTRUCTIVE = (
    "drop_table",
    "drop_column",
    "drop_constraint",
    "alter_column",
    "DROP TABLE",
    "DROP COLUMN",
    "DELETE FROM",
    "TRUNCATE",
)


def _literal(node: ast.AST) -> object:
    try:
        return ast.literal_eval(node)
    except (ValueError, SyntaxError):
        return None


def _digest(path: Path) -> str:
    # Repositories can be checked out with CRLF on some hosts; migration identity
    # must not depend on the local line-ending conversion.
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def read_meta(path: Path) -> dict:
    source = path.read_text(encoding="utf-8")
    revision = None
    down: object = None
    try:
        tree = ast.parse(source)
    except SyntaxError:
        tree = None
    if tree is not None:
        for node in tree.body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                name = node.targets[0].id
                if name == "revision":
                    revision = _literal(node.value)
                elif name == "down_revision":
                    down = _literal(node.value)
    return {
        "file": path.name,
        "revision": revision,
        "down_revision": down,
        "sha256": _digest(path),
        "destructive": [token for token in DESTRUCTIVE if token.casefold() in source.casefold()],
        "approved": bool(APPROVAL.search(source)),
    }


def scan(root: Path, versions: Path = VERSIONS) -> list[dict]:
    return [read_meta(path) for path in sorted((root / versions).glob("v*.py"))]


def _downs(value: object) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple)):
        return [str(item) for item in value]
    return []


def structural(entries: list[dict]) -> tuple[list[str], str]:
    errors: list[str] = []
    revisions: dict[str, dict] = {}
    for entry in entries:
        name = entry["file"]
        match = NAME.match(name)
        revision = entry["revision"]
        if match is None:
            errors.append(f"{name}: file name must match vNNNN.py")
        if not isinstance(revision, str) or not REVISION.match(revision):
            errors.append(f"{name}: revision must be v2_NNNN, got {revision!r}")
        elif match is not None and REVISION.match(revision).group(1) != match.group(1):  # type: ignore[union-attr]
            errors.append(f"{name}: file digits do not match revision {revision}")
        if revision in revisions:
            errors.append(f"{name}: duplicate revision {revision}")
        elif isinstance(revision, str):
            revisions[revision] = entry
    referenced: set[str] = set()
    for entry in entries:
        for parent in _downs(entry["down_revision"]):
            referenced.add(parent)
            if parent not in revisions:
                errors.append(f"{entry['file']}: down_revision {parent} is unknown")
    heads = sorted(set(revisions) - referenced)
    head = heads[0] if len(heads) == 1 else ""
    if len(heads) != 1:
        errors.append(f"expected exactly one head, found {len(heads)}: {heads}")
    return errors, head


def lint(root: Path, baseline: dict | None, *, check_baseline: bool = True) -> dict:
    entries = scan(root)
    errors, head = structural(entries)
    known = dict(baseline.get("migrations") or {}) if baseline else {}
    if not check_baseline and baseline is not None:
        for entry in entries:
            if entry["file"] not in known and entry["destructive"] and not entry["approved"]:
                errors.append(
                    f"{entry['file']}: destructive operations {entry['destructive']} need "
                    "'migration-lint: destructive-approved=<reason>'"
                )
    if check_baseline:
        current = {entry["file"]: entry["sha256"] for entry in entries}
        for name, digest in known.items():
            if name not in current:
                errors.append(f"{name}: baseline migration is missing")
            elif current[name] != digest:
                errors.append(f"{name}: published migration was modified")
        for entry in entries:
            if entry["file"] not in known:
                if entry["destructive"] and not entry["approved"]:
                    errors.append(
                        f"{entry['file']}: destructive operations {entry['destructive']} need "
                        "'migration-lint: destructive-approved=<reason>'"
                    )
                elif entry["file"] not in known:
                    errors.append(f"{entry['file']}: new migration not in baseline (run --write)")
        if head and head != baseline.get("head"):
            errors.append(f"head changed: {head} != baseline {baseline.get('head')}")
    return {
        "schema": 1,
        "count": len(entries),
        "head": head,
        "migrations": {entry["file"]: entry["sha256"] for entry in entries},
        "errors": errors,
    }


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
    if args.write:
        existing = json.loads(target.read_text(encoding="utf-8")) if target.is_file() else None
        payload = lint(root, existing, check_baseline=False)
        if payload["errors"]:
            for error in payload["errors"]:
                print(f"error: {error}", file=sys.stderr)
            return 1
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(
                {"schema": 1, "head": payload["head"], "count": payload["count"], "migrations": payload["migrations"]},
                ensure_ascii=False,
                indent=1,
            )
            + "\n",
            encoding="utf-8",
            newline="\n",
        )
        print(f"wrote {target} ({payload['count']} migrations, head {payload['head']})")
        return 0
    baseline = None
    if target.is_file():
        baseline = json.loads(target.read_text(encoding="utf-8"))
    payload = lint(root, baseline, check_baseline=True)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    errors = list(payload["errors"])
    if baseline is None:
        errors.append(f"missing migration baseline: {target}")
    if errors:
        for error in errors:
            print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"migrations: ok ({payload['count']} migrations, head {payload['head']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
