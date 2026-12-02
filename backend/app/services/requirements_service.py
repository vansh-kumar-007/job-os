"""Deterministic Job Requirements Extraction, Skills Linking, and CRUD Service."""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass

from app.core.exceptions import BadRequestError, NotFoundError
from app.core.helpers import normalize_canonical_name, utc_now_iso
from app.db import DatabaseManager
from app.schemas.requirements import (
    CategoryGroup,
    ExtractionConfidence,
    JobRequirementsBundleResponse,
    RequirementClassification,
    RequirementCreate,
    RequirementResponse,
    RequirementsSummary,
    RequirementSubcategory,
    RequirementUpdate,
    SUBCATEGORY_TO_GROUP,
)

# Lexicon mapping canonical skill patterns to exact Section 2.1 technical subcategories
_TECH_PATTERNS: tuple[
    tuple[str, str, CategoryGroup, RequirementSubcategory, re.Pattern[str], tuple[str, ...]],
    ...,
] = (
    ("python", "Python", "technical", "language", re.compile(r"\bpython\b", re.I), ("python3",)),
    ("java", "Java", "technical", "language", re.compile(r"\bjava\b", re.I), ()),
    (
        "javascript",
        "JavaScript",
        "technical",
        "language",
        re.compile(r"\bjavascript\b", re.I),
        ("js",),
    ),
    (
        "typescript",
        "TypeScript",
        "technical",
        "language",
        re.compile(r"\btypescript\b", re.I),
        ("ts",),
    ),
    ("c++", "C++", "technical", "language", re.compile(r"(?:^|[\s,(/])c\+\+(?:$|[\s,)/.])", re.I), ("cpp",)),
    ("go", "Go", "technical", "language", re.compile(r"\bgolang\b", re.I), ("golang",)),
    ("fastapi", "FastAPI", "technical", "framework", re.compile(r"\bfastapi\b", re.I), ()),
    ("django", "Django", "technical", "framework", re.compile(r"\bdjango\b", re.I), ()),
    ("flask", "Flask", "technical", "framework", re.compile(r"\bflask\b", re.I), ()),
    ("react", "React", "technical", "framework", re.compile(r"\breact(?:\.js)?\b", re.I), ("reactjs", "react.js")),
    ("node.js", "Node.js", "technical", "backend", re.compile(r"\bnode\.?js\b", re.I), ("nodejs",)),
    ("pytorch", "PyTorch", "technical", "library", re.compile(r"\bpytorch\b", re.I), ()),
    ("tensorflow", "TensorFlow", "technical", "library", re.compile(r"\btensorflow\b", re.I), ()),
    (
        "scikit-learn",
        "Scikit-learn",
        "technical",
        "library",
        re.compile(r"\bscikit-?learn\b|\bsklearn\b", re.I),
        ("sklearn",),
    ),
    ("pandas", "Pandas", "technical", "library", re.compile(r"\bpandas\b", re.I), ()),
    ("numpy", "NumPy", "technical", "library", re.compile(r"\bnumpy\b", re.I), ()),
    ("sql", "SQL", "technical", "database", re.compile(r"\bsql\b", re.I), ()),
    (
        "postgresql",
        "PostgreSQL",
        "technical",
        "database",
        re.compile(r"\bpostgres(?:ql)?\b", re.I),
        ("postgres",),
    ),
    ("sqlite", "SQLite", "technical", "database", re.compile(r"\bsqlite\b", re.I), ()),
    ("mysql", "MySQL", "technical", "database", re.compile(r"\bmysql\b", re.I), ()),
    ("mongodb", "MongoDB", "technical", "database", re.compile(r"\bmongodb\b", re.I), ()),
    ("redis", "Redis", "technical", "database", re.compile(r"\bredis\b", re.I), ()),
    (
        "machine learning",
        "Machine Learning",
        "technical",
        "ai_ml",
        re.compile(r"\bmachine learning\b", re.I),
        ("ml",),
    ),
    ("nlp", "NLP", "technical", "ai_ml", re.compile(r"\bnlp\b|natural language processing", re.I), ()),
    (
        "llm / genai",
        "LLM / GenAI",
        "technical",
        "llm",
        re.compile(r"\bllms?\b|\bgenerative ai\b|\brag\b", re.I),
        ("llm", "rag", "generative ai"),
    ),
    ("langchain", "LangChain", "technical", "llm", re.compile(r"\blangchain\b", re.I), ()),
    ("docker", "Docker", "technical", "tool", re.compile(r"\bdocker\b", re.I), ()),
    ("kubernetes", "Kubernetes", "technical", "cloud", re.compile(r"\bkubernetes\b|\bk8s\b", re.I), ("k8s",)),
    ("aws", "AWS", "technical", "cloud", re.compile(r"\baws\b|amazon web services", re.I), ()),
    ("gcp", "GCP", "technical", "cloud", re.compile(r"\bgcp\b|google cloud", re.I), ()),
    ("git", "Git", "technical", "tool", re.compile(r"\bgit\b", re.I), ()),
    ("linux", "Linux", "technical", "tool", re.compile(r"\blinux\b", re.I), ()),
    ("ci/cd", "CI/CD", "technical", "tool", re.compile(r"\bci/cd\b", re.I), ()),
    ("playwright", "Playwright", "technical", "tool", re.compile(r"\bplaywright\b", re.I), ()),
    ("rest apis", "REST APIs", "technical", "backend", re.compile(r"\brest(?:ful)?\s+apis?\b", re.I), ("rest", "rest api")),
    ("graphql", "GraphQL", "technical", "backend", re.compile(r"\bgraphql\b", re.I), ()),
    ("tailwind css", "Tailwind CSS", "technical", "frontend", re.compile(r"\btailwind\b", re.I), ("tailwind",)),
    (
        "data structures & algorithms",
        "Data Structures & Algorithms",
        "technical",
        "cs_fundamental",
        re.compile(r"\b(?:data structures?|algorithms?|dsa)\b", re.I),
        ("dsa", "algorithms", "data structures"),
    ),
    (
        "object-oriented programming",
        "Object-Oriented Programming",
        "technical",
        "cs_fundamental",
        re.compile(r"\b(?:oop|object[- ]oriented)\b", re.I),
        ("oop",),
    ),
)

_HEADING_SECTION_MAP: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("preferred", ("preferred", "nice to have", "good to have", "bonus", "plus", "optional", "desirable")),
    ("requirements", ("requirements", "qualifications", "what you bring", "must have", "required skills", "eligibility", "who you are")),
    ("responsibilities", ("responsibilities", "what you will do", "what you'll do", "role overview", "the role")),
    ("about_company", ("about us", "about the company", "who we are")),
)

_PREFERRED_INLINE_RE = re.compile(
    r"\b(preferred|nice to have|good to have|bonus|optional|plus|advantage|desirable|ideally)\b",
    re.I,
)
_MANDATORY_INLINE_RE = re.compile(
    r"\b(mandatory|required|must have|must be|minimum|essential|strictly)\b",
    re.I,
)
_AMBIGUOUS_INLINE_RE = re.compile(
    r"\b(or related|or equivalent|or similar|familiarity with|exposure to|may require)\b",
    re.I,
)


@dataclass
class _DraftRequirement:
    category_group: CategoryGroup
    subcategory: RequirementSubcategory
    classification: RequirementClassification
    normalized_key: str
    display_label: str
    value_text: str | None
    value_numeric: float | None
    value_unit_or_scale: str | None
    source_excerpt: str | None
    source_section: str
    extraction_confidence: ExtractionConfidence


def _resolve_skill_lookup(conn: sqlite3.Connection) -> dict[str, int]:
    rows = conn.execute("SELECT id, canonical_name FROM skills;").fetchall()
    return {str(row["canonical_name"]).lower(): int(row["id"]) for row in rows}


def _match_skill_id(
    skill_lookup: dict[str, int], canonical_key: str, aliases: tuple[str, ...] = ()
) -> int | None:
    if canonical_key in skill_lookup:
        return skill_lookup[canonical_key]
    for alias in aliases:
        norm = normalize_canonical_name(alias)
        if norm in skill_lookup:
            return skill_lookup[norm]
    return None


def _row_to_requirement(row: sqlite3.Row) -> RequirementResponse:
    return RequirementResponse(
        id=row["id"],
        job_id=row["job_id"],
        category_group=row["category_group"],
        subcategory=row["subcategory"],
        classification=row["classification"],
        normalized_key=row["normalized_key"],
        display_label=row["display_label"],
        value_text=row["value_text"],
        value_numeric=row["value_numeric"],
        value_unit_or_scale=row["value_unit_or_scale"],
        source_excerpt=row["source_excerpt"],
        source_section=row["source_section"],
        extraction_confidence=row["extraction_confidence"],
        user_confirmed=bool(row["user_confirmed"]),
        matched_skill_id=row["matched_skill_id"],
        matched_skill_name=row["matched_skill_name"],
        matched_skill_level=row["matched_skill_level"],
        notes=row["notes"],
        extracted_at=row["extracted_at"],
        updated_at=row["updated_at"],
    )


def _fetch_requirements_bundle_in_conn(
    conn: sqlite3.Connection, job_id: int
) -> JobRequirementsBundleResponse:
    exists = conn.execute("SELECT id FROM jobs WHERE id = ?;", (job_id,)).fetchone()
    if exists is None:
        raise NotFoundError(f"Job {job_id} was not found.")

    rows = conn.execute(
        """
        SELECT
            jr.*,
            s.display_name AS matched_skill_name,
            s.proficiency_level AS matched_skill_level
        FROM job_requirements jr
        LEFT JOIN skills s ON s.id = jr.matched_skill_id
        WHERE jr.job_id = ?
        ORDER BY
            CASE jr.classification
                WHEN 'mandatory' THEN 0
                WHEN 'needs_review' THEN 1
                WHEN 'preferred' THEN 2
                ELSE 3
            END,
            CASE jr.category_group
                WHEN 'educational' THEN 0
                WHEN 'experience' THEN 1
                WHEN 'technical' THEN 2
                ELSE 3
            END,
            jr.id ASC;
        """,
        (job_id,),
    ).fetchall()
    reqs = [_row_to_requirement(r) for r in rows]

    by_group = {"technical": 0, "educational": 0, "experience": 0, "other": 0}
    counts = {"mandatory": 0, "preferred": 0, "optional": 0, "needs_review": 0, "confirmed": 0}
    for req in reqs:
        by_group[req.category_group] = by_group.get(req.category_group, 0) + 1
        counts[req.classification] = counts.get(req.classification, 0) + 1
        if req.user_confirmed:
            counts["confirmed"] += 1

    return JobRequirementsBundleResponse(
        job_id=job_id,
        requirements=reqs,
        summary=RequirementsSummary(
            total=len(reqs),
            mandatory=counts["mandatory"],
            preferred=counts["preferred"],
            optional=counts["optional"],
            needs_review=counts["needs_review"],
            confirmed=counts["confirmed"],
            by_group=by_group,
        ),
    )


def _classify_line(line: str, section: str) -> tuple[RequirementClassification, ExtractionConfidence]:
    """Never accidentally mark preferred/ambiguous lines as mandatory."""
    if _PREFERRED_INLINE_RE.search(line):
        if re.search(r"\boptional\b", line, re.I):
            return "optional", "high"
        return "preferred", "high"
    if _AMBIGUOUS_INLINE_RE.search(line):
        return "needs_review", "medium"
    if section == "preferred":
        return "preferred", "high"
    if _MANDATORY_INLINE_RE.search(line):
        return "mandatory", "high"
    if section == "requirements":
        return "mandatory", "medium"
    return "needs_review", "low"


def _iter_section_lines(raw_text: str) -> list[tuple[str, str]]:
    section = "overview"
    result: list[tuple[str, str]] = []
    for raw_line in raw_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        clean_heading = re.sub(r"^[#*\s-]+|[:\s]+$", "", line).lower()
        switched = False
        if len(clean_heading) <= 50:
            for sec_name, aliases in _HEADING_SECTION_MAP:
                if any(
                    clean_heading == alias or clean_heading.startswith(f"{alias}:")
                    for alias in aliases
                ):
                    section = sec_name
                    switched = True
                    break
        if switched:
            continue
        for clause in re.split(r"\s*;\s*", line):
            clause = clause.strip()
            if clause:
                result.append((section, clause))
    return result


def extract_structured_requirements(job_row: sqlite3.Row) -> list[_DraftRequirement]:
    """Deterministically extract traceable requirements without inventing missing info."""
    raw_text = str(job_row["jd_raw_text"] or "")
    items: list[_DraftRequirement] = []
    seen_keys: set[tuple[str, str]] = set()

    def _add(item: _DraftRequirement) -> None:
        sig = (item.subcategory, item.normalized_key)
        if sig in seen_keys:
            # Prefer mandatory over preferred/needs_review ONLY if earlier line was low-confidence overview
            for idx, existing in enumerate(items):
                if (existing.subcategory, existing.normalized_key) == sig:
                    if existing.classification == "needs_review" and item.classification in {
                        "mandatory",
                        "preferred",
                    }:
                        items[idx] = item
                    return
            return
        seen_keys.add(sig)
        items.append(item)

    for section, line in _iter_section_lines(raw_text):
        lower = line.lower()
        line_cls, line_conf = _classify_line(line, section)

        # 1. Technical skills scan
        for canon, label, grp, sub, pattern, _ in _TECH_PATTERNS:
            if pattern.search(line):
                _add(
                    _DraftRequirement(
                        category_group=grp,
                        subcategory=sub,
                        classification=line_cls,
                        normalized_key=canon,
                        display_label=label,
                        value_text=label,
                        value_numeric=None,
                        value_unit_or_scale=None,
                        source_excerpt=line[:400],
                        source_section=section,
                        extraction_confidence=line_conf,
                    )
                )

        # 2. Educational: Degree
        deg_matches: list[str] = []
        for deg_label, pat in (
            ("B.Tech", r"\bb\.?\s?tech\b"),
            ("B.E.", r"\bb\.?\s?e\.?\b"),
            ("Bachelor's", r"\bbachelor'?s?\b"),
            ("M.Tech", r"\bm\.?\s?tech\b"),
            ("MCA", r"\bmca\b"),
            ("B.Sc", r"\bb\.?\s?sc\b"),
            ("Any Graduate", r"\bany graduate\b"),
        ):
            if re.search(pat, line, re.I):
                deg_matches.append(deg_label)
        if deg_matches:
            deg_cls: RequirementClassification = (
                "needs_review"
                if _AMBIGUOUS_INLINE_RE.search(line)
                else ("preferred" if _PREFERRED_INLINE_RE.search(line) or section == "preferred" else "mandatory")
            )
            joined_deg = ", ".join(deg_matches)
            _add(
                _DraftRequirement(
                    category_group="educational",
                    subcategory="degree",
                    classification=deg_cls,
                    normalized_key="degree",
                    display_label=f"Degree: {joined_deg}",
                    value_text=joined_deg,
                    value_numeric=None,
                    value_unit_or_scale=None,
                    source_excerpt=line[:400],
                    source_section=section,
                    extraction_confidence="medium" if deg_cls == "needs_review" else "high",
                )
            )

        # 3. Educational: Branch restriction (explicit CS/IT, Civil, All branches, or ambiguous)
        if re.search(
            r"\b(cs/it|cs\s*/\s*it|computer science|information technology|civil engineering|circuit branch(?:es)?|all branches|any branch|stem)\b",
            lower,
        ):
            ambig_branch = bool(
                re.search(
                    r"\b(or related|or equivalent|circuit branch|allied|similar discipline|stem)\b",
                    lower,
                )
            )
            branch_val: str
            if re.search(r"\b(all branches|any branch|open to all)\b", lower):
                branch_val = "All Branches"
                b_cls: RequirementClassification = "mandatory"
                b_conf: ExtractionConfidence = "high"
            elif re.search(r"\b(cs/it|cs\s*/\s*it|computer science|information technology)\b", lower):
                branch_val = (
                    "CS/IT or related" if ambig_branch else "Computer Science / IT"
                )
                b_cls = "needs_review" if ambig_branch else ("preferred" if _PREFERRED_INLINE_RE.search(line) else "mandatory")
                b_conf = "medium" if ambig_branch else "high"
            elif "civil" in lower:
                branch_val = "Civil Engineering"
                b_cls = "needs_review" if ambig_branch else "mandatory"
                b_conf = "medium"
            else:
                branch_val = "STEM / Related Branch"
                b_cls = "needs_review"
                b_conf = "medium"

            _add(
                _DraftRequirement(
                    category_group="educational",
                    subcategory="branch",
                    classification=b_cls,
                    normalized_key="branch",
                    display_label=f"Branch: {branch_val}",
                    value_text=branch_val,
                    value_numeric=None,
                    value_unit_or_scale=None,
                    source_excerpt=line[:400],
                    source_section=section,
                    extraction_confidence=b_conf,
                )
            )

        # 4. Educational: Graduation year / batch
        if re.search(r"\b(batch|graduat(?:ing|ion)|class of|passout)\b", lower):
            years = sorted({y for y in re.findall(r"\b(202[4-9]|2030)\b", lower)})
            if years:
                years_csv = ", ".join(years)
                _add(
                    _DraftRequirement(
                        category_group="educational",
                        subcategory="graduation_year",
                        classification="preferred" if _PREFERRED_INLINE_RE.search(line) else "mandatory",
                        normalized_key="graduation_year",
                        display_label=f"Graduation Batch: {years_csv}",
                        value_text=years_csv,
                        value_numeric=float(years[0]) if len(years) == 1 else None,
                        value_unit_or_scale=None,
                        source_excerpt=line[:400],
                        source_section=section,
                        extraction_confidence="high",
                    )
                )

        # 5. Educational: Minimum CGPA + explicit scale ONLY if explicitly stated
        cgpa_m = re.search(
            r"(?:min(?:imum)?\s+)?(?:cgpa|gpa)\s*(?:of|:|>=|>|at least)?\s*(\d+(?:\.\d+)?)(?:\s*(?:/|out of)\s*(\d+(?:\.\d+)?))?",
            lower,
        )
        if cgpa_m:
            cgpa_val = float(cgpa_m.group(1))
            cgpa_scale_str = cgpa_m.group(2)
            _add(
                _DraftRequirement(
                    category_group="educational",
                    subcategory="min_cgpa",
                    classification="preferred" if _PREFERRED_INLINE_RE.search(line) else "mandatory",
                    normalized_key="min_cgpa",
                    display_label=(
                        f"Minimum CGPA: {cgpa_val}/{cgpa_scale_str}"
                        if cgpa_scale_str
                        else f"Minimum CGPA: {cgpa_val} (scale unspecified)"
                    ),
                    value_text=str(cgpa_val),
                    value_numeric=cgpa_val,
                    value_unit_or_scale=cgpa_scale_str,  # Never fabricate 10.0 when absent!
                    source_excerpt=line[:400],
                    source_section=section,
                    extraction_confidence="high" if cgpa_scale_str else "medium",
                )
            )

        # 6. Educational: Backlog policy
        if re.search(r"\b(no|zero|0)\s+(?:active\s+)?backlogs?\b", lower):
            _add(
                _DraftRequirement(
                    category_group="educational",
                    subcategory="backlog_policy",
                    classification="mandatory",
                    normalized_key="backlog_policy",
                    display_label="Zero active backlogs required",
                    value_text="0",
                    value_numeric=0.0,
                    value_unit_or_scale="count",
                    source_excerpt=line[:400],
                    source_section=section,
                    extraction_confidence="high",
                )
            )

        # 7. Experience: Fresher & YOE bounds
        if re.search(r"\b(freshers?\s*(?:eligible|welcome|may apply)|0\s*(?:-|to)\s*[12]\s*(?:years?|yrs?)|entry[- ]level)\b", lower):
            _add(
                _DraftRequirement(
                    category_group="experience",
                    subcategory="fresher_eligibility",
                    classification="mandatory",
                    normalized_key="fresher_eligibility",
                    display_label="Fresher Eligible",
                    value_text="Fresher eligible",
                    value_numeric=0.0,
                    value_unit_or_scale="years",
                    source_excerpt=line[:400],
                    source_section=section,
                    extraction_confidence="high",
                )
            )

        yoe_range = re.search(
            r"\b(\d+(?:\.\d+)?)\s*(?:-|to|–)\s*(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)\b",
            lower,
        )
        if yoe_range:
            y_min = float(yoe_range.group(1))
            y_max = float(yoe_range.group(2))
            _add(
                _DraftRequirement(
                    category_group="experience",
                    subcategory="min_yoe",
                    classification="preferred" if _PREFERRED_INLINE_RE.search(line) else line_cls,
                    normalized_key="min_yoe",
                    display_label=f"Experience: {y_min}–{y_max} years",
                    value_text=f"{y_min}-{y_max}",
                    value_numeric=y_min,
                    value_unit_or_scale="years",
                    source_excerpt=line[:400],
                    source_section=section,
                    extraction_confidence="high",
                )
            )
            _add(
                _DraftRequirement(
                    category_group="experience",
                    subcategory="max_yoe",
                    classification="preferred" if _PREFERRED_INLINE_RE.search(line) else line_cls,
                    normalized_key="max_yoe",
                    display_label=f"Max Experience: {y_max} years",
                    value_text=str(y_max),
                    value_numeric=y_max,
                    value_unit_or_scale="years",
                    source_excerpt=line[:400],
                    source_section=section,
                    extraction_confidence="high",
                )
            )
        else:
            yoe_single = re.search(
                r"\b(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)\s+(?:of\s+)?experience\b",
                lower,
            )
            if yoe_single:
                y_min = float(yoe_single.group(1))
                _add(
                    _DraftRequirement(
                        category_group="experience",
                        subcategory="min_yoe",
                        classification=(
                            "preferred"
                            if _PREFERRED_INLINE_RE.search(line) or section == "preferred"
                            else ("mandatory" if _MANDATORY_INLINE_RE.search(line) or y_min > 0 else "needs_review")
                        ),
                        normalized_key="min_yoe",
                        display_label=f"Minimum Experience: {y_min}+ years",
                        value_text=str(y_min),
                        value_numeric=y_min,
                        value_unit_or_scale="years",
                        source_excerpt=line[:400],
                        source_section=section,
                        extraction_confidence="medium" if y_min > 0 else "high",
                    )
                )

        # 8. Other: Relocation / Work Authorization / Availability
        if re.search(r"\brelocation\b|\brelocate\b", lower):
            _add(
                _DraftRequirement(
                    category_group="other",
                    subcategory="relocation",
                    classification="preferred" if _PREFERRED_INLINE_RE.search(line) else "needs_review",
                    normalized_key="relocation",
                    display_label="Relocation condition",
                    value_text=line[:150],
                    value_numeric=None,
                    value_unit_or_scale=None,
                    source_excerpt=line[:400],
                    source_section=section,
                    extraction_confidence="medium",
                )
            )
        if re.search(r"\bwork authorization|authorized to work|indian citizen|visa\b", lower):
            _add(
                _DraftRequirement(
                    category_group="other",
                    subcategory="work_authorization",
                    classification="mandatory" if _MANDATORY_INLINE_RE.search(line) else "needs_review",
                    normalized_key="work_authorization",
                    display_label="Work Authorization",
                    value_text=line[:150],
                    value_numeric=None,
                    value_unit_or_scale=None,
                    source_excerpt=line[:400],
                    source_section=section,
                    extraction_confidence="medium",
                )
            )

    # Supplement explicit structured job columns if JD parser captured location/employment_type and not added yet
    if job_row["location"]:
        loc_val = str(job_row["location"]).strip()
        _add(
            _DraftRequirement(
                category_group="other",
                subcategory="location",
                classification="mandatory" if str(job_row["work_mode"]) == "onsite" else "needs_review",
                normalized_key="location",
                display_label=f"Work Location: {loc_val}",
                value_text=loc_val,
                value_numeric=None,
                value_unit_or_scale=str(job_row["work_mode"]),
                source_excerpt=f"Imported job location: {loc_val} ({job_row['work_mode']})",
                source_section="job_metadata",
                extraction_confidence="high",
            )
        )

    return items


def extract_and_store_requirements_in_conn(
    conn: sqlite3.Connection, job_id: int, *, replace_unconfirmed: bool = True
) -> JobRequirementsBundleResponse:
    """Run deterministic extraction and insert non-duplicate requirements safely."""
    job_row = conn.execute("SELECT * FROM jobs WHERE id = ?;", (job_id,)).fetchone()
    if job_row is None:
        raise NotFoundError(f"Job {job_id} was not found.")

    if replace_unconfirmed:
        conn.execute(
            "DELETE FROM job_requirements WHERE job_id = ? AND user_confirmed = 0;",
            (job_id,),
        )

    existing_sigs = {
        (str(r["subcategory"]), str(r["normalized_key"]))
        for r in conn.execute(
            "SELECT subcategory, normalized_key FROM job_requirements WHERE job_id = ?;",
            (job_id,),
        ).fetchall()
    }
    skill_lookup = _resolve_skill_lookup(conn)
    alias_lookup: dict[str, tuple[str, ...]] = {
        canon: aliases for canon, _, _, _, _, aliases in _TECH_PATTERNS
    }
    now = utc_now_iso()

    for draft in extract_structured_requirements(job_row):
        sig = (draft.subcategory, draft.normalized_key)
        if sig in existing_sigs:
            continue
        matched_skill_id = (
            _match_skill_id(
                skill_lookup,
                draft.normalized_key,
                alias_lookup.get(draft.normalized_key, ()),
            )
            if draft.category_group == "technical"
            else None
        )
        conn.execute(
            """
            INSERT INTO job_requirements (
                job_id, category_group, subcategory, classification,
                normalized_key, display_label, value_text, value_numeric,
                value_unit_or_scale, source_excerpt, source_section,
                extraction_confidence, user_confirmed, matched_skill_id,
                notes, extracted_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, NULL, ?, ?);
            """,
            (
                job_id,
                draft.category_group,
                draft.subcategory,
                draft.classification,
                draft.normalized_key,
                draft.display_label,
                draft.value_text,
                draft.value_numeric,
                draft.value_unit_or_scale,
                draft.source_excerpt,
                draft.source_section,
                draft.extraction_confidence,
                matched_skill_id,
                now,
                now,
            ),
        )
        existing_sigs.add(sig)

    return _fetch_requirements_bundle_in_conn(conn, job_id)


def list_job_requirements(
    db: DatabaseManager,
    job_id: int,
    *,
    classification: str | None = None,
    category_group: str | None = None,
) -> JobRequirementsBundleResponse:
    """List structured requirements for a job alongside summary counts."""
    with db.connection() as conn:
        bundle = _fetch_requirements_bundle_in_conn(conn, job_id)
    filtered = bundle.requirements
    if classification:
        filtered = [r for r in filtered if r.classification == classification]
    if category_group:
        filtered = [r for r in filtered if r.category_group == category_group]
    return JobRequirementsBundleResponse(
        job_id=bundle.job_id,
        requirements=filtered,
        summary=bundle.summary,
    )


def extract_job_requirements(
    db: DatabaseManager, job_id: int, *, replace_unconfirmed: bool = True
) -> JobRequirementsBundleResponse:
    """Extract requirements from a job's raw JD cleanly inside a transaction."""
    with db.transaction() as conn:
        return extract_and_store_requirements_in_conn(
            conn, job_id, replace_unconfirmed=replace_unconfirmed
        )


def create_requirement(
    db: DatabaseManager, job_id: int, payload: RequirementCreate
) -> RequirementResponse:
    """Manually add a structured requirement to a job without altering raw JD."""
    now = utc_now_iso()
    with db.transaction() as conn:
        job_exists = conn.execute("SELECT id FROM jobs WHERE id = ?;", (job_id,)).fetchone()
        if job_exists is None:
            raise NotFoundError(f"Job {job_id} was not found.")

        matched_skill_id = payload.matched_skill_id
        if matched_skill_id is not None:
            sk = conn.execute(
                "SELECT id FROM skills WHERE id = ?;", (matched_skill_id,)
            ).fetchone()
            if sk is None:
                raise NotFoundError(f"Skill {matched_skill_id} was not found.")
        elif payload.category_group == "technical":
            skill_lookup = _resolve_skill_lookup(conn)
            matched_skill_id = _match_skill_id(skill_lookup, payload.normalized_key or "")

        cursor = conn.execute(
            """
            INSERT INTO job_requirements (
                job_id, category_group, subcategory, classification,
                normalized_key, display_label, value_text, value_numeric,
                value_unit_or_scale, source_excerpt, source_section,
                extraction_confidence, user_confirmed, matched_skill_id,
                notes, extracted_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                job_id,
                payload.category_group,
                payload.subcategory,
                payload.classification,
                payload.normalized_key,
                payload.display_label,
                payload.value_text,
                payload.value_numeric,
                payload.value_unit_or_scale,
                payload.source_excerpt,
                payload.source_section,
                payload.extraction_confidence,
                int(payload.user_confirmed),
                matched_skill_id,
                payload.notes,
                now,
                now,
            ),
        )
        req_id = int(cursor.lastrowid)
        bundle = _fetch_requirements_bundle_in_conn(conn, job_id)
        return next(r for r in bundle.requirements if r.id == req_id)


def update_requirement(
    db: DatabaseManager, job_id: int, req_id: int, payload: RequirementUpdate
) -> RequirementResponse:
    """Update, reclassify, or confirm an individual requirement."""
    updates = payload.model_dump(exclude_unset=True)
    now = utc_now_iso()
    with db.transaction() as conn:
        existing = conn.execute(
            "SELECT * FROM job_requirements WHERE id = ? AND job_id = ?;",
            (req_id, job_id),
        ).fetchone()
        if existing is None:
            raise NotFoundError(f"Requirement {req_id} was not found for job {job_id}.")

        new_sub = updates.get("subcategory", existing["subcategory"])
        new_group = updates.get("category_group", existing["category_group"])
        if SUBCATEGORY_TO_GROUP.get(str(new_sub)) != new_group:
            raise BadRequestError(
                f"Subcategory '{new_sub}' does not belong to category_group '{new_group}'."
            )

        new_label = updates.get("display_label", existing["display_label"])
        new_norm_key = normalize_canonical_name(
            updates["normalized_key"]
            if "normalized_key" in updates and updates["normalized_key"]
            else (
                new_label
                if "display_label" in updates
                else existing["normalized_key"]
            )
        )

        new_skill_id = existing["matched_skill_id"]
        if updates.get("unlink_skill"):
            new_skill_id = None
        elif "matched_skill_id" in updates:
            new_skill_id = updates["matched_skill_id"]
            if new_skill_id is not None:
                sk = conn.execute(
                    "SELECT id FROM skills WHERE id = ?;", (new_skill_id,)
                ).fetchone()
                if sk is None:
                    raise NotFoundError(f"Skill {new_skill_id} was not found.")

        conn.execute(
            """
            UPDATE job_requirements
            SET category_group = ?,
                subcategory = ?,
                classification = ?,
                normalized_key = ?,
                display_label = ?,
                value_text = ?,
                value_numeric = ?,
                value_unit_or_scale = ?,
                source_excerpt = ?,
                source_section = ?,
                extraction_confidence = ?,
                user_confirmed = ?,
                matched_skill_id = ?,
                notes = ?,
                updated_at = ?
            WHERE id = ? AND job_id = ?;
            """,
            (
                new_group,
                new_sub,
                updates.get("classification", existing["classification"]),
                new_norm_key,
                new_label,
                updates["value_text"] if "value_text" in updates else existing["value_text"],
                updates["value_numeric"]
                if "value_numeric" in updates
                else existing["value_numeric"],
                updates["value_unit_or_scale"]
                if "value_unit_or_scale" in updates
                else existing["value_unit_or_scale"],
                updates["source_excerpt"]
                if "source_excerpt" in updates
                else existing["source_excerpt"],
                updates.get("source_section", existing["source_section"]),
                updates.get("extraction_confidence", existing["extraction_confidence"]),
                int(
                    updates["user_confirmed"]
                    if "user_confirmed" in updates
                    else bool(existing["user_confirmed"])
                ),
                new_skill_id,
                updates["notes"] if "notes" in updates else existing["notes"],
                now,
                req_id,
                job_id,
            ),
        )
        bundle = _fetch_requirements_bundle_in_conn(conn, job_id)
        return next(r for r in bundle.requirements if r.id == req_id)


def delete_requirement(db: DatabaseManager, job_id: int, req_id: int) -> None:
    """Delete an extracted or manual requirement without altering raw JD."""
    with db.transaction() as conn:
        cursor = conn.execute(
            "DELETE FROM job_requirements WHERE id = ? AND job_id = ?;",
            (req_id, job_id),
        )
        if cursor.rowcount == 0:
            raise NotFoundError(f"Requirement {req_id} was not found for job {job_id}.")
