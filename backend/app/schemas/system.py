"""System health, diagnostics, and settings schemas."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.core.helpers import resolve_timezone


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


class UserPreferences(BaseModel):
    theme: Literal["light", "dark"] = "light"
    default_follow_up_days: int = Field(default=7, ge=1, le=90)
    compact_tables: bool = False
    timezone: str = "Asia/Kolkata"

    @field_validator("timezone")
    @classmethod
    def _val_timezone(cls, value: str) -> str:
        cleaned = value.strip()
        resolve_timezone(cleaned)
        return cleaned


class SettingsUpdateRequest(BaseModel):
    theme: Literal["light", "dark"] | None = None
    default_follow_up_days: int | None = Field(default=None, ge=1, le=90)
    compact_tables: bool | None = None
    timezone: str | None = None

    @field_validator("timezone")
    @classmethod
    def _val_timezone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        resolve_timezone(cleaned)
        return cleaned


class SettingsResponse(BaseModel):
    runtime: dict[str, Any]
    preferences: UserPreferences
