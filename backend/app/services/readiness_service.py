"""P12.02 Deterministic Transparent Readiness, Competitiveness & Pipeline Health Service.

Core invariants:
- NEVER merges Readiness, Competitiveness, and Pipeline Health into one composite employability score.
- NEVER describes any score as hiring probability, interview probability, or an employer ATS score.
- Uses zero LLMs. All weights, numerators, denominators, missing-data treatments, and exclusions are exposed verbatim.
- Missing/unavailable data stays explicit ('not_assessed', 'Not enough data', 'unknown') instead of arbitrary points.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
import hashlib
import json
import sqlite3
from typing import Any

from app.core.exceptions import NotFoundError
from app.core.helpers import decode_json_list, utc_now_iso
from app.db import DatabaseManager
from app.schemas.career_analytics import RoleCategoryChoice
from app.schemas.readiness import (
    CompetitivenessIndicatorReport,
    FormulaTransparency,
    PipelineHealthConfig,
    PipelineHealthConfigUpdateRequest,
    PipelineHealthIndicatorReport,
    PipelineResponseDistinction,
    ReadinessComponentItem,
    ReadinessIndicatorReport,
    ReadinessOverviewResponse,
    ReadinessRecommendationItem,
    ReadinessSnapshotItem,
    RecommendationStateUpdateRequest,
    RequirementCoverageBreakdown,
    RoleCompetitivenessComparison,
)
from app.services.career_analytics_service import _classify_role_auto
from app.services.followups_service import get_dashboard_action_queue

READINESS_FORMULA_VERSION = "readiness_v1.0"
COMPETITIVENESS_FORMULA_VERSION = "competitiveness_v1.0"
PIPELINE_HEALTH_FORMULA_VERSION = "pipeline_health_v1.0"

_PIPELINE_CONFIG_KEY = "pipeline_health_config"

_LEVEL_SCORE: dict[str, float] = {
    "L0": 0.0,
    "L1": 0.25,
    "L2": 0.50,
    "L3": 0.80,
    "L4": 0.95,
    "L5": 1.00,
}

_MATCH_SCORE: dict[str, float] = {
    "demonstrated_verified": 1.0,
    "user_confirmed": 0.75,
    "transferable_only": 0.45,
    "insufficient_evidence": 0.20,
    "missing_skill": 0.0,
}


def load_pipeline_health_config(db: DatabaseManager) -> PipelineHealthConfig:
    with db.connection() as conn:
        row = conn.execute(
            "SELECT value_json FROM settings WHERE key = ?;",
            (_PIPELINE_CONFIG_KEY,),
        ).fetchone()
    if row is None:
        return PipelineHealthConfig()
    try:
        parsed = json.loads(row["value_json"])
        if isinstance(parsed, dict):
            return PipelineHealthConfig(**parsed)
    except Exception:
        pass
    return PipelineHealthConfig()


def save_pipeline_health_config(
    db: DatabaseManager, patch: PipelineHealthConfigUpdateRequest
) -> PipelineHealthConfig:
    current = load_pipeline_health_config(db)
    merged = current.model_dump()
    for k, v in patch.model_dump(exclude_none=True).items():
        merged[k] = v
    updated = PipelineHealthConfig(**merged)
    now_iso = utc_now_iso()
    with db.transaction() as conn:
        conn.execute(
            """
            INSERT INTO settings (key, value_json, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET
                value_json = excluded.value_json,
                updated_at = excluded.updated_at;
            """,
            (_PIPELINE_CONFIG_KEY, updated.model_dump_json(), now_iso),
        )
    return updated


def _max_ts(*timestamps: str | None) -> str | None:
    cleaned = [str(t) for t in timestamps if t and str(t).strip()]
    return max(cleaned) if cleaned else None


def _parse_utc(ts: str | None) -> datetime | None:
    if not ts or not str(ts).strip():
        return None
    raw = str(ts).strip()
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


def compute_readiness_indicator(
    conn: sqlite3.Connection, now_iso: str
) -> tuple[ReadinessIndicatorReport, list[ReadinessRecommendationItem]]:
    recs: list[ReadinessRecommendationItem] = []

    profile = conn.execute("SELECT * FROM candidate_profile ORDER BY id ASC LIMIT 1;").fetchone()
    edu_rows = conn.execute("SELECT * FROM education_records;").fetchall()
    res_docs = conn.execute("SELECT * FROM resume_documents ORDER BY id DESC;").fetchall()
    tailored = conn.execute("SELECT * FROM resume_tailored_versions ORDER BY id DESC;").fetchall()
    qa_runs = conn.execute("SELECT * FROM pdf_qa_runs ORDER BY id DESC;").fetchall()
    skills = conn.execute("SELECT * FROM skills ORDER BY id ASC;").fetchall()
    ev_rows = conn.execute("SELECT * FROM skill_evidence;").fetchall()
    repos = conn.execute(
        "SELECT * FROM github_repositories WHERE excluded = 0;"
    ).fetchall()
    snaps = conn.execute(
        "SELECT repository_id, MAX(id) AS max_id, MAX(analyzed_at) AS last_at FROM project_analysis_snapshots GROUP BY repository_id;"
    ).fetchall()
    deep_dives = conn.execute("SELECT * FROM project_deep_dives ORDER BY id DESC;").fetchall()
    mock_sessions = conn.execute("SELECT * FROM mock_interview_sessions ORDER BY id DESC;").fetchall()
    mock_evals = conn.execute("SELECT * FROM mock_interview_evaluations;").fetchall()
    weak_topics = conn.execute("SELECT * FROM interview_weak_topic_status;").fetchall()
    latest_gap_run = conn.execute(
        "SELECT id, created_at FROM skill_gap_aggregation_runs ORDER BY id DESC LIMIT 1;"
    ).fetchone()
    critical_gaps = []
    if latest_gap_run is not None:
        critical_gaps = conn.execute(
            "SELECT * FROM skill_gap_items WHERE gap_run_id = ? AND priority_tier IN ('critical', 'high') AND gap_classification != 'already_demonstrated';",
            (int(latest_gap_run["id"]),),
        ).fetchall()

    components: list[ReadinessComponentItem] = []

    # 1. Profile completeness (weight 15.0)
    prof_weight = 15.0
    if profile is None or not bool(profile["is_initialized"]):
        components.append(
            ReadinessComponentItem(
                component_key="candidate_profile_completeness",
                label="Candidate Profile & Education",
                status="incomplete",
                weight=0.15,
                earned_points=0.0,
                max_points=prof_weight,
                summary="Candidate profile has not been initialized yet.",
                missing_items=["Full name", "Target roles", "Education record", "Graduation year", "CGPA"],
                freshness_at=profile["updated_at"] if profile else None,
                limitation_note="Filled profile fields indicate administrative eligibility records only; NEVER treated as technical proof.",
            )
        )
        recs.append(
            ReadinessRecommendationItem(
                recommendation_key="readiness_init_profile",
                indicator_kind="readiness",
                priority="high",
                title="Complete Candidate Profile & Education",
                rationale="Profile and education records are missing or uninitialized, blocking deterministic eligibility and contact defaults.",
                target_route="/profile",
                target_entity_type="profile",
            )
        )
    else:
        checks = {
            "full_name": bool((profile["full_name"] or "").strip()),
            "email": bool((profile["email"] or "").strip()),
            "target_roles": bool(decode_json_list(profile["target_roles_json"])),
            "graduation_year": profile["graduation_year"] is not None,
            "degree_and_branch": bool((profile["degree"] or "").strip() and (profile["branch"] or "").strip()),
            "cgpa": profile["cgpa"] is not None,
            "education_record": len(edu_rows) > 0,
        }
        present_list = [k for k, ok in checks.items() if ok]
        missing_list = [k for k, ok in checks.items() if not ok]
        earned = round(prof_weight * (len(present_list) / len(checks)), 2)
        st = "complete" if not missing_list else "needs_attention"
        components.append(
            ReadinessComponentItem(
                component_key="candidate_profile_completeness",
                label="Candidate Profile & Education",
                status=st,  # type: ignore[arg-type]
                weight=0.15,
                earned_points=earned,
                max_points=prof_weight,
                summary=f"{len(present_list)}/{len(checks)} core profile/education fields recorded.",
                contributing_records=present_list,
                missing_items=missing_list,
                freshness_at=_max_ts(profile["updated_at"], *(r["updated_at"] for r in edu_rows)),
                limitation_note="Filled profile fields represent administrative eligibility metadata only, NOT technical capability.",
            )
        )

    # 2. Resume availability & approval/release (weight 20.0)
    res_weight = 20.0
    released_rvs = [r for r in tailored if str(r["version_status"]) == "released"]
    approved_rvs = [r for r in tailored if str(r["version_status"]) == "approved" or bool(r["approved_by_user"])]
    pdf_docs = [d for d in res_docs if str(d["file_kind"]) == "pdf"]
    tex_docs = [d for d in res_docs if str(d["file_kind"]) == "tex"]
    res_fresh = _max_ts(*(r["updated_at"] or r["created_at"] for r in tailored), *(d["uploaded_at"] for d in res_docs))

    if released_rvs:
        components.append(
            ReadinessComponentItem(
                component_key="resume_availability_and_release",
                label="Resume Availability & Release Status",
                status="complete",
                weight=0.20,
                earned_points=res_weight,
                max_points=res_weight,
                summary=f"{len(released_rvs)} formally released tailored resume version(s) + {len(pdf_docs)} master PDF(s).",
                contributing_records=[f"Released tailored version #{r['id']}" for r in released_rvs[:3]],
                missing_items=[] if tex_docs else ["Master .tex source pair recommended for format-preserving tailoring"],
                freshness_at=res_fresh,
                limitation_note="Only formally P7.05 'released' resumes count as full release-ready documents; unapproved drafts do not.",
            )
        )
    elif approved_rvs:
        components.append(
            ReadinessComponentItem(
                component_key="resume_availability_and_release",
                label="Resume Availability & Release Status",
                status="needs_attention",
                weight=0.20,
                earned_points=16.0,
                max_points=res_weight,
                summary=f"{len(approved_rvs)} approved version(s) pending final release transition.",
                contributing_records=[f"Approved tailored version #{r['id']}" for r in approved_rvs[:3]],
                missing_items=["Release approved resume version cleanly before application attachment"],
                freshness_at=res_fresh,
                limitation_note="Approved resumes remain one step short of released; unapproved drafts receive no release credit.",
            )
        )
    elif tailored or pdf_docs or tex_docs:
        pts = 9.0 if (pdf_docs and tex_docs) else 5.0
        missing_r = ["No P7.05 approved or released tailored resume version yet"]
        if not tex_docs:
            missing_r.append("Master .tex source missing")
        if not pdf_docs:
            missing_r.append("Master .pdf visual reference missing")
        components.append(
            ReadinessComponentItem(
                component_key="resume_availability_and_release",
                label="Resume Availability & Release Status",
                status="needs_attention",
                weight=0.20,
                earned_points=pts,
                max_points=res_weight,
                summary="Baseline resume or unapproved draft exists, but no version is formally approved/released.",
                contributing_records=[f"Master docs: {len(res_docs)}", f"Unapproved drafts: {len(tailored)}"],
                missing_items=missing_r,
                freshness_at=res_fresh,
                limitation_note="Draft/unapproved resumes NEVER count as approved or released resumes.",
            )
        )
        recs.append(
            ReadinessRecommendationItem(
                recommendation_key="readiness_approve_resume",
                indicator_kind="readiness",
                priority="high",
                title="Approve & Release a Tailored Resume Version",
                rationale="Baseline or draft documents exist without a P7.05 approved/released version.",
                target_route="/resumes",
                target_entity_type="resume",
            )
        )
    else:
        components.append(
            ReadinessComponentItem(
                component_key="resume_availability_and_release",
                label="Resume Availability & Release Status",
                status="incomplete",
                weight=0.20,
                earned_points=0.0,
                max_points=res_weight,
                summary="No master resume (.pdf/.tex) or tailored version uploaded in Resume Vault.",
                missing_items=["Upload master .pdf", "Upload master .tex source"],
                freshness_at=None,
                limitation_note="Resume Vault is empty.",
            )
        )
        recs.append(
            ReadinessRecommendationItem(
                recommendation_key="readiness_upload_master_resume",
                indicator_kind="readiness",
                priority="high",
                title="Upload Original Resume PDF & LaTeX Source",
                rationale="Resume Vault currently contains zero uploaded master resumes.",
                target_route="/resumes",
                target_entity_type="resume",
            )
        )

    # 3. Resume PDF QA status (weight 15.0)
    qa_weight = 15.0
    if not res_docs and not tailored:
        components.append(
            ReadinessComponentItem(
                component_key="resume_pdf_qa",
                label="Resume PDF QA Integrity",
                status="not_assessed",
                weight=0.15,
                earned_points=None,
                max_points=qa_weight,
                summary="Not assessed: no resume PDF exists yet for QA verification.",
                missing_items=["Upload or compile a resume PDF and run P7.04 PDF QA"],
                freshness_at=None,
                limitation_note="Excluded from evaluated denominator while no resume PDF exists rather than fabricated.",
            )
        )
    elif not qa_runs:
        components.append(
            ReadinessComponentItem(
                component_key="resume_pdf_qa",
                label="Resume PDF QA Integrity",
                status="incomplete",
                weight=0.15,
                earned_points=0.0,
                max_points=qa_weight,
                summary="Resume PDF exists, but P7.04 PDF QA checks have not been run yet.",
                missing_items=["Run P7.04 text, link, spelling, and page-limit QA check"],
                freshness_at=None,
                limitation_note="Unverified PDFs receive 0 QA points until validated.",
            )
        )
        recs.append(
            ReadinessRecommendationItem(
                recommendation_key="readiness_run_pdf_qa",
                indicator_kind="readiness",
                priority="high",
                title="Run P7.04 PDF QA on Current Resume",
                rationale="Uploaded or tailored resume PDF lacks any PDF QA verification run.",
                target_route="/resumes",
                target_entity_type="pdf_qa",
            )
        )
    else:
        latest_qa = qa_runs[0]
        latest_pdf_sha = (
            str(tailored[0]["compiled_pdf_sha256"])
            if tailored and tailored[0]["compiled_pdf_sha256"]
            else (str(pdf_docs[0]["sha256_checksum"]) if pdf_docs else None)
        )
        is_stale_qa = bool(latest_pdf_sha and str(latest_qa["pdf_sha256"]) != latest_pdf_sha)
        if is_stale_qa:
            components.append(
                ReadinessComponentItem(
                    component_key="resume_pdf_qa",
                    label="Resume PDF QA Integrity",
                    status="stale",
                    weight=0.15,
                    earned_points=5.0,
                    max_points=qa_weight,
                    summary="Stale PDF QA: latest resume PDF checksum changed after the last QA run.",
                    contributing_records=[f"Last QA #{latest_qa['id']} ({latest_qa['overall_status']})"],
                    missing_items=["Re-run P7.04 PDF QA against updated PDF SHA-256"],
                    freshness_at=latest_qa["created_at"],
                    limitation_note="Checksum mismatch automatically invalidates stale QA passes.",
                )
            )
            recs.append(
                ReadinessRecommendationItem(
                    recommendation_key="readiness_rerun_stale_qa",
                    indicator_kind="readiness",
                    priority="high",
                    title="Re-run Stale PDF QA Verification",
                    rationale="Current PDF SHA-256 differs from the latest recorded P7.04 QA run.",
                    target_route="/resumes",
                    target_entity_type="pdf_qa",
                )
            )
        else:
            qst = str(latest_qa["overall_status"])
            pts = qa_weight if qst == "passed" else 12.0 if qst == "passed_with_warnings" else 2.0
            cstatus = "complete" if qst == "passed" else "needs_attention" if qst == "passed_with_warnings" else "incomplete"
            components.append(
                ReadinessComponentItem(
                    component_key="resume_pdf_qa",
                    label="Resume PDF QA Integrity",
                    status=cstatus,  # type: ignore[arg-type]
                    weight=0.15,
                    earned_points=pts,
                    max_points=qa_weight,
                    summary=f"Latest matching PDF QA status: {qst}.",
                    contributing_records=[f"QA Run #{latest_qa['id']} (SHA matches latest PDF)"],
                    missing_items=[] if qst == "passed" else ["Resolve QA warnings or blocking errors"],
                    freshness_at=latest_qa["created_at"],
                    limitation_note="Measures structural/text/link/spelling QA only; never guarantees ATS parsing.",
                )
            )

    # 4. Verified skills & supporting evidence (weight 20.0)
    sk_weight = 20.0
    verified_skill_ids = {
        int(e["skill_id"]) for e in ev_rows if str(e["verification_status"]) == "verified"
    }
    verified_l2_plus = [
        s
        for s in skills
        if int(s["id"]) in verified_skill_ids and str(s["proficiency_level"]) in {"L2", "L3", "L4", "L5"}
    ]
    unverified_skills = [s for s in skills if int(s["id"]) not in verified_skill_ids]
    sk_fresh = _max_ts(*(s["updated_at"] for s in skills), *(e["updated_at"] for e in ev_rows))
    if not skills:
        components.append(
            ReadinessComponentItem(
                component_key="verified_skills_and_evidence",
                label="Verified Skills & Concrete Evidence",
                status="not_assessed",
                weight=0.20,
                earned_points=None,
                max_points=sk_weight,
                summary="Not assessed: Skills Matrix contains zero recorded skills.",
                missing_items=["Add target skills with verified code/project/assessment evidence"],
                freshness_at=None,
                limitation_note="Unassessed rather than scored zero; study hours & unverified claims never prove proficiency.",
            )
        )
        recs.append(
            ReadinessRecommendationItem(
                recommendation_key="readiness_add_skills",
                indicator_kind="readiness",
                priority="high",
                title="Populate Skills Matrix with Verified Evidence",
                rationale="No skills recorded in Career Vault yet.",
                target_route="/skills",
                target_entity_type="skills",
            )
        )
    else:
        ratio = len(verified_l2_plus) / len(skills)
        depth_factor = min(1.0, len(verified_l2_plus) / 5.0)
        earned = round(sk_weight * (0.65 * ratio + 0.35 * depth_factor), 2)
        st = "complete" if ratio >= 0.75 and len(verified_l2_plus) >= 3 else "needs_attention"
        components.append(
            ReadinessComponentItem(
                component_key="verified_skills_and_evidence",
                label="Verified Skills & Concrete Evidence",
                status=st,  # type: ignore[arg-type]
                weight=0.20,
                earned_points=earned,
                max_points=sk_weight,
                summary=f"{len(verified_l2_plus)}/{len(skills)} skills at L2–L5 have verified evidence; {len(unverified_skills)} lack verified proof.",
                contributing_records=[f"{s['display_name']} ({s['proficiency_level']})" for s in verified_l2_plus[:5]],
                missing_items=[f"Unverified: {s['display_name']}" for s in unverified_skills[:4]],
                freshness_at=sk_fresh,
                limitation_note="Unverified skills, L0/L1 familiarity, course certificates without practice, and study hours are strictly excluded from verified counts.",
            )
        )
        if unverified_skills:
            first_u = unverified_skills[0]
            recs.append(
                ReadinessRecommendationItem(
                    recommendation_key=f"readiness_verify_skill_{first_u['id']}",
                    indicator_kind="readiness",
                    priority="medium",
                    title=f"Attach Verified Evidence for Skill: {first_u['display_name']}",
                    rationale=f"{len(unverified_skills)} skill(s) currently lack verified evidence and receive 0 verification credit.",
                    target_route="/skills",
                    target_entity_type="skill",
                    target_entity_id=int(first_u["id"]),
                )
            )

    # 5. Portfolio projects & approved P9.01 deep-dives (weight 15.0)
    port_weight = 15.0
    approved_dd = [d for d in deep_dives if str(d["status"]) == "approved"]
    port_fresh = _max_ts(*(r["updated_at"] for r in repos), *(d["updated_at"] for d in deep_dives))
    if not repos and not deep_dives:
        components.append(
            ReadinessComponentItem(
                component_key="portfolio_and_deep_dives",
                label="Portfolio Code Analysis & Deep-Dives",
                status="not_assessed",
                weight=0.15,
                earned_points=None,
                max_points=port_weight,
                summary="Not assessed: zero GitHub repositories synced or analyzed yet.",
                missing_items=["Discover & statically analyze portfolio repositories", "Approve a P9.01 Project Deep-Dive"],
                freshness_at=None,
                limitation_note="Requires local code inspection & project deep-dive rather than README summaries.",
            )
        )
    else:
        has_snap = len(snaps) > 0
        if has_snap and approved_dd:
            pts, st = port_weight, "complete"
            missing_p: list[str] = []
        elif has_snap or deep_dives:
            pts, st = 8.0, "needs_attention"
            missing_p = ["Approve at least one P9.01 project deep-dive"] if not approved_dd else ["Run static P5.03 code analysis"]
        else:
            pts, st = 3.0, "incomplete"
            missing_p = ["Clone and statically analyze repositories", "Generate project deep-dive"]
        components.append(
            ReadinessComponentItem(
                component_key="portfolio_and_deep_dives",
                label="Portfolio Code Analysis & Deep-Dives",
                status=st,  # type: ignore[arg-type]
                weight=0.15,
                earned_points=pts,
                max_points=port_weight,
                summary=f"{len(snaps)} code-analyzed repo(s); {len(approved_dd)} approved deep-dive(s).",
                contributing_records=[f"Analyzed repos: {len(snaps)}", f"Approved deep-dives: {len(approved_dd)}"],
                missing_items=missing_p,
                freshness_at=port_fresh,
                limitation_note="Only P5.03 code snapshots and P9.01 human-approved deep-dives count as interview-ready portfolio proof.",
            )
        )
        if not approved_dd:
            recs.append(
                ReadinessRecommendationItem(
                    recommendation_key="readiness_approve_deep_dive",
                    indicator_kind="readiness",
                    priority="medium",
                    title="Complete & Approve a Project Deep-Dive",
                    rationale="GitHub repositories exist without an approved P9.01 30s/2m architecture walkthrough.",
                    target_route="/interviews",
                    target_entity_type="project_deep_dive",
                )
            )

    # 6. Interview prep activity & open gaps (weight 15.0)
    int_weight = 15.0
    completed_mocks = [s for s in mock_sessions if str(s["status"]) == "completed"]
    open_weak = [w for w in weak_topics if str(w["user_status"]) in {"active", "priority_flagged"}]
    int_fresh = _max_ts(*(s["updated_at"] for s in mock_sessions), *(w["updated_at"] for w in weak_topics))
    if not mock_sessions and not open_weak and not critical_gaps:
        components.append(
            ReadinessComponentItem(
                component_key="interview_preparation_activity",
                label="Interview Preparation & Open Gaps",
                status="not_assessed",
                weight=0.15,
                earned_points=None,
                max_points=int_weight,
                summary="Not assessed: no completed mock interviews or logged weak-topic reviews yet.",
                missing_items=["Complete a P9.02/P9.03 mock interview session"],
                freshness_at=None,
                limitation_note="Mock interview practice improves personal readiness; scores do NOT predict employer interview outcomes.",
            )
        )
    else:
        base = min(1.0, len(completed_mocks) / 2.0) * 11.0 + (4.0 if mock_evals else 0.0)
        penalty = min(8.0, len(open_weak) * 2.0 + len(critical_gaps) * 1.5)
        earned = round(max(0.0, min(int_weight, base - penalty)), 2)
        missing_i: list[str] = []
        if not completed_mocks:
            missing_i.append("Zero completed mock interview sessions")
        if open_weak:
            missing_i.append(f"{len(open_weak)} open weak mock-interview topic(s)")
        if critical_gaps:
            missing_i.append(f"{len(critical_gaps)} unresolved critical/high P8.01 skill gap(s)")
        st = "complete" if not missing_i and len(completed_mocks) >= 2 else "needs_attention"
        components.append(
            ReadinessComponentItem(
                component_key="interview_preparation_activity",
                label="Interview Preparation & Open Gaps",
                status=st,  # type: ignore[arg-type]
                weight=0.15,
                earned_points=earned,
                max_points=int_weight,
                summary=f"{len(completed_mocks)} completed mock interview(s); {len(open_weak)} open weak topics; {len(critical_gaps)} high/critical recurring skill gaps.",
                contributing_records=[f"Completed mocks: {len(completed_mocks)}", f"Evaluations: {len(mock_evals)}"],
                missing_items=missing_i,
                freshness_at=int_fresh,
                limitation_note="Open gaps & weak topics reduce readiness until resolved via practice or verification.",
            )
        )
        if open_weak:
            recs.append(
                ReadinessRecommendationItem(
                    recommendation_key="readiness_review_weak_topics",
                    indicator_kind="readiness",
                    priority="medium",
                    title="Review Flagged Weak Mock-Interview Topics",
                    rationale=f"{len(open_weak)} weak topic(s) remain active/priority-flagged in Interview Center.",
                    target_route="/interviews",
                    target_entity_type="weak_topics",
                )
            )
        if critical_gaps:
            recs.append(
                ReadinessRecommendationItem(
                    recommendation_key="readiness_address_skill_gaps",
                    indicator_kind="readiness",
                    priority="high",
                    title=f"Address Recurring Gap: {critical_gaps[0]['display_name']}",
                    rationale=f"{len(critical_gaps)} critical/high skill gap(s) identified across target roles.",
                    target_route="/learning",
                    target_entity_type="skill_gaps",
                )
            )

    evaluated = [c for c in components if c.earned_points is not None]
    not_assessed_cnt = sum(1 for c in components if c.status == "not_assessed")
    stale_cnt = sum(1 for c in components if c.status == "stale")
    coverage_pct = round((len(evaluated) / len(components)) * 100.0, 1)

    if not evaluated or (
        profile is not None
        and not bool(profile["is_initialized"])
        and len(evaluated) <= 2
        and sum(c.earned_points or 0.0 for c in evaluated) == 0.0
    ):
        num = 0.0 if evaluated else None
        denom = round(sum(c.max_points for c in evaluated), 2) if evaluated else None
        score_pct = None if num is None else 0.0
        status_label = "Not Yet Initialized / Incomplete" if score_pct is None else "Needs Setup"
    else:
        num = round(sum(c.earned_points or 0.0 for c in evaluated), 2)
        denom = round(sum(c.max_points for c in evaluated), 2)
        score_pct = round((num / denom) * 100.0, 1) if denom > 0 else None
        if score_pct is None:
            status_label = "Not Assessed"
        elif stale_cnt > 0:
            status_label = "Needs Attention (Stale Artifacts)"
        elif score_pct >= 80.0 and not_assessed_cnt == 0:
            status_label = "Preparation Complete"
        elif score_pct >= 55.0:
            status_label = "In Progress / Needs Attention"
        else:
            status_label = "Incomplete Preparation"

    freshness = _max_ts(*(c.freshness_at for c in components))
    transparency = FormulaTransparency(
        formula_version=READINESS_FORMULA_VERSION,
        formula_expression="(sum_evaluated_earned / sum_evaluated_max) * 100 across 6 independent prep criteria",
        weights={c.component_key: c.weight for c in components},
        numerator=num,
        denominator=denom,
        required_data=["candidate_profile", "education_records", "resume_documents/tailored", "pdf_qa_runs", "skills+verified_evidence", "github_analyses+deep_dives", "mock_interviews"],
        contributing_records={
            "evaluated_components": len(evaluated),
            "not_assessed_components": not_assessed_cnt,
            "stale_components": stale_cnt,
            "verified_skills": len(verified_l2_plus),
            "released_resumes": len(released_rvs),
        },
        missing_data_treatment="Components with zero applicable source artifacts remain 'not_assessed' (excluded from evaluated denominator rather than padded with arbitrary points).",
        exclusions=[
            "Unverified skills, L0 skills, study hours, and course completions never count as verified technical capability.",
            "Draft/unapproved resumes never count as formally released resumes.",
        ],
        limitations=[
            "Measures personal preparation assets inside JOB OS ONLY; NOT a measure of employer competitiveness or hiring odds.",
        ],
        data_freshness=freshness,
        calculated_at=now_iso,
    )
    report = ReadinessIndicatorReport(
        status_label=status_label,
        score_pct=score_pct,
        completeness_coverage_pct=coverage_pct,
        evaluated_components_count=len(evaluated),
        not_assessed_components_count=not_assessed_cnt,
        stale_components_count=stale_cnt,
        components=components,
        transparency=transparency,
        disclaimer="Preparation readiness reflects local vault completeness & verification only — NOT a probability of interviews or offers.",
    )
    return report, recs


def compute_competitiveness_indicator(
    conn: sqlite3.Connection,
    now_iso: str,
    *,
    job_ids: list[int] | None = None,
    role_category: RoleCategoryChoice | None = None,
) -> tuple[CompetitivenessIndicatorReport, list[ReadinessRecommendationItem]]:
    recs: list[ReadinessRecommendationItem] = []

    jobs_q = conn.execute("SELECT * FROM jobs WHERE is_active = 1 ORDER BY id ASC;").fetchall()
    overrides = {
        int(r["job_id"]): str(r["role_category"])
        for r in conn.execute("SELECT job_id, role_category FROM job_role_classifications;").fetchall()
    }
    skills_by_id = {int(r["id"]): r for r in conn.execute("SELECT * FROM skills;").fetchall()}
    verified_skill_ids = {
        int(r["skill_id"])
        for r in conn.execute("SELECT DISTINCT skill_id FROM skill_evidence WHERE verification_status = 'verified';").fetchall()
    }

    target_jobs: list[tuple[sqlite3.Row, RoleCategoryChoice]] = []
    for j in jobs_q:
        jid = int(j["id"])
        if job_ids and jid not in job_ids:
            continue
        rcat: RoleCategoryChoice = overrides.get(jid) or _classify_role_auto(j["title"])[0]  # type: ignore[assignment]
        if role_category and rcat != role_category:
            continue
        target_jobs.append((j, rcat))

    if not target_jobs:
        transparency = FormulaTransparency(
            formula_version=COMPETITIVENESS_FORMULA_VERSION,
            formula_expression="Unavailable: 0 active target jobs selected",
            weights={"mandatory_coverage": 0.50, "preferred_coverage": 0.25, "proficiency_alignment": 0.15, "resume_keyword_coverage": 0.10},
            numerator=None,
            denominator=None,
            required_data=["Active target jobs", "P7.02 job_requirements", "P7.02 jd_requirement_evidence_maps", "Skills Matrix evidence"],
            contributing_records={"target_jobs": 0},
            missing_data_treatment="Displays 'Not enough data' cleanly instead of inventing a score.",
            exclusions=["Does not compare or rank against external applicants."],
            limitations=["Select or import active target jobs and extract P7.02 requirements first."],
            data_freshness=None,
            calculated_at=now_iso,
        )
        return (
            CompetitivenessIndicatorReport(
                status_label="Not enough data",
                score_pct=None,
                is_ats_score=False,
                target_jobs_selected=0,
                jobs_with_extracted_requirements=0,
                jobs_unextracted_or_stale=0,
                breakdown=RequirementCoverageBreakdown(),
                role_comparisons=[],
                transparency=transparency,
                disclaimer="Transparent evidence alignment index across selected JDs ONLY; NOT an ATS score, applicant rank, or hiring probability.",
            ),
            recs,
        )

    reqs_by_job: dict[int, list[sqlite3.Row]] = defaultdict(list)
    for r in conn.execute("SELECT * FROM job_requirements;").fetchall():
        reqs_by_job[int(r["job_id"])].append(r)

    maps_by_req: dict[int, list[sqlite3.Row]] = defaultdict(list)
    for m in conn.execute("SELECT * FROM jd_requirement_evidence_maps ORDER BY is_primary DESC, id ASC;").fetchall():
        if m["requirement_id"] is not None:
            maps_by_req[int(m["requirement_id"])].append(m)

    qa_by_job: dict[int, sqlite3.Row] = {}
    for q in conn.execute(
        "SELECT * FROM pdf_qa_runs WHERE job_id IS NOT NULL ORDER BY id DESC;"
    ).fetchall():
        jid = int(q["job_id"])
        if jid not in qa_by_job:
            qa_by_job[jid] = q

    total_bk = RequirementCoverageBreakdown()
    role_acc: dict[RoleCategoryChoice, dict[str, Any]] = defaultdict(
        lambda: {
            "jobs": 0,
            "extracted": 0,
            "mand_scores": [],
            "pref_scores": [],
            "prof_scores": [],
            "qa_pcts": [],
            "bk": RequirementCoverageBreakdown(),
            "gaps": [],
        }
    )

    jobs_extracted = 0
    jobs_unextracted = 0
    freshness_list: list[str | None] = []
    all_mand: list[float] = []
    all_pref: list[float] = []
    all_prof: list[float] = []
    all_qa: list[float] = []

    for j, rcat in target_jobs:
        jid = int(j["id"])
        freshness_list.append(j["updated_at"])
        r_entry = role_acc[rcat]
        r_entry["jobs"] += 1
        jreqs = reqs_by_job.get(jid, [])
        if not jreqs:
            jobs_unextracted += 1
            total_bk.unextracted_or_stale_jobs += 1
            r_entry["bk"].unextracted_or_stale_jobs += 1
            recs.append(
                ReadinessRecommendationItem(
                    recommendation_key=f"comp_extract_reqs_{jid}",
                    indicator_kind="competitiveness",
                    priority="medium",
                    title=f"Extract P7.02 Requirements for {j['title']} ({j['company_name']})",
                    rationale="Target job lacks extracted structured requirements, leaving role competitiveness unknown.",
                    target_route=f"/jobs/{jid}",
                    target_entity_type="job",
                    target_entity_id=jid,
                )
            )
            continue

        jobs_extracted += 1
        r_entry["extracted"] += 1
        freshness_list.extend(req["updated_at"] for req in jreqs)

        for req in jreqs:
            rid = int(req["id"])
            cls_type = str(req["classification"])
            maps = maps_by_req.get(rid, [])
            msid = req["matched_skill_id"]
            sk = skills_by_id.get(int(msid)) if msid is not None else None
            sk_verified = bool(msid is not None and int(msid) in verified_skill_ids)

            bucket: str
            if not maps and sk is None:
                bucket = "unmapped_requirement"
                total_bk.unmapped_requirement += 1
                r_entry["bk"].unmapped_requirement += 1
            elif maps:
                top_m = str(maps[0]["match_classification"])
                rev = str(maps[0]["human_review_status"])
                if top_m == "direct_evidence" and (sk_verified or str(maps[0]["source_type"]) in {"project_code", "certification", "resume_fact"}):
                    bucket = "demonstrated_verified"
                    total_bk.demonstrated_verified += 1
                    r_entry["bk"].demonstrated_verified += 1
                elif top_m == "direct_evidence" or rev == "confirmed" or top_m == "partial_evidence":
                    bucket = "user_confirmed"
                    total_bk.user_confirmed += 1
                    r_entry["bk"].user_confirmed += 1
                elif top_m == "transferable_evidence":
                    bucket = "transferable_only"
                    total_bk.transferable_only += 1
                    r_entry["bk"].transferable_only += 1
                elif top_m == "needs_review":
                    bucket = "insufficient_evidence"
                    total_bk.insufficient_evidence += 1
                    r_entry["bk"].insufficient_evidence += 1
                else:
                    bucket = "missing_skill"
                    total_bk.missing_skill += 1
                    r_entry["bk"].missing_skill += 1
                    r_entry["gaps"].append(str(req["display_label"]))
            else:
                # Matched skill directly without P7.02 mapping row yet
                lvl = str(sk["proficiency_level"]) if sk is not None else "L0"
                if sk_verified and lvl in {"L3", "L4", "L5"}:
                    bucket = "demonstrated_verified"
                    total_bk.demonstrated_verified += 1
                    r_entry["bk"].demonstrated_verified += 1
                elif sk_verified and lvl == "L2":
                    bucket = "user_confirmed"
                    total_bk.user_confirmed += 1
                    r_entry["bk"].user_confirmed += 1
                else:
                    bucket = "insufficient_evidence"
                    total_bk.insufficient_evidence += 1
                    r_entry["bk"].insufficient_evidence += 1
                    r_entry["gaps"].append(str(req["display_label"]))

            if bucket in _MATCH_SCORE:
                val = _MATCH_SCORE[bucket]
                if cls_type == "mandatory":
                    all_mand.append(val)
                    r_entry["mand_scores"].append(val)
                elif cls_type == "preferred":
                    all_pref.append(val)
                    r_entry["pref_scores"].append(val)
                if sk is not None:
                    lvl_s = _LEVEL_SCORE.get(str(sk["proficiency_level"]), 0.0) if sk_verified else min(0.30, _LEVEL_SCORE.get(str(sk["proficiency_level"]), 0.0))
                    all_prof.append(lvl_s)
                    r_entry["prof_scores"].append(lvl_s)

        qa = qa_by_job.get(jid)
        if qa is not None:
            try:
                cov = json.loads(qa["coverage_report_json"] or "{}")
                if isinstance(cov, dict) and cov.get("coverage_pct") is not None:
                    pct_val = float(cov["coverage_pct"]) / 100.0
                    all_qa.append(pct_val)
                    r_entry["qa_pcts"].append(pct_val)
            except Exception:
                pass

    def _compute_subscore(mand: list[float], pref: list[float], prof: list[float], qas: list[float]) -> tuple[float | None, float | None, float | None, float | None, float | None, dict[str, float]]:
        parts: list[tuple[str, float, float]] = []
        weights_used: dict[str, float] = {}
        mand_pct = round(sum(mand) / len(mand) * 100.0, 1) if mand else None
        pref_pct = round(sum(pref) / len(pref) * 100.0, 1) if pref else None
        prof_pct = round(sum(prof) / len(prof) * 100.0, 1) if prof else None
        qa_pct = round(sum(qas) / len(qas) * 100.0, 1) if qas else None

        if mand_pct is not None:
            parts.append(("mandatory_coverage", 0.50, mand_pct))
            weights_used["mandatory_coverage"] = 0.50
        if pref_pct is not None:
            parts.append(("preferred_coverage", 0.25, pref_pct))
            weights_used["preferred_coverage"] = 0.25
        if prof_pct is not None:
            parts.append(("proficiency_alignment", 0.15, prof_pct))
            weights_used["proficiency_alignment"] = 0.15
        if qa_pct is not None:
            parts.append(("resume_keyword_coverage", 0.10, qa_pct))
            weights_used["resume_keyword_coverage"] = 0.10

        w_sum = sum(w for _, w, _ in parts)
        if w_sum <= 0:
            return None, mand_pct, pref_pct, prof_pct, qa_pct, weights_used
        final = round(sum(w * s for _, w, s in parts) / w_sum, 1)
        return final, mand_pct, pref_pct, prof_pct, qa_pct, weights_used

    overall_score, mand_pct, pref_pct, prof_pct, qa_pct, weights_used = _compute_subscore(
        all_mand, all_pref, all_prof, all_qa
    )

    role_comparisons: list[RoleCompetitivenessComparison] = []
    for rcat, entry in sorted(role_acc.items(), key=lambda x: x[0]):
        r_score, r_mand, r_pref, _, _, _ = _compute_subscore(
            entry["mand_scores"], entry["pref_scores"], entry["prof_scores"], entry["qa_pcts"]
        )
        r_status = (
            "Not enough data"
            if r_score is None
            else ("Strong Evidence Alignment" if r_score >= 75.0 else "Moderate Evidence Alignment" if r_score >= 45.0 else "High Evidence Gaps")
        )
        role_comparisons.append(
            RoleCompetitivenessComparison(
                role_category=rcat,
                target_jobs_count=entry["jobs"],
                extracted_jobs_count=entry["extracted"],
                mandatory_coverage_pct=r_mand,
                preferred_coverage_pct=r_pref,
                competitiveness_pct=r_score,
                status_label=r_status,
                breakdown=entry["bk"],
                gap_skills=sorted(set(entry["gaps"]))[:6],
            )
        )

    if jobs_extracted == 0 or overall_score is None:
        status_label = "Not enough data"
    elif overall_score >= 75.0:
        status_label = "Strong Role Evidence Alignment"
    elif overall_score >= 45.0:
        status_label = "Moderate Alignment (Gaps Identified)"
    else:
        status_label = "Low Verified Evidence Coverage"

    transparency = FormulaTransparency(
        formula_version=COMPETITIVENESS_FORMULA_VERSION,
        formula_expression="Normalized weighted average over assessable components (mandatory=0.50, preferred=0.25, proficiency=0.15, P7.04_keyword_qa=0.10)",
        weights=weights_used,
        numerator=overall_score,
        denominator=100.0 if overall_score is not None else None,
        required_data=["Active target jobs", "P7.02 job_requirements", "jd_requirement_evidence_maps", "Verified Skills Matrix", "Optional P7.04 pdf_qa_runs"],
        contributing_records={
            "target_jobs_selected": len(target_jobs),
            "jobs_with_extracted_requirements": jobs_extracted,
            "jobs_unextracted_or_stale": jobs_unextracted,
            "evaluated_mandatory_reqs": len(all_mand),
            "evaluated_preferred_reqs": len(all_pref),
            "unmapped_unknown_reqs": total_bk.unmapped_requirement,
        },
        missing_data_treatment="Unextracted jobs and unmapped requirements stay explicitly separated as unknown; missing PDF QA keyword coverage is omitted cleanly and remaining weights re-normalize rather than penalizing as 0.",
        exclusions=[
            "Transferable skills score 0.45 (partial credit) rather than full direct demonstration (1.0).",
            "Never ranks against external candidates or claims employer ATS scoring.",
        ],
        limitations=[
            "Competitiveness measures your documented evidence against target job descriptions in JOB OS ONLY; NOT hiring odds.",
        ],
        data_freshness=_max_ts(*freshness_list),
        calculated_at=now_iso,
    )
    report = CompetitivenessIndicatorReport(
        status_label=status_label,
        score_pct=overall_score,
        is_ats_score=False,
        target_jobs_selected=len(target_jobs),
        jobs_with_extracted_requirements=jobs_extracted,
        jobs_unextracted_or_stale=jobs_unextracted,
        mandatory_coverage_pct=mand_pct,
        preferred_coverage_pct=pref_pct,
        proficiency_alignment_pct=prof_pct,
        resume_keyword_coverage_pct=qa_pct,
        breakdown=total_bk,
        role_comparisons=role_comparisons,
        transparency=transparency,
        disclaimer="Measures documented evidence fit against selected JDs ONLY; NOT an ATS score, peer rank, or interview probability.",
    )
    return report, recs


def compute_pipeline_health_indicator(
    db: DatabaseManager,
    conn: sqlite3.Connection,
    now_iso: str,
    *,
    now_utc: datetime | None = None,
) -> tuple[PipelineHealthIndicatorReport, list[ReadinessRecommendationItem]]:
    recs: list[ReadinessRecommendationItem] = []
    config = load_pipeline_health_config(db)
    now_dt = now_utc or datetime.now(timezone.utc)
    cutoff_30d = now_dt - timedelta(days=30)
    cutoff_14d = now_dt - timedelta(days=14)
    stale_cutoff = now_dt - timedelta(days=config.stale_stage_days)

    active_jobs = conn.execute("SELECT id FROM jobs WHERE is_active = 1;").fetchall()
    apps = conn.execute("SELECT * FROM applications ORDER BY id ASC;").fetchall()
    events = conn.execute("SELECT * FROM application_events;").fetchall()
    interactions = conn.execute("SELECT * FROM contact_interactions;").fetchall()
    sub_vers = {
        int(r["application_id"]): r
        for r in conn.execute("SELECT * FROM submission_verifications ORDER BY updated_at ASC, id ASC;").fetchall()
    }
    fu_queue = get_dashboard_action_queue(db, now_utc=now_utc)

    active_states = {"shortlisted", "preparing", "ready_to_apply", "applied", "assessment", "recruiter_screening", "technical_interview", "hr_interview", "final_round"}
    submitted_wait_states = {"applied", "assessment"}
    active_apps = [a for a in apps if str(a["current_status"]) in active_states]
    submitted_apps = [
        a for a in apps
        if a["applied_at"] is not None or str(a["current_status"]) in {"applied", "assessment", "recruiter_screening", "technical_interview", "hr_interview", "final_round", "offer", "rejected", "ghosted"}
    ]
    awaiting_resp_apps = [a for a in apps if str(a["current_status"]) in submitted_wait_states]

    ints_by_app: dict[int, list[sqlite3.Row]] = defaultdict(list)
    recent_contacts = 0
    for ci in interactions:
        if ci["application_id"] is not None:
            ints_by_app[int(ci["application_id"])].append(ci)
        dt_ci = _parse_utc(ci["interaction_at"])
        if dt_ci and dt_ci >= cutoff_30d:
            recent_contacts += 1

    no_resp_recorded = 0
    no_resp_received = 0
    resp_unknown = 0
    stale_stage_apps: list[sqlite3.Row] = []
    missing_meta_cnt = 0

    for a in apps:
        aid = int(a["id"])
        st = str(a["current_status"])
        sv = sub_vers.get(aid)
        if sv is not None and str(sv["verification_state"]) == "submission_status_unknown" and not bool(sv["user_manually_verified"]):
            resp_unknown += 1
        elif st == "ghosted" or str(a["attention_flag"]) == "no_response":
            no_resp_received += 1
        elif st in submitted_wait_states:
            has_incoming = any(str(ci["direction"]) == "incoming" for ci in ints_by_app.get(aid, []))
            if not has_incoming:
                no_resp_recorded += 1

        if st in active_states:
            last_dt = _parse_utc(a["last_activity_at"])
            if last_dt and last_dt < stale_cutoff:
                stale_stage_apps.append(a)

        if a in submitted_apps and (not a["applied_at"] or not (a["application_source"] or "").strip() or not (a["resume_version_ref"] or "").strip()):
            missing_meta_cnt += 1

    recent_movement = sum(
        1 for ev in events
        if (dt := _parse_utc(ev["occurred_at"])) is not None and dt >= cutoff_14d
    )

    jobs_with_apps = {int(a["job_id"]) for a in active_apps}
    active_opps = len([j for j in active_jobs if int(j["id"]) not in jobs_with_apps]) + len(active_apps)
    overdue_fu = fu_queue.counts.overdue
    pending_fu = fu_queue.counts.due_today + fu_queue.counts.overdue + fu_queue.counts.upcoming

    resp_dist = PipelineResponseDistinction(
        no_response_recorded=no_resp_recorded,
        no_response_received=no_resp_received,
        response_unknown=resp_unknown,
        explanation="JOB OS distinguishes applications simply awaiting logged interactions ('no_response_recorded') from explicitly flagged ghosted/no-response apps ('no_response_received') and uncertain verification states ('response_unknown').",
    )

    attention_items: list[str] = []
    if overdue_fu >= config.overdue_followup_warning_threshold:
        attention_items.append(f"{overdue_fu} overdue follow-up reminder(s) require attention.")
        recs.append(
            ReadinessRecommendationItem(
                recommendation_key="pipeline_resolve_overdue_followups",
                indicator_kind="pipeline_health",
                priority="high",
                title=f"Resolve {overdue_fu} Overdue Follow-Up(s)",
                rationale="Overdue follow-up dates have passed without completion or snooze.",
                target_route="/follow-ups",
                target_entity_type="follow_ups",
            )
        )
    if stale_stage_apps:
        attention_items.append(f"{len(stale_stage_apps)} active application(s) unchanged for >{config.stale_stage_days} days.")
        first_stale = stale_stage_apps[0]
        recs.append(
            ReadinessRecommendationItem(
                recommendation_key=f"pipeline_update_stale_app_{first_stale['id']}",
                indicator_kind="pipeline_health",
                priority="medium",
                title=f"Review Stale Application: {first_stale['job_title_snapshot']}",
                rationale=f"No activity recorded for >{config.stale_stage_days} days; update stage, outcome, or follow-up.",
                target_route="/applications",
                target_entity_type="application",
                target_entity_id=int(first_stale["id"]),
            )
        )
    if resp_unknown > 0:
        attention_items.append(f"{resp_unknown} submission verification(s) in submission_status_unknown.")
        recs.append(
            ReadinessRecommendationItem(
                recommendation_key="pipeline_verify_unknown_submission",
                indicator_kind="pipeline_health",
                priority="high",
                title="Confirm Unknown Submission Outcome",
                rationale=f"{resp_unknown} submission(s) could not be auto-confirmed; verify portal/email before assuming applied.",
                target_route="/applications",
                target_entity_type="submission_verification",
            )
        )
    if missing_meta_cnt > 0:
        attention_items.append(f"{missing_meta_cnt} submitted application(s) missing source, timestamp, or resume reference.")

    is_neutral = config.intentionally_paused or (len(apps) == 0 and overdue_fu == 0)
    freshness = _max_ts(*(a["updated_at"] for a in apps), *(ev["occurred_at"] for ev in events), *(ci["interaction_at"] for ci in interactions))

    if is_neutral:
        neutral_reason = (
            "Pipeline intentionally marked paused in settings (no health penalty applied)."
            if config.intentionally_paused
            else "Zero tracked applications in pipeline; neutral state without penalizing idle capacity."
        )
        transparency = FormulaTransparency(
            formula_version=PIPELINE_HEALTH_FORMULA_VERSION,
            formula_expression="Neutral status returned when intentionally_paused=true OR zero applications & zero overdue follow-ups.",
            weights={"followup_hygiene": 0.25, "stage_freshness": 0.25, "tracking_completeness": 0.25, "verification_clarity": 0.25},
            numerator=None,
            denominator=None,
            required_data=["applications", "follow_ups", "submission_verifications", "contact_interactions"],
            contributing_records={"total_applications": len(apps), "overdue_followups": overdue_fu},
            missing_data_treatment="Idle or intentionally paused pipelines are reported as neutral rather than penalized.",
            exclusions=["Does NOT measure candidate skill or predict employer decisions."],
            limitations=[neutral_reason],
            data_freshness=freshness,
            calculated_at=now_iso,
        )
        return (
            PipelineHealthIndicatorReport(
                status_label="Paused / Idle (No Penalty)",
                is_neutral_idle_or_paused=True,
                neutral_reason=neutral_reason,
                score_pct=None,
                config=config,
                active_opportunities_count=active_opps,
                total_applications_count=len(apps),
                active_applications_count=len(active_apps),
                awaiting_response_count=len(awaiting_resp_apps),
                pending_followups_count=pending_fu,
                overdue_followups_count=overdue_fu,
                stale_stage_count=len(stale_stage_apps),
                uncertain_submissions_count=resp_unknown,
                contact_interactions_30d=recent_contacts,
                missing_tracking_metadata_count=missing_meta_cnt,
                recent_movement_14d=recent_movement,
                response_distinction=resp_dist,
                attention_items=attention_items,
                transparency=transparency,
                disclaimer="Workflow hygiene indicator ONLY; reflects local follow-up & tracking timeliness, never employer interest.",
            ),
            recs,
        )

    # Active hygiene score across 4 transparent 25-pt checks (100 max)
    fu_pts = max(0.0, 25.0 - overdue_fu * 10.0)
    stale_pts = 25.0 if not active_apps else max(0.0, 25.0 * (1.0 - (len(stale_stage_apps) / len(active_apps))))
    meta_pts = 25.0 if not submitted_apps else max(0.0, 25.0 * (1.0 - (missing_meta_cnt / len(submitted_apps))))
    ver_pts = max(0.0, 25.0 - resp_unknown * 12.5)
    num = round(fu_pts + stale_pts + meta_pts + ver_pts, 1)
    denom = 100.0
    score_pct = round((num / denom) * 100.0, 1)

    if score_pct >= 80.0:
        status_label = "Healthy Pipeline Hygiene"
    elif score_pct >= 55.0:
        status_label = "Needs Follow-Up / Cleanup"
    else:
        status_label = "Attention Needed"

    transparency = FormulaTransparency(
        formula_version=PIPELINE_HEALTH_FORMULA_VERSION,
        formula_expression="sum(followup_hygiene[25], stage_freshness[25], tracking_completeness[25], verification_clarity[25])",
        weights={"followup_hygiene": 0.25, "stage_freshness": 0.25, "tracking_completeness": 0.25, "verification_clarity": 0.25},
        numerator=num,
        denominator=denom,
        required_data=["applications", "follow_ups", "application_events", "submission_verifications", "contact_interactions"],
        contributing_records={
            "active_applications": len(active_apps),
            "overdue_followups": overdue_fu,
            "stale_stage_apps": len(stale_stage_apps),
            "missing_metadata_apps": missing_meta_cnt,
            "uncertain_submissions": resp_unknown,
        },
        missing_data_treatment="Missing response logs remain 'no_response_recorded' instead of assuming employer rejection.",
        exclusions=["Paused/idle pipelines receive no penalty when enabled or empty."],
        limitations=["Measures tracking hygiene only; cannot detect unrecorded external emails or portal messages."],
        data_freshness=freshness,
        calculated_at=now_iso,
    )
    return (
        PipelineHealthIndicatorReport(
            status_label=status_label,
            is_neutral_idle_or_paused=False,
            score_pct=score_pct,
            config=config,
            active_opportunities_count=active_opps,
            total_applications_count=len(apps),
            active_applications_count=len(active_apps),
            awaiting_response_count=len(awaiting_resp_apps),
            pending_followups_count=pending_fu,
            overdue_followups_count=overdue_fu,
            stale_stage_count=len(stale_stage_apps),
            uncertain_submissions_count=resp_unknown,
            contact_interactions_30d=recent_contacts,
            missing_tracking_metadata_count=missing_meta_cnt,
            recent_movement_14d=recent_movement,
            response_distinction=resp_dist,
            attention_items=attention_items,
            transparency=transparency,
            disclaimer="Measures job-search process hygiene cleanly separate from technical readiness or employer hiring probability.",
        ),
        recs,
    )


def get_readiness_overview(
    db: DatabaseManager,
    *,
    job_ids: list[int] | None = None,
    role_category: RoleCategoryChoice | None = None,
    persist_snapshots: bool = False,
    now_utc: datetime | None = None,
) -> ReadinessOverviewResponse:
    now_iso = utc_now_iso()
    scope_dict = {
        "job_ids": sorted(job_ids) if job_ids else [],
        "role_category": role_category,
    }
    scope_json = json.dumps(scope_dict, sort_keys=True)

    with db.connection() as conn:
        readiness, r_recs = compute_readiness_indicator(conn, now_iso)
        competitiveness, c_recs = compute_competitiveness_indicator(
            conn, now_iso, job_ids=job_ids, role_category=role_category
        )
        pipeline_health, p_recs = compute_pipeline_health_indicator(
            db, conn, now_iso, now_utc=now_utc
        )
        rec_state_rows = {
            str(r["recommendation_key"]): r
            for r in conn.execute("SELECT * FROM readiness_recommendation_states;").fetchall()
        }

    # Merge persisted completed/dismissed states cleanly without duplicating recommendations
    merged_recs: list[ReadinessRecommendationItem] = []
    seen_keys: set[str] = set()
    for item in r_recs + c_recs + p_recs:
        if item.recommendation_key in seen_keys:
            continue
        seen_keys.add(item.recommendation_key)
        saved = rec_state_rows.get(item.recommendation_key)
        if saved is not None:
            item.status = saved["status"]  # type: ignore[assignment]
            item.user_note = saved["note"]
            item.updated_at = saved["updated_at"]
        merged_recs.append(item)

    if persist_snapshots:
        with db.transaction() as conn:
            for report in (readiness, competitiveness, pipeline_health):
                conn.execute(
                    """
                    INSERT INTO readiness_indicator_snapshots (
                        indicator_kind, formula_version, target_scope_json,
                        status_label, score_pct, numerator, denominator,
                        data_freshness, missing_components_count, payload_json, calculated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        report.indicator_kind,
                        report.transparency.formula_version,
                        scope_json,
                        report.status_label,
                        report.score_pct,
                        report.transparency.numerator,
                        report.transparency.denominator,
                        report.transparency.data_freshness,
                        int(report.transparency.contributing_records.get("not_assessed_components", 0) or 0),
                        report.model_dump_json(),
                        now_iso,
                    ),
                )

    with db.connection() as conn:
        snap_rows = conn.execute(
            """
            SELECT id, indicator_kind, formula_version, status_label, score_pct,
                   numerator, denominator, data_freshness, missing_components_count, calculated_at
            FROM readiness_indicator_snapshots
            ORDER BY id DESC LIMIT 12;
            """
        ).fetchall()

    recent_snaps = [
        ReadinessSnapshotItem(
            id=int(s["id"]),
            indicator_kind=s["indicator_kind"],  # type: ignore[arg-type]
            formula_version=str(s["formula_version"]),
            status_label=str(s["status_label"]),
            score_pct=float(s["score_pct"]) if s["score_pct"] is not None else None,
            numerator=float(s["numerator"]) if s["numerator"] is not None else None,
            denominator=float(s["denominator"]) if s["denominator"] is not None else None,
            data_freshness=s["data_freshness"],
            missing_components_count=int(s["missing_components_count"]),
            calculated_at=str(s["calculated_at"]),
        )
        for s in snap_rows
    ]

    return ReadinessOverviewResponse(
        calculated_at=now_iso,
        non_combining_notice=(
            "Readiness, Competitiveness, and Pipeline Health are intentionally presented as THREE SEPARATE transparent indicators. "
            "They are NEVER merged into one opaque employability score and NEVER predict hiring or interview probability."
        ),
        readiness=readiness,
        competitiveness=competitiveness,
        pipeline_health=pipeline_health,
        recommendations=merged_recs,
        recent_snapshots=recent_snaps,
    )


def update_recommendation_state(
    db: DatabaseManager,
    recommendation_key: str,
    payload: RecommendationStateUpdateRequest,
    *,
    indicator_kind: str = "readiness",
    title: str | None = None,
) -> ReadinessRecommendationItem:
    cleaned_key = recommendation_key.strip()
    if not cleaned_key:
        raise NotFoundError("Recommendation key cannot be empty.")
    now_iso = utc_now_iso()
    with db.transaction() as conn:
        existing = conn.execute(
            "SELECT * FROM readiness_recommendation_states WHERE recommendation_key = ?;",
            (cleaned_key,),
        ).fetchone()
        resolved_kind = existing["indicator_kind"] if existing else indicator_kind
        resolved_title = (existing["title"] if existing else (title or cleaned_key))
        conn.execute(
            """
            INSERT INTO readiness_recommendation_states (
                recommendation_key, indicator_kind, title, status, note, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(recommendation_key) DO UPDATE SET
                status = excluded.status,
                note = excluded.note,
                updated_at = excluded.updated_at;
            """,
            (cleaned_key, resolved_kind, resolved_title, payload.status, payload.note, now_iso),
        )
    return ReadinessRecommendationItem(
        recommendation_key=cleaned_key,
        indicator_kind=resolved_kind,  # type: ignore[arg-type]
        priority="medium",
        title=resolved_title,
        rationale="User-updated recommendation state.",
        target_route="/analytics",
        status=payload.status,
        user_note=payload.note,
        updated_at=now_iso,
    )
