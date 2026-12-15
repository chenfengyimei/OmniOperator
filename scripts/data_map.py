"""Generate/verify the table-level data map for privacy and retention governance.

Maps every metadata table to its schema module, a coarse category and a default
sensitivity. New tables must be classified (via ``--write``) before the fast
lane passes; existing per-table overrides are preserved across ``--write``.

Usage:
    uv run --no-sync python scripts/data_map.py --write
    uv run --no-sync python scripts/data_map.py --check
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = Path("docs/v/index/data-map.json")
SCHEMA_DIR = Path("agent/src/omni/adapters/persistence/schema")
CATEGORIES = {
    "identity": ("personal", "medium"),
    "execution": ("content", "medium"),
    "memory": ("personal", "medium"),
    "documents": ("content", "medium"),
    "actions": ("audit", "medium"),
    "retention": ("audit", "medium"),
    "delivery": ("operational", "low"),
    "routing": ("operational", "low"),
    "owa": ("content", "medium"),
    "schedules": ("operational", "low"),
    "channels": ("external", "medium"),
    "platform": ("operational", "low"),
    "extensions": ("operational", "low"),
    "security": ("credential", "high"),
}
SKIP_FILES = {"__init__.py", "base.py", "patches.py"}


def table_modules(root: Path, tables: set[str]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for path in sorted((root / SCHEMA_DIR).glob("*.py")):
        if path.name in SKIP_FILES:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            names: list[str] = []
            if isinstance(node, ast.Assign):
                names = [target.id for target in node.targets if isinstance(target, ast.Name)]
            elif isinstance(node, ast.FunctionDef):
                names = [node.name]
            for name in names:
                if name in tables:
                    mapping[name] = path.stem
    return mapping


def build(root: Path, existing: dict | None = None) -> dict:
    from omni.adapters.persistence import schema

    tables = set(schema.metadata.tables)
    modules = table_modules(root, tables)
    missing_modules = sorted(tables - set(modules))
    if missing_modules:
        raise SystemExit(f"tables without a schema module: {missing_modules[:10]}")
    old = (existing or {}).get("tables") or {}
    rows: dict[str, dict] = {}
    for name in sorted(tables):
        module = modules[name]
        category, sensitivity = CATEGORIES.get(module, ("operational", "low"))
        previous = old.get(name) or {}
        rows[name] = {
            "module": module,
            "category": previous.get("category", category),
            "sensitivity": previous.get("sensitivity", sensitivity),
        }
    return {
        "schema": 1,
        "source": "agent/src/omni/adapters/persistence/schema",
        "categories": {
            name: {"category": cat, "sensitivity": sens} for name, (cat, sens) in sorted(CATEGORIES.items())
        },
        "counts": dict(sorted(Counter(row["category"] for row in rows.values()).items())),
        "tables": rows,
    }


def validate(payload: dict, tables: set[str]) -> list[str]:
    errors: list[str] = []
    mapped = set((payload.get("tables") or {}).keys())
    missing = sorted(tables - mapped)
    unknown = sorted(mapped - tables)
    if missing:
        errors.append(f"unclassified tables ({len(missing)}): {missing[:10]}")
    if unknown:
        errors.append(f"data map references unknown tables ({len(unknown)}): {unknown[:10]}")
    allowed = {"low", "medium", "high"}
    allowed_categories = {"personal", "content", "operational", "credential", "audit", "external"}
    for name, row in (payload.get("tables") or {}).items():
        if row.get("sensitivity") not in allowed:
            errors.append(f"{name}: invalid sensitivity {row.get('sensitivity')!r}")
        if row.get("category") not in allowed_categories:
            errors.append(f"{name}: invalid category {row.get('category')!r}")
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
    existing = json.loads(target.read_text(encoding="utf-8")) if target.is_file() else None
    payload = build(root, existing)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    if args.write:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"wrote {target} ({len(payload['tables'])} tables, categories {payload['counts']})")
        return 0
    if args.check:
        if not target.is_file():
            print(f"missing data map: {target}", file=sys.stderr)
            return 1
        stored = json.loads(target.read_text(encoding="utf-8"))
        errors = validate(stored, set(payload["tables"]))
        if stored.get("tables") != payload["tables"]:
            for name in sorted(set(stored["tables"]) | set(payload["tables"])):
                if stored["tables"].get(name) != payload["tables"].get(name):
                    errors.append(
                        f"{name}: data map entry is stale (run --write); map={stored['tables'].get(name)} live={payload['tables'].get(name)}"
                    )
                    if len(errors) > 20:
                        break
        if errors:
            for error in errors:
                print(f"error: {error}", file=sys.stderr)
            return 1
        print(f"data map: ok ({len(stored['tables'])} tables; {stored.get('counts')})")
        return 0
    print(json.dumps(payload, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
