"""Pydantic v2 schemas for P11.03 Human Submission Handoff, Verification & Screenshot Proof."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.core.helpers import clean_optional_str
from app.schemas.form_analyzer import ATSPlatformChoice

VerificationStateChoice = Literal[
    "verified_submitted",
    "likely_submitted",
    "submission_status_unknown",
    "submission_failed",
    "not_submitted",
]
ConfirmationIdStatusChoice = Literal["detected", "not_detected", "user_entered"]
CaptureModeChoice = Literal["targeted_region", "viewport_fallback", "user_uploaded_manual"]


class PreSubmitReviewSummary(BaseModel):
    application_id: int
    job_id: int
    job_title: str
    company_name: str
    platform: ATSPlatformChoice
    target_url_redacted: str | None = None
    autofill_session_id: int | None = None
    approved_documents: list[dict[str, Any]] = Field(default_factory=list)
    populated_fields: list[dict[str, Any]] = Field(default_factory=list)
    manual_or_left_fields: list[dict[str, Any]] = Field(default_factory=list)
    legal_or_sensitive_fields: list[dict[str, Any]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    duplicate_detected: bool = False
    existing_verification_state: VerificationStateChoice | None = None
    existing_application_status: str | None = None
    duplicate_warning: str | None = None


class PreSubmitReviewRequest(BaseModel):
    application_id: int = Field(..., ge=1)
    autofill_session_id: int | None = Field(default=None, ge=1)
    allow_duplicate_override: bool = False
    duplicate_override_reason: str | None = Field(default=None, max_length=500)

    @field_validator("duplicate_override_reason")
    @classmethod
    def _clean_dup(cls, v: str | None) -> str | None:
        return clean_optional_str(v)


class SubmissionHandoffRequest(BaseModel):
    application_id: int = Field(..., ge=1)
    autofill_session_id: int | None = Field(default=None, ge=1)
    confirm_application_reviewed: bool = False
    authorize_post_observation: bool = True
    allowed_form_action_path: str | None = Field(default=None, max_length=500)
    allow_duplicate_override: bool = False
    duplicate_override_reason: str | None = Field(default=None, max_length=500)

    @field_validator("allowed_form_action_path", "duplicate_override_reason")
    @classmethod
    def _clean_opt(cls, v: str | None) -> str | None:
        return clean_optional_str(v)


class BrowserVerifyRequest(BaseModel):
    user_confirmed_submitted: bool = False
    capture_screenshot_preview: bool = True
    update_application_lifecycle: bool = False


class ManualVerificationRequest(BaseModel):
    verification_state: VerificationStateChoice
    user_confirmed_submitted: bool = False
    confirmation_id: str | None = Field(default=None, max_length=120)
    confirmation_url: str | None = Field(default=None, max_length=1500)
    notes: str | None = Field(default=None, max_length=2000)
    update_application_lifecycle: bool = False

    @field_validator("confirmation_id", "confirmation_url", "notes")
    @classmethod
    def _clean_m(cls, v: str | None) -> str | None:
        return clean_optional_str(v)


class ConfirmationIdUpdateRequest(BaseModel):
    confirmation_id: str = Field(..., min_length=2, max_length=120)
    note: str | None = Field(default=None, max_length=500)

    @field_validator("confirmation_id", "note")
    @classmethod
    def _clean_cid(cls, v: str | None) -> str | None:
        return clean_optional_str(v)


class ProofApprovalRequest(BaseModel):
    approve: bool
    note: str | None = Field(default=None, max_length=500)

    @field_validator("note")
    @classmethod
    def _clean_pn(cls, v: str | None) -> str | None:
        return clean_optional_str(v)


class ManualProofUploadRequest(BaseModel):
    filename: str = Field(..., min_length=1, max_length=200)
    content_base64: str = Field(..., min_length=4)
    note: str | None = Field(default=None, max_length=500)

    @field_validator("filename", "note")
    @classmethod
    def _clean_mp(cls, v: str | None) -> str | None:
        return clean_optional_str(v)


class SubmissionProofArtifactResponse(BaseModel):
    id: int
    application_id: int
    verification_id: int
    platform: ATSPlatformChoice
    capture_mode: CaptureModeChoice
    preview_rel_path: str | None = None
    saved_rel_path: str | None = None
    image_url: str
    screenshot_sha256: str
    file_size_bytes: int
    redaction_status: str
    user_approved: bool
    user_rejected: bool
    approved_at: str | None = None
    capture_notes: str | None = None
    captured_at: str
    created_at: str


class SubmissionVerificationEventResponse(BaseModel):
    id: int
    verification_id: int
    application_id: int
    event_type: str
    verification_state: VerificationStateChoice
    actor: str
    notes: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    created_at: str


class SubmissionVerificationResponse(BaseModel):
    id: int
    application_id: int
    job_id: int
    autofill_session_id: int | None = None
    snapshot_id: int | None = None
    platform: ATSPlatformChoice
    target_origin: str | None = None
    confirmation_url_redacted: str | None = None
    verification_state: VerificationStateChoice
    user_confirmed_submitted: bool
    submission_observed_flag: bool
    submission_http_status: int | None = None
    employer_confirmation_detected: bool
    user_manually_verified: bool
    pre_submit_review_confirmed: bool
    pre_submit_summary: dict[str, Any] = Field(default_factory=dict)
    confirmation_id: str | None = None
    confirmation_id_status: ConfirmationIdStatusChoice
    confirmation_id_source: str | None = None
    confirmation_id_confidence: str | None = None
    evidence_signals: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    failure_or_unknown_reason: str | None = None
    duplicate_override_confirmed: bool
    duplicate_override_reason: str | None = None
    application_updated: bool
    created_at: str
    updated_at: str
    proofs: list[SubmissionProofArtifactResponse] = Field(default_factory=list)
    events: list[SubmissionVerificationEventResponse] = Field(default_factory=list)


class SubmissionWorkspaceResponse(BaseModel):
    application_id: int
    job_id: int
    current_application_status: str
    browser_live_for_active_session: bool
    duplicate_submitted_exists: bool
    unknown_submission_exists: bool
    retry_block_warning: str | None = None
    verifications: list[SubmissionVerificationResponse] = Field(default_factory=list)
    latest_verification: SubmissionVerificationResponse | None = None
