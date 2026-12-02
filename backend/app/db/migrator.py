"""Forward-only SQLite migration runner with SHA-256 verification."""

from __future__ import annotations

import hashlib
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.core.exceptions import DatabaseError
from app.db.connection import DatabaseManager

DEFAULT_MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"
_MIGRATION_PATTERN = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")

_BOOTSTRAP_MIGRATIONS_TABLE = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    checksum TEXT NOT NULL,
    applied_at TEXT NOT NULL
);
"""


@dataclass(frozen=True)
class MigrationResult:
    applied: list[str]
    skipped: list[str]
    total_applied: int


def _sha256_text(content: str) -> str:
    normalized = content.replace("\r\n", "\n")
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def discover_migrations(migrations_dir: Path) -> list[tuple[str, str, Path]]:
    """Return sorted (version, name, path) tuples from sequential NNNN_name.sql files."""
    if not migrations_dir.is_dir():
        raise DatabaseError(
            f"Migrations directory does not exist: {migrations_dir}",
        )
    discovered: list[tuple[str, str, Path]] = []
    seen_versions: set[str] = set()
    for path in sorted(migrations_dir.iterdir()):
        if not path.is_file() or path.suffix.lower() != ".sql":
            continue
        match = _MIGRATION_PATTERN.match(path.name)
        if not match:
            raise DatabaseError(
                f"Invalid migration filename format (expected NNNN_name.sql): {path.name}"
            )
        version, name = match.group(1), match.group(2)
        if version in seen_versions:
            raise DatabaseError(f"Duplicate migration version detected: {version}")
        seen_versions.add(version)
        discovered.append((version, name, path))
    return discovered


def _split_sql_statements(sql_text: str) -> list[str]:
    """Split SQL text into executable statements while keeping BEGIN...END triggers intact."""
    statements: list[str] = []
    buffer = ""
    for part in sql_text.split(";"):
        buffer += part + ";"
        stripped = buffer.strip()
        if not stripped or stripped == ";":
            buffer = ""
            continue
        if sqlite3.complete_statement(stripped):
            non_comment = "\n".join(
                ln for ln in stripped.splitlines() if ln.strip() and not ln.strip().startswith("--")
            ).strip()
            if non_comment and non_comment != ";":
                statements.append(stripped)
            buffer = ""
    leftover = buffer.strip()
    if leftover and leftover != ";":
        non_comment = "\n".join(
            ln for ln in leftover.splitlines() if ln.strip() and not ln.strip().startswith("--")
        ).strip()
        if non_comment and non_comment != ";":
            statements.append(leftover)
    return statements


def apply_migrations(
    db: DatabaseManager,
    migrations_dir: Path | None = None,
) -> MigrationResult:
    """Apply all pending SQL migrations atomically in version order."""
    target_dir = migrations_dir or DEFAULT_MIGRATIONS_DIR
    migrations = discover_migrations(target_dir)

    applied_now: list[str] = []
    skipped: list[str] = []

    with db.connection() as conn:
        try:
            conn.execute(_BOOTSTRAP_MIGRATIONS_TABLE)
        except sqlite3.Error as exc:
            raise DatabaseError("Failed to bootstrap schema_migrations table.") from exc

        existing_rows = conn.execute(
            "SELECT version, name, checksum FROM schema_migrations ORDER BY version;"
        ).fetchall()
        existing = {row["version"]: (row["name"], row["checksum"]) for row in existing_rows}

        for version, name, sql_path in migrations:
            sql_text = sql_path.read_text(encoding="utf-8")
            checksum = _sha256_text(sql_text)

            if version in existing:
                recorded_name, recorded_checksum = existing[version]
                if recorded_checksum != checksum:
                    raise DatabaseError(
                        f"Checksum mismatch for already-applied migration {version}_{recorded_name}.",
                        details={"version": version, "migration": sql_path.name},
                    )
                skipped.append(f"{version}_{name}")
                continue

            try:
                with db.transaction(conn):
                    for stmt in _split_sql_statements(sql_text):
                        conn.execute(stmt)
                    conn.execute(
                        "INSERT INTO schema_migrations (version, name, checksum, applied_at) "
                        "VALUES (?, ?, ?, ?);",
                        (version, name, checksum, datetime.now(timezone.utc).isoformat()),
                    )
                applied_now.append(f"{version}_{name}")
            except sqlite3.Error as exc:
                raise DatabaseError(
                    f"Migration {sql_path.name} failed.",
                    details={"error": str(exc)},
                ) from exc

        total_count = conn.execute("SELECT COUNT(*) FROM schema_migrations;").fetchone()[0]

    return MigrationResult(
        applied=applied_now,
        skipped=skipped,
        total_applied=int(total_count),
    )
