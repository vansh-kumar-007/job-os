"""Unified public job feed source manager, compliance rate guards, and preview/sync orchestration."""

from __future__ import annotations

import json
import sqlite3
import time
from datetime import datetime, timezone
from typing import Any

import httpx

from app.core.config import Settings
from app.core.exceptions import BadRequestError, ConflictError, JobOSError, NotFoundError
from app.core.helpers import today_in_timezone, utc_now_iso
from app.db import DatabaseManager
from app.schemas.feeds import (
    FeedInterestPresetsResponse,
    FeedPreviewPostingItem,
    FeedProviderChoice,
    FeedSearchParams,
    FeedSearchPreviewResponse,
    FeedSourceResponse,
    FeedSourceUpdate,
    FeedSyncExecutionResponse,
    FeedSyncItemResult,
    FeedSyncRequest,
    FeedSyncRunResponse,
    FeedTestConnectionResponse,
)
from app.services.ats.http_client import ATSFetchError, SleepFn
from app.services.feeds import THE_MUSE_BLOCK_REASON, FeedSearchQuery, get_feed_connector
from app.services.feeds.base import redact_url_secrets
from app.services.feeds.jobicy import JobicyConnector
from app.services.ingestion import classify_candidate_against_db, upsert_normalized_candidate
from app.services.settings_service import load_preferences
from app.services.vault import WorkspaceVaultManager

TARGET_ROLE_PRESETS: list[str] = [
    "AI Engineer",
    "Machine Learning Engineer",
    "Applied AI",
    "LLM Engineer",
    "Python Developer",
    "Backend Developer",
    "Software Engineer",
    "Data Engineer",
    "Data Scientist",
    "AI Automation",
]
TARGET_LOCATION_PRESETS: list[str] = [
    "India",
    "Delhi NCR",
    "Bengaluru",
    "Hyderabad",
    "Pune",
    "Mumbai",
    "Chennai",
    "Noida",
    "Gurugram",
]

_SEED_PROVIDERS: tuple[dict[str, Any], ...] = (
    {
        "provider": "remotive",
        "display_name": "Remotive Public Remote Feed",
        "enabled": 1,
        "availability_status": "available",
        "availability_reason": "Keyless public JSON feed (24h delay; recommended max 4 syncs/day & <=2 RPM).",
        "base_url": "https://remotive.com/api/remote-jobs",
        "docs_url": "https://remotive.com/remote-jobs/api",
        "attribution_text": "Remotive",
        "attribution_url": "https://remotive.com/",
        "requires_key": 0,
        "optional_key_supported": 0,
        "rate_limit_rule_json": json.dumps(
            {
                "max_syncs_per_day": 4,
                "min_interval_seconds": 30,
                "max_rpm": 2,
                "data_delay_hours": 24,
            }
        ),
    },
    {
        "provider": "himalayas",
        "display_name": "Himalayas Remote Jobs API",
        "enabled": 1,
        "availability_status": "available",
        "availability_reason": "Keyless public cursor API (optional HIMALAYAS_API_KEY increases quota to 60 RPM). Preserves exact applicationLink.",
        "base_url": "https://himalayas.app/jobs/api",
        "docs_url": "https://himalayas.app/api",
        "attribution_text": "Himalayas",
        "attribution_url": "https://himalayas.app/",
        "requires_key": 0,
        "optional_key_supported": 1,
        "rate_limit_rule_json": json.dumps(
            {
                "max_syncs_per_day": 12,
                "min_interval_seconds": 15,
                "pagination": "cursor",
            }
        ),
    },
    {
        "provider": "jobicy",
        "display_name": "Jobicy Public Jobs API",
        "enabled": 1,
        "availability_status": "available",
        "availability_reason": "Public keyless 7-day rolling feed (zero commercial API/wallet). Recommended <=1 automated poll/hour.",
        "base_url": "https://jobicy.com/api/jobs",
        "docs_url": "https://jobicy.com/jobs-rss-feed",
        "attribution_text": "Jobicy",
        "attribution_url": "https://jobicy.com/",
        "requires_key": 0,
        "optional_key_supported": 0,
        "rate_limit_rule_json": json.dumps(
            {
                "max_syncs_per_day": 12,
                "min_interval_seconds": 3600,
                "rolling_window_days": 7,
                "pagination": "cursor",
            }
        ),
    },
    {
        "provider": "the_muse",
        "display_name": "The Muse API v2",
        "enabled": 0,
        "availability_status": "blocked",
        "availability_reason": THE_MUSE_BLOCK_REASON,
        "base_url": "https://www.themuse.com/api/public/jobs",
        "docs_url": "https://www.themuse.com/developers/api/v2",
        "attribution_text": "The Muse",
        "attribution_url": "https://www.themuse.com/",
        "requires_key": 0,
        "optional_key_supported": 1,
        "rate_limit_rule_json": json.dumps(
            {
                "blocked": True,
                "reason": "HTTP 403 Cloudflare anti-bot challenge",
            }
        ),
    },
    {
        "provider": "adzuna_in",
        "display_name": "Adzuna India (Optional Personal)",
        "enabled": 0,
        "availability_status": "optional_credentials_required",
        "availability_reason": (
            "Opt-in personal India job search only (developer.adzuna.com/docs/terms_of_service). "
            "Disabled by default; configure local ADZUNA_APP_ID and ADZUNA_APP_KEY in .env to enable."
        ),
        "base_url": "https://api.adzuna.com/v1/api/jobs/in/search/1",
        "docs_url": "https://developer.adzuna.com/",
        "attribution_text": "Adzuna India",
        "attribution_url": "https://www.adzuna.in/",
        "requires_key": 1,
        "optional_key_supported": 1,
        "rate_limit_rule_json": json.dumps(
            {
                "max_syncs_per_day": 6,
                "min_interval_seconds": 60,
                "personal_use_only": True,
            }
        ),
    },
)


def _decode_json_dict(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def _credentials_configured_for_provider(provider: str, settings: Settings | None) -> bool:
    if settings is None:
        return False
    if provider == "himalayas":
        return bool(settings.himalayas_api_key and settings.himalayas_api_key.get_secret_value().strip())
    if provider == "the_muse":
        return bool(settings.the_muse_api_key and settings.the_muse_api_key.get_secret_value().strip())
    if provider == "adzuna_in":
        return bool(
            settings.adzuna_app_id
            and settings.adzuna_app_id.get_secret_value().strip()
            and settings.adzuna_app_key
            and settings.adzuna_app_key.get_secret_value().strip()
        )
    return True


def ensure_feed_sources_seeded(db: DatabaseManager) -> None:
    """Idempotently seed all 5 official feed source registry entries."""
    now = utc_now_iso()
    with db.transaction() as conn:
        for spec in _SEED_PROVIDERS:
            conn.execute(
                """
                INSERT OR IGNORE INTO job_feed_sources (
                    provider, display_name, enabled, availability_status, availability_reason,
                    base_url, docs_url, attribution_text, attribution_url,
                    requires_key, optional_key_supported, rate_limit_rule_json,
                    default_query_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '{}', ?, ?);
                """,
                (
                    spec["provider"],
                    spec["display_name"],
                    spec["enabled"],
                    spec["availability_status"],
                    spec["availability_reason"],
                    spec["base_url"],
                    spec["docs_url"],
                    spec["attribution_text"],
                    spec["attribution_url"],
                    spec["requires_key"],
                    spec["optional_key_supported"],
                    spec["rate_limit_rule_json"],
                    now,
                    now,
                ),
            )


def _row_to_run(row: sqlite3.Row) -> FeedSyncRunResponse:
    return FeedSyncRunResponse(
        id=row["id"],
        source_id=row["source_id"],
        provider=row["provider"],
        mode=row["mode"],
        status=row["status"],
        query_params=_decode_json_dict(row["query_params_json"]),
        started_at=row["started_at"],
        finished_at=row["finished_at"],
        total_retrieved=row["total_retrieved"],
        after_local_filter_count=row["after_local_filter_count"],
        new_count=row["new_count"],
        updated_count=row["updated_count"],
        unchanged_count=row["unchanged_count"],
        duplicate_count=row["duplicate_count"],
        expired_count=row["expired_count"],
        failed_count=row["failed_count"],
        error_summary=row["error_summary"],
        details=_decode_json_dict(row["details_json"]),
    )


def _compute_rate_limit_status(
    row: sqlite3.Row, today_local: str, creds_ok: bool
) -> tuple[str, int]:
    status = row["availability_status"]
    if status == "blocked":
        return "blocked_by_provider_gate", 0
    if row["requires_key"] and not creds_ok:
        return "credentials_required", 0
    if not bool(row["enabled"]):
        return "disabled", 0

    rule = _decode_json_dict(row["rate_limit_rule_json"])
    syncs_today = int(row["syncs_today_count"] or 0) if row["syncs_today_date"] == today_local else 0
    max_per_day = rule.get("max_syncs_per_day")
    if isinstance(max_per_day, int) and syncs_today >= max_per_day:
        return f"daily_cap_reached ({syncs_today}/{max_per_day} today)", syncs_today

    last_sync = row["last_successful_sync_at"]
    min_interval = rule.get("min_interval_seconds")
    if isinstance(min_interval, int) and min_interval > 0 and last_sync:
        try:
            dt_last = datetime.fromisoformat(str(last_sync).replace("Z", "+00:00"))
            elapsed = (datetime.now(timezone.utc) - dt_last).total_seconds()
            if elapsed < min_interval:
                wait_s = max(1, int(min_interval - elapsed))
                return f"cooldown ({wait_s}s remaining)", syncs_today
        except ValueError:
            pass
    return f"ready ({syncs_today} syncs today)", syncs_today


def _fetch_source_in_conn(
    conn: sqlite3.Connection,
    source_id: int,
    *,
    today_local: str,
    settings: Settings | None,
) -> FeedSourceResponse:
    row = conn.execute("SELECT * FROM job_feed_sources WHERE id = ?;", (source_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"Feed source {source_id} was not found.")

    provider = str(row["provider"])
    creds_ok = _credentials_configured_for_provider(provider, settings)
    avail_status = row["availability_status"]
    if provider == "adzuna_in" and creds_ok and avail_status == "optional_credentials_required":
        avail_status = "available"

    counts_row = conn.execute(
        """
        SELECT
            COUNT(*) AS total_cnt,
            SUM(CASE WHEN j.is_active = 1 AND l.is_active_on_source = 1 THEN 1 ELSE 0 END) AS active_cnt
        FROM job_source_links l
        JOIN jobs j ON j.id = l.job_id
        WHERE l.source_provider = ?;
        """,
        (provider,),
    ).fetchone()

    latest_run_row = conn.execute(
        "SELECT * FROM feed_sync_runs WHERE source_id = ? ORDER BY id DESC LIMIT 1;",
        (source_id,),
    ).fetchone()

    rate_status, syncs_today = _compute_rate_limit_status(row, today_local, creds_ok)
    return FeedSourceResponse(
        id=row["id"],
        provider=row["provider"],
        display_name=row["display_name"],
        enabled=bool(row["enabled"]),
        availability_status=avail_status,
        availability_reason=row["availability_reason"],
        base_url=row["base_url"],
        docs_url=row["docs_url"],
        attribution_text=row["attribution_text"],
        attribution_url=row["attribution_url"],
        requires_key=bool(row["requires_key"]),
        optional_key_supported=bool(row["optional_key_supported"]),
        credentials_configured=creds_ok,
        rate_limit_rule=_decode_json_dict(row["rate_limit_rule_json"]),
        default_query=_decode_json_dict(row["default_query_json"]),
        last_sync_attempt_at=row["last_sync_attempt_at"],
        last_successful_sync_at=row["last_successful_sync_at"],
        last_error=row["last_error"],
        last_rate_limit_reset_at=row["last_rate_limit_reset_at"],
        last_available_count=row["last_available_count"],
        syncs_today_count=syncs_today,
        syncs_today_date=row["syncs_today_date"],
        rate_limit_status=rate_status,
        linked_jobs_count=int(counts_row["total_cnt"] or 0) if counts_row else 0,
        active_jobs_count=int(counts_row["active_cnt"] or 0) if counts_row else 0,
        latest_run=_row_to_run(latest_run_row) if latest_run_row else None,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def get_interest_presets() -> FeedInterestPresetsResponse:
    return FeedInterestPresetsResponse(
        target_roles=TARGET_ROLE_PRESETS,
        target_locations=TARGET_LOCATION_PRESETS,
        india_cities=["Bengaluru", "Hyderabad", "Pune", "Delhi NCR", "Mumbai", "Chennai"],
    )


def list_feed_sources(
    db: DatabaseManager, settings: Settings | None = None
) -> list[FeedSourceResponse]:
    ensure_feed_sources_seeded(db)
    prefs = load_preferences(db)
    today_local = today_in_timezone(prefs.timezone).isoformat()
    with db.connection() as conn:
        rows = conn.execute("SELECT id FROM job_feed_sources ORDER BY id ASC;").fetchall()
        return [
            _fetch_source_in_conn(conn, int(r["id"]), today_local=today_local, settings=settings)
            for r in rows
        ]


def update_feed_source(
    db: DatabaseManager,
    source_id: int,
    payload: FeedSourceUpdate,
    *,
    settings: Settings | None = None,
) -> FeedSourceResponse:
    ensure_feed_sources_seeded(db)
    prefs = load_preferences(db)
    today_local = today_in_timezone(prefs.timezone).isoformat()
    updates = payload.model_dump(exclude_unset=True)
    now = utc_now_iso()

    with db.transaction() as conn:
        row = conn.execute("SELECT * FROM job_feed_sources WHERE id = ?;", (source_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"Feed source {source_id} was not found.")
        provider = str(row["provider"])

        new_enabled = bool(row["enabled"])
        if "enabled" in updates and updates["enabled"] is not None:
            requested = bool(updates["enabled"])
            if requested:
                if row["availability_status"] == "blocked":
                    raise ConflictError(
                        row["availability_reason"]
                        or f"Feed provider '{provider}' is blocked and cannot be enabled."
                    )
                if row["requires_key"] and not _credentials_configured_for_provider(provider, settings):
                    raise BadRequestError(
                        f"Cannot enable '{provider}': required credentials are not configured in local .env."
                    )
            new_enabled = requested

        new_default_q = (
            json.dumps(payload.default_query.model_dump())
            if payload.default_query is not None
            else row["default_query_json"]
        )
        conn.execute(
            """
            UPDATE job_feed_sources
            SET enabled = ?, default_query_json = ?, updated_at = ?
            WHERE id = ?;
            """,
            (int(new_enabled), new_default_q, now, source_id),
        )
        return _fetch_source_in_conn(conn, source_id, today_local=today_local, settings=settings)


def _map_feed_error(exc: ATSFetchError) -> JobOSError:
    if exc.status_kind == "credentials_required":
        return BadRequestError(exc.message, details={"provider": exc.provider, "status_kind": exc.status_kind})
    if exc.status_kind == "access_denied":
        return JobOSError(
            exc.message,
            code="FEED_BLOCKED_OR_DENIED",
            status_code=403,
            details={"provider": exc.provider, "http_status": exc.status_code},
        )
    if exc.status_kind == "rate_limited":
        return JobOSError(
            exc.message,
            code="FEED_RATE_LIMITED",
            status_code=429,
            details={"provider": exc.provider, "http_status": 429},
        )
    return JobOSError(
        exc.message,
        code=f"FEED_{exc.status_kind.upper()}",
        status_code=502,
        details={"provider": exc.provider, "http_status": exc.status_code},
    )


def _to_connector_query(params: FeedSearchParams) -> FeedSearchQuery:
    return FeedSearchQuery(
        keyword=params.keyword,
        company=params.company,
        location=params.location,
        country=params.country,
        geo=params.geo,
        category=params.category,
        industry=params.industry,
        seniority=params.seniority,
        employment_type=params.employment_type,
        work_mode=params.work_mode,
        india_remote_only=params.india_remote_only,
        salary_min=params.salary_min,
        posted_after=params.posted_after,
        timezone=params.timezone,
        limit=params.limit,
    )


def _check_source_ready_and_rate_limit(
    src: FeedSourceResponse, *, mode: str, force_bypass_cooldown: bool
) -> None:
    if src.availability_status == "blocked":
        raise ConflictError(src.availability_reason or f"{src.display_name} is currently blocked.")
    if src.requires_key and not src.credentials_configured:
        raise BadRequestError(
            src.availability_reason or f"{src.display_name} requires local credentials in .env."
        )
    if not src.enabled:
        raise ConflictError(f"{src.display_name} is disabled. Enable it before fetching.")
    if force_bypass_cooldown or mode != "sync":
        return

    rule = src.rate_limit_rule
    max_per_day = rule.get("max_syncs_per_day")
    if isinstance(max_per_day, int) and src.syncs_today_count >= max_per_day:
        raise JobOSError(
            f"Daily sync limit reached for {src.display_name} ({src.syncs_today_count}/{max_per_day} today) to obey provider policy.",
            code="FEED_RATE_LIMITED",
            status_code=429,
            details={"provider": src.provider, "syncs_today": src.syncs_today_count, "max_per_day": max_per_day},
        )
    min_interval = rule.get("min_interval_seconds")
    if isinstance(min_interval, int) and min_interval > 0 and src.last_successful_sync_at:
        try:
            dt_last = datetime.fromisoformat(src.last_successful_sync_at.replace("Z", "+00:00"))
            elapsed = (datetime.now(timezone.utc) - dt_last).total_seconds()
            if elapsed < min_interval:
                remaining = max(1, int(min_interval - elapsed))
                raise JobOSError(
                    f"Please wait {remaining}s before syncing {src.display_name} again to respect provider rate limits.",
                    code="FEED_RATE_LIMITED",
                    status_code=429,
                    details={"provider": src.provider, "retry_after_seconds": remaining},
                )
        except ValueError:
            pass


def test_feed_connection(
    db: DatabaseManager,
    source_id: int,
    *,
    settings: Settings | None = None,
    transport: httpx.BaseTransport | None = None,
    sleep_fn: SleepFn | None = None,
) -> FeedTestConnectionResponse:
    ensure_feed_sources_seeded(db)
    prefs = load_preferences(db)
    today_local = today_in_timezone(prefs.timezone).isoformat()
    with db.connection() as conn:
        src = _fetch_source_in_conn(conn, source_id, today_local=today_local, settings=settings)

    if src.availability_status == "blocked":
        return FeedTestConnectionResponse(
            ok=False,
            provider=src.provider,
            status_kind="blocked",
            message=src.availability_reason or "Provider is blocked.",
            endpoint_url=src.base_url,
            total_postings=0,
        )
    if src.requires_key and not src.credentials_configured:
        return FeedTestConnectionResponse(
            ok=False,
            provider=src.provider,
            status_kind="credentials_required",
            message=src.availability_reason or "Missing required credentials.",
            endpoint_url=src.base_url,
            total_postings=0,
        )

    connector = get_feed_connector(src.provider)
    t0 = time.perf_counter()
    started = utc_now_iso()
    try:
        res = connector.fetch_jobs(
            FeedSearchQuery(limit=3),
            settings=settings,
            transport=transport,
            sleep_fn=sleep_fn,
        )
    except ATSFetchError as exc:
        latency_ms = int((time.perf_counter() - t0) * 1000)
        finished = utc_now_iso()
        run_status = "blocked" if exc.status_kind == "access_denied" else "rate_limited" if exc.status_kind == "rate_limited" else "failed"
        with db.transaction() as conn:
            conn.execute(
                "UPDATE job_feed_sources SET last_sync_attempt_at = ?, last_error = ?, updated_at = ? WHERE id = ?;",
                (finished, exc.message, finished, source_id),
            )
            conn.execute(
                """
                INSERT INTO feed_sync_runs (
                    source_id, provider, mode, status, started_at, finished_at, error_summary
                ) VALUES (?, ?, 'test', ?, ?, ?, ?);
                """,
                (source_id, src.provider, run_status, started, finished, exc.message),
            )
        return FeedTestConnectionResponse(
            ok=False,
            provider=src.provider,
            status_kind=exc.status_kind,
            message=exc.message,
            endpoint_url=src.base_url,
            latency_ms=latency_ms,
        )

    latency_ms = int((time.perf_counter() - t0) * 1000)
    finished = utc_now_iso()
    safe_url = redact_url_secrets(res.endpoint_url)
    with db.transaction() as conn:
        conn.execute(
            """
            UPDATE job_feed_sources
            SET last_sync_attempt_at = ?, last_error = NULL, last_available_count = ?, updated_at = ?
            WHERE id = ?;
            """,
            (finished, res.total_raw_items, finished, source_id),
        )
        conn.execute(
            """
            INSERT INTO feed_sync_runs (
                source_id, provider, mode, status, started_at, finished_at,
                total_retrieved, after_local_filter_count, details_json
            ) VALUES (?, ?, 'test', 'completed', ?, ?, ?, ?, ?);
            """,
            (
                source_id,
                src.provider,
                started,
                finished,
                res.total_raw_items,
                len(res.postings),
                json.dumps({"endpoint_url": safe_url}),
            ),
        )

    return FeedTestConnectionResponse(
        ok=True,
        provider=src.provider,
        status_kind="valid",
        message=f"Connected to {src.display_name} ({res.total_raw_items} postings returned).",
        endpoint_url=safe_url,
        total_postings=res.total_raw_items,
        sample_titles=[p.title for p in res.postings[:5]],
        latency_ms=latency_ms,
    )


def search_preview_feed(
    db: DatabaseManager,
    source_id: int,
    params: FeedSearchParams,
    *,
    settings: Settings | None = None,
    transport: httpx.BaseTransport | None = None,
    sleep_fn: SleepFn | None = None,
) -> FeedSearchPreviewResponse:
    ensure_feed_sources_seeded(db)
    prefs = load_preferences(db)
    today_local = today_in_timezone(prefs.timezone).isoformat()
    with db.connection() as conn:
        src = _fetch_source_in_conn(conn, source_id, today_local=today_local, settings=settings)

    _check_source_ready_and_rate_limit(src, mode="search_preview", force_bypass_cooldown=False)
    started = utc_now_iso()
    with db.transaction() as conn:
        cur = conn.execute(
            """
            INSERT INTO feed_sync_runs (
                source_id, provider, mode, status, query_params_json, started_at
            ) VALUES (?, ?, 'search_preview', 'running', ?, ?);
            """,
            (source_id, src.provider, json.dumps(params.model_dump()), started),
        )
        run_id = int(cur.lastrowid)

    connector = get_feed_connector(src.provider)
    try:
        fetch_res = connector.fetch_jobs(
            _to_connector_query(params),
            settings=settings,
            transport=transport,
            sleep_fn=sleep_fn,
        )
    except ATSFetchError as exc:
        finished = utc_now_iso()
        run_status = "blocked" if exc.status_kind == "access_denied" else "rate_limited" if exc.status_kind == "rate_limited" else "failed"
        with db.transaction() as conn:
            conn.execute(
                "UPDATE job_feed_sources SET last_sync_attempt_at = ?, last_error = ?, updated_at = ? WHERE id = ?;",
                (finished, exc.message, finished, source_id),
            )
            conn.execute(
                "UPDATE feed_sync_runs SET status = ?, finished_at = ?, error_summary = ? WHERE id = ?;",
                (run_status, finished, exc.message, run_id),
            )
        raise _map_feed_error(exc) from exc

    finished = utc_now_iso()
    safe_url = redact_url_secrets(fetch_res.endpoint_url)
    preview_items: list[FeedPreviewPostingItem] = []
    counts = {"new": 0, "updated": 0, "unchanged": 0, "potential_duplicate": 0}

    with db.transaction() as conn:
        for cand in fetch_res.postings:
            cls = classify_candidate_against_db(conn, cand)
            counts[cls.status] += 1
            preview_items.append(
                FeedPreviewPostingItem(
                    external_job_id=cand.external_job_id,
                    title=cand.title,
                    company_name=cand.company_name,
                    source_provider=src.provider,
                    source_job_url=cand.source_job_url,
                    apply_url=cand.apply_url,
                    attribution_text=cand.attribution_text,
                    attribution_url=cand.attribution_url,
                    location=cand.location,
                    geo_restrictions=cand.geo_restrictions,
                    india_eligible=cand.india_eligible,
                    india_eligibility_reason=cand.india_eligibility_reason,
                    work_mode=cand.work_mode,
                    employment_type=cand.employment_type,
                    seniority=cand.seniority,
                    categories=cand.categories,
                    salary_disclosed=cand.salary_disclosed,
                    salary_min=cand.salary_min,
                    salary_max=cand.salary_max,
                    salary_currency=cand.salary_currency,
                    salary_period=cand.salary_period,
                    salary_is_estimated=cand.salary_is_estimated,
                    salary_raw_text=cand.salary_raw_text,
                    extracted_skills=cand.extracted_skills,
                    source_publication_date=cand.source_publication_date,
                    source_expiry_date=cand.source_expiry_date,
                    status=cls.status,  # type: ignore[arg-type]
                    existing_job_id=cls.existing_job_id,
                    changed_fields=cls.changed_fields,
                    preserved_user_fields=cls.preserved_user_fields,
                    duplicate_candidates=cls.duplicate_candidates,
                )
            )
        conn.execute(
            """
            UPDATE job_feed_sources
            SET last_sync_attempt_at = ?, last_error = NULL, last_available_count = ?, updated_at = ?
            WHERE id = ?;
            """,
            (finished, fetch_res.total_raw_items, finished, source_id),
        )
        conn.execute(
            """
            UPDATE feed_sync_runs
            SET status = 'completed', finished_at = ?, total_retrieved = ?,
                after_local_filter_count = ?, new_count = ?, updated_count = ?,
                unchanged_count = ?, duplicate_count = ?, expired_count = ?,
                details_json = ?
            WHERE id = ?;
            """,
            (
                finished,
                fetch_res.total_raw_items,
                len(fetch_res.postings),
                counts["new"],
                counts["updated"],
                counts["unchanged"],
                counts["potential_duplicate"],
                len(fetch_res.expired_external_ids),
                json.dumps(
                    {
                        "endpoint_url": safe_url,
                        "upstream_filters": fetch_res.applied_upstream_filters,
                        "local_filters": fetch_res.local_filters_applied,
                    }
                ),
                run_id,
            ),
        )
        updated_source = _fetch_source_in_conn(
            conn, source_id, today_local=today_local, settings=settings
        )

    return FeedSearchPreviewResponse(
        source=updated_source,
        run_id=run_id,
        endpoint_url=safe_url,
        fetched_at=finished,
        total_retrieved=fetch_res.total_raw_items,
        after_local_filter_count=len(fetch_res.postings),
        applied_upstream_filters=fetch_res.applied_upstream_filters,
        local_filters_applied=fetch_res.local_filters_applied,
        new_count=counts["new"],
        updated_count=counts["updated"],
        unchanged_count=counts["unchanged"],
        potential_duplicate_count=counts["potential_duplicate"],
        warnings=fetch_res.item_warnings,
        postings=preview_items,
    )


def sync_feed_source(
    db: DatabaseManager,
    vault: WorkspaceVaultManager | None,
    source_id: int,
    payload: FeedSyncRequest,
    *,
    settings: Settings | None = None,
    transport: httpx.BaseTransport | None = None,
    sleep_fn: SleepFn | None = None,
) -> FeedSyncExecutionResponse:
    """Explicitly sync/import selected or all filtered feed postings into JOB OS idempotently."""
    ensure_feed_sources_seeded(db)
    prefs = load_preferences(db)
    today_local = today_in_timezone(prefs.timezone).isoformat()
    with db.connection() as conn:
        src = _fetch_source_in_conn(conn, source_id, today_local=today_local, settings=settings)

    _check_source_ready_and_rate_limit(
        src, mode="sync", force_bypass_cooldown=payload.force_bypass_cooldown
    )

    if not payload.import_all and not [x.strip() for x in payload.selected_external_ids if x.strip()]:
        raise BadRequestError("Select at least one posting or set import_all=true.")

    started = utc_now_iso()
    with db.transaction() as conn:
        cur = conn.execute(
            """
            INSERT INTO feed_sync_runs (
                source_id, provider, mode, status, query_params_json, started_at
            ) VALUES (?, ?, 'sync', 'running', ?, ?);
            """,
            (source_id, src.provider, json.dumps(payload.query.model_dump()), started),
        )
        run_id = int(cur.lastrowid)

    connector = get_feed_connector(src.provider)
    try:
        fetch_res = connector.fetch_jobs(
            _to_connector_query(payload.query),
            settings=settings,
            transport=transport,
            sleep_fn=sleep_fn,
        )
    except ATSFetchError as exc:
        finished = utc_now_iso()
        run_status = "blocked" if exc.status_kind == "access_denied" else "rate_limited" if exc.status_kind == "rate_limited" else "failed"
        with db.transaction() as conn:
            conn.execute(
                "UPDATE job_feed_sources SET last_sync_attempt_at = ?, last_error = ?, updated_at = ? WHERE id = ?;",
                (finished, exc.message, finished, source_id),
            )
            conn.execute(
                "UPDATE feed_sync_runs SET status = ?, finished_at = ?, error_summary = ? WHERE id = ?;",
                (run_status, finished, exc.message, run_id),
            )
        raise _map_feed_error(exc) from exc

    selected_set = {x.strip() for x in payload.selected_external_ids if x.strip()}
    allow_dup_set = {x.strip() for x in payload.allow_duplicate_external_ids if x.strip()}
    counts = {
        "imported": 0,
        "updated": 0,
        "unchanged": 0,
        "auto_linked": 0,
        "duplicate_skipped": 0,
        "failed": len(fetch_res.item_warnings),
    }
    items_out: list[FeedSyncItemResult] = []
    warnings = list(fetch_res.item_warnings)

    for cand in fetch_res.postings:
        if not payload.import_all and cand.external_job_id not in selected_set:
            continue
        allow_dup = payload.allow_all_duplicates or (cand.external_job_id in allow_dup_set)
        try:
            outcome, job_id = upsert_normalized_candidate(
                db,
                vault,
                cand,
                sync_run_id=run_id,
                allow_duplicate=allow_dup,
                auto_link_exact=payload.auto_link_exact,
            )
            if outcome == "auto_linked":
                counts["auto_linked"] += 1
                counts["unchanged"] += 1
            else:
                counts[outcome] += 1
            items_out.append(
                FeedSyncItemResult(
                    external_job_id=cand.external_job_id,
                    title=cand.title,
                    outcome=outcome,  # type: ignore[arg-type]
                    job_id=job_id,
                )
            )
        except ConflictError as exc:
            counts["duplicate_skipped"] += 1
            items_out.append(
                FeedSyncItemResult(
                    external_job_id=cand.external_job_id,
                    title=cand.title,
                    outcome="duplicate_skipped",
                    reason=exc.message,
                )
            )
        except Exception as exc:  # noqa: BLE001
            counts["failed"] += 1
            warnings.append(f"{cand.title}: {exc}")
            items_out.append(
                FeedSyncItemResult(
                    external_job_id=cand.external_job_id,
                    title=cand.title,
                    outcome="failed",
                    reason=str(exc),
                )
            )

    finished = utc_now_iso()
    expired_marked = 0
    with db.transaction() as conn:
        # Explicitly mark known expired items (e.g. expiryDate < today) inactive without deleting history
        if fetch_res.expired_external_ids:
            for exp_id in fetch_res.expired_external_ids:
                row_exp = conn.execute(
                    """
                    SELECT id, job_id FROM job_source_links
                    WHERE source_provider = ? AND external_job_id = ? AND is_active_on_source = 1;
                    """,
                    (src.provider, exp_id),
                ).fetchone()
                if row_exp is not None:
                    expired_marked += 1
                    conn.execute(
                        "UPDATE job_source_links SET is_active_on_source = 0, last_synced_at = ? WHERE id = ?;",
                        (finished, row_exp["id"]),
                    )
                    conn.execute(
                        "UPDATE jobs SET is_active = 0, updated_at = ? WHERE id = ?;",
                        (finished, row_exp["job_id"]),
                    )

        prev_syncs = src.syncs_today_count + 1
        final_status = "partial_success" if counts["failed"] > 0 else "completed"
        conn.execute(
            """
            UPDATE job_feed_sources
            SET last_sync_attempt_at = ?,
                last_successful_sync_at = ?,
                last_error = NULL,
                last_available_count = ?,
                syncs_today_count = ?,
                syncs_today_date = ?,
                updated_at = ?
            WHERE id = ?;
            """,
            (
                finished,
                finished,
                fetch_res.total_raw_items,
                prev_syncs,
                today_local,
                finished,
                source_id,
            ),
        )
        conn.execute(
            """
            UPDATE feed_sync_runs
            SET status = ?,
                finished_at = ?,
                total_retrieved = ?,
                after_local_filter_count = ?,
                new_count = ?,
                updated_count = ?,
                unchanged_count = ?,
                duplicate_count = ?,
                expired_count = ?,
                failed_count = ?,
                error_summary = ?,
                details_json = ?
            WHERE id = ?;
            """,
            (
                final_status,
                finished,
                fetch_res.total_raw_items,
                len(fetch_res.postings),
                counts["imported"],
                counts["updated"],
                counts["unchanged"],
                counts["duplicate_skipped"],
                expired_marked + len(fetch_res.expired_external_ids),
                counts["failed"],
                "; ".join(warnings[:5]) if warnings else None,
                json.dumps(
                    {
                        "endpoint_url": redact_url_secrets(fetch_res.endpoint_url),
                        "upstream_filters": fetch_res.applied_upstream_filters,
                        "local_filters": fetch_res.local_filters_applied,
                    }
                ),
                run_id,
            ),
        )
        run_row = conn.execute("SELECT * FROM feed_sync_runs WHERE id = ?;", (run_id,)).fetchone()
        assert run_row is not None
        updated_source = _fetch_source_in_conn(
            conn, source_id, today_local=today_local, settings=settings
        )

    return FeedSyncExecutionResponse(
        source=updated_source,
        run=_row_to_run(run_row),
        applied_upstream_filters=fetch_res.applied_upstream_filters,
        local_filters_applied=fetch_res.local_filters_applied,
        warnings=warnings,
        items=items_out,
    )


def check_jobicy_stored_expiries(
    db: DatabaseManager,
    source_id: int,
    *,
    settings: Settings | None = None,
    transport: httpx.BaseTransport | None = None,
    sleep_fn: SleepFn | None = None,
) -> dict[str, int]:
    """Verify active stored Jobicy jobs against /api/jobs/status without deleting 7-day-aged active roles."""
    ensure_feed_sources_seeded(db)
    prefs = load_preferences(db)
    today_local = today_in_timezone(prefs.timezone).isoformat()
    with db.connection() as conn:
        src = _fetch_source_in_conn(conn, source_id, today_local=today_local, settings=settings)
        if src.provider != "jobicy":
            raise BadRequestError("Batch status verification endpoint is supported for Jobicy only.")
        active_rows = conn.execute(
            """
            SELECT id, job_id, external_job_id FROM job_source_links
            WHERE source_provider = 'jobicy' AND is_active_on_source = 1;
            """
        ).fetchall()

    ext_ids = [str(r["external_job_id"]) for r in active_rows]
    if not ext_ids:
        return {"checked": 0, "marked_closed": 0}

    connector = JobicyConnector()
    try:
        status_map = connector.check_listing_statuses(
            ext_ids, transport=transport, sleep_fn=sleep_fn
        )
    except ATSFetchError as exc:
        raise _map_feed_error(exc) from exc

    now = utc_now_iso()
    marked_closed = 0
    with db.transaction() as conn:
        for row in active_rows:
            st = status_map.get(str(row["external_job_id"]))
            if st in {"closed", "expired", "inactive", "removed"}:
                marked_closed += 1
                conn.execute(
                    "UPDATE job_source_links SET is_active_on_source = 0, last_synced_at = ? WHERE id = ?;",
                    (now, row["id"]),
                )
                conn.execute(
                    "UPDATE jobs SET is_active = 0, updated_at = ? WHERE id = ?;",
                    (now, row["job_id"]),
                )
    return {"checked": len(ext_ids), "marked_closed": marked_closed}


def list_feed_sync_runs(
    db: DatabaseManager, source_id: int, *, limit: int = 25
) -> list[FeedSyncRunResponse]:
    ensure_feed_sources_seeded(db)
    bounded = max(1, min(100, limit))
    with db.connection() as conn:
        exists = conn.execute("SELECT id FROM job_feed_sources WHERE id = ?;", (source_id,)).fetchone()
        if exists is None:
            raise NotFoundError(f"Feed source {source_id} was not found.")
        rows = conn.execute(
            "SELECT * FROM feed_sync_runs WHERE source_id = ? ORDER BY id DESC LIMIT ?;",
            (source_id, bounded),
        ).fetchall()
        return [_row_to_run(r) for r in rows]
