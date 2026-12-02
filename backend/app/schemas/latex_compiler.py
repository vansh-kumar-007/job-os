"""Pydantic schemas for P7.01 Portable LaTeX Compiler Diagnostics & Baseline Compilation."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

CompilerKind = Literal["tectonic", "miktex_portable", "unavailable"]
CompilerRunStatus = Literal[
    "succeeded",
    "failed",
    "timeout",
    "security_blocked",
    "bundle_unavailable",
    "compiler_unavailable",
    "awaiting_original_resume",
]


class LatexCompilerStatusResponse(BaseModel):
    compiler_kind: CompilerKind
    executable_found: bool
    executable_path: str | None = None
    executable_sha256: str | None = None
    version: str | None = None
    fallback_available: bool = False
    fallback_path: str | None = None
    tectonic_cache_dir: str
    latex_temp_dir: str
    logs_dir: str
    bundle_cached: bool
    bundle_cache_bytes: int
    c_drive_clean: bool
    poppler_available: bool
    poppler_pdftoppm_path: str | None = None
    ready_for_offline_compile: bool
    manual_prerequisite_notice: str | None = None
    checked_at: str


class LatexCompilerRunResponse(BaseModel):
    id: int
    compiler_kind: CompilerKind
    compiler_version: str | None = None
    executable_path: str | None = None
    executable_sha256: str | None = None
    run_kind: str
    source_resume_doc_id: int | None = None
    source_tex_sha256: str | None = None
    status: CompilerRunStatus
    output_pdf_rel_path: str | None = None
    output_pdf_sha256: str | None = None
    output_pdf_bytes: int | None = None
    page_count: int | None = None
    paper_size: str | None = None
    page_dimensions: str | None = None
    extracted_text_sample: str | None = None
    preview_rel_paths: list[str] = Field(default_factory=list)
    log_rel_path: str | None = None
    warnings: list[str] = Field(default_factory=list)
    error_code: str | None = None
    error_summary: str | None = None
    duration_ms: int | None = None
    created_at: str


class BaselineResumeCompareResponse(BaseModel):
    compiler_run: LatexCompilerRunResponse
    original_resume_found: bool
    original_tex_doc_id: int | None = None
    original_pdf_doc_id: int | None = None
    original_tex_sha256: str | None = None
    original_pdf_sha256: str | None = None
    original_pdf_page_count: int | None = None
    compiled_pdf_page_count: int | None = None
    text_overlap_ratio: float | None = None
    original_source_unmodified: bool = True
    notes: str | None = None
