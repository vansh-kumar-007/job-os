"""P8.01 Cross-Job Recurring Skill Gap Aggregator, Canonical Normalizer & Stale-Aware Snapshots."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from typing import Any

from app.core.exceptions import BadRequestError, NotFoundError
from app.core.helpers import clean_optional_str, decode_json_list, normalize_canonical_name, utc_now_iso
from app.db import DatabaseManager
from app.schemas.skill_gaps import (
    ContributingJobRef,
    GapClassification,
    GapEvidenceStatus,
    GapPriorityTier,
    IncompleteJobNotice,
    JobGapScope,
    SkillAliasMappingResponse,
    SkillAliasReviewRequest,
    SkillGapAggregateRequest,
    SkillGapItemResponse,
    SkillGapPriorityFactors,
    SkillGapRunResponse,
    SkillGapSummaryCounts,
)
from app.services import resume_intelligence_service

FORMULA_VERSION = "gap_priority_v1.0"
PRIORITY_DISCLAIMER = (
    "Deterministic demand & readiness priority index from local JD requirements and Skills Matrix; "
    "NOT an employer ATS score or hiring probability."
)

_LEVEL_INT: dict[str, int] = {
    "L0": 0,
    "L1": 1,
    "L2": 2,
    "L3": 3,
    "L4": 4,
    "L5": 5,
}

# Controlled canonical skill rules: synonym phrases ONLY when semantically identical.
# Distinct technologies (java vs javascript, c vs cpp vs csharp, react vs react_native,
# sql vs sqlite vs postgresql vs mysql, pytorch vs tensorflow) NEVER share a canonical key.
_CANONICAL_TECH_RULES: dict[str, tuple[str, str, str]] = {
    "python": ("python", "Python", "language"),
    "python3": ("python", "Python", "language"),
    "java": ("java", "Java", "language"),
    "javascript": ("javascript", "JavaScript", "language"),
    "js": ("javascript", "JavaScript", "language"),
    "typescript": ("typescript", "TypeScript", "language"),
    "ts": ("typescript", "TypeScript", "language"),
    "c": ("c", "C", "language"),
    "c++": ("cpp", "C++", "language"),
    "cpp": ("cpp", "C++", "language"),
    "c#": ("csharp", "C#", "language"),
    "csharp": ("csharp", "C#", "language"),
    "golang": ("golang", "Go", "language"),
    "go": ("golang", "Go", "language"),
    "rust": ("rust", "Rust", "language"),
    "sql": ("sql", "SQL", "database"),
    "structured query language": ("sql", "SQL", "database"),
    "postgres": ("postgresql", "PostgreSQL", "database"),
    "psql": ("postgresql", "PostgreSQL", "database"),
    "postgresql": ("postgresql", "PostgreSQL", "database"),
    "sqlite": ("sqlite", "SQLite", "database"),
    "mysql": ("mysql", "MySQL", "database"),
    "redis": ("redis", "Redis", "database"),
    "mongodb": ("mongodb", "MongoDB", "database"),
    "fastapi": ("fastapi", "FastAPI", "framework"),
    "django": ("django", "Django", "framework"),
    "flask": ("flask", "Flask", "framework"),
    "react": ("react", "React", "framework"),
    "reactjs": ("react", "React", "framework"),
    "react.js": ("react", "React", "framework"),
    "react js": ("react", "React", "framework"),
    "react native": ("react_native", "React Native", "framework"),
    "react_native": ("react_native", "React Native", "framework"),
    "next.js": ("nextjs", "Next.js", "framework"),
    "next js": ("nextjs", "Next.js", "framework"),
    "nextjs": ("nextjs", "Next.js", "framework"),
    "node.js": ("nodejs", "Node.js", "framework"),
    "node js": ("nodejs", "Node.js", "framework"),
    "nodejs": ("nodejs", "Node.js", "framework"),
    "rest": ("rest_api", "RESTful APIs", "framework"),
    "rest api": ("rest_api", "RESTful APIs", "framework"),
    "rest apis": ("rest_api", "RESTful APIs", "framework"),
    "restful api": ("rest_api", "RESTful APIs", "framework"),
    "restful apis": ("rest_api", "RESTful APIs", "framework"),
    "restful api design": ("rest_api", "RESTful APIs", "framework"),
    "rest_api": ("rest_api", "RESTful APIs", "framework"),
    "graphql": ("graphql", "GraphQL", "framework"),
    "machine learning": ("machine_learning", "Machine Learning", "ml_ai"),
    "ml": ("machine_learning", "Machine Learning", "ml_ai"),
    "machine_learning": ("machine_learning", "Machine Learning", "ml_ai"),
    "deep learning": ("deep_learning", "Deep Learning", "ml_ai"),
    "dl": ("deep_learning", "Deep Learning", "ml_ai"),
    "natural language processing": ("nlp", "Natural Language Processing", "ml_ai"),
    "nlp": ("nlp", "Natural Language Processing", "ml_ai"),
    "large language model": ("llm", "Large Language Models (LLMs)", "ml_ai"),
    "large language models": ("llm", "Large Language Models (LLMs)", "ml_ai"),
    "llm": ("llm", "Large Language Models (LLMs)", "ml_ai"),
    "llms": ("llm", "Large Language Models (LLMs)", "ml_ai"),
    "genai": ("llm", "Large Language Models (LLMs)", "ml_ai"),
    "generative ai": ("llm", "Large Language Models (LLMs)", "ml_ai"),
    "rag": ("rag", "Retrieval-Augmented Generation (RAG)", "ml_ai"),
    "retrieval augmented generation": ("rag", "Retrieval-Augmented Generation (RAG)", "ml_ai"),
    "retrieval-augmented generation": ("rag", "Retrieval-Augmented Generation (RAG)", "ml_ai"),
    "rag pipelines": ("rag", "Retrieval-Augmented Generation (RAG)", "ml_ai"),
    "vector search & rag pipelines": ("rag", "Retrieval-Augmented Generation (RAG)", "ml_ai"),
    "vector databases": ("rag", "Retrieval-Augmented Generation (RAG)", "ml_ai"),
    "pytorch": ("pytorch", "PyTorch", "ml_ai"),
    "torch": ("pytorch", "PyTorch", "ml_ai"),
    "tensorflow": ("tensorflow", "TensorFlow", "ml_ai"),
    "scikit-learn": ("scikit_learn", "Scikit-learn", "ml_ai"),
    "scikit learn": ("scikit_learn", "Scikit-learn", "ml_ai"),
    "sklearn": ("scikit_learn", "Scikit-learn", "ml_ai"),
    "pandas": ("pandas", "Pandas", "ml_ai"),
    "numpy": ("numpy", "NumPy", "ml_ai"),
    "langchain": ("langchain", "LangChain", "ml_ai"),
    "docker": ("docker", "Docker", "cloud_devops"),
    "kubernetes": ("kubernetes", "Kubernetes", "cloud_devops"),
    "k8s": ("kubernetes", "Kubernetes", "cloud_devops"),
    "ci/cd": ("ci_cd", "CI/CD", "tool"),
    "ci / cd": ("ci_cd", "CI/CD", "tool"),
    "ci cd": ("ci_cd", "CI/CD", "tool"),
    "ci_cd": ("ci_cd", "CI/CD", "tool"),
    "ci/cd pipelines": ("ci_cd", "CI/CD", "tool"),
    "ci/cd pipelines & release automation": ("ci_cd", "CI/CD", "tool"),
    "continuous integration": ("ci_cd", "CI/CD", "tool"),
    "github actions": ("ci_cd", "CI/CD", "tool"),
    "git": ("git", "Git", "tool"),
    "linux": ("linux", "Linux", "tool"),
    "aws": ("aws", "AWS", "cloud_devops"),
    "gcp": ("gcp", "Google Cloud (GCP)", "cloud_devops"),
    "azure": ("azure", "Microsoft Azure", "cloud_devops"),
    "terraform": ("terraform", "Terraform", "cloud_devops"),
    "kafka": ("kafka", "Apache Kafka", "cloud_devops"),
    "apache kafka": ("kafka", "Apache Kafka", "cloud_devops"),
    "pytest": ("pytest", "Pytest", "tool"),
    "automated unit & integration testing": ("automated_testing", "Automated Testing", "tool"),
    "automated testing": ("automated_testing", "Automated Testing", "tool"),
    "unit and integration testing": ("automated_testing", "Automated Testing", "tool"),
}

_AMBIGUOUS_SLASH_EXEMPT = frozenset({"ci/cd", "ci / cd", "ui/ux"})
_GENERIC_AMBIGUOUS_TOKENS = frozenset(
    {"cloud", "ai", "ml/ai", "ai/ml", "backend frameworks", "frontend frameworks", "databases", "devops", "other"}
)


def _slugify_key(raw: str) -> str:
    low = normalize_canonical_name(raw)
    return re.sub(r"[^a-z0-9]+", "_", low).strip("_")


def _looks_ambiguous_phrase(raw_phrase: str, norm_raw: str) -> bool:
    """Detect slash-combined or disjunctive requirement phrases without blindly auto-merging them."""
    if norm_raw in _AMBIGUOUS_SLASH_EXEMPT:
        return False
    if "/" in raw_phrase and norm_raw not in _CANONICAL_TECH_RULES:
        return True
    if re.search(r"\b(?:or|and/or)\b", norm_raw) and norm_raw not in _CANONICAL_TECH_RULES:
        return True
    if norm_raw in _GENERIC_AMBIGUOUS_TOKENS:
        return True
    return False


def _row_to_alias(row: sqlite3.Row) -> SkillAliasMappingResponse:
    return SkillAliasMappingResponse(
        id=int(row["id"]),
        raw_phrase=row["raw_phrase"],
        normalized_raw_phrase=row["normalized_raw_phrase"],
        canonical_key=row["canonical_key"],
        canonical_display=row["canonical_display"],
        linked_skill_id=row["linked_skill_id"],
        category=row["category"],
        review_status=row["review_status"],
        mapping_confidence=row["mapping_confidence"],
        source=row["source"],
        notes=row["notes"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _map_req_subcategory_to_skill_category(subcat: str) -> str:
    if subcat in {"language"}:
        return "language"
    if subcat in {"framework", "library", "backend", "frontend"}:
        return "framework"
    if subcat in {"ai_ml", "llm"}:
        return "ml_ai"
    if subcat in {"database"}:
        return "database"
    if subcat in {"cloud"}:
        return "cloud_devops"
    if subcat in {"tool"}:
        return "tool"
    if subcat in {"cs_fundamental"}:
        return "cs_fundamental"
    if subcat in {"communication"}:
        return "soft_skill"
    return "technical"


def _select_jobs_for_scope(
    conn: sqlite3.Connection,
    scope: JobGapScope,
    selected_job_ids: list[int],
    exclude_statuses: list[str],
) -> tuple[list[sqlite3.Row], dict[int, str | None], dict[int, int]]:
    """Select target jobs respecting scope, excluded application states, and application priority boosts."""
    excl_set = {s.strip().lower() for s in exclude_statuses if s.strip()}

    app_rows = conn.execute(
        """
        SELECT a.job_id, a.current_status, a.id
        FROM applications a
        JOIN (
            SELECT job_id, MAX(attempt_number) AS max_att
            FROM applications
            GROUP BY job_id
        ) m ON a.job_id = m.job_id AND a.attempt_number = m.max_att;
        """
    ).fetchall()
    latest_app_status: dict[int, str] = {
        int(r["job_id"]): str(r["current_status"]) for r in app_rows
    }

    if scope == "custom":
        clean_ids = sorted({int(jid) for jid in selected_job_ids if int(jid) > 0})
        if not clean_ids:
            return [], {}, {}
        placeholders = ",".join("?" for _ in clean_ids)
        job_rows = conn.execute(
            f"SELECT * FROM jobs WHERE id IN ({placeholders}) ORDER BY id ASC;",
            tuple(clean_ids),
        ).fetchall()
    else:
        job_rows = conn.execute("SELECT * FROM jobs ORDER BY id ASC;").fetchall()

    selected: list[sqlite3.Row] = []
    app_map: dict[int, str | None] = {}
    shortlisted_set = {"shortlisted", "preparing", "ready_to_apply"}
    applied_set = {
        "applied",
        "assessment",
        "recruiter_screening",
        "technical_interview",
        "hr_interview",
        "final_round",
        "offer",
    }

    for jr in job_rows:
        jid = int(jr["id"])
        app_st = latest_app_status.get(jid)
        is_act = bool(jr["is_active"])

        if scope == "custom":
            if app_st and app_st.lower() in excl_set and exclude_statuses:
                # Honor exclude_statuses even if provided unless caller passes exclude_statuses=[]
                continue
        elif scope == "all":
            if not is_act and "job_closed" in excl_set:
                continue
            if app_st and app_st.lower() in excl_set:
                continue
        elif scope == "active":
            if not is_act:
                continue
            if app_st and app_st.lower() in excl_set:
                continue
        elif scope == "shortlisted":
            if not is_act or app_st not in shortlisted_set:
                continue
        elif scope == "applied":
            if app_st not in applied_set:
                continue
        elif scope == "saved":
            if not is_act:
                continue
            if app_st and app_st.lower() in excl_set:
                continue

        selected.append(jr)
        app_map[jid] = app_st

    comp_rows = conn.execute(
        "SELECT id, normalized_name FROM companies;"
    ).fetchall()
    comp_by_norm = {str(r["normalized_name"]): int(r["id"]) for r in comp_rows}
    company_id_map = {
        int(jr["id"]): comp_by_norm.get(str(jr["normalized_company_name"]))
        for jr in selected
    }
    return selected, app_map, company_id_map


def _resolve_alias_in_conn(
    conn: sqlite3.Connection,
    raw_phrase: str,
    subcategory: str,
    candidate_skills_by_canon: dict[str, sqlite3.Row],
    now: str,
    *,
    write_ambiguous: bool = True,
) -> dict[str, Any]:
    """Deterministically normalize a requirement phrase, surfacing ambiguous bundles rather than conflating distinct tech."""
    clean_raw = raw_phrase.strip()
    norm_raw = normalize_canonical_name(clean_raw)
    slug = _slugify_key(clean_raw)

    # 1. Persistent user or seeded DB override takes strict precedence
    existing_alias = conn.execute(
        "SELECT * FROM skill_normalization_aliases WHERE normalized_raw_phrase = ?;",
        (norm_raw,),
    ).fetchone()
    if existing_alias is not None:
        return {
            "alias_id": int(existing_alias["id"]),
            "canonical_key": str(existing_alias["canonical_key"]),
            "display_name": str(existing_alias["canonical_display"]),
            "linked_skill_id": existing_alias["linked_skill_id"],
            "category": str(existing_alias["category"]),
            "review_status": str(existing_alias["review_status"]),
            "matched_via": f"alias:{existing_alias['source']}",
            "alias_row": existing_alias,
        }

    # 2. Ambiguous bundle / vague phrasing -> flag explicitly for manual review (persisted once on write runs)
    if _looks_ambiguous_phrase(clean_raw, norm_raw):
        amb_key = f"ambiguous_{slug or 'term'}"
        if write_ambiguous:
            conn.execute(
                """
                INSERT OR IGNORE INTO skill_normalization_aliases (
                    raw_phrase, normalized_raw_phrase, canonical_key, canonical_display,
                    linked_skill_id, category, review_status, mapping_confidence,
                    source, notes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, NULL, ?, 'needs_review', 'low', 'ambiguous_flagged',
                    'Ambiguous or multi-technology phrasing flagged for explicit candidate mapping.', ?, ?);
                """,
                (
                    clean_raw,
                    norm_raw,
                    amb_key,
                    clean_raw,
                    _map_req_subcategory_to_skill_category(subcategory),
                    now,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM skill_normalization_aliases WHERE normalized_raw_phrase = ?;",
                (norm_raw,),
            ).fetchone()
            return {
                "alias_id": int(row["id"]) if row else None,
                "canonical_key": str(row["canonical_key"]) if row else amb_key,
                "display_name": clean_raw,
                "linked_skill_id": None,
                "category": _map_req_subcategory_to_skill_category(subcategory),
                "review_status": "needs_review",
                "matched_via": "ambiguous_flagged",
                "alias_row": row,
            }
        return {
            "alias_id": None,
            "canonical_key": amb_key,
            "display_name": clean_raw,
            "linked_skill_id": None,
            "category": _map_req_subcategory_to_skill_category(subcategory),
            "review_status": "needs_review",
            "matched_via": "ambiguous_flagged",
            "alias_row": None,
        }

    # 3. Controlled canonical rule lookup (look up both lowercase raw and underscore slug)
    rule = _CANONICAL_TECH_RULES.get(norm_raw) or _CANONICAL_TECH_RULES.get(slug)
    if rule is not None:
        c_key, c_disp, c_cat = rule
        sk_row = candidate_skills_by_canon.get(c_key) or candidate_skills_by_canon.get(
            _slugify_key(c_disp)
        )
        return {
            "alias_id": None,
            "canonical_key": c_key,
            "display_name": str(sk_row["display_name"]) if sk_row is not None else c_disp,
            "linked_skill_id": int(sk_row["id"]) if sk_row is not None else None,
            "category": str(sk_row["category"]) if sk_row is not None else c_cat,
            "review_status": "confirmed",
            "matched_via": "canonical_rule",
            "alias_row": None,
        }

    # 4. Exact canonical slug match against candidate Skills Matrix (no fuzzy string guessing!)
    if slug in candidate_skills_by_canon:
        sk = candidate_skills_by_canon[slug]
        return {
            "alias_id": None,
            "canonical_key": slug,
            "display_name": str(sk["display_name"]),
            "linked_skill_id": int(sk["id"]),
            "category": str(sk["category"]),
            "review_status": "confirmed",
            "matched_via": "exact_candidate_skill",
            "alias_row": None,
        }

    # 5. Unseen standalone normalized concept
    return {
        "alias_id": None,
        "canonical_key": slug or norm_raw.replace(" ", "_"),
        "display_name": clean_raw,
        "linked_skill_id": None,
        "category": _map_req_subcategory_to_skill_category(subcategory),
        "review_status": "confirmed",
        "matched_via": "normalized_exact",
        "alias_row": None,
    }


def compute_live_source_fingerprint(
    conn: sqlite3.Connection,
    scope: JobGapScope,
    selected_job_ids: list[int],
    exclude_statuses: list[str],
) -> tuple[str, dict[str, Any]]:
    """Compute a deterministic fingerprint over jobs, requirements, extractions, skills, evidence & aliases."""
    selected_jobs, _, _ = _select_jobs_for_scope(conn, scope, selected_job_ids, exclude_statuses)
    jids = [int(j["id"]) for j in selected_jobs]
    jobs_meta = [(int(j["id"]), str(j["updated_at"]), int(j["is_active"])) for j in selected_jobs]

    req_meta: list[tuple[Any, ...]] = []
    ext_meta: list[tuple[Any, ...]] = []
    if jids:
        ph = ",".join("?" for _ in jids)
        req_meta = [
            tuple(r)
            for r in conn.execute(
                f"SELECT id, job_id, classification, normalized_key, user_confirmed, updated_at FROM job_requirements WHERE job_id IN ({ph}) ORDER BY id ASC;",
                tuple(jids),
            ).fetchall()
        ]
        ext_meta = [
            tuple(r)
            for r in conn.execute(
                f"SELECT id, job_id, jd_sha256, created_at FROM jd_extraction_runs WHERE job_id IN ({ph}) ORDER BY id ASC;",
                tuple(jids),
            ).fetchall()
        ]

    skills_meta = [
        tuple(r)
        for r in conn.execute(
            "SELECT id, canonical_name, proficiency_level, is_core_target_skill, updated_at FROM skills ORDER BY id ASC;"
        ).fetchall()
    ]
    ev_meta = [
        tuple(r)
        for r in conn.execute(
            "SELECT id, skill_id, verification_status, updated_at FROM skill_evidence ORDER BY id ASC;"
        ).fetchall()
    ]
    alias_meta = [
        tuple(r)
        for r in conn.execute(
            "SELECT id, normalized_raw_phrase, canonical_key, review_status, linked_skill_id, updated_at FROM skill_normalization_aliases ORDER BY id ASC;"
        ).fetchall()
    ]
    snap_meta = [
        tuple(r)
        for r in conn.execute(
            "SELECT id, repository_id, created_at FROM project_analysis_snapshots ORDER BY id ASC;"
        ).fetchall()
    ]
    psl_meta = [
        tuple(r)
        for r in conn.execute(
            "SELECT id, repository_id, skill_id, canonical_name, user_confirmed, updated_at FROM project_skill_links ORDER BY id ASC;"
        ).fetchall()
    ]

    payload = {
        "scope": scope,
        "jobs": jobs_meta,
        "reqs": req_meta,
        "exts": ext_meta,
        "skills": skills_meta,
        "evidence": ev_meta,
        "aliases": alias_meta,
        "snapshots": snap_meta,
        "project_skills": psl_meta,
    }
    fp = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    counts_meta = {
        "eligible_pool_size": len(jids),
        "requirements_count": len(req_meta),
        "skills_count": len(skills_meta),
        "verified_ev_count": sum(1 for e in ev_meta if e[2] == "verified"),
    }
    return fp, counts_meta


def _inspect_candidate_skill_state(
    conn: sqlite3.Connection,
    canonical_key: str,
    matched_skill: sqlite3.Row | None,
    candidate_skills_by_canon: dict[str, sqlite3.Row],
) -> tuple[str | None, GapEvidenceStatus, list[dict[str, Any]]]:
    """Evaluate proficiency & verified proof strictly without inferring from repo names or transferable tech."""
    refs: list[dict[str, Any]] = []
    if matched_skill is not None:
        sid = int(matched_skill["id"])
        prof = str(matched_skill["proficiency_level"])

        ev_rows = conn.execute(
            "SELECT * FROM skill_evidence WHERE skill_id = ? ORDER BY id DESC;",
            (sid,),
        ).fetchall()
        verified_ev = [e for e in ev_rows if e["verification_status"] == "verified"]
        declared_ev = [e for e in ev_rows if e["verification_status"] == "user_declared"]

        for e in ev_rows:
            refs.append(
                {
                    "ref_type": "skill_evidence",
                    "id": int(e["id"]),
                    "evidence_type": e["evidence_type"],
                    "title": e["title"],
                    "verification_status": e["verification_status"],
                    "url_or_path": e["reference_url_or_path"],
                }
            )

        # Confirmed analyzed GitHub project code links ONLY where project_analysis_snapshots exists!
        proj_links = conn.execute(
            """
            SELECT psl.*, r.name AS repo_name, r.html_url
            FROM project_skill_links psl
            JOIN github_repositories r ON r.id = psl.repository_id
            JOIN project_analysis_snapshots pas ON pas.repository_id = r.id
            WHERE (psl.skill_id = ? OR LOWER(psl.canonical_name) = ?)
              AND psl.user_confirmed = 1
            GROUP BY psl.id;
            """,
            (sid, canonical_key.lower()),
        ).fetchall()
        for pl in proj_links:
            refs.append(
                {
                    "ref_type": "analyzed_project_skill",
                    "id": int(pl["id"]),
                    "title": f"{pl['repo_name']}: {pl['evidence_excerpt']}",
                    "verification_status": "verified",
                    "url_or_path": pl["html_url"],
                }
            )

        if verified_ev or proj_links:
            return prof, "verified", refs
        if declared_ev:
            return prof, "user_declared", refs
        if ev_rows:
            return prof, "unverified", refs
        return prof, "none", refs

    # Skill missing: check whether verified transferable siblings exist (documented clearly, never counted as direct!)
    siblings = resume_intelligence_service._TRANSFERABLE_TECH_MAP.get(canonical_key, ())
    found_sibs: list[str] = []
    for sib in siblings:
        sib_row = candidate_skills_by_canon.get(sib)
        if sib_row is not None and _LEVEL_INT.get(str(sib_row["proficiency_level"]), 0) >= 2:
            found_sibs.append(f"{sib_row['display_name']} ({sib_row['proficiency_level']})")
            refs.append(
                {
                    "ref_type": "transferable_sibling_only",
                    "id": int(sib_row["id"]),
                    "title": f"Transferable sibling only: {sib_row['display_name']} ({sib_row['proficiency_level']}) — does not satisfy direct {canonical_key}.",
                    "verification_status": "transferable",
                }
            )
    if found_sibs:
        return None, "transferable_only", refs
    return None, "none", refs


def _row_to_gap_item(row: sqlite3.Row) -> SkillGapItemResponse:
    try:
        fb = json.loads(row["factor_breakdown_json"] or "{}")
    except json.JSONDecodeError:
        fb = {}
    factors = SkillGapPriorityFactors(
        formula_version=str(fb.get("formula_version") or FORMULA_VERSION),
        is_ats_score=False,
        disclaimer=str(fb.get("disclaimer") or PRIORITY_DISCLAIMER),
        frequency_pts=float(fb.get("frequency_pts") or 0.0),
        criticality_pts=float(fb.get("criticality_pts") or 0.0),
        severity_pts=float(fb.get("severity_pts") or 0.0),
        boost_pts=float(fb.get("boost_pts") or 0.0),
        total_score=float(fb.get("total_score") or row["priority_score"]),
    )
    return SkillGapItemResponse(
        id=int(row["id"]),
        gap_run_id=int(row["gap_run_id"]),
        canonical_key=row["canonical_key"],
        display_name=row["display_name"],
        category=row["category"],
        matched_skill_id=row["matched_skill_id"],
        candidate_proficiency=row["candidate_proficiency"],
        evidence_status=row["evidence_status"],
        gap_classification=row["gap_classification"],
        matching_jobs_count=int(row["matching_jobs_count"]),
        job_share_pct=float(row["job_share_pct"]),
        mandatory_jobs_count=int(row["mandatory_jobs_count"]),
        preferred_jobs_count=int(row["preferred_jobs_count"]),
        optional_jobs_count=int(row["optional_jobs_count"]),
        needs_review_jobs_count=int(row["needs_review_jobs_count"]),
        expected_level=row["expected_level"],
        priority_score=float(row["priority_score"]),
        priority_tier=row["priority_tier"],
        priority_explanation=row["priority_explanation"],
        factor_breakdown=factors,
        aliases_found=decode_json_list(row["aliases_found_json"]),
        contributing_jobs=[
            ContributingJobRef(**j) for j in json.loads(row["contributing_jobs_json"] or "[]")
        ],
        evidence_refs=json.loads(row["evidence_refs_json"] or "[]"),
    )


def _hydrate_gap_run(
    conn: sqlite3.Connection,
    run_row: sqlite3.Row,
    *,
    is_stale: bool = False,
    stale_reasons: list[str] | None = None,
) -> SkillGapRunResponse:
    run_id = int(run_row["id"])
    item_rows = conn.execute(
        """
        SELECT * FROM skill_gap_items
        WHERE gap_run_id = ?
        ORDER BY priority_score DESC, matching_jobs_count DESC, display_name ASC;
        """,
        (run_id,),
    ).fetchall()
    items = [_row_to_gap_item(r) for r in item_rows]

    alias_rows = conn.execute(
        "SELECT * FROM skill_normalization_aliases WHERE review_status = 'needs_review' ORDER BY id DESC;"
    ).fetchall()

    summary_raw = json.loads(run_row["summary_json"] or "{}")
    summary = SkillGapSummaryCounts(
        total_skills=int(summary_raw.get("total_skills", len(items))),
        critical_or_high=int(
            summary_raw.get(
                "critical_or_high",
                sum(1 for it in items if it.priority_tier in {"critical", "high"}),
            )
        ),
        missing_skills=int(
            summary_raw.get(
                "missing_skills",
                sum(1 for it in items if it.gap_classification == "missing_skill"),
            )
        ),
        insufficient_proficiency=int(
            summary_raw.get(
                "insufficient_proficiency",
                sum(1 for it in items if it.gap_classification == "insufficient_proficiency"),
            )
        ),
        insufficient_evidence=int(
            summary_raw.get(
                "insufficient_evidence",
                sum(1 for it in items if it.gap_classification == "insufficient_evidence"),
            )
        ),
        already_demonstrated=int(
            summary_raw.get(
                "already_demonstrated",
                sum(1 for it in items if it.gap_classification == "already_demonstrated"),
            )
        ),
        needs_review=int(
            summary_raw.get(
                "needs_review",
                sum(
                    1
                    for it in items
                    if it.gap_classification in {"needs_mapping_review", "needs_requirement_review"}
                ),
            )
        ),
    )

    incomplete = [
        IncompleteJobNotice(**entry)
        for entry in json.loads(run_row["incomplete_jobs_json"] or "[]")
    ]

    return SkillGapRunResponse(
        id=run_id,
        agent_run_id=run_row["agent_run_id"],
        job_scope=run_row["job_scope"],
        selected_job_ids=json.loads(run_row["selected_job_ids_json"] or "[]"),
        excluded_statuses=json.loads(run_row["excluded_statuses_json"] or "[]"),
        formula_version=run_row["formula_version"],
        total_jobs_considered=int(run_row["total_jobs_considered"]),
        eligible_jobs_count=int(run_row["eligible_jobs_count"]),
        incomplete_jobs_count=int(run_row["incomplete_jobs_count"]),
        incomplete_jobs=incomplete,
        source_fingerprint=run_row["source_fingerprint"],
        is_stale=is_stale,
        stale_reasons=stale_reasons or [],
        summary=summary,
        items=items,
        aliases_needing_review=[_row_to_alias(a) for a in alias_rows],
        created_at=run_row["created_at"],
    )


def aggregate_cross_job_skill_gaps(
    db: DatabaseManager,
    payload: SkillGapAggregateRequest | None = None,
    *,
    agent_run_id: int | None = None,
) -> SkillGapRunResponse:
    """Compute and persist a deterministic cross-job recurring skill gap analysis run."""
    req = payload or SkillGapAggregateRequest()
    now = utc_now_iso()

    with db.transaction() as conn:
        selected_jobs, app_status_map, comp_id_map = _select_jobs_for_scope(
            conn, req.job_scope, req.selected_job_ids, req.exclude_statuses
        )

        # Build canonical index over candidate's current Skills Matrix
        cand_rows = conn.execute("SELECT * FROM skills ORDER BY id ASC;").fetchall()
        cand_by_canon: dict[str, sqlite3.Row] = {}
        for sr in cand_rows:
            c_norm = _slugify_key(str(sr["canonical_name"]))
            cand_by_canon[c_norm] = sr
            # Also map canonical rule targets if candidate stored a known synonym
            rule = _CANONICAL_TECH_RULES.get(normalize_canonical_name(str(sr["canonical_name"])))
            if rule is not None and rule[0] not in cand_by_canon:
                cand_by_canon[rule[0]] = sr

        incomplete_jobs: list[IncompleteJobNotice] = []
        eligible_jobs: list[sqlite3.Row] = []

        # Track per-canonical-key per-job deduplicated contributions
        # canon_key -> {job_id -> {...}}
        agg_map: dict[str, dict[str, Any]] = {}

        for jr in selected_jobs:
            jid = int(jr["id"])
            ext_run = conn.execute(
                "SELECT * FROM jd_extraction_runs WHERE job_id = ? ORDER BY id DESC LIMIT 1;",
                (jid,),
            ).fetchone()
            tech_reqs = conn.execute(
                """
                SELECT r.*, m.match_classification AS ev_class
                FROM job_requirements r
                LEFT JOIN jd_requirement_evidence_maps m ON m.requirement_id = r.id AND m.is_primary = 1
                WHERE r.job_id = ?
                  AND (r.category_group = 'technical' OR r.subcategory = 'certification')
                ORDER BY
                    CASE r.classification WHEN 'mandatory' THEN 0 WHEN 'needs_review' THEN 1 WHEN 'preferred' THEN 2 ELSE 3 END,
                    r.id ASC;
                """,
                (jid,),
            ).fetchall()

            if not tech_reqs:
                incomplete_jobs.append(
                    IncompleteJobNotice(
                        job_id=jid,
                        title=str(jr["title"]),
                        company_name=str(jr["company_name"]),
                        reason="No extracted technical requirements available yet; run Requirement Extraction or P7.02 Resume Intelligence first.",
                        jd_stale=False,
                    )
                )
                continue

            live_jd_sha = hashlib.sha256(str(jr["jd_raw_text"] or "").encode("utf-8")).hexdigest()
            if ext_run is not None and str(ext_run["jd_sha256"]) != live_jd_sha:
                incomplete_jobs.append(
                    IncompleteJobNotice(
                        job_id=jid,
                        title=str(jr["title"]),
                        company_name=str(jr["company_name"]),
                        reason="Raw JD text changed after latest extraction run; re-run JD requirement extraction for up-to-date mapping.",
                        jd_stale=True,
                    )
                )

            eligible_jobs.append(jr)

            # Deduplicate identical canonical skills appearing multiple times in the SAME job!
            per_job_best: dict[str, dict[str, Any]] = {}
            rank_cls = {"mandatory": 0, "needs_review": 1, "preferred": 2, "optional": 3}

            for r in tech_reqs:
                raw_label = str(r["display_label"]).strip()
                if not raw_label:
                    continue
                resolved = _resolve_alias_in_conn(
                    conn, raw_label, str(r["subcategory"]), cand_by_canon, now
                )
                if resolved["review_status"] == "rejected":
                    # User explicitly rejected proposed alias; preserve distinct literal slug cleanly
                    c_key = _slugify_key(raw_label) or resolved["canonical_key"]
                    c_disp = raw_label
                    rev_stat = "confirmed"
                else:
                    c_key = resolved["canonical_key"]
                    c_disp = resolved["display_name"]
                    rev_stat = resolved["review_status"]

                cls = str(r["classification"])
                cur = per_job_best.get(c_key)
                if cur is None:
                    per_job_best[c_key] = {
                        "canonical_key": c_key,
                        "display_name": c_disp,
                        "category": resolved["category"],
                        "linked_skill_id": resolved["linked_skill_id"],
                        "review_status": rev_stat,
                        "matched_via": resolved["matched_via"],
                        "classification": cls,
                        "requirement_id": int(r["id"]),
                        "jd_extraction_run_id": int(ext_run["id"]) if ext_run is not None else None,
                        "raw_wording": raw_label,
                        "aliases_in_job": [raw_label],
                        "source_section": str(r["source_section"]),
                        "extraction_confidence": str(r["extraction_confidence"]),
                        "evidence_classification": r["ev_class"],
                        "user_confirmed": bool(r["user_confirmed"]),
                    }
                else:
                    if raw_label not in cur["aliases_in_job"]:
                        cur["aliases_in_job"].append(raw_label)
                    if rank_cls.get(cls, 9) < rank_cls.get(cur["classification"], 9):
                        cur["classification"] = cls
                        cur["requirement_id"] = int(r["id"])
                        cur["raw_wording"] = raw_label
                    cur["user_confirmed"] = cur["user_confirmed"] or bool(r["user_confirmed"])

            for c_key, job_entry in per_job_best.items():
                bucket = agg_map.setdefault(
                    c_key,
                    {
                        "canonical_key": c_key,
                        "display_name": job_entry["display_name"],
                        "category": job_entry["category"],
                        "linked_skill_id": job_entry["linked_skill_id"],
                        "needs_mapping_review": False,
                        "jobs": [],
                        "aliases": [],
                        "all_user_confirmed": True,
                    },
                )
                if job_entry["review_status"] == "needs_review":
                    bucket["needs_mapping_review"] = True
                if job_entry["linked_skill_id"] and not bucket["linked_skill_id"]:
                    bucket["linked_skill_id"] = job_entry["linked_skill_id"]
                for al in job_entry["aliases_in_job"]:
                    if al not in bucket["aliases"]:
                        bucket["aliases"].append(al)
                bucket["jobs"].append(
                    ContributingJobRef(
                        job_id=jid,
                        title=str(jr["title"]),
                        company_name=str(jr["company_name"]),
                        company_id=comp_id_map.get(jid),
                        application_status=app_status_map.get(jid),
                        classification=job_entry["classification"],
                        requirement_id=job_entry["requirement_id"],
                        jd_extraction_run_id=job_entry["jd_extraction_run_id"],
                        raw_wording=job_entry["raw_wording"],
                        aliases_in_job=job_entry["aliases_in_job"],
                        source_section=job_entry["source_section"],
                        extraction_confidence=job_entry["extraction_confidence"],
                        evidence_classification=job_entry["evidence_classification"],
                        matched_via=job_entry["matched_via"],
                    )
                )

        eligible_cnt = len(eligible_jobs)
        source_fp, _ = compute_live_source_fingerprint(
            conn, req.job_scope, req.selected_job_ids, req.exclude_statuses
        )

        # Evaluate each normalized skill bucket & calculate deterministic explainable priority
        computed_items: list[dict[str, Any]] = []
        cls_crit = {"mandatory": 1.0, "needs_review": 0.65, "preferred": 0.45, "optional": 0.2}

        for c_key, bucket in agg_map.items():
            jobs_list: list[ContributingJobRef] = bucket["jobs"]
            n_jobs = len(jobs_list)
            share_pct = round((n_jobs / max(eligible_cnt, 1)) * 100.0, 1)
            m_cnt = sum(1 for j in jobs_list if j.classification == "mandatory")
            p_cnt = sum(1 for j in jobs_list if j.classification == "preferred")
            o_cnt = sum(1 for j in jobs_list if j.classification == "optional")
            nr_cnt = sum(1 for j in jobs_list if j.classification == "needs_review")

            matched_skill = None
            if bucket["linked_skill_id"] is not None:
                matched_skill = conn.execute(
                    "SELECT * FROM skills WHERE id = ?;", (bucket["linked_skill_id"],)
                ).fetchone()
            if matched_skill is None:
                matched_skill = cand_by_canon.get(c_key)

            cand_prof, ev_status, ev_refs = _inspect_candidate_skill_state(
                conn, c_key, matched_skill, cand_by_canon
            )
            level_num = _LEVEL_INT.get(cand_prof or "", 0)
            expected_num = 3 if m_cnt > 0 else 2
            expected_label = f"L{expected_num}"

            if bucket["needs_mapping_review"]:
                gap_class: GapClassification = "needs_mapping_review"
            elif nr_cnt == n_jobs:
                gap_class = "needs_requirement_review"
            elif matched_skill is None:
                gap_class = "missing_skill"
            elif level_num >= expected_num and ev_status == "verified":
                gap_class = "already_demonstrated"
            elif level_num >= expected_num and ev_status != "verified":
                gap_class = "insufficient_evidence"
            else:
                gap_class = "insufficient_proficiency"

            # Explainable priority formula (`gap_priority_v1.0`, NOT an ATS score)
            freq_pts = round(min(40.0, (n_jobs / max(eligible_cnt, 1)) * 40.0), 2)
            mean_crit = sum(cls_crit.get(j.classification, 0.3) for j in jobs_list) / max(n_jobs, 1)
            crit_pts = round(mean_crit * 30.0, 2)

            if gap_class == "already_demonstrated":
                sev_pts = 0.0
                boost_pts = 0.0
                total_score = 0.0
                tier: GapPriorityTier = "none"
            else:
                if gap_class == "missing_skill":
                    sev_pts = 25.0
                elif gap_class == "insufficient_proficiency":
                    raw_gap_ratio = max(0.0, (expected_num - level_num) / max(expected_num, 1))
                    sev_pts = round(max(8.0, min(22.0, raw_gap_ratio * 22.0)), 2)
                elif gap_class == "insufficient_evidence":
                    sev_pts = 12.0
                else:
                    sev_pts = 10.0

                is_core = bool(matched_skill is not None and matched_skill["is_core_target_skill"])
                has_active_app = any(
                    j.application_status in {"shortlisted", "preparing", "ready_to_apply", "applied", "assessment", "technical_interview"}
                    for j in jobs_list
                )
                boost_pts = round(min(5.0, (3.0 if is_core else 0.0) + (2.0 if has_active_app else 0.0)), 2)
                total_score = round(min(100.0, freq_pts + crit_pts + sev_pts + boost_pts), 2)
                if total_score >= 70.0:
                    tier = "critical"
                elif total_score >= 50.0:
                    tier = "high"
                elif total_score >= 30.0:
                    tier = "medium"
                else:
                    tier = "low"

            explanation = (
                f"Appears in {n_jobs}/{max(eligible_cnt, 1)} eligible jobs ({share_pct:.1f}%): "
                f"{m_cnt} mandatory, {p_cnt} preferred, {nr_cnt} needs-review. "
                f"Candidate: {cand_prof or 'None in Skills Matrix'} (evidence={ev_status}, target>={expected_label}) -> "
                f"{gap_class.replace('_', ' ')}. "
                f"Score {total_score:.1f}/100 = freq {freq_pts:.1f} + crit {crit_pts:.1f} + severity {sev_pts:.1f} + boost {boost_pts:.1f}."
            )
            factors = SkillGapPriorityFactors(
                formula_version=FORMULA_VERSION,
                is_ats_score=False,
                disclaimer=PRIORITY_DISCLAIMER,
                frequency_pts=freq_pts if gap_class != "already_demonstrated" else 0.0,
                criticality_pts=crit_pts if gap_class != "already_demonstrated" else 0.0,
                severity_pts=sev_pts,
                boost_pts=boost_pts,
                total_score=total_score,
            )

            computed_items.append(
                {
                    "canonical_key": c_key,
                    "display_name": bucket["display_name"],
                    "category": bucket["category"],
                    "matched_skill_id": int(matched_skill["id"]) if matched_skill is not None else None,
                    "candidate_proficiency": cand_prof,
                    "evidence_status": ev_status,
                    "gap_classification": gap_class,
                    "matching_jobs_count": n_jobs,
                    "job_share_pct": share_pct,
                    "mandatory_jobs_count": m_cnt,
                    "preferred_jobs_count": p_cnt,
                    "optional_jobs_count": o_cnt,
                    "needs_review_jobs_count": nr_cnt,
                    "expected_level": expected_label,
                    "priority_score": total_score,
                    "priority_tier": tier,
                    "priority_explanation": explanation,
                    "factor_breakdown": factors.model_dump(),
                    "aliases_found": bucket["aliases"],
                    "contributing_jobs": [j.model_dump() for j in jobs_list],
                    "evidence_refs": ev_refs,
                }
            )

        computed_items.sort(key=lambda x: (-x["priority_score"], -x["matching_jobs_count"], x["display_name"]))

        summary_counts = {
            "total_skills": len(computed_items),
            "critical_or_high": sum(1 for i in computed_items if i["priority_tier"] in {"critical", "high"}),
            "missing_skills": sum(1 for i in computed_items if i["gap_classification"] == "missing_skill"),
            "insufficient_proficiency": sum(1 for i in computed_items if i["gap_classification"] == "insufficient_proficiency"),
            "insufficient_evidence": sum(1 for i in computed_items if i["gap_classification"] == "insufficient_evidence"),
            "already_demonstrated": sum(1 for i in computed_items if i["gap_classification"] == "already_demonstrated"),
            "needs_review": sum(1 for i in computed_items if i["gap_classification"] in {"needs_mapping_review", "needs_requirement_review"}),
        }

        cur = conn.execute(
            """
            INSERT INTO skill_gap_aggregation_runs (
                agent_run_id, job_scope, selected_job_ids_json, excluded_statuses_json,
                formula_version, total_jobs_considered, eligible_jobs_count,
                incomplete_jobs_count, incomplete_jobs_json, source_fingerprint,
                summary_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                agent_run_id,
                req.job_scope,
                json.dumps(req.selected_job_ids),
                json.dumps(req.exclude_statuses),
                FORMULA_VERSION,
                len(selected_jobs),
                eligible_cnt,
                len(incomplete_jobs),
                json.dumps([inc.model_dump() for inc in incomplete_jobs]),
                source_fp,
                json.dumps(summary_counts),
                now,
            ),
        )
        run_id = int(cur.lastrowid)

        for item in computed_items:
            conn.execute(
                """
                INSERT INTO skill_gap_items (
                    gap_run_id, canonical_key, display_name, category, matched_skill_id,
                    candidate_proficiency, evidence_status, gap_classification,
                    matching_jobs_count, job_share_pct, mandatory_jobs_count,
                    preferred_jobs_count, optional_jobs_count, needs_review_jobs_count,
                    expected_level, priority_score, priority_tier, priority_explanation,
                    factor_breakdown_json, aliases_found_json, contributing_jobs_json,
                    evidence_refs_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    run_id,
                    item["canonical_key"],
                    item["display_name"],
                    item["category"],
                    item["matched_skill_id"],
                    item["candidate_proficiency"],
                    item["evidence_status"],
                    item["gap_classification"],
                    item["matching_jobs_count"],
                    item["job_share_pct"],
                    item["mandatory_jobs_count"],
                    item["preferred_jobs_count"],
                    item["optional_jobs_count"],
                    item["needs_review_jobs_count"],
                    item["expected_level"],
                    item["priority_score"],
                    item["priority_tier"],
                    item["priority_explanation"],
                    json.dumps(item["factor_breakdown"]),
                    json.dumps(item["aliases_found"]),
                    json.dumps(item["contributing_jobs"]),
                    json.dumps(item["evidence_refs"]),
                ),
            )

        run_row = conn.execute(
            "SELECT * FROM skill_gap_aggregation_runs WHERE id = ?;", (run_id,)
        ).fetchone()
        return _hydrate_gap_run(conn, run_row, is_stale=False, stale_reasons=[])


def get_latest_skill_gap_run(
    db: DatabaseManager,
    *,
    job_scope: JobGapScope | None = None,
) -> SkillGapRunResponse | None:
    """Return latest aggregation snapshot alongside live staleness status check."""
    with db.connection() as conn:
        if job_scope:
            run_row = conn.execute(
                "SELECT * FROM skill_gap_aggregation_runs WHERE job_scope = ? ORDER BY id DESC LIMIT 1;",
                (job_scope,),
            ).fetchone()
        else:
            run_row = conn.execute(
                "SELECT * FROM skill_gap_aggregation_runs ORDER BY id DESC LIMIT 1;"
            ).fetchone()
        if run_row is None:
            return None

        saved_scope: JobGapScope = run_row["job_scope"]
        sel_ids = json.loads(run_row["selected_job_ids_json"] or "[]")
        excl = json.loads(run_row["excluded_statuses_json"] or "[]")
        live_fp, _ = compute_live_source_fingerprint(conn, saved_scope, sel_ids, excl)
        is_stale = live_fp != str(run_row["source_fingerprint"])
        reasons = (
            [
                "Underlying jobs, JD requirements, candidate skills/evidence, or alias mappings changed after this snapshot was calculated. Click 'Recalculate Gaps' to refresh."
            ]
            if is_stale
            else []
        )
        return _hydrate_gap_run(conn, run_row, is_stale=is_stale, stale_reasons=reasons)


def get_skill_gap_item_detail(db: DatabaseManager, gap_item_id: int) -> SkillGapItemResponse:
    with db.connection() as conn:
        row = conn.execute(
            "SELECT * FROM skill_gap_items WHERE id = ?;", (gap_item_id,)
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Skill gap item {gap_item_id} was not found.")
        return _row_to_gap_item(row)


def list_skill_aliases(
    db: DatabaseManager, *, review_status: str | None = None
) -> list[SkillAliasMappingResponse]:
    with db.connection() as conn:
        if review_status:
            rows = conn.execute(
                "SELECT * FROM skill_normalization_aliases WHERE review_status = ? ORDER BY updated_at DESC, id DESC;",
                (review_status,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM skill_normalization_aliases ORDER BY CASE review_status WHEN 'needs_review' THEN 0 WHEN 'confirmed' THEN 1 ELSE 2 END, id DESC;"
            ).fetchall()
        return [_row_to_alias(r) for r in rows]


def review_skill_alias(
    db: DatabaseManager, payload: SkillAliasReviewRequest
) -> SkillAliasMappingResponse:
    """Persist explicit candidate confirmation, re-mapping, or rejection of a skill alias permanently."""
    raw_clean = payload.raw_phrase.strip()
    norm_raw = normalize_canonical_name(raw_clean)
    canon_key = _slugify_key(payload.canonical_key)
    canon_disp = payload.canonical_display.strip()
    now = utc_now_iso()

    if not norm_raw or not canon_key or not canon_disp:
        raise BadRequestError("Valid raw_phrase, canonical_key, and canonical_display are required.")

    with db.transaction() as conn:
        if payload.linked_skill_id is not None:
            sk = conn.execute(
                "SELECT id FROM skills WHERE id = ?;", (payload.linked_skill_id,)
            ).fetchone()
            if sk is None:
                raise NotFoundError(f"Skill {payload.linked_skill_id} was not found.")

        source_val = "user_confirmed" if payload.review_status == "confirmed" else "user_corrected"
        conf_val = "manual"
        existing = conn.execute(
            "SELECT id FROM skill_normalization_aliases WHERE normalized_raw_phrase = ?;",
            (norm_raw,),
        ).fetchone()
        if existing is not None:
            conn.execute(
                """
                UPDATE skill_normalization_aliases
                SET raw_phrase = ?,
                    canonical_key = ?,
                    canonical_display = ?,
                    linked_skill_id = ?,
                    category = ?,
                    review_status = ?,
                    mapping_confidence = ?,
                    source = ?,
                    notes = ?,
                    updated_at = ?
                WHERE id = ?;
                """,
                (
                    raw_clean,
                    canon_key,
                    canon_disp,
                    payload.linked_skill_id,
                    payload.category.strip(),
                    payload.review_status,
                    conf_val,
                    source_val,
                    clean_optional_str(payload.notes),
                    now,
                    existing["id"],
                ),
            )
            alias_id = int(existing["id"])
        else:
            cur = conn.execute(
                """
                INSERT INTO skill_normalization_aliases (
                    raw_phrase, normalized_raw_phrase, canonical_key, canonical_display,
                    linked_skill_id, category, review_status, mapping_confidence,
                    source, notes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    raw_clean,
                    norm_raw,
                    canon_key,
                    canon_disp,
                    payload.linked_skill_id,
                    payload.category.strip(),
                    payload.review_status,
                    conf_val,
                    source_val,
                    clean_optional_str(payload.notes),
                    now,
                    now,
                ),
            )
            alias_id = int(cur.lastrowid)
        row = conn.execute(
            "SELECT * FROM skill_normalization_aliases WHERE id = ?;", (alias_id,)
        ).fetchone()
        return _row_to_alias(row)
