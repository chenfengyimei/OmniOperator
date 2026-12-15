"""Verify the live schema inventory against DATA_MODEL.md.

Initializes a temporary clean-HEAD instance, reads the real SQLite schema and
checks that ``DATA_MODEL.md``'s current table/head header matches. ``--write``
snapshots the inventory (tables/indexes/triggers/head) for the fast lane.

Usage:
    uv run --no-sync python scripts/schema_report.py --write
    uv run --no-sync python scripts/schema_report.py --check
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = Path("docs/v/index/schema-report.json")
HEADER = re.compile(r"当前\s*\*\*(\d+)\s*张业务表，迁移头\s*`([^`]+)`\*\*")


def _load_db_perf():
    spec = importlib.util.spec_from_file_location("db_perf", ROOT / "scripts" / "db_perf.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


db_perf = _load_db_perf()


def data_model_header(text: str) -> dict | None:
    match = HEADER.search(text)
    if match is None:
        return None
    return {"tables": int(match.group(1)), "head": match.group(2)}


def measure(root: Path, keep: bool) -> dict:
    work = root / "temp" / "schema-report" / uuid.uuid4().hex
    home = work / "home"
    try:
        source = db_perf.export_head_source(root, work / "source")
        db_perf.init_instance(root, home, source)
        database = home / "data" / "omni.db"
        connection = sqlite3.connect(database)
        try:
            tables = sorted(
                str(row[0])
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                )
            )
            indexes = int(
                connection.execute(
                    "SELECT COUNT(*) FROM sqlite_master WHERE type='index' AND name NOT LIKE 'sqlite_%'"
                ).fetchone()[0]
            )
            triggers = int(
                connection.execute(
                    "SELECT COUNT(*) FROM sqlite_master WHERE type='trigger' AND name NOT LIKE 'sqlite_%'"
                ).fetchone()[0]
            )
            head = str(connection.execute("SELECT version_num FROM alembic_version").fetchone()[0])
            integrity = str(connection.execute("PRAGMA quick_check").fetchone()[0])
        finally:
            connection.close()
        header = data_model_header((root / "docs/v/reference/DATA_MODEL.md").read_text(encoding="utf-8"))
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=False
        ).stdout.strip()
        return {
            "schema": 1,
            "source_commit": commit,
            "tables": len(tables),
            "indexes": indexes,
            "triggers": triggers,
            "head": head,
            "integrity": integrity,
            "table_names": tables,
            "data_model_header": header,
        }
    finally:
        if not keep:
            shutil.rmtree(work, ignore_errors=True)


def audit(report: dict) -> list[str]:
    errors: list[str] = []
    if report.get("integrity") != "ok":
        errors.append(f"integrity check failed: {report.get('integrity')!r}")
    if not report.get("head"):
        errors.append("missing alembic head")
    header = report.get("data_model_header")
    if not header:
        errors.append("DATA_MODEL.md current header not found")
    else:
        if header["tables"] != report.get("tables"):
            errors.append(f"DATA_MODEL tables {header['tables']} != live {report.get('tables')}")
        if header["head"] != report.get("head"):
            errors.append(f"DATA_MODEL head {header['head']} != live {report.get('head')}")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--baseline", type=Path, default=BASELINE)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--keep", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    target = root / args.baseline
    try:
        report = measure(root, args.keep or args.check)
    except (RuntimeError, sqlite3.Error) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    errors = audit(report)
    if args.write:
        if errors:
            for error in errors:
                print(f"error: {error}", file=sys.stderr)
            return 1
        payload = {
            key: report[key]
            for key in (
                "schema",
                "source_commit",
                "tables",
                "indexes",
                "triggers",
                "head",
                "integrity",
                "data_model_header",
                "table_names",
            )
        }
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"wrote {target} ({report['tables']} tables, head {report['head']})")
        return 0
    if args.check:
        if not target.is_file():
            print(f"missing schema baseline: {target}", file=sys.stderr)
            return 1
        baseline = json.loads(target.read_text(encoding="utf-8"))
        for key in ("tables", "indexes", "triggers", "head"):
            if report.get(key) != baseline.get(key):
                errors.append(f"schema baseline {key} mismatch: live {report.get(key)} != baseline {baseline.get(key)}")
        if report.get("table_names") != baseline.get("table_names"):
            errors.append("schema baseline table list mismatch")
        if errors:
            for error in errors:
                print(f"error: {error}", file=sys.stderr)
            return 1
        print(
            f"schema report: ok ({report['tables']} tables/{report['indexes']} indexes/"
            f"{report['triggers']} triggers, head {report['head']}, DATA_MODEL matches)"
        )
        return 0
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
