"""Tests for P1.06: Settings API, secret non-exposure, persistence, and foundation integration."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def test_settings_endpoint_masks_secrets_and_persists_preferences(tmp_path: Path) -> None:
    data_dir = tmp_path / "jobos_data"
    settings = Settings(
        jobos_data_dir=data_dir,
        jobos_env="test",
        gemini_api_key="AIzaSyDoNotLeakInSettingsApi123456",
        github_token="ghp_DoNotLeakInSettingsApi123456",
    )

    app = create_app(settings, enable_file_logging=True, init_db=True, init_vault=True)
    with TestClient(app) as client:
        r_get = client.get("/api/v1/settings")
        assert r_get.status_code == 200
        body = r_get.json()
        raw_text = json.dumps(body)
        assert "AIzaSyDoNotLeakInSettingsApi123456" not in raw_text
        assert "ghp_DoNotLeakInSettingsApi123456" not in raw_text
        assert body["runtime"]["credentials_configured"]["gemini_api_key"] is True
        assert body["runtime"]["credentials_configured"]["github_token"] is True
        assert body["preferences"] == {
            "theme": "light",
            "default_follow_up_days": 7,
            "compact_tables": False,
            "timezone": "Asia/Kolkata",
        }

        r_patch = client.patch(
            "/api/v1/settings",
            json={"theme": "dark", "default_follow_up_days": 5, "compact_tables": True},
        )
        assert r_patch.status_code == 200
        assert r_patch.json()["preferences"] == {
            "theme": "dark",
            "default_follow_up_days": 5,
            "compact_tables": True,
            "timezone": "Asia/Kolkata",
        }

        r_bad = client.patch("/api/v1/settings", json={"theme": "neon", "default_follow_up_days": 0})
        assert r_bad.status_code == 422
        assert r_bad.json()["error"]["code"] == "VALIDATION_ERROR"

    # Re-instantiate app against the same external data_dir to confirm SQLite persistence
    app2 = create_app(settings, enable_file_logging=False, init_db=True, init_vault=True)
    with TestClient(app2) as client2:
        r_persisted = client2.get("/api/v1/settings")
        assert r_persisted.status_code == 200
        assert r_persisted.json()["preferences"] == {
            "theme": "dark",
            "default_follow_up_days": 5,
            "compact_tables": True,
            "timezone": "Asia/Kolkata",
        }
