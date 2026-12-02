"""Shared validation, normalization, and timestamp helpers for backend services."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone, tzinfo
from functools import lru_cache
import json
import re
from typing import Literal, TypeVar
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.core.exceptions import BadRequestError

_WHITESPACE_RE = re.compile(r"\s+")
_OFFSET_TZ_RE = re.compile(r"^(?:UTC|GMT)?([+-])(\d{2}):?(\d{2})$", re.IGNORECASE)
_HHMM_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")

# Explicit offline fallback table so common IANA timezones (notably Asia/Kolkata) work
# deterministically on Windows hosts even when tzdata is not installed in site-packages.
_FALLBACK_TIMEZONES: dict[str, tzinfo] = {
    "utc": timezone.utc,
    "etc/utc": timezone.utc,
    "asia/kolkata": timezone(timedelta(hours=5, minutes=30), name="Asia/Kolkata"),
    "asia/calcutta": timezone(timedelta(hours=5, minutes=30), name="Asia/Calcutta"),
    "asia/singapore": timezone(timedelta(hours=8), name="Asia/Singapore"),
    "asia/dubai": timezone(timedelta(hours=4), name="Asia/Dubai"),
    "asia/tokyo": timezone(timedelta(hours=9), name="Asia/Tokyo"),
    "europe/london": timezone(timedelta(hours=0), name="Europe/London"),
    "europe/berlin": timezone(timedelta(hours=1), name="Europe/Berlin"),
    "america/new_york": timezone(timedelta(hours=-5), name="America/New_York"),
    "america/chicago": timezone(timedelta(hours=-6), name="America/Chicago"),
    "america/los_angeles": timezone(timedelta(hours=-8), name="America/Los_Angeles"),
}


@lru_cache(maxsize=64)
def resolve_timezone(tz_name: str) -> tzinfo:
    """Resolve an IANA timezone name or fixed UTC offset cleanly without external network calls."""
    cleaned = (tz_name or "").strip()
    if not cleaned:
        raise ValueError("Timezone cannot be blank.")
    try:
        return ZoneInfo(cleaned)
    except (ZoneInfoNotFoundError, KeyError, ValueError):
        pass

    fallback = _FALLBACK_TIMEZONES.get(cleaned.lower())
    if fallback is not None:
        return fallback

    match = _OFFSET_TZ_RE.match(cleaned)
    if match:
        sign = 1 if match.group(1) == "+" else -1
        hours = int(match.group(2))
        minutes = int(match.group(3))
        if hours <= 14 and minutes < 60:
            delta = timedelta(hours=hours, minutes=minutes) * sign
            return timezone(delta, name=cleaned)

    raise ValueError(
        f"Invalid or unsupported timezone '{tz_name}'. Use an IANA timezone like 'Asia/Kolkata' or 'UTC'."
    )


def today_in_timezone(
    tz_name: str = "Asia/Kolkata", now_utc: datetime | None = None
) -> date:
    """Return today's calendar date evaluated in the user's configured timezone."""
    tz = resolve_timezone(tz_name)
    base = now_utc or datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    return base.astimezone(tz).date()


def parse_utc_iso_to_local_date(ts_iso: str | None, tz_name: str = "Asia/Kolkata") -> date | None:
    """Convert an ISO-8601 UTC timestamp string (or calendar YYYY-MM-DD) into local date in tz_name."""
    if not ts_iso or not ts_iso.strip():
        return None
    raw = ts_iso.strip()
    if len(raw) == 10 and raw[4] == "-" and raw[7] == "-":
        try:
            return date.fromisoformat(raw)
        except ValueError:
            return None
    try:
        normalized = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
        dt = datetime.fromisoformat(normalized)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(resolve_timezone(tz_name)).date()
    except ValueError:
        return None


def validate_hhmm_time(value: str | None, field_name: str = "due_time") -> str | None:
    """Validate optional 24-hour HH:MM local time string."""
    cleaned = clean_optional_str(value)
    if cleaned is None:
        return None
    if not _HHMM_RE.match(cleaned):
        raise ValueError(f"{field_name} must use 24-hour HH:MM format (e.g., '09:30').")
    return cleaned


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


_ItemT = TypeVar("_ItemT")


def sort_and_paginate_items(
    items: list[_ItemT],
    *,
    sort_by: str,
    sort_order: str,
    key_builders: dict[str, Callable[[_ItemT], object]],
    id_getter: Callable[[_ItemT], int] | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[list[_ItemT], int]:
    """Validate sort field against explicit allowlist, sort stably, and slice pagination window."""
    if sort_by not in key_builders:
        raise BadRequestError(
            f"Invalid sort_by field '{sort_by}'. Allowed: {sorted(key_builders.keys())}."
        )
    if sort_order not in {"asc", "desc"}:
        raise BadRequestError("sort_order must be 'asc' or 'desc'.")

    primary_fn = key_builders[sort_by]
    reverse = sort_order == "desc"
    fallback_id = id_getter or (lambda item: int(getattr(item, "id", 0)))

    ordered = sorted(
        items,
        key=lambda x: (primary_fn(x), fallback_id(x)),  # type: ignore[type-var]
        reverse=reverse,
    )
    total = len(ordered)
    if limit is None:
        return ordered, total
    return ordered[offset : offset + limit], total
