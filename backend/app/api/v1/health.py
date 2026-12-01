"""Health-check endpoint under /api/v1/health."""

from __future__ import annotations

import os
import platform
import shutil
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Request

from app import __version__
from app.core.config import Settings
from app.core.exceptions import DatabaseError
from app.db import DatabaseManager
from app.schemas.system import (
    DiskDriveStatus,
    HealthDatabaseStatus,
    HealthDataDirStatus,
    HealthResponse,
)

router = APIRouter(tags=["system"])


def _probe_data_dir(path: Path) -> HealthDataDirStatus:
    exists = path.is_dir()
    writable = False
    if exists:
        try:
            probe_file = path / ".jobos_write_probe"
            probe_file.write_text("ok", encoding="utf-8")
            probe_file.unlink(missing_ok=True)
            writable = True
        except OSError:
            writable = os.access(path, os.W_OK)
    return HealthDataDirStatus(path=str(path), exists=exists, writable=writable)


def _disk_headroom() -> list[DiskDriveStatus]:
    drives: list[DiskDriveStatus] = []
    for drive in ("C:", "D:", "E:"):
        root = Path(f"{drive}/")
        if not root.exists():
            continue
        try:
            usage = shutil.disk_usage(root)
            drives.append(
                DiskDriveStatus(
                    drive=drive,
                    total_gb=round(usage.total / (1024**3), 2),
                    free_gb=round(usage.free / (1024**3), 2),
                )
            )
        except OSError:
            continue
    return drives


def _probe_database(request: Request, settings: Settings) -> HealthDatabaseStatus:
    db: DatabaseManager | None = getattr(request.app.state, "db", None)
    if db is None:
        return HealthDatabaseStatus(
            connected=False,
            db_path=str(settings.sqlite_db_path),
            error="Database manager not initialized",
        )
    if not db.db_path.is_file():
        return HealthDatabaseStatus(
            connected=False,
            db_path=str(db.db_path),
            error="Database file does not exist yet",
        )
    try:
        info = db.check_integrity()
        with db.connection() as conn:
            mig_count = conn.execute("SELECT COUNT(*) FROM schema_migrations;").fetchone()[0]
        return HealthDatabaseStatus(
            connected=info["integrity"] == "ok",
            db_path=str(db.db_path),
            journal_mode=str(info["journal_mode"]),
            foreign_keys_enabled=bool(info["foreign_keys_enabled"]),
            migrations_applied=int(mig_count),
        )
    except (DatabaseError, Exception) as exc:
        return HealthDatabaseStatus(
            connected=False,
            db_path=str(db.db_path),
            error=type(exc).__name__,
        )


@router.get("/health", response_model=HealthResponse)
def get_health(request: Request) -> HealthResponse:
    """Report application, storage, database, and disk headroom diagnostics."""
    settings: Settings = request.app.state.settings
    data_status = _probe_data_dir(settings.jobos_data_dir)
    db_status = _probe_database(request, settings)
    overall = "ok" if (data_status.writable and db_status.connected) else "degraded"
    return HealthResponse(
        status=overall,
        version=__version__,
        environment=settings.jobos_env,
        python_version=platform.python_version(),
        data_dir=data_status,
        database=db_status,
        disk_headroom=_disk_headroom(),
        timestamp=datetime.now(timezone.utc).isoformat(),
    )
