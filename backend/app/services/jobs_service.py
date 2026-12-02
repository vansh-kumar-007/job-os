"""SQLite-backed CRUD and duplicate detection service for imported Jobs."""

from __future__ import annotations

import hashlib
import json
import sqlite3

from app.core.exceptions import ConflictError, NotFoundError
from app.core.helpers import (
    decode_json_list,
    normalize_canonical_name,
    parse_utc_iso_to_local_date,
    sort_and_paginate_items,
    today_in_timezone,
    utc_now_iso,
)
from app.db import DatabaseManager
from app.schemas.jobs import (
    DuplicateJobMatch,
    JobCreatePayload,
    JobDetailResponse,
    JobImportPreviewResponse,
    JobResponse,
    JobSourceLinkSummary,
    JobSourceResponse,
    JobTextParseRequest,
    JobUpdatePayload,
    JobUrlPreviewRequest,
)
from app.schemas.search import PaginatedResponse
from app.services.settings_service import load_preferences
from app.services.companies_service import (
    export_job_jd_snapshot,
    find_company_matches_in_conn,
    get_or_create_company_for_job,
)
from app.services.job_parser import (
    DnsResolver,
    canonicalize_url,
    extract_job_details,
    fetch_and_extract_job_url,
)
from app.services.requirements_service import extract_and_store_requirements_in_conn
from app.services.vault import WorkspaceVaultManager
import httpx


def _compute_dedup_fingerprint(company_name: str, title: str, canonical_url: str | None) -> str:
    norm_company = normalize_canonical_name(company_name)
    norm_title = normalize_canonical_name(title)
    base = f"{norm_company}|{norm_title}|{canonical_url or ''}"
    return hashlib.sha256(base.encode("utf-8")).hexdigest()[:32]


def _decode_int_list(raw: str | None) -> list[int]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        return [int(x) for x in parsed] if isinstance(parsed, list) else []
    except (json.JSONDecodeError, TypeError, ValueError):
        return []


def _decode_json_dict(raw: str | None) -> dict:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def _row_to_source(row: sqlite3.Row) -> JobSourceResponse:
    return JobSourceResponse(
        id=row["id"],
        job_id=row["job_id"],
        source_name=row["source_name"],
        source_url=row["source_url"],
        fetch_status=row["fetch_status"],
        fetched_at=row["fetched_at"],
    )


def _row_to_source_link(row: sqlite3.Row) -> JobSourceLinkSummary:
    return JobSourceLinkSummary(
        source_provider=row["source_provider"],
        external_job_id=row["external_job_id"],
        requisition_id=row["requisition_id"],
        source_job_url=row["source_job_url"],
        apply_url=row["apply_url"],
        attribution_text=row["attribution_text"],
        attribution_url=row["attribution_url"],
        source_publication_date=row["source_publication_date"],
        source_expiry_date=row["source_expiry_date"],
        is_active_on_source=bool(row["is_active_on_source"]),
        first_seen_at=row["first_seen_at"],
        last_seen_at=row["last_seen_at"],
    )


def _row_to_job(
    row: sqlite3.Row,
    *,
    source_providers: list[str] | None = None,
    primary_apply_url: str | None = None,
) -> JobResponse:
    company_id = row["company_id"] if "company_id" in row.keys() else None
    return JobResponse(
        id=row["id"],
        company_id=company_id,
        dedup_fingerprint=row["dedup_fingerprint"],
        title=row["title"],
        company_name=row["company_name"],
        canonical_url=row["canonical_url"],
        primary_apply_url=primary_apply_url or row["canonical_url"],
        source_providers=source_providers or [],
        location=row["location"],
        work_mode=row["work_mode"],
        employment_type=row["employment_type"],
        yoe_min=row["yoe_min"],
        yoe_max=row["yoe_max"],
        salary_disclosed=bool(row["salary_disclosed"]),
        salary_min=row["salary_min"],
        salary_max=row["salary_max"],
        salary_currency=row["salary_currency"],
        salary_period=row["salary_period"],
        min_cgpa=row["min_cgpa"],
        eligible_grad_years=_decode_int_list(row["eligible_grad_years_json"]),
        allowed_degrees=decode_json_list(row["allowed_degrees_json"]),
        extracted_skills=decode_json_list(row["extracted_skills_json"]),
        import_method=row["import_method"],
        posted_at=row["posted_at"],
        deadline_at=row["deadline_at"],
        workspace_jd_path=row["workspace_jd_path"],
        is_active=bool(row["is_active"]),
        latest_eligibility_status=(
            row["latest_eligibility_status"]
            if "latest_eligibility_status" in row.keys()
            else None
        ),
        latest_fit_score=(
            float(row["latest_fit_score"])
            if "latest_fit_score" in row.keys() and row["latest_fit_score"] is not None
            else None
        ),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def find_duplicate_candidates(
    conn: sqlite3.Connection,
    *,
    canonical_url: str | None = None,
    company_name: str | None = None,
    title: str | None = None,
    exclude_job_id: int | None = None,
) -> list[DuplicateJobMatch]:
    """Identify potential duplicate jobs by normalized URL or company+title."""
    matches: list[DuplicateJobMatch] = []
    seen_ids: set[int] = set()

    if canonical_url:
        rows = conn.execute(
            "SELECT id, title, company_name, canonical_url FROM jobs WHERE canonical_url = ?;",
            (canonical_url,),
        ).fetchall()
        for row in rows:
            if exclude_job_id is not None and row["id"] == exclude_job_id:
                continue
            seen_ids.add(row["id"])
            matches.append(
                DuplicateJobMatch(
                    id=row["id"],
                    title=row["title"],
                    company_name=row["company_name"],
                    canonical_url=row["canonical_url"],
                    match_reason="Same canonical job URL",
                )
            )

    if company_name and title:
        norm_c = normalize_canonical_name(company_name)
        norm_t = normalize_canonical_name(title)
        rows = conn.execute(
            """
            SELECT id, title, company_name, canonical_url
            FROM jobs
            WHERE normalized_company_name = ? AND normalized_title = ?;
            """,
            (norm_c, norm_t),
        ).fetchall()
        for row in rows:
            if row["id"] in seen_ids or (exclude_job_id is not None and row["id"] == exclude_job_id):
                continue
            seen_ids.add(row["id"])
            matches.append(
                DuplicateJobMatch(
                    id=row["id"],
                    title=row["title"],
                    company_name=row["company_name"],
                    canonical_url=row["canonical_url"],
                    match_reason="Same company and normalized role title",
                )
            )
    return matches


def preview_job_url(
    db: DatabaseManager,
    payload: JobUrlPreviewRequest,
    *,
    dns_resolver: DnsResolver | None = None,
    transport: httpx.BaseTransport | None = None,
) -> JobImportPreviewResponse:
    """Safely fetch URL (respecting SSRF & robots.txt) and return parsed preview."""
    fetch_status, draft, confidence, missing, warnings = fetch_and_extract_job_url(
        payload.url,
        dns_resolver=dns_resolver,
        transport=transport,
    )
    with db.connection() as conn:
        duplicates = find_duplicate_candidates(
            conn,
            canonical_url=draft.canonical_url,
            company_name=draft.company_name,
            title=draft.title,
        )
        company_match = (
            find_company_matches_in_conn(conn, draft.company_name)
            if draft.company_name
            else None
        )
    return JobImportPreviewResponse(
        fetch_status=fetch_status,
        import_method="url_fetch",
        extraction_confidence=confidence,  # type: ignore[arg-type]
        missing_fields=missing,
        warnings=warnings,
        draft=draft,
        duplicate_candidates=duplicates,
        company_match=company_match,
    )


def parse_job_text(
    db: DatabaseManager, payload: JobTextParseRequest
) -> JobImportPreviewResponse:
    """Deterministically parse pasted raw JD text into an editable review draft."""
    draft, confidence, missing, warnings = extract_job_details(
        payload.jd_raw_text,
        source_url=payload.source_url,
        title_hint=payload.title_hint,
        company_hint=payload.company_hint,
    )
    with db.connection() as conn:
        duplicates = find_duplicate_candidates(
            conn,
            canonical_url=draft.canonical_url,
            company_name=draft.company_name,
            title=draft.title,
        )
        company_match = (
            find_company_matches_in_conn(conn, draft.company_name)
            if draft.company_name
            else None
        )
    return JobImportPreviewResponse(
        fetch_status="manual_paste",
        import_method="manual_paste",
        extraction_confidence=confidence,  # type: ignore[arg-type]
        missing_fields=missing,
        warnings=warnings,
        draft=draft,
        duplicate_candidates=duplicates,
        company_match=company_match,
    )


def _load_source_meta_map(
    conn: sqlite3.Connection, job_ids: list[int] | None = None
) -> dict[int, tuple[list[str], str | None]]:
    """Return mapping job_id -> (distinct ordered source_providers, preferred apply_url)."""
    if job_ids is not None and not job_ids:
        return {}
    where_clause = ""
    params: tuple[Any, ...] = ()
    if job_ids is not None:
        placeholders = ",".join("?" for _ in job_ids)
        where_clause = f"WHERE job_id IN ({placeholders})"
        params = tuple(job_ids)

    links = conn.execute(
        f"""
        SELECT job_id, source_provider, apply_url, source_job_url
        FROM job_source_links
        {where_clause}
        ORDER BY id ASC;
        """,
        params,
    ).fetchall()
    sources = conn.execute(
        f"""
        SELECT job_id, source_name, source_url
        FROM job_sources
        {where_clause}
        ORDER BY id ASC;
        """,
        params,
    ).fetchall()

    providers_map: dict[int, list[str]] = {}
    apply_map: dict[int, str | None] = {}
    for row in links:
        jid = int(row["job_id"])
        provs = providers_map.setdefault(jid, [])
        prov = str(row["source_provider"])
        if prov not in provs:
            provs.append(prov)
        if not apply_map.get(jid):
            apply_map[jid] = row["apply_url"] or row["source_job_url"]

    for row in sources:
        jid = int(row["job_id"])
        provs = providers_map.setdefault(jid, [])
        sname = str(row["source_name"])
        if sname not in provs:
            provs.append(sname)
        if not apply_map.get(jid) and row["source_url"]:
            apply_map[jid] = row["source_url"]

    return {jid: (providers_map[jid], apply_map.get(jid)) for jid in providers_map}


def _fetch_job_detail_in_conn(conn: sqlite3.Connection, job_id: int) -> JobDetailResponse:
    row = conn.execute("SELECT * FROM jobs WHERE id = ?;", (job_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"Job {job_id} was not found.")
    sources = conn.execute(
        "SELECT * FROM job_sources WHERE job_id = ? ORDER BY id DESC;", (job_id,)
    ).fetchall()
    source_links_rows = conn.execute(
        "SELECT * FROM job_source_links WHERE job_id = ? ORDER BY id ASC;", (job_id,)
    ).fetchall()
    meta_map = _load_source_meta_map(conn, [job_id])
    providers, apply_url = meta_map.get(job_id, ([], None))
    base = _row_to_job(row, source_providers=providers, primary_apply_url=apply_url)
    return JobDetailResponse(
        **base.model_dump(),
        jd_raw_text=row["jd_raw_text"],
        jd_parsed=_decode_json_dict(row["jd_parsed_json"]),
        sources=[_row_to_source(s) for s in sources],
        source_links=[_row_to_source_link(sl) for sl in source_links_rows],
    )


def create_job(
    db: DatabaseManager,
    payload: JobCreatePayload,
    *,
    vault: WorkspaceVaultManager | None = None,
) -> JobDetailResponse:
    """Save a reviewed job, link or create company workspace, and export JD snapshot."""
    canonical = canonicalize_url(payload.canonical_url)
    norm_title = normalize_canonical_name(payload.title)
    norm_company = normalize_canonical_name(payload.company_name)
    fingerprint = _compute_dedup_fingerprint(payload.company_name, payload.title, canonical)
    now = utc_now_iso()

    # Check duplicates BEFORE touching company creation or disk workspaces
    with db.connection() as conn:
        if not payload.allow_duplicate:
            duplicates = find_duplicate_candidates(
                conn,
                canonical_url=canonical,
                company_name=payload.company_name,
                title=payload.title,
            )
            if duplicates:
                first = duplicates[0]
                raise ConflictError(
                    f"Potential duplicate job already saved (#{first.id}: {first.title} at {first.company_name}). Confirm allow_duplicate to save separately.",
                    details={
                        "duplicate_job_id": first.id,
                        "matches": [d.model_dump() for d in duplicates],
                    },
                )

    linked_company = get_or_create_company_for_job(
        db,
        vault,
        company_name=payload.company_name,
        explicit_company_id=payload.company_id,
        auto_create=payload.auto_create_company,
    )

    with db.transaction() as conn:
        cursor = conn.execute(
            """
            INSERT INTO jobs (
                company_id, dedup_fingerprint, title, normalized_title,
                company_name, normalized_company_name, canonical_url,
                location, work_mode, employment_type,
                yoe_min, yoe_max, salary_disclosed,
                salary_min, salary_max, salary_currency, salary_period,
                min_cgpa, eligible_grad_years_json, allowed_degrees_json,
                extracted_skills_json, jd_raw_text, jd_parsed_json,
                import_method, posted_at, deadline_at,
                is_active, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?);
            """,
            (
                linked_company.id if linked_company else None,
                fingerprint,
                payload.title,
                norm_title,
                linked_company.name if linked_company else payload.company_name,
                normalize_canonical_name(
                    linked_company.name if linked_company else payload.company_name
                ),
                canonical,
                payload.location,
                payload.work_mode,
                payload.employment_type,
                payload.yoe_min,
                payload.yoe_max,
                int(payload.salary_disclosed),
                payload.salary_min,
                payload.salary_max,
                payload.salary_currency,
                payload.salary_period,
                payload.min_cgpa,
                json.dumps(payload.eligible_grad_years),
                json.dumps(payload.allowed_degrees),
                json.dumps(payload.extracted_skills),
                payload.jd_raw_text,
                json.dumps(payload.jd_parsed),
                payload.import_method,
                payload.posted_at,
                payload.deadline_at,
                now,
                now,
            ),
        )
        job_id = int(cursor.lastrowid)
        conn.execute(
            """
            INSERT INTO job_sources (
                job_id, source_name, source_url, fetch_status, raw_snapshot_text, fetched_at
            ) VALUES (?, ?, ?, ?, ?, ?);
            """,
            (
                job_id,
                "manual_url" if payload.import_method == "url_fetch" else "manual_jd",
                canonical,
                "fetched" if payload.import_method == "url_fetch" else "manual_paste",
                payload.jd_raw_text,
                now,
            ),
        )
        extract_and_store_requirements_in_conn(conn, job_id, replace_unconfirmed=True)

    if (
        linked_company is not None
        and linked_company.workspace_status == "initialized"
        and vault is not None
    ):
        try:
            jd_rel_path = export_job_jd_snapshot(
                vault,
                workspace_rel_path=linked_company.workspace_rel_path,
                job_id=job_id,
                title=payload.title,
                company_name=linked_company.name,
                canonical_url=canonical,
                location=payload.location,
                work_mode=payload.work_mode,
                employment_type=payload.employment_type,
                jd_raw_text=payload.jd_raw_text,
            )
            if jd_rel_path:
                with db.transaction() as conn:
                    conn.execute(
                        "UPDATE jobs SET workspace_jd_path = ?, updated_at = ? WHERE id = ?;",
                        (jd_rel_path, utc_now_iso(), job_id),
                    )
        except OSError:
            pass

    return get_job_detail(db, job_id)


_ELIG_RANK = {
    "eligible": 0,
    "needs_review": 1,
    "unknown": 2,
    "ineligible": 3,
}

_JOB_SORT_KEYS = {
    "created_at": lambda j: j.created_at,
    "title": lambda j: j.title.lower(),
    "company_name": lambda j: j.company_name.lower(),
    "fit_score": lambda j: j.latest_fit_score if j.latest_fit_score is not None else -1.0,
    "eligibility": lambda j: _ELIG_RANK.get(j.latest_eligibility_status or "unknown", 2),
    "deadline_at": lambda j: j.deadline_at or "9999-12-31",
    "id": lambda j: j.id,
}


def browse_jobs(
    db: DatabaseManager,
    *,
    query: str | None = None,
    company: str | None = None,
    location: str | None = None,
    work_mode: str | None = None,
    employment_type: str | None = None,
    eligibility: str | None = None,
    fit_tier: str | None = None,
    skill: str | None = None,
    source_provider: str | None = None,
    job_status: str | None = None,
    imported_from: str | None = None,
    imported_to: str | None = None,
    include_inactive: bool = False,
    sort_by: str = "created_at",
    sort_order: str = "desc",
    limit: int | None = 20,
    offset: int = 0,
) -> PaginatedResponse[JobResponse]:
    """Filter, allowlist-sort, and paginate saved jobs cleanly."""
    prefs = load_preferences(db)
    today_local = today_in_timezone(prefs.timezone)

    with db.connection() as conn:
        rows = conn.execute(
            """
            WITH latest_elig AS (
                SELECT ea.job_id, ea.overall_status
                FROM eligibility_assessments ea
                INNER JOIN (
                    SELECT job_id, MAX(id) AS max_id FROM eligibility_assessments GROUP BY job_id
                ) m ON m.max_id = ea.id
            ),
            latest_fit AS (
                SELECT jfa.job_id, jfa.fit_score
                FROM job_fit_assessments jfa
                INNER JOIN (
                    SELECT job_id, MAX(id) AS max_id FROM job_fit_assessments GROUP BY job_id
                ) m ON m.max_id = jfa.id
            )
            SELECT
                j.*,
                le.overall_status AS latest_eligibility_status,
                lf.fit_score AS latest_fit_score
            FROM jobs j
            LEFT JOIN latest_elig le ON le.job_id = j.id
            LEFT JOIN latest_fit lf ON lf.job_id = j.id
            ORDER BY j.id DESC;
            """
        ).fetchall()
        meta_map = _load_source_meta_map(conn)

    jobs = [
        _row_to_job(
            r,
            source_providers=meta_map.get(int(r["id"]), ([], None))[0],
            primary_apply_url=meta_map.get(int(r["id"]), ([], None))[1],
        )
        for r in rows
    ]

    if source_provider and source_provider.strip():
        sp_needle = source_provider.strip().lower()
        jobs = [
            j
            for j in jobs
            if any(sp_needle == sp.lower() or sp_needle in sp.lower() for sp in j.source_providers)
        ]

    if job_status == "active":
        jobs = [
            j
            for j in jobs
            if j.is_active
            and (
                not j.deadline_at
                or (parse_utc_iso_to_local_date(j.deadline_at, prefs.timezone) or today_local)
                >= today_local
            )
        ]
    elif job_status == "inactive":
        jobs = [j for j in jobs if not j.is_active]
    elif job_status == "expired":
        jobs = [
            j
            for j in jobs
            if (not j.is_active)
            or (
                j.deadline_at is not None
                and (parse_utc_iso_to_local_date(j.deadline_at, prefs.timezone) or today_local)
                < today_local
            )
        ]
    elif not include_inactive:
        jobs = [j for j in jobs if j.is_active]

    if work_mode:
        jobs = [j for j in jobs if j.work_mode == work_mode]
    if employment_type:
        jobs = [j for j in jobs if j.employment_type == employment_type]
    if company and company.strip():
        c_needle = company.strip().lower()
        jobs = [j for j in jobs if c_needle in j.company_name.lower()]
    if location and location.strip():
        loc_needle = location.strip().lower()
        jobs = [j for j in jobs if j.location and loc_needle in j.location.lower()]
    if skill and skill.strip():
        sk_needle = skill.strip().lower()
        jobs = [
            j
            for j in jobs
            if any(sk_needle in s.lower() for s in j.extracted_skills)
        ]
    if eligibility:
        if eligibility == "unassessed":
            jobs = [j for j in jobs if j.latest_eligibility_status is None]
        else:
            jobs = [j for j in jobs if j.latest_eligibility_status == eligibility]
    if fit_tier:
        if fit_tier == "high":
            jobs = [j for j in jobs if j.latest_fit_score is not None and j.latest_fit_score >= 75.0]
        elif fit_tier == "medium":
            jobs = [
                j
                for j in jobs
                if j.latest_fit_score is not None and 50.0 <= j.latest_fit_score < 75.0
            ]
        elif fit_tier == "low":
            jobs = [j for j in jobs if j.latest_fit_score is not None and j.latest_fit_score < 50.0]

    if imported_from:
        jobs = [
            j
            for j in jobs
            if (d := parse_utc_iso_to_local_date(j.created_at, prefs.timezone)) is not None
            and d.isoformat() >= imported_from
        ]
    if imported_to:
        jobs = [
            j
            for j in jobs
            if (d := parse_utc_iso_to_local_date(j.created_at, prefs.timezone)) is not None
            and d.isoformat() <= imported_to
        ]

    if query and query.strip():
        needle = query.strip().lower()
        jobs = [
            j
            for j in jobs
            if needle in j.title.lower()
            or needle in j.company_name.lower()
            or (j.location and needle in j.location.lower())
            or any(needle in s.lower() for s in j.extracted_skills)
        ]

    sliced, total = sort_and_paginate_items(
        jobs,
        sort_by=sort_by,
        sort_order=sort_order,
        key_builders=_JOB_SORT_KEYS,
        limit=limit,
        offset=offset,
    )
    page_size = limit or max(1, total)
    page = (offset // page_size) + 1 if page_size > 0 else 1
    return PaginatedResponse[JobResponse](
        items=sliced,
        total=total,
        limit=limit or total,
        offset=offset,
        page=page,
        page_size=page_size,
        sort_by=sort_by,
        sort_order=sort_order,  # type: ignore[arg-type]
    )


def list_jobs(
    db: DatabaseManager,
    *,
    query: str | None = None,
    company: str | None = None,
    location: str | None = None,
    work_mode: str | None = None,
    employment_type: str | None = None,
    eligibility: str | None = None,
    fit_tier: str | None = None,
    skill: str | None = None,
    source_provider: str | None = None,
    job_status: str | None = None,
    imported_from: str | None = None,
    imported_to: str | None = None,
    include_inactive: bool = False,
    sort_by: str = "created_at",
    sort_order: str = "desc",
) -> list[JobResponse]:
    """List saved jobs ordered by validated allowlisted field with optional local filters."""
    return browse_jobs(
        db,
        query=query,
        company=company,
        location=location,
        work_mode=work_mode,
        employment_type=employment_type,
        eligibility=eligibility,
        fit_tier=fit_tier,
        skill=skill,
        source_provider=source_provider,
        job_status=job_status,
        imported_from=imported_from,
        imported_to=imported_to,
        include_inactive=include_inactive,
        sort_by=sort_by,
        sort_order=sort_order,
        limit=None,
        offset=0,
    ).items


def get_job_detail(db: DatabaseManager, job_id: int) -> JobDetailResponse:
    """Return full saved job detail including raw JD and sources."""
    with db.connection() as conn:
        return _fetch_job_detail_in_conn(conn, job_id)


def update_job(db: DatabaseManager, job_id: int, payload: JobUpdatePayload) -> JobDetailResponse:
    """Update editable job metadata without losing raw JD text."""
    updates = payload.model_dump(exclude_unset=True)
    now = utc_now_iso()
    with db.transaction() as conn:
        existing = conn.execute("SELECT * FROM jobs WHERE id = ?;", (job_id,)).fetchone()
        if existing is None:
            raise NotFoundError(f"Job {job_id} was not found.")

        new_title = updates.get("title", existing["title"])
        new_company = updates.get("company_name", existing["company_name"])
        new_url = (
            canonicalize_url(updates["canonical_url"])
            if "canonical_url" in updates
            else existing["canonical_url"]
        )
        new_salary_disclosed = (
            updates["salary_disclosed"]
            if "salary_disclosed" in updates
            else bool(existing["salary_disclosed"])
        )
        new_company_id = (
            updates["company_id"] if "company_id" in updates else existing["company_id"]
        )
        if new_company_id is not None:
            comp_row = conn.execute(
                "SELECT id FROM companies WHERE id = ?;", (new_company_id,)
            ).fetchone()
            if comp_row is None:
                raise NotFoundError(f"Company {new_company_id} was not found.")
        conn.execute(
            """
            UPDATE jobs
            SET company_id = ?,
                dedup_fingerprint = ?,
                title = ?,
                normalized_title = ?,
                company_name = ?,
                normalized_company_name = ?,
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
                posted_at = ?,
                deadline_at = ?,
                is_active = ?,
                updated_at = ?
            WHERE id = ?;
            """,
            (
                new_company_id,
                _compute_dedup_fingerprint(new_company, new_title, new_url),
                new_title,
                normalize_canonical_name(new_title),
                new_company,
                normalize_canonical_name(new_company),
                new_url,
                updates["location"] if "location" in updates else existing["location"],
                updates.get("work_mode", existing["work_mode"]),
                updates.get("employment_type", existing["employment_type"]),
                updates["yoe_min"] if "yoe_min" in updates else existing["yoe_min"],
                updates["yoe_max"] if "yoe_max" in updates else existing["yoe_max"],
                int(new_salary_disclosed),
                (
                    updates["salary_min"]
                    if "salary_min" in updates
                    else existing["salary_min"]
                )
                if new_salary_disclosed
                else None,
                (
                    updates["salary_max"]
                    if "salary_max" in updates
                    else existing["salary_max"]
                )
                if new_salary_disclosed
                else None,
                (
                    updates["salary_currency"]
                    if "salary_currency" in updates
                    else existing["salary_currency"]
                )
                if new_salary_disclosed
                else None,
                updates["salary_period"]
                if "salary_period" in updates
                else existing["salary_period"],
                updates["min_cgpa"] if "min_cgpa" in updates else existing["min_cgpa"],
                json.dumps(updates["eligible_grad_years"])
                if "eligible_grad_years" in updates
                else existing["eligible_grad_years_json"],
                json.dumps(updates["allowed_degrees"])
                if "allowed_degrees" in updates
                else existing["allowed_degrees_json"],
                json.dumps(updates["extracted_skills"])
                if "extracted_skills" in updates
                else existing["extracted_skills_json"],
                updates["posted_at"] if "posted_at" in updates else existing["posted_at"],
                updates["deadline_at"] if "deadline_at" in updates else existing["deadline_at"],
                int(updates["is_active"] if "is_active" in updates else bool(existing["is_active"])),
                now,
                job_id,
            ),
        )
        if updates:
            ats_links = conn.execute(
                "SELECT id, user_edited_fields_json FROM ats_posting_links WHERE job_id = ?;",
                (job_id,),
            ).fetchall()
            for link in ats_links:
                try:
                    raw_edited = json.loads(link["user_edited_fields_json"] or "[]")
                    existing_edited = {str(x) for x in raw_edited if isinstance(x, str)}
                except json.JSONDecodeError:
                    existing_edited = set()
                merged = sorted(existing_edited | {str(k) for k in updates.keys()})
                conn.execute(
                    "UPDATE ats_posting_links SET user_edited_fields_json = ? WHERE id = ?;",
                    (json.dumps(merged), link["id"]),
                )
            src_links = conn.execute(
                "SELECT id, user_edited_fields_json FROM job_source_links WHERE job_id = ?;",
                (job_id,),
            ).fetchall()
            for sl in src_links:
                try:
                    raw_edited = json.loads(sl["user_edited_fields_json"] or "[]")
                    existing_edited = {str(x) for x in raw_edited if isinstance(x, str)}
                except json.JSONDecodeError:
                    existing_edited = set()
                merged = sorted(existing_edited | {str(k) for k in updates.keys()})
                conn.execute(
                    "UPDATE job_source_links SET user_edited_fields_json = ? WHERE id = ?;",
                    (json.dumps(merged), sl["id"]),
                )
        return _fetch_job_detail_in_conn(conn, job_id)


def delete_job(db: DatabaseManager, job_id: int) -> None:
    """Delete a saved job and cascade its job_sources records."""
    with db.transaction() as conn:
        cursor = conn.execute("DELETE FROM jobs WHERE id = ?;", (job_id,))
        if cursor.rowcount == 0:
            raise NotFoundError(f"Job {job_id} was not found.")
