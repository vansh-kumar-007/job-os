"""Structured JSON logging with automatic secret redaction."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from typing import Any

from app.core.config import Settings

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)(authorization\s*[:=]\s*bearer\s+)([^\s,;]+)"), r"\1[REDACTED]"),
    (re.compile(r"\b(?:ghp|github_pat|sk|rk|pk)_[A-Za-z0-9_-]{8,}\b"), "[REDACTED_SECRET]"),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"), "[REDACTED_GEMINI_KEY]"),
    (
        re.compile(
            r"(?i)\b([A-Z][A-Z0-9_]*(?:TOKEN|SECRET|API_KEY|PASSWORD|APP_KEY)\s*[:=]\s*)([^\s,;]+)"
        ),
        r"\1[REDACTED]",
    ),
)

_RESERVED_RECORD_ATTRS = frozenset(logging.makeLogRecord({}).__dict__.keys()) | {"message", "asctime"}


def redact_sensitive_text(text: str, known_secrets: tuple[str, ...] = ()) -> str:
    """Scrub secret patterns and known secret values from a string."""
    cleaned = text
    for secret in known_secrets:
        if secret and secret in cleaned:
            cleaned = cleaned.replace(secret, "[REDACTED]")
    for pattern, replacement in _SECRET_PATTERNS:
        cleaned = pattern.sub(replacement, cleaned)
    return cleaned


class SecretRedactingFilter(logging.Filter):
    """Logging filter that strips secrets from messages and extra fields."""

    def __init__(self, known_secrets: tuple[str, ...] = ()) -> None:
        super().__init__()
        self._known_secrets = known_secrets

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_sensitive_text(record.msg, self._known_secrets)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    redact_sensitive_text(a, self._known_secrets) if isinstance(a, str) else a
                    for a in record.args
                )
            elif isinstance(record.args, dict):
                record.args = {
                    k: redact_sensitive_text(v, self._known_secrets) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
        return True


class StructuredJsonFormatter(logging.Formatter):
    """Format log records as single-line UTF-8 JSON objects."""

    def __init__(self, known_secrets: tuple[str, ...] = ()) -> None:
        super().__init__()
        self._known_secrets = known_secrets

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_sensitive_text(record.getMessage(), self._known_secrets),
        }
        extras = {
            key: redact_sensitive_text(val, self._known_secrets) if isinstance(val, str) else val
            for key, val in record.__dict__.items()
            if key not in _RESERVED_RECORD_ATTRS and not key.startswith("_")
        }
        if extras:
            payload["extra"] = extras
        if record.exc_info:
            payload["exception"] = redact_sensitive_text(
                self.formatException(record.exc_info), self._known_secrets
            )
        return json.dumps(payload, ensure_ascii=False, default=str)


def configure_logging(settings: Settings, *, enable_file_logging: bool = True) -> logging.Logger:
    """Configure application logger with JSON output and secret redaction."""
    logger = logging.getLogger("job_os")
    logger.setLevel(getattr(logging, settings.jobos_log_level, logging.INFO))
    logger.propagate = False

    # Close existing handlers cleanly before reconfiguring (important for tests/reloads)
    for existing in list(logger.handlers):
        logger.removeHandler(existing)
        existing.close()

    secrets = settings.known_secrets()
    formatter = StructuredJsonFormatter(secrets)
    redactor = SecretRedactingFilter(secrets)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    console_handler.addFilter(redactor)
    logger.addHandler(console_handler)

    if enable_file_logging:
        try:
            settings.logs_dir.mkdir(parents=True, exist_ok=True)
            log_path = settings.logs_dir / "job_os.log"
            file_handler = RotatingFileHandler(
                log_path,
                maxBytes=5 * 1024 * 1024,
                backupCount=3,
                encoding="utf-8",
            )
            file_handler.setFormatter(formatter)
            file_handler.addFilter(redactor)
            logger.addHandler(file_handler)
        except OSError as exc:
            logger.warning(
                "File logging disabled because log directory is unavailable: %s",
                type(exc).__name__,
            )

    return logger
