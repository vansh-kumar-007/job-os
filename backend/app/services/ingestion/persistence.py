"""Unified normalized job persistence and provenance ledger shared across feeds and CSV imports."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from typing import Any

from app.core.exceptions import ConflictError, JobOSError, NotFoundError
from app.core.helpers import decode_json_list, normalize_canonical_name, utc_now_iso
from app.db import DatabaseManager
from app.schemas.jobs import DuplicateJobMatch, JobCreatePayload
from app.services.companies_service import export_job_jd_snapshot
from app.services.ingestion.models import NormalizedJobCandidate
from app.services.jobs_service import create_job, find_duplicate_candidates
from app.services.requirements_service import extract_and_store_requirements_in_conn
from app.services.vault import WorkspaceVaultManager

_SALARY_FIELD_GROUP = frozenset(
    {"salary_disclosed", "salary_min", "salary_max", "salary_currency", "salary_period"}
)


@dataclass(frozen=True)
class CandidateDbClassification:
    """Classification of a normalized candidate against existing SQLite records."""

    status: str  # new | updated | unchanged | potential_duplicate
    existing_job_id: int | None
    existing_link_id: int | None
    changed_fields: list[str]
    preserved_user_fields: list[str]
    duplicate_candidates: list[DuplicateJobMatch]


def classify_candidate_against_db(
    conn: sqlite3.Connection, candidate: NormalizedJobCandidate
) -> CandidateDbClassification:
    """Inspect existing job_source_links and saved jobs before inserting or updating."""
    link = conn.execute(
        """
        SELECT * FROM job_source_links
        WHERE source_provider = ? AND external_job_id = ?;
        """,
        (candidate.source_provider, candidate.external_job_id),
    ).fetchone()

    if link is not None:
        job_id = int(link["job_id"])
        existing_job = conn.execute("SELECT * FROM jobs WHERE id = ?;", (job_id,)).fetchone()
        if existing_job is not None:
            is_changed = (
                candidate.content_checksum != link["source_payload_hash"]
                or bool(candidate.is_active_on_source) != bool(link["is_active_on_source"])
            )
            if not is_changed:
                return CandidateDbClassification(
                    status="unchanged",
                    existing_job_id=job_id,
                    existing_link_id=int(link["id"]),
                    changed_fields=[],
                    preserved_user_fields=[],
                    duplicate_candidates=[],
                )
            edited = set(decode_json_list(link["user_edited_fields_json"]))
            changed: list[str] = []
            preserved: list[str] = []
            checks = [
                ("title", candidate.title != existing_job["title"]),
                ("location", candidate.location != existing_job["location"]),
                ("work_mode", candidate.work_mode != existing_job["work_mode"]),
                ("employment_type", candidate.employment_type != existing_job["employment_type"]),
                ("jd_raw_text", candidate.jd_raw_text != existing_job["jd_raw_text"]),
                ("is_active", bool(candidate.is_active_on_source) != bool(existing_job["is_active"])),
            ]
            for field_name, diff in checks:
                if diff:
                    changed.append(field_name)
                    if field_name in edited:
                        preserved.append(field_name)
            if (
                candidate.salary_disclosed != bool(existing_job["salary_disclosed"])
                or candidate.salary_min != existing_job["salary_min"]
                or candidate.salary_max != existing_job["salary_max"]
                or candidate.salary_currency != existing_job["salary_currency"]
            ):
                changed.append("salary")
                if edited & _SALARY_FIELD_GROUP:
                    preserved.append("salary")
            if not changed:
                changed.append("metadata")
            return CandidateDbClassification(
                status="updated",
                existing_job_id=job_id,
                existing_link_id=int(link["id"]),
                changed_fields=changed,
                preserved_user_fields=preserved,
                duplicate_candidates=[],
            )

    from app.services.dedup_service import comparable_from_candidate, find_multi_signal_matches_for_snapshot

    duplicates: list[DuplicateJobMatch] = []
    seen_ids: set[int] = set()

    snap = comparable_from_candidate(candidate)
    for jid, ev in find_multi_signal_matches_for_snapshot(conn, snap, min_score=55.0):
        row = conn.execute(
            "SELECT id, title, company_name, canonical_url FROM jobs WHERE id = ?;", (jid,)
        ).fetchone()
        if row is not None:
            seen_ids.add(jid)
            duplicates.append(
                DuplicateJobMatch(
                    id=jid,
                    title=row["title"],
                    company_name=row["company_name"],
                    canonical_url=row["canonical_url"],
                    match_reason="; ".join(ev.matched_signals[:3])
                    or f"Multi-signal match ({ev.confidence_score:.0f})",
                    confidence_tier=ev.confidence_tier,
                    confidence_score=ev.confidence_score,
                    matched_signals=ev.matched_signals,
                )
            )

    fallback_dups = find_duplicate_candidates(
        conn,
        canonical_url=candidate.canonical_url or candidate.source_job_url or candidate.apply_url,
        company_name=candidate.company_name,
        title=candidate.title,
        location=candidate.location,
        work_mode=candidate.work_mode,
        employment_type=candidate.employment_type,
        jd_raw_text=candidate.jd_raw_text,
        extracted_skills=candidate.extracted_skills,
        requisition_id=candidate.requisition_id,
    )
    for d in fallback_dups:
        if d.id not in seen_ids:
            seen_ids.add(d.id)
            duplicates.append(d)

    if candidate.requisition_id:
        norm_c = normalize_canonical_name(candidate.company_name)
        req_rows = conn.execute(
            """
            SELECT j.id, j.title, j.company_name, j.canonical_url
            FROM job_source_links l
            JOIN jobs j ON j.id = l.job_id
            WHERE l.requisition_id = ? AND j.normalized_company_name = ?;
            """,
            (candidate.requisition_id, norm_c),
        ).fetchall()
        for r in req_rows:
            if int(r["id"]) not in seen_ids:
                seen_ids.add(int(r["id"]))
                duplicates.append(
                    DuplicateJobMatch(
                        id=int(r["id"]),
                        title=r["title"],
                        company_name=r["company_name"],
                        canonical_url=r["canonical_url"],
                        match_reason=f"Matching requisition ID '{candidate.requisition_id}'",
                        confidence_tier="exact_match",
                        confidence_score=95.0,
                        matched_signals=[f"Matching requisition ID '{candidate.requisition_id}'"],
                    )
                )

    if duplicates:
        return CandidateDbClassification(
            status="potential_duplicate",
            existing_job_id=duplicates[0].id,
            existing_link_id=None,
            changed_fields=[],
            preserved_user_fields=[],
            duplicate_candidates=duplicates,
        )

    return CandidateDbClassification(
        status="new",
        existing_job_id=None,
        existing_link_id=None,
        changed_fields=[],
        preserved_user_fields=[],
        duplicate_candidates=[],
    )


def upsert_normalized_candidate(
    db: DatabaseManager,
    vault: WorkspaceVaultManager | None,
    candidate: NormalizedJobCandidate,
    *,
    sync_run_id: int | None = None,
    allow_duplicate: bool = False,
    auto_link_exact: bool = False,
) -> tuple[str, int]:
    """Persist or idempotently update a normalized candidate into the single jobs table."""
    with db.connection() as conn:
        classification = classify_candidate_against_db(conn, candidate)

    now = utc_now_iso()

    if classification.existing_link_id is not None and classification.existing_job_id is not None:
        job_id = classification.existing_job_id
        link_id = classification.existing_link_id
        if classification.status == "unchanged":
            with db.transaction() as conn:
                conn.execute(
                    """
                    UPDATE job_source_links
                    SET last_seen_at = ?, last_synced_at = ?, sync_run_id = COALESCE(?, sync_run_id),
                        is_active_on_source = ?
                    WHERE id = ?;
                    """,
                    (now, now, sync_run_id, int(candidate.is_active_on_source), link_id),
                )
            return "unchanged", job_id

        with db.transaction() as conn:
            link_row = conn.execute(
                "SELECT * FROM job_source_links WHERE id = ?;", (link_id,)
            ).fetchone()
            existing_job = conn.execute("SELECT * FROM jobs WHERE id = ?;", (job_id,)).fetchone()
            if existing_job is None or link_row is None:
                raise NotFoundError(f"Job {job_id} missing during feed sync update.")
            edited = set(decode_json_list(link_row["user_edited_fields_json"]))
            salary_locked = bool(edited & _SALARY_FIELD_GROUP)

            new_title = existing_job["title"] if "title" in edited else candidate.title
            new_url = (
                existing_job["canonical_url"]
                if "canonical_url" in edited
                else candidate.canonical_url
            )
            new_loc = existing_job["location"] if "location" in edited else candidate.location
            new_wm = existing_job["work_mode"] if "work_mode" in edited else candidate.work_mode
            new_emp = (
                existing_job["employment_type"]
                if "employment_type" in edited
                else candidate.employment_type
            )
            if salary_locked:
                sal_disc = existing_job["salary_disclosed"]
                sal_min = existing_job["salary_min"]
                sal_max = existing_job["salary_max"]
                sal_curr = existing_job["salary_currency"]
                sal_per = existing_job["salary_period"]
            else:
                sal_disc = int(candidate.salary_disclosed)
                sal_min = candidate.salary_min if candidate.salary_disclosed else None
                sal_max = candidate.salary_max if candidate.salary_disclosed else None
                sal_curr = candidate.salary_currency if candidate.salary_disclosed else None
                sal_per = candidate.salary_period

            new_skills_json = (
                existing_job["extracted_skills_json"]
                if "extracted_skills" in edited
                else json.dumps(candidate.extracted_skills)
            )
            new_posted = (
                existing_job["posted_at"]
                if "posted_at" in edited
                else candidate.source_publication_date
            )
            new_deadline = (
                existing_job["deadline_at"]
                if "deadline_at" in edited
                else candidate.source_expiry_date
            )
            new_active = (
                existing_job["is_active"]
                if "is_active" in edited
                else int(candidate.is_active_on_source)
            )

            norm_c = normalize_canonical_name(existing_job["company_name"])
            norm_t = normalize_canonical_name(new_title)
            fp = hashlib.sha256(f"{norm_c}|{norm_t}|{new_url or ''}".encode("utf-8")).hexdigest()[:32]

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
                    salary_disclosed = ?,
                    salary_min = ?,
                    salary_max = ?,
                    salary_currency = ?,
                    salary_period = ?,
                    extracted_skills_json = ?,
                    jd_raw_text = ?,
                    jd_parsed_json = ?,
                    posted_at = ?,
                    deadline_at = ?,
                    is_active = ?,
                    updated_at = ?
                WHERE id = ?;
                """,
                (
                    fp,
                    new_title,
                    norm_t,
                    new_url,
                    new_loc,
                    new_wm,
                    new_emp,
                    sal_disc,
                    sal_min,
                    sal_max,
                    sal_curr,
                    sal_per,
                    new_skills_json,
                    candidate.jd_raw_text,
                    json.dumps(candidate.jd_parsed),
                    new_posted,
                    new_deadline,
                    new_active,
                    now,
                    job_id,
                ),
            )
            if link_row["job_source_id"] is not None:
                conn.execute(
                    """
                    UPDATE job_sources
                    SET source_url = ?, raw_snapshot_text = ?, fetched_at = ?
                    WHERE id = ?;
                    """,
                    (
                        candidate.apply_url or candidate.source_job_url,
                        candidate.raw_snapshot_text,
                        now,
                        link_row["job_source_id"],
                    ),
                )
            conn.execute(
                """
                UPDATE job_source_links
                SET source_job_url = ?,
                    apply_url = ?,
                    source_company_name = ?,
                    source_company_id = ?,
                    last_seen_at = ?,
                    last_synced_at = ?,
                    sync_run_id = COALESCE(?, sync_run_id),
                    source_publication_date = ?,
                    source_expiry_date = ?,
                    source_payload_hash = ?,
                    source_metadata_json = ?,
                    is_active_on_source = ?
                WHERE id = ?;
                """,
                (
                    candidate.source_job_url,
                    candidate.apply_url,
                    candidate.source_company_name,
                    candidate.source_company_id,
                    now,
                    now,
                    sync_run_id,
                    candidate.source_publication_date,
                    candidate.source_expiry_date,
                    candidate.content_checksum,
                    json.dumps(candidate.source_metadata, ensure_ascii=False),
                    int(candidate.is_active_on_source),
                    link_id,
                ),
            )
            extract_and_store_requirements_in_conn(conn, job_id, replace_unconfirmed=True)
            comp_row = (
                conn.execute(
                    "SELECT workspace_rel_path, workspace_status FROM companies WHERE id = ?;",
                    (existing_job["company_id"],),
                ).fetchone()
                if existing_job["company_id"] is not None
                else None
            )

        if (
            vault is not None
            and comp_row is not None
            and comp_row["workspace_status"] == "initialized"
        ):
            try:
                exported = export_job_jd_snapshot(
                    vault,
                    workspace_rel_path=comp_row["workspace_rel_path"],
                    job_id=job_id,
                    title=new_title,
                    company_name=candidate.company_name,
                    canonical_url=new_url,
                    location=new_loc,
                    work_mode=new_wm,
                    employment_type=new_emp,
                    jd_raw_text=candidate.jd_raw_text,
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

    if classification.status == "potential_duplicate" and auto_link_exact:
        exact_hit = next(
            (m for m in classification.duplicate_candidates if m.confidence_tier == "exact_match"),
            None,
        )
        if exact_hit is not None:
            with db.transaction() as conn:
                src_cur = conn.execute(
                    """
                    INSERT INTO job_sources (job_id, source_name, source_url, fetch_status, raw_snapshot_text, fetched_at)
                    VALUES (?, ?, ?, 'fetched', ?, ?);
                    """,
                    (
                        exact_hit.id,
                        candidate.source_provider,
                        candidate.apply_url or candidate.source_job_url or candidate.canonical_url,
                        candidate.raw_snapshot_text,
                        now,
                    ),
                )
                src_id = int(src_cur.lastrowid)
                conn.execute(
                    """
                    INSERT INTO job_source_links (
                        job_id, job_source_id, sync_run_id, source_provider, external_job_id,
                        requisition_id, source_job_url, apply_url, source_company_name,
                        source_company_id, attribution_text, attribution_url,
                        first_seen_at, last_seen_at, last_synced_at,
                        source_publication_date, source_expiry_date,
                        source_payload_hash, source_metadata_json,
                        is_active_on_source, user_edited_fields_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '[]')
                    ON CONFLICT(source_provider, external_job_id) DO UPDATE SET
                        last_seen_at = excluded.last_seen_at,
                        last_synced_at = excluded.last_synced_at,
                        sync_run_id = COALESCE(excluded.sync_run_id, job_source_links.sync_run_id),
                        is_active_on_source = excluded.is_active_on_source;
                    """,
                    (
                        exact_hit.id,
                        src_id,
                        sync_run_id,
                        candidate.source_provider,
                        candidate.external_job_id,
                        candidate.requisition_id,
                        candidate.source_job_url,
                        candidate.apply_url,
                        candidate.source_company_name,
                        candidate.source_company_id,
                        candidate.attribution_text,
                        candidate.attribution_url,
                        now,
                        now,
                        now,
                        candidate.source_publication_date,
                        candidate.source_expiry_date,
                        candidate.content_checksum,
                        json.dumps(candidate.source_metadata, ensure_ascii=False),
                        int(candidate.is_active_on_source),
                    ),
                )
                conn.execute(
                    """
                    INSERT INTO dedup_decision_logs (
                        candidate_id, survivor_job_id, merged_job_id, action,
                        confidence_tier, confidence_score,
                        matched_signals_json, mismatch_blockers_json,
                        moved_records_json, merged_job_snapshot_json,
                        note, created_at
                    ) VALUES (NULL, ?, NULL, 'auto_linked', 'exact_match', ?, ?, '[]', ?, '{}', ?, ?);
                    """,
                    (
                        exact_hit.id,
                        exact_hit.confidence_score or 95.0,
                        json.dumps(exact_hit.matched_signals, ensure_ascii=False),
                        json.dumps({"job_source_links": 1, "job_sources": 1}),
                        f"Auto-linked exact match from {candidate.source_provider} ({candidate.external_job_id})",
                        now,
                    ),
                )
            return "auto_linked", exact_hit.id

    if classification.status == "potential_duplicate" and not allow_duplicate:
        first = classification.duplicate_candidates[0]
        raise ConflictError(
            f"Potential duplicate job already exists (#{first.id}: {first.title} at {first.company_name}).",
            details={
                "duplicate_job_id": first.id,
                "matches": [m.model_dump() for m in classification.duplicate_candidates],
            },
        )

    job_payload = JobCreatePayload(
        title=candidate.title,
        company_name=candidate.company_name,
        auto_create_company=True,
        canonical_url=candidate.canonical_url,
        location=candidate.location,
        work_mode=candidate.work_mode,
        employment_type=candidate.employment_type,
        yoe_min=candidate.yoe_min,
        yoe_max=candidate.yoe_max,
        salary_disclosed=candidate.salary_disclosed,
        salary_min=candidate.salary_min,
        salary_max=candidate.salary_max,
        salary_currency=candidate.salary_currency,
        salary_period=candidate.salary_period,
        min_cgpa=candidate.min_cgpa,
        eligible_grad_years=candidate.eligible_grad_years,
        allowed_degrees=candidate.allowed_degrees,
        extracted_skills=candidate.extracted_skills,
        jd_raw_text=candidate.jd_raw_text,
        jd_parsed=candidate.jd_parsed,
        import_method="url_fetch" if candidate.canonical_url else "manual_entry",
        posted_at=candidate.source_publication_date,
        deadline_at=candidate.source_expiry_date,
        allow_duplicate=allow_duplicate,
    )
    created = create_job(db, job_payload, vault=vault)
    try:
        with db.transaction() as conn:
            if not candidate.is_active_on_source:
                conn.execute(
                    "UPDATE jobs SET is_active = 0, updated_at = ? WHERE id = ?;",
                    (now, created.id),
                )
            src_row = conn.execute(
                "SELECT id FROM job_sources WHERE job_id = ? ORDER BY id DESC LIMIT 1;",
                (created.id,),
            ).fetchone()
            src_id = int(src_row["id"]) if src_row is not None else None
            if src_id is not None:
                conn.execute(
                    """
                    UPDATE job_sources
                    SET source_name = ?, source_url = ?, fetch_status = 'fetched',
                        raw_snapshot_text = ?, fetched_at = ?
                    WHERE id = ?;
                    """,
                    (
                        candidate.source_provider,
                        candidate.apply_url or candidate.source_job_url,
                        candidate.raw_snapshot_text,
                        now,
                        src_id,
                    ),
                )
            conn.execute(
                """
                INSERT INTO job_source_links (
                    job_id, job_source_id, sync_run_id, source_provider, external_job_id,
                    requisition_id, source_job_url, apply_url, source_company_name,
                    source_company_id, attribution_text, attribution_url,
                    first_seen_at, last_seen_at, last_synced_at,
                    source_publication_date, source_expiry_date,
                    source_payload_hash, source_metadata_json,
                    is_active_on_source, user_edited_fields_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '[]');
                """,
                (
                    created.id,
                    src_id,
                    sync_run_id,
                    candidate.source_provider,
                    candidate.external_job_id,
                    candidate.requisition_id,
                    candidate.source_job_url,
                    candidate.apply_url,
                    candidate.source_company_name,
                    candidate.source_company_id,
                    candidate.attribution_text,
                    candidate.attribution_url,
                    now,
                    now,
                    now,
                    candidate.source_publication_date,
                    candidate.source_expiry_date,
                    candidate.content_checksum,
                    json.dumps(candidate.source_metadata, ensure_ascii=False),
                    int(candidate.is_active_on_source),
                ),
            )
            from app.services.dedup_service import queue_candidates_for_job_in_conn

            queue_candidates_for_job_in_conn(conn, created.id)
    except Exception:
        with db.transaction() as conn:
            conn.execute("DELETE FROM jobs WHERE id = ?;", (created.id,))
        raise
    return "imported", created.id
