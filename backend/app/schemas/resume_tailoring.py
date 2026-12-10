"""Pydantic v2 schemas for P7.03 Format-Preserving Evidence-Backed LaTeX Tailoring."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


TailorRunStatus = Literal[
    "draft_review",
    "approved_ready",
    "compiled",
    "compile_failed",
    "awaiting_original_resume",
]

SpanKind = Literal[
    "summary_text",
    "skill_list",
    "bullet_text",
    "project_highlight",
    "manual_review_only",
]

ChangeReviewStatus = Literal[
    "pending",
    "approved",
    "edited_approved",
    "rejected",
    "manual_review_required",
]

CompileVersionStatus = Literal[
    "succeeded",
    "failed",
    "bundle_not_cached",
    "compiler_unavailable",
    "security_blocked",
]

ResumeVersionStatus = Literal[
    "draft",
    "changes_reviewed",
    "ready_for_qa",
    "qa_passed",
    "qa_warning",
    "approved",
    "released",
    "rejected",
    "needs_revision",
    "superseded",
]

VersionTransitionAction = Literal[
    "mark_changes_reviewed",
    "mark_ready_for_qa",
    "approve",
    "release",
    "reject",
    "request_revision",
    "supersede",
]


class DiffSummaryChangeItem(BaseModel):
    change_id: int
    section_name: str
    span_kind: SpanKind
    change_status: ChangeReviewStatus
    original_text: str
    applied_text: str
    jd_requirement_id: int | None = None
    evidence_map_id: int | None = None
    evidence_source_type: str
    evidence_source_ref_id: int | None = None
    evidence_summary: str
    rationale: str


class ResumeVersionDiffSummary(BaseModel):
    version_id: int
    version_number: int
    job_id: int
    tailor_run_id: int
    baseline_tex_doc_id: int | None = None
    baseline_pdf_doc_id: int | None = None
    baseline_tex_sha256: str
    parent_version_id: int | None = None
    parent_version_number: int | None = None
    jd_extraction_run_id: int | None = None
    sections_modified: list[str] = Field(default_factory=list)
    bullets_changed: list[DiffSummaryChangeItem] = Field(default_factory=list)
    skills_added: list[str] = Field(default_factory=list)
    skills_removed: list[str] = Field(default_factory=list)
    proposed_vs_rejected: dict[str, int] = Field(default_factory=dict)
    evidence_links: list[dict[str, Any]] = Field(default_factory=list)
    baseline_page_count: int | None = None
    tailored_page_count: int | None = None
    page_count_delta: int | None = None
    qa_status: str | None = None
    qa_run_id: int | None = None
    warnings: list[str] = Field(default_factory=list)
    markdown_summary: str = ""
    generated_at: str


class ResumeVersionApprovalEventResponse(BaseModel):
    id: int
    version_id: int
    job_id: int
    event_type: str
    from_status: str | None = None
    to_status: str
    actor: str
    qa_run_id: int | None = None
    pdf_sha256: str | None = None
    acknowledged_warnings: list[str] = Field(default_factory=list)
    reason: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    created_at: str


class ParsedLatexSpanResponse(BaseModel):
    span_id: str
    section_name: str
    span_kind: SpanKind
    start_offset: int
    end_offset: int
    preview_text: str


class ResumeTailorChangeResponse(BaseModel):
    id: int
    tailor_run_id: int
    job_id: int
    change_order: int
    span_id: str
    section_name: str
    span_kind: SpanKind
    start_offset: int
    end_offset: int
    original_text: str
    proposed_text: str
    user_edited_text: str | None = None
    effective_text: str
    jd_requirement_id: int | None = None
    evidence_map_id: int | None = None
    evidence_source_type: str
    evidence_source_ref_id: int | None = None
    evidence_summary: str
    rationale: str
    change_status: ChangeReviewStatus
    reviewer_note: str | None = None
    created_at: str
    updated_at: str


class ResumeTailoredVersionResponse(BaseModel):
    id: int
    job_id: int
    tailor_run_id: int
    company_id: int | None = None
    version_number: int
    version_folder_rel_path: str
    tailored_tex_rel_path: str
    tailored_tex_sha256: str
    baseline_tex_sha256: str
    baseline_tex_unmodified: bool
    preamble_preserved: bool
    compiled_pdf_rel_path: str | None = None
    compiled_pdf_sha256: str | None = None
    compiler_run_id: int | None = None
    compile_status: CompileVersionStatus
    baseline_page_count: int | None = None
    tailored_page_count: int | None = None
    page_overflow_warning: bool
    paper_size: str | None = None
    page_dimensions: str | None = None
    preview_rel_paths: list[str] = Field(default_factory=list)
    diff_patch_rel_path: str
    change_plan_rel_path: str
    evidence_manifest_rel_path: str
    build_metadata_rel_path: str
    qa_warnings: list[str] = Field(default_factory=list)
    approved_by_user: bool
    parent_version_id: int | None = None
    jd_extraction_run_id: int | None = None
    latest_qa_run_id: int | None = None
    latest_qa_status: str | None = None
    version_status: ResumeVersionStatus = "draft"
    approved_pdf_sha256: str | None = None
    live_pdf_sha256: str | None = None
    pdf_hash_matches_approval: bool = False
    qa_stale_due_to_hash: bool = False
    approved_by: str | None = None
    approved_at: str | None = None
    released_at: str | None = None
    linked_application_id: int | None = None
    acknowledged_warnings: list[str] = Field(default_factory=list)
    decision_reason: str | None = None
    superseded_by_version_id: int | None = None
    diff_summary: ResumeVersionDiffSummary | None = None
    updated_at: str | None = None
    created_at: str


class ResumeTailorRunResponse(BaseModel):
    id: int
    job_id: int
    company_id: int | None = None
    baseline_pair_id: int | None = None
    baseline_tex_doc_id: int | None = None
    baseline_pdf_doc_id: int | None = None
    baseline_tex_sha256: str | None = None
    agent_run_id: int | None = None
    provider: str
    model_name: str | None = None
    status: TailorRunStatus
    preamble_sha256: str | None = None
    unparseable_blocks_count: int
    warnings: list[str] = Field(default_factory=list)
    parsed_structure: dict[str, Any] = Field(default_factory=dict)
    changes: list[ResumeTailorChangeResponse] = Field(default_factory=list)
    unified_diff_preview: str = ""
    created_at: str
    updated_at: str


class ResumeTailoringWorkspaceResponse(BaseModel):
    job_id: int
    job_title: str
    company_name: str
    baseline_found: bool
    baseline_tex_doc_id: int | None = None
    baseline_pdf_doc_id: int | None = None
    baseline_tex_sha256: str | None = None
    baseline_pdf_page_count: int | None = None
    baseline_preview_count: int = 0
    latest_run: ResumeTailorRunResponse | None = None
    versions: list[ResumeTailoredVersionResponse] = Field(default_factory=list)


class GenerateTailorDraftRequest(BaseModel):
    use_local_ollama: bool = False
    max_changes: int = Field(default=6, ge=1, le=20)
    allow_user_edits_preserve: bool = False


class ReviewTailorChangeRequest(BaseModel):
    decision: Literal["approved", "edited_approved", "rejected"]
    user_edited_text: str | None = Field(default=None, max_length=4000)
    reviewer_note: str | None = Field(default=None, max_length=1000)


class CompileTailoredVersionRequest(BaseModel):
    compile_even_with_zero_approved_changes: bool = False
    only_cached_latex: bool = False
    timeout_seconds: int = Field(default=90, ge=5, le=240)
    parent_version_id: int | None = None


class ResumeVersionTransitionRequest(BaseModel):
    action: VersionTransitionAction
    actor: str = Field(default="user", min_length=1, max_length=80)
    reason: str | None = Field(default=None, max_length=1000)
    acknowledge_warnings: bool = False
    acknowledged_warnings: list[str] = Field(default_factory=list)
    application_id: int | None = None
    supersede_prior_approved: bool = True
    superseded_by_version_id: int | None = None


class ResumeVersionDetailResponse(BaseModel):
    version: ResumeTailoredVersionResponse
    diff_summary: ResumeVersionDiffSummary
    events: list[ResumeVersionApprovalEventResponse] = Field(default_factory=list)


class ResumeVersionComparisonResponse(BaseModel):
    job_id: int
    version_a_id: int
    version_a_number: int
    version_b_id: int
    version_b_number: int
    preamble_identical: bool
    page_count_a: int | None = None
    page_count_b: int | None = None
    page_count_delta: int | None = None
    qa_status_a: str | None = None
    qa_status_b: str | None = None
    version_status_a: ResumeVersionStatus
    version_status_b: ResumeVersionStatus
    skills_only_in_a: list[str] = Field(default_factory=list)
    skills_only_in_b: list[str] = Field(default_factory=list)
    unified_tex_diff: str
    diff_summary_a: ResumeVersionDiffSummary
    diff_summary_b: ResumeVersionDiffSummary
    changes_summary: str
