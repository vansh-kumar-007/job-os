"""SQLite connection and transaction manager with WAL and foreign-key enforcement."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from app.core.exceptions import DatabaseError


class DatabaseManager:
    """Manages SQLite connections, pragmas, transactions, and integrity checks."""

    def __init__(self, db_path: Path, *, busy_timeout_ms: int = 5000) -> None:
        self.db_path = db_path.expanduser().resolve(strict=False)
        self.busy_timeout_ms = busy_timeout_ms

    def ensure_parent_dir(self) -> None:
        """Create the parent directory inside JOBOS_DATA_DIR if missing."""
        try:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise DatabaseError(
                f"Cannot initialize database directory: {self.db_path.parent}",
                details={"error": type(exc).__name__},
            ) from exc

    def connect(self) -> sqlite3.Connection:
        """Open a configured SQLite connection with WAL, FKs, and timeout pragmas."""
        self.ensure_parent_dir()
        try:
            conn = sqlite3.connect(
                self.db_path,
                timeout=self.busy_timeout_ms / 1000.0,
                isolation_level=None,  # Explicit transaction control
                check_same_thread=False,
            )
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("PRAGMA foreign_keys = ON;")
            conn.execute("PRAGMA synchronous = NORMAL;")
            conn.execute(f"PRAGMA busy_timeout = {int(self.busy_timeout_ms)};")
            return conn
        except sqlite3.Error as exc:
            raise DatabaseError(
                "Failed to open SQLite connection.",
                details={"error": str(exc)},
            ) from exc

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        """Yield a short-lived connection and close it deterministically."""
        conn = self.connect()
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def transaction(self, conn: sqlite3.Connection | None = None) -> Iterator[sqlite3.Connection]:
        """Execute statements atomically inside a BEGIN IMMEDIATE ... COMMIT/ROLLBACK block."""
        owns_conn = conn is None
        active = conn or self.connect()
        try:
            active.execute("BEGIN IMMEDIATE;")
            yield active
            active.execute("COMMIT;")
        except Exception:
            if active.in_transaction:
                active.execute("ROLLBACK;")
            raise
        finally:
            if owns_conn:
                active.close()

    def check_integrity(self) -> dict[str, object]:
        """Verify database reachability, WAL mode, FK enforcement, and integrity_check."""
        with self.connection() as conn:
            journal_mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
            foreign_keys = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
            busy_timeout = conn.execute("PRAGMA busy_timeout;").fetchone()[0]
            integrity = conn.execute("PRAGMA integrity_check;").fetchone()[0]
            tables = [
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name;"
                ).fetchall()
            ]
        return {
            "db_path": str(self.db_path),
            "journal_mode": str(journal_mode).lower(),
            "foreign_keys_enabled": bool(foreign_keys),
            "busy_timeout_ms": int(busy_timeout),
            "integrity": str(integrity).lower(),
            "tables": tables,
        }
