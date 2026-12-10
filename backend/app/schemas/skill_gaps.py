"""Pydantic v2 schemas for P8.01 Cross-Job Recurring Skill Gap Aggregator."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

JobGapScope = Literal["all", "active", "shortlisted", "applied", "saved", "custom"]
GapClassification = Literal[
    "missing_skill",
    "insufficient_proficiency",
    "insufficient_evidence",
    "already_demonstrated",
    "needs_mapping_review",
    "needs_requirement_review",
]
GapPriorityTier = Literal["critical", "high", "medium", "low", "none"]
GapEvidenceStatus = Literal[
    "none",
    "unverified",
    "user_declared",
    "verified",
    "transferable_only",
]
AliasReviewStatus = Literal["confirmed", "needs_review", "rejected"]


class SkillGapAggregateRequest(BaseModel):
    job_scope: JobGapScope = "active"
    selected_job_ids: list[int] = Field(default_factory=list)
    exclude_statuses: list[str] = Field(
        default_factory=lambda: ["rejected", "withdrawn", "job_closed"]
    )
    include_non_extracted_jobs: bool = True


class ContributingJobRef(BaseModel):
    job_id: int
    title: str
    company_name: str
    company_id: int | None = None
    application_status: str | None = None
    classification: str
    requirement_id: int
    jd_extraction_run_id: int | None = None
    raw_wording: str
    aliases_in_job: list[str] = Field(default_factory=list)
    source_section: str = "unknown"
    extraction_confidence: str = "medium"
    evidence_classification: str | None = None
    matched_via: str


class SkillGapPriorityFactors(BaseModel):
    formula_version: str = "gap_priority_v1.0"
    is_ats_score: bool = False
    disclaimer: str = (
        "Deterministic demand & readiness priority index from local JD requirements and Skills Matrix; "
        "NOT an employer ATS score or hiring probability."
    )
    frequency_pts: float
    criticality_pts: float
    severity_pts: float
    boost_pts: float
    total_score: float


class IncompleteJobNotice(BaseModel):
    job_id: int
    title: str
    company_name: str
    reason: str
    jd_stale: bool = False


class SkillGapItemResponse(BaseModel):
    id: int
    gap_run_id: int
    canonical_key: str
    display_name: str
    category: str
    matched_skill_id: int | None = None
    candidate_proficiency: str | None = None
    evidence_status: GapEvidenceStatus
    gap_classification: GapClassification
    matching_jobs_count: int
    job_share_pct: float
    mandatory_jobs_count: int
    preferred_jobs_count: int
    optional_jobs_count: int
    needs_review_jobs_count: int
    expected_level: str | None = None
    priority_score: float
    priority_tier: GapPriorityTier
    priority_explanation: str
    factor_breakdown: SkillGapPriorityFactors
    aliases_found: list[str] = Field(default_factory=list)
    contributing_jobs: list[ContributingJobRef] = Field(default_factory=list)
    evidence_refs: list[dict[str, Any]] = Field(default_factory=list)


class SkillAliasMappingResponse(BaseModel):
    id: int
    raw_phrase: str
    normalized_raw_phrase: str
    canonical_key: str
    canonical_display: str
    linked_skill_id: int | None = None
    category: str
    review_status: AliasReviewStatus
    mapping_confidence: str
    source: str
    notes: str | None = None
    created_at: str
    updated_at: str


class SkillAliasReviewRequest(BaseModel):
    raw_phrase: str = Field(..., min_length=1, max_length=200)
    review_status: AliasReviewStatus
    canonical_key: str = Field(..., min_length=1, max_length=120)
    canonical_display: str = Field(..., min_length=1, max_length=160)
    category: str = Field(default="technical", min_length=1, max_length=64)
    linked_skill_id: int | None = Field(default=None, ge=1)
    notes: str | None = Field(default=None, max_length=600)


class SkillGapSummaryCounts(BaseModel):
    total_skills: int = 0
    critical_or_high: int = 0
    missing_skills: int = 0
    insufficient_proficiency: int = 0
    insufficient_evidence: int = 0
    already_demonstrated: int = 0
    needs_review: int = 0


class SkillGapRunResponse(BaseModel):
    id: int
    agent_run_id: int | None = None
    job_scope: JobGapScope
    selected_job_ids: list[int] = Field(default_factory=list)
    excluded_statuses: list[str] = Field(default_factory=list)
    formula_version: str
    total_jobs_considered: int
    eligible_jobs_count: int
    incomplete_jobs_count: int
    incomplete_jobs: list[IncompleteJobNotice] = Field(default_factory=list)
    source_fingerprint: str
    is_stale: bool = False
    stale_reasons: list[str] = Field(default_factory=list)
    summary: SkillGapSummaryCounts
    items: list[SkillGapItemResponse] = Field(default_factory=list)
    aliases_needing_review: list[SkillAliasMappingResponse] = Field(default_factory=list)
    created_at: str
