"""Database read failures keep damage, transient ownership and other unavailability distinct."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

import pytest

from omni.adapters.persistence import object_inventory
from omni.adapters.persistence.maintenance import inspect_database
from omni.adapters.persistence.sqlite_access import sqlite_business_error
from omni.composition.cli import main as cli_main
from omni.domain.contracts import BusinessError


class LockedOnce(sqlite3.OperationalError):
    sqlite_errorcode = 517
    sqlite_errorname = "SQLITE_BUSY_SNAPSHOT"


def exclusive_owner(database: Path) -> sqlite3.Connection:
    """Hold SQLite in EXCLUSIVE locking mode from a connection outside the inspected one."""
    holder = sqlite3.connect(database, isolation_level=None, timeout=5)
    holder.execute("PRAGMA locking_mode=EXCLUSIVE")
    holder.execute("BEGIN IMMEDIATE")
    assert holder.execute("SELECT count(*) FROM sqlite_master").fetchone() is not None
    return holder


def code_error(extended: int) -> sqlite3.OperationalError:
    error = sqlite3.OperationalError("database is locked")
    error.sqlite_errorcode = extended
    return error


@pytest.mark.parametrize(
    ("extended", "expected"),
    [
        (5, "database_busy"),  # SQLITE_BUSY
        (6, "database_busy"),  # SQLITE_LOCKED
        (261, "database_busy"),  # SQLITE_BUSY_RECOVERY keeps the primary code busy
        (517, "database_busy"),  # SQLITE_BUSY_SNAPSHOT
        (773, "database_busy"),  # SQLITE_BUSY_TIMEOUT
        (11, "database_corrupt"),  # SQLITE_CORRUPT
        (26, "database_corrupt"),  # SQLITE_NOTADB
        (1, "database_unreadable"),  # SQLITE_ERROR
        (8, "database_unreadable"),  # SQLITE_READONLY
        (10, "database_unreadable"),  # SQLITE_IOERR
        (14, "database_unreadable"),  # SQLITE_CANTOPEN
    ],
)
def test_sqlite_failures_map_to_distinct_public_business_codes(extended, expected):
    mapped = sqlite_business_error(code_error(extended), message="V2 database could not be read")
    assert (mapped.code, mapped.retryable, mapped.status) == (expected, expected == "database_busy", 503)
    assert mapped.detail == extended
    assert not {"omni.db", "maintenance", "SELECT", "/", "\\"}.intersection(mapped.message)


def test_sqlite_failure_without_a_code_stays_diagnosable_and_not_retryable():
    mapped = sqlite_business_error(sqlite3.DatabaseError("unreadable image"), message="V2 database could not be read")
    assert (mapped.code, mapped.retryable, mapped.status) == ("database_unreadable", False, 503)
    assert mapped.detail in {None, 0}


def test_object_registry_maps_lock_contention_to_retryable_busy(tmp_path, monkeypatch):
    database = tmp_path / "omni.db"
    database.write_bytes(b"SQLite format 3\x00")

    @contextmanager
    def locked(_path: Path) -> Generator[sqlite3.Connection, None, None]:
        raise LockedOnce("database is locked")
        yield  # pragma: no cover - unreachable, keeps the context manager contract

    monkeypatch.setattr(object_inventory, "sqlite_connection", locked)
    with pytest.raises(BusinessError) as failure:
        object_inventory.verify_objects(database, tmp_path)
    assert (failure.value.code, failure.value.retryable, failure.value.status) == ("database_busy", True, 503)
    assert failure.value.detail == 517


def test_healthy_database_reports_retryable_busy_then_reads_back_after_release(tmp_path, capsys):
    home = tmp_path / "healthy"
    assert cli_main(["--home", str(home), "init"]) == 0
    capsys.readouterr()
    database = home / "data" / "omni.db"
    baseline_bytes = database.read_bytes()
    baseline = inspect_database(database)
    assert baseline["integrity"] == "ok" and baseline["foreign_key_errors"] == 0

    holder = exclusive_owner(database)
    try:
        with pytest.raises(BusinessError) as busy:
            inspect_database(database)
        assert (busy.value.code, busy.value.retryable, busy.value.status) == ("database_busy", True, 503)
        assert busy.value.detail in {5, 261, 517, 773}
        assert str(tmp_path) not in str(busy.value)

        assert cli_main(["--home", str(home), "doctor"]) == 1
        captured = capsys.readouterr()
        assert json.loads(captured.err)["error"] == "database_busy"
        assert "Traceback" not in captured.err and str(tmp_path) not in captured.err
        assert database.read_bytes() == baseline_bytes
    finally:
        holder.execute("ROLLBACK")
        holder.close()

    after = inspect_database(database)
    assert after["integrity"] == "ok"
    assert (after["schema"], after["tables"], after["agents"]) == (
        baseline["schema"],
        baseline["tables"],
        baseline["agents"],
    )
    assert database.read_bytes() == baseline_bytes
    capsys.readouterr()
    assert cli_main(["--home", str(home), "doctor"]) == 0
    assert json.loads(capsys.readouterr().out)["integrity"] == "ok"


def test_inspection_keeps_foreign_missing_protected_and_restore_states(tmp_path):
    missing = tmp_path / "missing" / "data" / "omni.db"
    with pytest.raises(BusinessError) as absent:
        inspect_database(missing)
    assert (absent.value.code, absent.value.retryable) == ("database_missing", False)

    foreign = tmp_path / "foreign.db"
    connection = sqlite3.connect(foreign)
    connection.execute("CREATE TABLE unrelated(value TEXT)")
    connection.commit()
    connection.close()
    with pytest.raises(BusinessError) as other:
        inspect_database(foreign)
    assert (other.value.code, other.value.retryable) == ("foreign_database", False)

    real = tmp_path / "real.db"
    real.write_bytes(b"SQLite format 3\x00" + b"\x00" * 1024)
    linked = tmp_path / "linked.db"
    linked.hardlink_to(real)
    with pytest.raises(BusinessError) as protected:
        inspect_database(linked)
    assert (protected.value.code, protected.value.retryable) == ("unsafe_database", False)

    home = tmp_path / "restoring"
    (home / "data").mkdir(parents=True)
    (home / "data" / "omni.db").write_bytes(b"SQLite format 3\x00" + b"\x00" * 1024)
    (home / "restore-in-progress.json").write_text(json.dumps({"manifest_sha256": "0" * 64}), encoding="utf-8")
    with pytest.raises(BusinessError) as restoring:
        inspect_database(home / "data" / "omni.db")
    assert (restoring.value.code, restoring.value.retryable) == ("restore_incomplete", False)
