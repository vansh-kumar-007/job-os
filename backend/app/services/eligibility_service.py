"""Rule-based Deterministic Eligibility Checker (zero LLM, never rejects missing info)."""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass

from app.core.exceptions import NotFoundError
from app.core.helpers import decode_json_list, normalize_canonical_name, utc_now_iso
from app.db import DatabaseManager
from app.schemas.eligibility import (
    EligibilityAssessmentResponse,
    EligibilityBundleResponse,
    EligibilityCategory,
    EligibilityItemResponse,
    EligibilityItemStatus,
    EligibilityOverallStatus,
)

ELIGIBILITY_RULE_VERSION = "elig_v1.0"

_DEGREE_SYNONYMS: tuple[frozenset[str], ...] = (
    frozenset({"b.tech", "btech", "b tech", "bachelor of technology"}),
    frozenset({"b.e.", "be", "b e", "bachelor of engineering"}),
    frozenset({"m.tech", "mtech", "m tech", "master of technology"}),
    frozenset({"b.sc", "bsc", "b sc", "bachelor of science"}),
    frozenset({"mca", "master of computer applications"}),
    frozenset({"bca", "bachelor of computer applications"}),
)
_BACHELORS_DEGREES = frozenset(
    {
        "bachelor's",
        "bachelors",
        "bachelor",
        "b.tech",
        "btech",
        "b.e.",
        "be",
        "b.sc",
        "bsc",
        "bca",
    }
)
_CS_IT_BRANCHES = frozenset(
    {
        "cs",
        "it",
        "cse",
        "cs/it",
        "computer science",
        "computer science and engineering",
        "information technology",
        "software engineering",
    }
)


@dataclass
class _CandidateContext:
    is_initialized: bool
    profile_updated_at: str | None
    degrees: set[str]
    raw_degrees: list[str]
    branches: set[str]
    raw_branches: list[str]
    grad_years: set[int]
    institutions: list[str]
    has_current_study: bool
    cgpa_pairs: list[tuple[float, float]]
    active_backlogs: int | None
    current_city: str | None
    preferred_locations: list[str]
    relocation_preference: str
    work_authorization: str | None
    skills_by_id: dict[int, sqlite3.Row]
    skills_by_canon: dict[str, sqlite3.Row]


@dataclass
class _EvaluatedItem:
    requirement_id: int | None
    category: EligibilityCategory
    criterion_label: str
    classification: str
    item_status: EligibilityItemStatus
    expected_value: str | None
    candidate_value: str | None
    reason: str
    action_required: str | None = None


def _normalize_degree_tokens(raw: str) -> set[str]:
    tokens: set[str] = set()
    for part in re.split(r"[,/|]+", raw):
        norm = normalize_canonical_name(part)
        if not norm:
            continue
        tokens.add(norm)
        for group in _DEGREE_SYNONYMS:
            if norm in group:
                tokens.update(group)
    return tokens


def _normalize_branch_token(raw: str) -> str:
    return normalize_canonical_name(raw)


def _load_candidate_context(conn: sqlite3.Connection) -> _CandidateContext:
    prof = conn.execute("SELECT * FROM candidate_profile WHERE id = 1;").fetchone()
    edus = conn.execute("SELECT * FROM education_records ORDER BY id ASC;").fetchall()
    skill_rows = conn.execute("SELECT * FROM skills;").fetchall()

    degrees: set[str] = set()
    raw_degrees: list[str] = []
    branches: set[str] = set()
    raw_branches: list[str] = []
    grad_years: set[int] = set()
    institutions: list[str] = []
    cgpa_pairs: list[tuple[float, float]] = []
    has_current_study = False

    if prof and prof["is_initialized"]:
        if prof["degree"]:
            raw_degrees.append(str(prof["degree"]))
            degrees.update(_normalize_degree_tokens(str(prof["degree"])))
        if prof["branch"]:
            raw_branches.append(str(prof["branch"]))
            branches.add(_normalize_branch_token(str(prof["branch"])))
        if prof["graduation_year"] is not None:
            grad_years.add(int(prof["graduation_year"]))
        if prof["university"]:
            institutions.append(str(prof["university"]).strip())
        if prof["cgpa"] is not None and prof["cgpa_scale"] is not None:
            cgpa_pairs.append((float(prof["cgpa"]), float(prof["cgpa_scale"])))

    for edu in edus:
        if edu["status"] == "dropped":
            continue
        if edu["status"] == "current":
            has_current_study = True
        if edu["degree"]:
            d_str = str(edu["degree"]).strip()
            if d_str not in raw_degrees:
                raw_degrees.append(d_str)
            degrees.update(_normalize_degree_tokens(d_str))
        if edu["branch"]:
            b_str = str(edu["branch"]).strip()
            if b_str not in raw_branches:
                raw_branches.append(b_str)
            branches.add(_normalize_branch_token(b_str))
        if edu["end_year"] is not None:
            grad_years.add(int(edu["end_year"]))
        if edu["institution"]:
            institutions.append(str(edu["institution"]).strip())
        if (
            edu["score_type"] == "cgpa"
            and edu["score_value"] is not None
            and edu["score_scale"] is not None
        ):
            cgpa_pairs.append((float(edu["score_value"]), float(edu["score_scale"])))

    return _CandidateContext(
        is_initialized=bool(prof and prof["is_initialized"]),
        profile_updated_at=str(prof["updated_at"]) if prof else None,
        degrees=degrees,
        raw_degrees=raw_degrees,
        branches=branches,
        raw_branches=raw_branches,
        grad_years=grad_years,
        institutions=institutions,
        has_current_study=has_current_study,
        cgpa_pairs=cgpa_pairs,
        active_backlogs=int(prof["active_backlogs"])
        if prof and prof["active_backlogs"] is not None
        else None,
        current_city=str(prof["current_city"]) if prof and prof["current_city"] else None,
        preferred_locations=decode_json_list(prof["preferred_locations_json"]) if prof else [],
        relocation_preference=str(prof["relocation_preference"])
        if prof and prof["relocation_preference"]
        else "unspecified",
        work_authorization=str(prof["work_authorization"])
        if prof and prof["work_authorization"]
        else None,
        skills_by_id={int(s["id"]): s for s in skill_rows},
        skills_by_canon={str(s["canonical_name"]).lower(): s for s in skill_rows},
    )


def _map_requirement_category(category_group: str, subcategory: str) -> EligibilityCategory:
    if subcategory in {"graduation_year"}:
        return "graduation"
    if subcategory in {"min_cgpa", "cgpa_scale", "backlog_policy", "other_academic"}:
        return "academic"
    if category_group == "educational":
        return "education"
    if category_group == "experience":
        return "experience"
    if category_group == "technical":
        return "technical"
    return "other"


def _evaluate_single_requirement(
    req: sqlite3.Row,
    job_row: sqlite3.Row,
    ctx: _CandidateContext,
    missing_fields: set[str],
) -> _EvaluatedItem:
    cat = _map_requirement_category(str(req["category_group"]), str(req["subcategory"]))
    sub = str(req["subcategory"])
    cls = str(req["classification"])
    label = str(req["display_label"])
    expected = str(req["value_text"]) if req["value_text"] is not None else label

    # Rule: Preferred & Optional requirements never disqualify
    if cls in {"preferred", "optional"}:
        return _EvaluatedItem(
            requirement_id=req["id"],
            category=cat,
            criterion_label=label,
            classification=cls,
            item_status="not_applicable",
            expected_value=expected,
            candidate_value=None,
            reason=f"{cls.title()} preference — cannot cause ineligibility.",
        )

    # Rule: Ambiguous / unconfirmed 'needs_review' items stay unknown -> never silent pass/fail
    if cls == "needs_review":
        return _EvaluatedItem(
            requirement_id=req["id"],
            category=cat,
            criterion_label=label,
            classification=cls,
            item_status="unknown",
            expected_value=expected,
            candidate_value=(
                ", ".join(ctx.raw_branches) if sub == "branch" and ctx.raw_branches else None
            ),
            reason="Requirement classification is 'needs_review' — confirm mandatory vs preferred or clarify scope.",
            action_required=f"Review requirement '{label}' in Structured Requirements.",
        )

    # Mandatory Education: Degree
    if sub == "degree":
        if not ctx.degrees:
            missing_fields.add("degree")
            return _EvaluatedItem(
                requirement_id=req["id"],
                category="education",
                criterion_label=label,
                classification=cls,
                item_status="unknown",
                expected_value=expected,
                candidate_value=None,
                reason="Candidate degree is missing from Career Profile / Education.",
                action_required="Add your degree in My Profile.",
            )
        cand_disp = ", ".join(ctx.raw_degrees)
        req_lower = expected.lower()
        if "any graduate" in req_lower:
            return _EvaluatedItem(
                requirement_id=req["id"],
                category="education",
                criterion_label=label,
                classification=cls,
                item_status="pass",
                expected_value=expected,
                candidate_value=cand_disp,
                reason="Candidate holds a graduate degree satisfying 'Any Graduate'.",
            )
        req_tokens = _normalize_degree_tokens(expected)
        if "bachelor's" in req_lower or "bachelors" in req_lower:
            if ctx.degrees & _BACHELORS_DEGREES:
                return _EvaluatedItem(
                    requirement_id=req["id"],
                    category="education",
                    criterion_label=label,
                    classification=cls,
                    item_status="pass",
                    expected_value=expected,
                    candidate_value=cand_disp,
                    reason=f"Candidate degree ({cand_disp}) matches Bachelor's requirement.",
                )
        if ctx.degrees & req_tokens:
            return _EvaluatedItem(
                requirement_id=req["id"],
                category="education",
                criterion_label=label,
                classification=cls,
                item_status="pass",
                expected_value=expected,
                candidate_value=cand_disp,
                reason=f"Candidate degree ({cand_disp}) matches required degree ({expected}).",
            )
        return _EvaluatedItem(
            requirement_id=req["id"],
            category="education",
            criterion_label=label,
            classification=cls,
            item_status="fail",
            expected_value=expected,
            candidate_value=cand_disp,
            reason=f"Mandatory degree requirement is {expected}; candidate profile shows {cand_disp}.",
        )

    # Mandatory Education: Branch
    if sub == "branch":
        req_lower = expected.lower()
        if "all branches" in req_lower or "any branch" in req_lower:
            return _EvaluatedItem(
                requirement_id=req["id"],
                category="education",
                criterion_label=label,
                classification=cls,
                item_status="pass",
                expected_value=expected,
                candidate_value=", ".join(ctx.raw_branches) if ctx.raw_branches else "Not set",
                reason="Requirement accepts all academic branches.",
            )
        if not ctx.branches:
            missing_fields.add("branch")
            return _EvaluatedItem(
                requirement_id=req["id"],
                category="education",
                criterion_label=label,
                classification=cls,
                item_status="unknown",
                expected_value=expected,
                candidate_value=None,
                reason="Candidate academic branch is not specified in Profile / Education.",
                action_required="Add your branch/discipline in My Profile.",
            )
        cand_disp = ", ".join(ctx.raw_branches)
        if any(tok in req_lower for tok in ("cs/it", "computer science", "information technology")):
            if ctx.branches & _CS_IT_BRANCHES:
                return _EvaluatedItem(
                    requirement_id=req["id"],
                    category="education",
                    criterion_label=label,
                    classification=cls,
                    item_status="pass",
                    expected_value=expected,
                    candidate_value=cand_disp,
                    reason=f"Candidate branch ({cand_disp}) matches CS/IT requirement.",
                )
            return _EvaluatedItem(
                requirement_id=req["id"],
                category="education",
                criterion_label=label,
                classification=cls,
                item_status="fail",
                expected_value=expected,
                candidate_value=cand_disp,
                reason=f"Mandatory branch restriction requires {expected}; candidate branch is {cand_disp}.",
            )
        req_norm = normalize_canonical_name(expected)
        if any(req_norm in b or b in req_norm for b in ctx.branches):
            return _EvaluatedItem(
                requirement_id=req["id"],
                category="education",
                criterion_label=label,
                classification=cls,
                item_status="pass",
                expected_value=expected,
                candidate_value=cand_disp,
                reason=f"Candidate branch ({cand_disp}) matches {expected}.",
            )
        return _EvaluatedItem(
            requirement_id=req["id"],
            category="education",
            criterion_label=label,
            classification=cls,
            item_status="unknown",
            expected_value=expected,
            candidate_value=cand_disp,
            reason=f"Branch rule '{expected}' vs candidate '{cand_disp}' cannot be matched unambiguously.",
            action_required="Review branch restriction against this company's policy.",
        )

    # Mandatory Education: University
    if sub == "university":
        if not ctx.institutions:
            missing_fields.add("university")
            return _EvaluatedItem(
                requirement_id=req["id"],
                category="education",
                criterion_label=label,
                classification=cls,
                item_status="unknown",
                expected_value=expected,
                candidate_value=None,
                reason="Candidate institution/university is missing.",
                action_required="Add your university name in My Profile.",
            )
        req_norm = normalize_canonical_name(expected)
        cand_disp = ", ".join(ctx.institutions)
        if any(req_norm in normalize_canonical_name(inst) for inst in ctx.institutions):
            return _EvaluatedItem(
                requirement_id=req["id"],
                category="education",
                criterion_label=label,
                classification=cls,
                item_status="pass",
                expected_value=expected,
                candidate_value=cand_disp,
                reason=f"Candidate institution ({cand_disp}) satisfies {expected}.",
            )
        return _EvaluatedItem(
            requirement_id=req["id"],
            category="education",
            criterion_label=label,
            classification=cls,
            item_status="fail",
            expected_value=expected,
            candidate_value=cand_disp,
            reason=f"Explicit institution restriction ({expected}) does not match {cand_disp}.",
        )

    # Mandatory Graduation Year / Batch
    if sub == "graduation_year":
        req_years = {int(y) for y in re.findall(r"\b(20\d{2})\b", expected)}
        if not req_years and req["value_numeric"] is not None:
            req_years = {int(req["value_numeric"])}
        if not ctx.grad_years:
            missing_fields.add("graduation_year")
            return _EvaluatedItem(
                requirement_id=req["id"],
                category="graduation",
                criterion_label=label,
                classification=cls,
                item_status="unknown",
                expected_value=expected,
                candidate_value=None,
                reason="Candidate graduation year is not specified in Profile / Education.",
                action_required="Set your graduation year in My Profile.",
            )
        cand_disp = ", ".join(str(y) for y in sorted(ctx.grad_years))
        if not req_years:
            return _EvaluatedItem(
                requirement_id=req["id"],
                category="graduation",
                criterion_label=label,
                classification=cls,
                item_status="unknown",
                expected_value=expected,
                candidate_value=cand_disp,
                reason="Job graduation batch threshold is ambiguous.",
                action_required="Verify target graduation year on this requirement.",
            )
        if ctx.grad_years & req_years:
            return _EvaluatedItem(
                requirement_id=req["id"],
                category="graduation",
                criterion_label=label,
                classification=cls,
                item_status="pass",
                expected_value=expected,
                candidate_value=cand_disp,
                reason=f"Candidate graduation year ({cand_disp}) matches eligible batch ({expected}).",
            )
        return _EvaluatedItem(
            requirement_id=req["id"],
            category="graduation",
            criterion_label=label,
            classification=cls,
            item_status="fail",
            expected_value=expected,
            candidate_value=cand_disp,
            reason=f"Job restricts batch to {expected}; candidate graduation year is {cand_disp}.",
        )

    # Mandatory Academic: Minimum CGPA (never auto-convert mismatched/missing scales!)
    if sub == "min_cgpa":
        req_val = req["value_numeric"]
        req_scale_raw = req["value_unit_or_scale"]
        try:
            req_scale = float(req_scale_raw) if req_scale_raw is not None else None
        except ValueError:
            req_scale = None

        if req_val is None or req_scale is None:
            return _EvaluatedItem(
                requirement_id=req["id"],
                category="academic",
                criterion_label=label,
                classification=cls,
                item_status="unknown",
                expected_value=f"{req_val or '?'} / {req_scale_raw or 'unspecified'}",
                candidate_value=(
                    f"{ctx.cgpa_pairs[0][0]}/{ctx.cgpa_pairs[0][1]}" if ctx.cgpa_pairs else None
                ),
                reason="Job CGPA scale is missing or ambiguous; never convert CGPA scales automatically.",
                action_required="Confirm CGPA scale on the job requirement before treating as pass/fail.",
            )
        if not ctx.cgpa_pairs:
            missing_fields.add("cgpa")
            return _EvaluatedItem(
                requirement_id=req["id"],
                category="academic",
                criterion_label=label,
                classification=cls,
                item_status="unknown",
                expected_value=f"{req_val}/{req_scale}",
                candidate_value=None,
                reason="Candidate CGPA or CGPA scale is missing from Profile / Education.",
                action_required="Add your verified CGPA and scale in My Profile.",
            )

        matching_scale = [pair for pair in ctx.cgpa_pairs if abs(pair[1] - req_scale) < 1e-6]
        cand_disp = ", ".join(f"{val}/{sc}" for val, sc in ctx.cgpa_pairs)
        if not matching_scale:
            return _EvaluatedItem(
                requirement_id=req["id"],
                category="academic",
                criterion_label=label,
                classification=cls,
                item_status="unknown",
                expected_value=f"{req_val}/{req_scale}",
                candidate_value=cand_disp,
                reason=f"Candidate CGPA scale ({cand_disp}) differs from job scale ({req_scale}); unverified scale conversion blocked.",
                action_required="Verify official university conversion scale before applying.",
            )
        best_val = max(val for val, _ in matching_scale)
        if best_val + 1e-9 >= float(req_val):
            return _EvaluatedItem(
                requirement_id=req["id"],
                category="academic",
                criterion_label=label,
                classification=cls,
                item_status="pass",
                expected_value=f">= {req_val}/{req_scale}",
                candidate_value=f"{best_val}/{req_scale}",
                reason=f"Candidate CGPA {best_val}/{req_scale} meets minimum {req_val}/{req_scale}.",
            )
        return _EvaluatedItem(
            requirement_id=req["id"],
            category="academic",
            criterion_label=label,
            classification=cls,
            item_status="fail",
            expected_value=f">= {req_val}/{req_scale}",
            candidate_value=f"{best_val}/{req_scale}",
            reason=f"Candidate CGPA {best_val}/{req_scale} is below mandatory cutoff {req_val}/{req_scale}.",
        )

    # Mandatory Academic: Backlog Policy (never infer 0 when missing!)
    if sub == "backlog_policy":
        max_allowed = int(req["value_numeric"]) if req["value_numeric"] is not None else 0
        if ctx.active_backlogs is None:
            missing_fields.add("active_backlogs")
            return _EvaluatedItem(
                requirement_id=req["id"],
                category="academic",
                criterion_label=label,
                classification=cls,
                item_status="unknown",
                expected_value=f"<= {max_allowed}",
                candidate_value=None,
                reason="Candidate active_backlogs is unset; backlog status is never inferred.",
                action_required="Set active backlogs count in My Profile.",
            )
        if ctx.active_backlogs <= max_allowed:
            return _EvaluatedItem(
                requirement_id=req["id"],
                category="academic",
                criterion_label=label,
                classification=cls,
                item_status="pass",
                expected_value=f"<= {max_allowed}",
                candidate_value=str(ctx.active_backlogs),
                reason=f"Active backlogs ({ctx.active_backlogs}) satisfies limit ({max_allowed}).",
            )
        return _EvaluatedItem(
            requirement_id=req["id"],
            category="academic",
            criterion_label=label,
            classification=cls,
            item_status="fail",
            expected_value=f"<= {max_allowed}",
            candidate_value=str(ctx.active_backlogs),
            reason=f"Candidate has {ctx.active_backlogs} active backlogs; requirement allows <= {max_allowed}.",
        )

    # Mandatory Experience Rules
    if cat == "experience":
        if sub == "fresher_eligibility":
            if ctx.has_current_study or ctx.grad_years:
                return _EvaluatedItem(
                    requirement_id=req["id"],
                    category="experience",
                    criterion_label=label,
                    classification=cls,
                    item_status="pass",
                    expected_value="Fresher eligible",
                    candidate_value=(
                        "Student / Graduate"
                        if ctx.has_current_study or ctx.grad_years
                        else None
                    ),
                    reason="Role explicitly welcomes freshers/students.",
                )
            return _EvaluatedItem(
                requirement_id=req["id"],
                category="experience",
                criterion_label=label,
                classification=cls,
                item_status="unknown",
                expected_value=expected,
                candidate_value=None,
                reason="Candidate student/graduation status is missing.",
                action_required="Complete education / graduation year in My Profile.",
            )
        if sub == "min_yoe":
            min_y = float(req["value_numeric"]) if req["value_numeric"] is not None else 0.0
            if min_y <= 0.0:
                return _EvaluatedItem(
                    requirement_id=req["id"],
                    category="experience",
                    criterion_label=label,
                    classification=cls,
                    item_status="pass",
                    expected_value=expected,
                    candidate_value="0+ yrs",
                    reason="Minimum experience requirement starts at 0 years (fresher-compatible).",
                )
            missing_fields.add("work_experience_years")
            return _EvaluatedItem(
                requirement_id=req["id"],
                category="experience",
                criterion_label=label,
                classification=cls,
                item_status="unknown",
                expected_value=f">= {min_y} years",
                candidate_value="Not recorded",
                reason=f"Job specifies {min_y}+ years experience; candidate verified full-time YOE is not stored yet (requires manual confirmation).",
                action_required="Confirm whether prior internships/projects satisfy this experience clause.",
            )
        if sub == "max_yoe":
            if ctx.has_current_study:
                return _EvaluatedItem(
                    requirement_id=req["id"],
                    category="experience",
                    criterion_label=label,
                    classification=cls,
                    item_status="pass",
                    expected_value=expected,
                    candidate_value="Student",
                    reason="Current student satisfies upper experience cap.",
                )
        return _EvaluatedItem(
            requirement_id=req["id"],
            category="experience",
            criterion_label=label,
            classification=cls,
            item_status="unknown",
            expected_value=expected,
            candidate_value=None,
            reason="Experience condition requires candidate review against actual history.",
            action_required=f"Verify '{label}' against your projects or internships.",
        )

    # Mandatory Technical Skills
    if cat == "technical":
        matched_skill = None
        if req["matched_skill_id"] is not None:
            matched_skill = ctx.skills_by_id.get(int(req["matched_skill_id"]))
        if matched_skill is None:
            norm_key = str(req["normalized_key"]).lower()
            matched_skill = ctx.skills_by_canon.get(norm_key)

        if matched_skill is None:
            return _EvaluatedItem(
                requirement_id=req["id"],
                category="technical",
                criterion_label=label,
                classification=cls,
                item_status="unknown",
                expected_value=expected,
                candidate_value="Not in Skills Matrix",
                reason=f"Mandatory technical skill '{label}' is not present in your Skills Matrix yet.",
                action_required=f"Add '{label}' to My Skills with proof or confirm gap.",
            )
        lvl = str(matched_skill["proficiency_level"])
        if lvl == "L0":
            return _EvaluatedItem(
                requirement_id=req["id"],
                category="technical",
                criterion_label=label,
                classification=cls,
                item_status="unknown",
                expected_value=expected,
                candidate_value=f"{matched_skill['display_name']} (L0)",
                reason=f"Skill '{matched_skill['display_name']}' is only at L0 (Aware/Unassessed).",
                action_required=f"Assess or practice '{matched_skill['display_name']}' before applying.",
            )
        return _EvaluatedItem(
            requirement_id=req["id"],
            category="technical",
            criterion_label=label,
            classification=cls,
            item_status="pass",
            expected_value=expected,
            candidate_value=f"{matched_skill['display_name']} ({lvl})",
            reason=f"Matched Skills Matrix entry {matched_skill['display_name']} at proficiency {lvl}.",
        )

    # Mandatory Other Conditions (location, work_authorization)
    if sub == "location":
        if str(job_row["work_mode"]) == "remote":
            return _EvaluatedItem(
                requirement_id=req["id"],
                category="other",
                criterion_label=label,
                classification=cls,
                item_status="pass",
                expected_value=expected,
                candidate_value="Remote-compatible",
                reason="Role supports remote work mode.",
            )
        if not ctx.current_city and not ctx.preferred_locations and ctx.relocation_preference == "unspecified":
            missing_fields.add("location_preferences")
            return _EvaluatedItem(
                requirement_id=req["id"],
                category="other",
                criterion_label=label,
                classification=cls,
                item_status="unknown",
                expected_value=expected,
                candidate_value=None,
                reason="Candidate city and relocation preference are not set.",
                action_required="Set current city or preferred locations in My Profile.",
            )
        cand_locs = [normalize_canonical_name(x) for x in ([ctx.current_city] if ctx.current_city else []) + ctx.preferred_locations]
        exp_norm = normalize_canonical_name(expected)
        if any(loc in exp_norm or exp_norm in loc for loc in cand_locs if loc):
            return _EvaluatedItem(
                requirement_id=req["id"],
                category="other",
                criterion_label=label,
                classification=cls,
                item_status="pass",
                expected_value=expected,
                candidate_value=", ".join(ctx.preferred_locations) or ctx.current_city,
                reason="Job location matches candidate city or preferred locations.",
            )
        if ctx.relocation_preference in {"open", "flexible"}:
            return _EvaluatedItem(
                requirement_id=req["id"],
                category="other",
                criterion_label=label,
                classification=cls,
                item_status="pass",
                expected_value=expected,
                candidate_value=f"Relocation: {ctx.relocation_preference}",
                reason=f"Candidate relocation setting ({ctx.relocation_preference}) covers '{expected}'.",
            )
        if ctx.relocation_preference == "no" and ctx.current_city:
            return _EvaluatedItem(
                requirement_id=req["id"],
                category="other",
                criterion_label=label,
                classification=cls,
                item_status="fail",
                expected_value=expected,
                candidate_value=f"{ctx.current_city} (no relocation)",
                reason=f"Job requires on-site work in {expected} and candidate profile specifies relocation='no'.",
            )
        return _EvaluatedItem(
            requirement_id=req["id"],
            category="other",
            criterion_label=label,
            classification=cls,
            item_status="unknown",
            expected_value=expected,
            candidate_value=ctx.current_city or ctx.relocation_preference,
            reason="Location compatibility requires confirmation.",
            action_required="Confirm location/relocation willingness.",
        )

    if sub == "work_authorization":
        if not ctx.work_authorization:
            missing_fields.add("work_authorization")
            return _EvaluatedItem(
                requirement_id=req["id"],
                category="other",
                criterion_label=label,
                classification=cls,
                item_status="unknown",
                expected_value=expected,
                candidate_value=None,
                reason="Candidate work authorization field is missing.",
                action_required="Update work authorization in My Profile.",
            )
        return _EvaluatedItem(
            requirement_id=req["id"],
            category="other",
            criterion_label=label,
            classification=cls,
            item_status="unknown",
            expected_value=expected,
            candidate_value=ctx.work_authorization,
            reason=f"Verify work authorization '{ctx.work_authorization}' satisfies clause '{expected}'.",
            action_required="Confirm work authorization text manually.",
        )

    return _EvaluatedItem(
        requirement_id=req["id"],
        category=cat,
        criterion_label=label,
        classification=cls,
        item_status="unknown",
        expected_value=expected,
        candidate_value=None,
        reason="Condition requires manual confirmation.",
        action_required=f"Review '{label}' before applying.",
    )


def _load_assessment_by_id(
    conn: sqlite3.Connection,
    assessment_id: int,
    *,
    current_profile_updated_at: str | None,
    current_req_count: int,
) -> EligibilityAssessmentResponse:
    row = conn.execute(
        "SELECT * FROM eligibility_assessments WHERE id = ?;", (assessment_id,)
    ).fetchone()
    if row is None:
        raise NotFoundError(f"Eligibility assessment {assessment_id} was not found.")
    item_rows = conn.execute(
        "SELECT * FROM eligibility_assessment_items WHERE assessment_id = ? ORDER BY id ASC;",
        (assessment_id,),
    ).fetchall()

    is_stale = (
        row["profile_updated_at"] != current_profile_updated_at
        or int(row["requirements_count"]) != current_req_count
    )
    return EligibilityAssessmentResponse(
        id=row["id"],
        job_id=row["job_id"],
        rule_version=row["rule_version"],
        overall_status=row["overall_status"],
        passed_count=row["passed_count"],
        failed_count=row["failed_count"],
        unknown_count=row["unknown_count"],
        not_applicable_count=row["not_applicable_count"],
        reasons=decode_json_list(row["reasons_json"]),
        missing_profile_fields=decode_json_list(row["missing_profile_fields_json"]),
        suggested_actions=decode_json_list(row["suggested_actions_json"]),
        profile_updated_at=row["profile_updated_at"],
        requirements_count=row["requirements_count"],
        evaluated_at=row["evaluated_at"],
        is_stale=is_stale,
        items=[
            EligibilityItemResponse(
                id=ir["id"],
                assessment_id=ir["assessment_id"],
                requirement_id=ir["requirement_id"],
                category=ir["category"],
                criterion_label=ir["criterion_label"],
                classification=ir["classification"],
                item_status=ir["item_status"],
                expected_value=ir["expected_value"],
                candidate_value=ir["candidate_value"],
                reason=ir["reason"],
                action_required=ir["action_required"],
            )
            for ir in item_rows
        ],
    )


def evaluate_job_eligibility(db: DatabaseManager, job_id: int) -> EligibilityAssessmentResponse:
    """Evaluate deterministic eligibility for a job and append an immutable assessment record."""
    now = utc_now_iso()
    with db.transaction() as conn:
        job_row = conn.execute("SELECT * FROM jobs WHERE id = ?;", (job_id,)).fetchone()
        if job_row is None:
            raise NotFoundError(f"Job {job_id} was not found.")

        req_rows = conn.execute(
            "SELECT * FROM job_requirements WHERE job_id = ? ORDER BY id ASC;",
            (job_id,),
        ).fetchall()
        ctx = _load_candidate_context(conn)

        evaluated_items: list[_EvaluatedItem] = []
        missing_fields: set[str] = set()
        if not ctx.is_initialized:
            missing_fields.add("candidate_profile")

        for req in req_rows:
            evaluated_items.append(
                _evaluate_single_requirement(req, job_row, ctx, missing_fields)
            )

        passed = sum(1 for i in evaluated_items if i.item_status == "pass")
        failed = sum(1 for i in evaluated_items if i.item_status == "fail")
        unknown_cnt = sum(1 for i in evaluated_items if i.item_status == "unknown")
        na_cnt = sum(1 for i in evaluated_items if i.item_status == "not_applicable")

        if failed > 0:
            overall: EligibilityOverallStatus = "ineligible"
        elif len(req_rows) == 0 or (passed == 0 and unknown_cnt == 0):
            overall = "unknown"
        elif unknown_cnt > 0:
            overall = "needs_review"
        else:
            overall = "eligible"

        reasons: list[str] = []
        actions: list[str] = []
        if len(req_rows) == 0:
            reasons.append("No structured job requirements extracted or defined yet.")
            actions.append("Extract or add structured requirements on this job.")
        for item in evaluated_items:
            if item.item_status == "fail":
                reasons.append(item.reason)
            elif item.item_status == "unknown":
                reasons.append(item.reason)
            if item.action_required and item.action_required not in actions:
                actions.append(item.action_required)
        if not reasons and passed > 0:
            reasons.append(f"All {passed} evaluated mandatory requirements passed.")

        cursor = conn.execute(
            """
            INSERT INTO eligibility_assessments (
                job_id, rule_version, overall_status,
                passed_count, failed_count, unknown_count, not_applicable_count,
                reasons_json, missing_profile_fields_json, suggested_actions_json,
                profile_updated_at, requirements_count, evaluated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                job_id,
                ELIGIBILITY_RULE_VERSION,
                overall,
                passed,
                failed,
                unknown_cnt,
                na_cnt,
                json.dumps(reasons),
                json.dumps(sorted(missing_fields)),
                json.dumps(actions),
                ctx.profile_updated_at,
                len(req_rows),
                now,
            ),
        )
        assessment_id = int(cursor.lastrowid)

        for item in evaluated_items:
            conn.execute(
                """
                INSERT INTO eligibility_assessment_items (
                    assessment_id, requirement_id, category, criterion_label,
                    classification, item_status, expected_value,
                    candidate_value, reason, action_required
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    assessment_id,
                    item.requirement_id,
                    item.category,
                    item.criterion_label,
                    item.classification,
                    item.item_status,
                    item.expected_value,
                    item.candidate_value,
                    item.reason,
                    item.action_required,
                ),
            )

        return _load_assessment_by_id(
            conn,
            assessment_id,
            current_profile_updated_at=ctx.profile_updated_at,
            current_req_count=len(req_rows),
        )


def get_eligibility_bundle(db: DatabaseManager, job_id: int) -> EligibilityBundleResponse:
    """Fetch latest eligibility assessment plus immutable history for a job."""
    with db.connection() as conn:
        job_row = conn.execute("SELECT id FROM jobs WHERE id = ?;", (job_id,)).fetchone()
        if job_row is None:
            raise NotFoundError(f"Job {job_id} was not found.")
        prof = conn.execute("SELECT updated_at FROM candidate_profile WHERE id = 1;").fetchone()
        prof_updated = str(prof["updated_at"]) if prof else None
        req_count = int(
            conn.execute(
                "SELECT COUNT(*) FROM job_requirements WHERE job_id = ?;", (job_id,)
            ).fetchone()[0]
        )
        rows = conn.execute(
            "SELECT id FROM eligibility_assessments WHERE job_id = ? ORDER BY id DESC;",
            (job_id,),
        ).fetchall()
        history = [
            _load_assessment_by_id(
                conn,
                int(r["id"]),
                current_profile_updated_at=prof_updated,
                current_req_count=req_count,
            )
            for r in rows
        ]
    return EligibilityBundleResponse(
        job_id=job_id,
        latest=history[0] if history else None,
        history=history,
    )
