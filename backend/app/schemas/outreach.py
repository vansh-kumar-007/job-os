"""Pydantic v2 schemas for P10.02 Truthful Personalized Outreach & Follow-Up Drafter."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.core.helpers import clean_optional_str, validate_iso_date
from app.schemas.contacts import ContactDetailResponse, InteractionChannel, RelationshipStatus

OutreachPurpose = Literal[
    "cold_recruiter_intro",
    "cold_hiring_manager_intro",
    "alumni_networking",
    "connection_request",
    "referral_request",
    "job_opportunity_enquiry",
    "application_follow_up",
    "post_application_follow_up",
    "interview_follow_up",
    "thank_you",
    "post_conversation_follow_up",
    "reconnect",
]

OutreachChannel = Literal[
    "email",
    "linkedin_connection",
    "linkedin_message",
    "follow_up",
]

OutreachTone = Literal[
    "professional_direct",
    "warm_conversational",
    "concise",
    "formal",
]

OutreachLength = Literal["short", "medium", "standard"]

OutreachProviderMode = Literal["deterministic", "ollama", "gemini_free"]

OutreachDraftStatus = Literal[
    "draft",
    "edited",
    "ready_to_send",
    "confirmed_sent",
    "archived",
]


class OutreachEvidenceRef(BaseModel):
    evidence_key: str
    source_type: str
    source_id: int | None = None
    source_title: str
    supporting_excerpt: str | None = None
    confidence_or_level: str | None = None
    source_url: str | None = None


class OutreachExcludedClaim(BaseModel):
    source_type: str
    excerpt: str
    reason: str


class OutreachDraftVersionItem(BaseModel):
    id: int
    draft_id: int
    version_number: int
    subject_snapshot: str | None = None
    body_snapshot: str
    provider: str
    edit_kind: str
    change_note: str | None = None
    created_at: str


class OutreachDraftAuditLogItem(BaseModel):
    id: int
    draft_id: int
    action: str
    details: dict[str, Any] = Field(default_factory=dict)
    created_at: str


class OutreachPendingCloudApproval(BaseModel):
    run_id: int
    approval_token: str | None = None
    provider: str = "gemini_free"
    model_name: str | None = None
    privacy_gate_status: str
    sanitized_payload: dict[str, Any] = Field(default_factory=dict)
    redacted_fields: list[str] = Field(default_factory=list)
    excluded_fields: list[str] = Field(default_factory=list)
    provider_terms_notice: str | None = None
    block_reason: str | None = None


class OutreachDraftGenerateRequest(BaseModel):
    contact_id: int = Field(..., ge=1)
    company_id: int | None = Field(default=None, ge=1)
    job_id: int | None = Field(default=None, ge=1)
    application_id: int | None = Field(default=None, ge=1)
    purpose: OutreachPurpose
    channel: OutreachChannel = "email"
    tone: OutreachTone = "professional_direct"
    length_preference: OutreachLength = "medium"
    user_talking_points: str | None = Field(default=None, max_length=2500)
    provider_mode: OutreachProviderMode = "deterministic"
    model_name: str | None = Field(default=None, max_length=120)
    approval_token: str | None = Field(default=None, max_length=128)
    confirm_external_data_warning: bool = False


class OutreachCloudApproveRequest(BaseModel):
    approve: bool = True
    approval_token: str = Field(..., min_length=8, max_length=128)
    confirm_external_data_warning: bool = False
    decision_note: str | None = Field(default=None, max_length=300)
    sanitized_payload_override: dict[str, Any] | None = None
    draft_request: OutreachDraftGenerateRequest


class OutreachDraftEditRequest(BaseModel):
    edited_subject: str | None = Field(default=None, max_length=300)
    edited_body: str = Field(..., min_length=5, max_length=12000)
    status: Literal["draft", "edited", "ready_to_send", "archived"] | None = None
    change_note: str | None = Field(default=None, max_length=300)

    @field_validator("edited_body")
    @classmethod
    def _clean_body(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 5:
            raise ValueError("Edited message body must contain at least 5 characters.")
        return cleaned


class OutreachConfirmSentRequest(BaseModel):
    channel: InteractionChannel | None = None
    sent_at: str | None = None
    interaction_summary: str | None = Field(default=None, max_length=400)
    outcome: str | None = Field(default=None, max_length=300)
    private_notes: str | None = Field(default=None, max_length=2000)
    follow_up_required: bool = False
    schedule_follow_up_date: str | None = None
    schedule_follow_up_title: str | None = Field(default=None, max_length=200)
    complete_follow_up_id: int | None = Field(default=None, ge=1)
    new_relationship_status: RelationshipStatus | None = None

    @field_validator("schedule_follow_up_date")
    @classmethod
    def _check_date(cls, v: str | None) -> str | None:
        cleaned = clean_optional_str(v)
        if cleaned is None:
            return None
        return validate_iso_date(cleaned, "schedule_follow_up_date")


class OutreachDraftSummaryResponse(BaseModel):
    id: int
    contact_id: int
    contact_name: str
    company_id: int | None = None
    company_name: str | None = None
    job_id: int | None = None
    job_title: str | None = None
    application_id: int | None = None
    purpose: OutreachPurpose
    purpose_label: str
    channel: OutreachChannel
    tone: OutreachTone
    length_preference: OutreachLength
    provider: Literal["deterministic", "local_llm", "cloud_llm_with_consent"]
    model_name: str | None = None
    agent_run_id: int | None = None
    status: OutreachDraftStatus
    effective_subject: str | None = None
    effective_body: str
    char_count: int
    current_version_number: int
    has_manual_edits: bool
    confirmed_sent_at: str | None = None
    confirmed_interaction_id: int | None = None
    missing_context_warning_count: int = 0
    ungrounded_warning_count: int = 0
    created_at: str
    updated_at: str


class OutreachDraftDetailResponse(OutreachDraftSummaryResponse):
    user_talking_points: str | None = None
    generated_subject: str | None = None
    generated_body: str
    edited_subject: str | None = None
    edited_body: str | None = None
    generated_sha256: str
    edited_sha256: str | None = None
    evidence_refs: list[OutreachEvidenceRef] = Field(default_factory=list)
    missing_context_warnings: list[str] = Field(default_factory=list)
    ungrounded_warnings: list[str] = Field(default_factory=list)
    excluded_claims: list[OutreachExcludedClaim] = Field(default_factory=list)
    safety_notices: list[str] = Field(default_factory=list)
    versions: list[OutreachDraftVersionItem] = Field(default_factory=list)
    audit_logs: list[OutreachDraftAuditLogItem] = Field(default_factory=list)
    manual_send_notice: str = (
        "Copy or export and send manually. JOB OS never auto-sends emails or LinkedIn messages."
    )


class OutreachDraftActionResponse(BaseModel):
    status: Literal[
        "created",
        "fallback_deterministic",
        "awaiting_approval",
        "blocked_by_privacy",
        "provider_unavailable",
    ]
    draft: OutreachDraftDetailResponse | None = None
    pending_cloud_approval: OutreachPendingCloudApproval | None = None
    provider_notice: str


class OutreachPurposeOption(BaseModel):
    purpose: OutreachPurpose
    label: str
    description: str


class OutreachRecommendationResponse(BaseModel):
    contact_id: int
    contact_name: str
    contact_category: str
    relationship_status: str
    do_not_contact: bool
    recommended_purpose: OutreachPurpose
    purpose_reason: str
    recommended_channel: OutreachChannel
    has_confirmed_interactions: bool
    confirmed_interaction_count: int
    last_interaction_at: str | None = None
    last_interaction_channel: str | None = None
    last_interaction_direction: str | None = None
    last_interaction_summary: str | None = None
    recent_contact_warning: str | None = None
    due_follow_up_warning: str | None = None
    available_purposes: list[OutreachPurposeOption] = Field(default_factory=list)


class OutreachConfirmSentResponse(BaseModel):
    draft: OutreachDraftDetailResponse
    contact: ContactDetailResponse
