"""Pydantic application settings loaded from environment variables and .env."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_ENV_FILE = REPO_ROOT / ".env"

AIProviderChoice = Literal["deterministic", "ollama", "gemini_free"]
AutomationModeChoice = Literal["copilot", "approval_gated", "limited_autopilot"]
LogLevelChoice = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


class Settings(BaseSettings):
    """Typed runtime settings with secret masking and zero hardcoded credentials."""

    model_config = SettingsConfigDict(
        env_file=str(DEFAULT_ENV_FILE) if DEFAULT_ENV_FILE.is_file() else None,
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    jobos_data_dir: Path = Field(default=Path(r"D:\JobOS_Data"))
    jobos_env: Literal["development", "test", "production"] = "development"
    jobos_log_level: LogLevelChoice = "INFO"

    jobos_api_host: str = "127.0.0.1"
    jobos_api_port: int = Field(default=8000, ge=1, le=65535)
    jobos_frontend_url: str = "http://127.0.0.1:5173"

    # Optional cache path metadata (read from environment, never hardcoded in logic)
    uv_cache_dir: Path | None = None
    playwright_browsers_path: Path | None = None
    ollama_models: Path | None = None
    jobos_latex_cache_dir: Path | None = None
    tectonic_executable_path: Path | None = Field(
        default=Path(r"E:\JobOS_Tools\Tectonic\tectonic.exe")
    )
    tectonic_cache_dir: Path = Field(default=Path(r"E:\JobOS_Cache\tectonic"))
    latex_temp_dir: Path = Field(default=Path(r"E:\JobOS_Cache\latex_tmp"))
    miktex_executable_path: Path | None = Field(
        default=Path(r"E:\JobOS_Tools\MiKTeXPortable\texmfs\install\miktex\bin\x64\pdflatex.exe")
    )

    # AI Provider Settings (Local Ollama default; Gemini Free strictly opt-in)
    jobos_ai_default_provider: AIProviderChoice = "ollama"
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_default_model: str = ""

    gemini_api_key: SecretStr | None = None
    gemini_default_model: str = "gemini-3.5-flash-lite"
    gemini_allow_sensitive_data: bool = False
    gemini_require_approval_for_pii: bool = True
    gemini_disable_grounding: bool = True

    # GitHub & Optional Free Job Sources
    github_username: str = "vansh-kumar-007"
    github_token: SecretStr | None = None
    himalayas_api_key: SecretStr | None = None
    the_muse_api_key: SecretStr | None = None
    adzuna_app_id: SecretStr | None = None
    adzuna_app_key: SecretStr | None = None

    jobos_automation_mode: AutomationModeChoice = "approval_gated"

    @field_validator("jobos_log_level", mode="before")
    @classmethod
    def _normalize_log_level(cls, value: Any) -> str:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator("jobos_data_dir", mode="before")
    @classmethod
    def _normalize_data_dir(cls, value: Any) -> Path:
        raw = Path(value) if not isinstance(value, Path) else value
        return raw.expanduser().resolve(strict=False)

    @property
    def sqlite_db_path(self) -> Path:
        """Authoritative SQLite database path inside JOBOS_DATA_DIR."""
        return self.jobos_data_dir / "System" / "job_os.db"

    @property
    def logs_dir(self) -> Path:
        """Directory for rotating JSON application logs inside JOBOS_DATA_DIR."""
        return self.jobos_data_dir / "System" / "Agent_Logs"

    @property
    def cors_origins(self) -> list[str]:
        """Strict localhost origins derived from JOBOS_FRONTEND_URL."""
        parsed = urlparse(self.jobos_frontend_url.strip())
        if not parsed.scheme or not parsed.netloc:
            return ["http://127.0.0.1:5173", "http://localhost:5173"]
        origins = [f"{parsed.scheme}://{parsed.netloc}"]
        if parsed.hostname == "127.0.0.1":
            port_part = f":{parsed.port}" if parsed.port else ""
            origins.append(f"{parsed.scheme}://localhost{port_part}")
        elif parsed.hostname == "localhost":
            port_part = f":{parsed.port}" if parsed.port else ""
            origins.append(f"{parsed.scheme}://127.0.0.1{port_part}")
        return list(dict.fromkeys(origins))

    def known_secrets(self) -> tuple[str, ...]:
        """Return non-empty secret strings solely for log redaction filtering."""
        candidates = (
            self.gemini_api_key,
            self.github_token,
            self.himalayas_api_key,
            self.the_muse_api_key,
            self.adzuna_app_id,
            self.adzuna_app_key,
        )
        values: list[str] = []
        for item in candidates:
            if item is not None:
                raw = item.get_secret_value().strip()
                if raw:
                    values.append(raw)
        return tuple(values)

    def safe_public_summary(self) -> dict[str, Any]:
        """Return non-secret configuration suitable for API responses and diagnostics."""
        return {
            "jobos_env": self.jobos_env,
            "jobos_log_level": self.jobos_log_level,
            "jobos_data_dir": str(self.jobos_data_dir),
            "sqlite_db_path": str(self.sqlite_db_path),
            "jobos_api_host": self.jobos_api_host,
            "jobos_api_port": self.jobos_api_port,
            "jobos_frontend_url": self.jobos_frontend_url,
            "cache_paths": {
                "uv_cache_dir": str(self.uv_cache_dir) if self.uv_cache_dir else None,
                "playwright_browsers_path": (
                    str(self.playwright_browsers_path) if self.playwright_browsers_path else None
                ),
                "ollama_models": str(self.ollama_models) if self.ollama_models else None,
                "jobos_latex_cache_dir": (
                    str(self.jobos_latex_cache_dir) if self.jobos_latex_cache_dir else None
                ),
                "tectonic_cache_dir": str(self.tectonic_cache_dir),
                "latex_temp_dir": str(self.latex_temp_dir),
            },
            "ai": {
                "default_provider": self.jobos_ai_default_provider,
                "ollama_base_url": self.ollama_base_url,
                "ollama_default_model": self.ollama_default_model or None,
                "gemini_default_model": self.gemini_default_model,
                "gemini_allow_sensitive_data": self.gemini_allow_sensitive_data,
                "gemini_require_approval_for_pii": self.gemini_require_approval_for_pii,
                "gemini_disable_grounding": self.gemini_disable_grounding,
            },
            "github_username": self.github_username,
            "jobos_automation_mode": self.jobos_automation_mode,
            "credentials_configured": {
                "gemini_api_key": bool(
                    self.gemini_api_key and self.gemini_api_key.get_secret_value().strip()
                ),
                "github_token": bool(
                    self.github_token and self.github_token.get_secret_value().strip()
                ),
                "himalayas_api_key": bool(
                    self.himalayas_api_key and self.himalayas_api_key.get_secret_value().strip()
                ),
                "the_muse_api_key": bool(
                    self.the_muse_api_key and self.the_muse_api_key.get_secret_value().strip()
                ),
                "adzuna_credentials": bool(
                    self.adzuna_app_id
                    and self.adzuna_app_id.get_secret_value().strip()
                    and self.adzuna_app_key
                    and self.adzuna_app_key.get_secret_value().strip()
                ),
            },
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance (call clear_settings_cache() in tests)."""
    return Settings()


def clear_settings_cache() -> None:
    """Reset cached Settings instance."""
    get_settings.cache_clear()
