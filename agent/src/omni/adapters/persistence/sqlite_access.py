"""Owned SQLite connections for offline inspection, backup and restore only."""

from __future__ import annotations

import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from ...domain.contracts import BusinessError

# Primary result codes for "another connection owns the database". Extended codes
# (SQLITE_BUSY_RECOVERY, SQLITE_BUSY_SNAPSHOT, ...) keep the same low byte, so the
# classification below masks with 0xFF and never treats contention as damage.
BUSY_PRIMARY_CODES = frozenset({sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED})
CORRUPT_PRIMARY_CODES = frozenset({sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB})


def sqlite_business_error(exc: sqlite3.Error, *, message: str) -> BusinessError:
    """Map one SQLite failure onto the public business error contract.

    Genuine damage stays ``database_corrupt``; transient lock contention becomes a
    retryable ``database_busy``; every other read failure is ``database_unreadable``.
    The extended SQLite code rides along in ``detail`` for diagnosis, and the public
    message never contains a path, SQL text or other receipt-visible secret.
    """
    extended = getattr(exc, "sqlite_errorcode", None)
    code = extended if isinstance(extended, int) and extended >= 0 else None
    primary = code & 0xFF if code is not None else None
    if primary in BUSY_PRIMARY_CODES:
        return BusinessError(
            "database_busy",
            "Database is locked by another owner; retry after it releases the database",
            retryable=True,
            status=503,
            detail=code,
        )
    if primary in CORRUPT_PRIMARY_CODES:
        return BusinessError(
            "database_corrupt", "Database image is malformed or is not a SQLite database", status=503, detail=code
        )
    return BusinessError("database_unreadable", message, status=503, detail=code)


@contextmanager
def sqlite_connection(path: Path, *, read_only: bool = True) -> Generator[sqlite3.Connection, None, None]:
    if path.is_symlink() or path.is_junction() or (path.exists() and (not path.is_file() or path.stat().st_nlink != 1)):
        raise BusinessError("unsafe_database", "SQLite files must be regular files without links")
    connection = sqlite3.connect(
        path.resolve().as_uri() + "?mode=ro" if read_only else str(path), uri=read_only, isolation_level=None, timeout=5
    )
    try:
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=5000")
        if read_only:
            connection.execute("PRAGMA query_only=ON")
        else:
            connection.execute("PRAGMA synchronous=FULL")
        yield connection
    finally:
        if connection.in_transaction:
            connection.rollback()
        # Connection.__exit__ does not close or checkpoint the last WAL.
        connection.close()
