"""SQLite-backed CRUD service for Candidate Profile and Education records."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

from app.core.exceptions import NotFoundError
from app.db import DatabaseManager
from app.schemas.profile import (
    CandidateProfileResponse,
    CandidateProfileUpsert,
    EducationCreate,
    EducationResponse,
    EducationUpdate,
    ProfileBundleResponse,
)


def _decode_json_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        return [str(x) for x in parsed] if isinstance(parsed, list) else []
    except json.JSONDecodeError:
        return []


def _row_to_profile(row: sqlite3.Row | None) -> CandidateProfileResponse:
    if row is None:
        return CandidateProfileResponse(is_initialized=False)
    return CandidateProfileResponse(
        is_initialized=bool(row["is_initialized"]),
        full_name=row["full_name"],
        email=row["email"],
        phone=row["phone"],
        linkedin_url=row["linkedin_url"],
        github_url=row["github_url"],
        portfolio_url=row["portfolio_url"],
        current_city=row["current_city"],
        preferred_locations=_decode_json_list(row["preferred_locations_json"]),
        relocation_preference=row["relocation_preference"],
        target_roles=_decode_json_list(row["target_roles_json"]),
        career_interests=_decode_json_list(row["career_interests_json"]),
        preferred_employment_types=_decode_json_list(row["preferred_employment_types_json"]),
        availability=row["availability"],
        career_summary=row["career_summary"],
        preferred_industries=_decode_json_list(row["preferred_industries_json"]),
        graduation_year=row["graduation_year"],
        degree=row["degree"],
        branch=row["branch"],
        university=row["university"],
        cgpa=row["cgpa"],
        cgpa_scale=row["cgpa_scale"],
        active_backlogs=row["active_backlogs"],
        work_authorization=row["work_authorization"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _row_to_education(row: sqlite3.Row) -> EducationResponse:
    return EducationResponse(
        id=row["id"],
        profile_id=row["profile_id"],
        institution=row["institution"],
        degree=row["degree"],
        branch=row["branch"],
        start_year=row["start_year"],
        end_year=row["end_year"],
        status=row["status"],
        score_type=row["score_type"],
        score_value=row["score_value"],
        score_scale=row["score_scale"],
        notes=row["notes"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _ensure_profile_shell(conn: sqlite3.Connection, now_iso: str) -> None:
    conn.execute(
        """
        INSERT OR IGNORE INTO candidate_profile (
            id, is_initialized, full_name, created_at, updated_at
        ) VALUES (1, 0, '', ?, ?);
        """,
        (now_iso, now_iso),
    )


def get_profile_bundle(db: DatabaseManager) -> ProfileBundleResponse:
    """Return candidate profile (or empty uninitialized shell) and all education records."""
    with db.connection() as conn:
        profile_row = conn.execute(
            "SELECT * FROM candidate_profile WHERE id = 1;"
        ).fetchone()
        edu_rows = conn.execute(
            "SELECT * FROM education_records WHERE profile_id = 1 ORDER BY start_year DESC, id DESC;"
        ).fetchall()
    return ProfileBundleResponse(
        profile=_row_to_profile(profile_row),
        education=[_row_to_education(r) for r in edu_rows],
    )


def upsert_profile(db: DatabaseManager, payload: CandidateProfileUpsert) -> ProfileBundleResponse:
    """Create or update the candidate profile atomically."""
    now_iso = datetime.now(timezone.utc).isoformat()
    with db.transaction() as conn:
        conn.execute(
            """
            INSERT INTO candidate_profile (
                id, is_initialized, full_name, email, phone,
                linkedin_url, github_url, portfolio_url, current_city,
                preferred_locations_json, relocation_preference,
                target_roles_json, career_interests_json, preferred_employment_types_json,
                availability, career_summary, preferred_industries_json,
                graduation_year, degree, branch, university, cgpa, cgpa_scale,
                active_backlogs, work_authorization, created_at, updated_at
            ) VALUES (
                1, 1, ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?,
                ?, ?, ?,
                ?, ?, ?,
                ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?
            )
            ON CONFLICT(id) DO UPDATE SET
                is_initialized = 1,
                full_name = excluded.full_name,
                email = excluded.email,
                phone = excluded.phone,
                linkedin_url = excluded.linkedin_url,
                github_url = excluded.github_url,
                portfolio_url = excluded.portfolio_url,
                current_city = excluded.current_city,
                preferred_locations_json = excluded.preferred_locations_json,
                relocation_preference = excluded.relocation_preference,
                target_roles_json = excluded.target_roles_json,
                career_interests_json = excluded.career_interests_json,
                preferred_employment_types_json = excluded.preferred_employment_types_json,
                availability = excluded.availability,
                career_summary = excluded.career_summary,
                preferred_industries_json = excluded.preferred_industries_json,
                graduation_year = excluded.graduation_year,
                degree = excluded.degree,
                branch = excluded.branch,
                university = excluded.university,
                cgpa = excluded.cgpa,
                cgpa_scale = excluded.cgpa_scale,
                active_backlogs = excluded.active_backlogs,
                work_authorization = excluded.work_authorization,
                updated_at = excluded.updated_at;
            """,
            (
                payload.full_name,
                payload.email,
                payload.phone,
                payload.linkedin_url,
                payload.github_url,
                payload.portfolio_url,
                payload.current_city,
                json.dumps(payload.preferred_locations),
                payload.relocation_preference,
                json.dumps(payload.target_roles),
                json.dumps(payload.career_interests),
                json.dumps(payload.preferred_employment_types),
                payload.availability,
                payload.career_summary,
                json.dumps(payload.preferred_industries),
                payload.graduation_year,
                payload.degree,
                payload.branch,
                payload.university,
                payload.cgpa,
                payload.cgpa_scale,
                payload.active_backlogs,
                payload.work_authorization,
                now_iso,
                now_iso,
            ),
        )
    return get_profile_bundle(db)


def list_education(db: DatabaseManager) -> list[EducationResponse]:
    """List all education records ordered by start year descending."""
    with db.connection() as conn:
        rows = conn.execute(
            "SELECT * FROM education_records WHERE profile_id = 1 ORDER BY start_year DESC, id DESC;"
        ).fetchall()
    return [_row_to_education(r) for r in rows]


def create_education(db: DatabaseManager, payload: EducationCreate) -> EducationResponse:
    """Create a new education record linked to candidate_profile."""
    now_iso = datetime.now(timezone.utc).isoformat()
    with db.transaction() as conn:
        _ensure_profile_shell(conn, now_iso)
        cursor = conn.execute(
            """
            INSERT INTO education_records (
                profile_id, institution, degree, branch,
                start_year, end_year, status,
                score_type, score_value, score_scale, notes,
                created_at, updated_at
            ) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                payload.institution,
                payload.degree,
                payload.branch,
                payload.start_year,
                payload.end_year,
                payload.status,
                payload.score_type,
                payload.score_value,
                payload.score_scale,
                payload.notes,
                now_iso,
                now_iso,
            ),
        )
        new_id = int(cursor.lastrowid)
        row = conn.execute(
            "SELECT * FROM education_records WHERE id = ?;", (new_id,)
        ).fetchone()
    assert row is not None
    return _row_to_education(row)


def update_education(
    db: DatabaseManager,
    education_id: int,
    payload: EducationUpdate,
) -> EducationResponse:
    """Update an existing education record."""
    now_iso = datetime.now(timezone.utc).isoformat()
    with db.transaction() as conn:
        existing = conn.execute(
            "SELECT id FROM education_records WHERE id = ?;", (education_id,)
        ).fetchone()
        if existing is None:
            raise NotFoundError(f"Education record {education_id} not found.")
        conn.execute(
            """
            UPDATE education_records SET
                institution = ?,
                degree = ?,
                branch = ?,
                start_year = ?,
                end_year = ?,
                status = ?,
                score_type = ?,
                score_value = ?,
                score_scale = ?,
                notes = ?,
                updated_at = ?
            WHERE id = ?;
            """,
            (
                payload.institution,
                payload.degree,
                payload.branch,
                payload.start_year,
                payload.end_year,
                payload.status,
                payload.score_type,
                payload.score_value,
                payload.score_scale,
                payload.notes,
                now_iso,
                education_id,
            ),
        )
        row = conn.execute(
            "SELECT * FROM education_records WHERE id = ?;", (education_id,)
        ).fetchone()
    assert row is not None
    return _row_to_education(row)


def delete_education(db: DatabaseManager, education_id: int) -> None:
    """Delete an education record by ID."""
    with db.transaction() as conn:
        cursor = conn.execute(
            "DELETE FROM education_records WHERE id = ?;", (education_id,)
        )
        if cursor.rowcount == 0:
            raise NotFoundError(f"Education record {education_id} not found.")
