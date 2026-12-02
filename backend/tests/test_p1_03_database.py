"""Tests for P1.03: SQLite WAL mode, FKs, transactions, and forward migrations."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.exceptions import DatabaseError
from app.db import DatabaseManager, apply_migrations
from app.db.migrator import DEFAULT_MIGRATIONS_DIR, discover_migrations
from app.main import create_app


def test_sqlite_pragmas_and_integrity(tmp_path: Path) -> None:
    expected_migrations = [f"{version}_{name}" for version, name, _ in discover_migrations(DEFAULT_MIGRATIONS_DIR)]
    db_path = tmp_path / "System" / "job_os.db"
    db = DatabaseManager(db_path)
    result = apply_migrations(db)

    assert "0001_foundation" in result.applied
    assert result.applied == expected_migrations
    assert result.total_applied == len(expected_migrations)

    status = db.check_integrity()
    assert status["journal_mode"] == "wal"
    assert status["foreign_keys_enabled"] is True
    assert status["busy_timeout_ms"] == 5000
    assert status["integrity"] == "ok"
    assert "schema_migrations" in status["tables"]
    assert "settings" in status["tables"]

    # Idempotent re-run skips already applied migration
    second = apply_migrations(db)
    assert second.applied == []
    assert second.skipped == expected_migrations
    assert second.total_applied == len(expected_migrations)


def test_foreign_key_enforcement_and_transaction_rollback(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "System" / "job_os.db")
    apply_migrations(db)

    with db.transaction() as conn:
        conn.execute(
            "INSERT INTO settings (key, value_json, updated_at) VALUES (?, ?, ?);",
            ("theme", '"light"', "2026-12-02T00:00:00Z"),
        )
        conn.execute("CREATE TABLE parent (id INTEGER PRIMARY KEY);")
        conn.execute(
            "CREATE TABLE child (id INTEGER PRIMARY KEY, parent_id INTEGER NOT NULL REFERENCES parent(id));"
        )

    # Foreign key violation rolls back cleanly
    with pytest.raises(sqlite3.IntegrityError):
        with db.transaction() as conn:
            conn.execute(
                "INSERT INTO settings (key, value_json, updated_at) VALUES (?, ?, ?);",
                ("should_rollback", "true", "2026-12-02T00:00:00Z"),
            )
            conn.execute("INSERT INTO child (id, parent_id) VALUES (1, 999);")

    with db.connection() as conn:
        row = conn.execute("SELECT key FROM settings WHERE key='should_rollback';").fetchone()
        assert row is None
        theme = conn.execute("SELECT value_json FROM settings WHERE key='theme';").fetchone()
        assert theme["value_json"] == '"light"'


def test_migration_checksum_tamper_rejected(tmp_path: Path) -> None:
    migrations_dir = tmp_path / "migrations"
    migrations_dir.mkdir()
    mig_file = migrations_dir / "0001_initial.sql"
    mig_file.write_text(
        "CREATE TABLE sample (id INTEGER PRIMARY KEY);\n",
        encoding="utf-8",
    )

    db = DatabaseManager(tmp_path / "db" / "job_os.db")
    apply_migrations(db, migrations_dir=migrations_dir)

    mig_file.write_text(
        "CREATE TABLE sample (id INTEGER PRIMARY KEY, extra TEXT);\n",
        encoding="utf-8",
    )
    with pytest.raises(DatabaseError, match="Checksum mismatch"):
        apply_migrations(db, migrations_dir=migrations_dir)


def test_health_reports_database_status(tmp_path: Path) -> None:
    data_dir = tmp_path / "external_data"
    data_dir.mkdir()
    settings = Settings(jobos_data_dir=data_dir, jobos_env="test")
    app = create_app(settings, enable_file_logging=False, init_db=True)

    with TestClient(app) as client:
        resp = client.get("/api/v1/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert body["database"]["connected"] is True
        assert body["database"]["journal_mode"] == "wal"
        assert body["database"]["foreign_keys_enabled"] is True
        expected_count = len(discover_migrations(DEFAULT_MIGRATIONS_DIR))
        assert body["database"]["migrations_applied"] == expected_count
        assert body["database"]["db_path"] == str((data_dir / "System" / "job_os.db").resolve())
