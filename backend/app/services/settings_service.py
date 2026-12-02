"""SQLite-backed preference persistence service (non-secret runtime settings only)."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from app.core.config import Settings
from app.db import DatabaseManager
from app.schemas.system import SettingsResponse, SettingsUpdateRequest, UserPreferences

_PREFERENCES_DB_KEY = "ui_preferences"


def load_preferences(db: DatabaseManager) -> UserPreferences:
    """Read stored UI preferences from SQLite, falling back to safe defaults."""
    with db.connection() as conn:
        row = conn.execute(
            "SELECT value_json FROM settings WHERE key = ?;",
            (_PREFERENCES_DB_KEY,),
        ).fetchone()
    if row is None:
        return UserPreferences()
    try:
        parsed = json.loads(row["value_json"])
        if isinstance(parsed, dict):
            return UserPreferences(**parsed)
    except (json.JSONDecodeError, ValueError):
        pass
    return UserPreferences()


def save_preferences(db: DatabaseManager, patch: SettingsUpdateRequest) -> UserPreferences:
    """Merge validated preference updates and commit atomically."""
    current = load_preferences(db)
    merged_data = current.model_dump()
    for field_name, value in patch.model_dump(exclude_none=True).items():
        merged_data[field_name] = value
    updated = UserPreferences(**merged_data)

    now_iso = datetime.now(timezone.utc).isoformat()
    with db.transaction() as conn:
        conn.execute(
            """
            INSERT INTO settings (key, value_json, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET
                value_json = excluded.value_json,
                updated_at = excluded.updated_at;
            """,
            (_PREFERENCES_DB_KEY, updated.model_dump_json(), now_iso),
        )
    return updated


def build_settings_response(settings: Settings, db: DatabaseManager) -> SettingsResponse:
    """Combine non-secret runtime config with stored preferences."""
    return SettingsResponse(
        runtime=settings.safe_public_summary(),
        preferences=load_preferences(db),
    )
