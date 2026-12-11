"""P12.01 Conversion, Role Category, Job Source, Resume-Version & Response-Time Analytics Service.

Strict truthfulness & non-inflation guarantees:
- All metrics are computed deterministically from SQLite tables using configured timezone rules.
- Never invents missing timestamps, sources, resume links, or category classifications.
- Explicitly distinguishes applications started vs formally submitted vs confirmed submitted vs uncertain submission.
- Separates unanswered applications from 0-day responses and counts recorded response times only from genuine
  incoming interactions or confirmed lifecycle response transitions.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
import re
import sqlite3
from statistics import median
from urllib.parse import urlparse

from app.core.exceptions import BadRequestError, NotFoundError
from app.core.helpers import (
    parse_utc_iso_to_local_date,
    resolve_timezone,
    today_in_timezone,
    utc_now_iso,
    validate_iso_date,
)
from app.db import DatabaseManager
from app.schemas.career_analytics import (
    AnalyticsDataQualityReport,
    AnalyticsFilterEcho,
    CareerAnalyticsDashboardResponse,
    CareerConversionFunnelResponse,
    CareerSummaryOverview,
    CareerTrendPoint,
    ConversionTransitionMetric,
    JobRoleClassificationItem,
    JobSourceAnalyticsResponse,
    JobSourceStatsItem,
    PeriodPresetChoice,
    RateRatioOut,
    ResponseTimeAnalyticsResponse,
    ResponseTimeMetricStats,
    ResponseTimeObservationSample,
    ResumeVersionAnalyticsItem,
    ResumeVersionAnalyticsResponse,
    RoleCategoryAnalyticsResponse,
    RoleCategoryChoice,
    RoleCategoryStatsItem,
    RoleClassificationUpdateRequest,
)
from app.services.application_states import CANONICAL_APPLICATION_STATES
from app.services.followups_service import get_dashboard_action_queue
from app.services.settings_service import load_preferences

_PRE_APPLY_STATES = frozenset({"discovered", "shortlisted", "preparing", "ready_to_apply"})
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
_SUBMITTED_STATES = frozenset(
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
_RESPONSE_STATES = frozenset(
    {"recruiter_screening", "technical_interview", "hr_interview", "final_round", "offer"}
)
_INTERVIEW_ROUND_STATES = frozenset({"technical_interview", "hr_interview", "final_round"})
_INTERVIEW_OR_OFFER_STATES = frozenset({"technical_interview", "hr_interview", "final_round", "offer"})
_TERMINAL_OUTCOME_STATES = frozenset({"rejected", "ghosted", "withdrawn", "job_closed"})
_GENUINE_INCOMING_INTERACTION_TYPES = frozenset(
    {"email_received", "linkedin_response_received", "phone_call", "meeting", "interview_conversation"}
)

_ROLE_REGEXES: tuple[tuple[RoleCategoryChoice, re.Pattern[str]], ...] = (
    ("AI/ML", re.compile(r"\b(ai|ml|machine\s+learning|deep\s+learning|llm|genai|nlp|computer\s+vision|mlops)\b", re.I)),
    ("Data/Analytics", re.compile(r"\b(data\s+scientist|data\s+engineer|data\s+analyst|analytics|bi\s+engineer|etl)\b", re.I)),
    ("Python Development", re.compile(r"\bpython\b", re.I)),
    ("Backend Development", re.compile(r"\b(backend|back[\s-]?end|server[\s-]?side|api\s+engineer|distributed\s+systems)\b", re.I)),
    ("Full-Stack / Web", re.compile(r"\b(full[\s-]?stack|frontend|front[\s-]?end|web\s+developer|react|next\.?js|typescript)\b", re.I)),
    ("Software Engineering", re.compile(r"\b(software\s+engineer|software\s+developer|sde|swe|application\s+developer)\b", re.I)),
)

_PRESET_DAYS: dict[str, int] = {
    "30d": 29,
    "90d": 89,
    "6m": 182,
    "12m": 364,
}


def _rate_ratio(numerator: int, denominator: int) -> RateRatioOut:
    if denominator <= 0:
        return RateRatioOut(numerator=numerator, denominator=denominator, rate_pct=None)
    return RateRatioOut(
        numerator=numerator,
        denominator=denominator,
        rate_pct=round((numerator / denominator) * 100.0, 1),
    )


def _parse_utc_dt(ts_iso: str | None) -> datetime | None:
    if not ts_iso or not str(ts_iso).strip():
        return None
    raw = str(ts_iso).strip()
    if len(raw) == 10 and raw[4] == "-" and raw[7] == "-":
        try:
            return datetime.fromisoformat(raw + "T00:00:00+00:00")
        except ValueError:
            return None
    try:
        norm = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
        dt = datetime.fromisoformat(norm)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _resolve_filters(
    db: DatabaseManager,
    *,
    period_preset: PeriodPresetChoice = "all",
    date_from: str | None = None,
    date_to: str | None = None,
    tz: str | None = None,
    company_id: int | None = None,
    role_category: RoleCategoryChoice | None = None,
    source: str | None = None,
    application_status: str | None = None,
    resume_version_id: int | None = None,
    now_utc: datetime | None = None,
) -> tuple[AnalyticsFilterEcho, date | None, date | None]:
    prefs = load_preferences(db)
    resolved_tz = (tz or prefs.timezone).strip()
    try:
        resolve_timezone(resolved_tz)
    except ValueError as exc:
        raise BadRequestError(str(exc)) from exc

    today_local = today_in_timezone(resolved_tz, now_utc)
    eff_preset: PeriodPresetChoice = period_preset
    parsed_from: date | None = None
    parsed_to: date | None = None

    if date_from or date_to:
        eff_preset = "custom"
        if date_from:
            try:
                iso_f = validate_iso_date(date_from, "date_from")
                parsed_from = date.fromisoformat(iso_f) if iso_f else None
            except ValueError as exc:
                raise BadRequestError(str(exc)) from exc
        if date_to:
            try:
                iso_t = validate_iso_date(date_to, "date_to")
                parsed_to = date.fromisoformat(iso_t) if iso_t else None
            except ValueError as exc:
                raise BadRequestError(str(exc)) from exc
        if parsed_from and parsed_to and parsed_from > parsed_to:
            raise BadRequestError("date_from cannot be later than date_to.")
    elif eff_preset in _PRESET_DAYS:
        parsed_to = today_local
        parsed_from = today_local - timedelta(days=_PRESET_DAYS[eff_preset])
    elif eff_preset == "custom":
        raise BadRequestError("Provide date_from and/or date_to when period_preset='custom'.")

    if parsed_from or parsed_to:
        start_s = parsed_from.isoformat() if parsed_from else "earliest"
        end_s = parsed_to.isoformat() if parsed_to else today_local.isoformat()
        boundary_note = f"Local calendar dates {start_s} to {end_s} inclusive evaluated in {resolved_tz}"
    else:
        boundary_note = f"All recorded history evaluated in {resolved_tz}"

    cleaned_source = source.strip() if source and source.strip() else None
    cleaned_status = application_status.strip() if application_status and application_status.strip() else None
    echo = AnalyticsFilterEcho(
        period_preset=eff_preset,
        timezone=resolved_tz,
        today_local=today_local.isoformat(),
        date_from=parsed_from.isoformat() if parsed_from else None,
        date_to=parsed_to.isoformat() if parsed_to else None,
        boundary_note=boundary_note,
        company_id=company_id,
        role_category=role_category,
        source=cleaned_source,
        application_status=cleaned_status,
        resume_version_id=resume_version_id,
    )
    return echo, parsed_from, parsed_to


def _in_range(d: date | None, start: date | None, end: date | None) -> bool:
    if start is None and end is None:
        return True
    if d is None:
        return False
    if start is not None and d < start:
        return False
    if end is not None and d > end:
        return False
    return True


def _classify_role_auto(title: str | None) -> tuple[RoleCategoryChoice, str]:
    raw = (title or "").strip()
    if not raw:
        return "Unclassified", "low"
    for category, pat in _ROLE_REGEXES:
        if pat.search(raw):
            return category, "high" if category != "Software Engineering" else "medium"
    return "Unclassified", "low"


def _infer_ats_platform_from_url(url: str | None) -> str | None:
    if not url:
        return None
    host = (urlparse(url).hostname or "").lower()
    if "greenhouse" in host:
        return "greenhouse"
    if "lever.co" in host:
        return "lever"
    if "ashbyhq" in host:
        return "ashby"
    return None


def _resolve_job_source(
    job_row: sqlite3.Row,
    feed_links: list[sqlite3.Row],
    ats_links: list[sqlite3.Row],
    csv_links: list[sqlite3.Row],
    manual_sources: list[sqlite3.Row],
    form_snaps: list[sqlite3.Row],
) -> tuple[str, str]:
    """Return (discovery_source, ats_platform) cleanly without inventing unrecorded values."""
    ats_platform = "Unknown/Unrecorded"
    for al in ats_links:
        ats_platform = str(al["provider"]).lower()
        break
    if ats_platform == "Unknown/Unrecorded":
        for fs in form_snaps:
            plat = str(fs["platform"] or "").lower()
            if plat in {"greenhouse", "lever", "ashby"}:
                ats_platform = plat
                break
    if ats_platform == "Unknown/Unrecorded":
        inferred = _infer_ats_platform_from_url(job_row["canonical_url"])
        if inferred:
            ats_platform = inferred

    if feed_links:
        return str(feed_links[0]["source_provider"]).lower(), ats_platform
    if csv_links:
        return "csv_import", ats_platform
    if ats_links:
        return f"ats_{str(ats_links[0]['provider']).lower()}", ats_platform
    if manual_sources:
        sn = (manual_sources[0]["source_name"] or "").strip()
        if sn and sn.lower() not in {"unknown", "unrecorded", "none"}:
            return sn.lower(), ats_platform
        return "Unknown/Unrecorded", ats_platform
    im = (job_row["import_method"] or "").strip().lower()
    if im in {"url_fetch", "manual_paste", "manual_entry"}:
        return im, ats_platform
    return "Unknown/Unrecorded", ats_platform


def _build_snapshot_dataset(
    db: DatabaseManager,
    echo: AnalyticsFilterEcho,
    p_from: date | None,
    p_to: date | None,
) -> dict:
    tz_name = echo.timezone
    with db.connection() as conn:
        jobs_raw = conn.execute("SELECT * FROM jobs ORDER BY id ASC;").fetchall()
        overrides = {
            int(r["job_id"]): r
            for r in conn.execute("SELECT * FROM job_role_classifications;").fetchall()
        }
        companies = {
            int(r["id"]): str(r["name"])
            for r in conn.execute("SELECT id, name FROM companies;").fetchall()
        }
        feed_links_by_job: dict[int, list[sqlite3.Row]] = defaultdict(list)
        for r in conn.execute("SELECT * FROM job_source_links ORDER BY id ASC;").fetchall():
            feed_links_by_job[int(r["job_id"])].append(r)
        ats_links_by_job: dict[int, list[sqlite3.Row]] = defaultdict(list)
        for r in conn.execute("SELECT * FROM ats_posting_links ORDER BY id ASC;").fetchall():
            ats_links_by_job[int(r["job_id"])].append(r)
        csv_by_job: dict[int, list[sqlite3.Row]] = defaultdict(list)
        for r in conn.execute("SELECT * FROM csv_import_rows WHERE imported_job_id IS NOT NULL ORDER BY id ASC;").fetchall():
            csv_by_job[int(r["imported_job_id"])].append(r)
        jsrc_by_job: dict[int, list[sqlite3.Row]] = defaultdict(list)
        for r in conn.execute("SELECT * FROM job_sources ORDER BY id DESC;").fetchall():
            jsrc_by_job[int(r["job_id"])].append(r)
        fsnap_by_job: dict[int, list[sqlite3.Row]] = defaultdict(list)
        for r in conn.execute("SELECT job_id, platform FROM form_analysis_snapshots ORDER BY id DESC;").fetchall():
            fsnap_by_job[int(r["job_id"])].append(r)

        apps_raw = conn.execute("SELECT * FROM applications ORDER BY id ASC;").fetchall()
        events_by_app: dict[int, list[sqlite3.Row]] = defaultdict(list)
        for ev in conn.execute(
            "SELECT * FROM application_events ORDER BY occurred_at ASC, id ASC;"
        ).fetchall():
            events_by_app[int(ev["application_id"])].append(ev)

        sub_ver_by_app: dict[int, sqlite3.Row] = {}
        for sv in conn.execute(
            "SELECT * FROM submission_verifications ORDER BY updated_at ASC, id ASC;"
        ).fetchall():
            sub_ver_by_app[int(sv["application_id"])] = sv

        interactions_by_app: dict[int, list[sqlite3.Row]] = defaultdict(list)
        for ci in conn.execute(
            "SELECT * FROM contact_interactions WHERE application_id IS NOT NULL ORDER BY interaction_at ASC, id ASC;"
        ).fetchall():
            interactions_by_app[int(ci["application_id"])].append(ci)

        resume_versions = conn.execute(
            "SELECT * FROM resume_tailored_versions ORDER BY id ASC;"
        ).fetchall()

    # Classify roles & resolve sources for all jobs cleanly
    job_info: dict[int, dict] = {}
    rv_by_id = {int(rv["id"]): rv for rv in resume_versions}
    rv_by_linked_app = {
        int(rv["linked_application_id"]): int(rv["id"])
        for rv in resume_versions
        if rv["linked_application_id"] is not None
    }

    for j in jobs_raw:
        jid = int(j["id"])
        ov = overrides.get(jid)
        if ov is not None:
            role_cat: RoleCategoryChoice = ov["role_category"]  # type: ignore[assignment]
            role_src = str(ov["classification_source"])
            role_conf = str(ov["confidence"])
            role_reason = ov["reason"]
            role_updated = ov["updated_at"]
        else:
            role_cat, role_conf = _classify_role_auto(j["title"])
            role_src = "auto_keyword"
            role_reason = None
            role_updated = None

        disc_src, ats_plat = _resolve_job_source(
            j,
            feed_links_by_job.get(jid, []),
            ats_links_by_job.get(jid, []),
            csv_by_job.get(jid, []),
            jsrc_by_job.get(jid, []),
            fsnap_by_job.get(jid, []),
        )
        source_key = (
            f"{disc_src} ({ats_plat})"
            if ats_plat != "Unknown/Unrecorded" and disc_src != f"ats_{ats_plat}"
            else disc_src
        )
        created_local = parse_utc_iso_to_local_date(j["created_at"], tz_name)
        job_info[jid] = {
            "row": j,
            "id": jid,
            "company_id": int(j["company_id"]) if j["company_id"] is not None else None,
            "company_name": str(j["company_name"]),
            "title": str(j["title"]),
            "role_category": role_cat,
            "role_source": role_src,
            "role_confidence": role_conf,
            "role_reason": role_reason,
            "role_updated": role_updated,
            "discovery_source": disc_src,
            "ats_platform": ats_plat,
            "source_key": source_key,
            "created_local": created_local,
        }

    def _resolve_app_resume_key(app_row: sqlite3.Row) -> tuple[str, int | None]:
        aid = int(app_row["id"])
        if aid in rv_by_linked_app:
            rid = rv_by_linked_app[aid]
            return f"tailored:{rid}", rid
        ref = (app_row["resume_version_ref"] or "").strip()
        if not ref:
            return "Unknown/Unlinked", None
        m_id = re.match(r"^(?:tailored:|rv:|v_id:)(\d+)$", ref, re.I)
        if m_id:
            rid = int(m_id.group(1))
            if rid in rv_by_id:
                return f"tailored:{rid}", rid
        m_vnum = re.match(r"^v?(\d+)$", ref, re.I)
        if m_vnum:
            vnum = int(m_vnum.group(1))
            for rv in resume_versions:
                if int(rv["job_id"]) == int(app_row["job_id"]) and int(rv["version_number"]) == vnum:
                    rid = int(rv["id"])
                    return f"tailored:{rid}", rid
        for rv in resume_versions:
            if ref == str(rv["compiled_pdf_rel_path"] or ""):
                rid = int(rv["id"])
                return f"tailored:{rid}", rid
        return f"custom:{ref}", None

    app_info: list[dict] = []
    for a in apps_raw:
        aid = int(a["id"])
        jid = int(a["job_id"])
        jmeta = job_info.get(jid)
        evs = events_by_app.get(aid, [])
        sv = sub_ver_by_app.get(aid)
        ints = interactions_by_app.get(aid, [])
        res_key, res_vid = _resolve_app_resume_key(a)

        states_reached: set[str] = {str(a["current_status"])}
        if a["applied_at"]:
            states_reached.add("applied")
        for ev in evs:
            states_reached.add(str(ev["new_state"]))

        shortlisted_reached = bool(states_reached & _SHORTLISTED_PLUS_STATES)
        raw_submitted = bool(a["applied_at"]) or bool(states_reached & _SUBMITTED_STATES)
        # Never treat pure autofill pre-submit draft or pre-apply withdrawn/closed as submitted
        if str(a["current_status"]) in _PRE_APPLY_STATES and not a["applied_at"]:
            raw_submitted = bool(states_reached & _SUBMITTED_STATES)

        is_uncertain_sub = False
        is_confirmed_sub = False
        if sv is not None:
            vstate = str(sv["verification_state"])
            if vstate == "submission_status_unknown" and not bool(sv["user_manually_verified"]):
                # Only remain uncertain unless user formally advanced past applied into confirmed recruiter/interview stage
                if not bool(states_reached & (_RESPONSE_STATES | _INTERVIEW_OR_OFFER_STATES)):
                    is_uncertain_sub = True
            elif vstate in {"verified_submitted", "likely_submitted"} or bool(sv["user_manually_verified"]):
                is_confirmed_sub = True

        if raw_submitted and not is_uncertain_sub:
            is_confirmed_sub = True
        if is_uncertain_sub and raw_submitted:
            # Count distinct uncertain attempt cleanly without inflating confirmed submissions
            is_confirmed_sub = False

        # Genuine incoming interactions for this application
        genuine_incoming = [
            ci
            for ci in ints
            if str(ci["direction"]) == "incoming"
            and str(ci["interaction_type"]) in _GENUINE_INCOMING_INTERACTION_TYPES
        ]
        # Recorded response from lifecycle response+ stages (excluding pure notes) or verified incoming contact
        has_lifecycle_response = bool(states_reached & _RESPONSE_STATES)
        has_response = has_lifecycle_response or bool(genuine_incoming)
        has_interview = bool(states_reached & _INTERVIEW_OR_OFFER_STATES)
        has_offer = "offer" in states_reached
        is_accepted = str(a["current_status"]) == "offer" and str(a["outcome_disposition"]) == "offer_accepted"

        # Occurrence timestamps
        sub_at_iso: str | None = a["applied_at"]
        sub_src: str | None = "applications.applied_at" if a["applied_at"] else None
        if not sub_at_iso:
            for ev in evs:
                if str(ev["new_state"]) == "applied" and str(ev["event_type"]) in {"created", "state_transition"}:
                    sub_at_iso = str(ev["occurred_at"])
                    sub_src = "application_events.occurred_at(applied)"
                    break
        if not sub_at_iso and sv is not None and is_confirmed_sub:
            sub_at_iso = str(sv["updated_at"])
            sub_src = "submission_verifications.updated_at"

        app_created_local = parse_utc_iso_to_local_date(a["created_at"], tz_name)
        app_applied_local = parse_utc_iso_to_local_date(sub_at_iso, tz_name) if sub_at_iso else None
        effective_local = app_applied_local or app_created_local

        app_info.append(
            {
                "row": a,
                "id": aid,
                "job_id": jid,
                "company_id": int(a["company_id"]) if a["company_id"] is not None else (jmeta["company_id"] if jmeta else None),
                "company_name": str(a["company_name_snapshot"]),
                "job_title": str(a["job_title_snapshot"]),
                "current_status": str(a["current_status"]),
                "role_category": jmeta["role_category"] if jmeta else "Unclassified",
                "discovery_source": (a["application_source"].strip().lower() if a["application_source"] and str(a["application_source"]).strip() else (jmeta["discovery_source"] if jmeta else "Unknown/Unrecorded")),
                "ats_platform": jmeta["ats_platform"] if jmeta else "Unknown/Unrecorded",
                "source_key": jmeta["source_key"] if jmeta else "Unknown/Unrecorded",
                "resume_key": res_key,
                "resume_version_id": res_vid,
                "states_reached": states_reached,
                "shortlisted_reached": shortlisted_reached,
                "submitted": raw_submitted,
                "confirmed_submitted": is_confirmed_sub,
                "uncertain_submission": is_uncertain_sub,
                "has_response": has_response,
                "has_interview": has_interview,
                "has_offer": has_offer,
                "is_accepted": is_accepted,
                "events": evs,
                "interactions": ints,
                "genuine_incoming": genuine_incoming,
                "sub_at_iso": sub_at_iso,
                "sub_src": sub_src,
                "created_local": app_created_local,
                "effective_local": effective_local,
            }
        )

    # Filter matching helper
    def _job_matches_static(jm: dict) -> bool:
        if echo.company_id is not None and jm["company_id"] != echo.company_id:
            return False
        if echo.role_category is not None and jm["role_category"] != echo.role_category:
            return False
        if echo.source is not None and echo.source.lower() not in {
            jm["discovery_source"].lower(),
            jm["ats_platform"].lower(),
            jm["source_key"].lower(),
        }:
            return False
        return True

    def _app_matches(am: dict) -> bool:
        if echo.company_id is not None and am["company_id"] != echo.company_id:
            return False
        if echo.role_category is not None and am["role_category"] != echo.role_category:
            return False
        if echo.source is not None and echo.source.lower() not in {
            am["discovery_source"].lower(),
            am["ats_platform"].lower(),
            am["source_key"].lower(),
        }:
            return False
        if echo.application_status is not None and am["current_status"] != echo.application_status:
            return False
        if echo.resume_version_id is not None and am["resume_version_id"] != echo.resume_version_id:
            return False
        if not _in_range(am["effective_local"], p_from, p_to):
            return False
        return True

    filtered_jobs = [
        jm for jm in job_info.values()
        if _job_matches_static(jm) and _in_range(jm["created_local"], p_from, p_to)
    ]
    filtered_apps = [am for am in app_info if _app_matches(am)]

    # If application_status or resume_version_id is selected, restrict filtered_jobs cohort to those matching jobs or retain all static matching jobs cleanly
    if echo.application_status is not None or echo.resume_version_id is not None:
        matched_jids = {am["job_id"] for am in filtered_apps}
        filtered_jobs = [jm for jm in filtered_jobs if jm["id"] in matched_jids]

    return {
        "companies": companies,
        "job_info": job_info,
        "filtered_jobs": filtered_jobs,
        "all_apps": app_info,
        "filtered_apps": filtered_apps,
        "resume_versions": resume_versions,
        "rv_by_id": rv_by_id,
    }


def _compute_funnel_and_summary(
    db: DatabaseManager,
    echo: AnalyticsFilterEcho,
    p_from: date | None,
    p_to: date | None,
    ds: dict,
) -> CareerConversionFunnelResponse:
    fjobs = ds["filtered_jobs"]
    fapps = ds["filtered_apps"]
    fu_queue = get_dashboard_action_queue(db)

    apps_by_job: dict[int, list[dict]] = defaultdict(list)
    for am in ds["all_apps"]:
        apps_by_job[am["job_id"]].append(am)

    filtered_job_ids = {jm["id"] for jm in fjobs}
    jobs_discovered = len(filtered_job_ids)
    jobs_shortlisted_ids = {
        jid
        for jid in filtered_job_ids
        if any(a["shortlisted_reached"] for a in apps_by_job.get(jid, []))
    }
    jobs_shortlisted = len(jobs_shortlisted_ids)
    jobs_shortlisted_applied = sum(
        1
        for jid in jobs_shortlisted_ids
        if any(a["confirmed_submitted"] for a in apps_by_job.get(jid, []))
    )

    apps_started = len(fapps)
    apps_submitted = sum(1 for a in fapps if a["submitted"])
    apps_confirmed = sum(1 for a in fapps if a["confirmed_submitted"])
    apps_uncertain = sum(1 for a in fapps if a["uncertain_submission"])
    # Denominator for response/interview progression excludes uncertain unconfirmed records
    apps_responded = sum(1 for a in fapps if a["confirmed_submitted"] and a["has_response"])
    apps_responded_any = sum(1 for a in fapps if a["has_response"])
    apps_interviews_from_resp = sum(1 for a in fapps if a["has_response"] and a["has_interview"])
    apps_interviews = sum(1 for a in fapps if a["has_interview"])
    apps_offers_from_int = sum(1 for a in fapps if a["has_interview"] and a["has_offer"])
    apps_offers = sum(1 for a in fapps if a["has_offer"])
    apps_accepted = sum(1 for a in fapps if a["is_accepted"])
    apps_rejections = sum(1 for a in fapps if a["current_status"] == "rejected")
    apps_withdrawals = sum(1 for a in fapps if a["current_status"] == "withdrawn")
    apps_pending = sum(
        1 for a in fapps if a["current_status"] in (_PRE_APPLY_STATES | {"applied", "assessment", "on_hold"})
    )

    dist = {spec.id: 0 for spec in CANONICAL_APPLICATION_STATES}
    for a in fapps:
        st = a["current_status"]
        dist[st] = dist.get(st, 0) + 1

    summary = CareerSummaryOverview(
        jobs_discovered=jobs_discovered,
        jobs_shortlisted=jobs_shortlisted,
        applications_started=apps_started,
        applications_submitted=apps_submitted,
        applications_confirmed_submitted=apps_confirmed,
        applications_uncertain_submission=apps_uncertain,
        applications_with_responses=apps_responded_any,
        interviews=apps_interviews,
        offers=apps_offers,
        offers_accepted=apps_accepted,
        rejections=apps_rejections,
        withdrawals=apps_withdrawals,
        pending_applications=apps_pending,
        upcoming_followups=fu_queue.counts.upcoming,
        overdue_followups=fu_queue.counts.overdue,
        pipeline_stage_distribution=dist,
    )

    date_range_label = (
        f"{echo.date_from or 'earliest'} to {echo.date_to or echo.today_local} ({echo.timezone})"
        if (p_from or p_to)
        else f"All recorded history ({echo.timezone})"
    )

    def _make_conv(
        *,
        key: str,
        label: str,
        from_stage: str,
        to_stage: str,
        entity: str,
        num: int,
        denom: int,
        method: str,
        coverage: str,
    ) -> ConversionTransitionMetric:
        rr = _rate_ratio(num, denom)
        return ConversionTransitionMetric(
            key=key,
            label=label,
            from_stage=from_stage,
            to_stage=to_stage,
            entity=entity,  # type: ignore[arg-type]
            numerator=num,
            denominator=denom,
            rate_pct=rr.rate_pct,
            status="computed" if denom > 0 else "unavailable_insufficient_data",
            date_range=date_range_label,
            cohort_method=method,
            data_coverage_note=coverage,
        )

    transitions = [
        _make_conv(
            key="discovered_to_shortlisted",
            label="Discovered -> Shortlisted",
            from_stage="jobs_discovered",
            to_stage="jobs_shortlisted",
            entity="job",
            num=jobs_shortlisted,
            denom=jobs_discovered,
            method="Distinct cohort jobs with >=1 application reaching shortlisted or post-shortlist state.",
            coverage=f"{jobs_discovered} discovered job(s) in filter window.",
        ),
        _make_conv(
            key="shortlisted_to_applied",
            label="Shortlisted -> Applied",
            from_stage="jobs_shortlisted",
            to_stage="confirmed_applied",
            entity="job",
            num=jobs_shortlisted_applied,
            denom=jobs_shortlisted,
            method="Distinct shortlisted jobs that reached confirmed submission (drafts & uncertain submissions excluded).",
            coverage=f"{jobs_shortlisted} shortlisted job(s); excludes pre-submit autofill drafts.",
        ),
        _make_conv(
            key="applied_to_responded",
            label="Applied -> Responded",
            from_stage="confirmed_submitted",
            to_stage="responded",
            entity="application",
            num=apps_responded,
            denom=apps_confirmed,
            method="Distinct confirmed-submitted application attempts with recorded response+ lifecycle stage or incoming interaction.",
            coverage=f"{apps_confirmed} confirmed submission(s); {apps_uncertain} uncertain excluded from denominator.",
        ),
        _make_conv(
            key="responded_to_interview",
            label="Responded -> Interview",
            from_stage="responded",
            to_stage="interview",
            entity="application",
            num=apps_interviews_from_resp,
            denom=apps_responded_any,
            method="Distinct responding application attempts reaching technical, HR, final round, or offer.",
            coverage=f"{apps_responded_any} application(s) with recorded response.",
        ),
        _make_conv(
            key="interview_to_offer",
            label="Interview -> Offer",
            from_stage="interview",
            to_stage="offer",
            entity="application",
            num=apps_offers_from_int,
            denom=apps_interviews,
            method="Distinct interviewed application attempts receiving an offer.",
            coverage=f"{apps_interviews} interviewed application(s).",
        ),
        _make_conv(
            key="offer_to_accepted",
            label="Offer -> Accepted",
            from_stage="offer",
            to_stage="accepted",
            entity="application",
            num=apps_accepted,
            denom=apps_offers,
            method="Distinct offer applications marked outcome_disposition = 'offer_accepted'.",
            coverage=f"{apps_offers} offer(s) recorded.",
        ),
    ]

    notes = [
        "Job counts (Discovered -> Shortlisted -> Applied) and distinct Application counts (Applied -> Responded -> Interview -> Offer -> Accepted) are kept separate.",
        "Drafts (discovered, shortlisted, preparing, ready_to_apply) and autofill sessions stopped at filled_pending_review are NEVER counted as submitted applications.",
    ]
    if apps_uncertain > 0:
        notes.append(
            f"{apps_uncertain} application(s) currently have uncertain submission verification (submission_status_unknown) and are excluded from confirmed submission conversion denominators."
        )

    return CareerConversionFunnelResponse(
        filters=echo,
        summary=summary,
        transitions=transitions,
        notes=notes,
    )


def _compute_role_analytics(
    echo: AnalyticsFilterEcho,
    ds: dict,
) -> RoleCategoryAnalyticsResponse:
    fjobs = ds["filtered_jobs"]
    fapps = ds["filtered_apps"]

    jobs_by_cat: dict[RoleCategoryChoice, list[dict]] = defaultdict(list)
    for jm in fjobs:
        jobs_by_cat[jm["role_category"]].append(jm)

    apps_by_cat: dict[RoleCategoryChoice, list[dict]] = defaultdict(list)
    for am in fapps:
        apps_by_cat[am["role_category"]].append(am)

    all_cats = sorted(set(jobs_by_cat.keys()) | set(apps_by_cat.keys()))
    categories: list[RoleCategoryStatsItem] = []
    for cat in all_cats:
        cjobs = jobs_by_cat.get(cat, [])
        capps = apps_by_cat.get(cat, [])
        sub = sum(1 for a in capps if a["submitted"])
        conf_sub = sum(1 for a in capps if a["confirmed_submitted"])
        resp = sum(1 for a in capps if a["confirmed_submitted"] and a["has_response"])
        inter = sum(1 for a in capps if a["confirmed_submitted"] and a["has_interview"])
        off = sum(1 for a in capps if a["confirmed_submitted"] and a["has_offer"])
        acc = sum(1 for a in capps if a["is_accepted"])
        rej = sum(1 for a in capps if a["current_status"] == "rejected")
        wd = sum(1 for a in capps if a["current_status"] == "withdrawn")
        pipe: dict[str, int] = {}
        for a in capps:
            st = a["current_status"]
            pipe[st] = pipe.get(st, 0) + 1
        categories.append(
            RoleCategoryStatsItem(
                role_category=cat,
                jobs_count=len(cjobs),
                applications_count=len(capps),
                submitted_count=sub,
                confirmed_submitted_count=conf_sub,
                responses_count=resp,
                interviews_count=inter,
                offers_count=off,
                accepted_count=acc,
                rejections_count=rej,
                withdrawals_count=wd,
                response_rate=_rate_ratio(resp, conf_sub),
                interview_rate=_rate_ratio(inter, conf_sub),
                offer_rate=_rate_ratio(off, conf_sub),
                pipeline_distribution=pipe,
            )
        )

    classifications = [
        JobRoleClassificationItem(
            job_id=jm["id"],
            title=jm["title"],
            company_name=jm["company_name"],
            role_category=jm["role_category"],
            classification_source=jm["role_source"],  # type: ignore[arg-type]
            confidence=jm["role_confidence"],  # type: ignore[arg-type]
            reason=jm["role_reason"],
            updated_at=jm["role_updated"],
        )
        for jm in fjobs
    ]
    return RoleCategoryAnalyticsResponse(
        filters=echo,
        categories=categories,
        job_classifications=classifications,
    )


def _compute_source_analytics(echo: AnalyticsFilterEcho, ds: dict) -> JobSourceAnalyticsResponse:
    fjobs = ds["filtered_jobs"]
    fapps = ds["filtered_apps"]
    apps_by_job: dict[int, list[dict]] = defaultdict(list)
    for a in fapps:
        apps_by_job[a["job_id"]].append(a)

    buckets: dict[tuple[str, str, str], dict] = {}
    for jm in fjobs:
        key = (jm["source_key"], jm["discovery_source"], jm["ats_platform"])
        b = buckets.setdefault(
            key,
            {"jobs": 0, "shortlisted": 0, "sub": 0, "conf_sub": 0, "resp": 0, "int": 0, "off": 0},
        )
        b["jobs"] += 1
        j_apps = apps_by_job.get(jm["id"], [])
        if any(a["shortlisted_reached"] for a in j_apps):
            b["shortlisted"] += 1
        for a in j_apps:
            if a["submitted"]:
                b["sub"] += 1
            if a["confirmed_submitted"]:
                b["conf_sub"] += 1
                if a["has_response"]:
                    b["resp"] += 1
                if a["has_interview"]:
                    b["int"] += 1
                if a["has_offer"]:
                    b["off"] += 1

    # Also capture filtered applications whose job fell outside filtered_jobs date range (e.g. imported earlier, applied later)
    seen_jids = {jm["id"] for jm in fjobs}
    for a in fapps:
        if a["job_id"] in seen_jids:
            continue
        key = (a["source_key"], a["discovery_source"], a["ats_platform"])
        b = buckets.setdefault(
            key,
            {"jobs": 0, "shortlisted": 0, "sub": 0, "conf_sub": 0, "resp": 0, "int": 0, "off": 0},
        )
        if a["submitted"]:
            b["sub"] += 1
        if a["confirmed_submitted"]:
            b["conf_sub"] += 1
            if a["has_response"]:
                b["resp"] += 1
            if a["has_interview"]:
                b["int"] += 1
            if a["has_offer"]:
                b["off"] += 1

    items = [
        JobSourceStatsItem(
            source_key=k[0],
            discovery_source=k[1],
            ats_platform=k[2],
            jobs_discovered=b["jobs"],
            jobs_shortlisted=b["shortlisted"],
            applications_submitted=b["sub"],
            confirmed_submitted=b["conf_sub"],
            responses_count=b["resp"],
            interviews_count=b["int"],
            offers_count=b["off"],
            response_rate=_rate_ratio(b["resp"], b["conf_sub"]),
            interview_rate=_rate_ratio(b["int"], b["conf_sub"]),
            offer_rate=_rate_ratio(b["off"], b["conf_sub"]),
        )
        for k, b in sorted(buckets.items(), key=lambda kv: (-kv[1]["jobs"], kv[0][0]))
    ]
    return JobSourceAnalyticsResponse(
        filters=echo,
        sources=items,
        notes=[
            "Discovery source (e.g., Remotive, Himalayas, Jobicy, CSV import, manual paste) is tracked separately from hosted ATS platform (Greenhouse, Lever, Ashby).",
            "Records lacking source attribution are grouped under Unknown/Unrecorded rather than inferred.",
        ],
    )


def _compute_resume_version_analytics(
    echo: AnalyticsFilterEcho,
    p_from: date | None,
    p_to: date | None,
    ds: dict,
) -> ResumeVersionAnalyticsResponse:
    tz_name = echo.timezone
    fapps = ds["filtered_apps"]
    rvs = ds["resume_versions"]
    job_info = ds["job_info"]

    filtered_rvs = []
    for rv in rvs:
        if echo.resume_version_id is not None and int(rv["id"]) != echo.resume_version_id:
            continue
        rv_job = job_info.get(int(rv["job_id"]))
        if echo.company_id is not None and int(rv["company_id"]) != echo.company_id:
            continue
        if echo.role_category is not None and rv_job and rv_job["role_category"] != echo.role_category:
            continue
        rv_dt = parse_utc_iso_to_local_date(rv["created_at"], tz_name)
        if not _in_range(rv_dt, p_from, p_to):
            continue
        filtered_rvs.append(rv)

    created_cnt = len(filtered_rvs)
    approved_cnt = sum(
        1 for rv in filtered_rvs if str(rv["version_status"]) in {"approved", "released"} or bool(rv["approved_by_user"])
    )
    released_cnt = sum(1 for rv in filtered_rvs if str(rv["version_status"]) == "released")

    apps_by_rkey: dict[str, list[dict]] = defaultdict(list)
    for a in fapps:
        apps_by_rkey[a["resume_key"]].append(a)

    items: list[ResumeVersionAnalyticsItem] = []
    associated_sub_total = 0
    unlinked_sub_total = 0

    for rv in filtered_rvs:
        rid = int(rv["id"])
        rkey = f"tailored:{rid}"
        linked_apps = apps_by_rkey.get(rkey, [])
        vstatus = str(rv["version_status"])
        is_approved = vstatus in {"approved", "released"} or bool(rv["approved_by_user"])
        is_released = vstatus == "released"
        sub = sum(1 for a in linked_apps if a["confirmed_submitted"])
        associated_sub_total += sub
        resp = sum(1 for a in linked_apps if a["confirmed_submitted"] and a["has_response"])
        inter = sum(1 for a in linked_apps if a["confirmed_submitted"] and a["has_interview"])
        off = sum(1 for a in linked_apps if a["confirmed_submitted"] and a["has_offer"])
        rej = sum(1 for a in linked_apps if a["current_status"] == "rejected")
        rv_job = job_info.get(int(rv["job_id"]))
        roles = sorted({a["role_category"] for a in linked_apps} or ({rv_job["role_category"]} if rv_job else set()))
        items.append(
            ResumeVersionAnalyticsItem(
                version_ref_key=rkey,
                resume_version_id=rid,
                version_label=f"v{rv['version_number']} (Job #{rv['job_id']}: {rv_job['title'] if rv_job else 'Unknown'})",
                job_id_origin=int(rv["job_id"]),
                version_status=vstatus,
                is_created=True,
                is_approved=is_approved,
                is_released=is_released,
                role_categories_targeted=roles,
                applications_associated=len(linked_apps),
                submitted_count=sub,
                responses_count=resp,
                interviews_count=inter,
                offers_count=off,
                rejections_count=rej,
                response_rate=_rate_ratio(resp, sub),
                interview_rate=_rate_ratio(inter, sub),
                offer_rate=_rate_ratio(off, sub),
                association_note=f"Explicitly linked to {len(linked_apps)} application(s) (n={sub} confirmed submitted). Observed association only.",
            )
        )

    # Custom or Unknown/Unlinked app buckets
    known_rkeys = {f"tailored:{int(rv['id'])}" for rv in filtered_rvs}
    for rkey, bucket_apps in sorted(apps_by_rkey.items()):
        if rkey in known_rkeys:
            continue
        sub = sum(1 for a in bucket_apps if a["confirmed_submitted"])
        if rkey == "Unknown/Unlinked":
            unlinked_sub_total += sub
            label = "Unknown/Unlinked"
            vstatus = "unlinked"
            note = "Submitted/tracked applications with no explicit tailored resume version reference. Workspace files are never guessed as submitted."
        else:
            associated_sub_total += sub
            label = rkey.removeprefix("custom:")
            vstatus = "external_ref"
            note = f"Matched via application resume_version_ref string ({label}); n={sub} confirmed submitted."
        resp = sum(1 for a in bucket_apps if a["confirmed_submitted"] and a["has_response"])
        inter = sum(1 for a in bucket_apps if a["confirmed_submitted"] and a["has_interview"])
        off = sum(1 for a in bucket_apps if a["confirmed_submitted"] and a["has_offer"])
        rej = sum(1 for a in bucket_apps if a["current_status"] == "rejected")
        roles = sorted({a["role_category"] for a in bucket_apps})
        items.append(
            ResumeVersionAnalyticsItem(
                version_ref_key=rkey,
                resume_version_id=None,
                version_label=label,
                version_status=vstatus,
                role_categories_targeted=roles,
                applications_associated=len(bucket_apps),
                submitted_count=sub,
                responses_count=resp,
                interviews_count=inter,
                offers_count=off,
                rejections_count=rej,
                response_rate=_rate_ratio(resp, sub),
                interview_rate=_rate_ratio(inter, sub),
                offer_rate=_rate_ratio(off, sub),
                association_note=note,
            )
        )

    return ResumeVersionAnalyticsResponse(
        filters=echo,
        versions_created_count=created_cnt,
        versions_approved_count=approved_cnt,
        versions_released_count=released_cnt,
        associated_submitted_apps_count=associated_sub_total,
        unlinked_submitted_apps_count=unlinked_sub_total,
        items=items,
        observational_disclaimer=(
            "Observed associations only across small samples; resume versions never claim causal proof of higher response rates, "
            "and workspace resume files are never assumed submitted unless explicitly linked to an application."
        ),
    )


def _summarize_durations(
    metric_key: str,
    label: str,
    samples: list[ResponseTimeObservationSample],
    missing_count: int,
    unanswered_count: int,
    date_range_label: str,
    methodology_note: str,
) -> ResponseTimeMetricStats:
    if not samples:
        return ResponseTimeMetricStats(
            metric_key=metric_key,
            label=label,
            median_days=None,
            mean_days=None,
            min_days=None,
            max_days=None,
            observation_count=0,
            missing_data_count=missing_count,
            unanswered_count=unanswered_count,
            date_range=date_range_label,
            methodology_note=methodology_note,
            samples=[],
        )
    vals = [s.days for s in samples]
    return ResponseTimeMetricStats(
        metric_key=metric_key,
        label=label,
        median_days=round(float(median(vals)), 2),
        mean_days=round(sum(vals) / len(vals), 2),
        min_days=round(min(vals), 2),
        max_days=round(max(vals), 2),
        observation_count=len(samples),
        missing_data_count=missing_count,
        unanswered_count=unanswered_count,
        date_range=date_range_label,
        methodology_note=methodology_note,
        samples=samples[:20],
    )


def _compute_response_times(
    echo: AnalyticsFilterEcho,
    p_from: date | None,
    p_to: date | None,
    ds: dict,
) -> ResponseTimeAnalyticsResponse:
    fapps = ds["filtered_apps"]
    date_range_label = (
        f"{echo.date_from or 'earliest'} to {echo.date_to or echo.today_local} ({echo.timezone})"
        if (p_from or p_to)
        else f"All recorded history ({echo.timezone})"
    )

    sub_to_resp_samples: list[ResponseTimeObservationSample] = []
    sub_to_int_samples: list[ResponseTimeObservationSample] = []
    sub_to_rej_samples: list[ResponseTimeObservationSample] = []
    incoming_to_next_samples: list[ResponseTimeObservationSample] = []

    sub_to_resp_missing = 0
    sub_to_int_missing = 0
    sub_to_rej_missing = 0
    incoming_next_missing = 0
    unanswered_count = 0

    for am in fapps:
        if not am["confirmed_submitted"]:
            continue
        sub_dt = _parse_utc_dt(am["sub_at_iso"])

        # Candidate genuine incoming response timestamps (event occurred_at vs genuine incoming interaction_at)
        incoming_candidates: list[tuple[datetime, str, str]] = []
        for ci in am["genuine_incoming"]:
            dt_ci = _parse_utc_dt(ci["interaction_at"])
            if dt_ci is not None:
                incoming_candidates.append((dt_ci, str(ci["interaction_at"]), f"contact_interactions:{ci['interaction_type']}"))
        for ev in am["events"]:
            if str(ev["new_state"]) in _RESPONSE_STATES and str(ev["event_type"]) in {
                "created",
                "state_transition",
                "interview",
                "outreach",
            }:
                dt_ev = _parse_utc_dt(ev["occurred_at"])
                if dt_ev is not None:
                    incoming_candidates.append((dt_ev, str(ev["occurred_at"]), f"application_events:{ev['new_state']}"))

        if not incoming_candidates and not am["has_interview"] and am["current_status"] != "rejected":
            unanswered_count += 1
        elif incoming_candidates:
            if sub_dt is None:
                sub_to_resp_missing += 1
            else:
                valid_resp = [c for c in incoming_candidates if c[0] >= sub_dt]
                if valid_resp:
                    earliest = min(valid_resp, key=lambda x: x[0])
                    days = round((earliest[0] - sub_dt).total_seconds() / 86400.0, 2)
                    sub_to_resp_samples.append(
                        ResponseTimeObservationSample(
                            application_id=am["id"],
                            job_id=am["job_id"],
                            company_name=am["company_name"],
                            job_title=am["job_title"],
                            days=days,
                            start_at=str(am["sub_at_iso"]),
                            end_at=earliest[1],
                            start_source=str(am["sub_src"] or "applied_at"),
                            end_source=earliest[2],
                        )
                    )
                else:
                    sub_to_resp_missing += 1

        # Submission -> interview invitation
        int_candidates: list[tuple[datetime, str, str]] = []
        for ev in am["events"]:
            if str(ev["new_state"]) in _INTERVIEW_ROUND_STATES and str(ev["event_type"]) in {
                "created",
                "state_transition",
                "interview",
            }:
                dt_ev = _parse_utc_dt(ev["occurred_at"])
                if dt_ev is not None:
                    int_candidates.append((dt_ev, str(ev["occurred_at"]), f"application_events:{ev['new_state']}"))
        if int_candidates:
            if sub_dt is None:
                sub_to_int_missing += 1
            else:
                valid_int = [c for c in int_candidates if c[0] >= sub_dt]
                if valid_int:
                    earliest = min(valid_int, key=lambda x: x[0])
                    days = round((earliest[0] - sub_dt).total_seconds() / 86400.0, 2)
                    sub_to_int_samples.append(
                        ResponseTimeObservationSample(
                            application_id=am["id"],
                            job_id=am["job_id"],
                            company_name=am["company_name"],
                            job_title=am["job_title"],
                            days=days,
                            start_at=str(am["sub_at_iso"]),
                            end_at=earliest[1],
                            start_source=str(am["sub_src"] or "applied_at"),
                            end_source=earliest[2],
                        )
                    )
                else:
                    sub_to_int_missing += 1

        # Submission -> rejection
        rej_candidates: list[tuple[datetime, str, str]] = []
        for ev in am["events"]:
            if str(ev["new_state"]) == "rejected" and str(ev["event_type"]) in {"created", "state_transition"}:
                dt_ev = _parse_utc_dt(ev["occurred_at"])
                if dt_ev is not None:
                    rej_candidates.append((dt_ev, str(ev["occurred_at"]), "application_events:rejected"))
        if rej_candidates:
            if sub_dt is None:
                sub_to_rej_missing += 1
            else:
                valid_rej = [c for c in rej_candidates if c[0] >= sub_dt]
                if valid_rej:
                    earliest = min(valid_rej, key=lambda x: x[0])
                    days = round((earliest[0] - sub_dt).total_seconds() / 86400.0, 2)
                    sub_to_rej_samples.append(
                        ResponseTimeObservationSample(
                            application_id=am["id"],
                            job_id=am["job_id"],
                            company_name=am["company_name"],
                            job_title=am["job_title"],
                            days=days,
                            start_at=str(am["sub_at_iso"]),
                            end_at=earliest[1],
                            start_source=str(am["sub_src"] or "applied_at"),
                            end_source=earliest[2],
                        )
                    )
                else:
                    sub_to_rej_missing += 1

        # Incoming recruiter response -> next recorded interaction on same application
        sorted_ints = sorted(
            [
                (dt, ci)
                for ci in am["interactions"]
                if (dt := _parse_utc_dt(ci["interaction_at"])) is not None
            ],
            key=lambda pair: (pair[0], int(pair[1]["id"])),
        )
        for idx, (dt_in, ci_in) in enumerate(sorted_ints):
            if str(ci_in["direction"]) == "incoming" and str(ci_in["interaction_type"]) in _GENUINE_INCOMING_INTERACTION_TYPES:
                later = [(d2, c2) for (d2, c2) in sorted_ints[idx + 1 :] if d2 >= dt_in]
                if later:
                    dt_next, ci_next = later[0]
                    days = round((dt_next - dt_in).total_seconds() / 86400.0, 2)
                    incoming_to_next_samples.append(
                        ResponseTimeObservationSample(
                            application_id=am["id"],
                            job_id=am["job_id"],
                            company_name=am["company_name"],
                            job_title=am["job_title"],
                            days=days,
                            start_at=str(ci_in["interaction_at"]),
                            end_at=str(ci_next["interaction_at"]),
                            start_source=f"incoming:{ci_in['interaction_type']}",
                            end_source=f"next:{ci_next['interaction_type']}",
                        )
                    )
                else:
                    incoming_next_missing += 1

    metrics = [
        _summarize_durations(
            "submission_to_first_response",
            "Submission to First Recorded Employer Response",
            sub_to_resp_samples,
            sub_to_resp_missing,
            unanswered_count,
            date_range_label,
            "Calculated from confirmed applied timestamp to earliest genuine incoming contact interaction or recruiter_screening/interview event. Unanswered apps stay separate.",
        ),
        _summarize_durations(
            "submission_to_interview",
            "Submission to Interview Invitation",
            sub_to_int_samples,
            sub_to_int_missing,
            unanswered_count,
            date_range_label,
            "Calculated from confirmed submission timestamp to earliest technical/HR/final interview transition timestamp.",
        ),
        _summarize_durations(
            "submission_to_rejection",
            "Submission to Recorded Rejection",
            sub_to_rej_samples,
            sub_to_rej_missing,
            0,
            date_range_label,
            "Calculated from confirmed submission timestamp to formal rejected event occurred_at.",
        ),
        _summarize_durations(
            "incoming_response_to_next_interaction",
            "Incoming Recruiter Response to Next Interaction",
            incoming_to_next_samples,
            incoming_next_missing,
            0,
            date_range_label,
            "Calculated between genuine incoming contact_interactions timestamp and next recorded interaction on the same application.",
        ),
    ]
    return ResponseTimeAnalyticsResponse(
        filters=echo,
        metrics=metrics,
        unanswered_applications_count=unanswered_count,
        recorded_response_disclaimer=(
            "Recorded response time only: JOB OS measures elapsed duration solely from logged interaction and event occurrence "
            "timestamps. Unanswered applications are never treated as 0-day responses."
        ),
    )


def _compute_trends_and_quality(
    echo: AnalyticsFilterEcho,
    p_from: date | None,
    p_to: date | None,
    ds: dict,
    resp: ResponseTimeAnalyticsResponse,
) -> tuple[list[CareerTrendPoint], AnalyticsDataQualityReport]:
    tz_name = echo.timezone
    today_local = date.fromisoformat(echo.today_local)
    end_d = p_to or today_local
    start_d = p_from or (end_d - timedelta(days=55))
    monday_end = end_d - timedelta(days=end_d.weekday())
    monday_start = start_d - timedelta(days=start_d.weekday())

    buckets: list[tuple[date, date]] = []
    cur = monday_start
    while cur <= monday_end and len(buckets) < 52:
        buckets.append((cur, cur + timedelta(days=6)))
        cur += timedelta(days=7)

    fjobs = ds["filtered_jobs"]
    fapps = ds["filtered_apps"]
    trend_points: list[CareerTrendPoint] = []
    for b_start, b_end in buckets:
        j_cnt = sum(1 for j in fjobs if _in_range(j["created_local"], b_start, b_end))
        a_sub = sum(
            1
            for a in fapps
            if a["confirmed_submitted"]
            and _in_range(parse_utc_iso_to_local_date(a["sub_at_iso"], tz_name), b_start, b_end)
        )
        r_cnt = sum(
            1
            for a in fapps
            if a["has_response"]
            and any(
                _in_range(parse_utc_iso_to_local_date(ci["interaction_at"], tz_name), b_start, b_end)
                for ci in a["genuine_incoming"]
            )
        )
        i_cnt = sum(
            1
            for a in fapps
            if any(
                str(ev["new_state"]) in _INTERVIEW_ROUND_STATES
                and _in_range(parse_utc_iso_to_local_date(ev["occurred_at"], tz_name), b_start, b_end)
                for ev in a["events"]
            )
        )
        trend_points.append(
            CareerTrendPoint(
                bucket_label=b_start.strftime("%b %d"),
                bucket_start=b_start.isoformat(),
                bucket_end=b_end.isoformat(),
                jobs_discovered=j_cnt,
                applications_submitted=a_sub,
                responses_recorded=r_cnt,
                interviews_reached=i_cnt,
            )
        )

    unk_src = sum(1 for j in fjobs if j["discovery_source"] == "Unknown/Unrecorded")
    uncls_role = sum(1 for j in fjobs if j["role_category"] == "Unclassified")
    conf_apps = [a for a in fapps if a["confirmed_submitted"]]
    missing_ts = sum(1 for a in conf_apps if not a["sub_at_iso"])
    unlinked_res = sum(1 for a in conf_apps if a["resume_key"] == "Unknown/Unlinked")
    linked_res = len(conf_apps) - unlinked_res
    with_resp = sum(1 for a in conf_apps if a["has_response"])
    uncertain_sub = sum(1 for a in fapps if a["uncertain_submission"])

    warnings: list[str] = []
    if len(fjobs) == 0 and len(fapps) == 0:
        warnings.append("No recorded jobs or applications match the current filters. Empty states reflect zero records.")
    if unk_src > 0:
        warnings.append(f"{unk_src} job(s) have Unknown/Unrecorded discovery source.")
    if uncls_role > 0:
        warnings.append(f"{uncls_role} job(s) fall under Unclassified role category; reclassify manually if desired.")
    if unlinked_res > 0:
        warnings.append(f"{unlinked_res} confirmed submitted application(s) are not linked to a specific resume version.")
    if missing_ts > 0:
        warnings.append(f"{missing_ts} confirmed submitted application(s) lack applied_at or transition timestamps.")
    if uncertain_sub > 0:
        warnings.append(f"{uncertain_sub} application(s) have uncertain submission verification (submission_status_unknown).")

    quality = AnalyticsDataQualityReport(
        total_jobs=len(fjobs),
        jobs_with_recorded_source=len(fjobs) - unk_src,
        jobs_unknown_source=unk_src,
        jobs_unclassified_role=uncls_role,
        total_applications=len(fapps),
        submitted_applications=sum(1 for a in fapps if a["submitted"]),
        confirmed_submitted_applications=len(conf_apps),
        uncertain_submission_applications=uncertain_sub,
        apps_missing_applied_at=missing_ts,
        submitted_apps_linked_resume=linked_res,
        submitted_apps_unlinked_resume=unlinked_res,
        submitted_apps_with_recorded_response=with_resp,
        submitted_apps_unanswered=resp.unanswered_applications_count,
        warnings=warnings,
    )
    return trend_points, quality


def get_career_conversion_funnel(
    db: DatabaseManager,
    *,
    period_preset: PeriodPresetChoice = "all",
    date_from: str | None = None,
    date_to: str | None = None,
    tz: str | None = None,
    company_id: int | None = None,
    role_category: RoleCategoryChoice | None = None,
    source: str | None = None,
    application_status: str | None = None,
    resume_version_id: int | None = None,
    now_utc: datetime | None = None,
) -> CareerConversionFunnelResponse:
    echo, p_from, p_to = _resolve_filters(
        db,
        period_preset=period_preset,
        date_from=date_from,
        date_to=date_to,
        tz=tz,
        company_id=company_id,
        role_category=role_category,
        source=source,
        application_status=application_status,
        resume_version_id=resume_version_id,
        now_utc=now_utc,
    )
    ds = _build_snapshot_dataset(db, echo, p_from, p_to)
    return _compute_funnel_and_summary(db, echo, p_from, p_to, ds)


def get_role_category_analytics(
    db: DatabaseManager,
    *,
    period_preset: PeriodPresetChoice = "all",
    date_from: str | None = None,
    date_to: str | None = None,
    tz: str | None = None,
    company_id: int | None = None,
    role_category: RoleCategoryChoice | None = None,
    source: str | None = None,
    application_status: str | None = None,
    resume_version_id: int | None = None,
    now_utc: datetime | None = None,
) -> RoleCategoryAnalyticsResponse:
    echo, p_from, p_to = _resolve_filters(
        db,
        period_preset=period_preset,
        date_from=date_from,
        date_to=date_to,
        tz=tz,
        company_id=company_id,
        role_category=role_category,
        source=source,
        application_status=application_status,
        resume_version_id=resume_version_id,
        now_utc=now_utc,
    )
    ds = _build_snapshot_dataset(db, echo, p_from, p_to)
    return _compute_role_analytics(echo, ds)


def update_job_role_classification(
    db: DatabaseManager,
    job_id: int,
    payload: RoleClassificationUpdateRequest,
) -> JobRoleClassificationItem:
    """Persist user role-category override WITHOUT altering the original jobs.title."""
    now_iso = utc_now_iso()
    with db.transaction() as conn:
        job = conn.execute("SELECT id, title, company_name FROM jobs WHERE id = ?;", (job_id,)).fetchone()
        if job is None:
            raise NotFoundError(f"Job id={job_id} does not exist.")
        conn.execute(
            """
            INSERT INTO job_role_classifications (
                job_id, role_category, classification_source, confidence,
                original_title_snapshot, reason, created_at, updated_at
            ) VALUES (?, ?, 'user_override', 'high', ?, ?, ?, ?)
            ON CONFLICT(job_id) DO UPDATE SET
                role_category = excluded.role_category,
                classification_source = 'user_override',
                confidence = 'high',
                original_title_snapshot = excluded.original_title_snapshot,
                reason = excluded.reason,
                updated_at = excluded.updated_at;
            """,
            (
                job_id,
                payload.role_category,
                str(job["title"]),
                payload.reason,
                now_iso,
                now_iso,
            ),
        )
    return JobRoleClassificationItem(
        job_id=job_id,
        title=str(job["title"]),
        company_name=str(job["company_name"]),
        role_category=payload.role_category,
        classification_source="user_override",
        confidence="high",
        reason=payload.reason,
        updated_at=now_iso,
    )


def get_job_source_analytics(
    db: DatabaseManager,
    *,
    period_preset: PeriodPresetChoice = "all",
    date_from: str | None = None,
    date_to: str | None = None,
    tz: str | None = None,
    company_id: int | None = None,
    role_category: RoleCategoryChoice | None = None,
    source: str | None = None,
    application_status: str | None = None,
    resume_version_id: int | None = None,
    now_utc: datetime | None = None,
) -> JobSourceAnalyticsResponse:
    echo, p_from, p_to = _resolve_filters(
        db,
        period_preset=period_preset,
        date_from=date_from,
        date_to=date_to,
        tz=tz,
        company_id=company_id,
        role_category=role_category,
        source=source,
        application_status=application_status,
        resume_version_id=resume_version_id,
        now_utc=now_utc,
    )
    ds = _build_snapshot_dataset(db, echo, p_from, p_to)
    return _compute_source_analytics(echo, ds)


def get_resume_version_analytics(
    db: DatabaseManager,
    *,
    period_preset: PeriodPresetChoice = "all",
    date_from: str | None = None,
    date_to: str | None = None,
    tz: str | None = None,
    company_id: int | None = None,
    role_category: RoleCategoryChoice | None = None,
    source: str | None = None,
    application_status: str | None = None,
    resume_version_id: int | None = None,
    now_utc: datetime | None = None,
) -> ResumeVersionAnalyticsResponse:
    echo, p_from, p_to = _resolve_filters(
        db,
        period_preset=period_preset,
        date_from=date_from,
        date_to=date_to,
        tz=tz,
        company_id=company_id,
        role_category=role_category,
        source=source,
        application_status=application_status,
        resume_version_id=resume_version_id,
        now_utc=now_utc,
    )
    ds = _build_snapshot_dataset(db, echo, p_from, p_to)
    return _compute_resume_version_analytics(echo, p_from, p_to, ds)


def get_response_time_analytics(
    db: DatabaseManager,
    *,
    period_preset: PeriodPresetChoice = "all",
    date_from: str | None = None,
    date_to: str | None = None,
    tz: str | None = None,
    company_id: int | None = None,
    role_category: RoleCategoryChoice | None = None,
    source: str | None = None,
    application_status: str | None = None,
    resume_version_id: int | None = None,
    now_utc: datetime | None = None,
) -> ResponseTimeAnalyticsResponse:
    echo, p_from, p_to = _resolve_filters(
        db,
        period_preset=period_preset,
        date_from=date_from,
        date_to=date_to,
        tz=tz,
        company_id=company_id,
        role_category=role_category,
        source=source,
        application_status=application_status,
        resume_version_id=resume_version_id,
        now_utc=now_utc,
    )
    ds = _build_snapshot_dataset(db, echo, p_from, p_to)
    return _compute_response_times(echo, p_from, p_to, ds)


def get_career_analytics_dashboard(
    db: DatabaseManager,
    *,
    period_preset: PeriodPresetChoice = "all",
    date_from: str | None = None,
    date_to: str | None = None,
    tz: str | None = None,
    company_id: int | None = None,
    role_category: RoleCategoryChoice | None = None,
    source: str | None = None,
    application_status: str | None = None,
    resume_version_id: int | None = None,
    now_utc: datetime | None = None,
) -> CareerAnalyticsDashboardResponse:
    echo, p_from, p_to = _resolve_filters(
        db,
        period_preset=period_preset,
        date_from=date_from,
        date_to=date_to,
        tz=tz,
        company_id=company_id,
        role_category=role_category,
        source=source,
        application_status=application_status,
        resume_version_id=resume_version_id,
        now_utc=now_utc,
    )
    ds = _build_snapshot_dataset(db, echo, p_from, p_to)
    funnel_res = _compute_funnel_and_summary(db, echo, p_from, p_to, ds)
    roles_res = _compute_role_analytics(echo, ds)
    sources_res = _compute_source_analytics(echo, ds)
    resumes_res = _compute_resume_version_analytics(echo, p_from, p_to, ds)
    resp_res = _compute_response_times(echo, p_from, p_to, ds)
    trends, quality = _compute_trends_and_quality(echo, p_from, p_to, ds, resp_res)

    all_sources = sorted({jm["discovery_source"] for jm in ds["job_info"].values()})
    filter_options = {
        "companies": [
            {"id": cid, "label": cname}
            for cid, cname in sorted(ds["companies"].items(), key=lambda x: x[1].lower())
        ],
        "role_categories": [
            {"id": c, "label": c}
            for c in (
                "Software Engineering",
                "Backend Development",
                "Python Development",
                "AI/ML",
                "Data/Analytics",
                "Full-Stack / Web",
                "Other",
                "Unclassified",
            )
        ],
        "sources": [{"id": s, "label": s} for s in all_sources],
        "statuses": [{"id": sp.id, "label": sp.label} for sp in CANONICAL_APPLICATION_STATES],
        "resume_versions": [
            {"id": int(rv["id"]), "label": f"v{rv['version_number']} (Job #{rv['job_id']}) — {rv['version_status']}"}
            for rv in ds["resume_versions"]
        ],
    }

    return CareerAnalyticsDashboardResponse(
        filters=echo,
        summary=funnel_res.summary,
        funnel_transitions=funnel_res.transitions,
        role_categories=roles_res.categories,
        job_classifications=roles_res.job_classifications,
        sources=sources_res.sources,
        resume_versions=resumes_res,
        response_times=resp_res,
        trend_series=trends,
        data_quality=quality,
        filter_options=filter_options,
    )
