"""System health, diagnostics, and settings schemas."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = {}


class ErrorEnvelope(BaseModel):
    error: ErrorDetail


class DiskDriveStatus(BaseModel):
    drive: str
    total_gb: float
    free_gb: float


class HealthDataDirStatus(BaseModel):
    path: str
    exists: bool
    writable: bool


class HealthDatabaseStatus(BaseModel):
    connected: bool
    db_path: str
    journal_mode: str | None = None
    foreign_keys_enabled: bool | None = None
    migrations_applied: int | None = None
    error: str | None = None


class HealthResponse(BaseModel):
    status: str
    version: str
    environment: str
    python_version: str
    data_dir: HealthDataDirStatus
    database: HealthDatabaseStatus
    disk_headroom: list[DiskDriveStatus]
    timestamp: str
