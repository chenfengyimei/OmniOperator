"""Database performance baseline tests (offline; no instance spawn)."""

from __future__ import annotations

import importlib.util
import sqlite3
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "db_perf.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("db_perf", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["db_perf"] = module
    spec.loader.exec_module(module)
    return module


db_perf = _load_module()


def _sample_db(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path)
    connection.executescript(
        """
        CREATE TABLE alembic_version (version_num TEXT PRIMARY KEY);
        INSERT INTO alembic_version VALUES ('v2_0074');
        CREATE TABLE agents (id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE runs (id INTEGER PRIMARY KEY, state TEXT);
        CREATE INDEX ix_runs_state ON runs(state);
        CREATE TRIGGER trg_runs AFTER INSERT ON runs BEGIN UPDATE runs SET state='new' WHERE id=new.id; END;
        """
    )
    connection.commit()
    return connection


def test_summarize_reports_schema_metrics(tmp_path: Path) -> None:
    database = tmp_path / "omni.db"
    connection = _sample_db(database)
    try:
        summary = db_perf.summarize(connection, database.stat().st_size)
    finally:
        connection.close()
    assert summary["tables"] == 3
    assert summary["indexes"] >= 1
    assert summary["triggers"] == 1
    assert summary["alembic_head"] == "v2_0074"
    assert summary["integrity"] == "ok"
    assert summary["journal_mode"]


def test_scan_plan_accepts_indexed_lookups() -> None:
    plan = ["SEARCH sessions USING INDEX ix_sessions_agent_id (agent_id=?)", "USE TEMP B-TREE FOR ORDER BY"]
    assert db_perf.scan_plan(plan) == []


def test_scan_plan_rejects_full_scans_and_empty_plans() -> None:
    assert db_perf.scan_plan(["SCAN sessions"]) == ["full table scan", "no index used"]
    assert db_perf.scan_plan([]) == ["empty plan"]


def test_compare_accepts_healthy_metrics() -> None:
    metrics = {
        "init_ms": 500,
        "tables": 200,
        "indexes": 200,
        "db_bytes": 1024,
        "integrity": "ok",
        "alembic_head": "v2_0074",
        "query_plans": {name: ["SEARCH t USING INDEX ix"] for name in db_perf.QUERY_PLANS},
        "query_plan_errors": [],
    }
    assert db_perf.compare(metrics, db_perf.THRESHOLDS) == []


def test_compare_rejects_bad_integrity_and_small_schema() -> None:
    metrics = {
        "init_ms": 500,
        "tables": 10,
        "indexes": 2,
        "db_bytes": 1024,
        "integrity": "corrupt",
        "alembic_head": "",
    }
    errors = db_perf.compare(metrics, db_perf.THRESHOLDS)
    assert any("tables" in error for error in errors)
    assert any("indexes" in error for error in errors)
    assert any("integrity" in error for error in errors)
    assert any("alembic" in error for error in errors)
