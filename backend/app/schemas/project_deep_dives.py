"""Pydantic v2 schemas for P9.01 Evidence-Backed Project Deep-Dive Builder."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

DeepDiveStatus = Literal["draft", "reviewed", "approved", "superseded", "archived"]
DeepDiveGenerationMode = Literal["deterministic", "ollama_assisted"]
ClaimClassification = Literal[
    "verified",
    "user_confirmed",
    "inferred_needs_confirmation",
    "unsupported",
]
ClaimUserStatus = Literal["pending", "confirmed", "rejected"]
ClaimSectionKey = Literal[
    "pitch_30s",
    "pitch_2m",
    "architecture",
    "tradeoff",
    "question_bank",
    "metric",
    "ownership",
]
QuestionKind = Literal["tradeoff", "question_bank"]
QuestionEvidenceStatus = Literal[
    "verified",
    "user_confirmed",
    "inferred_needs_confirmation",
    "needs_user_confirmation",
]


class DeepDiveEvidenceRef(BaseModel):
    source_type: str
    source_ref_id: int | None = None
    title: str
    file_rel_path: str | None = None
    symbol_name: str | None = None
    excerpt: str | None = None


class PortfolioProjectOverviewResponse(BaseModel):
    repository_id: int
    name: str
    full_name: str
    html_url: str
    description: str | None = None
    primary_language: str | None = None
    category: str
    clone_status: str
    has_analysis_snapshot: bool
    snapshot_id: int | None = None
    snapshot_version: int | None = None
    primary_architecture: str | None = None
    evidence_confidence: str | None = None
    detected_frameworks: list[str] = Field(default_factory=list)
    detected_databases: list[str] = Field(default_factory=list)
    ownership_type: str = "unconfirmed"
    completion_status: str = "unknown"
    verified_skills_count: int = 0
    latest_deep_dive_id: int | None = None
    latest_deep_dive_version: int | None = None
    latest_deep_dive_status: DeepDiveStatus | None = None
    latest_deep_dive_is_stale: bool = False


class DeepDiveClaimResponse(BaseModel):
    id: int
    deep_dive_id: int
    section_key: ClaimSectionKey
    claim_text: str
    classification: ClaimClassification
    evidence_refs: list[DeepDiveEvidenceRef] = Field(default_factory=list)
    user_status: ClaimUserStatus
    user_note: str | None = None
    is_metric_claim: bool
    is_ownership_claim: bool
    created_at: str
    updated_at: str


class DeepDiveClaimReviewRequest(BaseModel):
    user_status: ClaimUserStatus
    user_note: str | None = Field(default=None, max_length=1000)


class DeepDiveQuestionResponse(BaseModel):
    id: int
    deep_dive_id: int
    question_kind: QuestionKind
    category: str
    question_order: int
    question_text: str
    evidence_status: QuestionEvidenceStatus
    generated_concise_answer: str | None = None
    edited_concise_answer: str | None = None
    effective_concise_answer: str | None = None
    technical_reasoning: str | None = None
    tradeoff_explanation: str | None = None
    evidence_refs: list[DeepDiveEvidenceRef] = Field(default_factory=list)
    caveat_or_limitation: str | None = None
    follow_up_questions: list[str] = Field(default_factory=list)
    missing_info_prompt: str | None = None
    is_manually_edited: bool
    created_at: str
    updated_at: str


class DeepDiveQuestionUpdateRequest(BaseModel):
    edited_concise_answer: str | None = Field(default=None, max_length=4000)
    technical_reasoning: str | None = Field(default=None, max_length=3000)
    tradeoff_explanation: str | None = Field(default=None, max_length=3000)
    caveat_or_limitation: str | None = Field(default=None, max_length=2000)
    confirm_evidence: bool | None = None


class DeepDiveJobEmphasis(BaseModel):
    job_id: int | None = None
    job_title: str | None = None
    company_name: str | None = None
    supported_requirements: list[str] = Field(default_factory=list)
    partial_or_transferable: list[str] = Field(default_factory=list)
    unsupported_requirements: list[str] = Field(default_factory=list)
    recommended_focus_topics: list[str] = Field(default_factory=list)
    ranking_score: float | None = None
    disclaimer: str = (
        "Job emphasis adjusts question prioritization only; it NEVER adds unverified skills or metrics to project facts."
    )


class DeepDiveVersionSummary(BaseModel):
    id: int
    version_number: int
    status: DeepDiveStatus
    job_id: int | None = None
    job_title: str | None = None
    snapshot_id: int | None = None
    generation_mode: DeepDiveGenerationMode
    is_stale: bool
    approved_at: str | None = None
    created_at: str
    updated_at: str


class DeepDiveAuditLogResponse(BaseModel):
    id: int
    deep_dive_id: int
    repository_id: int
    action: str
    actor: str
    details: dict[str, Any] = Field(default_factory=dict)
    created_at: str


class ProjectDeepDiveDetailResponse(BaseModel):
    id: int
    repository_id: int
    repository_name: str
    repository_full_name: str
    repository_url: str
    job_id: int | None = None
    job_title: str | None = None
    snapshot_id: int | None = None
    snapshot_version: int | None = None
    version_number: int
    parent_version_id: int | None = None
    source_fingerprint: str
    is_stale: bool = False
    stale_reasons: list[str] = Field(default_factory=list)
    status: DeepDiveStatus
    generation_mode: DeepDiveGenerationMode
    model_name: str | None = None
    agent_run_id: int | None = None
    generated_pitch_30s: str
    edited_pitch_30s: str | None = None
    effective_pitch_30s: str
    pitch_30s_word_count: int
    generated_pitch_2m: str
    edited_pitch_2m: str | None = None
    effective_pitch_2m: str
    pitch_2m_word_count: int
    generated_architecture_md: str
    edited_architecture_md: str | None = None
    effective_architecture_md: str
    architecture_mermaid: str | None = None
    has_manual_edits: bool = False
    warnings: list[str] = Field(default_factory=list)
    job_emphasis: DeepDiveJobEmphasis = Field(default_factory=DeepDiveJobEmphasis)
    generation_notes: str | None = None
    claims: list[DeepDiveClaimResponse] = Field(default_factory=list)
    tradeoff_questions: list[DeepDiveQuestionResponse] = Field(default_factory=list)
    question_bank: list[DeepDiveQuestionResponse] = Field(default_factory=list)
    version_history: list[DeepDiveVersionSummary] = Field(default_factory=list)
    audit_logs: list[DeepDiveAuditLogResponse] = Field(default_factory=list)
    approved_at: str | None = None
    created_at: str
    updated_at: str


class ProjectDeepDiveGenerateRequest(BaseModel):
    repository_id: int = Field(..., ge=1)
    job_id: int | None = Field(default=None, ge=1)
    use_local_ollama: bool = False
    generation_notes: str | None = Field(default=None, max_length=1000)
    supersede_existing_approved: bool = True


class ProjectDeepDiveSectionsUpdateRequest(BaseModel):
    edited_pitch_30s: str | None = Field(default=None, max_length=2500)
    edited_pitch_2m: str | None = Field(default=None, max_length=6000)
    edited_architecture_md: str | None = Field(default=None, max_length=16000)
    generation_notes: str | None = Field(default=None, max_length=1000)


class ProjectDeepDiveApproveRequest(BaseModel):
    actor: str = Field(default="user", max_length=64)
    note: str | None = Field(default=None, max_length=1000)
    supersede_prior_approved: bool = True


class ProjectDeepDiveRegeneratePreviewResponse(BaseModel):
    repository_id: int
    existing_approved_id: int | None = None
    existing_approved_version: int | None = None
    existing_is_stale: bool = False
    stale_reasons: list[str] = Field(default_factory=list)
    existing_manual_edit_count: int = 0
    existing_confirmed_claims_count: int = 0
    preserved_note: str
    proposed_pitch_30s: str
    proposed_pitch_30s_words: int
    proposed_pitch_2m: str
    proposed_pitch_2m_words: int
    proposed_architecture_summary: str
    warnings: list[str] = Field(default_factory=list)
    job_emphasis: DeepDiveJobEmphasis = Field(default_factory=DeepDiveJobEmphasis)
