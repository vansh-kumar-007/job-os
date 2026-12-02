"""Pydantic schemas for Multi-Signal Job Deduplication Review, Merge & Audit Logs."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.core.helpers import clean_optional_str

DedupConfidenceTier = Literal[
    "exact_match",
    "high_confidence_duplicate",
    "possible_duplicate",
    "similar_opportunity",
    "distinct_job",
]
DedupCandidateStatus = Literal[
    "pending_review",
    "merged",
    "kept_separate",
    "similar_distinct",
    "dismissed",
]
DedupActionChoice = Literal[
    "auto_linked",
    "merged",
    "kept_separate",
    "similar_distinct",
    "dismissed",
]
DedupResolveActionChoice = Literal["merge", "keep_separate", "similar_distinct", "dismiss"]


class DedupSignalBreakdown(BaseModel):
    """Deterministic component breakdown explaining why two jobs matched or differed."""

    company_score: float = 0.0
    url_score: float = 0.0
    requisition_score: float = 0.0
    title_score: float = 0.0
    description_score: float = 0.0
    location_work_mode_score: float = 0.0
    skills_score: float = 0.0
    salary_score: float = 0.0
    window_score: float = 0.0
    mismatch_penalty: float = 0.0
    raw_total: float = 0.0
    final_score: float = 0.0


class DedupJobSideSummary(BaseModel):
    """Compact side-by-side summary of one job involved in a duplicate comparison."""

    id: int
    title: str
    company_name: str
    canonical_url: str | None = None
    primary_apply_url: str | None = None
    location: str | None = None
    work_mode: str = "unknown"
    employment_type: str = "unknown"
    salary_disclosed: bool = False
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_period: str | None = None
    posted_at: str | None = None
    deadline_at: str | None = None
    is_active: bool = True
    extracted_skills: list[str] = Field(default_factory=list)
    requisition_ids: list[str] = Field(default_factory=list)
    source_providers: list[str] = Field(default_factory=list)
    source_links_count: int = 0
    applications_count: int = 0
    user_edited_fields: list[str] = Field(default_factory=list)
    jd_excerpt: str = ""
    created_at: str


class DedupCandidateResponse(BaseModel):
    """Side-by-side duplicate candidate pair queued for review or already resolved."""

    id: int
    job_a_id: int
    job_b_id: int
    recommended_survivor_job_id: int
    confidence_tier: DedupConfidenceTier
    confidence_score: float
    matched_signals: list[str] = Field(default_factory=list)
    mismatch_blockers: list[str] = Field(default_factory=list)
    differences: dict[str, Any] = Field(default_factory=dict)
    signal_breakdown: DedupSignalBreakdown
    status: DedupCandidateStatus
    decision_note: str | None = None
    detected_at: str
    updated_at: str
    resolved_at: str | None = None
    job_a: DedupJobSideSummary
    job_b: DedupJobSideSummary


class DedupScanRequest(BaseModel):
    """Request to run a full deterministic deduplication scan across saved jobs."""

    min_score: float = Field(default=55.0, ge=25.0, le=95.0)
    include_similar: bool = False


class DedupScanResponse(BaseModel):
    """Result summary from scanning saved jobs for multi-signal duplicates."""

    scanned_jobs: int
    pairs_evaluated: int
    new_candidates: int
    updated_candidates: int
    unchanged_candidates: int
    pending_count: int
    candidates: list[DedupCandidateResponse] = Field(default_factory=list)


class DedupResolveRequest(BaseModel):
    """User resolution action on a queued duplicate candidate pair."""

    action: DedupResolveActionChoice
    canonical_job_id: int | None = Field(default=None, ge=1)
    note: str | None = Field(default=None, max_length=1000)

    @field_validator("note")
    @classmethod
    def _clean_note(cls, value: str | None) -> str | None:
        return clean_optional_str(value)


class DedupDirectMergeRequest(BaseModel):
    """Direct transactional merge request between two saved job IDs."""

    canonical_job_id: int = Field(..., ge=1)
    duplicate_job_id: int = Field(..., ge=1)
    note: str | None = Field(default=None, max_length=1000)

    @field_validator("note")
    @classmethod
    def _clean_note(cls, value: str | None) -> str | None:
        return clean_optional_str(value)


class DedupMergeResponse(BaseModel):
    """Result of resolving or merging a duplicate pair cleanly."""

    action: DedupActionChoice
    candidate_id: int | None = None
    survivor_job_id: int | None = None
    merged_job_id: int | None = None
    swapped_survivor: bool = False
    moved_records: dict[str, int] = Field(default_factory=dict)
    decision_log_id: int
    message: str


class DedupDecisionLogResponse(BaseModel):
    """Immutable audit log entry for deduplication actions."""

    id: int
    candidate_id: int | None = None
    survivor_job_id: int | None = None
    merged_job_id: int | None = None
    action: DedupActionChoice
    confidence_tier: str
    confidence_score: float
    matched_signals: list[str] = Field(default_factory=list)
    mismatch_blockers: list[str] = Field(default_factory=list)
    moved_records: dict[str, int] = Field(default_factory=dict)
    merged_job_snapshot: dict[str, Any] = Field(default_factory=dict)
    note: str | None = None
    created_at: str
