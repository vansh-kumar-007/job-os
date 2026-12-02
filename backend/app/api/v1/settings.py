"""Non-secret settings endpoints under /api/v1/settings."""

from __future__ import annotations

from fastapi import APIRouter, Request

from app.core.config import Settings
from app.db import DatabaseManager
from app.schemas.system import SettingsResponse, SettingsUpdateRequest
from app.services.settings_service import build_settings_response, save_preferences

router = APIRouter(tags=["system"])


@router.get("/settings", response_model=SettingsResponse)
def get_runtime_settings(request: Request) -> SettingsResponse:
    """Return non-secret environment configuration and persisted UI preferences."""
    settings: Settings = request.app.state.settings
    db: DatabaseManager = request.app.state.db
    return build_settings_response(settings, db)


@router.patch("/settings", response_model=SettingsResponse)
def patch_runtime_settings(payload: SettingsUpdateRequest, request: Request) -> SettingsResponse:
    """Validate and persist UI/workflow preferences without modifying secrets."""
    settings: Settings = request.app.state.settings
    db: DatabaseManager = request.app.state.db
    save_preferences(db, payload)
    return build_settings_response(settings, db)
