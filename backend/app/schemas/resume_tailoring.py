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
