"""Read-only Market Insights aggregator & data-driven Dashboard Onboarding status builder.

Strictly reuses P7.02 requirements/extractions, P8.01 canonical normalization/evidence truth checks,
P8.02 learning track links, and P12.01 role/source resolution without writing DB state or duplicating logic.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
import hashlib
import sqlite3
from typing import Any

from app.core.config import Settings
from app.core.exceptions import BadRequestError
from app.core.helpers import parse_utc_iso_to_local_date, resolve_timezone, utc_now_iso, validate_iso_date
from app.db import DatabaseManager
from app.schemas.career_analytics import RoleCategoryChoice
from app.schemas.insights import (
    DashboardOnboardingChecklistResponse,
    InsightsContributingJobRef,
    MarketInsightsFilterEcho,
    MarketInsightsResponse,
    OnboardingChecklistItem,
    RequestedSkillInsight,
    RequirementClassificationFilter,
    RequirementPatternGroup,
    RequirementPatternValueCount,
    RoleDemandInsight,
    RoleSkillCountItem,
)
from app.schemas.skill_gaps import GapClassification, IncompleteJobNotice, JobGapScope
from app.services import career_analytics_service, latex_compiler_service, skill_gap_service
from app.services.settings_service import load_preferences

SCOPE_DISCLAIMER = (
    "Aggregated strictly from your locally tracked jobs and extracted JDs inside JOB OS — "
    "NOT a global labor-market report. Percentages use analyzed jobs with extracted requirements as denominator."
)

_SUBCATEGORY_META: dict[str, tuple[str, str]] = {
    "min_yoe": ("experience", "Minimum Experience (YOE)"),
    "max_yoe": ("experience", "Maximum Experience (YOE)"),
    "internship": ("experience", "Internship Experience"),
    "work_experience": ("experience", "Work Experience"),
    "fresher_eligibility": ("experience", "Fresher Eligibility"),
    "project_experience": ("experience", "Project Experience"),
    "degree": ("educational", "Required Degree"),
    "branch": ("educational", "Eligible Branches / Disciplines"),
    "university": ("educational", "University Criteria"),
    "other_academic": ("educational", "Other Academic Conditions"),
    "graduation_year": ("graduation_batch", "Graduation Batch / Year"),
    "min_cgpa": ("cgpa", "Minimum CGPA / Percentage"),
    "cgpa_scale": ("cgpa", "CGPA Scale"),
    "backlog_policy": ("cgpa", "Active Backlog Policy"),
    "location": ("other_conditions", "Work Location"),
    "relocation": ("other_conditions", "Relocation Policy"),
    "work_authorization": ("other_conditions", "Work Authorization"),
    "employment_type": ("other_conditions", "Employment Type"),
    "communication": ("other_conditions", "Communication Skills"),
    "availability": ("other_conditions", "Availability / Joining Window"),
    "other_condition": ("other_conditions", "Other Explicit Conditions"),
}


def _resolve_date_bounds(
    db: DatabaseManager,
    date_from: str | None,
    date_to: str | None,
) -> tuple[str, date | None, date | None]:
    prefs = load_preferences(db)
    tz_name = prefs.timezone
    resolve_timezone(tz_name)
    parsed_from: date | None = None
    parsed_to: date | None = None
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
    return tz_name, parsed_from, parsed_to


def get_market_insights(
    db: DatabaseManager,
    *,
    job_scope: JobGapScope = "all",
    role_category: RoleCategoryChoice | None = None,
    source: str | None = None,
    classification_filter: RequirementClassificationFilter = "all",
    date_from: str | None = None,
    date_to: str | None = None,
) -> MarketInsightsResponse:
    """Compute truthful read-only Market Insights from tracked jobs, JDs, skills & tracks."""
    tz_name, p_from, p_to = _resolve_date_bounds(db, date_from, date_to)
    now = utc_now_iso()
    cleaned_source = source.strip().lower() if source and source.strip() else None

    with db.connection() as conn:
        total_jobs_tracked = int(conn.execute("SELECT COUNT(*) FROM jobs;").fetchone()[0])
        scoped_jobs, _, _ = skill_gap_service._select_jobs_for_scope(conn, job_scope, [], [])

        overrides = {
            int(r["job_id"]): r
            for r in conn.execute("SELECT * FROM job_role_classifications;").fetchall()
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

        cand_skills = conn.execute("SELECT * FROM skills ORDER BY id ASC;").fetchall()
        cand_by_canon = {
            skill_gap_service._slugify_key(str(s["canonical_name"] or s["display_name"])): s
            for s in cand_skills
        }
        tracks_by_key = {
            str(r["canonical_key"]): (int(r["id"]), str(r["title"]))
            for r in conn.execute(
                "SELECT id, canonical_key, title FROM learning_tracks WHERE status != 'archived' ORDER BY id ASC;"
            ).fetchall()
        }

        job_meta: dict[int, dict[str, Any]] = {}
        available_roles_set: set[RoleCategoryChoice] = set()
        available_sources_set: set[str] = set()
        filtered_jobs: list[sqlite3.Row] = []

        for jr in scoped_jobs:
            jid = int(jr["id"])
            ov = overrides.get(jid)
            rcat: RoleCategoryChoice = (
                ov["role_category"]  # type: ignore[assignment]
                if ov is not None
                else career_analytics_service._classify_role_auto(jr["title"])[0]
            )
            src_name, _ats_plat = career_analytics_service._resolve_job_source(
                jr,
                feed_links_by_job[jid],
                ats_links_by_job[jid],
                csv_by_job[jid],
                jsrc_by_job[jid],
                fsnap_by_job[jid],
            )
            available_roles_set.add(rcat)
            available_sources_set.add(src_name)
            job_meta[jid] = {"role_category": rcat, "discovery_source": src_name}

            if role_category is not None and rcat != role_category:
                continue
            if cleaned_source is not None and src_name.lower() != cleaned_source:
                continue
            if p_from or p_to:
                dt_local = parse_utc_iso_to_local_date(str(jr["created_at"]), tz_name)
                if not career_analytics_service._in_range(dt_local, p_from, p_to):
                    continue
            filtered_jobs.append(jr)

        excluded_jobs: list[IncompleteJobNotice] = []
        analyzed_jobs: list[sqlite3.Row] = []
        stale_count = 0

        # Aggregate per-skill across analyzed jobs (no double counting within one job!)
        skill_buckets: dict[str, dict[str, Any]] = {}
        role_job_totals: dict[RoleCategoryChoice, int] = defaultdict(int)
        role_analyzed_totals: dict[RoleCategoryChoice, int] = defaultdict(int)
        role_skill_map: dict[RoleCategoryChoice, dict[str, dict[str, Any]]] = defaultdict(dict)
        pattern_map: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)

        rank_cls = {"mandatory": 0, "needs_review": 1, "preferred": 2, "optional": 3}

        for jr in filtered_jobs:
            jid = int(jr["id"])
            rcat = job_meta[jid]["role_category"]
            src_name = job_meta[jid]["discovery_source"]
            role_job_totals[rcat] += 1

            all_reqs = conn.execute(
                "SELECT * FROM job_requirements WHERE job_id = ? ORDER BY id ASC;",
                (jid,),
            ).fetchall()
            ext_run = conn.execute(
                "SELECT * FROM jd_extraction_runs WHERE job_id = ? ORDER BY id DESC LIMIT 1;",
                (jid,),
            ).fetchone()

            if not all_reqs:
                excluded_jobs.append(
                    IncompleteJobNotice(
                        job_id=jid,
                        title=str(jr["title"]),
                        company_name=str(jr["company_name"]),
                        reason="No extracted requirements yet; open the job and extract JD requirements first.",
                        jd_stale=False,
                    )
                )
                continue

            live_jd_sha = hashlib.sha256(str(jr["jd_raw_text"] or "").encode("utf-8")).hexdigest()
            if ext_run is not None and str(ext_run["jd_sha256"]) != live_jd_sha:
                stale_count += 1
                excluded_jobs.append(
                    IncompleteJobNotice(
                        job_id=jid,
                        title=str(jr["title"]),
                        company_name=str(jr["company_name"]),
                        reason="Raw JD edited after latest extraction run (stale requirements).",
                        jd_stale=True,
                    )
                )

            analyzed_jobs.append(jr)
            role_analyzed_totals[rcat] += 1

            # Technical skills -> normalized per job (at most 1 credit per canonical skill per job)
            per_job_skills: dict[str, dict[str, Any]] = {}
            for req in all_reqs:
                cls = str(req["classification"])
                if classification_filter != "all" and cls != classification_filter:
                    continue

                cat_group = str(req["category_group"])
                subcat = str(req["subcategory"])
                disp = str(req["display_label"]).strip()
                if not disp:
                    continue

                if cat_group == "technical":
                    resolved = skill_gap_service._resolve_alias_in_conn(
                        conn,
                        disp,
                        subcat,
                        cand_by_canon,
                        now,
                        write_ambiguous=False,
                    )
                    if resolved["review_status"] == "rejected":
                        c_key = skill_gap_service._slugify_key(disp) or resolved["canonical_key"]
                        c_disp = disp
                        rev_stat = "confirmed"
                    else:
                        c_key = resolved["canonical_key"]
                        c_disp = resolved["display_name"]
                        rev_stat = resolved["review_status"]

                    cur = per_job_skills.get(c_key)
                    if cur is None:
                        per_job_skills[c_key] = {
                            "canonical_key": c_key,
                            "display_name": c_disp,
                            "category": resolved["category"],
                            "linked_skill_id": resolved["linked_skill_id"],
                            "review_status": rev_stat,
                            "classification": cls,
                            "raw_wording": disp,
                            "aliases": [disp],
                        }
                    else:
                        if disp not in cur["aliases"]:
                            cur["aliases"].append(disp)
                        if rank_cls.get(cls, 9) < rank_cls.get(cur["classification"], 9):
                            cur["classification"] = cls
                            cur["raw_wording"] = disp

                # Structured Requirement Patterns (experience/educational/other + explicit certifications)
                is_cert_req = subcat in {"other_technical", "other_academic", "other_condition"} and (
                    "certif" in disp.lower()
                )
                eff_subcat = "certifications" if is_cert_req else subcat
                if eff_subcat == "certifications":
                    pat_key = "certifications"
                elif eff_subcat in _SUBCATEGORY_META:
                    pat_key = eff_subcat
                else:
                    continue

                val_txt = str(req["value_text"] or disp).strip()
                if req["value_numeric"] is not None:
                    unit = f" {req['value_unit_or_scale']}" if req["value_unit_or_scale"] else ""
                    val_txt = f"{req['value_numeric']}{unit}".strip()
                if not val_txt:
                    continue

                val_entry = pattern_map[pat_key].setdefault(
                    val_txt,
                    {"jobs": set(), "cls": defaultdict(int)},
                )
                if jid not in val_entry["jobs"]:
                    val_entry["jobs"].add(jid)
                    val_entry["cls"][cls] += 1

            for c_key, item in per_job_skills.items():
                b = skill_buckets.setdefault(
                    c_key,
                    {
                        "canonical_key": c_key,
                        "display_name": item["display_name"],
                        "category": item["category"],
                        "linked_skill_id": item["linked_skill_id"],
                        "alias_review_needed": False,
                        "aliases": [],
                        "jobs": [],
                    },
                )
                if item["review_status"] == "needs_review":
                    b["alias_review_needed"] = True
                if item["linked_skill_id"] and not b["linked_skill_id"]:
                    b["linked_skill_id"] = item["linked_skill_id"]
                for al in item["aliases"]:
                    if al not in b["aliases"]:
                        b["aliases"].append(al)
                b["jobs"].append(
                    InsightsContributingJobRef(
                        job_id=jid,
                        title=str(jr["title"]),
                        company_name=str(jr["company_name"]),
                        classification=item["classification"],
                        raw_wording=item["raw_wording"],
                        role_category=rcat,
                        discovery_source=src_name,
                    )
                )

                rs = role_skill_map[rcat].setdefault(
                    c_key,
                    {
                        "canonical_key": c_key,
                        "display_name": item["display_name"],
                        "jobs": 0,
                        "mandatory": 0,
                        "preferred": 0,
                    },
                )
                rs["jobs"] += 1
                if item["classification"] == "mandatory":
                    rs["mandatory"] += 1
                elif item["classification"] == "preferred":
                    rs["preferred"] += 1

        analyzed_cnt = len(analyzed_jobs)
        top_skills: list[RequestedSkillInsight] = []

        for c_key, b in skill_buckets.items():
            jobs_list: list[InsightsContributingJobRef] = b["jobs"]
            n_jobs = len(jobs_list)
            m_cnt = sum(1 for j in jobs_list if j.classification == "mandatory")
            p_cnt = sum(1 for j in jobs_list if j.classification == "preferred")
            o_cnt = sum(1 for j in jobs_list if j.classification == "optional")
            nr_cnt = sum(1 for j in jobs_list if j.classification == "needs_review")

            matched_skill = (
                conn.execute("SELECT * FROM skills WHERE id = ?;", (b["linked_skill_id"],)).fetchone()
                if b["linked_skill_id"] is not None
                else cand_by_canon.get(c_key)
            )
            cand_prof, ev_status, _refs = skill_gap_service._inspect_candidate_skill_state(
                conn, c_key, matched_skill, cand_by_canon
            )
            level_num = skill_gap_service._LEVEL_INT.get(cand_prof or "", 0)
            expected_num = 3 if m_cnt > 0 else 2

            if b["alias_review_needed"]:
                gap_cls: GapClassification = "needs_mapping_review"
            elif nr_cnt == n_jobs:
                gap_cls = "needs_requirement_review"
            elif matched_skill is None:
                gap_cls = "missing_skill"
            elif level_num >= expected_num and ev_status == "verified":
                gap_cls = "already_demonstrated"
            elif level_num < expected_num:
                gap_cls = "insufficient_proficiency"
            else:
                gap_cls = "insufficient_evidence"

            tr = tracks_by_key.get(c_key)
            top_skills.append(
                RequestedSkillInsight(
                    canonical_key=c_key,
                    display_name=b["display_name"],
                    category=b["category"],
                    jobs_mentioning=n_jobs,
                    demand_pct=round((n_jobs / analyzed_cnt) * 100.0, 1) if analyzed_cnt > 0 else None,
                    mandatory_job_count=m_cnt,
                    preferred_job_count=p_cnt,
                    optional_job_count=o_cnt,
                    needs_review_job_count=nr_cnt,
                    aliases_found=b["aliases"],
                    alias_review_needed=b["alias_review_needed"],
                    candidate_proficiency=cand_prof,
                    evidence_status=ev_status,
                    gap_classification=gap_cls,
                    linked_track_id=tr[0] if tr else None,
                    linked_track_title=tr[1] if tr else None,
                    contributing_jobs=jobs_list,
                )
            )

    top_skills.sort(
        key=lambda x: (-x.jobs_mentioning, -x.mandatory_job_count, x.display_name.lower())
    )
    recurring_gaps = [
        item
        for item in top_skills
        if item.gap_classification != "already_demonstrated"
    ]

    role_demands: list[RoleDemandInsight] = []
    for rcat in sorted(role_job_totals.keys(), key=lambda r: (r == "Unclassified", -role_job_totals[r], r)):
        tot_r = role_job_totals[rcat]
        ana_r = role_analyzed_totals[rcat]
        skill_items = [
            RoleSkillCountItem(
                canonical_key=s["canonical_key"],
                display_name=s["display_name"],
                jobs_mentioning=s["jobs"],
                demand_pct=round((s["jobs"] / ana_r) * 100.0, 1) if ana_r > 0 else None,
                mandatory_job_count=s["mandatory"],
                preferred_job_count=s["preferred"],
            )
            for s in role_skill_map[rcat].values()
        ]
        skill_items.sort(key=lambda s: (-s.jobs_mentioning, -s.mandatory_job_count, s.display_name.lower()))
        role_demands.append(
            RoleDemandInsight(
                role_category=rcat,
                total_jobs_in_role=tot_r,
                analyzed_jobs_count=ana_r,
                unextracted_jobs_count=tot_r - ana_r,
                requirement_coverage_pct=round((ana_r / tot_r) * 100.0, 1) if tot_r > 0 else None,
                top_skills=skill_items[:12],
            )
        )

    pattern_groups: list[RequirementPatternGroup] = []
    all_pat_meta = {
        **_SUBCATEGORY_META,
        "certifications": ("certifications", "Explicit Certifications"),
    }
    for subk, val_dict in pattern_map.items():
        grp_name, label = all_pat_meta.get(subk, ("other_conditions", subk.replace("_", " ").title()))
        union_jobs: set[int] = set()
        vals: list[RequirementPatternValueCount] = []
        for vlabel, entry in val_dict.items():
            union_jobs.update(entry["jobs"])
            vals.append(
                RequirementPatternValueCount(
                    value_label=vlabel,
                    jobs_count=len(entry["jobs"]),
                    classification_breakdown=dict(entry["cls"]),
                )
            )
        vals.sort(key=lambda v: (-v.jobs_count, v.value_label.lower()))
        pattern_groups.append(
            RequirementPatternGroup(
                pattern_group=grp_name,  # type: ignore[arg-type]
                subcategory=subk,
                label=label,
                jobs_mentioning=len(union_jobs),
                values=vals[:10],
            )
        )
    pattern_groups.sort(key=lambda g: (-g.jobs_mentioning, g.label.lower()))

    return MarketInsightsResponse(
        scope_disclaimer=SCOPE_DISCLAIMER,
        has_data=total_jobs_tracked > 0 and analyzed_cnt > 0,
        total_jobs_tracked=total_jobs_tracked,
        filtered_jobs_count=len(filtered_jobs),
        analyzed_jobs_count=analyzed_cnt,
        excluded_unextracted_jobs_count=max(0, len(filtered_jobs) - analyzed_cnt),
        stale_extraction_jobs_count=stale_count,
        excluded_jobs=excluded_jobs[:25],
        applied_filters=MarketInsightsFilterEcho(
            job_scope=job_scope,
            role_category=role_category,
            source=cleaned_source,
            classification_filter=classification_filter,
            date_from=p_from.isoformat() if p_from else None,
            date_to=p_to.isoformat() if p_to else None,
            timezone=tz_name,
        ),
        available_roles=sorted(available_roles_set),
        available_sources=sorted(available_sources_set),
        top_skills=top_skills,
        role_demands=role_demands,
        recurring_gaps=recurring_gaps,
        requirement_patterns=pattern_groups,
    )


def get_dashboard_onboarding_checklist(
    db: DatabaseManager,
    settings: Settings,
) -> DashboardOnboardingChecklistResponse:
    """Inspect real SQLite & compiler state to compute factual Getting Started progress (zero synthetic data)."""
    compiler_status = latex_compiler_service.probe_latex_compiler(settings)
    bundle_cached = bool(compiler_status.bundle_cached)

    with db.connection() as conn:
        prof = conn.execute("SELECT is_initialized, full_name FROM candidate_profile LIMIT 1;").fetchone()
        profile_done = bool(prof and prof["is_initialized"] and str(prof["full_name"] or "").strip())
        profile_partial = bool(prof and not profile_done)

        edu_cnt = int(conn.execute("SELECT COUNT(*) FROM education_records;").fetchone()[0])
        cert_cnt = int(conn.execute("SELECT COUNT(*) FROM certifications;").fetchone()[0])

        skills_cnt = int(conn.execute("SELECT COUNT(*) FROM skills;").fetchone()[0])
        verified_ev_cnt = int(
            conn.execute("SELECT COUNT(*) FROM skill_evidence WHERE verification_status = 'verified';").fetchone()[0]
        )

        pdf_cnt = int(conn.execute("SELECT COUNT(*) FROM resume_documents WHERE file_kind = 'pdf';").fetchone()[0])
        tex_cnt = int(conn.execute("SELECT COUNT(*) FROM resume_documents WHERE file_kind = 'tex';").fetchone()[0])
        baseline_ok_cnt = int(
            conn.execute(
                "SELECT COUNT(*) FROM latex_compiler_runs WHERE run_kind = 'original_resume_baseline' AND status = 'succeeded';"
            ).fetchone()[0]
        )

        repo_cnt = int(conn.execute("SELECT COUNT(*) FROM github_repositories;").fetchone()[0])
        analyzed_repo_cnt = int(
            conn.execute("SELECT COUNT(DISTINCT repository_id) FROM project_analysis_snapshots;").fetchone()[0]
        )

        jobs_cnt = int(conn.execute("SELECT COUNT(*) FROM jobs;").fetchone()[0])
        reqs_jobs_cnt = int(conn.execute("SELECT COUNT(DISTINCT job_id) FROM job_requirements;").fetchone()[0])
        elig_jobs_cnt = int(conn.execute("SELECT COUNT(DISTINCT job_id) FROM eligibility_assessments;").fetchone()[0])

        research_cnt = int(conn.execute("SELECT COUNT(*) FROM company_research_runs;").fetchone()[0])
        approved_rv_cnt = int(
            conn.execute(
                "SELECT COUNT(*) FROM resume_tailored_versions WHERE version_status IN ('approved', 'released');"
            ).fetchone()[0]
        )
        qa_cnt = int(conn.execute("SELECT COUNT(*) FROM pdf_qa_runs;").fetchone()[0])

        apps_cnt = int(conn.execute("SELECT COUNT(*) FROM applications;").fetchone()[0])
        fu_cnt = int(conn.execute("SELECT COUNT(*) FROM follow_ups;").fetchone()[0])
        track_cnt = int(conn.execute("SELECT COUNT(*) FROM learning_tracks;").fetchone()[0])
        study_cnt = int(conn.execute("SELECT COUNT(*) FROM study_plan_sessions;").fetchone()[0])
        dd_cnt = int(conn.execute("SELECT COUNT(*) FROM project_deep_dives;").fetchone()[0])
        mock_cnt = int(conn.execute("SELECT COUNT(*) FROM mock_interview_sessions;").fetchone()[0])
        contacts_cnt = int(conn.execute("SELECT COUNT(*) FROM contacts WHERE merged_into_contact_id IS NULL;").fetchone()[0])
        verified_bkp_cnt = int(
            conn.execute("SELECT COUNT(*) FROM backup_runs WHERE status = 'verified';").fetchone()[0]
        )
        scheduled_bkp_cnt = int(
            conn.execute(
                "SELECT COUNT(*) FROM backup_runs WHERE trigger_mode = 'cli_scheduled' AND status = 'verified';"
            ).fetchone()[0]
        )

    # Status logic: strictly derived from actual records & verified tool states
    if pdf_cnt > 0 and tex_cnt > 0 and bundle_cached and baseline_ok_cnt > 0:
        resume_status = "complete"
        resume_detail = f"Uploaded {pdf_cnt} PDF + {tex_cnt} .tex file(s) and baseline compilation succeeded."
    elif pdf_cnt > 0 and tex_cnt > 0 and not bundle_cached:
        resume_status = "blocked_manual"
        resume_detail = f"Uploaded {pdf_cnt} PDF + {tex_cnt} .tex file(s); Tectonic bundle warm-up on E: still required for compile verification."
    elif pdf_cnt > 0 and tex_cnt > 0:
        resume_status = "in_progress"
        resume_detail = f"Uploaded {pdf_cnt} PDF + {tex_cnt} .tex file(s); run Test Original Resume to verify baseline compile."
    elif pdf_cnt > 0 or tex_cnt > 0:
        resume_status = "in_progress"
        resume_detail = f"Uploaded {pdf_cnt} PDF / {tex_cnt} .tex only (not compile-ready yet; upload matching original pair and verify baseline)."
    else:
        resume_status = "not_started"
        resume_detail = "No master resume PDF or .tex uploaded yet."

    if approved_rv_cnt > 0:
        tailor_status = "complete"
        tailor_detail = f"{approved_rv_cnt} tailored version(s) approved/released."
    elif tex_cnt == 0 or not bundle_cached:
        tailor_status = "blocked_manual"
        missing_parts: list[str] = []
        if not bundle_cached:
            missing_parts.append("Tectonic bundle warm-up pending on E:")
        if tex_cnt == 0:
            missing_parts.append("Original .tex resume upload pending")
        tailor_detail = " & ".join(missing_parts) + "."
    elif jobs_cnt == 0:
        tailor_status = "not_started"
        tailor_detail = "Import at least one target job first, then tailor on /jobs/:jobId."
    else:
        tailor_status = "not_started"
        tailor_detail = "Ready for your first job-specific tailoring draft on a job detail page."

    items = [
        OnboardingChecklistItem(
            step_number=1,
            key="profile",
            title="Complete Candidate Profile",
            description="Set graduation batch, branch, CGPA, target roles, and relocation rules (never hardcoded).",
            importance="essential",
            status="complete" if profile_done else ("in_progress" if profile_partial else "not_started"),
            status_detail="Profile saved." if profile_done else "Candidate profile not saved yet.",
            route_path="/profile",
            action_label="Open Profile",
        ),
        OnboardingChecklistItem(
            step_number=2,
            key="education_certifications",
            title="Add Education and Certifications",
            description="Record university qualifications cleanly and log free/paid certifications.",
            importance="essential",
            status="complete" if edu_cnt > 0 else ("in_progress" if cert_cnt > 0 else "not_started"),
            status_detail=f"{edu_cnt} education record(s) · {cert_cnt} certification(s).",
            route_path="/profile",
            action_label="Add Education",
        ),
        OnboardingChecklistItem(
            step_number=3,
            key="skills_evidence",
            title="Add Skills and Supporting Evidence",
            description="Track honest L0–L5 skills backed by verified evidence links.",
            importance="essential",
            status=(
                "complete"
                if (skills_cnt > 0 and verified_ev_cnt > 0)
                else ("in_progress" if skills_cnt > 0 else "not_started")
            ),
            status_detail=(
                f"{skills_cnt} skill(s) · {verified_ev_cnt} verified evidence item(s)."
                if skills_cnt > 0
                else "No skills added yet."
            ),
            route_path="/skills",
            action_label="Open Skills",
        ),
        OnboardingChecklistItem(
            step_number=4,
            key="master_resume",
            title="Upload Master Resume (.pdf + .tex)",
            description="Store your unmodified PDF visual reference and editable LaTeX source.",
            importance="essential_when_applying",
            status=resume_status,
            status_detail=resume_detail,
            route_path="/resumes",
            action_label="Resume Vault",
        ),
        OnboardingChecklistItem(
            step_number=5,
            key="github_portfolio",
            title="Discover and Analyze GitHub Portfolio Repositories",
            description="Inspect real dependencies, commits, and tests (never marks ready just from GITHUB_TOKEN).",
            importance="recommended",
            status=(
                "complete"
                if analyzed_repo_cnt > 0
                else ("in_progress" if repo_cnt > 0 else "not_started")
            ),
            status_detail=(
                f"{analyzed_repo_cnt} of {repo_cnt} discovered repositories statically analyzed."
                if repo_cnt > 0
                else "No repositories discovered or analyzed yet."
            ),
            route_path="/projects",
            action_label="GitHub Projects",
        ),
        OnboardingChecklistItem(
            step_number=6,
            key="import_jobs",
            title="Import Target Jobs",
            description="Paste JDs, fetch safe public URLs, connect Greenhouse/Lever/Ashby, or import CSV.",
            importance="essential",
            status="complete" if jobs_cnt > 0 else "not_started",
            status_detail=f"{jobs_cnt} job(s) stored." if jobs_cnt > 0 else "No jobs imported yet.",
            route_path="/jobs",
            action_label="Import Jobs",
        ),
        OnboardingChecklistItem(
            step_number=7,
            key="requirements_eligibility",
            title="Review Eligibility and Job Requirements",
            description="Extract mandatory vs preferred JD requirements and inspect deterministic eligibility.",
            importance="essential",
            status=(
                "complete"
                if (reqs_jobs_cnt > 0 and elig_jobs_cnt > 0)
                else ("in_progress" if (reqs_jobs_cnt > 0 or elig_jobs_cnt > 0) else "not_started")
            ),
            status_detail=f"{reqs_jobs_cnt} job(s) with extracted requirements · {elig_jobs_cnt} eligibility check(s).",
            route_path="/jobs",
            action_label="Inspect Jobs",
        ),
        OnboardingChecklistItem(
            step_number=8,
            key="company_research",
            title="Create Company Research Records",
            description="Fetch source-cited company facts marked Verified / Likely / Unverified.",
            importance="optional",
            status="complete" if research_cnt > 0 else "not_started",
            status_detail=f"{research_cnt} company research run(s)." if research_cnt > 0 else "No company research runs yet.",
            route_path="/research",
            action_label="Company Research",
        ),
        OnboardingChecklistItem(
            step_number=9,
            key="tailor_resume",
            title="Tailor and Approve Job-Specific Resumes",
            description="Preserve original LaTeX layout while tailoring bullets cleanly from verified evidence.",
            importance="essential_when_applying",
            status=tailor_status,
            status_detail=tailor_detail,
            route_path="/resumes" if (tex_cnt == 0 or not bundle_cached) else "/jobs",
            action_label="Check LaTeX Setup" if (tex_cnt == 0 or not bundle_cached) else "Tailor on Job",
        ),
        OnboardingChecklistItem(
            step_number=10,
            key="pdf_qa",
            title="Run PDF QA",
            description="Verify extractable text, hyperlinks, 1-page length, spelling, and keyword coverage.",
            importance="essential_when_applying",
            status="complete" if qa_cnt > 0 else ("not_started" if (pdf_cnt > 0 or approved_rv_cnt > 0) else "not_applicable"),
            status_detail=f"{qa_cnt} PDF QA run(s)." if qa_cnt > 0 else "Upload or compile a resume PDF to run QA.",
            route_path="/resumes",
            action_label="PDF QA",
        ),
        OnboardingChecklistItem(
            step_number=11,
            key="applications",
            title="Create and Track Applications",
            description="Move applications across the 16-state lifecycle with immutable event audit history.",
            importance="essential",
            status="complete" if apps_cnt > 0 else "not_started",
            status_detail=f"{apps_cnt} tracked application(s)." if apps_cnt > 0 else "No applications tracked yet.",
            route_path="/applications",
            action_label="Applications",
        ),
        OnboardingChecklistItem(
            step_number=12,
            key="follow_ups",
            title="Configure Follow-Ups",
            description="Manage timezone-aware reminders for pending applications, recruiter pings, and interviews.",
            importance="essential",
            status="complete" if fu_cnt > 0 else "not_started",
            status_detail=f"{fu_cnt} follow-up reminder(s)." if fu_cnt > 0 else "No follow-ups scheduled yet.",
            route_path="/follow-ups",
            action_label="Follow-Ups",
        ),
        OnboardingChecklistItem(
            step_number=13,
            key="learning_planner",
            title="Build Learning Tracks and Study Plans",
            description="Turn recurring skill gaps into one deduplicated free learning track across matching jobs.",
            importance="recommended",
            status="complete" if (track_cnt > 0 and study_cnt > 0) else ("in_progress" if (track_cnt > 0 or study_cnt > 0) else "not_started"),
            status_detail=f"{track_cnt} shared track(s) · {study_cnt} planned study session(s).",
            route_path="/learning",
            action_label="Learning Plans",
        ),
        OnboardingChecklistItem(
            step_number=14,
            key="interviews_prep",
            title="Prepare Project Deep-Dives and Mock Interviews",
            description="Generate spoken pitches from verified repo code and run 1-question mock interviews.",
            importance="optional",
            status="complete" if (dd_cnt > 0 or mock_cnt > 0) else "not_started",
            status_detail=f"{dd_cnt} project deep-dive(s) · {mock_cnt} mock interview session(s).",
            route_path="/interviews",
            action_label="Interview Center",
        ),
        OnboardingChecklistItem(
            step_number=15,
            key="contacts",
            title="Add Professional Contacts",
            description="Track recruiters, hiring managers, alumni, and grounded outreach notes.",
            importance="optional",
            status="complete" if contacts_cnt > 0 else "not_started",
            status_detail=f"{contacts_cnt} contact(s)." if contacts_cnt > 0 else "No contacts saved yet.",
            route_path="/networking",
            action_label="Networking",
        ),
        OnboardingChecklistItem(
            step_number=16,
            key="analytics_insights",
            title="Review Analytics and Market Insights",
            description="Compare conversion rates, response times, readiness indicators, and JD skill frequency.",
            importance="recommended",
            status="complete" if (reqs_jobs_cnt > 0 and apps_cnt > 0) else ("in_progress" if (reqs_jobs_cnt > 0 or jobs_cnt > 0) else "not_started"),
            status_detail=(
                "Analytics & Market Insights have real tracked records to inspect."
                if (reqs_jobs_cnt > 0 and apps_cnt > 0)
                else "Import jobs & extract requirements to unlock live charts and demand tables."
            ),
            route_path="/insights",
            action_label="Market Insights",
        ),
        OnboardingChecklistItem(
            step_number=17,
            key="backups_scheduler",
            title="Configure Automatic Backups via Windows Task Scheduler",
            description="Maintain verified WAL-safe backups and periodic non-destructive restore drills.",
            importance="ongoing_maintenance",
            status=(
                "complete"
                if (verified_bkp_cnt > 0 and scheduled_bkp_cnt > 0)
                else ("in_progress" if verified_bkp_cnt > 0 else "blocked_manual")
            ),
            status_detail=(
                f"{verified_bkp_cnt} verified backup(s) recorded ({scheduled_bkp_cnt} via CLI/scheduler); Task Scheduler runs on your Windows schedule."
                if verified_bkp_cnt > 0
                else "No verified vault backup recorded yet; configure Windows Task Scheduler using Backups instructions."
            ),
            route_path="/backups",
            action_label="Backups",
        ),
    ]

    completed_count = sum(1 for it in items if it.status == "complete")
    essential_items = [it for it in items if it.importance == "essential"]
    essential_completed = sum(1 for it in essential_items if it.status == "complete")

    return DashboardOnboardingChecklistResponse(
        completed_count=completed_count,
        total_steps=len(items),
        essential_completed_count=essential_completed,
        essential_total_count=len(essential_items),
        p701_bundle_cached=bundle_cached,
        p701_tex_uploaded=tex_cnt > 0,
        p701_baseline_verified=baseline_ok_cnt > 0,
        empty_career_vault=(
            not profile_done and edu_cnt == 0 and skills_cnt == 0 and jobs_cnt == 0 and apps_cnt == 0
        ),
        items=items,
    )
