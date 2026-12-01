"""Tests for P1.02: FastAPI foundation, Pydantic settings, logging, and error handling."""

from __future__ import annotations

import json
import logging
from io import StringIO
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings, clear_settings_cache, get_settings
from app.core.exceptions import BadRequestError
from app.core.logging import SecretRedactingFilter, StructuredJsonFormatter
from app.main import create_app


def test_settings_load_env_and_mask_secrets(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("JOBOS_DATA_DIR", str(tmp_path / "vault_data"))
    monkeypatch.setenv("JOBOS_API_PORT", "8011")
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSySecretValueForUnitTest123456")
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_SuperSecretUnitToken123456")
    clear_settings_cache()

    settings = get_settings()
    assert settings.jobos_data_dir == (tmp_path / "vault_data").resolve()
    assert settings.jobos_api_port == 8011
    assert settings.sqlite_db_path == settings.jobos_data_dir / "System" / "job_os.db"

    summary = settings.safe_public_summary()
    serialized = json.dumps(summary)
    assert "AIzaSySecretValueForUnitTest123456" not in serialized
    assert "ghp_SuperSecretUnitToken123456" not in serialized
    assert summary["credentials_configured"]["gemini_api_key"] is True
    assert summary["credentials_configured"]["github_token"] is True
    clear_settings_cache()


def test_structured_logging_redacts_secrets() -> None:
    stream = StringIO()
    handler = logging.StreamHandler(stream)
    secrets = ("AIzaSyTestSecret99999999999999999",)
    handler.setFormatter(StructuredJsonFormatter(secrets))
    handler.addFilter(SecretRedactingFilter(secrets))

    test_logger = logging.getLogger("job_os.test_redaction")
    test_logger.handlers.clear()
    test_logger.setLevel(logging.INFO)
    test_logger.propagate = False
    test_logger.addHandler(handler)

    test_logger.info(
        "Connecting with key=%s bearer Authorization: Bearer supersecrettoken123 and ghp_AbCdEfGhIjKlMnOp",
        "AIzaSyTestSecret99999999999999999",
    )
    output = stream.getvalue().strip()
    parsed = json.loads(output)
    assert parsed["level"] == "INFO"
    assert "AIzaSyTestSecret99999999999999999" not in output
    assert "supersecrettoken123" not in output
    assert "ghp_AbCdEfGhIjKlMnOp" not in output
    assert "[REDACTED" in output


def test_health_endpoint_and_cors_policy(tmp_path: Path) -> None:
    data_dir = tmp_path / "jobos_data"
    data_dir.mkdir(parents=True)
    settings = Settings(
        jobos_data_dir=data_dir,
        jobos_env="test",
        jobos_frontend_url="http://127.0.0.1:5173",
    )
    app = create_app(settings, enable_file_logging=True)

    with TestClient(app) as client:
        resp = client.get(
            "/api/v1/health",
            headers={"Origin": "http://127.0.0.1:5173"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert body["environment"] == "test"
        assert body["data_dir"]["path"] == str(data_dir.resolve())
        assert body["data_dir"]["exists"] is True
        assert body["data_dir"]["writable"] is True
        assert resp.headers.get("access-control-allow-origin") == "http://127.0.0.1:5173"

        # Untrusted origin must not receive allow-origin header
        bad_origin_resp = client.get(
            "/api/v1/health",
            headers={"Origin": "https://untrusted.example.com"},
        )
        assert bad_origin_resp.status_code == 200
        assert bad_origin_resp.headers.get("access-control-allow-origin") is None

    log_file = data_dir / "System" / "Agent_Logs" / "job_os.log"
    assert log_file.is_file()
    log_lines = [json.loads(line) for line in log_file.read_text(encoding="utf-8").splitlines() if line]
    assert any(entry["message"] == "JOB OS backend starting" for entry in log_lines)


def test_centralized_error_envelopes(tmp_path: Path) -> None:
    settings = Settings(jobos_data_dir=tmp_path / "data", jobos_env="test")
    app = create_app(settings, enable_file_logging=False)

    @app.get("/api/v1/_test/bad-request")
    def _bad() -> None:
        raise BadRequestError("Invalid parameter provided.", details={"field": "role"})

    @app.get("/api/v1/_test/validate/{item_id}")
    def _validate(item_id: int) -> dict[str, int]:
        return {"item_id": item_id}

    @app.get("/api/v1/_test/crash")
    def _crash() -> None:
        raise RuntimeError("sensitive internal detail must not leak")

    with TestClient(app, raise_server_exceptions=False) as client:
        r_bad = client.get("/api/v1/_test/bad-request")
        assert r_bad.status_code == 400
        assert r_bad.json()["error"]["code"] == "BAD_REQUEST"
        assert r_bad.json()["error"]["details"] == {"field": "role"}

        r_422 = client.get("/api/v1/_test/validate/not-an-int")
        assert r_422.status_code == 422
        assert r_422.json()["error"]["code"] == "VALIDATION_ERROR"

        r_404 = client.get("/api/v1/non-existent-route")
        assert r_404.status_code == 404
        assert r_404.json()["error"]["code"] == "HTTP_404"

        r_500 = client.get("/api/v1/_test/crash")
        assert r_500.status_code == 500
        assert r_500.json()["error"]["code"] == "INTERNAL_SERVER_ERROR"
        assert "sensitive internal detail" not in r_500.text
