"""SQLite-backed Skills Matrix (L0-L5) and Verified Evidence service."""

from __future__ import annotations

import sqlite3

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.core.helpers import normalize_canonical_name, utc_now_iso
from app.db import DatabaseManager
from app.schemas.skills import (
    SkillCreate,
    SkillDetailResponse,
    SkillEvidenceCreate,
    SkillEvidenceResponse,
    SkillEvidenceUpdate,
    SkillProficiencyHistoryResponse,
    SkillResponse,
    SkillsMatrixResponse,
    SkillsSummaryResponse,
    SkillUpdate,
    VerificationStatus,
)

_PROFICIENCY_LEVELS = ("L0", "L1", "L2", "L3", "L4", "L5")


def _derive_verification_state(
    verified_count: int, user_declared_count: int
) -> VerificationStatus:
    """Compute honest overall state solely from evidence records."""
    if verified_count > 0:
        return "verified"
    if user_declared_count > 0:
        return "user_declared"
    return "unverified"


def _row_to_skill(row: sqlite3.Row) -> SkillResponse:
    verified_count = int(row["verified_evidence_count"] or 0)
    declared_count = int(row["user_declared_count"] or 0)
    unverified_count = int(row["unverified_count"] or 0)
    total_ev = int(row["evidence_count"] or 0)
    return SkillResponse(
        id=row["id"],
        canonical_name=row["canonical_name"],
        display_name=row["display_name"],
        category=row["category"],
        proficiency_level=row["proficiency_level"],
        experience_months=row["experience_months"],
        last_practiced_at=row["last_practiced_at"],
        is_core_target_skill=bool(row["is_core_target_skill"]),
        notes=row["notes"],
        verification_state=_derive_verification_state(verified_count, declared_count),
        evidence_count=total_ev,
        verified_evidence_count=verified_count,
        user_declared_count=declared_count,
        unverified_count=unverified_count,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _row_to_evidence(row: sqlite3.Row) -> SkillEvidenceResponse:
    return SkillEvidenceResponse(
        id=row["id"],
        skill_id=row["skill_id"],
        evidence_type=row["evidence_type"],
        title=row["title"],
        reference_url_or_path=row["reference_url_or_path"],
        source_excerpt=row["source_excerpt"],
        verification_status=row["verification_status"],
        evidence_date=row["evidence_date"],
        verified_at=row["verified_at"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _row_to_history(row: sqlite3.Row) -> SkillProficiencyHistoryResponse:
    return SkillProficiencyHistoryResponse(
        id=row["id"],
        skill_id=row["skill_id"],
        previous_level=row["previous_level"],
        new_level=row["new_level"],
        change_reason=row["change_reason"],
        changed_at=row["changed_at"],
    )


_SKILL_SELECT_SQL = """
    SELECT
        s.*,
        COUNT(se.id) AS evidence_count,
        SUM(CASE WHEN se.verification_status = 'verified' THEN 1 ELSE 0 END) AS verified_evidence_count,
        SUM(CASE WHEN se.verification_status = 'user_declared' THEN 1 ELSE 0 END) AS user_declared_count,
        SUM(CASE WHEN se.verification_status = 'unverified' THEN 1 ELSE 0 END) AS unverified_count
    FROM skills s
    LEFT JOIN skill_evidence se ON se.skill_id = s.id
"""


def _fetch_all_skills_raw(conn: sqlite3.Connection) -> list[SkillResponse]:
    rows = conn.execute(
        f"""
        {_SKILL_SELECT_SQL}
        GROUP BY s.id
        ORDER BY s.is_core_target_skill DESC, s.proficiency_level DESC, LOWER(s.display_name) ASC;
        """
    ).fetchall()
    return [_row_to_skill(row) for row in rows]


def _build_summary(all_skills: list[SkillResponse]) -> SkillsSummaryResponse:
    level_counts = {level: 0 for level in _PROFICIENCY_LEVELS}
    categories_set: set[str] = set()
    verified = 0
    declared = 0
    unverified = 0
    core = 0
    for skill in all_skills:
        level_counts[skill.proficiency_level] = level_counts.get(skill.proficiency_level, 0) + 1
        categories_set.add(skill.category)
        if skill.verification_state == "verified":
            verified += 1
        elif skill.verification_state == "user_declared":
            declared += 1
        else:
            unverified += 1
        if skill.is_core_target_skill:
            core += 1

    return SkillsSummaryResponse(
        total_skills=len(all_skills),
        verified_skills=verified,
        user_declared_skills=declared,
        unverified_skills=unverified,
        core_skills=core,
        categories=sorted(categories_set),
        level_counts=level_counts,
    )


def list_skills(
    db: DatabaseManager,
    *,
    category: str | None = None,
    proficiency_level: str | None = None,
    verification_state: str | None = None,
    core_only: bool = False,
    query: str | None = None,
) -> SkillsMatrixResponse:
    """List skills with optional filtering and compute aggregate summary metrics."""
    with db.connection() as conn:
        all_skills = _fetch_all_skills_raw(conn)

    summary = _build_summary(all_skills)
    filtered = all_skills
    if category:
        norm_cat = normalize_canonical_name(category).replace(" ", "_")
        filtered = [item for item in filtered if item.category == norm_cat]
    if proficiency_level:
        filtered = [item for item in filtered if item.proficiency_level == proficiency_level]
    if verification_state:
        filtered = [item for item in filtered if item.verification_state == verification_state]
    if core_only:
        filtered = [item for item in filtered if item.is_core_target_skill]
    if query and query.strip():
        needle = query.strip().lower()
        filtered = [
            item
            for item in filtered
            if needle in item.display_name.lower()
            or needle in item.category.lower()
            or (item.notes and needle in item.notes.lower())
        ]

    return SkillsMatrixResponse(skills=filtered, summary=summary)


def _fetch_skill_detail_in_conn(conn: sqlite3.Connection, skill_id: int) -> SkillDetailResponse:
    row = conn.execute(
        f"""
        {_SKILL_SELECT_SQL}
        WHERE s.id = ?
        GROUP BY s.id;
        """,
        (skill_id,),
    ).fetchone()
    if row is None:
        raise NotFoundError(f"Skill {skill_id} was not found.")
    skill = _row_to_skill(row)
    evidence_rows = conn.execute(
        "SELECT * FROM skill_evidence WHERE skill_id = ? ORDER BY verified_at DESC, id DESC;",
        (skill_id,),
    ).fetchall()
    history_rows = conn.execute(
        "SELECT * FROM skill_proficiency_history WHERE skill_id = ? ORDER BY id DESC;",
        (skill_id,),
    ).fetchall()
    return SkillDetailResponse(
        **skill.model_dump(),
        evidence=[_row_to_evidence(ev) for ev in evidence_rows],
        history=[_row_to_history(h) for h in history_rows],
    )


def get_skill_detail(db: DatabaseManager, skill_id: int) -> SkillDetailResponse:
    """Fetch a single skill with all linked evidence and proficiency audit history."""
    with db.connection() as conn:
        return _fetch_skill_detail_in_conn(conn, skill_id)


def create_skill(db: DatabaseManager, payload: SkillCreate) -> SkillDetailResponse:
    """Create a new skill after checking case-insensitive uniqueness."""
    canonical = normalize_canonical_name(payload.display_name)
    now = utc_now_iso()
    with db.transaction() as conn:
        existing = conn.execute(
            "SELECT id, display_name FROM skills WHERE canonical_name = ?;",
            (canonical,),
        ).fetchone()
        if existing is not None:
            raise ConflictError(
                f"Skill '{existing['display_name']}' already exists in your Skills Matrix.",
                details={"existing_skill_id": existing["id"], "canonical_name": canonical},
            )
        cursor = conn.execute(
            """
            INSERT INTO skills (
                canonical_name, display_name, category, proficiency_level,
                experience_months, last_practiced_at, is_core_target_skill,
                notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                canonical,
                payload.display_name,
                payload.category,
                payload.proficiency_level,
                payload.experience_months,
                payload.last_practiced_at,
                int(payload.is_core_target_skill),
                payload.notes,
                now,
                now,
            ),
        )
        skill_id = int(cursor.lastrowid)
        conn.execute(
            """
            INSERT INTO skill_proficiency_history (
                skill_id, previous_level, new_level, change_reason, changed_at
            ) VALUES (?, ?, ?, ?, ?);
            """,
            (
                skill_id,
                None,
                payload.proficiency_level,
                payload.initial_reason or "Initial skill entry",
                now,
            ),
        )
        return _fetch_skill_detail_in_conn(conn, skill_id)


def update_skill(db: DatabaseManager, skill_id: int, payload: SkillUpdate) -> SkillDetailResponse:
    """Update skill attributes and record proficiency transitions if changed."""
    updates = payload.model_dump(exclude_unset=True)
    change_reason = updates.pop("change_reason", None)
    now = utc_now_iso()

    with db.transaction() as conn:
        existing = conn.execute("SELECT * FROM skills WHERE id = ?;", (skill_id,)).fetchone()
        if existing is None:
            raise NotFoundError(f"Skill {skill_id} was not found.")

        new_display_name = updates.get("display_name", existing["display_name"])
        new_canonical = normalize_canonical_name(new_display_name)
        if new_canonical != existing["canonical_name"]:
            clash = conn.execute(
                "SELECT id, display_name FROM skills WHERE canonical_name = ? AND id != ?;",
                (new_canonical, skill_id),
            ).fetchone()
            if clash is not None:
                raise ConflictError(
                    f"Another skill '{clash['display_name']}' already uses that canonical name.",
                    details={"existing_skill_id": clash["id"], "canonical_name": new_canonical},
                )

        new_prof = updates.get("proficiency_level", existing["proficiency_level"])
        conn.execute(
            """
            UPDATE skills
            SET canonical_name = ?,
                display_name = ?,
                category = ?,
                proficiency_level = ?,
                experience_months = ?,
                last_practiced_at = ?,
                is_core_target_skill = ?,
                notes = ?,
                updated_at = ?
            WHERE id = ?;
            """,
            (
                new_canonical,
                new_display_name,
                updates.get("category", existing["category"]),
                new_prof,
                updates["experience_months"]
                if "experience_months" in updates
                else existing["experience_months"],
                updates["last_practiced_at"]
                if "last_practiced_at" in updates
                else existing["last_practiced_at"],
                int(
                    updates["is_core_target_skill"]
                    if "is_core_target_skill" in updates
                    else bool(existing["is_core_target_skill"])
                ),
                updates["notes"] if "notes" in updates else existing["notes"],
                now,
                skill_id,
            ),
        )

        if new_prof != existing["proficiency_level"]:
            conn.execute(
                """
                INSERT INTO skill_proficiency_history (
                    skill_id, previous_level, new_level, change_reason, changed_at
                ) VALUES (?, ?, ?, ?, ?);
                """,
                (
                    skill_id,
                    existing["proficiency_level"],
                    new_prof,
                    change_reason or "Manual proficiency update",
                    now,
                ),
            )

        return _fetch_skill_detail_in_conn(conn, skill_id)


def delete_skill(db: DatabaseManager, skill_id: int) -> None:
    """Delete a skill and cascade-remove its evidence and proficiency history."""
    with db.transaction() as conn:
        cursor = conn.execute("DELETE FROM skills WHERE id = ?;", (skill_id,))
        if cursor.rowcount == 0:
            raise NotFoundError(f"Skill {skill_id} was not found.")


def add_skill_evidence(
    db: DatabaseManager, skill_id: int, payload: SkillEvidenceCreate
) -> SkillDetailResponse:
    """Attach concrete evidence to an existing skill."""
    now = utc_now_iso()
    verified_at = now if payload.verification_status == "verified" else None
    with db.transaction() as conn:
        skill = conn.execute("SELECT id FROM skills WHERE id = ?;", (skill_id,)).fetchone()
        if skill is None:
            raise NotFoundError(f"Skill {skill_id} was not found.")
        conn.execute(
            """
            INSERT INTO skill_evidence (
                skill_id, evidence_type, title, reference_url_or_path,
                source_excerpt, verification_status, evidence_date,
                verified_at, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                skill_id,
                payload.evidence_type,
                payload.title,
                payload.reference_url_or_path,
                payload.source_excerpt,
                payload.verification_status,
                payload.evidence_date,
                verified_at,
                now,
                now,
            ),
        )
        conn.execute("UPDATE skills SET updated_at = ? WHERE id = ?;", (now, skill_id))
        return _fetch_skill_detail_in_conn(conn, skill_id)


def update_skill_evidence(
    db: DatabaseManager,
    skill_id: int,
    evidence_id: int,
    payload: SkillEvidenceUpdate,
) -> SkillDetailResponse:
    """Update an existing evidence link while preserving verified-backing integrity."""
    updates = payload.model_dump(exclude_unset=True)
    now = utc_now_iso()
    with db.transaction() as conn:
        existing = conn.execute(
            "SELECT * FROM skill_evidence WHERE id = ? AND skill_id = ?;",
            (evidence_id, skill_id),
        ).fetchone()
        if existing is None:
            raise NotFoundError(
                f"Evidence record {evidence_id} was not found for skill {skill_id}."
            )

        new_status = updates.get("verification_status", existing["verification_status"])
        new_ref = (
            updates["reference_url_or_path"]
            if "reference_url_or_path" in updates
            else existing["reference_url_or_path"]
        )
        new_excerpt = (
            updates["source_excerpt"]
            if "source_excerpt" in updates
            else existing["source_excerpt"]
        )
        if new_status == "verified" and not (new_ref or new_excerpt):
            raise BadRequestError(
                "Verified evidence requires either reference_url_or_path or source_excerpt."
            )

        verified_at = existing["verified_at"]
        if new_status == "verified" and not verified_at:
            verified_at = now
        elif new_status != "verified":
            verified_at = None

        conn.execute(
            """
            UPDATE skill_evidence
            SET evidence_type = ?,
                title = ?,
                reference_url_or_path = ?,
                source_excerpt = ?,
                verification_status = ?,
                evidence_date = ?,
                verified_at = ?,
                updated_at = ?
            WHERE id = ? AND skill_id = ?;
            """,
            (
                updates.get("evidence_type", existing["evidence_type"]),
                updates.get("title", existing["title"]),
                new_ref,
                new_excerpt,
                new_status,
                updates["evidence_date"]
                if "evidence_date" in updates
                else existing["evidence_date"],
                verified_at,
                now,
                evidence_id,
                skill_id,
            ),
        )
        conn.execute("UPDATE skills SET updated_at = ? WHERE id = ?;", (now, skill_id))
        return _fetch_skill_detail_in_conn(conn, skill_id)


def delete_skill_evidence(
    db: DatabaseManager, skill_id: int, evidence_id: int
) -> SkillDetailResponse:
    """Remove an evidence item from a skill and return updated detail."""
    now = utc_now_iso()
    with db.transaction() as conn:
        cursor = conn.execute(
            "DELETE FROM skill_evidence WHERE id = ? AND skill_id = ?;",
            (evidence_id, skill_id),
        )
        if cursor.rowcount == 0:
            raise NotFoundError(
                f"Evidence record {evidence_id} was not found for skill {skill_id}."
            )
        conn.execute("UPDATE skills SET updated_at = ? WHERE id = ?;", (now, skill_id))
        return _fetch_skill_detail_in_conn(conn, skill_id)
