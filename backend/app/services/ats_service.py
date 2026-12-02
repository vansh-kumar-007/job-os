"""ATS board registry, preview classification, idempotent upsert, and sync run history."""

from __future__ import annotations

import json
import sqlite3
import time
from typing import Any

import httpx

from app.core.exceptions import BadRequestError, ConflictError, JobOSError, NotFoundError
from app.core.helpers import decode_json_list, normalize_canonical_name, utc_now_iso
from app.db import DatabaseManager
from app.schemas.ats import (
    ATSIdentifierExtractRequest,
    ATSIdentifierExtractResponse,
    ATSPreviewPostingItem,
    ATSPreviewPostingStatusChoice,
    ATSPreviewResponse,
    ATSSourceCreate,
    ATSSourceResponse,
    ATSSourceSummaryRef,
    ATSSourceUpdate,
    ATSSyncExecutionResponse,
    ATSSyncItemResult,
    ATSSyncRequest,
    ATSSyncRunResponse,
    ATSTestConnectionRequest,
    ATSTestConnectionResponse,
)
from app.schemas.jobs import JobCreatePayload
from app.services.ats import (
    ATSFetchError,
    ATSProvider,
    ATSRegion,
    NormalizedATSPosting,
    SleepFn,
    extract_board_identifier,
    get_connector,
)
from app.services.companies_service import (
    export_job_jd_snapshot,
    find_company_matches_in_conn,
    get_or_create_company_for_job,
)
from app.services.jobs_service import create_job, find_duplicate_candidates
from app.services.requirements_service import extract_and_store_requirements_in_conn
from app.services.vault import WorkspaceVaultManager

_SALARY_FIELD_GROUP = frozenset(
    {"salary_disclosed", "salary_min", "salary_max", "salary_currency", "salary_period"}
)


def _decode_json_dict(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def _row_to_sync_run(row: sqlite3.Row) -> ATSSyncRunResponse:
    return ATSSyncRunResponse(
        id=row["id"],
        source_id=row["source_id"],
        provider=row["provider"],
        mode=row["mode"],
        status=row["status"],
        started_at=row["started_at"],
        finished_at=row["finished_at"],
        total_retrieved=row["total_retrieved"],
        new_count=row["new_count"],
        updated_count=row["updated_count"],
        unchanged_count=row["unchanged_count"],
        duplicate_count=row["duplicate_count"],
        failed_count=row["failed_count"],
        delisted_count=row["delisted_count"],
        error_summary=row["error_summary"],
        details=_decode_json_dict(row["details_json"]),
    )


def _fetch_source_in_conn(conn: sqlite3.Connection, source_id: int) -> ATSSourceResponse:
    row = conn.execute(
        """
        SELECT
            s.*,
            c.name AS company_name,
            c.slug AS company_slug,
            c.workspace_rel_path AS workspace_rel_path,
            SUM(CASE WHEN l.id IS NOT NULL AND l.is_present_on_board = 1 THEN 1 ELSE 0 END) AS linked_active_count,
            SUM(CASE WHEN l.id IS NOT NULL AND l.is_present_on_board = 0 THEN 1 ELSE 0 END) AS delisted_count
        FROM ats_board_sources s
        JOIN companies c ON c.id = s.company_id
        LEFT JOIN ats_posting_links l ON l.source_id = s.id
        WHERE s.id = ?
        GROUP BY s.id;
        """,
        (source_id,),
    ).fetchone()
    if row is None:
        raise NotFoundError(f"ATS board source {source_id} was not found.")

    latest_run_row = conn.execute(
        """
        SELECT * FROM ats_sync_runs
        WHERE source_id = ?
        ORDER BY id DESC
        LIMIT 1;
        """,
        (source_id,),
    ).fetchone()

    return ATSSourceResponse(
        id=row["id"],
        company_id=row["company_id"],
        company_name=row["company_name"],
        company_slug=row["company_slug"],
        workspace_rel_path=row["workspace_rel_path"],
        provider=row["provider"],
        board_identifier=row["board_identifier"],
        ats_region=row["ats_region"],
        board_url=row["board_url"],
        enabled=bool(row["enabled"]),
        validation_status=row["validation_status"],
        last_error=row["last_error"],
        last_validated_at=row["last_validated_at"],
        last_sync_attempt_at=row["last_sync_attempt_at"],
        last_successful_sync_at=row["last_successful_sync_at"],
        last_posting_count=row["last_posting_count"],
        notes=row["notes"],
        linked_active_postings_count=int(row["linked_active_count"] or 0),
        delisted_postings_count=int(row["delisted_count"] or 0),
        latest_run=_row_to_sync_run(latest_run_row) if latest_run_row else None,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _map_fetch_error(exc: ATSFetchError) -> JobOSError:
    if exc.status_kind == "invalid_board":
        return NotFoundError(exc.message, details={"provider": exc.provider, "status_kind": exc.status_kind})
    if exc.status_kind == "disallowed_url":
        return BadRequestError(exc.message, details={"provider": exc.provider, "status_kind": exc.status_kind})
    status_code = 429 if exc.status_kind == "rate_limited" else 502
    return JobOSError(
        exc.message,
        code=f"ATS_{exc.status_kind.upper()}",
        status_code=status_code,
        details={"provider": exc.provider, "http_status": exc.status_code, "status_kind": exc.status_kind},
    )


def extract_identifier_preview(
    db: DatabaseManager, payload: ATSIdentifierExtractRequest
) -> ATSIdentifierExtractResponse:
    """Parse an ATS board URL or token and check existing companies and registered boards."""
    extracted = extract_board_identifier(
        payload.input_value,
        provider_hint=payload.provider_hint,
        region_hint=payload.ats_region,
    )
    with db.connection() as conn:
        company_match = find_company_matches_in_conn(conn, extracted.inferred_company_name)
        existing_row = conn.execute(
            """
            SELECT s.id, s.company_id, c.name AS company_name, s.provider, s.board_identifier, s.ats_region, s.enabled
            FROM ats_board_sources s
            JOIN companies c ON c.id = s.company_id
            WHERE s.provider = ? AND s.normalized_identifier = ? AND s.ats_region = ?;
            """,
            (extracted.provider, extracted.board_identifier.lower(), extracted.ats_region),
        ).fetchone()

    existing_ref = (
        ATSSourceSummaryRef(
            id=existing_row["id"],
            company_id=existing_row["company_id"],
            company_name=existing_row["company_name"],
            provider=existing_row["provider"],
            board_identifier=existing_row["board_identifier"],
            ats_region=existing_row["ats_region"],
            enabled=bool(existing_row["enabled"]),
        )
        if existing_row is not None
        else None
    )

    return ATSIdentifierExtractResponse(
        provider=extracted.provider,
        board_identifier=extracted.board_identifier,
        ats_region=extracted.ats_region,
        board_url=extracted.board_url,
        inferred_company_name=extracted.inferred_company_name,
        company_match=company_match,
        existing_source=existing_ref,
    )


def test_ats_connection(
    db: DatabaseManager,
    payload: ATSTestConnectionRequest,
    *,
    transport: httpx.BaseTransport | None = None,
    sleep_fn: SleepFn | None = None,
) -> ATSTestConnectionResponse:
    """Verify live reachability of an ATS public job board API without importing jobs."""
    company_name = "ATS Board Preview"
    source_id = payload.source_id
    if source_id is not None:
        with db.connection() as conn:
            src = _fetch_source_in_conn(conn, source_id)
        provider: ATSProvider = src.provider
        board_identifier = src.board_identifier
        ats_region: ATSRegion = src.ats_region
        company_name = src.company_name
    else:
        assert payload.board_url_or_token is not None
        extracted = extract_board_identifier(
            payload.board_url_or_token,
            provider_hint=payload.provider,
            region_hint=payload.ats_region,
        )
        provider = extracted.provider
        board_identifier = extracted.board_identifier
        ats_region = extracted.ats_region
        company_name = extracted.inferred_company_name

    connector = get_connector(provider)
    endpoint_url = connector.build_endpoint_url(board_identifier, ats_region=ats_region)
    t0 = time.perf_counter()
    now_start = utc_now_iso()

    try:
        fetch_res = connector.fetch_board_postings(
            board_identifier,
            company_name=company_name,
            ats_region=ats_region,
            transport=transport,
            sleep_fn=sleep_fn,
        )
    except ATSFetchError as exc:
        latency_ms = int((time.perf_counter() - t0) * 1000)
        val_status = "invalid" if exc.status_kind == "invalid_board" else "error"
        if source_id is not None:
            now_end = utc_now_iso()
            with db.transaction() as conn:
                conn.execute(
                    """
                    UPDATE ats_board_sources
                    SET validation_status = ?, last_error = ?, last_validated_at = ?, updated_at = ?
                    WHERE id = ?;
                    """,
                    (val_status, exc.message, now_end, now_end, source_id),
                )
                conn.execute(
                    """
                    INSERT INTO ats_sync_runs (
                        source_id, provider, mode, status, started_at, finished_at, error_summary, details_json
                    ) VALUES (?, ?, 'test', 'failed', ?, ?, ?, ?);
                    """,
                    (
                        source_id,
                        provider,
                        now_start,
                        now_end,
                        exc.message,
                        json.dumps({"status_kind": exc.status_kind, "http_status": exc.status_code}),
                    ),
                )
        return ATSTestConnectionResponse(
            ok=False,
            provider=provider,
            board_identifier=board_identifier,
            ats_region=ats_region,
            endpoint_url=endpoint_url,
            status_kind=exc.status_kind,
            message=exc.message,
            latency_ms=latency_ms,
        )

    latency_ms = int((time.perf_counter() - t0) * 1000)
    now_end = utc_now_iso()
    count = len(fetch_res.postings)
    if source_id is not None:
        with db.transaction() as conn:
            conn.execute(
                """
                UPDATE ats_board_sources
                SET validation_status = 'valid',
                    last_error = NULL,
                    last_validated_at = ?,
                    last_posting_count = ?,
                    updated_at = ?
                WHERE id = ?;
                """,
                (now_end, count, now_end, source_id),
            )
            conn.execute(
                """
                INSERT INTO ats_sync_runs (
                    source_id, provider, mode, status, started_at, finished_at,
                    total_retrieved, details_json
                ) VALUES (?, ?, 'test', 'completed', ?, ?, ?, ?);
                """,
                (
                    source_id,
                    provider,
                    now_start,
                    now_end,
                    count,
                    json.dumps(
                        {
                            "endpoint_url": fetch_res.endpoint_url,
                            "excluded_unlisted_count": fetch_res.excluded_unlisted_count,
                        }
                    ),
                ),
            )

    msg = f"Connected to {provider.title()} board '{board_identifier}' ({count} public job{'s' if count != 1 else ''} retrieved)."
    if count == 0:
        msg = f"Connected to {provider.title()} board '{board_identifier}' successfully, but it currently lists 0 open roles."

    return ATSTestConnectionResponse(
        ok=True,
        provider=provider,
        board_identifier=board_identifier,
        ats_region=ats_region,
        endpoint_url=fetch_res.endpoint_url,
        status_kind="valid",
        message=msg,
        total_postings=count,
        excluded_unlisted_count=fetch_res.excluded_unlisted_count,
        sample_titles=[p.title for p in fetch_res.postings[:5]],
        latency_ms=latency_ms,
    )


def list_ats_sources(
    db: DatabaseManager,
    *,
    company_id: int | None = None,
    provider: ATSProvider | None = None,
    enabled: bool | None = None,
) -> list[ATSSourceResponse]:
    """List registered ATS board sources joined with company workspaces."""
    clauses: list[str] = []
    params: list[Any] = []
    if company_id is not None:
        clauses.append("s.company_id = ?")
        params.append(company_id)
    if provider is not None:
        clauses.append("s.provider = ?")
        params.append(provider)
    if enabled is not None:
        clauses.append("s.enabled = ?")
        params.append(int(enabled))

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with db.connection() as conn:
        ids = conn.execute(
            f"SELECT s.id FROM ats_board_sources s {where_sql} ORDER BY s.id DESC;",
            params,
        ).fetchall()
        return [_fetch_source_in_conn(conn, int(row["id"])) for row in ids]


def create_ats_source(
    db: DatabaseManager,
    vault: WorkspaceVaultManager | None,
    payload: ATSSourceCreate,
    *,
    transport: httpx.BaseTransport | None = None,
    sleep_fn: SleepFn | None = None,
) -> ATSSourceResponse:
    """Register an official ATS board and link/provision its company workspace."""
    extracted = extract_board_identifier(
        payload.board_url_or_token,
        provider_hint=payload.provider,
        region_hint=payload.ats_region,
    )
    norm_ident = extracted.board_identifier.lower()

    with db.connection() as conn:
        dup = conn.execute(
            """
            SELECT s.id, c.name AS company_name
            FROM ats_board_sources s
            JOIN companies c ON c.id = s.company_id
            WHERE s.provider = ? AND s.normalized_identifier = ? AND s.ats_region = ?;
            """,
            (extracted.provider, norm_ident, extracted.ats_region),
        ).fetchone()
        if dup is not None:
            raise ConflictError(
                f"{extracted.provider.title()} board '{extracted.board_identifier}' ({extracted.ats_region}) is already registered under '{dup['company_name']}'.",
                details={"existing_source_id": dup["id"]},
            )

    target_company_name = payload.company_name or extracted.inferred_company_name
    linked_company = get_or_create_company_for_job(
        db,
        vault,
        company_name=target_company_name,
        explicit_company_id=payload.company_id,
        auto_create=True,
    )
    if linked_company is None:
        raise BadRequestError("A target company or company_name is required.")

    now = utc_now_iso()
    with db.transaction() as conn:
        cursor = conn.execute(
            """
            INSERT INTO ats_board_sources (
                company_id, provider, board_identifier, normalized_identifier,
                ats_region, board_url, enabled, validation_status, notes,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'unvalidated', ?, ?, ?);
            """,
            (
                linked_company.id,
                extracted.provider,
                extracted.board_identifier,
                norm_ident,
                extracted.ats_region,
                extracted.board_url,
                int(payload.enabled),
                payload.notes,
                now,
                now,
            ),
        )
        source_id = int(cursor.lastrowid)

    if payload.validate_connection:
        test_ats_connection(
            db,
            ATSTestConnectionRequest(source_id=source_id),
            transport=transport,
            sleep_fn=sleep_fn,
        )

    with db.connection() as conn:
        return _fetch_source_in_conn(conn, source_id)


def update_ats_source(
    db: DatabaseManager, source_id: int, payload: ATSSourceUpdate
) -> ATSSourceResponse:
    """Update enabled flag, Lever EU/global region, or notes on a registered board."""
    updates = payload.model_dump(exclude_unset=True)
    now = utc_now_iso()
    with db.transaction() as conn:
        existing = conn.execute(
            "SELECT * FROM ats_board_sources WHERE id = ?;", (source_id,)
        ).fetchone()
        if existing is None:
            raise NotFoundError(f"ATS board source {source_id} was not found.")

        new_region: str = existing["ats_region"]
        if "ats_region" in updates and updates["ats_region"] is not None:
            if existing["provider"] != "lever" and updates["ats_region"] == "eu":
                raise BadRequestError("EU region selector applies only to Lever boards.")
            new_region = updates["ats_region"]
            dup = conn.execute(
                """
                SELECT id FROM ats_board_sources
                WHERE provider = ? AND normalized_identifier = ? AND ats_region = ? AND id != ?;
                """,
                (existing["provider"], existing["normalized_identifier"], new_region, source_id),
            ).fetchone()
            if dup is not None:
                raise ConflictError("Another source already exists for this provider/region pair.")

        conn.execute(
            """
            UPDATE ats_board_sources
            SET enabled = ?, ats_region = ?, notes = ?, updated_at = ?
            WHERE id = ?;
            """,
            (
                int(updates["enabled"]) if "enabled" in updates else existing["enabled"],
                new_region,
                updates["notes"] if "notes" in updates else existing["notes"],
                now,
                source_id,
            ),
        )
        return _fetch_source_in_conn(conn, source_id)


def delete_ats_source(db: DatabaseManager, source_id: int) -> None:
    """Remove an ATS board registration while keeping all imported jobs & workspace files."""
    with db.transaction() as conn:
        cursor = conn.execute("DELETE FROM ats_board_sources WHERE id = ?;", (source_id,))
        if cursor.rowcount == 0:
            raise NotFoundError(f"ATS board source {source_id} was not found.")


def list_ats_sync_runs(
    db: DatabaseManager, source_id: int, *, limit: int = 25
) -> list[ATSSyncRunResponse]:
    """List recent test/preview/import audit runs for an ATS board source."""
    bounded_limit = max(1, min(100, limit))
    with db.connection() as conn:
        _fetch_source_in_conn(conn, source_id)
        rows = conn.execute(
            """
            SELECT * FROM ats_sync_runs
            WHERE source_id = ?
            ORDER BY id DESC
            LIMIT ?;
            """,
            (source_id, bounded_limit),
        ).fetchall()
        return [_row_to_sync_run(row) for row in rows]


def _changed_fields_against_existing(
    existing_job: sqlite3.Row,
    existing_link: sqlite3.Row,
    posting: NormalizedATSPosting,
) -> tuple[list[str], list[str]]:
    edited_fields = set(decode_json_list(existing_link["user_edited_fields_json"]))
    candidates: list[str] = []
    if posting.title != existing_job["title"]:
        candidates.append("title")
    if posting.canonical_url != existing_job["canonical_url"]:
        candidates.append("canonical_url")
    if posting.location != existing_job["location"]:
        candidates.append("location")
    if posting.work_mode != existing_job["work_mode"]:
        candidates.append("work_mode")
    if posting.employment_type != existing_job["employment_type"]:
        candidates.append("employment_type")
    if (
        posting.salary_disclosed != bool(existing_job["salary_disclosed"])
        or posting.salary_min != existing_job["salary_min"]
        or posting.salary_max != existing_job["salary_max"]
        or posting.salary_currency != existing_job["salary_currency"]
        or posting.salary_period != existing_job["salary_period"]
    ):
        candidates.append("salary")
    if posting.jd_raw_text != existing_job["jd_raw_text"]:
        candidates.append("jd_raw_text")
    if posting.extracted_skills != decode_json_list(existing_job["extracted_skills_json"]):
        candidates.append("extracted_skills")
    if not bool(existing_link["is_present_on_board"]):
        candidates.append("relisted")
    if not candidates and posting.content_checksum != existing_link["content_checksum"]:
        candidates.append("metadata")

    preserved: list[str] = []
    for field_name in candidates:
        if field_name == "salary":
            if edited_fields & _SALARY_FIELD_GROUP:
                preserved.append("salary")
        elif field_name in edited_fields:
            preserved.append(field_name)
    return candidates, preserved


def _classify_postings(
    conn: sqlite3.Connection,
    source_id: int,
    postings: list[NormalizedATSPosting],
) -> tuple[list[ATSPreviewPostingItem], dict[str, int]]:
    links = {
        str(r["external_posting_id"]): r
        for r in conn.execute(
            "SELECT * FROM ats_posting_links WHERE source_id = ?;", (source_id,)
        ).fetchall()
    }
    fetched_ids = {p.external_posting_id for p in postings}
    would_delist_count = sum(
        1
        for ext_id, link in links.items()
        if bool(link["is_present_on_board"]) and ext_id not in fetched_ids
    )

    counts = {
        "new": 0,
        "updated": 0,
        "unchanged": 0,
        "potential_duplicate": 0,
        "would_delist": would_delist_count,
    }
    preview_items: list[ATSPreviewPostingItem] = []

    for posting in postings:
        existing_link = links.get(posting.external_posting_id)
        status_val: ATSPreviewPostingStatusChoice
        existing_job_id: int | None = None
        changed_fields: list[str] = []
        preserved_fields: list[str] = []
        duplicates = []

        if existing_link is not None:
            existing_job_id = int(existing_link["job_id"])
            existing_job = conn.execute(
                "SELECT * FROM jobs WHERE id = ?;", (existing_job_id,)
            ).fetchone()
            if existing_job is not None:
                is_changed = (
                    posting.content_checksum != existing_link["content_checksum"]
                    or not bool(existing_link["is_present_on_board"])
                )
                if is_changed:
                    status_val = "updated"
                    changed_fields, preserved_fields = _changed_fields_against_existing(
                        existing_job, existing_link, posting
                    )
                    counts["updated"] += 1
                else:
                    status_val = "unchanged"
                    counts["unchanged"] += 1
            else:
                duplicates = find_duplicate_candidates(
                    conn,
                    canonical_url=posting.canonical_url,
                    company_name=posting.company_name,
                    title=posting.title,
                    location=posting.location,
                    work_mode=posting.work_mode,
                    employment_type=posting.employment_type,
                    jd_raw_text=posting.jd_raw_text,
                    extracted_skills=posting.extracted_skills,
                    requisition_id=posting.internal_job_id,
                )
                if duplicates:
                    status_val = "potential_duplicate"
                    counts["potential_duplicate"] += 1
                else:
                    status_val = "new"
                    counts["new"] += 1
        else:
            duplicates = find_duplicate_candidates(
                conn,
                canonical_url=posting.canonical_url,
                company_name=posting.company_name,
                title=posting.title,
                location=posting.location,
                work_mode=posting.work_mode,
                employment_type=posting.employment_type,
                jd_raw_text=posting.jd_raw_text,
                extracted_skills=posting.extracted_skills,
                requisition_id=posting.internal_job_id,
            )
            if duplicates:
                status_val = "potential_duplicate"
                counts["potential_duplicate"] += 1
            else:
                status_val = "new"
                counts["new"] += 1

        preview_items.append(
            ATSPreviewPostingItem(
                external_posting_id=posting.external_posting_id,
                internal_job_id=posting.internal_job_id,
                title=posting.title,
                company_name=posting.company_name,
                canonical_url=posting.canonical_url,
                apply_url=posting.apply_url,
                location=posting.location,
                secondary_locations=posting.secondary_locations,
                departments=posting.departments,
                offices=posting.offices,
                work_mode=posting.work_mode,
                employment_type=posting.employment_type,
                salary_disclosed=posting.salary_disclosed,
                salary_min=posting.salary_min,
                salary_max=posting.salary_max,
                salary_currency=posting.salary_currency,
                salary_period=posting.salary_period,
                extracted_skills=posting.extracted_skills,
                posted_at=posting.posted_at,
                provider_updated_at=posting.provider_updated_at,
                status=status_val,
                existing_job_id=existing_job_id,
                changed_fields=changed_fields,
                preserved_user_fields=preserved_fields,
                duplicate_candidates=duplicates,
            )
        )

    return preview_items, counts


def _fetch_board_for_source(
    db: DatabaseManager,
    source_id: int,
    *,
    mode: str,
    transport: httpx.BaseTransport | None = None,
    sleep_fn: SleepFn | None = None,
):
    with db.connection() as conn:
        src = _fetch_source_in_conn(conn, source_id)
    if not src.enabled:
        raise ConflictError(
            f"{src.provider.title()} board '{src.board_identifier}' is disabled. Enable it before syncing."
        )

    started_at = utc_now_iso()
    with db.transaction() as conn:
        conn.execute(
            "UPDATE ats_board_sources SET last_sync_attempt_at = ?, updated_at = ? WHERE id = ?;",
            (started_at, started_at, source_id),
        )
        run_cur = conn.execute(
            """
            INSERT INTO ats_sync_runs (
                source_id, provider, mode, status, started_at, details_json
            ) VALUES (?, ?, ?, 'running', ?, '{}');
            """,
            (source_id, src.provider, mode, started_at),
        )
        run_id = int(run_cur.lastrowid)

    connector = get_connector(src.provider)
    try:
        fetch_res = connector.fetch_board_postings(
            src.board_identifier,
            company_name=src.company_name,
            ats_region=src.ats_region,
            transport=transport,
            sleep_fn=sleep_fn,
        )
    except ATSFetchError as exc:
        finished_at = utc_now_iso()
        val_status = "invalid" if exc.status_kind == "invalid_board" else "error"
        with db.transaction() as conn:
            conn.execute(
                """
                UPDATE ats_board_sources
                SET validation_status = ?, last_error = ?, last_validated_at = ?, updated_at = ?
                WHERE id = ?;
                """,
                (val_status, exc.message, finished_at, finished_at, source_id),
            )
            conn.execute(
                """
                UPDATE ats_sync_runs
                SET status = 'failed', finished_at = ?, error_summary = ?, details_json = ?
                WHERE id = ?;
                """,
                (
                    finished_at,
                    exc.message,
                    json.dumps({"status_kind": exc.status_kind, "http_status": exc.status_code}),
                    run_id,
                ),
            )
        raise _map_fetch_error(exc) from exc

    return src, run_id, started_at, fetch_res


def preview_ats_source(
    db: DatabaseManager,
    source_id: int,
    *,
    transport: httpx.BaseTransport | None = None,
    sleep_fn: SleepFn | None = None,
) -> ATSPreviewResponse:
    """Fetch public ATS postings live and classify them against existing DB state without importing."""
    src, run_id, _, fetch_res = _fetch_board_for_source(
        db, source_id, mode="preview", transport=transport, sleep_fn=sleep_fn
    )
    finished_at = utc_now_iso()

    with db.transaction() as conn:
        preview_items, counts = _classify_postings(conn, source_id, fetch_res.postings)
        conn.execute(
            """
            UPDATE ats_board_sources
            SET validation_status = 'valid',
                last_error = NULL,
                last_validated_at = ?,
                last_posting_count = ?,
                updated_at = ?
            WHERE id = ?;
            """,
            (finished_at, len(fetch_res.postings), finished_at, source_id),
        )
        conn.execute(
            """
            UPDATE ats_sync_runs
            SET status = 'completed',
                finished_at = ?,
                total_retrieved = ?,
                new_count = ?,
                updated_count = ?,
                unchanged_count = ?,
                duplicate_count = ?,
                delisted_count = ?,
                details_json = ?
            WHERE id = ?;
            """,
            (
                finished_at,
                len(fetch_res.postings),
                counts["new"],
                counts["updated"],
                counts["unchanged"],
                counts["potential_duplicate"],
                counts["would_delist"],
                json.dumps(
                    {
                        "endpoint_url": fetch_res.endpoint_url,
                        "excluded_unlisted_count": fetch_res.excluded_unlisted_count,
                        "warnings": fetch_res.item_warnings,
                    }
                ),
                run_id,
            ),
        )
        updated_source = _fetch_source_in_conn(conn, source_id)

    return ATSPreviewResponse(
        source=updated_source,
        run_id=run_id,
        endpoint_url=fetch_res.endpoint_url,
        fetched_at=finished_at,
        total_retrieved=len(fetch_res.postings),
        excluded_unlisted_count=fetch_res.excluded_unlisted_count,
        new_count=counts["new"],
        updated_count=counts["updated"],
        unchanged_count=counts["unchanged"],
        potential_duplicate_count=counts["potential_duplicate"],
        would_delist_count=counts["would_delist"],
        warnings=fetch_res.item_warnings,
        postings=preview_items,
    )


def _create_new_ats_job(
    db: DatabaseManager,
    vault: WorkspaceVaultManager | None,
    *,
    source_id: int,
    company_id: int,
    run_id: int,
    posting: NormalizedATSPosting,
    allow_duplicate: bool,
) -> int:
    job_payload = JobCreatePayload(
        title=posting.title,
        company_name=posting.company_name,
        company_id=company_id,
        auto_create_company=False,
        canonical_url=posting.canonical_url,
        location=posting.location,
        work_mode=posting.work_mode,
        employment_type=posting.employment_type,
        yoe_min=posting.yoe_min,
        yoe_max=posting.yoe_max,
        salary_disclosed=posting.salary_disclosed,
        salary_min=posting.salary_min,
        salary_max=posting.salary_max,
        salary_currency=posting.salary_currency,
        salary_period=posting.salary_period,
        min_cgpa=posting.min_cgpa,
        eligible_grad_years=posting.eligible_grad_years,
        allowed_degrees=posting.allowed_degrees,
        extracted_skills=posting.extracted_skills,
        jd_raw_text=posting.jd_raw_text,
        jd_parsed=posting.jd_parsed,
        import_method="url_fetch",
        posted_at=posting.posted_at,
        deadline_at=None,
        allow_duplicate=allow_duplicate,
    )
    created = create_job(db, job_payload, vault=vault)
    now = utc_now_iso()
    try:
        with db.transaction() as conn:
            conn.execute(
                """
                UPDATE job_sources
                SET source_name = ?, source_url = ?, fetch_status = 'fetched',
                    raw_snapshot_text = ?, fetched_at = ?
                WHERE job_id = ?;
                """,
                (
                    f"ats_{posting.provider}",
                    posting.canonical_url or posting.apply_url,
                    posting.raw_snapshot_text,
                    now,
                    created.id,
                ),
            )
            conn.execute(
                """
                INSERT INTO ats_posting_links (
                    source_id, job_id, provider, external_posting_id, internal_job_id,
                    apply_url, departments_json, offices_json, content_checksum,
                    provider_updated_at, user_edited_fields_json, is_present_on_board,
                    last_sync_run_id, first_seen_at, last_seen_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '[]', 1, ?, ?, ?);
                """,
                (
                    source_id,
                    created.id,
                    posting.provider,
                    posting.external_posting_id,
                    posting.internal_job_id,
                    posting.apply_url,
                    json.dumps(posting.departments),
                    json.dumps(posting.offices),
                    posting.content_checksum,
                    posting.provider_updated_at,
                    run_id,
                    now,
                    now,
                ),
            )
            from app.services.dedup_service import queue_candidates_for_job_in_conn

            queue_candidates_for_job_in_conn(conn, created.id)
    except Exception:
        with db.transaction() as conn:
            conn.execute("DELETE FROM jobs WHERE id = ?;", (created.id,))
        raise
    return created.id


def _apply_existing_ats_update(
    db: DatabaseManager,
    vault: WorkspaceVaultManager | None,
    *,
    source_id: int,
    workspace_rel_path: str,
    run_id: int,
    existing_link: sqlite3.Row,
    posting: NormalizedATSPosting,
) -> tuple[str, int]:
    job_id = int(existing_link["job_id"])
    now = utc_now_iso()
    is_changed = (
        posting.content_checksum != existing_link["content_checksum"]
        or not bool(existing_link["is_present_on_board"])
    )
    if not is_changed:
        with db.transaction() as conn:
            conn.execute(
                """
                UPDATE ats_posting_links
                SET last_seen_at = ?, last_sync_run_id = ?, is_present_on_board = 1
                WHERE id = ?;
                """,
                (now, run_id, existing_link["id"]),
            )
        return "unchanged", job_id

    edited_fields = set(decode_json_list(existing_link["user_edited_fields_json"]))
    salary_locked = bool(edited_fields & _SALARY_FIELD_GROUP)

    updated_jd_snapshot_args: tuple[str, str | None, str | None, str, str, str] | None = None
    with db.transaction() as conn:
        existing_job = conn.execute("SELECT * FROM jobs WHERE id = ?;", (job_id,)).fetchone()
        if existing_job is None:
            raise NotFoundError(f"Linked job {job_id} was missing during ATS update.")

        new_title = existing_job["title"] if "title" in edited_fields else posting.title
        new_company = existing_job["company_name"]
        new_url = (
            existing_job["canonical_url"]
            if "canonical_url" in edited_fields
            else posting.canonical_url
        )
        new_location = (
            existing_job["location"] if "location" in edited_fields else posting.location
        )
        new_work_mode = (
            existing_job["work_mode"] if "work_mode" in edited_fields else posting.work_mode
        )
        new_emp_type = (
            existing_job["employment_type"]
            if "employment_type" in edited_fields
            else posting.employment_type
        )
        new_yoe_min = existing_job["yoe_min"] if "yoe_min" in edited_fields else posting.yoe_min
        new_yoe_max = existing_job["yoe_max"] if "yoe_max" in edited_fields else posting.yoe_max

        if salary_locked:
            new_sal_disc = existing_job["salary_disclosed"]
            new_sal_min = existing_job["salary_min"]
            new_sal_max = existing_job["salary_max"]
            new_sal_curr = existing_job["salary_currency"]
            new_sal_per = existing_job["salary_period"]
        else:
            new_sal_disc = int(posting.salary_disclosed)
            new_sal_min = posting.salary_min if posting.salary_disclosed else None
            new_sal_max = posting.salary_max if posting.salary_disclosed else None
            new_sal_curr = posting.salary_currency if posting.salary_disclosed else None
            new_sal_per = posting.salary_period

        new_min_cgpa = existing_job["min_cgpa"] if "min_cgpa" in edited_fields else posting.min_cgpa
        new_grad_json = (
            existing_job["eligible_grad_years_json"]
            if "eligible_grad_years" in edited_fields
            else json.dumps(posting.eligible_grad_years)
        )
        new_deg_json = (
            existing_job["allowed_degrees_json"]
            if "allowed_degrees" in edited_fields
            else json.dumps(posting.allowed_degrees)
        )
        new_skills_json = (
            existing_job["extracted_skills_json"]
            if "extracted_skills" in edited_fields
            else json.dumps(posting.extracted_skills)
        )
        new_posted_at = (
            existing_job["posted_at"] if "posted_at" in edited_fields else posting.posted_at
        )
        new_is_active = existing_job["is_active"] if "is_active" in edited_fields else 1

        norm_title = normalize_canonical_name(new_title)
        norm_comp = normalize_canonical_name(new_company)
        import hashlib

        fp = hashlib.sha256(f"{norm_comp}::{norm_title}::{new_url or ''}".encode("utf-8")).hexdigest()[:32]

        conn.execute(
            """
            UPDATE jobs
            SET dedup_fingerprint = ?,
                title = ?,
                normalized_title = ?,
                canonical_url = ?,
                location = ?,
                work_mode = ?,
                employment_type = ?,
                yoe_min = ?,
                yoe_max = ?,
                salary_disclosed = ?,
                salary_min = ?,
                salary_max = ?,
                salary_currency = ?,
                salary_period = ?,
                min_cgpa = ?,
                eligible_grad_years_json = ?,
                allowed_degrees_json = ?,
                extracted_skills_json = ?,
                jd_raw_text = ?,
                jd_parsed_json = ?,
                posted_at = ?,
                is_active = ?,
                updated_at = ?
            WHERE id = ?;
            """,
            (
                fp,
                new_title,
                norm_title,
                new_url,
                new_location,
                new_work_mode,
                new_emp_type,
                new_yoe_min,
                new_yoe_max,
                new_sal_disc,
                new_sal_min,
                new_sal_max,
                new_sal_curr,
                new_sal_per,
                new_min_cgpa,
                new_grad_json,
                new_deg_json,
                new_skills_json,
                posting.jd_raw_text,
                json.dumps(posting.jd_parsed),
                new_posted_at,
                new_is_active,
                now,
                job_id,
            ),
        )
        conn.execute(
            """
            UPDATE job_sources
            SET source_url = ?, raw_snapshot_text = ?, fetched_at = ?
            WHERE job_id = ? AND source_name = ?;
            """,
            (
                posting.canonical_url or posting.apply_url,
                posting.raw_snapshot_text,
                now,
                job_id,
                f"ats_{posting.provider}",
            ),
        )
        conn.execute(
            """
            UPDATE ats_posting_links
            SET internal_job_id = ?,
                apply_url = ?,
                departments_json = ?,
                offices_json = ?,
                content_checksum = ?,
                provider_updated_at = ?,
                is_present_on_board = 1,
                last_sync_run_id = ?,
                last_seen_at = ?
            WHERE id = ?;
            """,
            (
                posting.internal_job_id,
                posting.apply_url,
                json.dumps(posting.departments),
                json.dumps(posting.offices),
                posting.content_checksum,
                posting.provider_updated_at,
                run_id,
                now,
                existing_link["id"],
            ),
        )
        # Safely refresh unconfirmed extracted requirements while keeping user_confirmed = 1 edits intact
        extract_and_store_requirements_in_conn(conn, job_id, replace_unconfirmed=True)
        updated_jd_snapshot_args = (
            new_title,
            new_url,
            new_location,
            new_work_mode,
            new_emp_type,
            posting.jd_raw_text,
        )

    if vault is not None and updated_jd_snapshot_args is not None:
        try:
            exported = export_job_jd_snapshot(
                vault,
                workspace_rel_path=workspace_rel_path,
                job_id=job_id,
                title=updated_jd_snapshot_args[0],
                company_name=posting.company_name,
                canonical_url=updated_jd_snapshot_args[1],
                location=updated_jd_snapshot_args[2],
                work_mode=updated_jd_snapshot_args[3],
                employment_type=updated_jd_snapshot_args[4],
                jd_raw_text=updated_jd_snapshot_args[5],
            )
            if exported:
                with db.transaction() as conn:
                    conn.execute(
                        "UPDATE jobs SET workspace_jd_path = ?, updated_at = ? WHERE id = ?;",
                        (exported, utc_now_iso(), job_id),
                    )
        except (OSError, JobOSError):
            pass

    return "updated", job_id


def sync_ats_source(
    db: DatabaseManager,
    vault: WorkspaceVaultManager | None,
    source_id: int,
    payload: ATSSyncRequest,
    *,
    transport: httpx.BaseTransport | None = None,
    sleep_fn: SleepFn | None = None,
) -> ATSSyncExecutionResponse:
    """Import/re-sync selected or all live ATS postings idempotently without losing user edits."""
    src, run_id, _, fetch_res = _fetch_board_for_source(
        db, source_id, mode="import", transport=transport, sleep_fn=sleep_fn
    )
    selected_set = {x.strip() for x in payload.selected_external_ids if x.strip()}
    allow_dup_set = {x.strip() for x in payload.allow_duplicate_external_ids if x.strip()}

    with db.connection() as conn:
        existing_links = {
            str(r["external_posting_id"]): r
            for r in conn.execute(
                "SELECT * FROM ats_posting_links WHERE source_id = ?;", (source_id,)
            ).fetchall()
        }

    new_count = 0
    updated_count = 0
    unchanged_count = 0
    duplicate_count = 0
    failed_count = len(fetch_res.item_warnings)
    delisted_count = 0
    results: list[ATSSyncItemResult] = []
    warnings = list(fetch_res.item_warnings)

    fetched_ids = {p.external_posting_id for p in fetch_res.postings}

    for posting in fetch_res.postings:
        if not payload.import_all and posting.external_posting_id not in selected_set:
            continue

        link = existing_links.get(posting.external_posting_id)
        try:
            if link is not None:
                outcome, job_id = _apply_existing_ats_update(
                    db,
                    vault,
                    source_id=source_id,
                    workspace_rel_path=src.workspace_rel_path,
                    run_id=run_id,
                    existing_link=link,
                    posting=posting,
                )
                if outcome == "updated":
                    updated_count += 1
                else:
                    unchanged_count += 1
                results.append(
                    ATSSyncItemResult(
                        external_posting_id=posting.external_posting_id,
                        title=posting.title,
                        outcome=outcome,  # type: ignore[arg-type]
                        job_id=job_id,
                    )
                )
            else:
                allow_dup = payload.allow_all_duplicates or (
                    posting.external_posting_id in allow_dup_set
                )
                job_id = _create_new_ats_job(
                    db,
                    vault,
                    source_id=source_id,
                    company_id=src.company_id,
                    run_id=run_id,
                    posting=posting,
                    allow_duplicate=allow_dup,
                )
                new_count += 1
                results.append(
                    ATSSyncItemResult(
                        external_posting_id=posting.external_posting_id,
                        title=posting.title,
                        outcome="imported",
                        job_id=job_id,
                    )
                )
        except ConflictError as exc:
            duplicate_count += 1
            results.append(
                ATSSyncItemResult(
                    external_posting_id=posting.external_posting_id,
                    title=posting.title,
                    outcome="duplicate_skipped",
                    reason=exc.message,
                )
            )
        except Exception as exc:  # noqa: BLE001 - isolate single-item persistence failures
            failed_count += 1
            warnings.append(f"{posting.title} ({posting.external_posting_id}): {exc}")
            results.append(
                ATSSyncItemResult(
                    external_posting_id=posting.external_posting_id,
                    title=posting.title,
                    outcome="failed",
                    reason=str(exc),
                )
            )

    finished_at = utc_now_iso()
    with db.transaction() as conn:
        if payload.mark_missing_delisted:
            for ext_id, link in existing_links.items():
                if bool(link["is_present_on_board"]) and ext_id not in fetched_ids:
                    delisted_count += 1
                    conn.execute(
                        """
                        UPDATE ats_posting_links
                        SET is_present_on_board = 0, last_sync_run_id = ?
                        WHERE id = ?;
                        """,
                        (run_id, link["id"]),
                    )
                    edited = set(decode_json_list(link["user_edited_fields_json"]))
                    if "is_active" not in edited:
                        conn.execute(
                            "UPDATE jobs SET is_active = 0, updated_at = ? WHERE id = ?;",
                            (finished_at, link["job_id"]),
                        )

        run_status = "partial_success" if failed_count > 0 else "completed"
        conn.execute(
            """
            UPDATE ats_board_sources
            SET validation_status = 'valid',
                last_error = NULL,
                last_validated_at = ?,
                last_successful_sync_at = ?,
                last_posting_count = ?,
                updated_at = ?
            WHERE id = ?;
            """,
            (finished_at, finished_at, len(fetch_res.postings), finished_at, source_id),
        )
        conn.execute(
            """
            UPDATE ats_sync_runs
            SET status = ?,
                finished_at = ?,
                total_retrieved = ?,
                new_count = ?,
                updated_count = ?,
                unchanged_count = ?,
                duplicate_count = ?,
                failed_count = ?,
                delisted_count = ?,
                error_summary = ?,
                details_json = ?
            WHERE id = ?;
            """,
            (
                run_status,
                finished_at,
                len(fetch_res.postings),
                new_count,
                updated_count,
                unchanged_count,
                duplicate_count,
                failed_count,
                delisted_count,
                "; ".join(warnings[:5]) if warnings else None,
                json.dumps(
                    {
                        "endpoint_url": fetch_res.endpoint_url,
                        "excluded_unlisted_count": fetch_res.excluded_unlisted_count,
                        "selected_count": len(fetch_res.postings) if payload.import_all else len(selected_set),
                    }
                ),
                run_id,
            ),
        )
        run_row = conn.execute("SELECT * FROM ats_sync_runs WHERE id = ?;", (run_id,)).fetchone()
        assert run_row is not None
        updated_source = _fetch_source_in_conn(conn, source_id)
        sync_run = _row_to_sync_run(run_row)

    return ATSSyncExecutionResponse(
        source=updated_source,
        run=sync_run,
        excluded_unlisted_count=fetch_res.excluded_unlisted_count,
        warnings=warnings,
        items=results,
    )
