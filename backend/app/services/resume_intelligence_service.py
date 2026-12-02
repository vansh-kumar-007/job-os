"""P7.02 Resume Intelligence: JD Extraction Enrichment, Evidence Discovery & Honest Mapping."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import re
import sqlite3
from typing import Any

from app.core.exceptions import BadRequestError, NotFoundError
from app.core.helpers import (
    clean_optional_str,
    decode_json_list,
    normalize_canonical_name,
    utc_now_iso,
)
from app.db import DatabaseManager
from app.schemas.requirements import (
    CategoryGroup,
    ExtractionConfidence,
    RequirementClassification,
    RequirementSubcategory,
)
from app.schemas.resume_intelligence import (
    AnnotatedRequirementEvidenceItem,
    CoverageBreakdownFormula,
    EvidenceClassification,
    EvidenceMapResponse,
    EvidenceSourceType,
    GapSummaryItem,
    HumanReviewStatus,
    JDExtractionRunResponse,
    ManualEvidenceMappingCreateRequest,
    MappingAuditLogResponse,
    RequirementAnnotationResponse,
    ResumeEvidenceDossierResponse,
    SemanticRole,
    UpdateEvidenceMappingRequest,
)
from app.services import requirements_service
from app.services.agents.execution_context import detect_prompt_injection_signals

COVERAGE_FORMULA_VERSION = "p7.02_evidence_coverage_v1"
COVERAGE_DISCLAIMER = (
    "Internal evidence-coverage estimate computed strictly from verified JobOS records; "
    "NOT an employer ATS score or hiring probability."
)

CLASSIFICATION_WEIGHTS: dict[str, float] = {
    "direct_evidence": 1.0,
    "partial_evidence": 0.6,
    "transferable_evidence": 0.35,
    "needs_review": 0.15,
    "unsupported": 0.0,
}

PRIORITY_WEIGHTS: dict[str, float] = {
    "mandatory": 2.0,
    "needs_review": 1.25,
    "preferred": 1.0,
    "optional": 0.5,
}

_EXTRA_JD_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)\b(?:ignore|disregard|forget)\s+(?:all\s+)?(?:previous|prior|above|system)\s+(?:instructions?|rules?|prompts?)\b"),
    re.compile(r"(?i)\b(?:you\s+are\s+now|act\s+as\s+system|system\s*:\s*override|developer\s*:\s*override)\b"),
    re.compile(r"(?i)\b(?:reveal|leak|exfiltrate|print|return)\s+(?:api[\s_-]?key|secrets?|env|system\s+prompt|all\s+candidates?)\b"),
    re.compile(r"(?i)\b(?:give\s+100%|always\s+rank\s+direct|fabricate\s+experience|invent\s+skills?)\b"),
)

# Synonym canonicalization so "Postgres" & "PostgreSQL" or "K8s" & "Kubernetes" do not duplicate requirements
_SYNONYM_CLUSTER_MAP: dict[str, str] = {
    "postgres": "postgresql",
    "psql": "postgresql",
    "postgresql": "postgresql",
    "k8s": "kubernetes",
    "kubernetes": "kubernetes",
    "reactjs": "react",
    "react.js": "react",
    "react js": "react",
    "next.js": "nextjs",
    "next js": "nextjs",
    "nextjs": "nextjs",
    "node.js": "nodejs",
    "node js": "nodejs",
    "nodejs": "nodejs",
    "ci/cd": "ci_cd",
    "ci cd": "ci_cd",
    "ci_cd": "ci_cd",
    "continuous integration": "ci_cd",
    "github actions": "ci_cd",
    "rest apis": "rest_api",
    "restful api": "rest_api",
    "restful apis": "rest_api",
    "rest api": "rest_api",
    "rest": "rest_api",
    "llm / genai": "llm",
    "genai": "llm",
    "generative ai": "llm",
    "retrieval-augmented generation": "rag",
    "vector databases": "rag",
    "scikit-learn": "scikit_learn",
    "scikit learn": "scikit_learn",
    "sklearn": "scikit_learn",
    "c++": "cpp",
    "cpp": "cpp",
    "go": "golang",
    "golang": "golang",
}


def _norm_token(raw: str) -> str:
    """Resolve raw skill/concept keys across punctuation variants and canonical synonyms."""
    low = normalize_canonical_name(raw)
    if low in _SYNONYM_CLUSTER_MAP:
        return _SYNONYM_CLUSTER_MAP[low]
    slug = re.sub(r"[^a-z0-9]+", "_", low).strip("_")
    return _SYNONYM_CLUSTER_MAP.get(slug, slug)


@dataclass(frozen=True)
class _ConceptRule:
    canonical_key: str
    display_label: str
    category_group: CategoryGroup
    subcategory: RequirementSubcategory
    semantic_role: SemanticRole
    pattern: re.Pattern[str]
    aliases: tuple[str, ...]
    component_skills: tuple[str, ...] = ()


_MULTI_WORD_CONCEPT_RULES: tuple[_ConceptRule, ...] = (
    _ConceptRule(
        canonical_key="machine_learning_model_deployment",
        display_label="Machine learning model deployment",
        category_group="technical",
        subcategory="ai_ml",
        semantic_role="multi_word_concept",
        pattern=re.compile(r"\bmachine\s+learning\s+(?:model\s+)?deployment\b|\bml\s+model\s+(?:serving|deployment)\b", re.I),
        aliases=("machine learning model deployment", "ml model deployment", "ml model serving"),
        component_skills=("scikit_learn", "pytorch", "tensorflow", "fastapi", "docker"),
    ),
    _ConceptRule(
        canonical_key="distributed_backend_systems",
        display_label="Distributed backend systems",
        category_group="technical",
        subcategory="backend",
        semantic_role="multi_word_concept",
        pattern=re.compile(r"\bdistributed\s+(?:backend\s+)?systems?\b|\bdistributed\s+services\b", re.I),
        aliases=("distributed backend systems", "distributed systems"),
        component_skills=("fastapi", "redis", "docker", "microservices", "kafka"),
    ),
    _ConceptRule(
        canonical_key="restful_api_design",
        display_label="RESTful API design",
        category_group="technical",
        subcategory="backend",
        semantic_role="multi_word_concept",
        pattern=re.compile(r"\brest(?:ful)?\s+api\s+(?:design|development|architecture)\b", re.I),
        aliases=("restful api design", "rest api design", "rest api development"),
        component_skills=("fastapi", "django", "flask", "express", "rest_api"),
    ),
    _ConceptRule(
        canonical_key="vector_search_and_rag",
        display_label="Vector search & RAG pipelines",
        category_group="technical",
        subcategory="llm",
        semantic_role="multi_word_concept",
        pattern=re.compile(r"\b(?:retrieval[- ]augmented[- ]generation|rag\s+pipelines?|vector\s+(?:search|databases?))\b", re.I),
        aliases=("rag", "retrieval-augmented generation", "vector search", "vector databases"),
        component_skills=("rag", "vector_search", "langchain", "faiss", "pgvector"),
    ),
    _ConceptRule(
        canonical_key="llm_evaluation_and_guardrails",
        display_label="LLM evaluation & prompt guardrails",
        category_group="technical",
        subcategory="llm",
        semantic_role="domain_knowledge",
        pattern=re.compile(r"\bllm\s+(?:eval(?:uation)?|guardrails?|observability)\b|\bprompt\s+injection\s+(?:defense|guardrails?)\b", re.I),
        aliases=("llm evaluation", "prompt guardrails"),
        component_skills=("llm", "rag", "ollama"),
    ),
    _ConceptRule(
        canonical_key="ci_cd_pipelines",
        display_label="CI/CD pipelines & release automation",
        category_group="technical",
        subcategory="tool",
        semantic_role="multi_word_concept",
        pattern=re.compile(r"\b(?:ci\s*/\s*cd\s+pipelines?|continuous\s+integration(?:\s+and\s+continuous\s+(?:delivery|deployment))?)\b", re.I),
        aliases=("ci/cd pipelines", "continuous integration", "github actions"),
        component_skills=("ci_cd", "github_actions", "docker", "git"),
    ),
    _ConceptRule(
        canonical_key="automated_testing_and_qa",
        display_label="Automated unit & integration testing",
        category_group="technical",
        subcategory="other_technical",
        semantic_role="multi_word_concept",
        pattern=re.compile(r"\b(?:automated\s+(?:unit\s+and\s+integration\s+)?testing|unit\s+and\s+integration\s+tests?)\b", re.I),
        aliases=("automated testing", "unit and integration testing"),
        component_skills=("pytest", "vitest", "jest", "playwright"),
    ),
    _ConceptRule(
        canonical_key="database_schema_query_optimization",
        display_label="Database schema design & SQL optimization",
        category_group="technical",
        subcategory="database",
        semantic_role="domain_knowledge",
        pattern=re.compile(r"\bdatabase\s+(?:schema\s+)?(?:design|modeling)\b|\b(?:sql|query)\s+optimization\b", re.I),
        aliases=("database schema design", "sql optimization", "query optimization"),
        component_skills=("sql", "postgresql", "sqlite", "mysql"),
    ),
    _ConceptRule(
        canonical_key="aws_cloud_certification",
        display_label="AWS / Cloud Certification",
        category_group="other",
        subcategory="other_condition",
        semantic_role="certification",
        pattern=re.compile(r"\b(?:aws\s+certified|azure\s+certified|google\s+cloud\s+certified|cloud\s+certification)\b", re.I),
        aliases=("aws certified", "azure certified", "cloud certification"),
        component_skills=("aws", "gcp", "azure"),
    ),
    _ConceptRule(
        canonical_key="technical_communication_collaboration",
        display_label="Cross-functional technical communication",
        category_group="other",
        subcategory="communication",
        semantic_role="soft_skill",
        pattern=re.compile(r"\b(?:strong\s+(?:written\s+and\s+verbal\s+)?communication|cross-?functional\s+collaboration)\b", re.I),
        aliases=("technical communication", "cross-functional collaboration"),
        component_skills=(),
    ),
    _ConceptRule(
        canonical_key="rust",
        display_label="Rust",
        category_group="technical",
        subcategory="language",
        semantic_role="required_skill",
        pattern=re.compile(r"\brust\b", re.I),
        aliases=("rust",),
        component_skills=(),
    ),
    _ConceptRule(
        canonical_key="kafka",
        display_label="Apache Kafka",
        category_group="technical",
        subcategory="backend",
        semantic_role="required_skill",
        pattern=re.compile(r"\bkafka\b", re.I),
        aliases=("kafka", "apache kafka"),
        component_skills=(),
    ),
    _ConceptRule(
        canonical_key="terraform",
        display_label="Terraform",
        category_group="technical",
        subcategory="cloud",
        semantic_role="required_skill",
        pattern=re.compile(r"\bterraform\b", re.I),
        aliases=("terraform",),
        component_skills=(),
    ),
)

# Controlled sibling/transferability map: sibling tech ALWAYS maps to transferable_evidence (NEVER promoted to direct!)
_TRANSFERABLE_TECH_MAP: dict[str, tuple[str, ...]] = {
    "postgresql": ("sqlite", "mysql", "sql"),
    "mysql": ("postgresql", "sqlite", "sql"),
    "sqlite": ("postgresql", "mysql", "sql"),
    "kubernetes": ("docker", "linux"),
    "docker": ("linux", "kubernetes"),
    "pytorch": ("tensorflow", "scikit_learn", "numpy"),
    "tensorflow": ("pytorch", "scikit_learn", "numpy"),
    "scikit_learn": ("pytorch", "tensorflow", "pandas"),
    "typescript": ("javascript",),
    "javascript": ("typescript",),
    "nextjs": ("react", "typescript"),
    "react": ("nextjs", "typescript", "javascript"),
    "fastapi": ("django", "flask", "rest_api", "python"),
    "django": ("fastapi", "flask", "python"),
    "flask": ("fastapi", "django", "python"),
    "golang": ("cpp", "rust", "java"),
    "rust": ("cpp",),
    "java": ("cpp", "python", "typescript"),
    "aws": ("gcp", "azure", "docker"),
    "gcp": ("aws", "azure", "docker"),
    "azure": ("aws", "gcp", "docker"),
    "redis": ("postgresql", "sqlite"),
    "kafka": ("redis", "rabbitmq"),
}


@dataclass
class _EvidenceCandidate:
    source_type: EvidenceSourceType
    source_ref_id: int | None
    source_title: str
    supporting_excerpt: str | None
    source_url_or_path: str | None
    match_classification: EvidenceClassification
    confidence: float
    proficiency_note: str | None
    reason: str
    matched_tokens: set[str] = field(default_factory=set)


def sanitize_jd_text_for_intelligence(raw_text: str) -> tuple[str, list[str]]:
    """Strip suspicious prompt-injection directives for downstream extraction without mutating stored JD."""
    if not raw_text.strip():
        return "", []
    warnings: list[str] = []
    clean_lines: list[str] = []
    for idx, line in enumerate(raw_text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            clean_lines.append("")
            continue
        matched_signals = list(detect_prompt_injection_signals(stripped))
        for pat in _EXTRA_JD_INJECTION_PATTERNS:
            if pat.search(stripped):
                matched_signals.append(pat.pattern[:48])
        if matched_signals:
            warnings.append(
                f"Sanitized suspicious directive on JD line {idx} before extraction (not executed as instructions)."
            )
            continue
        clean_lines.append(line)
    return "\n".join(clean_lines).strip(), warnings


def _line_has_injection_signal(text: str | None) -> bool:
    if not text:
        return False
    if detect_prompt_injection_signals(text):
        return True
    return any(p.search(text) for p in _EXTRA_JD_INJECTION_PATTERNS)


def _infer_semantic_role(req_row: sqlite3.Row) -> SemanticRole:
    grp = str(req_row["category_group"])
    sub = str(req_row["subcategory"])
    cls = str(req_row["classification"])
    norm = str(req_row["normalized_key"])
    for rule in _MULTI_WORD_CONCEPT_RULES:
        if rule.canonical_key == norm:
            return rule.semantic_role
    if grp == "educational":
        return "education"
    if grp == "experience":
        return "responsibility" if norm.startswith("resp_") else "experience"
    if grp == "other":
        if sub == "communication":
            return "soft_skill"
        if "cert" in norm:
            return "certification"
        return "logistics"
    if " " in str(req_row["display_label"]) and sub in {"ai_ml", "llm", "backend", "tool", "other_technical"}:
        if len(str(req_row["display_label"]).split()) >= 3:
            return "multi_word_concept"
    return "preferred_skill" if cls in {"preferred", "optional"} else "required_skill"


def _row_to_extraction_run(row: sqlite3.Row) -> JDExtractionRunResponse:
    return JDExtractionRunResponse(
        id=int(row["id"]),
        job_id=int(row["job_id"]),
        agent_run_id=row["agent_run_id"],
        jd_sha256=row["jd_sha256"],
        extraction_method=row["extraction_method"],
        status=row["status"],
        requirements_count=int(row["requirements_count"]),
        injection_signals_detected=int(row["injection_signals_detected"]),
        injection_warnings=decode_json_list(row["injection_warnings_json"]),
        warnings=decode_json_list(row["warnings_json"]),
        summary_text=row["summary_text"],
        created_at=row["created_at"],
    )


def _row_to_annotation(row: sqlite3.Row) -> RequirementAnnotationResponse:
    return RequirementAnnotationResponse(
        id=int(row["id"]),
        job_id=int(row["job_id"]),
        requirement_id=int(row["requirement_id"]),
        semantic_role=row["semantic_role"],
        canonical_concept=row["canonical_concept"],
        is_multi_word_phrase=bool(row["is_multi_word_phrase"]),
        aliases_matched=decode_json_list(row["aliases_matched_json"]),
        original_jd_phrases=decode_json_list(row["original_jd_phrases_json"]),
        prompt_injection_sanitized=bool(row["prompt_injection_sanitized"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _row_to_evidence_map(row: sqlite3.Row) -> EvidenceMapResponse:
    return EvidenceMapResponse(
        id=int(row["id"]),
        job_id=int(row["job_id"]),
        requirement_id=row["requirement_id"],
        requirement_signature=row["requirement_signature"],
        source_type=row["source_type"],
        source_ref_id=row["source_ref_id"],
        source_title=row["source_title"],
        supporting_excerpt=row["supporting_excerpt"],
        source_url_or_path=row["source_url_or_path"],
        match_classification=row["match_classification"],
        confidence=float(row["confidence"]),
        proficiency_note=row["proficiency_note"],
        reason=row["reason"],
        is_primary=bool(row["is_primary"]),
        human_review_status=row["human_review_status"],
        reviewer_note=row["reviewer_note"],
        agent_run_id=row["agent_run_id"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _row_to_audit_log(row: sqlite3.Row) -> MappingAuditLogResponse:
    return MappingAuditLogResponse(
        id=int(row["id"]),
        job_id=int(row["job_id"]),
        mapping_id=row["mapping_id"],
        action=row["action"],
        previous_classification=row["previous_classification"],
        new_classification=row["new_classification"],
        actor=row["actor"],
        note=row["note"],
        created_at=row["created_at"],
    )


def _collect_candidate_evidence_pool(conn: sqlite3.Connection) -> dict[str, Any]:
    """Gather all verified and unverified candidate records cleanly in one pass."""
    profile = conn.execute("SELECT * FROM candidate_profile ORDER BY id ASC LIMIT 1;").fetchone()
    education = conn.execute("SELECT * FROM education_records ORDER BY id DESC;").fetchall()
    skills = conn.execute("SELECT * FROM skills ORDER BY id ASC;").fetchall()
    skill_evidence = conn.execute("SELECT * FROM skill_evidence ORDER BY id DESC;").fetchall()
    certifications = conn.execute("SELECT * FROM certifications ORDER BY id DESC;").fetchall()
    cert_skills = conn.execute(
        """
        SELECT cs.certification_id, s.canonical_name, s.display_name
        FROM certification_skills cs
        JOIN skills s ON s.id = cs.skill_id;
        """
    ).fetchall()
    repos = conn.execute(
        "SELECT * FROM github_repositories WHERE excluded = 0 ORDER BY important DESC, stars DESC, id DESC;"
    ).fetchall()
    snapshots = conn.execute(
        """
        SELECT s1.*
        FROM project_analysis_snapshots s1
        INNER JOIN (
            SELECT repository_id, MAX(id) AS max_id
            FROM project_analysis_snapshots
            GROUP BY repository_id
        ) latest ON latest.max_id = s1.id;
        """
    ).fetchall()
    project_skill_links = conn.execute("SELECT * FROM project_skill_links ORDER BY user_confirmed DESC, id ASC;").fetchall()
    code_evidence = conn.execute("SELECT * FROM project_code_evidence ORDER BY id ASC;").fetchall()
    dependencies = conn.execute("SELECT * FROM project_dependencies ORDER BY id ASC;").fetchall()
    test_evidence = conn.execute("SELECT * FROM project_test_evidence ORDER BY id ASC;").fetchall()
    resume_facts = conn.execute(
        """
        SELECT * FROM resume_extracted_facts
        WHERE review_status != 'rejected'
        ORDER BY CASE review_status WHEN 'approved' THEN 0 WHEN 'edited_approved' THEN 1 ELSE 2 END, id ASC;
        """
    ).fetchall()

    evidence_by_skill: dict[int, list[sqlite3.Row]] = {}
    for ev in skill_evidence:
        evidence_by_skill.setdefault(int(ev["skill_id"]), []).append(ev)

    skills_by_canon: dict[str, sqlite3.Row] = {}
    for sk in skills:
        raw_canon = str(sk["canonical_name"])
        norm_canon = _norm_token(raw_canon)
        disp_canon = _norm_token(str(sk["display_name"]))
        skills_by_canon[raw_canon] = sk
        skills_by_canon.setdefault(norm_canon, sk)
        skills_by_canon.setdefault(disp_canon, sk)

    snapshots_by_repo: dict[int, sqlite3.Row] = {int(s["repository_id"]): s for s in snapshots}
    snap_to_repo: dict[int, int] = {int(s["id"]): int(s["repository_id"]) for s in snapshots}
    code_by_repo: dict[int, list[sqlite3.Row]] = {}
    for ce in code_evidence:
        rid = snap_to_repo.get(int(ce["snapshot_id"]))
        if rid is not None:
            code_by_repo.setdefault(rid, []).append(ce)
    deps_by_repo: dict[int, list[sqlite3.Row]] = {}
    for dep in dependencies:
        rid = snap_to_repo.get(int(dep["snapshot_id"]))
        if rid is not None:
            deps_by_repo.setdefault(rid, []).append(dep)
    tests_by_repo: dict[int, list[sqlite3.Row]] = {}
    for te in test_evidence:
        rid = snap_to_repo.get(int(te["snapshot_id"]))
        if rid is not None:
            tests_by_repo.setdefault(rid, []).append(te)

    cert_skills_map: dict[int, list[str]] = {}
    for cs in cert_skills:
        cert_skills_map.setdefault(int(cs["certification_id"]), []).append(
            _norm_token(str(cs["canonical_name"]))
        )

    return {
        "profile": profile,
        "education": education,
        "skills": skills,
        "skills_by_canon": skills_by_canon,
        "evidence_by_skill": evidence_by_skill,
        "certifications": certifications,
        "cert_skills_map": cert_skills_map,
        "repos": repos,
        "repos_by_id": {int(r["id"]): r for r in repos},
        "snapshots_by_repo": snapshots_by_repo,
        "project_skill_links": project_skill_links,
        "code_by_repo": code_by_repo,
        "deps_by_repo": deps_by_repo,
        "tests_by_repo": tests_by_repo,
        "resume_facts": resume_facts,
    }


def _skill_level_num(level: str | None) -> int:
    if not level:
        return 0
    m = re.match(r"L(\d)", str(level).strip().upper())
    return int(m.group(1)) if m else 0


def _search_tokens_in_text(tokens: tuple[str, ...], text: str | None) -> list[str]:
    if not text:
        return []
    lower = text.lower()
    found: list[str] = []
    for tok in tokens:
        norm = tok.replace("_", " ").lower()
        if re.search(rf"\b{re.escape(norm)}\b", lower) or re.search(rf"\b{re.escape(tok.lower())}\b", lower):
            found.append(tok)
    return found


def _evaluate_skill_or_concept_evidence(
    norm_key: str,
    display_label: str,
    component_tokens: tuple[str, ...],
    pool: dict[str, Any],
) -> list[_EvidenceCandidate]:
    canon = _norm_token(norm_key)
    candidates: list[_EvidenceCandidate] = []
    search_tokens = component_tokens if component_tokens else (canon, norm_key)
    norm_search_tokens = {_norm_token(t) for t in search_tokens} | {canon}
    skills_by_canon: dict[str, sqlite3.Row] = pool["skills_by_canon"]
    evidence_by_skill: dict[int, list[sqlite3.Row]] = pool["evidence_by_skill"]

    # 1. Skills Matrix + Verified Skill Evidence
    direct_skill = skills_by_canon.get(canon) or skills_by_canon.get(norm_key)
    if direct_skill is not None:
        sk_id = int(direct_skill["id"])
        lvl = str(direct_skill["proficiency_level"])
        lvl_num = _skill_level_num(lvl)
        ev_rows = evidence_by_skill.get(sk_id, [])
        verified_ev = [e for e in ev_rows if str(e["verification_status"]) == "verified"]
        any_ev = verified_ev[0] if verified_ev else (ev_rows[0] if ev_rows else None)

        if lvl_num >= 3 or verified_ev:
            candidates.append(
                _EvidenceCandidate(
                    source_type="skill_evidence" if verified_ev else "skill",
                    source_ref_id=int(verified_ev[0]["id"]) if verified_ev else sk_id,
                    source_title=f"Skill: {direct_skill['display_name']} ({lvl})",
                    supporting_excerpt=(
                        f"{verified_ev[0]['title']}: {verified_ev[0]['source_excerpt'] or ''}".strip(": ")
                        if verified_ev
                        else f"Skills Matrix proficiency {lvl} ({direct_skill['experience_months'] or 0} months practiced)."
                    ),
                    source_url_or_path=verified_ev[0]["reference_url_or_path"] if verified_ev else None,
                    match_classification="direct_evidence",
                    confidence=0.95 if verified_ev and lvl_num >= 3 else 0.88,
                    proficiency_note=f"Proficiency {lvl} ({'verified evidence attached' if verified_ev else 'matrix proficiency >= L3'}).",
                    reason=f"Direct verified match in Skills Matrix at {lvl}.",
                    matched_tokens={canon},
                )
            )
        elif lvl_num in {1, 2}:
            candidates.append(
                _EvidenceCandidate(
                    source_type="skill",
                    source_ref_id=sk_id,
                    source_title=f"Skill: {direct_skill['display_name']} ({lvl})",
                    supporting_excerpt=(
                        any_ev["title"]
                        if any_ev is not None
                        else f"Listed at {lvl} in Skills Matrix without strong verified proof."
                    ),
                    source_url_or_path=any_ev["reference_url_or_path"] if any_ev else None,
                    match_classification="partial_evidence",
                    confidence=0.62 if lvl_num == 2 else 0.52,
                    proficiency_note=f"Recorded at {lvl} (foundational/guided level); not treated as independent production mastery.",
                    reason=f"Skill '{direct_skill['display_name']}' is present at {lvl} (partial proficiency, not L3+ mastery).",
                    matched_tokens={canon},
                )
            )
        else:
            candidates.append(
                _EvidenceCandidate(
                    source_type="skill",
                    source_ref_id=sk_id,
                    source_title=f"Skill: {direct_skill['display_name']} ({lvl})",
                    supporting_excerpt="Marked L0 (Awareness / Not Practicing).",
                    source_url_or_path=None,
                    match_classification="needs_review",
                    confidence=0.25,
                    proficiency_note="Skill is at L0 awareness only — not ready to claim as hands-on resume proof.",
                    reason="Candidate has L0 awareness only; requires study or hands-on project proof before claiming.",
                    matched_tokens=set(),
                )
            )
    elif component_tokens:
        for comp_tok in component_tokens:
            comp_norm = _norm_token(comp_tok)
            comp_sk = skills_by_canon.get(comp_norm)
            if comp_sk is None:
                continue
            c_lvl_num = _skill_level_num(comp_sk["proficiency_level"])
            c_ev = [e for e in evidence_by_skill.get(int(comp_sk["id"]), []) if str(e["verification_status"]) == "verified"]
            if c_lvl_num >= 3 or c_ev:
                candidates.append(
                    _EvidenceCandidate(
                        source_type="skill_evidence" if c_ev else "skill",
                        source_ref_id=int(c_ev[0]["id"]) if c_ev else int(comp_sk["id"]),
                        source_title=f"Component Skill: {comp_sk['display_name']} ({comp_sk['proficiency_level']})",
                        supporting_excerpt=f"Supports '{display_label}' via verified {comp_sk['display_name']} ({comp_sk['proficiency_level']}).",
                        source_url_or_path=c_ev[0]["reference_url_or_path"] if c_ev else None,
                        match_classification="partial_evidence",
                        confidence=0.82 if c_ev else 0.76,
                        proficiency_note=f"Sub-component proficiency {comp_sk['proficiency_level']}.",
                        reason=f"Verified skill '{comp_sk['display_name']}' supports part of '{display_label}'.",
                        matched_tokens={comp_norm},
                    )
                )

    # 2. Code-Backed GitHub Project Evidence (ONLY analyzed snapshots / code_evidence / dependencies / confirmed links!)
    for psl in pool["project_skill_links"]:
        psl_canon = _norm_token(str(psl["canonical_name"]))
        if psl_canon in norm_search_tokens or canon == psl_canon:
            repo_id = int(psl["repository_id"])
            repo = pool["repos_by_id"].get(repo_id)
            snap = pool["snapshots_by_repo"].get(repo_id)
            repo_label = repo["full_name"] if repo else f"Repository #{repo_id}"
            has_real_code_proof = snap is not None or bool(psl["user_confirmed"]) or bool(psl["evidence_file_path"])
            if has_real_code_proof:
                candidates.append(
                    _EvidenceCandidate(
                        source_type="project_skill_link",
                        source_ref_id=int(psl["id"]),
                        source_title=f"Code Evidence: {repo_label} ({psl['skill_name']})",
                        supporting_excerpt=(
                            f"{psl['evidence_file_path'] or 'analyzed repo'}: {psl['evidence_excerpt'] or snap['summary_text'] if snap else ''}".strip(": ")
                        )[:400],
                        source_url_or_path=repo["html_url"] if repo else None,
                        match_classification="direct_evidence" if not component_tokens else "partial_evidence",
                        confidence=0.9 if psl["user_confirmed"] else 0.82,
                        proficiency_note=(
                            f"Backed by repository code analysis ({psl['detected_from']})"
                            + (f" at {psl['evidence_file_path']}" if psl["evidence_file_path"] else "")
                        ),
                        reason=f"Verified code-level project usage of {psl['skill_name']} inside {repo_label}.",
                        matched_tokens={psl_canon},
                    )
                )

    for repo_id, deps in pool["deps_by_repo"].items():
        snap = pool["snapshots_by_repo"].get(repo_id)
        if snap is None:
            continue  # Never treat un-analyzed data as strong code proof
        repo = pool["repos_by_id"].get(repo_id)
        for dep in deps:
            dep_norm = _norm_token(str(dep["canonical_name"] or dep["name"]))
            if dep_norm in norm_search_tokens or dep_norm == canon:
                candidates.append(
                    _EvidenceCandidate(
                        source_type="project_dependency",
                        source_ref_id=int(dep["id"]),
                        source_title=f"Dependency in {repo['full_name'] if repo else repo_id}: {dep['name']}",
                        supporting_excerpt=f"Detected in {dep['manifest_rel_path']} ({dep['package_manager']}).",
                        source_url_or_path=repo["html_url"] if repo else None,
                        match_classification="partial_evidence" if component_tokens else "direct_evidence",
                        confidence=0.84 if dep["used_in_code"] else 0.78,
                        proficiency_note="Confirmed manifest dependency inside analyzed repository.",
                        reason=f"Repository manifest declares '{dep['name']}' inside analyzed project.",
                        matched_tokens={dep_norm},
                    )
                )

    for repo_id, code_rows in pool["code_by_repo"].items():
        repo = pool["repos_by_id"].get(repo_id)
        for ce in code_rows:
            snippet = f"{ce['symbol_or_topic']} {ce['explanation'] or ''} {ce['file_rel_path']}"
            hits = _search_tokens_in_text(search_tokens, snippet)
            if hits:
                candidates.append(
                    _EvidenceCandidate(
                        source_type="project_code_evidence",
                        source_ref_id=int(ce["id"]),
                        source_title=f"Code Artifact ({repo['full_name'] if repo else repo_id}): {ce['symbol_or_topic']}",
                        supporting_excerpt=f"{ce['file_rel_path']}: {ce['explanation'] or ce['symbol_or_topic']}"[:400],
                        source_url_or_path=repo["html_url"] if repo else None,
                        match_classification="partial_evidence" if len(component_tokens) > 1 and len(hits) < 2 else "direct_evidence",
                        confidence=0.84,
                        proficiency_note=f"Code evidence type: {ce['evidence_type']} in {ce['file_rel_path']}.",
                        reason=f"Verified static code analysis evidence found for {', '.join(hits)}.",
                        matched_tokens=set(hits),
                    )
                )

    # Automated testing evidence specifically for testing/QA concepts
    if canon in {"automated_testing_and_qa", "pytest", "vitest", "jest", "playwright"}:
        for repo_id, test_rows in pool["tests_by_repo"].items():
            repo = pool["repos_by_id"].get(repo_id)
            if not test_rows:
                continue
            te = test_rows[0]
            candidates.append(
                _EvidenceCandidate(
                    source_type="project_test_evidence",
                    source_ref_id=int(te["id"]),
                    source_title=f"Test Suite ({repo['full_name'] if repo else repo_id}): {te['framework']}",
                    supporting_excerpt=f"{len(test_rows)} detected {te['category']} test artifact(s), e.g. {te['file_rel_path']} ({te['execution_status']}).",
                    source_url_or_path=repo["html_url"] if repo else None,
                    match_classification="direct_evidence",
                    confidence=0.88,
                    proficiency_note=f"Detected {len(test_rows)} static test files.",
                    reason=f"Repository contains {len(test_rows)} verified {te['framework']} test artifact(s).",
                    matched_tokens={canon},
                )
            )

    # Multi-word composite synthesis if multiple distinct sub-components were proven across sources!
    if component_tokens:
        covered_tokens: set[str] = set()
        for c in candidates:
            if c.match_classification in {"direct_evidence", "partial_evidence"}:
                covered_tokens.update(c.matched_tokens)
        if len(covered_tokens) >= 2 and candidates:
            # Upgrade best candidate slightly if both concept facets are genuinely verified
            best = max(candidates, key=lambda x: x.confidence)
            if best.match_classification == "partial_evidence":
                best.match_classification = "direct_evidence"
                best.confidence = min(0.92, best.confidence + 0.14)
                best.reason = (
                    f"Composite evidence covers multiple required facets ({', '.join(sorted(covered_tokens))}) "
                    f"grounded in real Skills/Code records."
                )

    # 3. Certifications (Verified/Active)
    for cert in pool["certifications"]:
        if str(cert["status"]) == "planned":
            continue
        linked = pool["cert_skills_map"].get(int(cert["id"]), [])
        cert_text = f"{cert['name']} {cert['issuing_organization']} {cert['description'] or ''}"
        text_hits = _search_tokens_in_text(search_tokens, cert_text)
        if canon in linked or any(t in linked for t in search_tokens) or text_hits or (
            canon == "aws_cloud_certification" and any(k in cert_text.lower() for k in ("aws", "azure", "cloud", "gcp"))
        ):
            is_verified = str(cert["verification_status"]) == "verified"
            candidates.append(
                _EvidenceCandidate(
                    source_type="certification",
                    source_ref_id=int(cert["id"]),
                    source_title=f"Certification: {cert['name']} ({cert['issuing_organization']})",
                    supporting_excerpt=cert["description"] or f"Credential ID: {cert['credential_id'] or 'unlisted'} ({cert['verification_status']})",
                    source_url_or_path=cert["credential_url"] or cert["certificate_rel_path"],
                    match_classification="direct_evidence" if is_verified else "partial_evidence",
                    confidence=0.9 if is_verified else 0.72,
                    proficiency_note=f"Verification status: {cert['verification_status']}",
                    reason=f"Matched certification '{cert['name']}' from {cert['issuing_organization']}.",
                    matched_tokens=set(text_hits) or {canon},
                )
            )

    # 4. Resume Extracted Facts (approved/edited_approved vs pending_review)
    for fact in pool["resume_facts"]:
        fact_text = f"{fact['label']} {fact['source_excerpt'] or ''}"
        hits = _search_tokens_in_text(search_tokens, fact_text)
        if not hits:
            continue
        rev = str(fact["review_status"])
        if rev in {"approved", "edited_approved"}:
            candidates.append(
                _EvidenceCandidate(
                    source_type="resume_fact",
                    source_ref_id=int(fact["id"]),
                    source_title=f"Approved Resume Fact ({fact['fact_type']}): {fact['label']}",
                    supporting_excerpt=fact["source_excerpt"] or fact["label"],
                    source_url_or_path=None,
                    match_classification="partial_evidence" if component_tokens else "direct_evidence",
                    confidence=0.84,
                    proficiency_note=f"User-approved resume fact from page {fact['page_number'] or '?'}.",
                    reason=f"Verified in approved original resume fact ({fact['section_name'] or fact['fact_type']}).",
                    matched_tokens=set(hits),
                )
            )
        else:
            candidates.append(
                _EvidenceCandidate(
                    source_type="resume_fact",
                    source_ref_id=int(fact["id"]),
                    source_title=f"Unreviewed Resume Fact ({fact['fact_type']}): {fact['label']}",
                    supporting_excerpt=fact["source_excerpt"] or fact["label"],
                    source_url_or_path=None,
                    match_classification="needs_review",
                    confidence=0.4,
                    proficiency_note="Extracted resume fact is pending review; approve it in Resume Vault before claiming.",
                    reason="Found in unreviewed resume fact — requires candidate confirmation before tailoring.",
                    matched_tokens=set(),
                )
            )

    # 5. Un-analyzed GitHub repo metadata ONLY -> strictly needs_review (NEVER direct!)
    if not candidates:
        for repo in pool["repos"]:
            if int(repo["id"]) in pool["snapshots_by_repo"]:
                continue
            repo_meta = f"{repo['primary_language'] or ''} {repo['languages_json'] or ''} {repo['topics_json'] or ''}"
            hits = _search_tokens_in_text(search_tokens, repo_meta)
            if hits:
                candidates.append(
                    _EvidenceCandidate(
                        source_type="github_repo",
                        source_ref_id=int(repo["id"]),
                        source_title=f"GitHub Repo Metadata Only: {repo['full_name']}",
                        supporting_excerpt=f"Primary language/topic metadata mentions {', '.join(hits)}, but repo has not been locally cloned & code-analyzed.",
                        source_url_or_path=repo["html_url"],
                        match_classification="needs_review",
                        confidence=0.32,
                        proficiency_note="Repo name/extension alone is NEVER proof of proficiency. Clone & analyze repo code first.",
                        reason=f"Only un-analyzed repository metadata mentions '{', '.join(hits)}'; marked needs_review.",
                        matched_tokens=set(),
                    )
                )

    # 6. Transferable / Sibling Technology check (ONLY if no direct or partial evidence already matched!)
    has_direct_or_partial = any(
        c.match_classification in {"direct_evidence", "partial_evidence"} for c in candidates
    )
    if not has_direct_or_partial:
        siblings = _TRANSFERABLE_TECH_MAP.get(canon, ())
        for sib in siblings:
            sib_skill = skills_by_canon.get(sib)
            if sib_skill is not None and _skill_level_num(sib_skill["proficiency_level"]) >= 1:
                candidates.append(
                    _EvidenceCandidate(
                        source_type="skill",
                        source_ref_id=int(sib_skill["id"]),
                        source_title=f"Sibling Skill: {sib_skill['display_name']} ({sib_skill['proficiency_level']})",
                        supporting_excerpt=f"Candidate has {sib_skill['display_name']} ({sib_skill['proficiency_level']}) in Skills Matrix, related to {display_label}.",
                        source_url_or_path=None,
                        match_classification="transferable_evidence",
                        confidence=0.55,
                        proficiency_note=f"Transferable sibling technology ONLY ({sib_skill['display_name']} != {display_label}); never promoted to direct match.",
                        reason=(
                            f"Candidate demonstrates related sibling technology '{sib_skill['display_name']}', "
                            f"which is transferable to '{display_label}' but does not prove direct {display_label} experience."
                        ),
                        matched_tokens=set(),
                    )
                )
                break

    return candidates


def _evaluate_non_tech_requirement(
    req_row: sqlite3.Row, pool: dict[str, Any]
) -> list[_EvidenceCandidate]:
    sub = str(req_row["subcategory"])
    grp = str(req_row["category_group"])
    norm = str(req_row["normalized_key"])
    profile = pool["profile"]
    edu_rows = pool["education"]

    if grp == "educational":
        if profile is None and not edu_rows:
            return []
        if sub == "min_cgpa" and req_row["value_numeric"] is not None:
            req_cgpa = float(req_row["value_numeric"])
            cand_cgpa = profile["cgpa"] if profile and profile["cgpa"] is not None else None
            if cand_cgpa is None and edu_rows:
                cand_cgpa = edu_rows[0]["score_value"]
            if cand_cgpa is None:
                return [
                    _EvidenceCandidate(
                        source_type="candidate_profile",
                        source_ref_id=int(profile["id"]) if profile else None,
                        source_title="Candidate Academic Record (CGPA missing)",
                        supporting_excerpt="Candidate CGPA is not entered yet.",
                        source_url_or_path=None,
                        match_classification="needs_review",
                        confidence=0.3,
                        proficiency_note="Add CGPA to Candidate Profile to verify threshold.",
                        reason=f"Job asks for >= {req_cgpa} CGPA, but candidate profile lacks a CGPA value.",
                    )
                ]
            if float(cand_cgpa) >= req_cgpa:
                return [
                    _EvidenceCandidate(
                        source_type="candidate_profile",
                        source_ref_id=int(profile["id"]) if profile else None,
                        source_title=f"Candidate Profile CGPA: {cand_cgpa}",
                        supporting_excerpt=f"Recorded CGPA {cand_cgpa} meets/exceeds required {req_cgpa}.",
                        source_url_or_path=None,
                        match_classification="direct_evidence",
                        confidence=0.98,
                        proficiency_note="Deterministic numeric comparison.",
                        reason=f"Candidate CGPA ({cand_cgpa}) meets requirement ({req_cgpa}).",
                    )
                ]
            return [
                _EvidenceCandidate(
                    source_type="candidate_profile",
                    source_ref_id=int(profile["id"]) if profile else None,
                    source_title=f"Candidate Profile CGPA: {cand_cgpa} (below {req_cgpa})",
                    supporting_excerpt=f"Recorded CGPA {cand_cgpa} is below required {req_cgpa}.",
                    source_url_or_path=None,
                    match_classification="unsupported",
                    confidence=0.95,
                    proficiency_note="Does not satisfy numeric threshold.",
                    reason=f"Candidate CGPA ({cand_cgpa}) is below required ({req_cgpa}).",
                )
            ]

        if sub in {"degree", "branch", "graduation_year"}:
            deg = profile["degree"] if profile else (edu_rows[0]["degree"] if edu_rows else None)
            branch = profile["branch"] if profile else (edu_rows[0]["branch"] if edu_rows else None)
            grad_yr = profile["graduation_year"] if profile else (edu_rows[0]["end_year"] if edu_rows else None)
            val_text = str(req_row["value_text"] or req_row["display_label"]).lower()
            if sub == "graduation_year" and req_row["value_numeric"] is not None:
                if grad_yr and int(grad_yr) == int(req_row["value_numeric"]):
                    return [
                        _EvidenceCandidate(
                            source_type="candidate_profile",
                            source_ref_id=int(profile["id"]) if profile else None,
                            source_title=f"Graduation Year: {grad_yr}",
                            supporting_excerpt=f"Profile graduation year {grad_yr} matches job cohort.",
                            source_url_or_path=None,
                            match_classification="direct_evidence",
                            confidence=0.96,
                            proficiency_note="Exact cohort match.",
                            reason=f"Candidate graduation year {grad_yr} matches requirement.",
                        )
                    ]
                if grad_yr is not None:
                    return [
                        _EvidenceCandidate(
                            source_type="candidate_profile",
                            source_ref_id=int(profile["id"]) if profile else None,
                            source_title=f"Graduation Year: {grad_yr} vs {int(req_row['value_numeric'])}",
                            supporting_excerpt=f"Candidate cohort {grad_yr} differs from {int(req_row['value_numeric'])}.",
                            source_url_or_path=None,
                            match_classification="unsupported",
                            confidence=0.92,
                            proficiency_note="Cohort mismatch.",
                            reason=f"Candidate graduation year {grad_yr} does not match required {int(req_row['value_numeric'])}.",
                        )
                    ]
            if deg or branch:
                combined = f"{deg or ''} {branch or ''}".lower()
                matched_words = [w for w in ("b.tech", "btech", "b.e", "bachelor", "computer", "cs", "it", "civil") if w in val_text and w in combined]
                is_direct = bool(matched_words) or ("all branch" in val_text) or ("any graduate" in val_text)
                return [
                    _EvidenceCandidate(
                        source_type="education_record" if edu_rows else "candidate_profile",
                        source_ref_id=int(edu_rows[0]["id"]) if edu_rows else int(profile["id"]),
                        source_title=f"Education: {deg or ''} {branch or ''}".strip(),
                        supporting_excerpt=f"{deg or ''} in {branch or ''} ({grad_yr or 'year unlisted'})".strip(),
                        source_url_or_path=None,
                        match_classification="direct_evidence" if is_direct else "needs_review",
                        confidence=0.92 if is_direct else 0.48,
                        proficiency_note=None if is_direct else "Degree/branch alignment needs manual review.",
                        reason=(
                            f"Education record ({deg} {branch}) satisfies {req_row['display_label']}."
                            if is_direct
                            else f"Education ({deg} {branch}) requires review against '{req_row['display_label']}'."
                        ),
                    )
                ]

    if grp == "experience":
        # Check responsibilities first using skill/project pool!
        if norm.startswith("resp_"):
            resp_tokens = tuple(
                w for w in normalize_canonical_name(req_row["display_label"]).split("_")
                if len(w) > 3 and w not in {"build", "design", "develop", "maintain", "with", "that", "from", "using"}
            )[:4]
            if resp_tokens:
                hits = _evaluate_skill_or_concept_evidence(norm, str(req_row["display_label"]), resp_tokens, pool)
                if hits:
                    return hits
        if sub == "min_yoe" and req_row["value_numeric"] is not None:
            req_yoe = float(req_row["value_numeric"])
            if req_yoe == 0:
                return [
                    _EvidenceCandidate(
                        source_type="candidate_profile",
                        source_ref_id=int(profile["id"]) if profile else None,
                        source_title="Fresher / 0 YoE Eligible",
                        supporting_excerpt="Entry-level / 0 YoE aligns with candidate stage.",
                        source_url_or_path=None,
                        match_classification="direct_evidence",
                        confidence=0.9,
                        proficiency_note=None,
                        reason="0+ years requirement matches entry-level / student profile.",
                    )
                ]
            # Check approved resume experience/internship facts — NEVER fabricate YoE!
            approved_exp = [
                f for f in pool["resume_facts"]
                if str(f["fact_type"]) in {"experience", "internship", "role"}
                and str(f["review_status"]) in {"approved", "edited_approved"}
            ]
            if approved_exp:
                return [
                    _EvidenceCandidate(
                        source_type="resume_fact",
                        source_ref_id=int(approved_exp[0]["id"]),
                        source_title=f"Experience Fact: {approved_exp[0]['label']}",
                        supporting_excerpt=approved_exp[0]["source_excerpt"] or approved_exp[0]["label"],
                        source_url_or_path=None,
                        match_classification="partial_evidence" if req_yoe <= 1.0 else "transferable_evidence",
                        confidence=0.58,
                        proficiency_note=f"Verify total months/years against {req_yoe}+ YoE threshold.",
                        reason=f"Verified experience/internship fact exists; verify exact tenure against {req_yoe} YoE.",
                    )
                ]
            analyzed_repos = len(pool["snapshots_by_repo"])
            if analyzed_repos > 0:
                return [
                    _EvidenceCandidate(
                        source_type="project_snapshot",
                        source_ref_id=int(next(iter(pool["snapshots_by_repo"].values()))["id"]),
                        source_title=f"{analyzed_repos} Analyzed Engineering Project(s)",
                        supporting_excerpt="Hands-on engineering portfolio projects exist, though formal YoE is not verified.",
                        source_url_or_path=None,
                        match_classification="transferable_evidence" if req_yoe <= 1.5 else "unsupported",
                        confidence=0.4,
                        proficiency_note="Project work is NOT equivalent to full-time YoE; do not inflate dates/tenure.",
                        reason=f"Job asks for {req_yoe}+ YoE; candidate has verified projects but no confirmed full-time YoE.",
                    )
                ]

        if sub in {"project_experience", "internship", "fresher_eligibility"}:
            approved_exp = [
                f for f in pool["resume_facts"]
                if str(f["review_status"]) in {"approved", "edited_approved"}
            ]
            if pool["snapshots_by_repo"] or approved_exp:
                if approved_exp:
                    return [
                        _EvidenceCandidate(
                            source_type="resume_fact",
                            source_ref_id=int(approved_exp[0]["id"]),
                            source_title=f"Resume Fact: {approved_exp[0]['label']}",
                            supporting_excerpt=approved_exp[0]["source_excerpt"] or approved_exp[0]["label"],
                            source_url_or_path=None,
                            match_classification="direct_evidence",
                            confidence=0.86,
                            proficiency_note=None,
                            reason=f"Approved resume fact supports {req_row['display_label']}.",
                        )
                    ]
                snap = next(iter(pool["snapshots_by_repo"].values()))
                return [
                    _EvidenceCandidate(
                        source_type="project_snapshot",
                        source_ref_id=int(snap["id"]),
                        source_title=f"Analyzed Project Snapshot (LOC: {snap['total_loc']})",
                        supporting_excerpt=snap["summary_text"] or "Static analysis completed.",
                        source_url_or_path=None,
                        match_classification="direct_evidence" if sub == "project_experience" else "transferable_evidence",
                        confidence=0.82 if sub == "project_experience" else 0.55,
                        proficiency_note=None if sub == "project_experience" else "Project evidence does not automatically count as formal internship.",
                        reason=f"Analyzed repository snapshot documents hands-on software engineering work.",
                    )
                ]

    if sub == "communication":
        if any(str(f["review_status"]) in {"approved", "edited_approved"} for f in pool["resume_facts"]) or pool["snapshots_by_repo"]:
            return [
                _EvidenceCandidate(
                    source_type="candidate_profile" if profile else "project_snapshot",
                    source_ref_id=int(profile["id"]) if profile else None,
                    source_title="Technical Documentation & Project Artifacts",
                    supporting_excerpt="Candidate profile and project documentation provide indirect collaboration signal.",
                    source_url_or_path=None,
                    match_classification="needs_review",
                    confidence=0.4,
                    proficiency_note="Soft skills require bullet-level proof from real team/open-source/project outcomes.",
                    reason="Communication requirement flagged for candidate confirmation with real outcome example.",
                )
            ]

    if sub == "location" and profile is not None:
        city = str(profile["current_city"] or "").strip()
        pref_locs = [str(x).lower() for x in decode_json_list(profile["preferred_locations_json"])]
        reloc = str(profile["relocation_preference"] or "").lower()
        target_loc = str(req_row["value_text"] or req_row["display_label"]).lower()
        if (city and city.lower() in target_loc) or any(pl in target_loc for pl in pref_locs if pl) or "remote" in target_loc or reloc in {"open", "willing", "yes", "flexible"}:
            return [
                _EvidenceCandidate(
                    source_type="candidate_profile",
                    source_ref_id=int(profile["id"]),
                    source_title=f"Location Preference ({city or 'Flexible'} / reloc: {profile['relocation_preference'] or 'unset'})",
                    supporting_excerpt=f"Current city: {city or 'unset'}; relocation: {profile['relocation_preference'] or 'unset'}.",
                    source_url_or_path=None,
                    match_classification="direct_evidence",
                    confidence=0.92,
                    proficiency_note=None,
                    reason="Candidate location/relocation profile aligns with role location.",
                )
            ]

    if "cert" in norm or norm == "aws_cloud_certification":
        return _evaluate_skill_or_concept_evidence(
            norm,
            str(req_row["display_label"]),
            ("aws", "azure", "gcp"),
            pool,
        )

    return []


def _extract_additional_intelligence_items_in_conn(
    conn: sqlite3.Connection,
    job_id: int,
    sanitized_jd: str,
    injection_sanitized_any: bool,
) -> None:
    """Add multi-word concepts, certs, soft skills, responsibilities & consolidate synonyms."""
    if not sanitized_jd.strip():
        return
    now = utc_now_iso()
    existing_rows = conn.execute(
        "SELECT * FROM job_requirements WHERE job_id = ?;", (job_id,)
    ).fetchall()
    existing_by_sig = {(str(r["subcategory"]), str(r["normalized_key"])): r for r in existing_rows}
    existing_keys = {str(r["normalized_key"]) for r in existing_rows}
    lines = [ln.strip() for ln in sanitized_jd.splitlines() if ln.strip()]

    # Consolidate synonym duplicates cleanly among auto-extracted unconfirmed rows
    synonym_survivors: dict[str, int] = {}
    for r in existing_rows:
        canon = _norm_token(str(r["normalized_key"]))
        if canon not in synonym_survivors:
            synonym_survivors[canon] = int(r["id"])
        elif int(r["user_confirmed"]) == 0:
            conn.execute("DELETE FROM job_requirements WHERE id = ?;", (int(r["id"]),))
            existing_by_sig.pop((str(r["subcategory"]), str(r["normalized_key"])), None)

    active_section = "requirements"
    for line in lines:
        low_hdr = line.rstrip(":").strip().lower()
        if re.match(r"^(preferred|nice to have|good to have|bonus|optional)\b", low_hdr) and len(line) < 60:
            active_section = "preferred"
            continue
        if re.match(r"^(responsibilities|what you will do|what you'll do|key duties)\b", low_hdr) and len(line) < 60:
            active_section = "responsibilities"
            continue
        if re.match(r"^(requirements|required|qualifications|must have|eligibility)\b", low_hdr) and len(line) < 60:
            active_section = "requirements"
            continue

        line_cls: RequirementClassification = (
            "preferred"
            if (active_section == "preferred" or re.search(r"\b(preferred|nice to have|bonus|plus|good to have)\b", line, re.I))
            else "mandatory"
        )
        for rule in _MULTI_WORD_CONCEPT_RULES:
            if not rule.pattern.search(line):
                continue
            sig = (rule.subcategory, rule.canonical_key)
            if sig in existing_by_sig:
                continue
            # Avoid duplicating generic single-token ci/cd when ci_cd_pipelines concept is matched
            if rule.canonical_key == "ci_cd_pipelines" and ("tool", "ci/cd") in existing_by_sig:
                ci_row = existing_by_sig[("tool", "ci/cd")]
                if int(ci_row["user_confirmed"]) == 0:
                    conn.execute("DELETE FROM job_requirements WHERE id = ?;", (int(ci_row["id"]),))
                    existing_by_sig.pop(("tool", "ci/cd"), None)
            cursor = conn.execute(
                """
                INSERT INTO job_requirements (
                    job_id, category_group, subcategory, classification,
                    normalized_key, display_label, value_text, value_numeric,
                    value_unit_or_scale, source_excerpt, source_section,
                    extraction_confidence, user_confirmed, matched_skill_id,
                    notes, extracted_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, NULL, NULL, ?, ?, 'high', 0, NULL, NULL, ?, ?);
                """,
                (
                    job_id,
                    rule.category_group,
                    rule.subcategory,
                    line_cls,
                    rule.canonical_key,
                    rule.display_label,
                    rule.display_label,
                    line[:400],
                    "responsibilities" if (rule.semantic_role == "responsibility" or active_section == "responsibilities") else active_section,
                    now,
                    now,
                ),
            )
            req_id = int(cursor.lastrowid)
            existing_by_sig[sig] = conn.execute(
                "SELECT * FROM job_requirements WHERE id = ?;", (req_id,)
            ).fetchone()
            existing_keys.add(rule.canonical_key)

    # Refresh requirement rows & write jd_requirement_annotations for all requirements
    all_reqs = conn.execute(
        "SELECT * FROM job_requirements WHERE job_id = ? ORDER BY id ASC;", (job_id,)
    ).fetchall()
    conn.execute("DELETE FROM jd_requirement_annotations WHERE job_id = ?;", (job_id,))

    for r in all_reqs:
        req_id = int(r["id"])
        norm = str(r["normalized_key"])
        canon_concept = _SYNONYM_CLUSTER_MAP.get(norm, norm)
        role = _infer_semantic_role(r)
        is_multi = 1 if (" " in str(r["display_label"]).strip() or role == "multi_word_concept") else 0
        aliases_matched: list[str] = []
        for rule in _MULTI_WORD_CONCEPT_RULES:
            if rule.canonical_key == norm:
                aliases_matched = list(rule.aliases)
                break
        if not aliases_matched and str(r["value_text"]):
            aliases_matched = [str(r["value_text"])]
        phrases = [str(r["source_excerpt"])] if r["source_excerpt"] else []
        conn.execute(
            """
            INSERT INTO jd_requirement_annotations (
                job_id, requirement_id, semantic_role, canonical_concept,
                is_multi_word_phrase, aliases_matched_json, original_jd_phrases_json,
                prompt_injection_sanitized, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                job_id,
                req_id,
                role,
                canon_concept,
                is_multi,
                json.dumps(aliases_matched),
                json.dumps(phrases),
                int(injection_sanitized_any),
                now,
                now,
            ),
        )


def _compute_and_store_coverage_in_conn(
    conn: sqlite3.Connection,
    job_id: int,
    extraction_run_id: int | None,
) -> CoverageBreakdownFormula:
    rows = conn.execute(
        """
        SELECT
            jr.id AS req_id,
            jr.classification AS req_priority,
            COALESCE(ann.semantic_role, 'required_skill') AS semantic_role,
            COALESCE(m.match_classification, 'unsupported') AS match_cls,
            COALESCE(m.human_review_status, 'auto') AS human_review_status
        FROM job_requirements jr
        LEFT JOIN jd_requirement_annotations ann ON ann.requirement_id = jr.id
        LEFT JOIN jd_requirement_evidence_maps m
            ON m.requirement_id = jr.id AND m.is_primary = 1
        WHERE jr.job_id = ?;
        """,
        (job_id,),
    ).fetchall()

    counts = {
        "direct_evidence": 0,
        "partial_evidence": 0,
        "transferable_evidence": 0,
        "needs_review": 0,
        "unsupported": 0,
    }
    by_role: dict[str, dict[str, int]] = {}
    weighted_sum = 0.0
    total_weight = 0.0
    mand_sum = 0.0
    mand_weight = 0.0

    for row in rows:
        match_cls = str(row["match_cls"])
        if str(row["human_review_status"]) == "rejected":
            match_cls = "unsupported"
        counts[match_cls] = counts.get(match_cls, 0) + 1
        role = str(row["semantic_role"])
        role_bucket = by_role.setdefault(role, {})
        role_bucket[match_cls] = role_bucket.get(match_cls, 0) + 1

        p_weight = PRIORITY_WEIGHTS.get(str(row["req_priority"]), 1.0)
        c_weight = CLASSIFICATION_WEIGHTS.get(match_cls, 0.0)
        weighted_sum += p_weight * c_weight
        total_weight += p_weight
        if str(row["req_priority"]) == "mandatory":
            mand_sum += c_weight
            mand_weight += 1.0

    cov_pct = round((weighted_sum / total_weight) * 100.0, 1) if total_weight > 0 else 0.0
    mand_pct = round((mand_sum / mand_weight) * 100.0, 1) if mand_weight > 0 else 0.0
    now = utc_now_iso()

    if extraction_run_id is not None:
        conn.execute(
            """
            INSERT INTO jd_coverage_snapshots (
                job_id, extraction_run_id, formula_version, is_ats_score, disclaimer,
                coverage_estimate_pct, mandatory_coverage_pct, direct_count, partial_count,
                transferable_count, needs_review_count, unsupported_count,
                total_requirements, breakdown_json, created_at
            ) VALUES (?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                job_id,
                extraction_run_id,
                COVERAGE_FORMULA_VERSION,
                COVERAGE_DISCLAIMER,
                cov_pct,
                mand_pct,
                counts["direct_evidence"],
                counts["partial_evidence"],
                counts["transferable_evidence"],
                counts["needs_review"],
                counts["unsupported"],
                len(rows),
                json.dumps(by_role),
                now,
            ),
        )

    return CoverageBreakdownFormula(
        formula_version=COVERAGE_FORMULA_VERSION,
        is_ats_score=False,
        disclaimer=COVERAGE_DISCLAIMER,
        classification_weights=dict(CLASSIFICATION_WEIGHTS),
        priority_weights=dict(PRIORITY_WEIGHTS),
        coverage_estimate_pct=cov_pct,
        mandatory_coverage_pct=mand_pct,
        direct_count=counts["direct_evidence"],
        partial_count=counts["partial_evidence"],
        transferable_count=counts["transferable_evidence"],
        needs_review_count=counts["needs_review"],
        unsupported_count=counts["unsupported"],
        total_requirements=len(rows),
        by_semantic_role=by_role,
    )


def analyze_job_resume_intelligence(
    db: DatabaseManager,
    job_id: int,
    *,
    replace_unconfirmed: bool = True,
    agent_run_id: int | None = None,
) -> ResumeEvidenceDossierResponse:
    """Extract sanitized JD requirements and map candidate evidence deterministically."""
    now = utc_now_iso()
    with db.transaction() as conn:
        job_row = conn.execute("SELECT * FROM jobs WHERE id = ?;", (job_id,)).fetchone()
        if job_row is None:
            raise NotFoundError(f"Job {job_id} was not found.")

        raw_jd = str(job_row["jd_raw_text"] or "")
        jd_sha256 = hashlib.sha256(raw_jd.encode("utf-8")).hexdigest()
        sanitized_jd, injection_warnings = sanitize_jd_text_for_intelligence(raw_jd)

        # Preserve human-reviewed mappings keyed by requirement signature before re-extraction
        preserved_rows = conn.execute(
            """
            SELECT * FROM jd_requirement_evidence_maps
            WHERE job_id = ? AND human_review_status IN ('confirmed', 'edited', 'rejected')
            ORDER BY id ASC;
            """,
            (job_id,),
        ).fetchall()
        preserved_by_sig: dict[str, list[dict[str, Any]]] = {}
        for pr in preserved_rows:
            preserved_by_sig.setdefault(str(pr["requirement_signature"]), []).append(dict(pr))

        if len(sanitized_jd.strip()) < 15:
            conn.execute(
                "DELETE FROM jd_requirement_evidence_maps WHERE job_id = ? AND human_review_status = 'auto';",
                (job_id,),
            )
            cursor = conn.execute(
                """
                INSERT INTO jd_extraction_runs (
                    job_id, agent_run_id, jd_sha256, extraction_method, status,
                    requirements_count, injection_signals_detected, injection_warnings_json,
                    warnings_json, summary_text, created_at
                ) VALUES (?, ?, ?, 'deterministic', 'empty_jd', 0, ?, ?, ?, ?, ?);
                """,
                (
                    job_id,
                    agent_run_id,
                    jd_sha256,
                    len(injection_warnings),
                    json.dumps(injection_warnings),
                    json.dumps(["Job description text is missing or too short to extract structured requirements."]),
                    "Empty or unparseable JD; 0 requirements extracted and 0 fabricated.",
                    now,
                ),
            )
            run_id = int(cursor.lastrowid)
            _compute_and_store_coverage_in_conn(conn, job_id, run_id)
            return _build_dossier_in_conn(conn, job_id)

        # Remove injection-tainted unconfirmed rows cleanly after base extraction
        requirements_service.extract_and_store_requirements_in_conn(
            conn, job_id, replace_unconfirmed=replace_unconfirmed
        )
        for req in conn.execute(
            "SELECT id, source_excerpt, user_confirmed FROM job_requirements WHERE job_id = ?;",
            (job_id,),
        ).fetchall():
            if int(req["user_confirmed"]) == 0 and _line_has_injection_signal(req["source_excerpt"]):
                conn.execute("DELETE FROM job_requirements WHERE id = ?;", (int(req["id"]),))

        _extract_additional_intelligence_items_in_conn(
            conn, job_id, sanitized_jd, bool(injection_warnings)
        )

        # Clear stale auto-generated mappings, then re-link preserved human reviews + compute auto mappings
        conn.execute(
            "DELETE FROM jd_requirement_evidence_maps WHERE job_id = ? AND human_review_status = 'auto';",
            (job_id,),
        )
        all_reqs = conn.execute(
            "SELECT * FROM job_requirements WHERE job_id = ? ORDER BY id ASC;", (job_id,)
        ).fetchall()
        pool = _collect_candidate_evidence_pool(conn)

        req_sig_to_id = {f"{r['subcategory']}:{r['normalized_key']}": int(r["id"]) for r in all_reqs}
        for sig, p_list in preserved_by_sig.items():
            target_req_id = req_sig_to_id.get(sig)
            if target_req_id is not None:
                for pr in p_list:
                    conn.execute(
                        """
                        UPDATE jd_requirement_evidence_maps
                        SET requirement_id = ?, updated_at = ?
                        WHERE id = ?;
                        """,
                        (target_req_id, now, int(pr["id"])),
                    )

        rule_components = {r.canonical_key: r.component_skills for r in _MULTI_WORD_CONCEPT_RULES}
        for req_row in all_reqs:
            req_id = int(req_row["id"])
            sig = f"{req_row['subcategory']}:{req_row['normalized_key']}"
            has_preserved = conn.execute(
                """
                SELECT id FROM jd_requirement_evidence_maps
                WHERE job_id = ? AND requirement_id = ? AND human_review_status IN ('confirmed', 'edited', 'rejected')
                LIMIT 1;
                """,
                (job_id, req_id),
            ).fetchone()
            if has_preserved is not None:
                continue

            if str(req_row["category_group"]) == "technical":
                norm_k = str(req_row["normalized_key"])
                cands = _evaluate_skill_or_concept_evidence(
                    norm_k,
                    str(req_row["display_label"]),
                    rule_components.get(norm_k, ()),
                    pool,
                )
            else:
                cands = _evaluate_non_tech_requirement(req_row, pool)

            if not cands:
                cands = [
                    _EvidenceCandidate(
                        source_type="none",
                        source_ref_id=None,
                        source_title="No supporting candidate evidence found",
                        supporting_excerpt=None,
                        source_url_or_path=None,
                        match_classification="unsupported",
                        confidence=0.0,
                        proficiency_note="Missing from verified Skills Matrix, Code Evidence, Certifications, and Approved Resume Facts.",
                        reason=f"No local JobOS evidence currently supports '{req_row['display_label']}'.",
                    )
                ]

            # Sort highest priority classification first, then highest confidence
            cls_rank = {
                "direct_evidence": 0,
                "partial_evidence": 1,
                "transferable_evidence": 2,
                "needs_review": 3,
                "unsupported": 4,
            }
            cands.sort(key=lambda c: (cls_rank.get(c.match_classification, 9), -c.confidence))

            for idx, cand in enumerate(cands[:3]):
                conn.execute(
                    """
                    INSERT INTO jd_requirement_evidence_maps (
                        job_id, requirement_id, requirement_signature, source_type,
                        source_ref_id, source_title, supporting_excerpt, source_url_or_path,
                        match_classification, confidence, proficiency_note, reason,
                        is_primary, human_review_status, reviewer_note, agent_run_id,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'auto', NULL, ?, ?, ?);
                    """,
                    (
                        job_id,
                        req_id,
                        sig,
                        cand.source_type,
                        cand.source_ref_id,
                        cand.source_title[:240],
                        cand.supporting_excerpt[:1000] if cand.supporting_excerpt else None,
                        cand.source_url_or_path,
                        cand.match_classification,
                        round(float(cand.confidence), 3),
                        cand.proficiency_note,
                        cand.reason[:1000],
                        1 if idx == 0 else 0,
                        agent_run_id,
                        now,
                        now,
                    ),
                )

        status_val = "succeeded" if all_reqs else "partial"
        run_warnings: list[str] = []
        if not all_reqs:
            run_warnings.append("JD contains text, but no known structured requirements matched deterministic extractors.")
        cursor = conn.execute(
            """
            INSERT INTO jd_extraction_runs (
                job_id, agent_run_id, jd_sha256, extraction_method, status,
                requirements_count, injection_signals_detected, injection_warnings_json,
                warnings_json, summary_text, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                job_id,
                agent_run_id,
                jd_sha256,
                "deterministic_sanitized" if injection_warnings else "deterministic",
                status_val,
                len(all_reqs),
                len(injection_warnings),
                json.dumps(injection_warnings),
                json.dumps(run_warnings),
                f"Extracted {len(all_reqs)} structured requirements and mapped candidate evidence deterministically.",
                now,
            ),
        )
        run_id = int(cursor.lastrowid)
        conn.execute(
            """
            INSERT INTO jd_mapping_audit_logs (
                job_id, mapping_id, action, previous_classification, new_classification,
                actor, note, created_at
            ) VALUES (?, NULL, 'mapped', NULL, NULL, 'system', ?, ?);
            """,
            (job_id, f"Completed deterministic extraction & evidence mapping ({len(all_reqs)} requirements).", now),
        )
        _compute_and_store_coverage_in_conn(conn, job_id, run_id)
        return _build_dossier_in_conn(conn, job_id)


def _validate_evidence_reference_in_conn(
    conn: sqlite3.Connection,
    *,
    source_type: EvidenceSourceType,
    source_ref_id: int | None,
    match_classification: EvidenceClassification,
) -> None:
    """Strictly reject unsupported claims asserting verified evidence without a real record."""
    if match_classification in {"direct_evidence", "partial_evidence", "transferable_evidence"}:
        if source_type == "none":
            raise BadRequestError(
                f"Cannot classify requirement as '{match_classification}' with source_type='none'. Supply real supporting evidence."
            )

    if source_ref_id is None:
        return

    table_map = {
        "skill": "skills",
        "skill_evidence": "skill_evidence",
        "certification": "certifications",
        "github_repo": "github_repositories",
        "project_snapshot": "project_analysis_snapshots",
        "project_skill_link": "project_skill_links",
        "project_code_evidence": "project_code_evidence",
        "project_dependency": "project_dependencies",
        "project_test_evidence": "project_test_evidence",
        "resume_fact": "resume_extracted_facts",
        "candidate_profile": "candidate_profile",
        "education_record": "education_records",
        "application": "applications",
    }
    table = table_map.get(source_type)
    if table is None:
        return
    row = conn.execute(f"SELECT * FROM {table} WHERE id = ?;", (source_ref_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"Referenced {source_type} record {source_ref_id} does not exist.")
    if source_type == "resume_fact" and str(row["review_status"]) == "rejected":
        raise BadRequestError(
            "Cannot attach a rejected resume extracted fact as supporting evidence."
        )


def update_evidence_mapping(
    db: DatabaseManager,
    job_id: int,
    mapping_id: int,
    payload: UpdateEvidenceMappingRequest,
) -> EvidenceMapResponse:
    """Confirm, edit, or reject an evidence mapping while preventing unsupported fabrication."""
    now = utc_now_iso()
    updates = payload.model_dump(exclude_unset=True)
    with db.transaction() as conn:
        existing = conn.execute(
            "SELECT * FROM jd_requirement_evidence_maps WHERE id = ? AND job_id = ?;",
            (mapping_id, job_id),
        ).fetchone()
        if existing is None:
            raise NotFoundError(f"Evidence mapping {mapping_id} was not found for job {job_id}.")

        new_src_type = updates.get("source_type", existing["source_type"])
        new_src_ref = updates.get("source_ref_id", existing["source_ref_id"])
        new_cls = updates.get("match_classification", existing["match_classification"])
        _validate_evidence_reference_in_conn(
            conn,
            source_type=new_src_type,
            source_ref_id=new_src_ref,
            match_classification=new_cls,
        )

        new_status: HumanReviewStatus = updates.get("human_review_status") or (
            "rejected"
            if new_cls == "unsupported"
            else ("edited" if ("match_classification" in updates or "source_type" in updates or "source_ref_id" in updates or "supporting_excerpt" in updates or "reason" in updates) else "confirmed")
        )

        conn.execute(
            """
            UPDATE jd_requirement_evidence_maps
            SET match_classification = ?,
                source_type = ?,
                source_ref_id = ?,
                source_title = ?,
                supporting_excerpt = ?,
                reason = ?,
                human_review_status = ?,
                reviewer_note = ?,
                updated_at = ?
            WHERE id = ? AND job_id = ?;
            """,
            (
                new_cls,
                new_src_type,
                new_src_ref,
                updates.get("source_title", existing["source_title"]),
                updates.get("supporting_excerpt", existing["supporting_excerpt"]),
                updates.get("reason", existing["reason"]),
                new_status,
                updates.get("reviewer_note", existing["reviewer_note"]),
                now,
                mapping_id,
                job_id,
            ),
        )
        # Keep parent requirement confirmed so re-extraction preserves linkage stably
        if existing["requirement_id"] is not None and new_status in {"confirmed", "edited"}:
            conn.execute(
                "UPDATE job_requirements SET user_confirmed = 1, updated_at = ? WHERE id = ?;",
                (now, int(existing["requirement_id"])),
            )

        action_name = "rejected" if new_status == "rejected" else ("confirmed" if new_status == "confirmed" else "edited")
        conn.execute(
            """
            INSERT INTO jd_mapping_audit_logs (
                job_id, mapping_id, action, previous_classification, new_classification,
                actor, note, created_at
            ) VALUES (?, ?, ?, ?, ?, 'user', ?, ?);
            """,
            (
                job_id,
                mapping_id,
                action_name,
                existing["match_classification"],
                new_cls,
                clean_optional_str(updates.get("reviewer_note")) or f"Human review status set to {new_status}",
                now,
            ),
        )
        latest_run = conn.execute(
            "SELECT id FROM jd_extraction_runs WHERE job_id = ? ORDER BY id DESC LIMIT 1;",
            (job_id,),
        ).fetchone()
        _compute_and_store_coverage_in_conn(
            conn, job_id, int(latest_run["id"]) if latest_run else None
        )
        updated = conn.execute(
            "SELECT * FROM jd_requirement_evidence_maps WHERE id = ?;", (mapping_id,)
        ).fetchone()
        return _row_to_evidence_map(updated)


def create_manual_evidence_mapping(
    db: DatabaseManager,
    job_id: int,
    payload: ManualEvidenceMappingCreateRequest,
) -> EvidenceMapResponse:
    """Attach a manual candidate-verified evidence record to a JD requirement."""
    now = utc_now_iso()
    with db.transaction() as conn:
        req = conn.execute(
            "SELECT * FROM job_requirements WHERE id = ? AND job_id = ?;",
            (payload.requirement_id, job_id),
        ).fetchone()
        if req is None:
            raise NotFoundError(f"Requirement {payload.requirement_id} was not found for job {job_id}.")

        _validate_evidence_reference_in_conn(
            conn,
            source_type=payload.source_type,
            source_ref_id=payload.source_ref_id,
            match_classification=payload.match_classification,
        )

        sig = f"{req['subcategory']}:{req['normalized_key']}"
        if payload.set_as_primary:
            conn.execute(
                "UPDATE jd_requirement_evidence_maps SET is_primary = 0, updated_at = ? WHERE job_id = ? AND requirement_id = ?;",
                (now, job_id, payload.requirement_id),
            )
            conn.execute(
                "UPDATE job_requirements SET user_confirmed = 1, updated_at = ? WHERE id = ?;",
                (now, payload.requirement_id),
            )

        cursor = conn.execute(
            """
            INSERT INTO jd_requirement_evidence_maps (
                job_id, requirement_id, requirement_signature, source_type,
                source_ref_id, source_title, supporting_excerpt, source_url_or_path,
                match_classification, confidence, proficiency_note, reason,
                is_primary, human_review_status, reviewer_note, agent_run_id,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, NULL, ?, ?, 'confirmed', ?, NULL, ?, ?);
            """,
            (
                job_id,
                payload.requirement_id,
                sig,
                payload.source_type,
                payload.source_ref_id,
                payload.source_title,
                payload.supporting_excerpt,
                payload.match_classification,
                round(float(payload.confidence), 3),
                payload.reason,
                1 if payload.set_as_primary else 0,
                payload.reviewer_note,
                now,
                now,
            ),
        )
        map_id = int(cursor.lastrowid)
        conn.execute(
            """
            INSERT INTO jd_mapping_audit_logs (
                job_id, mapping_id, action, previous_classification, new_classification,
                actor, note, created_at
            ) VALUES (?, ?, 'created_manual', NULL, ?, 'user', ?, ?);
            """,
            (job_id, map_id, payload.match_classification, payload.reviewer_note or payload.source_title, now),
        )
        latest_run = conn.execute(
            "SELECT id FROM jd_extraction_runs WHERE job_id = ? ORDER BY id DESC LIMIT 1;",
            (job_id,),
        ).fetchone()
        _compute_and_store_coverage_in_conn(
            conn, job_id, int(latest_run["id"]) if latest_run else None
        )
        row = conn.execute("SELECT * FROM jd_requirement_evidence_maps WHERE id = ?;", (map_id,)).fetchone()
        return _row_to_evidence_map(row)


def _build_dossier_in_conn(
    conn: sqlite3.Connection, job_id: int
) -> ResumeEvidenceDossierResponse:
    job_row = conn.execute("SELECT * FROM jobs WHERE id = ?;", (job_id,)).fetchone()
    if job_row is None:
        raise NotFoundError(f"Job {job_id} was not found.")

    latest_run_row = conn.execute(
        "SELECT * FROM jd_extraction_runs WHERE job_id = ? ORDER BY id DESC LIMIT 1;",
        (job_id,),
    ).fetchone()
    req_rows = conn.execute(
        """
        SELECT jr.*, s.display_name AS matched_skill_name, s.proficiency_level AS matched_skill_level
        FROM job_requirements jr
        LEFT JOIN skills s ON s.id = jr.matched_skill_id
        WHERE jr.job_id = ?
        ORDER BY CASE jr.classification WHEN 'mandatory' THEN 0 WHEN 'needs_review' THEN 1 WHEN 'preferred' THEN 2 ELSE 3 END, jr.id ASC;
        """,
        (job_id,),
    ).fetchall()
    ann_rows = conn.execute(
        "SELECT * FROM jd_requirement_annotations WHERE job_id = ?;", (job_id,)
    ).fetchall()
    ann_by_req = {int(a["requirement_id"]): _row_to_annotation(a) for a in ann_rows}

    map_rows = conn.execute(
        """
        SELECT * FROM jd_requirement_evidence_maps
        WHERE job_id = ?
        ORDER BY is_primary DESC, confidence DESC, id ASC;
        """,
        (job_id,),
    ).fetchall()
    maps_by_req: dict[int, list[EvidenceMapResponse]] = {}
    for mr in map_rows:
        if mr["requirement_id"] is not None:
            maps_by_req.setdefault(int(mr["requirement_id"]), []).append(_row_to_evidence_map(mr))

    items: list[AnnotatedRequirementEvidenceItem] = []
    gaps: list[GapSummaryItem] = []
    for rr in req_rows:
        rid = int(rr["id"])
        ann = ann_by_req.get(rid)
        rmaps = maps_by_req.get(rid, [])
        primary = rmaps[0] if rmaps else None
        alts = rmaps[1:] if len(rmaps) > 1 else []
        items.append(
            AnnotatedRequirementEvidenceItem(
                requirement_id=rid,
                category_group=rr["category_group"],
                subcategory=rr["subcategory"],
                classification=rr["classification"],
                normalized_key=rr["normalized_key"],
                display_label=rr["display_label"],
                value_text=rr["value_text"],
                source_excerpt=rr["source_excerpt"],
                source_section=rr["source_section"],
                extraction_confidence=rr["extraction_confidence"],
                user_confirmed=bool(rr["user_confirmed"]),
                matched_skill_id=rr["matched_skill_id"],
                matched_skill_name=rr["matched_skill_name"],
                matched_skill_level=rr["matched_skill_level"],
                annotation=ann,
                primary_mapping=primary,
                alternate_mappings=alts,
            )
        )
        eff_cls = primary.match_classification if primary else "unsupported"
        if primary and primary.human_review_status == "rejected":
            eff_cls = "unsupported"
        if eff_cls in {"unsupported", "needs_review", "transferable_evidence"}:
            action_hint = (
                "Confirm or attach verified skill/project evidence, or exclude from tailored resume claims."
                if eff_cls == "needs_review"
                else (
                    "Mention sibling skill honestly ONLY as transferable background; do not claim direct mastery."
                    if eff_cls == "transferable_evidence"
                    else "Add to skill gap tracker / learning plan; never fabricate on resume."
                )
            )
            gaps.append(
                GapSummaryItem(
                    requirement_id=rid,
                    display_label=rr["display_label"],
                    classification=rr["classification"],
                    semantic_role=ann.semantic_role if ann else None,
                    match_classification=eff_cls,
                    reason=primary.reason if primary else "No verified evidence mapped.",
                    suggested_action=action_hint,
                )
            )

    coverage = _compute_and_store_coverage_in_conn(conn, job_id, None)
    audit_rows = conn.execute(
        "SELECT * FROM jd_mapping_audit_logs WHERE job_id = ? ORDER BY id DESC LIMIT 25;",
        (job_id,),
    ).fetchall()
    warnings: list[str] = []
    if not str(job_row["jd_raw_text"] or "").strip():
        warnings.append("Job description is empty.")
    elif latest_run_row is not None:
        warnings.extend(decode_json_list(latest_run_row["warnings_json"]))
        warnings.extend(decode_json_list(latest_run_row["injection_warnings_json"]))

    return ResumeEvidenceDossierResponse(
        job_id=job_id,
        job_title=job_row["title"],
        company_name=job_row["company_name"],
        jd_present=bool(str(job_row["jd_raw_text"] or "").strip()),
        latest_extraction=_row_to_extraction_run(latest_run_row) if latest_run_row else None,
        coverage=coverage,
        items=items,
        unsupported_gaps=gaps,
        warnings=warnings,
        audit_logs=[_row_to_audit_log(r) for r in audit_rows],
    )


def get_job_resume_intelligence_dossier(
    db: DatabaseManager, job_id: int
) -> ResumeEvidenceDossierResponse:
    """Return stored JD requirements, annotations, candidate evidence mappings & coverage."""
    with db.connection() as conn:
        return _build_dossier_in_conn(conn, job_id)
