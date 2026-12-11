"""Pydantic v2 schemas for P11.02 Approval-Gated Playwright Autofill Runner."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.core.helpers import clean_optional_str
from app.schemas.form_analyzer import ATSPlatformChoice, BrowserAvailabilityResponse

AutofillSessionStatus = Literal[
    "ready_for_review",
    "awaiting_approval",
    "approved",
    "filling",
    "paused_for_human",
    "filled_pending_review",
    "blocked",
    "cancelled",
    "expired",
]

FieldApprovalDecision = Literal[
    "pending",
    "approved",
    "rejected",
    "manual_required",
    "leave_blank",
]

FieldExecutionStatus = Literal[
    "pending",
    "filled",
    "uploaded",
    "skipped",
    "manual_required",
    "blocked",
    "failed",
]

DocumentKindChoice = Literal[
    "resume_tailored_version",
    "resume_document",
    "cover_letter",
    "certification_attachment",
]


def mask_sensitive_value(value: str | None, canonical_type: str) -> str | None:
    """Return display-masked representation for sensitive/contact fields without exposing secrets."""
    if not value:
        return None
    v = str(value).strip()
    if not v:
        return None
    if canonical_type in {"phone"}:
        if len(v) <= 4:
            return "****"
        return f"{'*' * (len(v) - 4)}{v[-4:]}"
    if canonical_type in {"email"} and "@" in v:
        local, dom = v.split("@", 1)
        head = local[:2] if len(local) >= 2 else local[:1]
        return f"{head}***@{dom}"
    if canonical_type in {
        "work_authorization",
        "sponsorship",
        "demographic_eeoc",
        "salary_expectation",
        "legal_declaration",
        "consent_terms",
        "electronic_signature",
        "otp_verification",
    }:
        return "[SENSITIVE — MANUAL ONLY]" if len(v) <= 3 else f"[PROTECTED ({len(v)} chars)]"
    return v


class EligibleDocumentCandidate(BaseModel):
    document_kind: DocumentKindChoice
    source_record_id: int
    display_label: str
    original_filename: str
    version_label: str | None = None
    stored_rel_path: str
    live_sha256: str | None = None
    expected_sha256: str | None = None
    file_exists: bool
    file_size_bytes: int | None = None
    file_extension: str | None = None
    p705_status: str | None = None
    p704_qa_run_id: int | None = None
    p704_qa_status: str | None = None
    qa_verified: bool
    hash_verified: bool
    is_stale: bool
    is_eligible_for_autofill: bool
    preferred_resume: bool = False
    block_reason: str | None = None
    warnings: list[str] = Field(default_factory=list)


class AutofillPrepareRequest(BaseModel):
    application_id: int = Field(..., ge=1)
    snapshot_id: int | None = Field(default=None, ge=1)
    visible_browser: bool = True


class FieldApprovalUpdateItem(BaseModel):
    session_field_id: int = Field(..., ge=1)
    approval_status: FieldApprovalDecision
    approved_value: str | None = Field(default=None, max_length=4000)
    user_edited: bool = False

    @field_validator("approved_value")
    @classmethod
    def _clean_val(cls, v: str | None) -> str | None:
        return clean_optional_str(v)


class BatchFieldApprovalRequest(BaseModel):
    decisions: list[FieldApprovalUpdateItem] = Field(..., min_length=1)


class DocumentApprovalRequest(BaseModel):
    session_field_id: int = Field(..., ge=1)
    document_kind: DocumentKindChoice
    source_record_id: int = Field(..., ge=1)
    approve: bool = True


class SessionApproveRequest(BaseModel):
    confirm_exact_application: bool = False
    confirm_values_reviewed: bool = False
    ttl_minutes: int = Field(default=15, ge=1, le=60)


class SessionExecuteRequest(BaseModel):
    approval_token: str = Field(..., min_length=16, max_length=256)
    target_url: str | None = Field(default=None, max_length=2000)

    @field_validator("target_url")
    @classmethod
    def _clean_turl(cls, v: str | None) -> str | None:
        return clean_optional_str(v)


class SessionPauseRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class SessionResumeRequest(BaseModel):
    confirm_human_step_completed: bool = False
    note: str | None = Field(default=None, max_length=500)


class SessionCancelRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class AutofillDocumentApprovalResponse(BaseModel):
    id: int
    session_id: int
    session_field_id: int
    document_kind: DocumentKindChoice
    source_record_id: int
    display_label: str
    original_filename: str
    version_label: str | None = None
    stored_rel_path: str
    expected_sha256: str
    verified_file_size_bytes: int
    p705_status: str | None = None
    p704_qa_run_id: int | None = None
    p704_qa_status: str | None = None
    qa_verified: bool
    is_stale: bool
    validation_warnings: list[str] = Field(default_factory=list)
    approval_status: Literal["pending", "approved", "rejected"]
    approved_at: str | None = None
    upload_status: Literal["pending", "uploaded", "blocked", "skipped", "failed"]
    created_at: str
    updated_at: str


class AutofillSessionFieldResponse(BaseModel):
    id: int
    session_id: int
    snapshot_field_id: int
    field_order: int
    stable_field_key: str
    label: str
    canonical_field_type: str
    control_type: str
    required_status: Literal["required", "optional", "uncertain"]
    source_entity: str | None = None
    source_field: str | None = None
    source_record_id: int | None = None
    source_label: str | None = None
    mapping_confidence: str
    is_sensitive_or_legal: bool
    is_upload_field: bool
    always_manual_only: bool = False
    proposed_value: str | None = None
    proposed_value_masked: str | None = None
    approved_value: str | None = None
    approved_value_masked: str | None = None
    user_edited: bool
    approval_status: FieldApprovalDecision
    execution_status: FieldExecutionStatus
    execution_message: str | None = None
    warnings: list[str] = Field(default_factory=list)
    option_labels: list[str] = Field(default_factory=list)
    accepted_file_types: list[str] = Field(default_factory=list)
    document_approval: AutofillDocumentApprovalResponse | None = None
    updated_at: str


class AutofillSessionEventResponse(BaseModel):
    id: int
    session_id: int
    event_type: str
    from_status: str | None = None
    to_status: str | None = None
    actor: str
    reason: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    created_at: str


class AutofillSessionDetailResponse(BaseModel):
    id: int
    application_id: int
    job_id: int
    snapshot_id: int
    platform: ATSPlatformChoice
    target_origin: str
    target_url_redacted: str
    schema_sha256: str
    candidate_data_fingerprint: str
    status: AutofillSessionStatus
    pause_reason_code: str | None = None
    pause_reason_detail: str | None = None
    visible_browser: bool
    has_active_token: bool
    token_consumed: bool
    approved_at: str | None = None
    approval_expires_at: str | None = None
    token_consumed_at: str | None = None
    populated_fields_count: int
    manual_required_count: int
    skipped_fields_count: int
    failed_fields_count: int
    warnings: list[str] = Field(default_factory=list)
    last_step_label: str | None = None
    browser_engine: str | None = None
    playwright_version: str | None = None
    recovery_note: str | None = None
    browser_live: bool = False
    can_submit_manually_in_browser: bool = False
    created_at: str
    updated_at: str
    fields: list[AutofillSessionFieldResponse] = Field(default_factory=list)
    events: list[AutofillSessionEventResponse] = Field(default_factory=list)


class SessionApproveResponse(BaseModel):
    session: AutofillSessionDetailResponse
    approval_token: str
    expires_at: str
    binding_summary: dict[str, Any]


class AutofillWorkspaceResponse(BaseModel):
    application_id: int
    job_id: int
    job_title: str
    company_name: str
    browser_availability: BrowserAvailabilityResponse
    eligible_documents: list[EligibleDocumentCandidate] = Field(default_factory=list)
    sessions: list[AutofillSessionDetailResponse] = Field(default_factory=list)
    active_session: AutofillSessionDetailResponse | None = None
