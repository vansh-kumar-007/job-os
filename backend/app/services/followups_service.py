"""Timezone-aware follow-up date management, reminders, and action queue service (P2.09)."""

from __future__ import annotations

from datetime import date, datetime, timedelta
import sqlite3

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.core.helpers import sort_and_paginate_items, today_in_timezone, utc_now_iso
from app.db import DatabaseManager
from app.schemas.followups import (
    ApplicationActionSummary,
    DashboardActionQueueResponse,
    FollowUpApplySuggestionRequest,
    FollowUpCreate,
    FollowUpResponse,
    FollowUpSnoozeRequest,
    FollowUpSuggestionItem,
    FollowUpSuggestionsResponse,
    FollowUpUpdate,
    QueueCounts,
    ReminderBucket,
)
from app.schemas.search import PaginatedResponse
from app.services.application_states import STATE_MAP
from app.services.settings_service import load_preferences

_DO_NOT_FOLLOW_UP_PHRASES = (
    "no follow-up",
    "no follow up",
    "do not follow up",
    "do not follow-up",
    "do not contact",
    "no unsolicited",
)


def _compute_bucket_and_delta(
    row: sqlite3.Row, today_local: date
) -> tuple[ReminderBucket, str, int]:
    """Compute reminder bucket and integer day offset using user's local calendar date."""
    base_status = row["base_status"]
    due_date = str(row["due_date"])
    snoozed_until = str(row["snoozed_until"]) if row["snoozed_until"] else None
    effective_date_str = snoozed_until if (base_status == "snoozed" and snoozed_until) else due_date
    effective_date = date.fromisoformat(effective_date_str)
    delta = (effective_date - today_local).days

    if base_status == "completed":
        return "completed", effective_date_str, delta
    if base_status == "dismissed":
        return "dismissed", effective_date_str, delta
    if base_status == "snoozed":
        if delta > 0:
            return "snoozed", effective_date_str, delta
        if delta == 0:
            return "due_today", effective_date_str, delta
        return "overdue", effective_date_str, delta

    # Open reminder
    if delta < 0:
        return "overdue", effective_date_str, delta
    if delta == 0:
        return "due_today", effective_date_str, delta
    return "upcoming", effective_date_str, delta


def _row_to_followup(row: sqlite3.Row, today_local: date) -> FollowUpResponse:
    bucket, effective_date, delta = _compute_bucket_and_delta(row, today_local)
    keys = set(row.keys())
    return FollowUpResponse(
        id=int(row["id"]),
        application_id=int(row["application_id"]) if row["application_id"] is not None else None,
        company_id=int(row["company_id"]) if row["company_id"] is not None else None,
        contact_id=int(row["contact_id"]) if ("contact_id" in keys and row["contact_id"] is not None) else None,
        job_title_snapshot=row["job_title_snapshot"],
        company_name_snapshot=row["resolved_company_name"],
        application_status=row["application_status"],
        contact_name=row["resolved_contact_name"] if "resolved_contact_name" in keys else row["contact_name"],
        title=row["title"],
        description=row["description"],
        due_date=row["due_date"],
        due_time=row["due_time"],
        effective_due_date=effective_date,
        reminder_type=row["reminder_type"],
        priority=row["priority"],
        base_status=row["base_status"],
        display_bucket=bucket,
        days_delta=delta,
        snoozed_until=row["snoozed_until"],
        source_event_id=int(row["source_event_id"]) if row["source_event_id"] is not None else None,
        dedup_key=row["dedup_key"],
        stale_flag=bool(row["stale_flag"]),
        stale_reason=row["stale_reason"],
        completed_at=row["completed_at"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


_BASE_SELECT = """
SELECT
    f.*,
    a.job_title_snapshot AS job_title_snapshot,
    a.current_status AS application_status,
    COALESCE(c.name, a.company_name_snapshot) AS resolved_company_name,
    COALESCE(co.full_name, f.contact_name) AS resolved_contact_name
FROM follow_ups f
LEFT JOIN applications a ON a.id = f.application_id
LEFT JOIN companies c ON c.id = f.company_id
LEFT JOIN contacts co ON co.id = f.contact_id
"""


def sync_contact_next_followup_in_conn(conn: sqlite3.Connection, contact_id: int | None) -> None:
    """Keep contacts.next_follow_up_date aligned with nearest active reminder in follow_ups."""
    if contact_id is None:
        return
    row = conn.execute(
        """
        SELECT MIN(
            CASE
                WHEN base_status = 'snoozed' AND snoozed_until IS NOT NULL THEN snoozed_until
                ELSE due_date
            END
        ) AS next_due
        FROM follow_ups
        WHERE contact_id = ? AND base_status IN ('open', 'snoozed');
        """,
        (contact_id,),
    ).fetchone()
    next_due = row["next_due"] if row else None
    conn.execute(
        "UPDATE contacts SET next_follow_up_date = ?, updated_at = ? WHERE id = ?;",
        (next_due, utc_now_iso(), contact_id),
    )


def _fetch_row_by_id(conn: sqlite3.Connection, follow_up_id: int) -> sqlite3.Row:
    row = conn.execute(f"{_BASE_SELECT} WHERE f.id = ?;", (follow_up_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"Follow-up reminder {follow_up_id} was not found.")
    return row


def _check_duplicate_active(
    conn: sqlite3.Connection,
    *,
    application_id: int | None,
    company_id: int | None,
    title: str,
    due_date: str,
    dedup_key: str | None,
    exclude_id: int | None = None,
) -> None:
    if dedup_key:
        existing_key = conn.execute(
            """
            SELECT id FROM follow_ups
            WHERE dedup_key = ?
              AND base_status IN ('open', 'snoozed')
              AND (? IS NULL OR id != ?);
            """,
            (dedup_key, exclude_id, exclude_id),
        ).fetchone()
        if existing_key is not None:
            raise ConflictError(
                f"Active reminder already exists for key '{dedup_key}' (ID #{existing_key['id']})."
            )

    existing_manual = conn.execute(
        """
        SELECT id FROM follow_ups
        WHERE COALESCE(application_id, -1) = COALESCE(?, -1)
          AND COALESCE(company_id, -1) = COALESCE(?, -1)
          AND LOWER(TRIM(title)) = LOWER(TRIM(?))
          AND due_date = ?
          AND base_status IN ('open', 'snoozed')
          AND (? IS NULL OR id != ?);
        """,
        (application_id, company_id, title, due_date, exclude_id, exclude_id),
    ).fetchone()
    if existing_manual is not None:
        raise ConflictError(
            f"An active reminder '{title}' for {due_date} already exists (ID #{existing_manual['id']}). Edit or snooze it instead."
        )


def create_follow_up(
    db: DatabaseManager,
    payload: FollowUpCreate,
    *,
    now_utc: datetime | None = None,
) -> FollowUpResponse:
    """Create a follow-up reminder cleanly linked to application/company with duplicate protection."""
    prefs = load_preferences(db)
    today_local = today_in_timezone(prefs.timezone, now_utc)
    now = utc_now_iso()

    with db.transaction() as conn:
        resolved_company_id = payload.company_id
        resolved_contact_name = payload.contact_name
        if payload.contact_id is not None:
            co_row = conn.execute(
                "SELECT id, full_name, primary_company_id, do_not_contact, relationship_status FROM contacts WHERE id = ?;",
                (payload.contact_id,),
            ).fetchone()
            if co_row is None:
                raise NotFoundError(f"Contact {payload.contact_id} was not found.")
            if co_row["do_not_contact"] or co_row["relationship_status"] == "do_not_contact":
                raise ConflictError(
                    f"Contact '{co_row['full_name']}' is marked Do Not Contact; remove DNC flag before scheduling follow-ups."
                )
            if resolved_contact_name is None:
                resolved_contact_name = co_row["full_name"]
            if resolved_company_id is None and co_row["primary_company_id"] is not None:
                resolved_company_id = int(co_row["primary_company_id"])

        if payload.application_id is not None:
            app_row = conn.execute(
                "SELECT id, company_id FROM applications WHERE id = ?;",
                (payload.application_id,),
            ).fetchone()
            if app_row is None:
                raise NotFoundError(f"Application {payload.application_id} was not found.")
            if resolved_company_id is None and app_row["company_id"] is not None:
                resolved_company_id = int(app_row["company_id"])

        if resolved_company_id is not None:
            comp_row = conn.execute(
                "SELECT id FROM companies WHERE id = ?;", (resolved_company_id,)
            ).fetchone()
            if comp_row is None:
                raise NotFoundError(f"Company {resolved_company_id} was not found.")

        if payload.source_event_id is not None:
            ev_row = conn.execute(
                "SELECT id FROM application_events WHERE id = ?;",
                (payload.source_event_id,),
            ).fetchone()
            if ev_row is None:
                raise NotFoundError(
                    f"Application event {payload.source_event_id} was not found."
                )

        _check_duplicate_active(
            conn,
            application_id=payload.application_id,
            company_id=resolved_company_id,
            title=payload.title,
            due_date=payload.due_date,
            dedup_key=payload.dedup_key,
        )

        cursor = conn.execute(
            """
            INSERT INTO follow_ups (
                application_id, company_id, contact_id, contact_name, title, description,
                due_date, due_time, reminder_type, priority, base_status,
                snoozed_until, source_event_id, dedup_key, stale_flag,
                stale_reason, completed_at, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', NULL, ?, ?, 0, NULL, NULL, ?, ?);
            """,
            (
                payload.application_id,
                resolved_company_id,
                payload.contact_id,
                resolved_contact_name,
                payload.title,
                payload.description,
                payload.due_date,
                payload.due_time,
                payload.reminder_type,
                payload.priority,
                payload.source_event_id,
                payload.dedup_key,
                now,
                now,
            ),
        )
        new_id = int(cursor.lastrowid)
        sync_contact_next_followup_in_conn(conn, payload.contact_id)
        row = _fetch_row_by_id(conn, new_id)
        return _row_to_followup(row, today_local)


_FU_PRIO_RANK = {"high": 0, "medium": 1, "low": 2}

_FU_SORT_KEYS = {
    "due_date": lambda f: (f.effective_due_date, _FU_PRIO_RANK.get(f.priority, 9)),
    "priority": lambda f: (_FU_PRIO_RANK.get(f.priority, 9), f.effective_due_date),
    "created_at": lambda f: f.created_at,
    "title": lambda f: f.title.lower(),
    "id": lambda f: f.id,
}


def browse_follow_ups(
    db: DatabaseManager,
    *,
    bucket: str | None = None,
    application_id: int | None = None,
    company_id: int | None = None,
    contact_id: int | None = None,
    priority: str | None = None,
    stale_only: bool = False,
    q: str | None = None,
    sort_by: str = "due_date",
    sort_order: str = "asc",
    limit: int | None = 20,
    offset: int = 0,
    now_utc: datetime | None = None,
) -> PaginatedResponse[FollowUpResponse]:
    """Filter, allowlist-sort, and paginate follow-up reminders."""
    prefs = load_preferences(db)
    today_local = today_in_timezone(prefs.timezone, now_utc)
    conditions: list[str] = []
    params: list[object] = []
    if application_id is not None:
        conditions.append("f.application_id = ?")
        params.append(application_id)
    if company_id is not None:
        conditions.append("f.company_id = ?")
        params.append(company_id)
    if contact_id is not None:
        conditions.append("f.contact_id = ?")
        params.append(contact_id)
    if priority:
        conditions.append("f.priority = ?")
        params.append(priority)
    if stale_only:
        conditions.append("f.stale_flag = 1")

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    with db.connection() as conn:
        rows = conn.execute(
            f"""
            {_BASE_SELECT}
            {where_sql}
            ORDER BY f.id DESC;
            """,
            params,
        ).fetchall()

    items = [_row_to_followup(r, today_local) for r in rows]
    if bucket == "active":
        items = [i for i in items if i.base_status in {"open", "snoozed"}]
    elif bucket == "stale":
        items = [i for i in items if i.stale_flag]
    elif bucket:
        items = [i for i in items if i.display_bucket == bucket]

    if q and q.strip():
        needle = q.strip().lower()
        items = [
            i
            for i in items
            if needle in i.title.lower()
            or (i.description and needle in i.description.lower())
            or (i.job_title_snapshot and needle in i.job_title_snapshot.lower())
            or (i.company_name_snapshot and needle in i.company_name_snapshot.lower())
            or (i.contact_name and needle in i.contact_name.lower())
        ]

    sliced, total = sort_and_paginate_items(
        items,
        sort_by=sort_by,
        sort_order=sort_order,
        key_builders=_FU_SORT_KEYS,
        limit=limit,
        offset=offset,
    )
    page_size = limit or max(1, total)
    page = (offset // page_size) + 1 if page_size > 0 else 1
    return PaginatedResponse[FollowUpResponse](
        items=sliced,
        total=total,
        limit=limit or total,
        offset=offset,
        page=page,
        page_size=page_size,
        sort_by=sort_by,
        sort_order=sort_order,  # type: ignore[arg-type]
    )


def list_follow_ups(
    db: DatabaseManager,
    *,
    bucket: str | None = None,
    application_id: int | None = None,
    company_id: int | None = None,
    contact_id: int | None = None,
    priority: str | None = None,
    stale_only: bool = False,
    q: str | None = None,
    sort_by: str = "due_date",
    sort_order: str = "asc",
    now_utc: datetime | None = None,
) -> list[FollowUpResponse]:
    """List follow-up reminders ordered by validated allowlisted field."""
    return browse_follow_ups(
        db,
        bucket=bucket,
        application_id=application_id,
        company_id=company_id,
        contact_id=contact_id,
        priority=priority,
        stale_only=stale_only,
        q=q,
        sort_by=sort_by,
        sort_order=sort_order,
        limit=None,
        offset=0,
        now_utc=now_utc,
    ).items


def get_follow_up(
    db: DatabaseManager,
    follow_up_id: int,
    *,
    now_utc: datetime | None = None,
) -> FollowUpResponse:
    """Fetch a single reminder with current computed bucket."""
    prefs = load_preferences(db)
    today_local = today_in_timezone(prefs.timezone, now_utc)
    with db.connection() as conn:
        row = _fetch_row_by_id(conn, follow_up_id)
        return _row_to_followup(row, today_local)


def update_follow_up(
    db: DatabaseManager,
    follow_up_id: int,
    payload: FollowUpUpdate,
    *,
    now_utc: datetime | None = None,
) -> FollowUpResponse:
    """Reschedule or edit a reminder, optionally clearing stale flag after user review."""
    prefs = load_preferences(db)
    today_local = today_in_timezone(prefs.timezone, now_utc)
    now = utc_now_iso()

    with db.transaction() as conn:
        current = _fetch_row_by_id(conn, follow_up_id)
        updates = payload.model_dump(exclude_unset=True)
        clear_stale = bool(updates.pop("clear_stale", False))

        new_app_id = updates.get("application_id", current["application_id"])
        new_company_id = updates.get("company_id", current["company_id"])
        new_title = updates.get("title", current["title"])
        new_due_date = updates.get("due_date", current["due_date"])

        if new_app_id is not None and new_app_id != current["application_id"]:
            app_row = conn.execute(
                "SELECT id, company_id FROM applications WHERE id = ?;", (new_app_id,)
            ).fetchone()
            if app_row is None:
                raise NotFoundError(f"Application {new_app_id} was not found.")
            if new_company_id is None and app_row["company_id"] is not None:
                new_company_id = int(app_row["company_id"])

        if new_company_id is not None:
            comp_row = conn.execute(
                "SELECT id FROM companies WHERE id = ?;", (new_company_id,)
            ).fetchone()
            if comp_row is None:
                raise NotFoundError(f"Company {new_company_id} was not found.")

        if current["base_status"] in {"open", "snoozed"}:
            _check_duplicate_active(
                conn,
                application_id=new_app_id,
                company_id=new_company_id,
                title=new_title,
                due_date=new_due_date,
                dedup_key=current["dedup_key"],
                exclude_id=follow_up_id,
            )

        # If due_date changed on a snoozed reminder without explicit snoozed_until, unsuspend cleanly
        new_base_status = current["base_status"]
        new_snoozed_until = current["snoozed_until"]
        if "due_date" in updates and current["base_status"] == "snoozed":
            new_base_status = "open"
            new_snoozed_until = None

        stale_flag = 0 if (clear_stale or "due_date" in updates) else current["stale_flag"]
        stale_reason = None if stale_flag == 0 else current["stale_reason"]

        conn.execute(
            """
            UPDATE follow_ups
            SET application_id = ?,
                company_id = ?,
                contact_id = ?,
                contact_name = ?,
                title = ?,
                description = ?,
                due_date = ?,
                due_time = ?,
                reminder_type = ?,
                priority = ?,
                base_status = ?,
                snoozed_until = ?,
                stale_flag = ?,
                stale_reason = ?,
                updated_at = ?
            WHERE id = ?;
            """,
            (
                new_app_id,
                new_company_id,
                updates.get("contact_id", current["contact_id"]),
                updates.get("contact_name", current["contact_name"]),
                new_title,
                updates.get("description", current["description"]),
                new_due_date,
                updates.get("due_time", current["due_time"]),
                updates.get("reminder_type", current["reminder_type"]),
                updates.get("priority", current["priority"]),
                new_base_status,
                new_snoozed_until,
                stale_flag,
                stale_reason,
                now,
                follow_up_id,
            ),
        )
        sync_contact_next_followup_in_conn(conn, current["contact_id"])
        sync_contact_next_followup_in_conn(conn, updates.get("contact_id", current["contact_id"]))
        return _row_to_followup(_fetch_row_by_id(conn, follow_up_id), today_local)


def complete_follow_up(
    db: DatabaseManager,
    follow_up_id: int,
    *,
    now_utc: datetime | None = None,
) -> FollowUpResponse:
    """Mark reminder completed without deleting history."""
    prefs = load_preferences(db)
    today_local = today_in_timezone(prefs.timezone, now_utc)
    now = utc_now_iso()
    with db.transaction() as conn:
        current = _fetch_row_by_id(conn, follow_up_id)
        conn.execute(
            """
            UPDATE follow_ups
            SET base_status = 'completed',
                snoozed_until = NULL,
                completed_at = ?,
                updated_at = ?
            WHERE id = ?;
            """,
            (now, now, follow_up_id),
        )
        sync_contact_next_followup_in_conn(conn, current["contact_id"])
        return _row_to_followup(_fetch_row_by_id(conn, follow_up_id), today_local)


def dismiss_follow_up(
    db: DatabaseManager,
    follow_up_id: int,
    *,
    now_utc: datetime | None = None,
) -> FollowUpResponse:
    """Dismiss a reminder cleanly (preserves record for audit)."""
    prefs = load_preferences(db)
    today_local = today_in_timezone(prefs.timezone, now_utc)
    now = utc_now_iso()
    with db.transaction() as conn:
        current = _fetch_row_by_id(conn, follow_up_id)
        conn.execute(
            """
            UPDATE follow_ups
            SET base_status = 'dismissed',
                snoozed_until = NULL,
                completed_at = ?,
                updated_at = ?
            WHERE id = ?;
            """,
            (now, now, follow_up_id),
        )
        sync_contact_next_followup_in_conn(conn, current["contact_id"])
        return _row_to_followup(_fetch_row_by_id(conn, follow_up_id), today_local)


def snooze_follow_up(
    db: DatabaseManager,
    follow_up_id: int,
    payload: FollowUpSnoozeRequest,
    *,
    now_utc: datetime | None = None,
) -> FollowUpResponse:
    """Snooze an active reminder until a future YYYY-MM-DD local date."""
    prefs = load_preferences(db)
    today_local = today_in_timezone(prefs.timezone, now_utc)
    now = utc_now_iso()

    if payload.snoozed_until < today_local.isoformat():
        raise BadRequestError(
            f"snoozed_until ({payload.snoozed_until}) cannot be earlier than today ({today_local.isoformat()} in {prefs.timezone})."
        )

    with db.transaction() as conn:
        current = _fetch_row_by_id(conn, follow_up_id)
        if current["base_status"] in {"completed", "dismissed"}:
            raise BadRequestError(
                f"Cannot snooze a {current['base_status']} reminder; reopen it first."
            )
        conn.execute(
            """
            UPDATE follow_ups
            SET base_status = 'snoozed',
                snoozed_until = ?,
                completed_at = NULL,
                stale_flag = 0,
                stale_reason = NULL,
                updated_at = ?
            WHERE id = ?;
            """,
            (payload.snoozed_until, now, follow_up_id),
        )
        sync_contact_next_followup_in_conn(conn, current["contact_id"])
        return _row_to_followup(_fetch_row_by_id(conn, follow_up_id), today_local)


def reopen_follow_up(
    db: DatabaseManager,
    follow_up_id: int,
    *,
    now_utc: datetime | None = None,
) -> FollowUpResponse:
    """Reopen a completed, dismissed, or snoozed reminder back into active schedule."""
    prefs = load_preferences(db)
    today_local = today_in_timezone(prefs.timezone, now_utc)
    now = utc_now_iso()
    with db.transaction() as conn:
        current = _fetch_row_by_id(conn, follow_up_id)
        _check_duplicate_active(
            conn,
            application_id=current["application_id"],
            company_id=current["company_id"],
            title=current["title"],
            due_date=current["due_date"],
            dedup_key=current["dedup_key"],
            exclude_id=follow_up_id,
        )
        conn.execute(
            """
            UPDATE follow_ups
            SET base_status = 'open',
                snoozed_until = NULL,
                completed_at = NULL,
                updated_at = ?
            WHERE id = ?;
            """,
            (now, follow_up_id),
        )
        sync_contact_next_followup_in_conn(conn, current["contact_id"])
        return _row_to_followup(_fetch_row_by_id(conn, follow_up_id), today_local)


def delete_follow_up(db: DatabaseManager, follow_up_id: int) -> dict[str, object]:
    """Permanently delete a reminder (only on explicit user action)."""
    with db.transaction() as conn:
        current = _fetch_row_by_id(conn, follow_up_id)
        conn.execute("DELETE FROM follow_ups WHERE id = ?;", (follow_up_id,))
        sync_contact_next_followup_in_conn(conn, current["contact_id"])
    return {"deleted": True, "id": follow_up_id}


def get_suggestions_for_application(
    db: DatabaseManager,
    application_id: int,
    *,
    now_utc: datetime | None = None,
) -> FollowUpSuggestionsResponse:
    """Build deterministic stage-aware follow-up suggestions respecting user interval & company notes."""
    prefs = load_preferences(db)
    today_local = today_in_timezone(prefs.timezone, now_utc)

    with db.connection() as conn:
        app_row = conn.execute(
            """
            SELECT a.*, c.notes AS company_notes
            FROM applications a
            LEFT JOIN companies c ON c.id = a.company_id
            WHERE a.id = ?;
            """,
            (application_id,),
        ).fetchone()
        if app_row is None:
            raise NotFoundError(f"Application {application_id} was not found.")

        active_keys = {
            str(r["dedup_key"])
            for r in conn.execute(
                """
                SELECT dedup_key FROM follow_ups
                WHERE application_id = ? AND base_status IN ('open', 'snoozed') AND dedup_key IS NOT NULL;
                """,
                (application_id,),
            ).fetchall()
        }

    notes_lower = (app_row["company_notes"] or "").lower()
    policy_warning: str | None = None
    if any(phrase in notes_lower for phrase in _DO_NOT_FOLLOW_UP_PHRASES):
        policy_warning = (
            "Company notes indicate a no-follow-up / no-unsolicited-contact restriction. Review before creating external outreach reminders."
        )

    status = str(app_row["current_status"])
    interval = prefs.default_follow_up_days
    suggestions: list[FollowUpSuggestionItem] = []

    def _add(
        rule_code: str,
        title: str,
        description: str,
        due_d: date,
        reminder_type: str,
        priority: str,
        warning_note: str | None = None,
    ) -> None:
        dkey = f"app:{application_id}:rule:{rule_code}"
        suggestions.append(
            FollowUpSuggestionItem(
                rule_code=rule_code,
                title=title,
                description=description,
                recommended_due_date=due_d.isoformat(),
                reminder_type=reminder_type,  # type: ignore[arg-type]
                priority=priority,  # type: ignore[arg-type]
                dedup_key=dkey,
                already_exists=dkey in active_keys,
                warning_note=warning_note,
            )
        )

    if status == "applied":
        base_str = app_row["application_date"] or (
            app_row["applied_at"][:10] if app_row["applied_at"] else today_local.isoformat()
        )
        base_d = date.fromisoformat(base_str)
        target_d = max(today_local, base_d + timedelta(days=interval))
        _add(
            "applied_checkin",
            f"Follow up on {app_row['job_title_snapshot']} application",
            f"Check application status {interval} days after submission.",
            target_d,
            "application_follow_up",
            "medium",
            warning_note=policy_warning,
        )
    elif status == "assessment":
        if app_row["assessment_deadline_at"]:
            dl = date.fromisoformat(str(app_row["assessment_deadline_at"])[:10])
            prep_d = max(today_local, dl - timedelta(days=1))
            _add(
                "assessment_deadline",
                f"Complete assessment for {app_row['job_title_snapshot']}",
                f"Assessment deadline is {dl.isoformat()}. Submit thoughtfully beforehand.",
                prep_d,
                "assessment_deadline",
                "high",
            )
        else:
            _add(
                "assessment_checkin",
                f"Schedule & complete assessment ({app_row['company_name_snapshot']})",
                "Set the exact deadline once portal email arrives.",
                today_local + timedelta(days=2),
                "assessment_deadline",
                "high",
            )
    elif status == "recruiter_screening":
        _add(
            "recruiter_followup",
            f"Recruiter screening check-in ({app_row['company_name_snapshot']})",
            "Follow up cleanly on recruiter screening status or scheduling.",
            today_local + timedelta(days=min(interval, 5)),
            "recruiter_ping",
            "medium",
            warning_note=policy_warning,
        )
    elif status in {"technical_interview", "hr_interview", "final_round"}:
        if app_row["interview_date_at"]:
            iv = date.fromisoformat(str(app_row["interview_date_at"])[:10])
            prep_d = max(today_local, iv - timedelta(days=1))
            _add(
                f"{status}_prep",
                f"Prep checklist for {STATE_MAP[status].label} ({app_row['company_name_snapshot']})",  # type: ignore[index]
                f"Review project deep-dives & role requirements before {iv.isoformat()}.",
                prep_d,
                "interview_prep",
                "high",
            )
            post_d = max(today_local, iv + timedelta(days=3))
            _add(
                f"{status}_post",
                f"Post-{STATE_MAP[status].label} follow-up",  # type: ignore[index]
                "Send thank-you note / check next-round status if no response yet.",
                post_d,
                "recruiter_ping",
                "medium",
                warning_note=policy_warning,
            )
        else:
            _add(
                f"{status}_prep",
                f"Prepare for {STATE_MAP[status].label} ({app_row['job_title_snapshot']})",  # type: ignore[index]
                "Confirm interview date and complete targeted preparation.",
                today_local + timedelta(days=2),
                "interview_prep",
                "high",
            )
    elif status == "offer":
        _add(
            "offer_decision",
            f"Review offer & respond ({app_row['company_name_snapshot']})",
            "Evaluate compensation, role fit, joining timeline, and record decision.",
            today_local + timedelta(days=3),
            "general",
            "high",
        )
    elif not STATE_MAP[status].is_terminal:  # type: ignore[index]
        _add(
            f"{status}_next_step",
            f"Advance {app_row['job_title_snapshot']} ({STATE_MAP[status].label})",  # type: ignore[index]
            "Review eligibility/fit requirements and move application forward.",
            today_local + timedelta(days=min(interval, 3)),
            "application_follow_up",
            "medium",
        )

    return FollowUpSuggestionsResponse(
        application_id=application_id,
        application_status=status,
        timezone=prefs.timezone,
        default_follow_up_days=interval,
        company_policy_warning=policy_warning,
        suggestions=suggestions,
    )


def apply_suggested_follow_up(
    db: DatabaseManager,
    application_id: int,
    payload: FollowUpApplySuggestionRequest,
    *,
    now_utc: datetime | None = None,
) -> FollowUpResponse:
    """Create a follow-up from a deterministic stage suggestion (blocks active duplicates cleanly)."""
    bundle = get_suggestions_for_application(db, application_id, now_utc=now_utc)
    chosen = next((s for s in bundle.suggestions if s.rule_code == payload.rule_code), None)
    if chosen is None:
        raise NotFoundError(
            f"Suggestion '{payload.rule_code}' is not applicable to application {application_id} in '{bundle.application_status}' state."
        )
    if chosen.already_exists:
        raise ConflictError(
            f"Suggestion '{chosen.rule_code}' already has an active reminder for this application."
        )

    with db.connection() as conn:
        app_row = conn.execute(
            "SELECT recruiter_contact, company_id FROM applications WHERE id = ?;",
            (application_id,),
        ).fetchone()
    contact = app_row["recruiter_contact"] if app_row else None
    comp_id = int(app_row["company_id"]) if (app_row and app_row["company_id"] is not None) else None

    return create_follow_up(
        db,
        FollowUpCreate(
            application_id=application_id,
            company_id=comp_id,
            contact_name=contact,
            title=chosen.title,
            description=chosen.description,
            due_date=chosen.recommended_due_date,
            reminder_type=chosen.reminder_type,
            priority=chosen.priority,
            dedup_key=chosen.dedup_key,
        ),
        now_utc=now_utc,
    )


def get_dashboard_action_queue(
    db: DatabaseManager,
    *,
    now_utc: datetime | None = None,
) -> DashboardActionQueueResponse:
    """Compute Overview Daily Action Queue and reminder counts using user's configured timezone."""
    prefs = load_preferences(db)
    today_local = today_in_timezone(prefs.timezone, now_utc)
    all_items = list_follow_ups(db, now_utc=now_utc)

    overdue = [i for i in all_items if i.display_bucket == "overdue"]
    due_today = [i for i in all_items if i.display_bucket == "due_today"]
    upcoming = [i for i in all_items if i.display_bucket == "upcoming"]
    snoozed = [i for i in all_items if i.display_bucket == "snoozed"]
    completed = [i for i in all_items if i.display_bucket == "completed"]
    dismissed = [i for i in all_items if i.display_bucket == "dismissed"]
    stale_count = sum(1 for i in all_items if i.stale_flag)

    completed_sorted = sorted(
        completed,
        key=lambda x: x.completed_at or x.updated_at,
        reverse=True,
    )[:10]

    # Query applications needing user attention cleanly without fake statuses
    with db.connection() as conn:
        app_rows = conn.execute(
            """
            SELECT * FROM applications
            WHERE current_status NOT IN ('rejected', 'ghosted', 'withdrawn', 'job_closed')
            ORDER BY last_activity_at ASC;
            """
        ).fetchall()

    awaiting: list[ApplicationActionSummary] = []
    for row in app_rows:
        status = str(row["current_status"])
        spec = STATE_MAP[status]  # type: ignore[index]
        # Exclude declined/accepted completed offers from action queue
        if status == "offer" and row["outcome_disposition"] in {
            "offer_accepted",
            "offer_declined",
        }:
            continue
        last_act_date = date.fromisoformat(str(row["last_activity_at"])[:10])
        idle_days = (today_local - last_act_date).days
        reason: str | None = None
        if row["attention_flag"] != "none":
            reason = f"Flagged: {str(row['attention_flag']).replace('_', ' ')}"
        elif status == "offer":
            reason = "Offer pending decision"
        elif status == "assessment":
            reason = "Assessment in progress"
        elif status == "ready_to_apply":
            reason = "Ready to submit application"
        elif row["next_action"]:
            reason = f"Next action: {row['next_action']}"
        elif idle_days >= prefs.default_follow_up_days:
            reason = f"No activity for {idle_days} days (threshold: {prefs.default_follow_up_days}d)"

        if reason:
            awaiting.append(
                ApplicationActionSummary(
                    application_id=int(row["id"]),
                    job_id=int(row["job_id"]),
                    job_title_snapshot=row["job_title_snapshot"],
                    company_name_snapshot=row["company_name_snapshot"],
                    current_status=status,
                    status_label=spec.label,
                    attention_flag=row["attention_flag"],
                    next_action=row["next_action"],
                    last_activity_at=row["last_activity_at"],
                    reason=reason,
                )
            )

    return DashboardActionQueueResponse(
        timezone=prefs.timezone,
        today_local=today_local.isoformat(),
        counts=QueueCounts(
            overdue=len(overdue),
            due_today=len(due_today),
            upcoming=len(upcoming),
            snoozed=len(snoozed),
            completed=len(completed),
            dismissed=len(dismissed),
            stale=stale_count,
        ),
        overdue=overdue,
        due_today=due_today,
        upcoming=upcoming,
        completed_recently=completed_sorted,
        applications_awaiting_action=awaiting,
    )
