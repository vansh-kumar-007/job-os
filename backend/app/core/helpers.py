"""Shared validation, normalization, and timestamp helpers for backend services."""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timezone
from urllib.parse import urlparse

_WHITESPACE_RE = re.compile(r"\s+")


def utc_now_iso() -> str:
    """Return an ISO-8601 UTC timestamp string."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def clean_optional_str(value: str | None) -> str | None:
    """Strip surrounding whitespace and convert blank strings to None."""
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def clean_str_list(values: list[str] | None) -> list[str]:
    """Deduplicate case-insensitively while stripping blanks and preserving order."""
    if not values:
        return []
    seen: set[str] = set()
    cleaned: list[str] = []
    for raw in values:
        item = raw.strip()
        if item and item.lower() not in seen:
            seen.add(item.lower())
            cleaned.append(item)
    return cleaned


def decode_json_list(raw: str | None) -> list[str]:
    """Decode a JSON array column safely into a list of strings."""
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        return [str(item) for item in parsed] if isinstance(parsed, list) else []
    except json.JSONDecodeError:
        return []


def normalize_canonical_name(value: str) -> str:
    """Collapse whitespace and lowercase a skill or entity label for dedup checks."""
    return _WHITESPACE_RE.sub(" ", value.strip()).lower()


def validate_iso_date(value: str | None, field_name: str) -> str | None:
    """Validate an optional YYYY-MM-DD calendar date string."""
    cleaned = clean_optional_str(value)
    if cleaned is None:
        return None
    try:
        parsed = date.fromisoformat(cleaned)
    except ValueError as exc:
        raise ValueError(f"{field_name} must be a valid YYYY-MM-DD date.") from exc
    return parsed.isoformat()


def validate_http_url_or_relpath(value: str | None, field_name: str) -> str | None:
    """Validate an HTTP(S) URL or a safe workspace-relative reference path."""
    cleaned = clean_optional_str(value)
    if cleaned is None:
        return None
    if "\x00" in cleaned:
        raise ValueError(f"{field_name} cannot contain null bytes.")
    parsed = urlparse(cleaned)
    if parsed.scheme:
        if parsed.scheme.lower() in {"http", "https"} and parsed.netloc:
            return cleaned
        raise ValueError(f"{field_name} URL must use http:// or https:// and include a host.")
    if cleaned.startswith(("/", "\\")) or ".." in cleaned.replace("\\", "/").split("/"):
        raise ValueError(
            f"{field_name} must be a valid http(s) URL or a safe relative Career Vault path."
        )
    return cleaned.replace("\\", "/")
