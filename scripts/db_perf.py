"""Initialize a temporary instance and record database-level performance metrics.

Measures offline, without starting the web server or calling a model:

- ``init_ms``: ``python -m omni --home <tmp> init`` wall time;
- database file size/pages, journal mode, table/index/trigger counts;
- Alembic head, ``PRAGMA quick_check`` result and time.

The temp home is removed afterwards unless ``--keep`` is passed.

Usage:
    uv run --no-sync python scripts/db_perf.py --write
    uv run --no-sync python scripts/db_perf.py --check
"""

from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = Path("docs/v/index/db-baseline.json")
THRESHOLDS = {
    "init_ms": 15000,
    "tables_min": 180,
    "indexes_min": 100,
    "db_bytes_max": 16 * 1024 * 1024,
}
QUERY_PLANS: dict[str, tuple[str, tuple[object, ...]]] = {
    "sessions": ("SELECT * FROM sessions WHERE agent_id = ? ORDER BY id DESC LIMIT 50", ("agent",)),
    "messages": (
        "SELECT * FROM messages WHERE agent_id = ? AND session_id = ? ORDER BY seq DESC LIMIT 50",
        ("agent", "session"),
    ),
    "runs": (
        "SELECT * FROM runs WHERE agent_id = ? AND session_id = ? ORDER BY id DESC LIMIT 50",
        ("agent", "session"),
    ),
    "model_calls": (
        "SELECT * FROM model_calls WHERE agent_id = ? AND run_id = ? ORDER BY id DESC LIMIT 100",
        ("agent", "run"),
    ),
    "settings": ("SELECT * FROM settings WHERE agent_id = ? LIMIT 1", ("agent",)),
}


def scan_plan(plan: list[str]) -> list[str]:
    """Return problems with a SQLite ``EXPLAIN QUERY PLAN`` result."""
    text = " | ".join(plan).casefold()
    if not text:
        return ["empty plan"]
    problems: list[str] = []
    if "scan " in text and "search " not in text:
        problems.append("full table scan")
    indexed = "using index" in text or "using covering index" in text or "using integer primary key" in text
    if not indexed:
        problems.append("no index used")
    return problems


def explain_plans(connection: sqlite3.Connection) -> dict:
    plans: dict[str, list[str]] = {}
    errors: list[str] = []
    for name, (sql, parameters) in QUERY_PLANS.items():
        try:
            rows = connection.execute("EXPLAIN QUERY PLAN " + sql, parameters).fetchall()
        except sqlite3.Error as exc:
            errors.append(f"{name}: {exc}")
            continue
        plan = [str(row[3]) for row in rows]
        plans[name] = plan
        errors.extend(f"{name}: {problem}" for problem in scan_plan(plan))
    return {"query_plans": plans, "query_plan_errors": errors}


def export_head_source(root: Path, work: Path) -> Path:
    """Export ``agent/src`` from the committed HEAD so untracked in-flight files do not leak in."""
    result = subprocess.run(
        ["git", "archive", "--format=tar", "HEAD", "agent/src"],
        cwd=root,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"git archive failed: {result.stderr.decode(errors='replace')[-400:]}")
    work.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(result.stdout)) as archive:
        archive.extractall(work, filter="data")
    return work / "agent" / "src"


def init_instance(root: Path, home: Path, pythonpath: Path | None = None) -> float:
    home.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    if pythonpath is not None:
        env["PYTHONPATH"] = str(pythonpath) + os.pathsep + env.get("PYTHONPATH", "")
    started = time.monotonic()
    result = subprocess.run(
        [sys.executable, "-m", "omni", "--home", str(home), "init"],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        env=env,
    )
    elapsed = (time.monotonic() - started) * 1000
    if result.returncode != 0:
        raise RuntimeError(f"init failed ({result.returncode}): {result.stderr.strip()[-800:]}")
    return round(elapsed, 1)


def summarize(connection: sqlite3.Connection, db_bytes: int) -> dict:
    def scalar(sql: str) -> object:
        row = connection.execute(sql).fetchone()
        return row[0] if row else None

    journal_mode = str(scalar("PRAGMA journal_mode"))
    page_size = int(scalar("PRAGMA page_size") or 0)
    page_count = int(scalar("PRAGMA page_count") or 0)
    started = time.monotonic()
    integrity = str(scalar("PRAGMA quick_check"))
    integrity_ms = round((time.monotonic() - started) * 1000, 1)
    tables = int(scalar("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'") or 0)
    indexes = int(scalar("SELECT COUNT(*) FROM sqlite_master WHERE type='index' AND name NOT LIKE 'sqlite_%'") or 0)
    triggers = int(scalar("SELECT COUNT(*) FROM sqlite_master WHERE type='trigger' AND name NOT LIKE 'sqlite_%'") or 0)
    try:
        alembic_head = str(scalar("SELECT version_num FROM alembic_version LIMIT 1") or "")
    except sqlite3.Error:
        alembic_head = ""
    return {
        "db_bytes": db_bytes,
        "page_size": page_size,
        "page_count": page_count,
        "journal_mode": journal_mode,
        "tables": tables,
        "indexes": indexes,
        "triggers": triggers,
        "alembic_head": alembic_head,
        "integrity": integrity,
        "integrity_ms": integrity_ms,
    }


def measure(root: Path, keep: bool) -> dict:
    work = root / "temp" / "db-perf" / uuid.uuid4().hex
    home = work / "home"
    try:
        source = export_head_source(root, work / "source")
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=False
        ).stdout.strip()
        source_files = sum(1 for _ in source.rglob("*.py"))
        init_ms = init_instance(root, home, source)
        database = home / "data" / "omni.db"
        if not database.is_file():
            raise RuntimeError(f"init did not create {database}")
        connection = sqlite3.connect(database)
        try:
            summary = summarize(connection, database.stat().st_size)
            plans = explain_plans(connection)
        finally:
            connection.close()
        summary = {
            "init_ms": init_ms,
            "db_bytes": summary.pop("db_bytes"),
            "page_size": summary.pop("page_size"),
            "page_count": summary.pop("page_count"),
            **summary,
            **plans,
        }
        return {
            "home": str(home) if keep else "<removed>",
            "source_mode": "git-head",
            "source_commit": commit,
            "source_python_files": source_files,
            **summary,
        }
    finally:
        if not keep:
            shutil.rmtree(work, ignore_errors=True)


def compare(metrics: dict, thresholds: dict) -> list[str]:
    errors: list[str] = []
    if metrics.get("init_ms", 0) > thresholds["init_ms"]:
        errors.append(f"init_ms {metrics['init_ms']} exceeds {thresholds['init_ms']}")
    if metrics.get("tables", 0) < thresholds["tables_min"]:
        errors.append(f"tables {metrics.get('tables')} below {thresholds['tables_min']}")
    if metrics.get("indexes", 0) < thresholds["indexes_min"]:
        errors.append(f"indexes {metrics.get('indexes')} below {thresholds['indexes_min']}")
    if metrics.get("db_bytes", 0) > thresholds["db_bytes_max"]:
        errors.append(f"db_bytes {metrics['db_bytes']} exceeds {thresholds['db_bytes_max']}")
    if metrics.get("integrity") != "ok":
        errors.append(f"integrity check failed: {metrics.get('integrity')!r}")
    if not metrics.get("alembic_head"):
        errors.append("missing alembic head")
    for problem in metrics.get("query_plan_errors") or []:
        errors.append(f"query plan: {problem}")
    if len(metrics.get("query_plans") or {}) < len(QUERY_PLANS):
        errors.append("query plans missing")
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
        metrics = measure(root, args.keep)
    except (RuntimeError, sqlite3.Error) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    payload = {"schema": 1, "thresholds": THRESHOLDS, "metrics": metrics}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    if args.check:
        thresholds = THRESHOLDS
        if target.is_file():
            baseline = json.loads(target.read_text(encoding="utf-8"))
            thresholds = baseline.get("thresholds") or thresholds
        errors = compare(metrics, thresholds)
        if errors:
            for error in errors:
                print(f"error: {error}", file=sys.stderr)
            return 1
        print(
            f"db gate: ok (init {metrics['init_ms']} ms, {metrics['tables']} tables, "
            f"{metrics['indexes']} indexes, {metrics['db_bytes']} bytes, head {metrics['alembic_head']})"
        )
        return 0
    if args.write:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"wrote {target}")
        return 0
    print(json.dumps(metrics, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
