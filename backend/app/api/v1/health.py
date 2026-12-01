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
from app.schemas.system import DiskDriveStatus, HealthDataDirStatus, HealthResponse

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


@router.get("/health", response_model=HealthResponse)
def get_health(request: Request) -> HealthResponse:
    """Report application, storage, and disk headroom diagnostics."""
    settings: Settings = request.app.state.settings
    return HealthResponse(
        status="ok",
        version=__version__,
        environment=settings.jobos_env,
        python_version=platform.python_version(),
        data_dir=_probe_data_dir(settings.jobos_data_dir),
        disk_headroom=_disk_headroom(),
        timestamp=datetime.now(timezone.utc).isoformat(),
    )
