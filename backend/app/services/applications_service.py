"""SQLite-backed 16-State Application Lifecycle Service with Immutable Events."""

from __future__ import annotations

import json
import sqlite3

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.core.helpers import sort_and_paginate_items, utc_now_iso
from app.db import DatabaseManager
from app.schemas.applications import (
    ApplicationCreate,
    ApplicationDetailResponse,
    ApplicationEventCreateRequest,
    ApplicationEventResponse,
    ApplicationResponse,
    ApplicationStateSpecResponse,
    ApplicationTransitionRequest,
    ApplicationUpdate,
)
from app.schemas.search import PaginatedResponse
from app.services.application_states import (
    ApplicationState,
    CANONICAL_APPLICATION_STATES,
    STATE_MAP,
)


def list_canonical_states() -> list[ApplicationStateSpecResponse]:
    """Return full 16 canonical lifecycle states and permitted transition graph."""
    return [
        ApplicationStateSpecResponse(
            id=spec.id,
            label=spec.label,
            description=spec.description,
            is_terminal=spec.is_terminal,
            stage_group=spec.stage_group,
            allowed_transitions=list(spec.allowed_transitions),
        )
        for spec in CANONICAL_APPLICATION_STATES
    ]


def _decode_metadata(raw: str | None) -> dict:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def _row_to_event(row: sqlite3.Row) -> ApplicationEventResponse:
    return ApplicationEventResponse(
        id=row["id"],
        application_id=row["application_id"],
        previous_state=row["previous_state"],
        new_state=row["new_state"],
        event_type=row["event_type"],
        occurred_at=row["occurred_at"],
        actor=row["actor"],
        notes=row["notes"],
        metadata=_decode_metadata(row["metadata_json"]),
    )


def _row_to_application(row: sqlite3.Row) -> ApplicationResponse:
    state_id: ApplicationState = row["current_status"]
    spec = STATE_MAP[state_id]
    return ApplicationResponse(
        id=row["id"],
        job_id=row["job_id"],
        company_id=row["company_id"],
        attempt_number=row["attempt_number"],
        job_title_snapshot=row["job_title_snapshot"],
        company_name_snapshot=row["company_name_snapshot"],
        application_date=row["application_date"],
        applied_at=row["applied_at"],
        application_url=row["application_url"],
        current_status=state_id,
        status_label=spec.label,
        is_terminal=spec.is_terminal,
        allowed_transitions=list(spec.allowed_transitions),
        outcome_disposition=row["outcome_disposition"],
        attention_flag=row["attention_flag"],
        resume_version_ref=row["resume_version_ref"],
        cover_letter_ref=row["cover_letter_ref"],
        application_source=row["application_source"],
        referral_details=row["referral_details"],
        recruiter_contact=row["recruiter_contact"],
        assessment_deadline_at=row["assessment_deadline_at"],
        interview_date_at=row["interview_date_at"],
        last_activity_at=row["last_activity_at"],
        next_action=row["next_action"],
        notes=row["notes"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _fetch_application_detail_in_conn(
    conn: sqlite3.Connection, application_id: int
) -> ApplicationDetailResponse:
    row = conn.execute(
        "SELECT * FROM applications WHERE id = ?;", (application_id,)
    ).fetchone()
    if row is None:
        raise NotFoundError(f"Application {application_id} was not found.")
    ev_rows = conn.execute(
        "SELECT * FROM application_events WHERE application_id = ? ORDER BY id DESC;",
        (application_id,),
    ).fetchall()
    events = [_row_to_event(e) for e in ev_rows]
    latest_event_state = events[0].new_state if events else None
    history_consistent = bool(events and latest_event_state == row["current_status"])
    base = _row_to_application(row)
    return ApplicationDetailResponse(
        **base.model_dump(),
        events=events,
        history_consistent=history_consistent,
    )


def create_application(
    db: DatabaseManager, payload: ApplicationCreate
) -> ApplicationDetailResponse:
    """Create an application explicitly from a saved job and append 'created' event atomically."""
    now = utc_now_iso()
    today_str = now[:10]

    with db.transaction() as conn:
        job_row = conn.execute("SELECT * FROM jobs WHERE id = ?;", (payload.job_id,)).fetchone()
        if job_row is None:
            raise NotFoundError(f"Job {payload.job_id} was not found.")

        existing = conn.execute(
            "SELECT id, attempt_number, current_status FROM applications WHERE job_id = ? ORDER BY attempt_number DESC;",
            (payload.job_id,),
        ).fetchall()
        if existing and not payload.allow_new_attempt:
            latest = existing[0]
            raise ConflictError(
                f"An application attempt (#{latest['id']}, status: {latest['current_status']}) already exists for job {payload.job_id}. Pass allow_new_attempt=True to create a new attempt.",
                details={
                    "existing_application_id": latest["id"],
                    "current_status": latest["current_status"],
                },
            )
        next_attempt = int(existing[0]["attempt_number"]) + 1 if existing else 1
        applied_at = now if payload.initial_status == "applied" else None
        app_date = (
            payload.application_date
            or (today_str if payload.initial_status == "applied" else None)
        )

        cursor = conn.execute(
            """
            INSERT INTO applications (
                job_id, company_id, attempt_number,
                job_title_snapshot, company_name_snapshot,
                application_date, applied_at, application_url,
                current_status, outcome_disposition, attention_flag,
                resume_version_ref, cover_letter_ref, application_source,
                referral_details, recruiter_contact, assessment_deadline_at,
                interview_date_at, last_activity_at, next_action, notes,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'none', 'none', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                job_row["id"],
                job_row["company_id"],
                next_attempt,
                job_row["title"],
                job_row["company_name"],
                app_date,
                applied_at,
                payload.application_url or job_row["canonical_url"],
                payload.initial_status,
                payload.resume_version_ref,
                payload.cover_letter_ref,
                payload.application_source or job_row["import_method"],
                payload.referral_details,
                payload.recruiter_contact,
                payload.assessment_deadline_at,
                payload.interview_date_at,
                now,
                payload.next_action,
                payload.notes,
                now,
                now,
            ),
        )
        app_id = int(cursor.lastrowid)

        conn.execute(
            """
            INSERT INTO application_events (
                application_id, previous_state, new_state, event_type,
                occurred_at, actor, notes, metadata_json
            ) VALUES (?, ?, ?, 'created', ?, 'user', ?, ?);
            """,
            (
                app_id,
                None,
                payload.initial_status,
                now,
                payload.notes or f"Application attempt #{next_attempt} created in {payload.initial_status}.",
                json.dumps({"attempt_number": next_attempt}),
            ),
        )
        return _fetch_application_detail_in_conn(conn, app_id)


_APP_SORT_KEYS = {
    "last_activity_at": lambda a: a.last_activity_at,
    "application_date": lambda a: a.application_date or a.created_at[:10],
    "company_name": lambda a: a.company_name_snapshot.lower(),
    "job_title": lambda a: a.job_title_snapshot.lower(),
    "current_status": lambda a: a.current_status,
    "created_at": lambda a: a.created_at,
    "id": lambda a: a.id,
}


def browse_applications(
    db: DatabaseManager,
    *,
    status_filter: ApplicationState | None = None,
    job_id: int | None = None,
    company_id: int | None = None,
    company_q: str | None = None,
    title_q: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    query: str | None = None,
    has_next_action: bool | None = None,
    outcome_disposition: str | None = None,
    sort_by: str = "last_activity_at",
    sort_order: str = "desc",
    limit: int | None = 20,
    offset: int = 0,
) -> PaginatedResponse[ApplicationResponse]:
    """Filter, allowlist-sort, and paginate tracked applications."""
    with db.connection() as conn:
        rows = conn.execute(
            "SELECT * FROM applications ORDER BY last_activity_at DESC, id DESC;"
        ).fetchall()
    apps = [_row_to_application(r) for r in rows]

    if status_filter:
        apps = [a for a in apps if a.current_status == status_filter]
    if job_id is not None:
        apps = [a for a in apps if a.job_id == job_id]
    if company_id is not None:
        apps = [a for a in apps if a.company_id == company_id]
    if company_q and company_q.strip():
        needle = company_q.strip().lower()
        apps = [a for a in apps if needle in a.company_name_snapshot.lower()]
    if title_q and title_q.strip():
        needle = title_q.strip().lower()
        apps = [a for a in apps if needle in a.job_title_snapshot.lower()]
    if has_next_action is True:
        apps = [a for a in apps if bool(a.next_action and a.next_action.strip())]
    elif has_next_action is False:
        apps = [a for a in apps if not (a.next_action and a.next_action.strip())]
    if outcome_disposition:
        apps = [a for a in apps if a.outcome_disposition == outcome_disposition]
    if query and query.strip():
        needle = query.strip().lower()
        apps = [
            a
            for a in apps
            if needle in a.job_title_snapshot.lower()
            or needle in a.company_name_snapshot.lower()
            or (a.next_action and needle in a.next_action.lower())
            or (a.notes and needle in a.notes.lower())
        ]
    if date_from:
        apps = [a for a in apps if (a.application_date or a.created_at[:10]) >= date_from]
    if date_to:
        apps = [a for a in apps if (a.application_date or a.created_at[:10]) <= date_to]

    sliced, total = sort_and_paginate_items(
        apps,
        sort_by=sort_by,
        sort_order=sort_order,
        key_builders=_APP_SORT_KEYS,
        limit=limit,
        offset=offset,
    )
    page_size = limit or max(1, total)
    page = (offset // page_size) + 1 if page_size > 0 else 1
    return PaginatedResponse[ApplicationResponse](
        items=sliced,
        total=total,
        limit=limit or total,
        offset=offset,
        page=page,
        page_size=page_size,
        sort_by=sort_by,
        sort_order=sort_order,  # type: ignore[arg-type]
    )


def list_applications(
    db: DatabaseManager,
    *,
    status_filter: ApplicationState | None = None,
    job_id: int | None = None,
    company_id: int | None = None,
    company_q: str | None = None,
    title_q: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    query: str | None = None,
    has_next_action: bool | None = None,
    outcome_disposition: str | None = None,
    sort_by: str = "last_activity_at",
    sort_order: str = "desc",
) -> list[ApplicationResponse]:
    """List applications ordered by validated allowlisted field with flexible filters."""
    return browse_applications(
        db,
        status_filter=status_filter,
        job_id=job_id,
        company_id=company_id,
        company_q=company_q,
        title_q=title_q,
        date_from=date_from,
        date_to=date_to,
        query=query,
        has_next_action=has_next_action,
        outcome_disposition=outcome_disposition,
        sort_by=sort_by,
        sort_order=sort_order,
        limit=None,
        offset=0,
    ).items


def get_application_detail(
    db: DatabaseManager, application_id: int
) -> ApplicationDetailResponse:
    """Fetch application details and chronological immutable event history."""
    with db.connection() as conn:
        return _fetch_application_detail_in_conn(conn, application_id)


def transition_application_state(
    db: DatabaseManager,
    application_id: int,
    payload: ApplicationTransitionRequest,
) -> ApplicationDetailResponse:
    """Validate transition against canonical 16-state graph and append event atomically."""
    now = utc_now_iso()
    with db.transaction() as conn:
        row = conn.execute(
            "SELECT * FROM applications WHERE id = ?;", (application_id,)
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Application {application_id} was not found.")

        current_state: ApplicationState = row["current_status"]
        target_state: ApplicationState = payload.to_status
        spec = STATE_MAP[current_state]

        if current_state == target_state:
            raise BadRequestError(
                f"Application is already in '{spec.label}' state; append a note/event instead of a redundant status transition.",
                details={
                    "current_status": current_state,
                    "allowed_transitions": list(spec.allowed_transitions),
                },
            )

        if target_state not in spec.allowed_transitions:
            raise BadRequestError(
                f"Invalid state transition from '{current_state}' to '{target_state}'. Allowed transitions from '{current_state}': {list(spec.allowed_transitions) or ['none (terminal state)']}.",
                details={
                    "current_status": current_state,
                    "attempted_status": target_state,
                    "is_terminal": spec.is_terminal,
                    "allowed_transitions": list(spec.allowed_transitions),
                },
            )

        new_applied_at = row["applied_at"]
        new_app_date = payload.application_date or row["application_date"]
        if target_state == "applied":
            if not new_applied_at:
                new_applied_at = now
            if not new_app_date:
                new_app_date = now[:10]

        new_disposition = row["outcome_disposition"]
        if target_state == "offer" and new_disposition == "none":
            new_disposition = "offer_pending"

        new_next_action = (
            payload.next_action if payload.next_action is not None else row["next_action"]
        )

        # Update current state AND insert immutable transition event in SAME transaction
        conn.execute(
            """
            UPDATE applications
            SET current_status = ?,
                applied_at = ?,
                application_date = ?,
                outcome_disposition = ?,
                next_action = ?,
                last_activity_at = ?,
                updated_at = ?
            WHERE id = ?;
            """,
            (
                target_state,
                new_applied_at,
                new_app_date,
                new_disposition,
                new_next_action,
                now,
                now,
                application_id,
            ),
        )
        conn.execute(
            """
            INSERT INTO application_events (
                application_id, previous_state, new_state, event_type,
                occurred_at, actor, notes, metadata_json
            ) VALUES (?, ?, ?, 'state_transition', ?, ?, ?, ?);
            """,
            (
                application_id,
                current_state,
                target_state,
                now,
                payload.actor,
                payload.notes
                or f"Transitioned from {STATE_MAP[current_state].label} to {STATE_MAP[target_state].label}.",
                json.dumps(payload.metadata),
            ),
        )

        # Non-destructively flag older active stage reminders when application moves/closes.
        has_followups_table = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='follow_ups';"
        ).fetchone()
        if has_followups_table is not None:
            target_spec = STATE_MAP[target_state]
            if target_spec.is_terminal:
                reason = (
                    f"Application reached terminal state ({target_spec.label}) — review, complete, or dismiss."
                )
                conn.execute(
                    """
                    UPDATE follow_ups
                    SET stale_flag = 1,
                        stale_reason = ?,
                        updated_at = ?
                    WHERE application_id = ?
                      AND base_status IN ('open', 'snoozed')
                      AND stale_flag = 0;
                    """,
                    (reason, now, application_id),
                )
            else:
                reason = (
                    f"Application moved from {STATE_MAP[current_state].label} to {target_spec.label} — review or dismiss."
                )
                conn.execute(
                    """
                    UPDATE follow_ups
                    SET stale_flag = 1,
                        stale_reason = ?,
                        updated_at = ?
                    WHERE application_id = ?
                      AND base_status IN ('open', 'snoozed')
                      AND stale_flag = 0
                      AND reminder_type IN ('application_follow_up', 'assessment_deadline', 'interview_prep');
                    """,
                    (reason, now, application_id),
                )

        return _fetch_application_detail_in_conn(conn, application_id)


def append_application_event(
    db: DatabaseManager,
    application_id: int,
    payload: ApplicationEventCreateRequest,
) -> ApplicationDetailResponse:
    """Append an immutable note, correction, interview, outreach, or offer-decision event."""
    now = utc_now_iso()
    with db.transaction() as conn:
        row = conn.execute(
            "SELECT * FROM applications WHERE id = ?;", (application_id,)
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Application {application_id} was not found.")

        current_state: ApplicationState = row["current_status"]
        new_disposition = row["outcome_disposition"]
        if payload.outcome_disposition is not None:
            if current_state != "offer":
                raise BadRequestError(
                    "outcome_disposition ('offer_accepted'/'offer_declined') can only be set once application is in 'offer' state."
                )
            if new_disposition == "offer_accepted" and payload.outcome_disposition != "offer_accepted":
                raise BadRequestError(
                    "An accepted offer disposition cannot silently revert; append a correction event instead."
                )
            new_disposition = payload.outcome_disposition

        conn.execute(
            """
            UPDATE applications
            SET outcome_disposition = ?,
                last_activity_at = ?,
                updated_at = ?
            WHERE id = ?;
            """,
            (new_disposition, now, now, application_id),
        )
        conn.execute(
            """
            INSERT INTO application_events (
                application_id, previous_state, new_state, event_type,
                occurred_at, actor, notes, metadata_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                application_id,
                current_state,
                current_state,
                payload.event_type,
                now,
                payload.actor,
                payload.notes,
                json.dumps(payload.metadata),
            ),
        )
        return _fetch_application_detail_in_conn(conn, application_id)


def update_application(
    db: DatabaseManager, application_id: int, payload: ApplicationUpdate
) -> ApplicationDetailResponse:
    """Update mutable operational fields on an application cleanly."""
    updates = payload.model_dump(exclude_unset=True)
    now = utc_now_iso()
    with db.transaction() as conn:
        existing = conn.execute(
            "SELECT * FROM applications WHERE id = ?;", (application_id,)
        ).fetchone()
        if existing is None:
            raise NotFoundError(f"Application {application_id} was not found.")

        new_disposition = updates.get("outcome_disposition", existing["outcome_disposition"])
        if (
            "outcome_disposition" in updates
            and updates["outcome_disposition"] != existing["outcome_disposition"]
        ):
            if existing["current_status"] != "offer" and updates["outcome_disposition"] != "none":
                raise BadRequestError(
                    "outcome_disposition requires the application to be in 'offer' state."
                )
            if (
                existing["outcome_disposition"] == "offer_accepted"
                and updates["outcome_disposition"] != "offer_accepted"
            ):
                raise BadRequestError(
                    "An accepted offer cannot be modified via PATCH; record a correction event instead."
                )

        conn.execute(
            """
            UPDATE applications
            SET application_date = ?,
                application_url = ?,
                outcome_disposition = ?,
                attention_flag = ?,
                resume_version_ref = ?,
                cover_letter_ref = ?,
                application_source = ?,
                referral_details = ?,
                recruiter_contact = ?,
                assessment_deadline_at = ?,
                interview_date_at = ?,
                next_action = ?,
                notes = ?,
                last_activity_at = ?,
                updated_at = ?
            WHERE id = ?;
            """,
            (
                updates["application_date"]
                if "application_date" in updates
                else existing["application_date"],
                updates["application_url"]
                if "application_url" in updates
                else existing["application_url"],
                new_disposition,
                updates.get("attention_flag", existing["attention_flag"]),
                updates["resume_version_ref"]
                if "resume_version_ref" in updates
                else existing["resume_version_ref"],
                updates["cover_letter_ref"]
                if "cover_letter_ref" in updates
                else existing["cover_letter_ref"],
                updates["application_source"]
                if "application_source" in updates
                else existing["application_source"],
                updates["referral_details"]
                if "referral_details" in updates
                else existing["referral_details"],
                updates["recruiter_contact"]
                if "recruiter_contact" in updates
                else existing["recruiter_contact"],
                updates["assessment_deadline_at"]
                if "assessment_deadline_at" in updates
                else existing["assessment_deadline_at"],
                updates["interview_date_at"]
                if "interview_date_at" in updates
                else existing["interview_date_at"],
                updates["next_action"] if "next_action" in updates else existing["next_action"],
                updates["notes"] if "notes" in updates else existing["notes"],
                now,
                now,
                application_id,
            ),
        )
        return _fetch_application_detail_in_conn(conn, application_id)


def list_application_events(
    db: DatabaseManager, application_id: int
) -> list[ApplicationEventResponse]:
    """Return chronological immutable application events (newest first)."""
    return get_application_detail(db, application_id).events
