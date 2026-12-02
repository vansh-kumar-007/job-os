"""Pydantic v2 schemas for P7.02 JD extraction & candidate evidence mapping."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


SemanticRole = Literal[
    "required_skill",
    "preferred_skill",
    "multi_word_concept",
    "responsibility",
    "domain_knowledge",
    "education",
    "experience",
    "certification",
    "soft_skill",
    "logistics",
]

EvidenceSourceType = Literal[
    "skill",
    "skill_evidence",
    "certification",
    "github_repo",
    "project_snapshot",
    "project_skill_link",
    "project_code_evidence",
    "project_dependency",
    "project_test_evidence",
    "resume_fact",
    "candidate_profile",
    "education_record",
    "application",
    "none",
]

EvidenceClassification = Literal[
    "direct_evidence",
    "partial_evidence",
    "transferable_evidence",
    "unsupported",
    "needs_review",
]

HumanReviewStatus = Literal["auto", "confirmed", "edited", "rejected"]


class JDExtractionRunResponse(BaseModel):
    id: int
    job_id: int
    agent_run_id: int | None = None
    jd_sha256: str
    extraction_method: str
    status: Literal["succeeded", "partial", "empty_jd"]
    requirements_count: int
    injection_signals_detected: int
    injection_warnings: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    summary_text: str | None = None
    created_at: str


class RequirementAnnotationResponse(BaseModel):
    id: int
    job_id: int
    requirement_id: int
    semantic_role: SemanticRole
    canonical_concept: str
    is_multi_word_phrase: bool
    aliases_matched: list[str] = Field(default_factory=list)
    original_jd_phrases: list[str] = Field(default_factory=list)
    prompt_injection_sanitized: bool
    created_at: str
    updated_at: str


class EvidenceMapResponse(BaseModel):
    id: int
    job_id: int
    requirement_id: int | None = None
    requirement_signature: str
    source_type: EvidenceSourceType
    source_ref_id: int | None = None
    source_title: str
    supporting_excerpt: str | None = None
    source_url_or_path: str | None = None
    match_classification: EvidenceClassification
    confidence: float
    proficiency_note: str | None = None
    reason: str
    is_primary: bool
    human_review_status: HumanReviewStatus
    reviewer_note: str | None = None
    agent_run_id: int | None = None
    created_at: str
    updated_at: str


class AnnotatedRequirementEvidenceItem(BaseModel):
    requirement_id: int
    category_group: str
    subcategory: str
    classification: str
    normalized_key: str
    display_label: str
    value_text: str | None = None
    source_excerpt: str | None = None
    source_section: str
    extraction_confidence: str
    user_confirmed: bool
    matched_skill_id: int | None = None
    matched_skill_name: str | None = None
    matched_skill_level: str | None = None
    annotation: RequirementAnnotationResponse | None = None
    primary_mapping: EvidenceMapResponse | None = None
    alternate_mappings: list[EvidenceMapResponse] = Field(default_factory=list)


class CoverageBreakdownFormula(BaseModel):
    formula_version: str = "p7.02_evidence_coverage_v1"
    is_ats_score: Literal[False] = False
    disclaimer: str = (
        "Internal evidence-coverage estimate computed strictly from verified JobOS records; "
        "NOT an employer ATS score or hiring probability."
    )
    classification_weights: dict[str, float]
    priority_weights: dict[str, float]
    coverage_estimate_pct: float
    mandatory_coverage_pct: float
    direct_count: int
    partial_count: int
    transferable_count: int
    needs_review_count: int
    unsupported_count: int
    total_requirements: int
    by_semantic_role: dict[str, dict[str, int]] = Field(default_factory=dict)


class GapSummaryItem(BaseModel):
    requirement_id: int
    display_label: str
    classification: str
    semantic_role: SemanticRole | None = None
    match_classification: EvidenceClassification
    reason: str
    suggested_action: str


class MappingAuditLogResponse(BaseModel):
    id: int
    job_id: int
    mapping_id: int | None = None
    action: str
    previous_classification: str | None = None
    new_classification: str | None = None
    actor: str
    note: str | None = None
    created_at: str


class ResumeEvidenceDossierResponse(BaseModel):
    job_id: int
    job_title: str
    company_name: str
    jd_present: bool
    latest_extraction: JDExtractionRunResponse | None = None
    coverage: CoverageBreakdownFormula
    items: list[AnnotatedRequirementEvidenceItem] = Field(default_factory=list)
    unsupported_gaps: list[GapSummaryItem] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    audit_logs: list[MappingAuditLogResponse] = Field(default_factory=list)


class AnalyzeResumeIntelligenceRequest(BaseModel):
    replace_unconfirmed: bool = True
    use_local_ollama_enrichment: bool = False


class UpdateEvidenceMappingRequest(BaseModel):
    match_classification: EvidenceClassification | None = None
    source_type: EvidenceSourceType | None = None
    source_ref_id: int | None = None
    source_title: str | None = Field(default=None, min_length=1, max_length=240)
    supporting_excerpt: str | None = Field(default=None, max_length=1200)
    reason: str | None = Field(default=None, min_length=2, max_length=1000)
    human_review_status: HumanReviewStatus | None = None
    reviewer_note: str | None = Field(default=None, max_length=1000)


class ManualEvidenceMappingCreateRequest(BaseModel):
    requirement_id: int = Field(..., ge=1)
    source_type: EvidenceSourceType
    source_ref_id: int | None = Field(default=None, ge=1)
    source_title: str = Field(..., min_length=1, max_length=240)
    supporting_excerpt: str | None = Field(default=None, max_length=1200)
    match_classification: EvidenceClassification
    confidence: float = Field(default=0.85, ge=0.0, le=1.0)
    reason: str = Field(..., min_length=2, max_length=1000)
    reviewer_note: str | None = Field(default=None, max_length=1000)
    set_as_primary: bool = True
