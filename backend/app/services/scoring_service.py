"""Deterministic, Explainable Job-Fit Scoring Engine (fit_v1.0, zero LLM)."""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime, timezone

from app.core.exceptions import NotFoundError
from app.core.helpers import decode_json_list, normalize_canonical_name, utc_now_iso
from app.db import DatabaseManager
from app.schemas.eligibility import EligibilityOverallStatus
from app.schemas.scoring import (
    FactorPolarity,
    FitAssessmentResponse,
    FitBundleResponse,
    FitFactorResponse,
    PriorityRecommendation,
)
from app.services.eligibility_service import evaluate_job_eligibility, get_eligibility_bundle

FIT_FORMULA_VERSION = "fit_v1.0"
FIT_DISCLAIMER = (
    "Job Fit Score measures deterministic alignment across skills, evidence, and preferences "
    "based on currently available data. It does not guarantee an interview or override eligibility."
)

_PROFICIENCY_WEIGHTS: dict[str, float] = {
    "L0": 0.0,
    "L1": 0.30,
    "L2": 0.55,
    "L3": 0.80,
    "L4": 0.95,
    "L5": 1.00,
}

_STOPWORDS = frozenset(
    {"and", "or", "for", "with", "the", "a", "an", "in", "of", "to", "junior", "associate", "intern"}
)


@dataclass
class _FactorDraft:
    factor_key: str
    factor_label: str
    max_weight: float
    actual_match_ratio: float | None
    earned_points: float
    polarity: FactorPolarity
    explanation: str
    supporting_evidence: list[str] = field(default_factory=list)
    is_unknown: bool = False


def _skill_verification_map(conn: sqlite3.Connection) -> dict[int, tuple[sqlite3.Row, str]]:
    rows = conn.execute(
        """
        SELECT
            s.*,
            SUM(CASE WHEN se.verification_status = 'verified' THEN 1 ELSE 0 END) AS verified_cnt,
            SUM(CASE WHEN se.verification_status = 'user_declared' THEN 1 ELSE 0 END) AS declared_cnt
        FROM skills s
        LEFT JOIN skill_evidence se ON se.skill_id = s.id
        GROUP BY s.id;
        """
    ).fetchall()
    result: dict[int, tuple[sqlite3.Row, str]] = {}
    for r in rows:
        if int(r["verified_cnt"] or 0) > 0:
            state = "verified"
        elif int(r["declared_cnt"] or 0) > 0:
            state = "user_declared"
        else:
            state = "unverified"
        result[int(r["id"])] = (r, state)
    return result


def _deadline_within_days(deadline_at: str | None, days: int = 7) -> bool:
    if not deadline_at:
        return False
    try:
        dl = date.fromisoformat(deadline_at[:10])
    except ValueError:
        return False
    today = datetime.now(timezone.utc).date()
    return 0 <= (dl - today).days <= days


def _determine_priority(
    *,
    eligibility_status: EligibilityOverallStatus,
    fit_score: float,
    data_confidence_pct: float,
    deadline_at: str | None,
) -> tuple[PriorityRecommendation, str]:
    urgent = _deadline_within_days(deadline_at, 7)

    if eligibility_status == "ineligible":
        return (
            "low_priority",
            f"Candidate is INELIGIBLE under mandatory criteria (fit alignment {fit_score}/100 kept separate).",
        )
    if eligibility_status == "unknown" or data_confidence_pct < 40.0:
        return (
            "review_required",
            f"Low data confidence ({data_confidence_pct}%) or unknown eligibility; review requirements before prioritizing.",
        )
    if eligibility_status == "needs_review":
        if fit_score >= 45.0:
            return (
                "review_required",
                f"Strong/moderate alignment ({fit_score}/100) with pending eligibility questions — resolve review items first.",
            )
        return (
            "low_priority",
            f"Low fit score ({fit_score}/100) combined with unconfirmed eligibility items.",
        )

    # eligibility_status == "eligible"
    if fit_score >= 75.0:
        return (
            "high_priority",
            f"Eligible candidate with high fit score ({fit_score}/100, coverage {data_confidence_pct}%).",
        )
    if urgent and fit_score >= 60.0:
        return (
            "high_priority",
            f"Eligible role with approaching deadline and solid alignment ({fit_score}/100).",
        )
    if fit_score >= 50.0:
        return (
            "medium_priority",
            f"Eligible candidate with moderate alignment ({fit_score}/100, coverage {data_confidence_pct}%).",
        )
    return (
        "low_priority",
        f"Eligible candidate, but low skill/role alignment ({fit_score}/100).",
    )


def _load_fit_by_id(conn: sqlite3.Connection, fit_id: int) -> FitAssessmentResponse:
    row = conn.execute("SELECT * FROM job_fit_assessments WHERE id = ?;", (fit_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"Job fit assessment {fit_id} was not found.")
    factor_rows = conn.execute(
        "SELECT * FROM job_fit_factors WHERE fit_assessment_id = ? ORDER BY id ASC;",
        (fit_id,),
    ).fetchall()
    return FitAssessmentResponse(
        id=row["id"],
        job_id=row["job_id"],
        eligibility_assessment_id=row["eligibility_assessment_id"],
        formula_version=row["formula_version"],
        fit_score=row["fit_score"],
        raw_earned_points=row["raw_earned_points"],
        evaluated_max_points=row["evaluated_max_points"],
        data_confidence_pct=row["data_confidence_pct"],
        eligibility_status_snapshot=row["eligibility_status_snapshot"],
        priority_recommendation=row["priority_recommendation"],
        priority_reason=row["priority_reason"],
        disclaimer_note=row["disclaimer_note"],
        evaluated_at=row["evaluated_at"],
        factors=[
            FitFactorResponse(
                id=fr["id"],
                fit_assessment_id=fr["fit_assessment_id"],
                factor_key=fr["factor_key"],
                factor_label=fr["factor_label"],
                max_weight=fr["max_weight"],
                actual_match_ratio=fr["actual_match_ratio"],
                earned_points=fr["earned_points"],
                normalized_contribution=fr["normalized_contribution"],
                missed_points=fr["missed_points"],
                polarity=fr["polarity"],
                explanation=fr["explanation"],
                supporting_evidence=decode_json_list(fr["supporting_evidence_json"]),
                is_unknown=bool(fr["is_unknown"]),
            )
            for fr in factor_rows
        ],
    )


def evaluate_job_fit(db: DatabaseManager, job_id: int) -> FitAssessmentResponse:
    """Compute explainable deterministic fit_v1.0 score and append immutable snapshot."""
    # Ensure a fresh/existing eligibility assessment snapshot exists cleanly first
    elig_bundle = get_eligibility_bundle(db, job_id)
    if elig_bundle.latest is None or elig_bundle.latest.is_stale:
        elig_latest = evaluate_job_eligibility(db, job_id)
    else:
        elig_latest = elig_bundle.latest

    now = utc_now_iso()
    with db.transaction() as conn:
        job_row = conn.execute("SELECT * FROM jobs WHERE id = ?;", (job_id,)).fetchone()
        if job_row is None:
            raise NotFoundError(f"Job {job_id} was not found.")
        req_rows = conn.execute(
            "SELECT * FROM job_requirements WHERE job_id = ? ORDER BY id ASC;",
            (job_id,),
        ).fetchall()
        prof = conn.execute("SELECT * FROM candidate_profile WHERE id = 1;").fetchone()
        edus = conn.execute("SELECT status FROM education_records;").fetchall()
        skill_map = _skill_verification_map(conn)
        skill_by_canon = {
            str(s_row["canonical_name"]).lower(): (s_row, state)
            for s_row, state in skill_map.values()
        }

        tech_reqs = [r for r in req_rows if r["category_group"] == "technical"]
        mandatory_tech = [r for r in tech_reqs if r["classification"] == "mandatory"]
        preferred_tech = [
            r for r in tech_reqs if r["classification"] in {"preferred", "optional"}
        ]

        def _find_skill(req_row: sqlite3.Row) -> tuple[sqlite3.Row, str] | None:
            if req_row["matched_skill_id"] is not None:
                found = skill_map.get(int(req_row["matched_skill_id"]))
                if found is not None:
                    return found
            return skill_by_canon.get(str(req_row["normalized_key"]).lower())

        # Collect matched skills cleanly (weighted 2 for mandatory, 1 for preferred)
        matched_pairs: list[tuple[str, sqlite3.Row, str, float]] = []
        factors: list[_FactorDraft] = []

        # Factor 1: Mandatory technical skills (35.0)
        if not mandatory_tech:
            factors.append(
                _FactorDraft(
                    factor_key="mandatory_skills",
                    factor_label="Mandatory Technical Skills",
                    max_weight=35.0,
                    actual_match_ratio=None,
                    earned_points=0.0,
                    polarity="unknown",
                    explanation="No mandatory technical skill requirements defined yet; excluded from normalized denominator.",
                    is_unknown=True,
                )
            )
        else:
            m_matched: list[str] = []
            m_missing: list[str] = []
            m_ev: list[str] = []
            for req in mandatory_tech:
                found = _find_skill(req)
                if found is not None and str(found[0]["proficiency_level"]) != "L0":
                    s_row, state = found
                    m_matched.append(str(req["display_label"]))
                    m_ev.append(f"{s_row['display_name']} ({s_row['proficiency_level']}, {state})")
                    matched_pairs.append((str(req["display_label"]), s_row, state, 2.0))
                else:
                    m_missing.append(str(req["display_label"]))
            ratio = len(m_matched) / len(mandatory_tech)
            earned = round(35.0 * ratio, 2)
            polarity: FactorPolarity = "positive" if ratio >= 0.5 else "negative"
            expl = f"Matched {len(m_matched)}/{len(mandatory_tech)} mandatory technical skills"
            if m_missing:
                expl += f" (missing: {', '.join(m_missing)})"
            factors.append(
                _FactorDraft(
                    factor_key="mandatory_skills",
                    factor_label="Mandatory Technical Skills",
                    max_weight=35.0,
                    actual_match_ratio=round(ratio, 4),
                    earned_points=earned,
                    polarity=polarity,
                    explanation=expl,
                    supporting_evidence=m_ev,
                )
            )

        # Factor 2: Preferred technical skills (15.0)
        if not preferred_tech:
            factors.append(
                _FactorDraft(
                    factor_key="preferred_skills",
                    factor_label="Preferred Technical Skills",
                    max_weight=15.0,
                    actual_match_ratio=None,
                    earned_points=0.0,
                    polarity="unknown",
                    explanation="No preferred technical skills listed; excluded from denominator.",
                    is_unknown=True,
                )
            )
        else:
            p_matched: list[str] = []
            p_missing: list[str] = []
            p_ev: list[str] = []
            for req in preferred_tech:
                found = _find_skill(req)
                if found is not None and str(found[0]["proficiency_level"]) != "L0":
                    s_row, state = found
                    p_matched.append(str(req["display_label"]))
                    p_ev.append(f"{s_row['display_name']} ({s_row['proficiency_level']}, {state})")
                    matched_pairs.append((str(req["display_label"]), s_row, state, 1.0))
                else:
                    p_missing.append(str(req["display_label"]))
            ratio = len(p_matched) / len(preferred_tech)
            earned = round(15.0 * ratio, 2)
            polarity = "positive" if ratio >= 0.5 else "negative"
            expl = f"Matched {len(p_matched)}/{len(preferred_tech)} preferred skills"
            if p_missing:
                expl += f" (missing: {', '.join(p_missing)})"
            factors.append(
                _FactorDraft(
                    factor_key="preferred_skills",
                    factor_label="Preferred Technical Skills",
                    max_weight=15.0,
                    actual_match_ratio=round(ratio, 4),
                    earned_points=earned,
                    polarity=polarity,
                    explanation=expl,
                    supporting_evidence=p_ev,
                )
            )

        # Factor 3: Proficiency Alignment on Matched Skills (15.0) - no double penalty if 0 matches
        if not matched_pairs:
            factors.append(
                _FactorDraft(
                    factor_key="proficiency_alignment",
                    factor_label="Skill Proficiency Alignment (L0–L5)",
                    max_weight=15.0,
                    actual_match_ratio=None,
                    earned_points=0.0,
                    polarity="unknown",
                    explanation="No matched technical skills available to score proficiency depth (avoids double penalty).",
                    is_unknown=True,
                )
            )
            factors.append(
                _FactorDraft(
                    factor_key="evidence_strength",
                    factor_label="Verified Evidence Strength",
                    max_weight=15.0,
                    actual_match_ratio=None,
                    earned_points=0.0,
                    polarity="unknown",
                    explanation="No matched technical skills available to inspect proof quality (Phase 5 GitHub analysis pending).",
                    is_unknown=True,
                )
            )
        else:
            total_w = sum(w for _, _, _, w in matched_pairs)
            prof_num = sum(
                _PROFICIENCY_WEIGHTS.get(str(s_row["proficiency_level"]), 0.0) * w
                for _, s_row, _, w in matched_pairs
            )
            prof_ratio = prof_num / total_w
            prof_earned = round(15.0 * prof_ratio, 2)
            factors.append(
                _FactorDraft(
                    factor_key="proficiency_alignment",
                    factor_label="Skill Proficiency Alignment (L0–L5)",
                    max_weight=15.0,
                    actual_match_ratio=round(prof_ratio, 4),
                    earned_points=prof_earned,
                    polarity="positive" if prof_ratio >= 0.65 else "negative",
                    explanation=f"Weighted L0–L5 proficiency across {len(matched_pairs)} matched skills is {round(prof_ratio * 100)}%; stronger proficiency boosts interview readiness.",
                    supporting_evidence=[
                        f"{lbl}: {sr['proficiency_level']}" for lbl, sr, _, _ in matched_pairs
                    ],
                )
            )

            ev_scores = {"verified": 1.0, "user_declared": 0.45, "unverified": 0.0}
            ev_num = sum(ev_scores.get(st, 0.0) * w for _, _, st, w in matched_pairs)
            ev_ratio = ev_num / total_w
            ev_earned = round(15.0 * ev_ratio, 2)
            verified_names = [lbl for lbl, _, st, _ in matched_pairs if st == "verified"]
            weak_names = [lbl for lbl, _, st, _ in matched_pairs if st != "verified"]
            ev_expl = (
                f"{len(verified_names)}/{len(matched_pairs)} matched skills backed by verified evidence; "
                "GitHub AST project verification belongs to Phase 5."
            )
            if weak_names:
                ev_expl += f" Unverified/declared only: {', '.join(weak_names)}."
            factors.append(
                _FactorDraft(
                    factor_key="evidence_strength",
                    factor_label="Verified Evidence Strength",
                    max_weight=15.0,
                    actual_match_ratio=round(ev_ratio, 4),
                    earned_points=ev_earned,
                    polarity="positive" if ev_ratio >= 0.6 else "negative",
                    explanation=ev_expl,
                    supporting_evidence=[
                        f"{lbl}: {st}" for lbl, _, st, _ in matched_pairs
                    ],
                )
            )

        # Factor 5: Target Role Alignment (10.0)
        target_roles = (
            decode_json_list(prof["target_roles_json"]) + decode_json_list(prof["career_interests_json"])
            if prof and prof["is_initialized"]
            else []
        )
        if not target_roles:
            factors.append(
                _FactorDraft(
                    factor_key="target_role_alignment",
                    factor_label="Target Role Alignment",
                    max_weight=10.0,
                    actual_match_ratio=None,
                    earned_points=0.0,
                    polarity="unknown",
                    explanation="Target roles not configured in Candidate Profile; excluded from score denominator.",
                    is_unknown=True,
                )
            )
        else:
            job_title_norm = normalize_canonical_name(str(job_row["title"]))
            job_tokens = {
                t for t in re.split(r"[^a-z0-9]+", job_title_norm) if t and t not in _STOPWORDS
            }
            best_ratio = 0.0
            best_role = target_roles[0]
            for tr in target_roles:
                tr_norm = normalize_canonical_name(tr)
                if tr_norm and (tr_norm in job_title_norm or job_title_norm in tr_norm):
                    best_ratio = 1.0
                    best_role = tr
                    break
                tr_tokens = {
                    t for t in re.split(r"[^a-z0-9]+", tr_norm) if t and t not in _STOPWORDS
                }
                if job_tokens and tr_tokens:
                    overlap = len(job_tokens & tr_tokens) / max(len(tr_tokens), 1)
                    if overlap > best_ratio:
                        best_ratio = overlap
                        best_role = tr
            best_ratio = min(1.0, round(best_ratio, 4))
            earned = round(10.0 * best_ratio, 2)
            factors.append(
                _FactorDraft(
                    factor_key="target_role_alignment",
                    factor_label="Target Role Alignment",
                    max_weight=10.0,
                    actual_match_ratio=best_ratio,
                    earned_points=earned,
                    polarity="positive" if best_ratio >= 0.5 else "negative",
                    explanation=f"Title '{job_row['title']}' vs target role '{best_role}' ({round(best_ratio * 100)}% overlap).",
                    supporting_evidence=[f"Target role: {best_role}"],
                )
            )

        # Factor 6: Location & Work Mode Alignment (5.0)
        work_mode = str(job_row["work_mode"])
        job_loc = str(job_row["location"]) if job_row["location"] else None
        cand_city = str(prof["current_city"]) if prof and prof["current_city"] else None
        pref_locs = decode_json_list(prof["preferred_locations_json"]) if prof else []
        reloc = str(prof["relocation_preference"]) if prof else "unspecified"
        if work_mode == "remote":
            factors.append(
                _FactorDraft(
                    factor_key="location_work_mode_alignment",
                    factor_label="Location & Work-Mode Fit",
                    max_weight=5.0,
                    actual_match_ratio=1.0,
                    earned_points=5.0,
                    polarity="positive",
                    explanation="Remote role matches broad location flexibility.",
                    supporting_evidence=["Work mode: remote"],
                )
            )
        elif not job_loc or (not cand_city and not pref_locs and reloc == "unspecified"):
            factors.append(
                _FactorDraft(
                    factor_key="location_work_mode_alignment",
                    factor_label="Location & Work-Mode Fit",
                    max_weight=5.0,
                    actual_match_ratio=None,
                    earned_points=0.0,
                    polarity="unknown",
                    explanation="Job location or candidate location preferences missing.",
                    is_unknown=True,
                )
            )
        else:
            cand_loc_tokens = [
                normalize_canonical_name(x) for x in ([cand_city] if cand_city else []) + pref_locs if x
            ]
            job_loc_norm = normalize_canonical_name(job_loc)
            if any(loc in job_loc_norm or job_loc_norm in loc for loc in cand_loc_tokens):
                ratio_loc = 1.0
                loc_expl = f"Job location '{job_loc}' matches candidate preferred cities."
            elif reloc == "open":
                ratio_loc = 0.85
                loc_expl = f"Job in '{job_loc}' covered by open relocation preference."
            elif reloc == "flexible":
                ratio_loc = 0.65
                loc_expl = f"Job in '{job_loc}' aligns with flexible relocation preference."
            elif reloc == "no":
                ratio_loc = 0.0
                loc_expl = f"Job in '{job_loc}' conflicts with relocation='no' outside current city."
            else:
                ratio_loc = 0.4
                loc_expl = f"Job in '{job_loc}' requires confirming relocation preference."
            factors.append(
                _FactorDraft(
                    factor_key="location_work_mode_alignment",
                    factor_label="Location & Work-Mode Fit",
                    max_weight=5.0,
                    actual_match_ratio=ratio_loc,
                    earned_points=round(5.0 * ratio_loc, 2),
                    polarity="positive" if ratio_loc >= 0.6 else "negative",
                    explanation=loc_expl,
                    supporting_evidence=[f"Job location: {job_loc} ({work_mode})"],
                )
            )

        # Factor 7: Experience Level Compatibility (5.0)
        exp_reqs = [r for r in req_rows if r["category_group"] == "experience"]
        is_fresher_job = (
            job_row["employment_type"] in {"internship", "intern_to_fte"}
            or (job_row["yoe_min"] is not None and float(job_row["yoe_min"]) == 0.0)
            or any(r["subcategory"] == "fresher_eligibility" for r in exp_reqs)
        )
        has_experienced_gate = (
            job_row["yoe_min"] is not None and float(job_row["yoe_min"]) >= 2.0
        ) or any(
            r["subcategory"] == "min_yoe"
            and r["value_numeric"] is not None
            and float(r["value_numeric"]) >= 2.0
            for r in exp_reqs
        )
        has_student_ctx = any(e["status"] == "current" for e in edus) or bool(
            prof and prof["graduation_year"] is not None
        )
        if not is_fresher_job and not has_experienced_gate:
            factors.append(
                _FactorDraft(
                    factor_key="experience_compatibility",
                    factor_label="Experience Compatibility",
                    max_weight=5.0,
                    actual_match_ratio=None,
                    earned_points=0.0,
                    polarity="unknown",
                    explanation="Job does not state explicit years-of-experience bounds.",
                    is_unknown=True,
                )
            )
        elif is_fresher_job:
            factors.append(
                _FactorDraft(
                    factor_key="experience_compatibility",
                    factor_label="Experience Compatibility",
                    max_weight=5.0,
                    actual_match_ratio=1.0,
                    earned_points=5.0,
                    polarity="positive",
                    explanation="Fresher / internship / 0-YOE friendly opportunity matches current stage.",
                    supporting_evidence=["Fresher / 0+ YOE compatible"],
                )
            )
        else:
            factors.append(
                _FactorDraft(
                    factor_key="experience_compatibility",
                    factor_label="Experience Compatibility",
                    max_weight=5.0,
                    actual_match_ratio=0.0 if has_student_ctx else None,
                    earned_points=0.0,
                    polarity="negative" if has_student_ctx else "unknown",
                    explanation=(
                        "Requires 2+ years experience, which poses a seniority gap for a current/graduating candidate."
                        if has_student_ctx
                        else "Experience threshold (2+ yrs) requires manual verification."
                    ),
                    is_unknown=not has_student_ctx,
                )
            )

        evaluated_max = round(
            sum(f.max_weight for f in factors if not f.is_unknown), 2
        )
        raw_earned = round(
            sum(f.earned_points for f in factors if not f.is_unknown), 2
        )
        data_confidence = round((evaluated_max / 100.0) * 100.0, 1)
        fit_score = (
            round(max(0.0, min(100.0, (raw_earned / evaluated_max) * 100.0)), 1)
            if evaluated_max > 0
            else 0.0
        )

        priority, priority_reason = _determine_priority(
            eligibility_status=elig_latest.overall_status,
            fit_score=fit_score,
            data_confidence_pct=data_confidence,
            deadline_at=job_row["deadline_at"],
        )

        cursor = conn.execute(
            """
            INSERT INTO job_fit_assessments (
                job_id, eligibility_assessment_id, formula_version,
                fit_score, raw_earned_points, evaluated_max_points,
                data_confidence_pct, eligibility_status_snapshot,
                priority_recommendation, priority_reason, disclaimer_note, evaluated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                job_id,
                elig_latest.id,
                FIT_FORMULA_VERSION,
                fit_score,
                raw_earned,
                evaluated_max,
                data_confidence,
                elig_latest.overall_status,
                priority,
                priority_reason,
                FIT_DISCLAIMER,
                now,
            ),
        )
        fit_id = int(cursor.lastrowid)

        for f in factors:
            norm_contrib = (
                round((f.earned_points / evaluated_max) * 100.0, 2)
                if not f.is_unknown and evaluated_max > 0
                else 0.0
            )
            missed = round(f.max_weight - f.earned_points, 2) if not f.is_unknown else 0.0
            conn.execute(
                """
                INSERT INTO job_fit_factors (
                    fit_assessment_id, factor_key, factor_label, max_weight,
                    actual_match_ratio, earned_points, normalized_contribution,
                    missed_points, polarity, explanation, supporting_evidence_json, is_unknown
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    fit_id,
                    f.factor_key,
                    f.factor_label,
                    f.max_weight,
                    f.actual_match_ratio,
                    f.earned_points,
                    norm_contrib,
                    missed,
                    f.polarity,
                    f.explanation,
                    json.dumps(f.supporting_evidence),
                    int(f.is_unknown),
                ),
            )

        return _load_fit_by_id(conn, fit_id)


def get_fit_bundle(db: DatabaseManager, job_id: int) -> FitBundleResponse:
    """Return latest explainable Job Fit score and historical snapshots."""
    with db.connection() as conn:
        job_row = conn.execute("SELECT id FROM jobs WHERE id = ?;", (job_id,)).fetchone()
        if job_row is None:
            raise NotFoundError(f"Job {job_id} was not found.")
        rows = conn.execute(
            "SELECT id FROM job_fit_assessments WHERE job_id = ? ORDER BY id DESC;",
            (job_id,),
        ).fetchall()
        history = [_load_fit_by_id(conn, int(r["id"])) for r in rows]
    return FitBundleResponse(
        job_id=job_id,
        latest=history[0] if history else None,
        history=history,
    )
