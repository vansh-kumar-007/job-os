"""Pydantic v2 schemas for P7.05B Evidence-Backed Job-Specific Cover Letter Generator."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

CoverLetterTone = Literal["professional_direct", "confident_natural", "concise"]
CoverLetterReviewStatus = Literal["draft", "reviewed", "approved", "rejected"]


class CoverLetterEvidenceItem(BaseModel):
    evidence_key: str
    source_type: str
    source_ref_id: int | None = None
    source_title: str
    supporting_excerpt: str | None = None
    jd_requirement_id: int | None = None
    verification_level: Literal["verified", "user_confirmed", "user_supplied"] = "verified"


class CoverLetterCompanyClaimCitation(BaseModel):
    claim_id: int
    claim_category: str
    claim_text: str
    confidence_level: Literal["Verified", "Likely", "Unverified"]
    verification_status: str
    source_url: str
    included_in_draft: bool
    exclusion_reason: str | None = None


class CoverLetterGenerateRequest(BaseModel):
    tailored_version_id: int | None = Field(default=None, ge=1)
    tone: CoverLetterTone = "professional_direct"
    user_motivation: str | None = Field(default=None, max_length=1500)
    include_likely_company_claims: bool = True
    exclude_unverified_company_claims: bool = True
    use_local_ollama: bool = False


class CoverLetterEditRequest(BaseModel):
    user_edited_content_md: str = Field(..., min_length=20, max_length=12000)
    review_note: str | None = Field(default=None, max_length=600)


class CoverLetterApproveRequest(BaseModel):
    approve: bool = True
    allow_ungrounded_ack: bool = False
    application_id: int | None = Field(default=None, ge=1)
    reason: str | None = Field(default=None, max_length=800)


class CoverLetterAuditLogResponse(BaseModel):
    id: int
    cover_letter_id: int
    job_id: int
    action: str
    actor: str
    details: dict[str, Any] = Field(default_factory=dict)
    created_at: str


class CoverLetterResponse(BaseModel):
    id: int
    job_id: int
    company_id: int | None = None
    tailored_version_id: int | None = None
    agent_run_id: int | None = None
    version_number: int
    tone: CoverLetterTone
    provider: str
    model_name: str | None = None
    candidate_name: str | None = None
    user_motivation: str | None = None
    generated_content_md: str
    generated_content_txt: str
    user_edited_content_md: str | None = None
    active_content_md: str
    active_content_txt: str
    generated_sha256: str
    edited_sha256: str | None = None
    evidence_manifest: list[CoverLetterEvidenceItem] = Field(default_factory=list)
    company_claims: list[CoverLetterCompanyClaimCitation] = Field(default_factory=list)
    ungrounded_sentences: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    review_status: CoverLetterReviewStatus
    approved_by_user: bool
    approved_at: str | None = None
    linked_application_id: int | None = None
    artifact_folder_rel_path: str
    markdown_rel_path: str
    text_rel_path: str
    evidence_manifest_rel_path: str
    created_at: str
    updated_at: str


class CoverLetterWorkspaceResponse(BaseModel):
    job_id: int
    job_title: str
    company_name: str
    company_id: int | None = None
    approved_tailored_versions_count: int = 0
    latest_approved_version_id: int | None = None
    verified_claims_available: int = 0
    likely_claims_available: int = 0
    unverified_claims_excluded: int = 0
    cover_letters: list[CoverLetterResponse] = Field(default_factory=list)
    audit_logs: list[CoverLetterAuditLogResponse] = Field(default_factory=list)
