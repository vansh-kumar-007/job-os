"""P8.03 Adaptive Daily/Weekly Study Planner & Honest Multi-Signal Progress Analytics."""

from __future__ import annotations

from datetime import date, timedelta
import json
import sqlite3
from typing import Any

from app.core.exceptions import BadRequestError, NotFoundError
from app.core.helpers import (
    clean_optional_str,
    today_in_timezone,
    utc_now_iso,
    validate_iso_date,
)
from app.db import DatabaseManager
from app.schemas.assessments_planner import (
    LearningProgressSummaryResponse,
    SkillProgressSignalItem,
    StudyPlanGenerateRequest,
    StudyPlanGenerationSummary,
    StudyPlanReplanRequest,
    StudyPlanSessionResponse,
    StudyPlanSessionUpdateRequest,
    StudyPlannerPreferencesResponse,
    StudyPlannerPreferencesUpdate,
    WeekdayCode,
)
from app.services import settings_service

_WEEKDAY_MAP: dict[int, WeekdayCode] = {
    0: "mon",
    1: "tue",
    2: "wed",
    3: "thu",
    4: "fri",
    5: "sat",
    6: "sun",
}


def _default_tz(db: DatabaseManager) -> str:
    return settings_service.load_preferences(db).timezone


def _load_or_init_prefs(db: DatabaseManager) -> StudyPlannerPreferencesResponse:
    now = utc_now_iso()
    fallback_tz = _default_tz(db)
    with db.transaction() as conn:
        row = conn.execute("SELECT * FROM study_planner_preferences WHERE id = 1;").fetchone()
        if row is None:
            conn.execute(
                """
                INSERT INTO study_planner_preferences (
                    id, timezone_name, daily_target_minutes, max_daily_minutes,
                    weekly_target_minutes, session_length_minutes, preferred_days_json,
                    unavailable_dates_json, prioritize_overdue_first, updated_at
                ) VALUES (1, ?, 60, 120, 360, 45, '["mon","tue","wed","thu","fri","sat"]', '[]', 1, ?);
                """,
                (fallback_tz, now),
            )
            row = conn.execute("SELECT * FROM study_planner_preferences WHERE id = 1;").fetchone()
        assert row is not None
        return StudyPlannerPreferencesResponse(
            timezone_name=str(row["timezone_name"]),
            daily_target_minutes=int(row["daily_target_minutes"]),
            max_daily_minutes=int(row["max_daily_minutes"]),
            weekly_target_minutes=int(row["weekly_target_minutes"]),
            session_length_minutes=int(row["session_length_minutes"]),
            preferred_days=json.loads(row["preferred_days_json"] or '["mon","tue","wed","thu","fri","sat"]'),
            unavailable_dates=json.loads(row["unavailable_dates_json"] or "[]"),
            prioritize_overdue_first=bool(row["prioritize_overdue_first"]),
            updated_at=str(row["updated_at"]),
        )


def get_planner_preferences(db: DatabaseManager) -> StudyPlannerPreferencesResponse:
    return _load_or_init_prefs(db)


def update_planner_preferences(
    db: DatabaseManager, payload: StudyPlannerPreferencesUpdate
) -> StudyPlannerPreferencesResponse:
    cur = _load_or_init_prefs(db)
    now = utc_now_iso()
    tz_name = payload.timezone_name or cur.timezone_name
    # Validate IANA / offset timezone cleanly
    today_in_timezone(tz_name)
    daily = payload.daily_target_minutes if payload.daily_target_minutes is not None else cur.daily_target_minutes
    max_daily = payload.max_daily_minutes if payload.max_daily_minutes is not None else cur.max_daily_minutes
    if daily > max_daily:
        raise BadRequestError("daily_target_minutes cannot exceed max_daily_minutes.")
    weekly = payload.weekly_target_minutes if payload.weekly_target_minutes is not None else cur.weekly_target_minutes
    sess_len = payload.session_length_minutes if payload.session_length_minutes is not None else cur.session_length_minutes
    pref_days = payload.preferred_days if payload.preferred_days is not None else cur.preferred_days
    if not pref_days:
        raise BadRequestError("At least one preferred study day must remain enabled.")
    unavail: list[str] = []
    if payload.unavailable_dates is not None:
        for d in payload.unavailable_dates:
            vd = validate_iso_date(d, "unavailable_date")
            if vd:
                unavail.append(vd)
        unavail = sorted(set(unavail))
    else:
        unavail = cur.unavailable_dates
    prio_overdue = payload.prioritize_overdue_first if payload.prioritize_overdue_first is not None else cur.prioritize_overdue_first

    with db.transaction() as conn:
        conn.execute(
            """
            UPDATE study_planner_preferences
            SET timezone_name = ?, daily_target_minutes = ?, max_daily_minutes = ?,
                weekly_target_minutes = ?, session_length_minutes = ?,
                preferred_days_json = ?, unavailable_dates_json = ?,
                prioritize_overdue_first = ?, updated_at = ?
            WHERE id = 1;
            """,
            (
                tz_name,
                daily,
                max_daily,
                weekly,
                sess_len,
                json.dumps(pref_days),
                json.dumps(unavail),
                1 if prio_overdue else 0,
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO study_planner_audit_logs (entity_type, entity_id, action, actor, details_json, created_at)
            VALUES ('planner_preferences', 1, 'preferences_updated', 'user', ?, ?);
            """,
            (json.dumps({"daily": daily, "max_daily": max_daily, "weekly": weekly, "tz": tz_name}), now),
        )
    return _load_or_init_prefs(db)


def _hydrate_session(conn: sqlite3.Connection, session_id: int) -> StudyPlanSessionResponse:
    row = conn.execute(
        """
        SELECT
            s.*,
            lt.title AS track_title,
            lt.canonical_key,
            (SELECT COUNT(*) FROM learning_track_job_links l WHERE l.track_id = lt.id AND l.is_active_link = 1) AS linked_jobs_count,
            m.title AS module_title
        FROM study_plan_sessions s
        JOIN learning_tracks lt ON lt.id = s.track_id
        LEFT JOIN learning_track_modules m ON m.id = s.module_id
        WHERE s.id = ?;
        """,
        (session_id,),
    ).fetchone()
    if row is None:
        raise NotFoundError(f"Study plan session {session_id} was not found.")
    return StudyPlanSessionResponse(
        id=int(row["id"]),
        track_id=int(row["track_id"]),
        track_title=str(row["track_title"]),
        canonical_key=str(row["canonical_key"]),
        linked_jobs_count=int(row["linked_jobs_count"]),
        module_id=row["module_id"],
        module_title=row["module_title"],
        assessment_id=row["assessment_id"],
        scheduled_date=str(row["scheduled_date"]),
        session_order=int(row["session_order"]),
        session_type=row["session_type"],
        title=str(row["title"]),
        planned_minutes=int(row["planned_minutes"]),
        actual_minutes=row["actual_minutes"],
        status=row["status"],
        is_manually_edited=bool(row["is_manually_edited"]),
        priority_score=float(row["priority_score"]),
        selection_reason=str(row["selection_reason"]),
        completion_notes=row["completion_notes"],
        completed_at=row["completed_at"],
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def list_study_sessions(
    db: DatabaseManager,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    track_id: int | None = None,
) -> list[StudyPlanSessionResponse]:
    with db.connection() as conn:
        clauses: list[str] = []
        params: list[Any] = []
        if start_date:
            clauses.append("scheduled_date >= ?")
            params.append(validate_iso_date(start_date, "start_date") or start_date)
        if end_date:
            clauses.append("scheduled_date <= ?")
            params.append(validate_iso_date(end_date, "end_date") or end_date)
        if track_id is not None:
            clauses.append("track_id = ?")
            params.append(track_id)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = conn.execute(
            f"SELECT id FROM study_plan_sessions {where_sql} ORDER BY scheduled_date ASC, session_order ASC, id ASC;",
            tuple(params),
        ).fetchall()
        return [_hydrate_session(conn, int(r["id"])) for r in rows]


def update_study_session(
    db: DatabaseManager,
    session_id: int,
    payload: StudyPlanSessionUpdateRequest,
) -> StudyPlanSessionResponse:
    now = utc_now_iso()
    with db.transaction() as conn:
        row = conn.execute("SELECT * FROM study_plan_sessions WHERE id = ?;", (session_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"Study plan session {session_id} was not found.")
        updates: dict[str, Any] = {"updated_at": now}
        manual_touch = False
        if payload.scheduled_date is not None:
            vd = validate_iso_date(payload.scheduled_date, "scheduled_date")
            if not vd:
                raise BadRequestError("scheduled_date must be YYYY-MM-DD.")
            updates["scheduled_date"] = vd
            manual_touch = True
        if payload.planned_minutes is not None:
            updates["planned_minutes"] = payload.planned_minutes
            manual_touch = True
        if payload.title is not None:
            updates["title"] = payload.title.strip()
            manual_touch = True
        if manual_touch:
            updates["is_manually_edited"] = 1
        if payload.actual_minutes is not None:
            updates["actual_minutes"] = payload.actual_minutes
        if payload.completion_notes is not None:
            updates["completion_notes"] = clean_optional_str(payload.completion_notes)
        if payload.status is not None:
            updates["status"] = payload.status
            if payload.status == "completed":
                updates["completed_at"] = now
                if payload.actual_minutes is None and row["actual_minutes"] is None:
                    updates["actual_minutes"] = int(
                        updates.get("planned_minutes", row["planned_minutes"])
                    )
            elif payload.status in {"planned", "in_progress"}:
                updates["completed_at"] = None

        set_sql = ", ".join(f"{k} = ?" for k in updates)
        conn.execute(
            f"UPDATE study_plan_sessions SET {set_sql} WHERE id = ?;",
            (*updates.values(), session_id),
        )
        conn.execute(
            """
            INSERT INTO study_planner_audit_logs (entity_type, entity_id, action, actor, details_json, created_at)
            VALUES ('study_session', ?, ?, 'user', ?, ?);
            """,
            (
                session_id,
                f"session_{payload.status}" if payload.status else "session_manually_edited",
                json.dumps({"manual_override": manual_touch, "status": updates.get("status", row["status"])}),
                now,
            ),
        )
        return _hydrate_session(conn, session_id)


def _collect_work_candidates(
    conn: sqlite3.Connection,
    *,
    track_ids_filter: list[int],
    include_weak_revisions: bool,
    include_assessment_slots: bool,
) -> list[dict[str, Any]]:
    """Build deterministic prioritized study backlog ordered by job-gap weight & module prerequisites."""
    # Latest cross-job gap priority scores
    latest_run = conn.execute(
        "SELECT id FROM skill_gap_aggregation_runs ORDER BY id DESC LIMIT 1;"
    ).fetchone()
    gap_priority_by_key: dict[str, float] = {}
    if latest_run is not None:
        for gr in conn.execute(
            "SELECT canonical_key, priority_score FROM skill_gap_items WHERE gap_run_id = ?;",
            (latest_run["id"],),
        ).fetchall():
            gap_priority_by_key[str(gr["canonical_key"])] = float(gr["priority_score"])

    track_clauses = ["status IN ('not_started', 'in_progress')"]
    params: list[Any] = []
    if track_ids_filter:
        placeholders = ",".join("?" for _ in track_ids_filter)
        track_clauses.append(f"id IN ({placeholders})")
        params.extend(track_ids_filter)

    tracks = conn.execute(
        f"SELECT * FROM learning_tracks WHERE {' AND '.join(track_clauses)} ORDER BY id ASC;",
        tuple(params),
    ).fetchall()

    candidates: list[dict[str, Any]] = []
    for tr in tracks:
        tid = int(tr["id"])
        ck = str(tr["canonical_key"])
        linked_cnt = int(
            conn.execute(
                "SELECT COUNT(*) FROM learning_track_job_links WHERE track_id = ? AND is_active_link = 1;",
                (tid,),
            ).fetchone()[0]
        )
        base_prio = gap_priority_by_key.get(ck, 40.0 + min(30.0, linked_cnt * 12.0))

        # 1. Weak subtopic revision items from latest failed/partial assessment attempt
        if include_weak_revisions:
            att = conn.execute(
                "SELECT id, assessment_id, weak_subtopics_json FROM skill_assessment_attempts WHERE canonical_key = ? ORDER BY id DESC LIMIT 1;",
                (ck,),
            ).fetchone()
            if att is not None:
                weak_list = json.loads(att["weak_subtopics_json"] or "[]")
                for w_idx, w in enumerate(weak_list):
                    subtopic = str(w.get("subtopic") or "Core Concepts")
                    acc = float(w.get("accuracy_pct") or 0.0)
                    candidates.append(
                        {
                            "track_id": tid,
                            "module_id": None,
                            "assessment_id": int(att["assessment_id"]),
                            "session_type": "revision",
                            "title": f"Revision ({tr['title'].replace(' — Shared Track', '')}): {subtopic}",
                            "planned_minutes": 30,
                            "priority_score": round(base_prio + 18.0 - w_idx * 0.5, 2),
                            "selection_reason": (
                                f"Weak quiz subtopic '{subtopic}' scored {acc:.0f}% on attempt #{att['id']} · "
                                f"Priority {base_prio:.1f}, shared across {linked_cnt} job(s)."
                            ),
                            "prereq_id": None,
                        }
                    )

        # 2. Incomplete ordered track modules (respecting prerequisite order!)
        mods = conn.execute(
            "SELECT * FROM learning_track_modules WHERE track_id = ? AND status IN ('not_started', 'in_progress') ORDER BY module_order ASC, id ASC;",
            (tid,),
        ).fetchall()
        for m in mods:
            mid = int(m["id"])
            m_ord = int(m["module_order"])
            if m["assessment_slot_label"]:
                stype = "assessment"
            elif m_ord == 1:
                stype = "concept"
            elif m_ord == 3:
                stype = "mini_project"
            else:
                stype = "practice"
            if stype == "assessment" and not include_assessment_slots:
                continue

            # Tie assessment record if one exists for this track
            ass_row = None
            if stype == "assessment":
                ass_row = conn.execute(
                    "SELECT id FROM skill_assessments WHERE track_id = ? OR canonical_key = ? ORDER BY id DESC LIMIT 1;",
                    (tid, ck),
                ).fetchone()

            candidates.append(
                {
                    "track_id": tid,
                    "module_id": mid,
                    "assessment_id": int(ass_row["id"]) if ass_row is not None else None,
                    "session_type": stype,
                    "title": str(m["title"]),
                    "planned_minutes": max(15, min(180, int(m["estimated_minutes"]))),
                    # Slight decay by module_order keeps earlier modules strictly scheduled first!
                    "priority_score": round(base_prio + max(0.0, 5.0 - m_ord * 0.5), 2),
                    "selection_reason": (
                        f"Module #{m_ord} of shared track (priority {base_prio:.1f}, "
                        f"linked to {linked_cnt} job(s))."
                    ),
                    "prereq_id": m["prerequisite_module_id"],
                }
            )

    # Sort deterministically: highest priority first, but within any track strictly ascending module order
    candidates.sort(
        key=lambda c: (
            -float(c["priority_score"]),
            c["track_id"],
            0 if c["session_type"] == "revision" else 1,
            c["module_id"] or 0,
        )
    )
    return candidates


def _execute_plan_allocation(
    db: DatabaseManager,
    *,
    start_date_str: str | None,
    horizon_days: int,
    track_ids: list[int],
    include_weak_revisions: bool,
    include_assessment_slots: bool,
    replace_future_auto: bool,
    mark_past_missed: bool,
    preserve_manual_edits: bool,
    apply_changes: bool,
    actor: str = "user",
) -> StudyPlanGenerationSummary:
    prefs = _load_or_init_prefs(db)
    local_today = today_in_timezone(prefs.timezone_name)
    start_dt = (
        date.fromisoformat(validate_iso_date(start_date_str, "start_date") or local_today.isoformat())
        if start_date_str
        else local_today
    )
    end_dt = start_dt + timedelta(days=horizon_days - 1)
    unavail_set = set(prefs.unavailable_dates)
    pref_days_set = set(prefs.preferred_days)
    now = utc_now_iso()

    with db.transaction() as conn:
        changes_summary: list[str] = []

        # 1. Count completed sessions & detect missed past planned sessions cleanly
        completed_cnt = int(
            conn.execute(
                "SELECT COUNT(*) FROM study_plan_sessions WHERE status = 'completed';"
            ).fetchone()[0]
        )
        missed_past_rows = conn.execute(
            "SELECT * FROM study_plan_sessions WHERE status IN ('planned', 'in_progress') AND scheduled_date < ?;",
            (start_dt.isoformat(),),
        ).fetchall()
        missed_rescheduled_cnt = 0
        if mark_past_missed and missed_past_rows:
            missed_rescheduled_cnt = len(missed_past_rows)
            changes_summary.append(
                f"Mark {missed_rescheduled_cnt} overdue unfinished session(s) before {start_dt.isoformat()} as 'rescheduled' without touching completed history."
            )
            if apply_changes:
                conn.execute(
                    """
                    UPDATE study_plan_sessions
                    SET status = 'rescheduled', updated_at = ?
                    WHERE status IN ('planned', 'in_progress') AND scheduled_date < ?;
                    """,
                    (now, start_dt.isoformat()),
                )

        # 2. Identify future auto-generated sessions vs preserved manual edits
        manual_rows = conn.execute(
            """
            SELECT * FROM study_plan_sessions
            WHERE scheduled_date >= ? AND scheduled_date <= ?
              AND is_manually_edited = 1
              AND status IN ('planned', 'in_progress', 'completed');
            """,
            (start_dt.isoformat(), end_dt.isoformat()),
        ).fetchall()
        preserved_manual_cnt = len(manual_rows)

        future_auto_query = """
            SELECT * FROM study_plan_sessions
            WHERE scheduled_date >= ? AND scheduled_date <= ?
              AND status IN ('planned', 'in_progress')
        """
        if preserve_manual_edits:
            future_auto_query += " AND is_manually_edited = 0"
        future_auto_rows = conn.execute(
            future_auto_query + ";", (start_dt.isoformat(), end_dt.isoformat())
        ).fetchall()

        if replace_future_auto and future_auto_rows:
            changes_summary.append(
                f"Replace {len(future_auto_rows)} auto-planned uncompleted slot(s) while preserving {completed_cnt} completed and {preserved_manual_cnt} manually edited session(s)."
            )
            if apply_changes:
                del_ids = [int(r["id"]) for r in future_auto_rows]
                placeholders = ",".join("?" for _ in del_ids)
                conn.execute(
                    f"DELETE FROM study_plan_sessions WHERE id IN ({placeholders});",
                    tuple(del_ids),
                )

        # Track modules already covered by completed or preserved manual sessions in window
        covered_module_ids: set[int] = set()
        for r in conn.execute(
            "SELECT module_id FROM study_plan_sessions WHERE module_id IS NOT NULL AND (status = 'completed' OR (is_manually_edited = 1 AND scheduled_date >= ?));",
            (start_dt.isoformat(),),
        ).fetchall():
            covered_module_ids.add(int(r["module_id"]))

        # Compute day-by-day remaining capacities honoring unavailable dates, preferred weekdays & manual edits!
        day_used_minutes: dict[str, int] = {}
        for r in conn.execute(
            """
            SELECT scheduled_date, planned_minutes
            FROM study_plan_sessions
            WHERE scheduled_date >= ? AND scheduled_date <= ?
              AND status IN ('planned', 'in_progress', 'completed');
            """,
            (start_dt.isoformat(), end_dt.isoformat()),
        ).fetchall():
            # In preview mode, exclude auto-rows that would be replaced
            d_str = str(r["scheduled_date"])
            day_used_minutes[d_str] = day_used_minutes.get(d_str, 0) + int(r["planned_minutes"])

        if not apply_changes and replace_future_auto:
            for r in future_auto_rows:
                d_str = str(r["scheduled_date"])
                day_used_minutes[d_str] = max(0, day_used_minutes.get(d_str, 0) - int(r["planned_minutes"]))

        schedulable_days: list[tuple[str, int]] = []
        available_budget_minutes = 0
        # Weekly budget applies per 7-day slice inside horizon
        num_weeks = max(1, (horizon_days + 6) // 7)
        max_horizon_weekly_cap = prefs.weekly_target_minutes * num_weeks
        existing_used_total = sum(day_used_minutes.values())

        for offset in range(horizon_days):
            cur_d = start_dt + timedelta(days=offset)
            d_str = cur_d.isoformat()
            wd = _WEEKDAY_MAP[cur_d.weekday()]
            if d_str in unavail_set or wd not in pref_days_set:
                continue
            day_cap = min(prefs.daily_target_minutes, prefs.max_daily_minutes)
            rem = max(0, day_cap - day_used_minutes.get(d_str, 0))
            if rem > 0:
                schedulable_days.append((d_str, rem))
                available_budget_minutes += rem

        # Respect overall weekly budget cap across horizon!
        effective_budget = max(0, min(available_budget_minutes, max_horizon_weekly_cap - existing_used_total))

        raw_candidates = _collect_work_candidates(
            conn,
            track_ids_filter=track_ids,
            include_weak_revisions=include_weak_revisions,
            include_assessment_slots=include_assessment_slots,
        )
        candidates = [
            c
            for c in raw_candidates
            if c["module_id"] is None or int(c["module_id"]) not in covered_module_ids
        ]

        total_backlog_minutes = sum(int(c["planned_minutes"]) for c in candidates)
        scheduled_items: list[dict[str, Any]] = []
        day_remaining: dict[str, int] = dict(schedulable_days)
        scheduled_module_date: dict[int, str] = {}
        # Seed completed modules' dates as <= start_dt so dependencies are satisfied
        for mrow in conn.execute("SELECT id FROM learning_track_modules WHERE status IN ('completed', 'skipped');").fetchall():
            scheduled_module_date[int(mrow["id"])] = start_dt.isoformat()

        total_scheduled_new = 0
        for cand in candidates:
            dur = int(cand["planned_minutes"])
            if total_scheduled_new + dur > effective_budget:
                # Try fitting split/capped session <= session_length_minutes only if >= 15 min fits!
                continue
            prereq_min_date = start_dt.isoformat()
            if cand["prereq_id"] is not None:
                p_id = int(cand["prereq_id"])
                if p_id in scheduled_module_date:
                    prereq_min_date = scheduled_module_date[p_id]
                elif any(c2["module_id"] == p_id for c2 in candidates):
                    # Prerequisite wasn't scheduled yet (e.g. budget exhausted) -> do NOT schedule dependent prematurely!
                    continue

            chosen_day: str | None = None
            for d_str, _ in schedulable_days:
                if d_str < prereq_min_date:
                    continue
                if day_remaining.get(d_str, 0) >= dur:
                    chosen_day = d_str
                    break
            if chosen_day is None:
                # Try placing a focused block clipped to remaining slot if at least 20m available
                for d_str, _ in schedulable_days:
                    if d_str < prereq_min_date:
                        continue
                    rem_slot = day_remaining.get(d_str, 0)
                    if rem_slot >= 20:
                        dur = min(dur, rem_slot, effective_budget - total_scheduled_new)
                        if dur >= 15:
                            chosen_day = d_str
                            break
            if chosen_day is None:
                continue

            day_remaining[chosen_day] -= dur
            total_scheduled_new += dur
            if cand["module_id"] is not None:
                scheduled_module_date[int(cand["module_id"])] = chosen_day
            scheduled_items.append(
                {
                    **cand,
                    "scheduled_date": chosen_day,
                    "planned_minutes": dur,
                }
            )

        unscheduled_minutes = max(0, total_backlog_minutes - total_scheduled_new)
        shortfall = unscheduled_minutes > 0
        shortfall_notice: str | None = None
        if shortfall:
            shortfall_notice = (
                f"Insufficient study budget for all active modules: {total_backlog_minutes} min needed across active tracks, "
                f"{total_scheduled_new} min scheduled inside your {effective_budget} min horizon budget ({prefs.daily_target_minutes} min/day, {prefs.weekly_target_minutes} min/wk caps); "
                f"{unscheduled_minutes} min deferred without overstuffing days."
            )

        if scheduled_items:
            changes_summary.append(
                f"Schedule {len(scheduled_items)} new prioritized study session(s) totaling {total_scheduled_new} min across {start_dt.isoformat()}..{end_dt.isoformat()}."
            )
        if not changes_summary:
            changes_summary.append("No pending module or revision changes required.")

        created_sessions: list[StudyPlanSessionResponse] = []
        if apply_changes:
            # Order sessions cleanly per date
            day_seq: dict[str, int] = {}
            for item in scheduled_items:
                d_str = item["scheduled_date"]
                if d_str not in day_seq:
                    max_ord = int(
                        conn.execute(
                            "SELECT COALESCE(MAX(session_order), 0) FROM study_plan_sessions WHERE scheduled_date = ?;",
                            (d_str,),
                        ).fetchone()[0]
                    )
                    day_seq[d_str] = max_ord
                day_seq[d_str] += 1
                cur = conn.execute(
                    """
                    INSERT INTO study_plan_sessions (
                        track_id, module_id, assessment_id, scheduled_date, session_order,
                        session_type, title, planned_minutes, status, is_manually_edited,
                        priority_score, selection_reason, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'planned', 0, ?, ?, ?, ?);
                    """,
                    (
                        item["track_id"],
                        item["module_id"],
                        item["assessment_id"],
                        d_str,
                        day_seq[d_str],
                        item["session_type"],
                        item["title"],
                        item["planned_minutes"],
                        item["priority_score"],
                        item["selection_reason"],
                        now,
                        now,
                    ),
                )
                created_sessions.append(_hydrate_session(conn, int(cur.lastrowid)))

            conn.execute(
                """
                INSERT INTO study_planner_audit_logs (entity_type, entity_id, action, actor, details_json, created_at)
                VALUES ('study_plan', NULL, ?, ?, ?, ?);
                """,
                (
                    "adaptive_replan_applied" if mark_past_missed else "study_plan_generated",
                    actor,
                    json.dumps(
                        {
                            "scheduled": len(created_sessions),
                            "preserved_completed": completed_cnt,
                            "preserved_manual": preserved_manual_cnt,
                            "missed_rescheduled": missed_rescheduled_cnt,
                            "budget_shortfall": shortfall,
                        }
                    ),
                    now,
                ),
            )
        else:
            # Preview synthetic session view WITHOUT writing DB!
            for idx, item in enumerate(scheduled_items, start=1):
                tr_row = conn.execute(
                    "SELECT title, canonical_key FROM learning_tracks WHERE id = ?;",
                    (item["track_id"],),
                ).fetchone()
                created_sessions.append(
                    StudyPlanSessionResponse(
                        id=-idx,
                        track_id=int(item["track_id"]),
                        track_title=str(tr_row["title"]) if tr_row else "",
                        canonical_key=str(tr_row["canonical_key"]) if tr_row else "",
                        linked_jobs_count=0,
                        module_id=item["module_id"],
                        module_title=item["title"],
                        assessment_id=item["assessment_id"],
                        scheduled_date=item["scheduled_date"],
                        session_order=idx,
                        session_type=item["session_type"],
                        title=item["title"],
                        planned_minutes=item["planned_minutes"],
                        actual_minutes=None,
                        status="planned",
                        is_manually_edited=False,
                        priority_score=item["priority_score"],
                        selection_reason=item["selection_reason"],
                        completion_notes=None,
                        completed_at=None,
                        created_at=now,
                        updated_at=now,
                    )
                )

        return StudyPlanGenerationSummary(
            timezone_name=prefs.timezone_name,
            local_today=local_today.isoformat(),
            start_date=start_dt.isoformat(),
            end_date=end_dt.isoformat(),
            horizon_days=horizon_days,
            planned_sessions_created=len(created_sessions),
            preserved_completed_sessions=completed_cnt,
            preserved_manual_sessions=preserved_manual_cnt,
            missed_sessions_rescheduled=missed_rescheduled_cnt,
            total_scheduled_minutes=total_scheduled_new,
            available_budget_minutes=effective_budget,
            total_active_backlog_minutes=total_backlog_minutes,
            unscheduled_backlog_minutes=unscheduled_minutes,
            budget_shortfall=shortfall,
            shortfall_notice=shortfall_notice,
            preview_only=not apply_changes,
            planned_changes_summary=changes_summary,
            sessions=created_sessions,
        )


def generate_study_plan(
    db: DatabaseManager, payload: StudyPlanGenerateRequest
) -> StudyPlanGenerationSummary:
    return _execute_plan_allocation(
        db,
        start_date_str=payload.start_date,
        horizon_days=payload.horizon_days,
        track_ids=payload.track_ids,
        include_weak_revisions=payload.include_weak_subtopic_revisions,
        include_assessment_slots=payload.include_assessment_slots,
        replace_future_auto=payload.replace_future_auto_planned,
        mark_past_missed=False,
        preserve_manual_edits=True,
        apply_changes=True,
        actor="user",
    )


def replan_study_schedule(
    db: DatabaseManager, payload: StudyPlanReplanRequest
) -> StudyPlanGenerationSummary:
    return _execute_plan_allocation(
        db,
        start_date_str=payload.start_date,
        horizon_days=payload.horizon_days,
        track_ids=[],
        include_weak_revisions=payload.include_weak_subtopic_revisions,
        include_assessment_slots=True,
        replace_future_auto=True,
        mark_past_missed=payload.mark_past_planned_as_missed,
        preserve_manual_edits=payload.preserve_manual_edits,
        apply_changes=payload.apply,
        actor="user",
    )


def get_learning_progress_summary(db: DatabaseManager) -> LearningProgressSummaryResponse:
    """Return strictly separated honest progress signals across tracks, study sessions, quizzes & L0-L5 matrix."""
    prefs = _load_or_init_prefs(db)
    local_today = today_in_timezone(prefs.timezone_name).isoformat()
    with db.connection() as conn:
        tracks = conn.execute(
            "SELECT * FROM learning_tracks WHERE status != 'archived' ORDER BY id ASC;"
        ).fetchall()
        all_mods_completed = int(
            conn.execute(
                "SELECT COUNT(*) FROM learning_track_modules m JOIN learning_tracks lt ON lt.id = m.track_id WHERE lt.status != 'archived' AND m.status = 'completed';"
            ).fetchone()[0]
        )
        all_mods_total = int(
            conn.execute(
                "SELECT COUNT(*) FROM learning_track_modules m JOIN learning_tracks lt ON lt.id = m.track_id WHERE lt.status != 'archived';"
            ).fetchone()[0]
        )
        completed_sess_cnt = int(
            conn.execute("SELECT COUNT(*) FROM study_plan_sessions WHERE status = 'completed';").fetchone()[0]
        )
        completed_mins = int(
            conn.execute(
                "SELECT COALESCE(SUM(COALESCE(actual_minutes, planned_minutes)), 0) FROM study_plan_sessions WHERE status = 'completed';"
            ).fetchone()[0]
        )
        tot_attempts = int(
            conn.execute("SELECT COUNT(*) FROM skill_assessment_attempts;").fetchone()[0]
        )
        pass_attempts = int(
            conn.execute("SELECT COUNT(*) FROM skill_assessment_attempts WHERE passed_threshold = 1;").fetchone()[0]
        )

        # Collect distinct canonical keys across tracks & assessments
        keys_ordered: dict[str, str] = {}
        track_by_key: dict[str, sqlite3.Row] = {}
        for tr in tracks:
            ck = str(tr["canonical_key"])
            keys_ordered[ck] = str(tr["title"]).replace(" — Shared Track", "")
            track_by_key[ck] = tr

        for arow in conn.execute("SELECT canonical_key, title FROM skill_assessments;").fetchall():
            ck = str(arow["canonical_key"])
            if ck not in keys_ordered:
                keys_ordered[ck] = str(arow["title"]).split(" — ")[0]

        items: list[SkillProgressSignalItem] = []
        unconfirmed_cnt = 0
        for ck, disp in keys_ordered.items():
            tr = track_by_key.get(ck)
            tid = int(tr["id"]) if tr is not None else None
            m_comp = 0
            m_tot = 0
            mod_pct = None
            s_mins = 0
            s_cnt = 0
            if tid is not None:
                m_tot = int(
                    conn.execute("SELECT COUNT(*) FROM learning_track_modules WHERE track_id = ?;", (tid,)).fetchone()[0]
                )
                m_comp = int(
                    conn.execute(
                        "SELECT COUNT(*) FROM learning_track_modules WHERE track_id = ? AND status = 'completed';",
                        (tid,),
                    ).fetchone()[0]
                )
                mod_pct = round((m_comp / m_tot) * 100.0, 1) if m_tot else 0.0
                s_row = conn.execute(
                    "SELECT COUNT(*) AS c, COALESCE(SUM(COALESCE(actual_minutes, planned_minutes)), 0) AS m FROM study_plan_sessions WHERE track_id = ? AND status = 'completed';",
                    (tid,),
                ).fetchone()
                s_cnt = int(s_row["c"])
                s_mins = int(s_row["m"])

            att = conn.execute(
                """
                SELECT objective_score_pct, passed_threshold, weak_subtopics_json, recommended_level, user_confirmed_level
                FROM skill_assessment_attempts
                WHERE canonical_key = ?
                ORDER BY id DESC LIMIT 1;
                """,
                (ck,),
            ).fetchone()
            latest_q_score = float(att["objective_score_pct"]) if att and att["objective_score_pct"] is not None else None
            latest_q_pass = bool(att["passed_threshold"]) if att else None
            weak_cnt = len(json.loads(att["weak_subtopics_json"] or "[]")) if att else 0

            srow = conn.execute(
                "SELECT id, display_name, proficiency_level FROM skills WHERE LOWER(canonical_name) = ? OR LOWER(display_name) = ? LIMIT 1;",
                (ck.lower(), disp.lower()),
            ).fetchone()
            off_lvl = srow["proficiency_level"] if srow else None
            ver_cnt = 0
            if srow is not None:
                disp = str(srow["display_name"])
                ver_cnt = int(
                    conn.execute(
                        "SELECT COUNT(*) FROM skill_evidence WHERE skill_id = ? AND verification_status = 'verified';",
                        (srow["id"],),
                    ).fetchone()[0]
                )

            unconf_rec = None
            if (
                att is not None
                and att["passed_threshold"]
                and att["recommended_level"] is not None
                and att["user_confirmed_level"] is None
                and att["recommended_level"] != off_lvl
            ):
                unconf_rec = att["recommended_level"]
                unconfirmed_cnt += 1

            items.append(
                SkillProgressSignalItem(
                    canonical_key=ck,
                    display_name=disp,
                    track_id=tid,
                    track_status=str(tr["status"]) if tr else None,
                    module_completion_pct=mod_pct,
                    completed_modules=m_comp,
                    total_modules=m_tot,
                    study_minutes_completed=s_mins,
                    study_sessions_completed=s_cnt,
                    latest_quiz_score_pct=latest_q_score,
                    latest_quiz_passed=latest_q_pass,
                    weak_subtopics_count=weak_cnt,
                    official_proficiency_level=off_lvl,
                    verified_evidence_count=ver_cnt,
                    unconfirmed_recommended_level=unconf_rec,
                )
            )

        return LearningProgressSummaryResponse(
            timezone_name=prefs.timezone_name,
            local_today=local_today,
            total_tracks=len(tracks),
            completed_tracks=sum(1 for t in tracks if t["status"] == "completed"),
            total_modules_completed=all_mods_completed,
            total_modules=all_mods_total,
            total_study_sessions_completed=completed_sess_cnt,
            total_study_minutes_completed=completed_mins,
            total_assessment_attempts=tot_attempts,
            passed_assessment_attempts=pass_attempts,
            skills_with_unconfirmed_recommendation=unconfirmed_cnt,
            signal_separation_notice=(
                "Study module completion, study session time, objective quiz scores, verified evidence, and official L0-L5 Skills Matrix levels are reported separately and NEVER conflated or auto-promoted."
            ),
            skills=items,
        )
