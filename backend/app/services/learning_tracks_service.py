"""P8.02 Deduplicated Shared Skill Learning Tracks Engine (One Canonical Skill -> One Track -> Many Jobs)."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from app.core.exceptions import BadRequestError, NotFoundError
from app.core.helpers import clean_optional_str, normalize_canonical_name, utc_now_iso
from app.db import DatabaseManager
from app.schemas.learning_tracks import (
    GenerateStarterTrackRequest,
    LearningTrackAuditResponse,
    LearningTrackDetailResponse,
    LearningTrackUpdateRequest,
    TrackFreeResourceAttachRequest,
    TrackJobLinkCreateRequest,
    TrackJobLinkResponse,
    TrackModuleCreateRequest,
    TrackModulesReorderRequest,
    TrackModuleResponse,
    TrackModuleUpdateRequest,
    TrackResourceLinkResponse,
)
from app.schemas.resources import ResourceCreateRequest
from app.services import resources_service, skill_gap_service

_ALLOWED_FREE_COSTS = frozenset({"free", "free_course_paid_certificate"})


def _append_audit(
    conn: sqlite3.Connection,
    track_id: int,
    action: str,
    *,
    actor: str = "user",
    details: dict[str, Any] | None = None,
    now: str | None = None,
) -> None:
    ts = now or utc_now_iso()
    conn.execute(
        """
        INSERT INTO learning_track_audit_logs (track_id, action, actor, details_json, created_at)
        VALUES (?, ?, ?, ?, ?);
        """,
        (track_id, action, actor, json.dumps(details or {}), ts),
    )


def _check_circular_prereq(
    conn: sqlite3.Connection,
    track_id: int,
    module_id: int,
    new_prereq_id: int | None,
) -> None:
    """Reject self-cycles, cross-track references, and multi-hop circular prerequisite graphs."""
    if new_prereq_id is None:
        return
    if new_prereq_id == module_id:
        raise BadRequestError("A learning module cannot depend on itself as a prerequisite.")

    target_row = conn.execute(
        "SELECT id, track_id, prerequisite_module_id FROM learning_track_modules WHERE id = ?;",
        (new_prereq_id,),
    ).fetchone()
    if target_row is None or int(target_row["track_id"]) != track_id:
        raise BadRequestError(
            f"Prerequisite module {new_prereq_id} does not belong to learning track {track_id}."
        )

    # Walk ancestor chain starting from new_prereq_id -> must NEVER reach module_id!
    rows = conn.execute(
        "SELECT id, prerequisite_module_id FROM learning_track_modules WHERE track_id = ?;",
        (track_id,),
    ).fetchall()
    parent_map: dict[int, int | None] = {
        int(r["id"]): (int(r["prerequisite_module_id"]) if r["prerequisite_module_id"] is not None else None)
        for r in rows
    }
    visited: set[int] = set()
    cur: int | None = new_prereq_id
    while cur is not None:
        if cur == module_id:
            raise BadRequestError(
                "Circular module prerequisite detected: cannot create a dependency cycle."
            )
        if cur in visited:
            raise BadRequestError("Circular module prerequisite cycle detected in track graph.")
        visited.add(cur)
        cur = parent_map.get(cur)


def _hydrate_track_detail(
    conn: sqlite3.Connection,
    track_id: int,
    *,
    reused_existing: bool = False,
) -> LearningTrackDetailResponse:
    row = conn.execute(
        """
        SELECT lt.*, s.display_name AS skill_display_name, s.proficiency_level AS skill_proficiency
        FROM learning_tracks lt
        LEFT JOIN skills s ON s.id = lt.skill_id
        WHERE lt.id = ?;
        """,
        (track_id,),
    ).fetchone()
    if row is None:
        raise NotFoundError(f"Learning track {track_id} was not found.")

    job_rows = conn.execute(
        """
        SELECT l.*, j.title AS job_title, j.company_name,
               (SELECT a.current_status FROM applications a
                WHERE a.job_id = j.id
                ORDER BY a.attempt_number DESC LIMIT 1) AS app_status
        FROM learning_track_job_links l
        JOIN jobs j ON j.id = l.job_id
        WHERE l.track_id = ?
        ORDER BY CASE l.relevance_classification
                    WHEN 'mandatory' THEN 0 WHEN 'needs_review' THEN 1 WHEN 'preferred' THEN 2 ELSE 3
                 END, l.id ASC;
        """,
        (track_id,),
    ).fetchall()

    mod_rows = conn.execute(
        "SELECT * FROM learning_track_modules WHERE track_id = ? ORDER BY module_order ASC, id ASC;",
        (track_id,),
    ).fetchall()
    mod_title_map = {int(m["id"]): str(m["title"]) for m in mod_rows}

    res_link_rows = conn.execute(
        """
        SELECT tr.*, r.*
        FROM learning_track_resources tr
        JOIN resources r ON r.id = tr.resource_id
        WHERE tr.track_id = ?
        ORDER BY tr.id ASC;
        """,
        (track_id,),
    ).fetchall()

    linked_resources: list[TrackResourceLinkResponse] = []
    for lr in res_link_rows:
        res_row = conn.execute("SELECT * FROM resources WHERE id = ?;", (lr["resource_id"],)).fetchone()
        if res_row is None:
            continue
        res_dto = resources_service._hydrate_resource(conn, res_row, dedup=False)
        linked_resources.append(
            TrackResourceLinkResponse(
                id=int(lr["id"]),
                track_id=track_id,
                module_id=lr["module_id"],
                resource_id=int(lr["resource_id"]),
                access_verified_free=bool(lr["access_verified_free"]),
                user_reviewed=bool(lr["user_reviewed"]),
                usefulness_rating=lr["usefulness_rating"],
                notes=lr["notes"],
                created_at=lr["created_at"],
                resource=res_dto,
            )
        )

    audit_rows = conn.execute(
        "SELECT * FROM learning_track_audit_logs WHERE track_id = ? ORDER BY id DESC LIMIT 40;",
        (track_id,),
    ).fetchall()
    audits = []
    for ar in audit_rows:
        try:
            dets = json.loads(ar["details_json"] or "{}")
        except json.JSONDecodeError:
            dets = {}
        audits.append(
            LearningTrackAuditResponse(
                id=int(ar["id"]),
                track_id=int(ar["track_id"]),
                action=ar["action"],
                actor=ar["actor"],
                details=dets if isinstance(dets, dict) else {},
                created_at=ar["created_at"],
            )
        )

    total_mods = len(mod_rows)
    completed_mods = sum(1 for m in mod_rows if m["status"] == "completed")
    progress_pct = round((completed_mods / total_mods) * 100.0, 1) if total_mods > 0 else 0.0

    return LearningTrackDetailResponse(
        id=track_id,
        canonical_key=row["canonical_key"],
        skill_id=row["skill_id"],
        skill_display_name=row["skill_display_name"],
        candidate_proficiency=row["skill_proficiency"],
        skill_level_auto_promoted=False,
        title=row["title"],
        description=row["description"],
        track_scope=row["track_scope"],
        target_level=row["target_level"],
        status=row["status"],
        estimated_hours=float(row["estimated_hours"]),
        is_starter_authored=bool(row["is_starter_authored"]),
        reused_existing_track=reused_existing,
        notes=row["notes"],
        progress_pct=progress_pct,
        completed_modules_count=completed_mods,
        total_modules_count=total_mods,
        linked_jobs=[
            TrackJobLinkResponse(
                id=int(jr["id"]),
                track_id=track_id,
                job_id=int(jr["job_id"]),
                job_title=jr["job_title"],
                company_name=jr["company_name"],
                application_status=jr["app_status"],
                requirement_id=jr["requirement_id"],
                relevance_classification=jr["relevance_classification"],
                relevance_reason=jr["relevance_reason"],
                is_active_link=bool(jr["is_active_link"]),
                created_at=jr["created_at"],
            )
            for jr in job_rows
        ],
        modules=[
            TrackModuleResponse(
                id=int(m["id"]),
                track_id=track_id,
                module_order=int(m["module_order"]),
                title=m["title"],
                learning_objective=m["learning_objective"],
                description=m["description"],
                prerequisite_module_id=m["prerequisite_module_id"],
                prerequisite_module_title=(
                    mod_title_map.get(int(m["prerequisite_module_id"]))
                    if m["prerequisite_module_id"] is not None
                    else None
                ),
                prerequisite_note=m["prerequisite_note"],
                estimated_minutes=int(m["estimated_minutes"]),
                practice_activity=m["practice_activity"],
                completion_criteria=m["completion_criteria"],
                assessment_slot_label=m["assessment_slot_label"],
                status=m["status"],
                is_starter_authored=bool(m["is_starter_authored"]),
                user_notes=m["user_notes"],
                completed_at=m["completed_at"],
                created_at=m["created_at"],
                updated_at=m["updated_at"],
            )
            for m in mod_rows
        ],
        resources=linked_resources,
        audit_logs=audits,
        started_at=row["started_at"],
        completed_at=row["completed_at"],
        archived_at=row["archived_at"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _attach_matching_free_resources_in_conn(
    conn: sqlite3.Connection, track_id: int, skill_id: int | None, canonical_key: str, now: str
) -> int:
    """Attach ONLY pre-existing verified free local resources from resources library (zero fabricated URLs)."""
    attached = 0
    candidate_rows = []
    if skill_id is not None:
        candidate_rows = conn.execute(
            """
            SELECT r.*
            FROM resources r
            JOIN resource_skill_links rsl ON rsl.resource_id = r.id
            WHERE rsl.skill_id = ?
              AND r.is_archived = 0
              AND r.cost_classification IN ('free', 'free_course_paid_certificate');
            """,
            (skill_id,),
        ).fetchall()
    if not candidate_rows:
        candidate_rows = conn.execute(
            """
            SELECT * FROM resources
            WHERE is_archived = 0
              AND cost_classification IN ('free', 'free_course_paid_certificate')
              AND (LOWER(title) LIKE ? OR LOWER(tags_json) LIKE ?)
            ORDER BY id DESC LIMIT 4;
            """,
            (f"%{canonical_key.replace('_', ' ')}%", f"%{canonical_key}%"),
        ).fetchall()

    for r in candidate_rows:
        cur = conn.execute(
            """
            INSERT OR IGNORE INTO learning_track_resources (
                track_id, module_id, resource_id, access_verified_free, user_reviewed, created_at
            ) VALUES (?, NULL, ?, 1, 0, ?);
            """,
            (track_id, int(r["id"]), now),
        )
        if cur.rowcount > 0:
            attached += 1
    return attached


def create_or_get_shared_track(
    db: DatabaseManager,
    payload: GenerateStarterTrackRequest,
) -> LearningTrackDetailResponse:
    """Create ONE shared learning track per canonical skill or reuse existing track & link all matching jobs cleanly."""
    now = utc_now_iso()
    scope_clean = skill_gap_service._slugify_key(payload.track_scope) or "core"

    with db.transaction() as conn:
        canon_key: str | None = None
        display_name: str | None = clean_optional_str(payload.display_name)
        target_level = payload.target_level
        contributing_jobs_from_gap: list[dict[str, Any]] = []

        if payload.gap_item_id is not None:
            gap_row = conn.execute(
                "SELECT * FROM skill_gap_items WHERE id = ?;", (payload.gap_item_id,)
            ).fetchone()
            if gap_row is None:
                raise NotFoundError(f"Skill gap item {payload.gap_item_id} was not found.")
            canon_key = str(gap_row["canonical_key"])
            display_name = display_name or str(gap_row["display_name"])
            if gap_row["expected_level"] in {"L1", "L2", "L3", "L4", "L5"}:
                target_level = gap_row["expected_level"]
            contributing_jobs_from_gap = json.loads(gap_row["contributing_jobs_json"] or "[]")
        elif payload.canonical_key or payload.display_name:
            raw_phrase = clean_optional_str(payload.canonical_key) or clean_optional_str(
                payload.display_name
            )
            assert raw_phrase is not None
            norm_raw = normalize_canonical_name(raw_phrase)
            # 1. Check user-confirmed alias overrides first
            alias_row = conn.execute(
                """
                SELECT canonical_key, canonical_display
                FROM skill_normalization_aliases
                WHERE normalized_raw_phrase = ? AND review_status = 'confirmed'
                ORDER BY id DESC LIMIT 1;
                """,
                (norm_raw,),
            ).fetchone()
            if alias_row is not None:
                canon_key = str(alias_row["canonical_key"])
                display_name = display_name or str(alias_row["canonical_display"])
            elif norm_raw in skill_gap_service._CANONICAL_TECH_RULES:
                canon_key, canon_disp, _ = skill_gap_service._CANONICAL_TECH_RULES[norm_raw]
                display_name = (
                    canon_disp
                    if not payload.display_name or payload.display_name.strip().lower() == norm_raw
                    else display_name
                )
            else:
                canon_key = skill_gap_service._slugify_key(raw_phrase)
                display_name = display_name or raw_phrase.strip()
        else:
            raise BadRequestError("Either gap_item_id, canonical_key, or display_name is required.")

        if not canon_key or not display_name:
            raise BadRequestError("Valid canonical_key and display_name are required.")

        # Resolve matching Skills Matrix row if candidate has one
        skill_row = conn.execute(
            "SELECT id, display_name FROM skills WHERE LOWER(canonical_name) = ? OR LOWER(display_name) = ? LIMIT 1;",
            (canon_key.lower(), display_name.lower()),
        ).fetchone()
        skill_id = int(skill_row["id"]) if skill_row is not None else None

        # Check deduplication invariant: ONE active/completed track per (canonical_key, track_scope).
        # Archived tracks preserve immutable history without forcing reuse.
        existing = conn.execute(
            "SELECT * FROM learning_tracks WHERE canonical_key = ? AND track_scope = ? AND status != 'archived';",
            (canon_key, scope_clean),
        ).fetchone()
        if existing is None:
            archived_conflict = conn.execute(
                "SELECT 1 FROM learning_tracks WHERE canonical_key = ? AND track_scope = ? AND status = 'archived';",
                (canon_key, scope_clean),
            ).fetchone()
            if archived_conflict is not None:
                suffix_idx = 2
                while conn.execute(
                    "SELECT 1 FROM learning_tracks WHERE canonical_key = ? AND track_scope = ?;",
                    (canon_key, f"{scope_clean}_v{suffix_idx}"),
                ).fetchone() is not None:
                    suffix_idx += 1
                scope_clean = f"{scope_clean}_v{suffix_idx}"

        reused = False
        if existing is not None:
            track_id = int(existing["id"])
            reused = True
        else:
            # Build 4 authored starter modules cleanly chained with prerequisites
            starter_mods = [
                {
                    "title": f"{display_name}: Core Mental Models & Syntax",
                    "objective": f"Understand foundational terminology, syntax, and common failure modes in {display_name}.",
                    "minutes": 45,
                    "activity": f"Read official free {display_name} documentation and summarize core concepts in personal notes.",
                    "criteria": "Written personal summary covering core concepts without copying docs.",
                    "slot": f"{display_name} Fundamentals Quiz",
                },
                {
                    "title": f"{display_name}: Guided Hands-On Exercises",
                    "objective": f"Implement small, verifiable exercises demonstrating working {display_name} mechanics.",
                    "minutes": 60,
                    "activity": f"Complete 2 small coding/design drills exercising {display_name} locally with assertions.",
                    "criteria": "Exercises execute locally with passing deterministic verification checks.",
                    "slot": f"{display_name} Applied Practice Check",
                },
                {
                    "title": f"{display_name}: Mini Project / Portfolio Proof",
                    "objective": f"Build a clean repository artifact applying {display_name} to an engineering problem.",
                    "minutes": 90,
                    "activity": f"Integrate {display_name} into a reproducible repo module with tests and concise README.",
                    "criteria": "Code + tests committed locally and inspectable via GitHub Analyzer.",
                    "slot": None,
                },
                {
                    "title": f"{display_name}: Assessment Readiness & Review",
                    "objective": f"Validate comprehension via deterministic assessment before requesting Skills Matrix update.",
                    "minutes": 30,
                    "activity": f"Take the {display_name} skill assessment and review weak subtopics.",
                    "criteria": "Assessment attempted and weak areas logged.",
                    "slot": f"{display_name} Readiness Assessment",
                },
            ]
            est_hours = round(sum(m["minutes"] for m in starter_mods) / 60.0, 2)

            cur = conn.execute(
                """
                INSERT INTO learning_tracks (
                    canonical_key, skill_id, title, description, track_scope, target_level,
                    status, estimated_hours, is_starter_authored, notes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'not_started', ?, 1, ?, ?, ?);
                """,
                (
                    canon_key,
                    skill_id,
                    f"{display_name} — Shared Track",
                    f"Authored starter structure for {display_name} targeting {target_level}. Resource slots remain strictly verified-free only.",
                    scope_clean,
                    target_level,
                    est_hours,
                    clean_optional_str(payload.notes),
                    now,
                    now,
                ),
            )
            track_id = int(cur.lastrowid)

            prev_mod_id: int | None = None
            for idx, m in enumerate(starter_mods, start=1):
                m_cur = conn.execute(
                    """
                    INSERT INTO learning_track_modules (
                        track_id, module_order, title, learning_objective, description,
                        prerequisite_module_id, prerequisite_note, estimated_minutes,
                        practice_activity, completion_criteria, assessment_slot_label,
                        status, is_starter_authored, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'not_started', 1, ?, ?);
                    """,
                    (
                        track_id,
                        idx,
                        m["title"],
                        m["objective"],
                        "Authored starter guidance (no third-party URLs fabricated; attach verified free resources separately).",
                        prev_mod_id,
                        f"Complete module #{idx - 1} first." if prev_mod_id else None,
                        m["minutes"],
                        m["activity"],
                        m["criteria"],
                        m["slot"],
                        now,
                        now,
                    ),
                )
                prev_mod_id = int(m_cur.lastrowid)

            attached_cnt = _attach_matching_free_resources_in_conn(
                conn, track_id, skill_id, canon_key, now
            )
            _append_audit(
                conn,
                track_id,
                "starter_track_created",
                details={
                    "canonical_key": canon_key,
                    "target_level": target_level,
                    "free_resources_attached": attached_cnt,
                },
                now=now,
            )

        # Link all contributing jobs from gap_item_id AND any explicit job_ids idempotently!
        links_added = 0
        for cj in contributing_jobs_from_gap:
            jid = int(cj["job_id"])
            if conn.execute("SELECT 1 FROM jobs WHERE id = ?;", (jid,)).fetchone() is None:
                continue
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO learning_track_job_links (
                    track_id, job_id, requirement_id, relevance_classification,
                    relevance_reason, is_active_link, created_at
                ) VALUES (?, ?, ?, ?, ?, 1, ?);
                """,
                (
                    track_id,
                    jid,
                    cj.get("requirement_id"),
                    cj.get("classification") or "mandatory",
                    f"Matched JD wording '{cj.get('raw_wording')}' ({cj.get('classification')}).",
                    now,
                ),
            )
            if cur.rowcount > 0:
                links_added += 1

        # Also auto-discover any jobs in DB whose extracted requirements mention canonical_key if caller supplied job_ids or empty gap_item
        for jid in payload.job_ids:
            if conn.execute("SELECT 1 FROM jobs WHERE id = ?;", (jid,)).fetchone() is None:
                raise NotFoundError(f"Job {jid} was not found.")
            req_row = conn.execute(
                "SELECT id, classification, display_label FROM job_requirements WHERE job_id = ? AND LOWER(normalized_key) = ? LIMIT 1;",
                (jid, canon_key.lower()),
            ).fetchone()
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO learning_track_job_links (
                    track_id, job_id, requirement_id, relevance_classification,
                    relevance_reason, is_active_link, created_at
                ) VALUES (?, ?, ?, ?, ?, 1, ?);
                """,
                (
                    track_id,
                    jid,
                    int(req_row["id"]) if req_row is not None else None,
                    str(req_row["classification"]) if req_row is not None else "preferred",
                    f"Explicitly linked to job #{jid} ({display_name}).",
                    now,
                ),
            )
            if cur.rowcount > 0:
                links_added += 1

        if reused and links_added > 0:
            conn.execute(
                "UPDATE learning_tracks SET updated_at = ? WHERE id = ?;", (now, track_id)
            )
            _append_audit(
                conn,
                track_id,
                "reused_and_linked_jobs",
                details={"jobs_linked": links_added},
                now=now,
            )

        return _hydrate_track_detail(conn, track_id, reused_existing=reused)


def list_shared_tracks(
    db: DatabaseManager,
    *,
    status_filter: str | None = None,
    job_id: int | None = None,
) -> list[LearningTrackDetailResponse]:
    with db.connection() as conn:
        clauses: list[str] = []
        params: list[Any] = []
        if status_filter:
            clauses.append("lt.status = ?")
            params.append(status_filter)
        elif status_filter is None:
            clauses.append("lt.status != 'archived'")
        if job_id is not None:
            clauses.append(
                "EXISTS (SELECT 1 FROM learning_track_job_links l WHERE l.track_id = lt.id AND l.job_id = ?)"
            )
            params.append(job_id)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = conn.execute(
            f"SELECT lt.id FROM learning_tracks lt {where_sql} ORDER BY lt.updated_at DESC, lt.id DESC;",
            tuple(params),
        ).fetchall()
        return [_hydrate_track_detail(conn, int(r["id"])) for r in rows]


def get_shared_track_detail(db: DatabaseManager, track_id: int) -> LearningTrackDetailResponse:
    with db.connection() as conn:
        return _hydrate_track_detail(conn, track_id)


def update_shared_track(
    db: DatabaseManager, track_id: int, payload: LearningTrackUpdateRequest
) -> LearningTrackDetailResponse:
    """Update track lifecycle state, target level, effort, or notes WITHOUT ever promoting skills proficiency."""
    now = utc_now_iso()
    with db.transaction() as conn:
        row = conn.execute(
            "SELECT * FROM learning_tracks WHERE id = ?;", (track_id,)
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Learning track {track_id} was not found.")

        updates: dict[str, Any] = {"updated_at": now}
        if payload.title is not None:
            updates["title"] = payload.title.strip()
        if payload.description is not None:
            updates["description"] = clean_optional_str(payload.description)
        if payload.target_level is not None:
            updates["target_level"] = payload.target_level
        if payload.estimated_hours is not None:
            updates["estimated_hours"] = float(payload.estimated_hours)
        if payload.notes is not None:
            updates["notes"] = clean_optional_str(payload.notes)

        if payload.status is not None and payload.status != row["status"]:
            updates["status"] = payload.status
            if payload.status == "in_progress" and row["started_at"] is None:
                updates["started_at"] = now
            if payload.status == "completed":
                updates["completed_at"] = now
            if payload.status == "archived":
                updates["archived_at"] = now

        set_sql = ", ".join(f"{col} = ?" for col in updates)
        conn.execute(
            f"UPDATE learning_tracks SET {set_sql} WHERE id = ?;",
            (*updates.values(), track_id),
        )
        _append_audit(
            conn,
            track_id,
            "track_updated",
            details={k: v for k, v in updates.items() if k != "updated_at"},
            now=now,
        )
        return _hydrate_track_detail(conn, track_id)


def add_track_module(
    db: DatabaseManager, track_id: int, payload: TrackModuleCreateRequest
) -> LearningTrackDetailResponse:
    now = utc_now_iso()
    with db.transaction() as conn:
        track = conn.execute("SELECT * FROM learning_tracks WHERE id = ?;", (track_id,)).fetchone()
        if track is None:
            raise NotFoundError(f"Learning track {track_id} was not found.")

        if payload.prerequisite_module_id is not None:
            _check_circular_prereq(conn, track_id, -1, payload.prerequisite_module_id)

        max_ord = conn.execute(
            "SELECT COALESCE(MAX(module_order), 0) FROM learning_track_modules WHERE track_id = ?;",
            (track_id,),
        ).fetchone()[0]
        order_val = payload.module_order if payload.module_order is not None else int(max_ord) + 1

        cur = conn.execute(
            """
            INSERT INTO learning_track_modules (
                track_id, module_order, title, learning_objective, description,
                prerequisite_module_id, prerequisite_note, estimated_minutes,
                practice_activity, completion_criteria, assessment_slot_label,
                status, is_starter_authored, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'not_started', 0, ?, ?);
            """,
            (
                track_id,
                order_val,
                payload.title.strip(),
                payload.learning_objective.strip(),
                clean_optional_str(payload.description),
                payload.prerequisite_module_id,
                clean_optional_str(payload.prerequisite_note),
                payload.estimated_minutes,
                clean_optional_str(payload.practice_activity),
                clean_optional_str(payload.completion_criteria),
                clean_optional_str(payload.assessment_slot_label),
                now,
                now,
            ),
        )
        _append_audit(
            conn,
            track_id,
            "module_added",
            details={"module_id": int(cur.lastrowid), "title": payload.title.strip()},
            now=now,
        )
        conn.execute("UPDATE learning_tracks SET updated_at = ? WHERE id = ?;", (now, track_id))
        return _hydrate_track_detail(conn, track_id)


def update_track_module(
    db: DatabaseManager,
    track_id: int,
    module_id: int,
    payload: TrackModuleUpdateRequest,
) -> LearningTrackDetailResponse:
    now = utc_now_iso()
    with db.transaction() as conn:
        mod = conn.execute(
            "SELECT * FROM learning_track_modules WHERE id = ? AND track_id = ?;",
            (module_id, track_id),
        ).fetchone()
        if mod is None:
            raise NotFoundError(f"Module {module_id} not found in track {track_id}.")

        updates: dict[str, Any] = {"updated_at": now}
        if payload.title is not None:
            updates["title"] = payload.title.strip()
        if payload.learning_objective is not None:
            updates["learning_objective"] = payload.learning_objective.strip()
        if payload.description is not None:
            updates["description"] = clean_optional_str(payload.description)
        if payload.prerequisite_note is not None:
            updates["prerequisite_note"] = clean_optional_str(payload.prerequisite_note)
        if payload.estimated_minutes is not None:
            updates["estimated_minutes"] = payload.estimated_minutes
        if payload.practice_activity is not None:
            updates["practice_activity"] = clean_optional_str(payload.practice_activity)
        if payload.completion_criteria is not None:
            updates["completion_criteria"] = clean_optional_str(payload.completion_criteria)
        if payload.user_notes is not None:
            updates["user_notes"] = clean_optional_str(payload.user_notes)

        if payload.clear_prerequisite:
            updates["prerequisite_module_id"] = None
        elif payload.prerequisite_module_id is not None:
            _check_circular_prereq(conn, track_id, module_id, payload.prerequisite_module_id)
            updates["prerequisite_module_id"] = payload.prerequisite_module_id

        eff_prereq = (
            updates["prerequisite_module_id"]
            if "prerequisite_module_id" in updates
            else mod["prerequisite_module_id"]
        )

        if payload.status is not None:
            if payload.status == "completed" and eff_prereq is not None and not payload.bypass_prerequisite:
                pr = conn.execute(
                    "SELECT title, status FROM learning_track_modules WHERE id = ?;",
                    (eff_prereq,),
                ).fetchone()
                if pr is not None and pr["status"] not in {"completed", "skipped"}:
                    raise BadRequestError(
                        f"Prerequisite module '{pr['title']}' must be completed or skipped before completing '{mod['title']}'."
                    )
            updates["status"] = payload.status
            updates["completed_at"] = now if payload.status == "completed" else None

            if payload.status in {"in_progress", "completed"}:
                conn.execute(
                    """
                    UPDATE learning_tracks
                    SET status = CASE WHEN status = 'not_started' THEN 'in_progress' ELSE status END,
                        started_at = COALESCE(started_at, ?),
                        updated_at = ?
                    WHERE id = ?;
                    """,
                    (now, now, track_id),
                )

        set_sql = ", ".join(f"{col} = ?" for col in updates)
        conn.execute(
            f"UPDATE learning_track_modules SET {set_sql} WHERE id = ?;",
            (*updates.values(), module_id),
        )
        _append_audit(
            conn,
            track_id,
            "module_updated",
            details={"module_id": module_id, "status": updates.get("status", mod["status"])},
            now=now,
        )
        conn.execute("UPDATE learning_tracks SET updated_at = ? WHERE id = ?;", (now, track_id))
        return _hydrate_track_detail(conn, track_id)


def reorder_track_modules(
    db: DatabaseManager, track_id: int, payload: TrackModulesReorderRequest
) -> LearningTrackDetailResponse:
    """Reorder modules while guaranteeing prerequisite modules always precede dependent modules."""
    now = utc_now_iso()
    with db.transaction() as conn:
        mods = conn.execute(
            "SELECT * FROM learning_track_modules WHERE track_id = ? ORDER BY module_order ASC, id ASC;",
            (track_id,),
        ).fetchall()
        if not mods:
            raise NotFoundError(f"Learning track {track_id} has no modules.")
        existing_ids = {int(m["id"]) for m in mods}
        if set(payload.ordered_module_ids) != existing_ids or len(payload.ordered_module_ids) != len(existing_ids):
            raise BadRequestError("ordered_module_ids must contain every module ID in this track exactly once.")

        pos_map = {mid: idx for idx, mid in enumerate(payload.ordered_module_ids, start=1)}
        for m in mods:
            mid = int(m["id"])
            pid = m["prerequisite_module_id"]
            if pid is not None and pos_map[int(pid)] > pos_map[mid]:
                raise BadRequestError(
                    f"Invalid module order: '{m['title']}' cannot precede its prerequisite module."
                )

        for mid, pos in pos_map.items():
            conn.execute(
                "UPDATE learning_track_modules SET module_order = ?, updated_at = ? WHERE id = ?;",
                (pos, now, mid),
            )
        conn.execute("UPDATE learning_tracks SET updated_at = ? WHERE id = ?;", (now, track_id))
        _append_audit(conn, track_id, "modules_reordered", details={"order": payload.ordered_module_ids}, now=now)
        return _hydrate_track_detail(conn, track_id)


def link_job_to_track(
    db: DatabaseManager, track_id: int, payload: TrackJobLinkCreateRequest
) -> LearningTrackDetailResponse:
    now = utc_now_iso()
    with db.transaction() as conn:
        if conn.execute("SELECT 1 FROM learning_tracks WHERE id = ?;", (track_id,)).fetchone() is None:
            raise NotFoundError(f"Learning track {track_id} was not found.")
        if conn.execute("SELECT 1 FROM jobs WHERE id = ?;", (payload.job_id,)).fetchone() is None:
            raise NotFoundError(f"Job {payload.job_id} was not found.")

        conn.execute(
            """
            INSERT OR IGNORE INTO learning_track_job_links (
                track_id, job_id, requirement_id, relevance_classification,
                relevance_reason, is_active_link, created_at
            ) VALUES (?, ?, ?, ?, ?, 1, ?);
            """,
            (
                track_id,
                payload.job_id,
                payload.requirement_id,
                payload.relevance_classification,
                clean_optional_str(payload.relevance_reason) or "Manually linked by user.",
                now,
            ),
        )
        conn.execute("UPDATE learning_tracks SET updated_at = ? WHERE id = ?;", (now, track_id))
        _append_audit(conn, track_id, "job_linked", details={"job_id": payload.job_id}, now=now)
        return _hydrate_track_detail(conn, track_id)


def unlink_job_from_track(
    db: DatabaseManager, track_id: int, job_id: int
) -> LearningTrackDetailResponse:
    """Unlink one job WITHOUT deleting or modifying shared track modules, progress, or resources."""
    now = utc_now_iso()
    with db.transaction() as conn:
        cur = conn.execute(
            "DELETE FROM learning_track_job_links WHERE track_id = ? AND job_id = ?;",
            (track_id, job_id),
        )
        if cur.rowcount == 0:
            raise NotFoundError(f"Job {job_id} is not linked to learning track {track_id}.")
        conn.execute("UPDATE learning_tracks SET updated_at = ? WHERE id = ?;", (now, track_id))
        _append_audit(conn, track_id, "job_unlinked_progress_preserved", details={"job_id": job_id}, now=now)
        return _hydrate_track_detail(conn, track_id)


def attach_free_resource_to_track(
    db: DatabaseManager, track_id: int, payload: TrackFreeResourceAttachRequest
) -> LearningTrackDetailResponse:
    """Enforce free-access policy and safe URL rules before linking any learning resource."""
    now = utc_now_iso()
    with db.connection() as conn:
        track = conn.execute("SELECT * FROM learning_tracks WHERE id = ?;", (track_id,)).fetchone()
        if track is None:
            raise NotFoundError(f"Learning track {track_id} was not found.")
        if payload.module_id is not None:
            mod = conn.execute(
                "SELECT id FROM learning_track_modules WHERE id = ? AND track_id = ?;",
                (payload.module_id, track_id),
            ).fetchone()
            if mod is None:
                raise BadRequestError(
                    f"Module {payload.module_id} does not belong to learning track {track_id}."
                )

    resource_id: int
    if payload.existing_resource_id is not None:
        with db.connection() as conn:
            res_row = conn.execute(
                "SELECT * FROM resources WHERE id = ?;", (payload.existing_resource_id,)
            ).fetchone()
            if res_row is None:
                raise NotFoundError(f"Resource {payload.existing_resource_id} was not found.")
            if str(res_row["cost_classification"]) not in _ALLOWED_FREE_COSTS:
                raise BadRequestError(
                    f"Only verified free resources are allowed in learning tracks (got cost='{res_row['cost_classification']}')."
                )
            resource_id = int(res_row["id"])
    else:
        if payload.cost_classification not in _ALLOWED_FREE_COSTS:
            raise BadRequestError(
                f"Paid, freemium, or unverified-cost courses ('{payload.cost_classification}') cannot be added to learning tracks."
            )
        if not payload.title:
            raise BadRequestError("Resource title is required when creating a new free learning resource.")
        created_res = resources_service.create_resource(
            db,
            ResourceCreateRequest(
                title=payload.title,
                resource_type=payload.resource_type,
                url=payload.url,
                cost_classification=payload.cost_classification,
                source_origin="skill_gap",
                summary=payload.summary,
                notes=payload.notes,
                skill_ids=[int(track["skill_id"])] if track["skill_id"] is not None else [],
                status="active",
            ),
        )
        resource_id = created_res.id

    with db.transaction() as conn:
        conn.execute(
            """
            INSERT INTO learning_track_resources (
                track_id, module_id, resource_id, access_verified_free, user_reviewed, usefulness_rating, notes, created_at
            ) VALUES (?, ?, ?, 1, ?, ?, ?, ?)
            ON CONFLICT(track_id, resource_id) DO UPDATE SET
                module_id = excluded.module_id,
                user_reviewed = excluded.user_reviewed,
                usefulness_rating = COALESCE(excluded.usefulness_rating, learning_track_resources.usefulness_rating),
                notes = COALESCE(excluded.notes, learning_track_resources.notes);
            """,
            (
                track_id,
                payload.module_id,
                resource_id,
                1 if payload.user_reviewed else 0,
                payload.usefulness_rating,
                clean_optional_str(payload.notes),
                now,
            ),
        )
        conn.execute("UPDATE learning_tracks SET updated_at = ? WHERE id = ?;", (now, track_id))
        _append_audit(
            conn,
            track_id,
            "free_resource_attached",
            details={"resource_id": resource_id, "module_id": payload.module_id},
            now=now,
        )
        return _hydrate_track_detail(conn, track_id)
