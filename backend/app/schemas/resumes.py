"""Pydantic schemas for P5.01 Original Resume Vault (PDF + LaTeX) & Fact Review."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.core.helpers import clean_optional_str

ResumeFileKind = Literal["pdf", "tex"]
ResumeExtractionStatus = Literal["pending", "completed", "scanned_manual_review", "failed"]
ResumeConsistencyStatus = Literal[
    "single_file_only",
    "consistent",
    "minor_differences",
    "discrepancies_found",
]
ResumeFactType = Literal[
    "education",
    "skill",
    "project",
    "internship",
    "experience",
    "certification",
    "award",
    "achievement",
    "portfolio_link",
]
ResumeFactStatus = Literal["pending_review", "approved", "edited_approved", "rejected"]
FactReviewDecision = Literal["approve", "reject"]


class ResumeUploadRequest(BaseModel):
    """JSON-safe base64 upload for original resume PDF or LaTeX source file."""

    filename: str = Field(..., min_length=1, max_length=200)
    content_base64: str = Field(..., min_length=4)
    file_kind: ResumeFileKind | None = None
    pair_id: int | None = Field(default=None, ge=1)
    title: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("filename")
    @classmethod
    def _clean_filename(cls, value: str) -> str:
        cleaned = clean_optional_str(value)
        if not cleaned:
            raise ValueError("filename is required.")
        return cleaned

    @field_validator("title", "notes")
    @classmethod
    def _clean_opt(cls, value: str | None) -> str | None:
        return clean_optional_str(value)


class ResumeAssociateRequest(BaseModel):
    """Associate an uploaded PDF and LaTeX source into a single versioned resume pair."""

    pdf_doc_id: int | None = Field(default=None, ge=1)
    tex_doc_id: int | None = Field(default=None, ge=1)
    title: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("title", "notes")
    @classmethod
    def _clean_opt(cls, value: str | None) -> str | None:
        return clean_optional_str(value)


class ResumeDocumentResponse(BaseModel):
    """Metadata, integrity SHA-256, and extraction details for one immutable original upload."""

    id: int
    version_number: int
    version_label: str
    file_kind: ResumeFileKind
    original_filename: str
    stored_rel_path: str
    mime_type: str
    file_size_bytes: int
    sha256_checksum: str
    extraction_status: ResumeExtractionStatus
    extraction_error: str | None = None
    extracted_text_rel_path: str | None = None
    extracted_meta_rel_path: str | None = None
    preview_rel_paths: list[str] = Field(default_factory=list)
    preview_urls: list[str] = Field(default_factory=list)
    download_url: str
    page_count: int | None = None
    is_scanned_suspect: bool = False
    parsed_metadata: dict[str, Any] = Field(default_factory=dict)
    security_warnings: list[str] = Field(default_factory=list)
    extracted_text_preview: str = ""
    uploaded_at: str
    created_at: str


class ResumeExtractedFactResponse(BaseModel):
    """Candidate profile/skill/project fact extracted for explicit user review before promotion."""

    id: int
    pair_id: int
    document_id: int
    fact_type: ResumeFactType
    source_kind: ResumeFileKind
    page_number: int | None = None
    section_name: str | None = None
    label: str
    fact_payload: dict[str, Any] = Field(default_factory=dict)
    source_excerpt: str | None = None
    confidence: Literal["high", "medium", "low"]
    review_status: ResumeFactStatus
    promoted_entity_type: str | None = None
    promoted_entity_id: int | None = None
    reviewer_notes: str | None = None
    reviewed_at: str | None = None
    created_at: str
    updated_at: str


class ResumeFactReviewRequest(BaseModel):
    """User confirmation to approve, edit+approve, or reject an extracted resume fact."""

    decision: FactReviewDecision
    edited_label: str | None = Field(default=None, max_length=250)
    edited_payload: dict[str, Any] | None = None
    reviewer_notes: str | None = Field(default=None, max_length=1000)

    @field_validator("edited_label", "reviewer_notes")
    @classmethod
    def _clean_opt(cls, value: str | None) -> str | None:
        return clean_optional_str(value)


class ResumePairResponse(BaseModel):
    """One versioned Master Resume entry bundling original PDF + optional editable .tex."""

    id: int
    version_number: int
    version_label: str
    title: str
    is_active: bool
    consistency_status: ResumeConsistencyStatus
    consistency_report: dict[str, Any] = Field(default_factory=dict)
    notes: str | None = None
    pdf_document: ResumeDocumentResponse | None = None
    tex_document: ResumeDocumentResponse | None = None
    facts_summary: dict[str, int] = Field(default_factory=dict)
    created_at: str
    updated_at: str


class ResumePairDetailResponse(ResumePairResponse):
    """Full Resume Vault version view including extracted facts and profile diff highlights."""

    extracted_facts: list[ResumeExtractedFactResponse] = Field(default_factory=list)
    profile_comparison: dict[str, Any] = Field(default_factory=dict)
