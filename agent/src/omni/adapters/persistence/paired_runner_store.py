"""Minimal durable record store for the paired-runner executor side.

The executor is a separate process on the paired machine and does not open the control
instance's ``omni.db``. It keeps just what duplicate detection and disconnect
reconciliation need: the active pairing binding, the replay barrier and one bounded
receipt per (request_id, action_id). The control side remains the business truth.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import cast

STORE_REVISION = "paired-runner-store/1"


class RunnerStore:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=10.0)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("PRAGMA journal_mode=WAL")
            yield connection
            connection.commit()
        finally:
            connection.close()

    def initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS runner_pairing (
                    slot INTEGER PRIMARY KEY CHECK (slot = 1),
                    control_identity TEXT NOT NULL,
                    pairing_epoch INTEGER NOT NULL,
                    secret_sha256 TEXT NOT NULL,
                    state TEXT NOT NULL,
                    paired_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS runner_state (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS runner_nonces (
                    nonce TEXT PRIMARY KEY,
                    seen_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS runner_dispatches (
                    request_id TEXT NOT NULL,
                    action_id TEXT NOT NULL,
                    request_sha256 TEXT NOT NULL,
                    operation TEXT NOT NULL,
                    repo_key TEXT NOT NULL,
                    state TEXT NOT NULL,
                    fence INTEGER NOT NULL,
                    issued_at TEXT NOT NULL,
                    deadline_at TEXT NOT NULL,
                    receipt TEXT,
                    receipt_sha256 TEXT,
                    error_code TEXT NOT NULL DEFAULT '',
                    started_at TEXT,
                    ended_at TEXT,
                    PRIMARY KEY (request_id, action_id)
                );
                CREATE INDEX IF NOT EXISTS ix_runner_dispatches_state ON runner_dispatches(state);
                """
            )
            # Durable facts are never downgraded here; the store is rebuilt only by a
            # fresh explicit pairing on the same machine identity.
            connection.execute(
                "INSERT OR IGNORE INTO runner_state(key, value) VALUES('revision', ?)", (STORE_REVISION,)
            )

    # ------------------------------------------------------------------ pairing

    def pairing(self) -> dict[str, object] | None:
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM runner_pairing WHERE slot = 1").fetchone()
        return dict(cast(sqlite3.Row, row)) if row is not None else None

    def upsert_pairing(self, *, control_identity: str, pairing_epoch: int, secret_sha256: str, now: str) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO runner_pairing(slot, control_identity, pairing_epoch, secret_sha256, state, paired_at, updated_at)
                VALUES(1, ?, ?, ?, 'paired', ?, ?)
                ON CONFLICT(slot) DO UPDATE SET
                    control_identity=excluded.control_identity,
                    pairing_epoch=excluded.pairing_epoch,
                    secret_sha256=excluded.secret_sha256,
                    state='paired',
                    updated_at=excluded.updated_at
                """,
                (control_identity, pairing_epoch, secret_sha256, now, now),
            )

    def update_pairing(self, *, pairing_epoch: int, secret_sha256: str, state: str, now: str) -> None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE runner_pairing SET pairing_epoch=?, secret_sha256=?, state=?, updated_at=? WHERE slot=1",
                (pairing_epoch, secret_sha256, state, now),
            )

    def deactivate_pairing(self, now: str) -> None:
        with self._connect() as connection:
            connection.execute("UPDATE runner_pairing SET state='inactive', updated_at=? WHERE slot=1", (now,))

    def delete_pairing(self) -> None:
        with self._connect() as connection:
            connection.execute("DELETE FROM runner_pairing")
            connection.execute("DELETE FROM runner_nonces")
            connection.execute("UPDATE runner_state SET value='0' WHERE key='max_fence'")

    # -------------------------------------------------------------------- fence

    def max_fence(self) -> int:
        with self._connect() as connection:
            row = connection.execute("SELECT value FROM runner_state WHERE key='max_fence'").fetchone()
        return int(str(row["value"])) if row is not None else 0

    def set_max_fence(self, fence: int) -> None:
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO runner_state(key, value) VALUES('max_fence', ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (str(fence),),
            )

    # ------------------------------------------------------------------- nonces

    def nonce_seen(self, nonce: str) -> bool:
        with self._connect() as connection:
            return connection.execute("SELECT 1 FROM runner_nonces WHERE nonce=?", (nonce,)).fetchone() is not None

    def record_nonce(self, nonce: str, now: str) -> None:
        with self._connect() as connection:
            connection.execute("INSERT OR IGNORE INTO runner_nonces(nonce, seen_at) VALUES(?, ?)", (nonce, now))

    def prune_nonces(self, before: str, limit: int = 5000) -> None:
        with self._connect() as connection:
            connection.execute(
                "DELETE FROM runner_nonces WHERE nonce IN "
                "(SELECT nonce FROM runner_nonces WHERE seen_at < ? ORDER BY seen_at LIMIT ?)",
                (before, limit),
            )

    # --------------------------------------------------------------- dispatches

    def dispatch(self, request_id: str, action_id: str) -> dict[str, object] | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM runner_dispatches WHERE request_id=? AND action_id=?", (request_id, action_id)
            ).fetchone()
        if row is None:
            return None
        record = dict(cast(sqlite3.Row, row))
        if record.get("receipt") is not None:
            record["receipt"] = json.loads(cast(str, record["receipt"]))
        return record

    def begin_dispatch(
        self,
        *,
        request_id: str,
        action_id: str,
        request_sha256: str,
        operation: str,
        repo_key: str,
        fence: int,
        issued_at: str,
        deadline_at: str,
        now: str,
    ) -> bool:
        with self._connect() as connection:
            try:
                connection.execute(
                    """
                    INSERT INTO runner_dispatches(
                        request_id, action_id, request_sha256, operation, repo_key, state, fence,
                        issued_at, deadline_at, started_at
                    ) VALUES(?, ?, ?, ?, ?, 'running', ?, ?, ?, ?)
                    """,
                    (request_id, action_id, request_sha256, operation, repo_key, fence, issued_at, deadline_at, now),
                )
            except sqlite3.IntegrityError:
                return False
        return True

    def complete_dispatch(
        self,
        *,
        request_id: str,
        action_id: str,
        receipt: dict[str, object],
        receipt_sha256: str,
        now: str,
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE runner_dispatches SET state='completed', receipt=?, receipt_sha256=?, ended_at=? "
                "WHERE request_id=? AND action_id=?",
                (json.dumps(receipt, ensure_ascii=False, sort_keys=True), receipt_sha256, now, request_id, action_id),
            )

    def reject_dispatch(self, *, request_id: str, action_id: str, error_code: str, now: str) -> None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE runner_dispatches SET state='rejected', error_code=?, ended_at=? "
                "WHERE request_id=? AND action_id=?",
                (error_code[:80], now, request_id, action_id),
            )

    def unknown_dispatch(self, *, request_id: str, action_id: str, error_code: str, now: str) -> None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE runner_dispatches SET state='unknown', error_code=?, ended_at=? "
                "WHERE request_id=? AND action_id=?",
                (error_code[:80], now, request_id, action_id),
            )

    def running_dispatches(self) -> list[dict[str, object]]:
        with self._connect() as connection:
            rows = connection.execute("SELECT * FROM runner_dispatches WHERE state='running'").fetchall()
        return [dict(cast(sqlite3.Row, row)) for row in rows]

    def has_running(self) -> bool:
        with self._connect() as connection:
            return connection.execute("SELECT 1 FROM runner_dispatches WHERE state='running'").fetchone() is not None

    def recover_running(self, now: str, error_code: str = "runner_interrupted") -> int:
        """A crash mid-execution can never be proven effect-free: leave it unknown."""
        with self._connect() as connection:
            cursor = connection.execute(
                "UPDATE runner_dispatches SET state='unknown', error_code=?, ended_at=? WHERE state='running'",
                (error_code[:80], now),
            )
            return cursor.rowcount


__all__ = ["RunnerStore", "STORE_REVISION"]
