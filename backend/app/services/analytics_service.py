"""Deterministic SQLite-backed Analytics, KPI, Funnel, Weekly Activity, and Eligible Queue Service (P3.01)."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
import sqlite3

from app.core.exceptions import BadRequestError
from app.core.helpers import (
    parse_utc_iso_to_local_date,
    resolve_timezone,
    today_in_timezone,
    utc_now_iso,
    validate_iso_date,
)
from app.db import DatabaseManager
from app.schemas.analytics import (
    AnalyticsKPIResponse,
    AnalyticsOverviewResponse,
    ApplicationFunnelResponse,
    ApplicationsKPIStats,
    CareerActivityKPIStats,
    ConversionRateMetric,
    EligibleQueueJobItem,
    EligibleQueueResponse,
    FollowUpsKPIStats,
    FunnelStageItem,
    JobsKPIStats,
    MetricComparisons,
    PeriodDelta,
    RecentApplicationActivityItem,
    UnavailableModuleMetric,
    WeeklyActivityPoint,
    WeeklyActivityResponse,
)
from app.services.application_states import (
    CANONICAL_APPLICATION_STATES,
    STATE_MAP,
)
from app.services.followups_service import get_dashboard_action_queue
from app.services.settings_service import load_preferences

_PRE_APPLY_STATES = frozenset({"discovered", "shortlisted", "preparing", "ready_to_apply"})
_SUBMITTED_PLUS_STATES = frozenset(
    {
        "applied",
        "assessment",
        "recruiter_screening",
        "technical_interview",
        "hr_interview",
        "final_round",
        "offer",
    }
)
_ACTIVE_POST_SUBMIT_STATES = frozenset(
    {
        "applied",
        "assessment",
        "recruiter_screening",
        "technical_interview",
        "hr_interview",
        "final_round",
        "offer",
        "on_hold",
    }
)
_RESPONSE_PLUS_STATES = frozenset(
    {
        "recruiter_screening",
        "technical_interview",
        "hr_interview",
        "final_round",
        "offer",
    }
)
_INTERVIEW_ROUND_STATES = frozenset({"technical_interview", "hr_interview", "final_round"})
_INTERVIEW_PLUS_STATES = frozenset(
    {"technical_interview", "hr_interview", "final_round", "offer"}
)
_FINAL_PLUS_STATES = frozenset({"final_round", "offer"})
_SHORTLISTED_PLUS_STATES = frozenset(
    {
        "shortlisted",
        "preparing",
        "ready_to_apply",
        "applied",
        "assessment",
        "recruiter_screening",
        "technical_interview",
        "hr_interview",
        "final_round",
        "offer",
    }
)

_ELIGIBLE_QUEUE_SORT_ALLOWLIST = frozenset(
    {"priority", "fit_score", "deadline", "imported_at", "company"}
)


def _resolve_tz_and_dates(
    db: DatabaseManager,
    *,
    tz: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    now_utc: datetime | None = None,
) -> tuple[str, date, date | None, date | None]:
    prefs = load_preferences(db)
    resolved_tz = (tz or prefs.timezone).strip()
    try:
        resolve_timezone(resolved_tz)
    except ValueError as exc:
        raise BadRequestError(str(exc)) from exc

    today_local = today_in_timezone(resolved_tz, now_utc)

    parsed_from: date | None = None
    parsed_to: date | None = None
    if date_from:
        try:
            iso = validate_iso_date(date_from, "date_from")
            parsed_from = date.fromisoformat(iso) if iso else None
        except ValueError as exc:
            raise BadRequestError(str(exc)) from exc
    if date_to:
        try:
            iso = validate_iso_date(date_to, "date_to")
            parsed_to = date.fromisoformat(iso) if iso else None
        except ValueError as exc:
            raise BadRequestError(str(exc)) from exc
    if parsed_from and parsed_to and parsed_from > parsed_to:
        raise BadRequestError("date_from cannot be later than date_to.")

    return resolved_tz, today_local, parsed_from, parsed_to


def _in_date_range(
    d: date | None, start: date | None, end: date | None
) -> bool:
    if start is None and end is None:
        return True
    if d is None:
        return False
    if start is not None and d < start:
        return False
    if end is not None and d > end:
        return False
    return True


def _build_period_delta(
    current: int, previous: int, *, has_prior_history: bool
) -> PeriodDelta:
    if not has_prior_history or previous <= 0:
        return PeriodDelta(
            current=current,
            previous=previous if has_prior_history else None,
            delta=None,
            change_pct=None,
            trend="insufficient_history",
            note="Insufficient prior-period baseline to compute meaningful percentage change.",
        )
    delta = current - previous
    pct = round((delta / previous) * 100.0, 1)
    trend = "up" if delta > 0 else "down" if delta < 0 else "flat"
    return PeriodDelta(
        current=current,
        previous=previous,
        delta=delta,
        change_pct=pct,
        trend=trend,
        note=f"{current} vs {previous} in preceding equal window",
    )


def _fetch_latest_elig_map(conn: sqlite3.Connection) -> dict[int, str]:
    rows = conn.execute(
        """
        SELECT ea.job_id, ea.overall_status
        FROM eligibility_assessments ea
        INNER JOIN (
            SELECT job_id, MAX(id) AS max_id
            FROM eligibility_assessments
            GROUP BY job_id
        ) latest ON latest.max_id = ea.id;
        """
    ).fetchall()
    return {int(r["job_id"]): str(r["overall_status"]) for r in rows}


def _safe_rate(numerator: int, denominator: int) -> tuple[float | None, str]:
    if denominator <= 0:
        return None, "zero_denominator"
    return round((numerator / denominator) * 100.0, 1), "computed"


def get_kpis(
    db: DatabaseManager,
    *,
    tz: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    now_utc: datetime | None = None,
) -> AnalyticsKPIResponse:
    """Compute lifetime inventory KPIs plus timezone-accurate period Career Activity KPIs."""
    resolved_tz, today_local, p_from, p_to = _resolve_tz_and_dates(
        db, tz=tz, date_from=date_from, date_to=date_to, now_utc=now_utc
    )
    computed_at = utc_now_iso()

    with db.connection() as conn:
        job_rows = conn.execute(
            "SELECT id, is_active, deadline_at, created_at FROM jobs;"
        ).fetchall()
        latest_elig = _fetch_latest_elig_map(conn)
        company_rows = conn.execute("SELECT id, created_at FROM companies;").fetchall()
        app_rows = conn.execute(
            "SELECT id, job_id, current_status, outcome_disposition, applied_at, created_at FROM applications;"
        ).fetchall()
        event_rows = conn.execute(
            "SELECT id, application_id, previous_state, new_state, event_type, occurred_at FROM application_events;"
        ).fetchall()
        fu_completed_rows = conn.execute(
            "SELECT id, completed_at FROM follow_ups WHERE base_status = 'completed' AND completed_at IS NOT NULL;"
        ).fetchall()

    # Track jobs with submitted/active post-submission attempt cleanly
    jobs_with_active_post_submit: set[int] = {
        int(r["job_id"])
        for r in app_rows
        if str(r["current_status"]) in _ACTIVE_POST_SUBMIT_STATES
    }

    total_jobs = len(job_rows)
    active_jobs = 0
    expired_or_closed_jobs = 0
    eligible_jobs = 0
    ineligible_jobs = 0
    needs_review_jobs = 0
    unassessed_jobs = 0
    jobs_awaiting_application = 0

    for j in job_rows:
        jid = int(j["id"])
        deadline_d = parse_utc_iso_to_local_date(j["deadline_at"], resolved_tz)
        is_closed_or_expired = (not bool(j["is_active"])) or (
            deadline_d is not None and deadline_d < today_local
        )
        if is_closed_or_expired:
            expired_or_closed_jobs += 1
        else:
            active_jobs += 1

        elig_status = latest_elig.get(jid)
        if elig_status == "eligible":
            eligible_jobs += 1
            if not is_closed_or_expired and jid not in jobs_with_active_post_submit:
                jobs_awaiting_application += 1
        elif elig_status == "ineligible":
            ineligible_jobs += 1
        elif elig_status in {"needs_review", "unknown"}:
            needs_review_jobs += 1
        else:
            unassessed_jobs += 1

    by_status = {spec.id: 0 for spec in CANONICAL_APPLICATION_STATES}
    active_apps = 0
    pre_apply_apps = 0
    submitted_app_ids: set[int] = set()
    response_app_ids: set[int] = set()
    assessment_app_ids: set[int] = set()
    interview_app_ids: set[int] = set()
    final_app_ids: set[int] = set()
    offer_app_ids: set[int] = set()

    for a in app_rows:
        aid = int(a["id"])
        st = str(a["current_status"])
        by_status[st] = by_status.get(st, 0) + 1
        if st in _PRE_APPLY_STATES:
            pre_apply_apps += 1
        if a["applied_at"] or st in _SUBMITTED_PLUS_STATES:
            submitted_app_ids.add(aid)
        spec = STATE_MAP[st]  # type: ignore[index]
        is_finalized_offer = st == "offer" and a["outcome_disposition"] in {
            "offer_accepted",
            "offer_declined",
        }
        if not spec.is_terminal and not is_finalized_offer:
            active_apps += 1

    for ev in event_rows:
        aid = int(ev["application_id"])
        new_st = str(ev["new_state"])
        if new_st in _SUBMITTED_PLUS_STATES:
            submitted_app_ids.add(aid)
        if new_st in _RESPONSE_PLUS_STATES:
            response_app_ids.add(aid)
        if new_st == "assessment":
            assessment_app_ids.add(aid)
        if new_st in _INTERVIEW_PLUS_STATES:
            interview_app_ids.add(aid)
        if new_st in _FINAL_PLUS_STATES:
            final_app_ids.add(aid)
        if new_st == "offer":
            offer_app_ids.add(aid)

    apps_stats = ApplicationsKPIStats(
        total_applications=len(app_rows),
        pre_apply_count=pre_apply_apps,
        submitted_count=len(submitted_app_ids),
        active_applications=active_apps,
        recruiter_responses=len(response_app_ids),
        assessments_current=by_status["assessment"],
        assessments_reached=len(assessment_app_ids),
        interviews_current=(
            by_status["technical_interview"]
            + by_status["hr_interview"]
            + by_status["final_round"]
        ),
        interviews_reached=len(interview_app_ids),
        final_rounds_current=by_status["final_round"],
        final_rounds_reached=len(final_app_ids),
        offers_current=by_status["offer"],
        offers_reached=len(offer_app_ids),
        rejections=by_status["rejected"],
        withdrawn=by_status["withdrawn"],
        ghosted=by_status["ghosted"],
        job_closed=by_status["job_closed"],
        on_hold=by_status["on_hold"],
        by_status=by_status,
    )

    fu_queue = get_dashboard_action_queue(db, now_utc=now_utc)
    fu_stats = FollowUpsKPIStats(
        due_today=fu_queue.counts.due_today,
        overdue=fu_queue.counts.overdue,
        upcoming=fu_queue.counts.upcoming,
        completed=fu_queue.counts.completed,
        snoozed=fu_queue.counts.snoozed,
        dismissed=fu_queue.counts.dismissed,
        stale=fu_queue.counts.stale,
    )

    # Period activity & prior-window comparison
    if p_from is not None or p_to is not None:
        win_start = p_from or (today_local - timedelta(days=29))
        win_end = p_to or today_local
        span_days = (win_end - win_start).days + 1
        prev_end = win_start - timedelta(days=1)
        prev_start = prev_end - timedelta(days=span_days - 1)
        period_label = f"{win_start.isoformat()} to {win_end.isoformat()}"
    else:
        win_start = None
        win_end = None
        # For trend deltas when viewing lifetime, compare trailing 7 days vs prior 7 days cleanly
        curr7_end = today_local
        curr7_start = today_local - timedelta(days=6)
        prev_end = curr7_start - timedelta(days=1)
        prev_start = prev_end - timedelta(days=6)
        period_label = "Lifetime (trailing 7d vs prior 7d deltas)"

    def _count_window(
        items_dates: list[date | None], start: date | None, end: date | None
    ) -> int:
        return sum(1 for d in items_dates if _in_date_range(d, start, end))

    job_dates = [parse_utc_iso_to_local_date(j["created_at"], resolved_tz) for j in job_rows]
    company_dates = [parse_utc_iso_to_local_date(c["created_at"], resolved_tz) for c in company_rows]
    app_created_dates = [parse_utc_iso_to_local_date(a["created_at"], resolved_tz) for a in app_rows]
    app_submitted_dates = [
        parse_utc_iso_to_local_date(a["applied_at"], resolved_tz)
        for a in app_rows
        if a["applied_at"] is not None
    ]
    transition_dates = [
        parse_utc_iso_to_local_date(ev["occurred_at"], resolved_tz)
        for ev in event_rows
        if ev["event_type"] == "state_transition"
    ]
    interview_sched_dates = [
        parse_utc_iso_to_local_date(ev["occurred_at"], resolved_tz)
        for ev in event_rows
        if ev["new_state"] in _INTERVIEW_ROUND_STATES
    ]
    fu_done_dates = [
        parse_utc_iso_to_local_date(f["completed_at"], resolved_tz) for f in fu_completed_rows
    ]

    act_start = win_start
    act_end = win_end
    career_activity = CareerActivityKPIStats(
        period_label=period_label,
        date_from=act_start.isoformat() if act_start else None,
        date_to=act_end.isoformat() if act_end else None,
        new_jobs_imported=_count_window(job_dates, act_start, act_end),
        companies_added=_count_window(company_dates, act_start, act_end),
        applications_created=_count_window(app_created_dates, act_start, act_end),
        applications_submitted=_count_window(app_submitted_dates, act_start, act_end),
        application_transitions=_count_window(transition_dates, act_start, act_end),
        interviews_scheduled=_count_window(interview_sched_dates, act_start, act_end),
        followups_completed=_count_window(fu_done_dates, act_start, act_end),
    )

    cmp_start = win_start if (p_from or p_to) else curr7_start
    cmp_end = win_end if (p_from or p_to) else curr7_end

    # Only report trend percentages when at least one record actually existed before cmp_start
    all_record_dates = [
        d
        for d in (
            job_dates
            + app_submitted_dates
            + interview_sched_dates
            + fu_done_dates
            + app_created_dates
        )
        if d is not None
    ]
    earliest_record = min(all_record_dates) if all_record_dates else None
    has_prior_history = earliest_record is not None and earliest_record < cmp_start

    comparisons = MetricComparisons(
        jobs_imported=_build_period_delta(
            _count_window(job_dates, cmp_start, cmp_end),
            _count_window(job_dates, prev_start, prev_end),
            has_prior_history=has_prior_history,
        ),
        applications_submitted=_build_period_delta(
            _count_window(app_submitted_dates, cmp_start, cmp_end),
            _count_window(app_submitted_dates, prev_start, prev_end),
            has_prior_history=has_prior_history,
        ),
        interviews_scheduled=_build_period_delta(
            _count_window(interview_sched_dates, cmp_start, cmp_end),
            _count_window(interview_sched_dates, prev_start, prev_end),
            has_prior_history=has_prior_history,
        ),
        followups_completed=_build_period_delta(
            _count_window(fu_done_dates, cmp_start, cmp_end),
            _count_window(fu_done_dates, prev_start, prev_end),
            has_prior_history=has_prior_history,
        ),
    )

    unavailable = [
        UnavailableModuleMetric(
            key="tailored_resumes",
            label="Tailored Resume Versions",
            planned_phase="Phase 7",
            reason="Resume Intelligence (.tex tailoring & PDF QA) is not built until Phase 7.",
        ),
        UnavailableModuleMetric(
            key="github_projects",
            label="Verified GitHub Projects",
            planned_phase="Phase 5",
            reason="GitHub Portfolio discovery & code analyzer are not built until Phase 5.",
        ),
        UnavailableModuleMetric(
            key="mock_interviews",
            label="Mock Interview Sessions",
            planned_phase="Phase 9",
            reason="Interactive Interview Center is not built until Phase 9.",
        ),
    ]

    return AnalyticsKPIResponse(
        timezone=resolved_tz,
        today_local=today_local.isoformat(),
        computed_at=computed_at,
        date_from=act_start.isoformat() if act_start else None,
        date_to=act_end.isoformat() if act_end else None,
        jobs=JobsKPIStats(
            total_jobs=total_jobs,
            active_jobs=active_jobs,
            eligible_jobs=eligible_jobs,
            ineligible_jobs=ineligible_jobs,
            needs_review_jobs=needs_review_jobs,
            unassessed_jobs=unassessed_jobs,
            jobs_awaiting_application=jobs_awaiting_application,
            expired_or_closed_jobs=expired_or_closed_jobs,
        ),
        applications=apps_stats,
        follow_ups=fu_stats,
        career_activity=career_activity,
        comparisons=comparisons,
        unavailable_modules=unavailable,
    )


def get_funnel(
    db: DatabaseManager,
    *,
    tz: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    now_utc: datetime | None = None,
) -> ApplicationFunnelResponse:
    """Compute transparent 10-stage funnel keeping Job counts strictly separate from Distinct Application counts."""
    resolved_tz, _today_local, p_from, p_to = _resolve_tz_and_dates(
        db, tz=tz, date_from=date_from, date_to=date_to, now_utc=now_utc
    )
    computed_at = utc_now_iso()

    with db.connection() as conn:
        job_rows = conn.execute("SELECT id, created_at FROM jobs;").fetchall()
        latest_elig = _fetch_latest_elig_map(conn)
        app_rows = conn.execute(
            "SELECT id, job_id, applied_at, current_status, created_at FROM applications;"
        ).fetchall()
        event_rows = conn.execute(
            "SELECT application_id, new_state FROM application_events;"
        ).fetchall()

    selected_job_ids = {
        int(j["id"])
        for j in job_rows
        if _in_date_range(
            parse_utc_iso_to_local_date(j["created_at"], resolved_tz), p_from, p_to
        )
    }
    selected_app_rows = [
        a
        for a in app_rows
        if _in_date_range(
            parse_utc_iso_to_local_date(a["created_at"], resolved_tz), p_from, p_to
        )
    ]
    selected_app_ids = {int(a["id"]) for a in selected_app_rows}

    states_by_app: dict[int, set[str]] = defaultdict(set)
    for a in selected_app_rows:
        aid = int(a["id"])
        states_by_app[aid].add(str(a["current_status"]))
        if a["applied_at"]:
            states_by_app[aid].add("applied")
    for ev in event_rows:
        aid = int(ev["application_id"])
        if aid in selected_app_ids:
            states_by_app[aid].add(str(ev["new_state"]))

    # Entity = JOB (Stages 1-3)
    jobs_discovered = len(selected_job_ids)
    jobs_shortlisted_set = {
        int(a["job_id"])
        for a in app_rows
        if int(a["job_id"]) in selected_job_ids
        and (
            str(a["current_status"]) in _SHORTLISTED_PLUS_STATES
            or bool(states_by_app.get(int(a["id"]), set()) & _SHORTLISTED_PLUS_STATES)
        )
    }
    # Include jobs with any application row created in cohort for job_to_application conversion
    jobs_with_any_app = {
        int(a["job_id"]) for a in app_rows if int(a["job_id"]) in selected_job_ids
    }
    jobs_shortlisted = len(jobs_shortlisted_set)
    jobs_eligible = sum(
        1 for jid in selected_job_ids if latest_elig.get(jid) == "eligible"
    )

    # Entity = APPLICATION (Stages 4-10, historical cumulative via application_events)
    apps_created = len(selected_app_ids)
    apps_submitted = sum(
        1 for aid in selected_app_ids if states_by_app[aid] & _SUBMITTED_PLUS_STATES
    )
    apps_responses = sum(
        1 for aid in selected_app_ids if states_by_app[aid] & _RESPONSE_PLUS_STATES
    )
    apps_assessments = sum(
        1 for aid in selected_app_ids if "assessment" in states_by_app[aid]
    )
    apps_interviews = sum(
        1 for aid in selected_app_ids if states_by_app[aid] & _INTERVIEW_PLUS_STATES
    )
    apps_final_rounds = sum(
        1 for aid in selected_app_ids if states_by_app[aid] & _FINAL_PLUS_STATES
    )
    apps_offers = sum(1 for aid in selected_app_ids if "offer" in states_by_app[aid])

    stages: list[FunnelStageItem] = [
        FunnelStageItem(
            stage_key="jobs_discovered",
            label="Jobs Discovered",
            entity="job",
            count=jobs_discovered,
            step_conversion_pct=100.0 if jobs_discovered > 0 else None,
            cumulative_pct=100.0 if jobs_discovered > 0 else None,
            filter_href="/jobs",
            definition="Distinct imported/saved jobs in selected timeframe.",
        ),
        FunnelStageItem(
            stage_key="jobs_shortlisted",
            label="Jobs Shortlisted",
            entity="job",
            count=jobs_shortlisted,
            step_conversion_pct=_safe_rate(jobs_shortlisted, jobs_discovered)[0],
            cumulative_pct=_safe_rate(jobs_shortlisted, jobs_discovered)[0],
            filter_href="/applications?status=shortlisted",
            definition="Distinct jobs that reached shortlisted or further pursuit states.",
        ),
        FunnelStageItem(
            stage_key="jobs_eligible",
            label="Jobs Eligible",
            entity="job",
            count=jobs_eligible,
            step_conversion_pct=_safe_rate(jobs_eligible, jobs_discovered)[0],
            cumulative_pct=_safe_rate(jobs_eligible, jobs_discovered)[0],
            filter_href="/jobs?eligibility=eligible",
            definition="Distinct jobs whose latest deterministic eligibility assessment is 'eligible'.",
        ),
        FunnelStageItem(
            stage_key="applications_created",
            label="Applications Created",
            entity="application",
            count=apps_created,
            step_conversion_pct=None,  # Cross-entity boundary: applications != jobs (multi-attempt safe)
            cumulative_pct=100.0 if apps_created > 0 else None,
            filter_href="/applications",
            definition="Distinct tracked application attempts initiated (multi-attempt separate from job count).",
        ),
        FunnelStageItem(
            stage_key="applications_submitted",
            label="Applications Submitted",
            entity="application",
            count=apps_submitted,
            step_conversion_pct=_safe_rate(apps_submitted, apps_created)[0],
            cumulative_pct=_safe_rate(apps_submitted, apps_created)[0],
            filter_href="/applications?status=applied",
            definition="Distinct applications that reached 'applied' or post-submission states via application_events.",
        ),
        FunnelStageItem(
            stage_key="recruiter_responses",
            label="Recruiter Responses",
            entity="application",
            count=apps_responses,
            step_conversion_pct=_safe_rate(apps_responses, apps_submitted)[0],
            cumulative_pct=_safe_rate(apps_responses, apps_submitted)[0],
            filter_href="/applications?status=recruiter_screening",
            definition="Distinct applications reaching recruiter_screening or subsequent interview/offer stages.",
        ),
        FunnelStageItem(
            stage_key="assessments",
            label="Assessments Reached",
            entity="application",
            count=apps_assessments,
            step_conversion_pct=_safe_rate(apps_assessments, apps_submitted)[0],
            cumulative_pct=_safe_rate(apps_assessments, apps_submitted)[0],
            filter_href="/applications?status=assessment",
            definition="Distinct applications whose immutable event history entered the 'assessment' stage.",
        ),
        FunnelStageItem(
            stage_key="interviews",
            label="Interviews Reached",
            entity="application",
            count=apps_interviews,
            step_conversion_pct=_safe_rate(apps_interviews, apps_responses)[0],
            cumulative_pct=_safe_rate(apps_interviews, apps_submitted)[0],
            filter_href="/applications?status=technical_interview",
            definition="Distinct applications reaching technical_interview, hr_interview, final_round, or offer.",
        ),
        FunnelStageItem(
            stage_key="final_rounds",
            label="Final Rounds",
            entity="application",
            count=apps_final_rounds,
            step_conversion_pct=_safe_rate(apps_final_rounds, apps_interviews)[0],
            cumulative_pct=_safe_rate(apps_final_rounds, apps_submitted)[0],
            filter_href="/applications?status=final_round",
            definition="Distinct applications reaching final_round or offer via event history.",
        ),
        FunnelStageItem(
            stage_key="offers",
            label="Offers Received",
            entity="application",
            count=apps_offers,
            step_conversion_pct=_safe_rate(apps_offers, apps_final_rounds)[0],
            cumulative_pct=_safe_rate(apps_offers, apps_submitted)[0],
            filter_href="/applications?status=offer",
            definition="Distinct applications reaching 'offer' state.",
        ),
    ]

    r1, s1 = _safe_rate(len(jobs_with_any_app), jobs_discovered)
    r2, s2 = _safe_rate(apps_responses, apps_submitted)
    r3, s3 = _safe_rate(apps_interviews, apps_responses)
    r4, s4 = _safe_rate(apps_offers, apps_interviews)
    r5, s5 = _safe_rate(apps_offers, apps_submitted)

    conversions = [
        ConversionRateMetric(
            key="job_to_application",
            label="Job-to-Application Rate",
            numerator=len(jobs_with_any_app),
            denominator=jobs_discovered,
            numerator_label="Distinct jobs with >=1 tracked application",
            denominator_label="Total jobs discovered",
            rate_pct=r1,
            status=s1,  # type: ignore[arg-type]
            formula_note="Both numerator and denominator count distinct jobs (excludes repeat attempts per job).",
        ),
        ConversionRateMetric(
            key="application_to_response",
            label="Application-to-Response Rate",
            numerator=apps_responses,
            denominator=apps_submitted,
            numerator_label="Distinct applications with recruiter response+",
            denominator_label="Distinct submitted applications",
            rate_pct=r2,
            status=s2,  # type: ignore[arg-type]
            formula_note="Historical cumulative stage traversal via application_events.",
        ),
        ConversionRateMetric(
            key="response_to_interview",
            label="Response-to-Interview Rate",
            numerator=apps_interviews,
            denominator=apps_responses,
            numerator_label="Distinct applications reaching interviews",
            denominator_label="Distinct applications with recruiter response+",
            rate_pct=r3,
            status=s3,  # type: ignore[arg-type]
            formula_note="Uses cumulative event history so later rejections retain interview reach.",
        ),
        ConversionRateMetric(
            key="interview_to_offer",
            label="Interview-to-Offer Rate",
            numerator=apps_offers,
            denominator=apps_interviews,
            numerator_label="Distinct applications reaching offer",
            denominator_label="Distinct applications reaching interviews",
            rate_pct=r4,
            status=s4,  # type: ignore[arg-type]
            formula_note="Null when zero interviews reached.",
        ),
        ConversionRateMetric(
            key="application_to_offer",
            label="Application-to-Offer Rate",
            numerator=apps_offers,
            denominator=apps_submitted,
            numerator_label="Distinct applications reaching offer",
            denominator_label="Distinct submitted applications",
            rate_pct=r5,
            status=s5,  # type: ignore[arg-type]
            formula_note="End-to-end offer conversion over submitted attempts.",
        ),
    ]

    return ApplicationFunnelResponse(
        timezone=resolved_tz,
        computed_at=computed_at,
        date_from=p_from.isoformat() if p_from else None,
        date_to=p_to.isoformat() if p_to else None,
        entity_note=(
            "Stages 1-3 count distinct jobs; stages 4-10 count distinct application attempts using append-only application_events history so progressed/rejected applications remain accurately credited."
        ),
        stages=stages,
        conversions=conversions,
    )


def get_weekly_activity(
    db: DatabaseManager,
    *,
    weeks: int = 8,
    tz: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    now_utc: datetime | None = None,
) -> WeeklyActivityResponse:
    """Group career actions into Monday-Sunday weeks using user's configured timezone."""
    if weeks < 1 or weeks > 52:
        raise BadRequestError("weeks must be between 1 and 52.")
    resolved_tz, today_local, p_from, p_to = _resolve_tz_and_dates(
        db, tz=tz, date_from=date_from, date_to=date_to, now_utc=now_utc
    )
    computed_at = utc_now_iso()

    end_anchor = p_to or today_local
    end_week_monday = end_anchor - timedelta(days=end_anchor.weekday())
    if p_from is not None:
        start_week_monday = p_from - timedelta(days=p_from.weekday())
    else:
        start_week_monday = end_week_monday - timedelta(weeks=weeks - 1)

    if start_week_monday > end_week_monday:
        start_week_monday = end_week_monday

    # Build contiguous empty week map [start_week_monday .. end_week_monday]
    buckets: dict[date, dict[str, int]] = {}
    cursor = start_week_monday
    while cursor <= end_week_monday and len(buckets) < 52:
        buckets[cursor] = {
            "jobs_discovered": 0,
            "applications_created": 0,
            "applications_submitted": 0,
            "recruiter_responses": 0,
            "interviews": 0,
            "offers": 0,
            "followups_completed": 0,
        }
        cursor += timedelta(weeks=1)

    with db.connection() as conn:
        job_rows = conn.execute("SELECT created_at FROM jobs;").fetchall()
        app_rows = conn.execute("SELECT created_at FROM applications;").fetchall()
        event_rows = conn.execute(
            "SELECT application_id, new_state, occurred_at FROM application_events;"
        ).fetchall()
        fu_rows = conn.execute(
            "SELECT completed_at FROM follow_ups WHERE base_status = 'completed' AND completed_at IS NOT NULL;"
        ).fetchall()

    def _add_to_bucket(ts: str | None, field: str) -> None:
        d = parse_utc_iso_to_local_date(ts, resolved_tz)
        if d is None:
            return
        if p_from and d < p_from:
            return
        if p_to and d > p_to:
            return
        wk = d - timedelta(days=d.weekday())
        if wk in buckets:
            buckets[wk][field] += 1

    for r in job_rows:
        _add_to_bucket(r["created_at"], "jobs_discovered")
    for r in app_rows:
        _add_to_bucket(r["created_at"], "applications_created")

    # Deduplicate same application hitting same milestone stage twice in events
    seen_app_stage: set[tuple[int, str]] = set()
    for ev in event_rows:
        aid = int(ev["application_id"])
        st = str(ev["new_state"])
        if st == "applied" and (aid, "applied") not in seen_app_stage:
            seen_app_stage.add((aid, "applied"))
            _add_to_bucket(ev["occurred_at"], "applications_submitted")
        elif st == "recruiter_screening" and (aid, "recruiter_screening") not in seen_app_stage:
            seen_app_stage.add((aid, "recruiter_screening"))
            _add_to_bucket(ev["occurred_at"], "recruiter_responses")
        elif st in _INTERVIEW_ROUND_STATES and (aid, f"interview:{st}") not in seen_app_stage:
            seen_app_stage.add((aid, f"interview:{st}"))
            _add_to_bucket(ev["occurred_at"], "interviews")
        elif st == "offer" and (aid, "offer") not in seen_app_stage:
            seen_app_stage.add((aid, "offer"))
            _add_to_bucket(ev["occurred_at"], "offers")

    for r in fu_rows:
        _add_to_bucket(r["completed_at"], "followups_completed")

    series = [
        WeeklyActivityPoint(
            week_start=wk.isoformat(),
            week_end=(wk + timedelta(days=6)).isoformat(),
            label=wk.strftime("%b %d"),
            **counts,
        )
        for wk, counts in sorted(buckets.items())
    ]
    return WeeklyActivityResponse(
        timezone=resolved_tz,
        today_local=today_local.isoformat(),
        computed_at=computed_at,
        weeks_requested=weeks,
        date_from=start_week_monday.isoformat(),
        date_to=(end_week_monday + timedelta(days=6)).isoformat(),
        series=series,
    )


def get_eligible_job_queue(
    db: DatabaseManager,
    *,
    eligibility_filter: str = "eligible",
    fit_tier: str | None = None,
    closing_soon: bool = False,
    sort_by: str = "priority",
    sort_order: str = "desc",
    limit: int = 20,
    offset: int = 0,
    tz: str | None = None,
    now_utc: datetime | None = None,
) -> EligibleQueueResponse:
    """Return prioritized actionable opportunities excluding jobs already actively applied to or closed."""
    if eligibility_filter not in {"eligible", "needs_review", "all_actionable"}:
        raise BadRequestError(
            "eligibility_filter must be 'eligible', 'needs_review', or 'all_actionable'."
        )
    if sort_by not in _ELIGIBLE_QUEUE_SORT_ALLOWLIST:
        raise BadRequestError(
            f"Unsupported sort_by '{sort_by}'. Allowed: {sorted(_ELIGIBLE_QUEUE_SORT_ALLOWLIST)}."
        )
    if sort_order not in {"asc", "desc"}:
        raise BadRequestError("sort_order must be 'asc' or 'desc'.")

    resolved_tz, today_local, _, _ = _resolve_tz_and_dates(
        db, tz=tz, now_utc=now_utc
    )
    computed_at = utc_now_iso()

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
                SELECT jfa.job_id, jfa.fit_score, jfa.data_confidence_pct, jfa.priority_recommendation
                FROM job_fit_assessments jfa
                INNER JOIN (
                    SELECT job_id, MAX(id) AS max_id FROM job_fit_assessments GROUP BY job_id
                ) m ON m.max_id = jfa.id
            )
            SELECT
                j.id AS job_id,
                j.company_id,
                j.company_name,
                j.title,
                j.location,
                j.work_mode,
                j.employment_type,
                j.canonical_url,
                j.deadline_at,
                j.created_at AS imported_at,
                le.overall_status AS elig_status,
                lf.fit_score,
                lf.data_confidence_pct,
                lf.priority_recommendation,
                pre.id AS pre_apply_app_id,
                pre.current_status AS pre_apply_status
            FROM jobs j
            LEFT JOIN latest_elig le ON le.job_id = j.id
            LEFT JOIN latest_fit lf ON lf.job_id = j.id
            LEFT JOIN applications pre ON pre.job_id = j.id
                AND pre.current_status IN ('discovered', 'shortlisted', 'preparing', 'ready_to_apply')
            WHERE j.is_active = 1
              AND NOT EXISTS (
                  SELECT 1 FROM applications a
                  WHERE a.job_id = j.id
                    AND a.current_status IN (
                        'applied', 'assessment', 'recruiter_screening',
                        'technical_interview', 'hr_interview', 'final_round',
                        'offer', 'on_hold'
                    )
              );
            """
        ).fetchall()

    candidates: list[EligibleQueueJobItem] = []
    for r in rows:
        elig = str(r["elig_status"]) if r["elig_status"] else "unknown"
        if elig == "ineligible":
            continue
        if eligibility_filter == "eligible" and elig != "eligible":
            continue
        if eligibility_filter == "needs_review" and elig not in {"needs_review", "unknown"}:
            continue

        deadline_d = parse_utc_iso_to_local_date(r["deadline_at"], resolved_tz)
        days_left: int | None = None
        if deadline_d is not None:
            days_left = (deadline_d - today_local).days
            if days_left < 0:
                continue  # Expired posting excluded automatically
        if closing_soon and (days_left is None or days_left > 7):
            continue

        fit_val = float(r["fit_score"]) if r["fit_score"] is not None else None
        conf_val = float(r["data_confidence_pct"]) if r["data_confidence_pct"] is not None else None

        if fit_tier == "high" and (fit_val is None or fit_val < 75.0):
            continue
        if fit_tier == "medium" and (fit_val is None or fit_val < 50.0 or fit_val >= 75.0):
            continue
        if fit_tier == "low" and (fit_val is None or fit_val >= 50.0):
            continue

        has_draft = r["pre_apply_app_id"] is not None
        draft_status = str(r["pre_apply_status"]) if r["pre_apply_status"] else None

        if elig in {"needs_review", "unknown"}:
            next_action = "Confirm ambiguous requirements & re-run Eligibility"
        elif fit_val is None:
            next_action = "Calculate Job-Fit Score"
        elif days_left is not None and days_left <= 3:
            next_action = f"Urgent: deadline in {days_left}d — Submit application"
        elif has_draft:
            next_action = f"Advance {draft_status.replace('_', ' ')} application to Applied"  # type: ignore[union-attr]
        else:
            next_action = "Start Application & Tailor Prep"

        # Deterministic ranking score
        urgency_boost = 0.0
        if days_left is not None and days_left <= 7:
            urgency_boost = max(0.0, (8 - days_left) * 2.5)
        elig_bonus = 15.0 if elig == "eligible" else 0.0
        base_fit = fit_val if fit_val is not None else 40.0
        conf_bonus = (conf_val * 0.05) if conf_val is not None else 0.0
        rank_score = round(base_fit + urgency_boost + elig_bonus + conf_bonus, 2)

        candidates.append(
            EligibleQueueJobItem(
                job_id=int(r["job_id"]),
                company_id=int(r["company_id"]) if r["company_id"] is not None else None,
                company_name=r["company_name"],
                title=r["title"],
                location=r["location"],
                work_mode=r["work_mode"],
                employment_type=r["employment_type"],
                canonical_url=r["canonical_url"],
                eligibility_status=elig,  # type: ignore[arg-type]
                fit_score=fit_val,
                data_confidence_pct=conf_val,
                priority_recommendation=r["priority_recommendation"],
                has_draft_application=has_draft,
                draft_application_id=int(r["pre_apply_app_id"]) if has_draft else None,
                draft_application_status=draft_status,
                deadline_at=r["deadline_at"],
                days_until_deadline=days_left,
                imported_at=r["imported_at"],
                suggested_next_action=next_action,
                priority_rank_score=rank_score,
            )
        )

    reverse = sort_order == "desc"
    if sort_by == "priority":
        candidates.sort(
            key=lambda x: (x.priority_rank_score, x.job_id), reverse=reverse
        )
    elif sort_by == "fit_score":
        candidates.sort(
            key=lambda x: (x.fit_score if x.fit_score is not None else -1.0, x.job_id),
            reverse=reverse,
        )
    elif sort_by == "deadline":
        candidates.sort(
            key=lambda x: (
                x.days_until_deadline if x.days_until_deadline is not None else 99999,
                -x.job_id if not reverse else x.job_id,
            ),
            reverse=reverse,
        )
    elif sort_by == "imported_at":
        candidates.sort(key=lambda x: (x.imported_at, x.job_id), reverse=reverse)
    elif sort_by == "company":
        candidates.sort(
            key=lambda x: (x.company_name.lower(), x.job_id), reverse=reverse
        )

    total = len(candidates)
    paged = candidates[offset : offset + limit]
    return EligibleQueueResponse(
        timezone=resolved_tz,
        today_local=today_local.isoformat(),
        computed_at=computed_at,
        eligibility_filter=eligibility_filter,  # type: ignore[arg-type]
        fit_tier=fit_tier,
        closing_soon=closing_soon,
        total=total,
        limit=limit,
        offset=offset,
        priority_rule=(
            "priority_rank = COALESCE(fit_score, 40) + eligible_bonus(15) + urgency_boost(<=20 within 7d deadline) + 0.05*confidence%"
        ),
        items=paged,
    )


def get_recent_application_activity(
    db: DatabaseManager, *, limit: int = 12
) -> list[RecentApplicationActivityItem]:
    """Return latest immutable application events joined with application snapshots."""
    with db.connection() as conn:
        rows = conn.execute(
            """
            SELECT
                e.id AS event_id,
                e.application_id,
                a.job_id,
                a.job_title_snapshot,
                a.company_name_snapshot,
                e.event_type,
                e.previous_state,
                e.new_state,
                e.notes,
                e.occurred_at
            FROM application_events e
            INNER JOIN applications a ON a.id = e.application_id
            ORDER BY e.occurred_at DESC, e.id DESC
            LIMIT ?;
            """,
            (limit,),
        ).fetchall()

    result: list[RecentApplicationActivityItem] = []
    for r in rows:
        st = str(r["new_state"])
        label = STATE_MAP[st].label if st in STATE_MAP else st  # type: ignore[index]
        result.append(
            RecentApplicationActivityItem(
                event_id=int(r["event_id"]),
                application_id=int(r["application_id"]),
                job_id=int(r["job_id"]),
                job_title_snapshot=r["job_title_snapshot"],
                company_name_snapshot=r["company_name_snapshot"],
                event_type=r["event_type"],
                previous_state=r["previous_state"],
                new_state=st,
                state_label=label,
                notes=r["notes"],
                occurred_at=r["occurred_at"],
            )
        )
    return result


def get_analytics_overview(
    db: DatabaseManager,
    *,
    tz: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    weeks: int = 8,
    now_utc: datetime | None = None,
) -> AnalyticsOverviewResponse:
    """Single-call aggregate overview response composing KPIs, funnel, weekly chart, queue, follow-ups, and recent activity."""
    resolved_tz, today_local, _, _ = _resolve_tz_and_dates(
        db, tz=tz, date_from=date_from, date_to=date_to, now_utc=now_utc
    )
    computed_at = utc_now_iso()
    kpis = get_kpis(db, tz=resolved_tz, date_from=date_from, date_to=date_to, now_utc=now_utc)
    funnel = get_funnel(db, tz=resolved_tz, date_from=date_from, date_to=date_to, now_utc=now_utc)
    activity = get_weekly_activity(
        db, weeks=weeks, tz=resolved_tz, date_from=date_from, date_to=date_to, now_utc=now_utc
    )
    eligible_queue = get_eligible_job_queue(
        db, eligibility_filter="all_actionable", limit=15, offset=0, tz=resolved_tz, now_utc=now_utc
    )
    follow_ups_queue = get_dashboard_action_queue(db, now_utc=now_utc)
    recent_activity = get_recent_application_activity(db, limit=12)

    return AnalyticsOverviewResponse(
        timezone=resolved_tz,
        today_local=today_local.isoformat(),
        computed_at=computed_at,
        kpis=kpis,
        funnel=funnel,
        activity=activity,
        eligible_queue=eligible_queue,
        follow_ups_queue=follow_ups_queue,
        recent_application_activity=recent_activity,
    )
