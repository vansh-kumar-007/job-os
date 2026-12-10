"""Pydantic v2 schemas for P10.01 Contact Manager, Deduplication, Interaction History & Follow-Up Integration."""

from __future__ import annotations

from typing import Any, Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator

from app.core.helpers import clean_optional_str, validate_hhmm_time, validate_iso_date
from app.schemas.followups import FollowUpResponse

ContactCategory = Literal[
    "recruiter",
    "hiring_manager",
    "alumni",
    "employee",
    "referral_contact",
    "mentor",
    "other",
]
PreferredChannel = Literal[
    "email",
    "linkedin_message",
    "linkedin_connection",
    "phone",
    "in_person",
    "other",
]
RelationshipStatus = Literal[
    "new",
    "not_contacted",
    "contacted",
    "connected",
    "responded",
    "in_conversation",
    "referral_discussed",
    "not_interested",
    "do_not_contact",
    "archived",
]
InteractionChannel = Literal[
    "email",
    "linkedin_message",
    "linkedin_connection",
    "phone",
    "meeting",
    "other",
]
InteractionDirection = Literal["outgoing", "incoming", "bidirectional"]
InteractionType = Literal[
    "email_sent",
    "email_received",
    "linkedin_message_sent",
    "linkedin_response_received",
    "connection_request",
    "phone_call",
    "meeting",
    "referral_discussion",
    "interview_conversation",
    "follow_up",
    "other",
]


def _validate_optional_http_url(value: str | None) -> str | None:
    cleaned = clean_optional_str(value)
    if cleaned is None:
        return None
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise ValueError("Profile URL must begin with http:// or https:// and include a valid host.")
    return cleaned


class ContactOpportunityLinkCreate(BaseModel):
    company_id: int | None = Field(default=None, ge=1)
    job_id: int | None = Field(default=None, ge=1)
    application_id: int | None = Field(default=None, ge=1)
    relationship_role: str | None = Field(default=None, max_length=120)
    context_note: str | None = Field(default=None, max_length=500)


class ContactOpportunityLinkResponse(BaseModel):
    id: int
    contact_id: int
    company_id: int | None = None
    company_name: str | None = None
    job_id: int | None = None
    job_title: str | None = None
    application_id: int | None = None
    application_status: str | None = None
    relationship_role: str | None = None
    context_note: str | None = None
    is_active: bool = True
    created_at: str
    updated_at: str


class ContactDuplicateCandidate(BaseModel):
    contact_id: int
    full_name: str
    organization_name: str | None = None
    current_title: str | None = None
    email: str | None = None
    linkedin_url: str | None = None
    relationship_status: RelationshipStatus
    match_reasons: list[str] = Field(default_factory=list)
    confidence: Literal["high", "medium"] = "high"


class ContactCreate(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=160)
    current_title: str | None = Field(default=None, max_length=160)
    organization_name: str | None = Field(default=None, max_length=160)
    primary_company_id: int | None = Field(default=None, ge=1)
    category: ContactCategory = "recruiter"
    email: str | None = Field(default=None, max_length=200)
    linkedin_url: str | None = Field(default=None, max_length=500)
    other_url: str | None = Field(default=None, max_length=500)
    phone: str | None = Field(default=None, max_length=60)
    location_or_timezone: str | None = Field(default=None, max_length=120)
    discovery_source: str | None = Field(default=None, max_length=200)
    relationship_context: str | None = Field(default=None, max_length=1000)
    private_notes: str | None = Field(default=None, max_length=4000)
    preferred_channel: PreferredChannel = "email"
    relationship_status: RelationshipStatus = "new"
    do_not_contact: bool = False
    do_not_contact_reason: str | None = Field(default=None, max_length=400)
    initial_opportunities: list[ContactOpportunityLinkCreate] = Field(default_factory=list)

    @field_validator("full_name")
    @classmethod
    def _clean_name(cls, v: str) -> str:
        c = clean_optional_str(v)
        if not c or len(c) < 2:
            raise ValueError("Contact full_name must contain at least 2 characters.")
        return c

    @field_validator("email")
    @classmethod
    def _check_email(cls, v: str | None) -> str | None:
        c = clean_optional_str(v)
        if c is None:
            return None
        if "@" not in c or "." not in c.split("@")[-1]:
            raise ValueError("Please provide a valid email address or leave email blank.")
        return c

    @field_validator("linkedin_url", "other_url")
    @classmethod
    def _check_urls(cls, v: str | None) -> str | None:
        return _validate_optional_http_url(v)


class ContactUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=160)
    current_title: str | None = Field(default=None, max_length=160)
    organization_name: str | None = Field(default=None, max_length=160)
    primary_company_id: int | None = Field(default=None, ge=1)
    category: ContactCategory | None = None
    email: str | None = Field(default=None, max_length=200)
    linkedin_url: str | None = Field(default=None, max_length=500)
    other_url: str | None = Field(default=None, max_length=500)
    phone: str | None = Field(default=None, max_length=60)
    location_or_timezone: str | None = Field(default=None, max_length=120)
    discovery_source: str | None = Field(default=None, max_length=200)
    relationship_context: str | None = Field(default=None, max_length=1000)
    private_notes: str | None = Field(default=None, max_length=4000)
    preferred_channel: PreferredChannel | None = None
    do_not_contact: bool | None = None
    do_not_contact_reason: str | None = Field(default=None, max_length=400)

    @field_validator("email")
    @classmethod
    def _check_email(cls, v: str | None) -> str | None:
        c = clean_optional_str(v)
        if c is None:
            return None
        if "@" not in c or "." not in c.split("@")[-1]:
            raise ValueError("Please provide a valid email address or leave email blank.")
        return c

    @field_validator("linkedin_url", "other_url")
    @classmethod
    def _check_urls(cls, v: str | None) -> str | None:
        return _validate_optional_http_url(v)


class ContactStatusUpdateRequest(BaseModel):
    to_status: RelationshipStatus
    reason: str | None = Field(default=None, max_length=400)
    do_not_contact_reason: str | None = Field(default=None, max_length=400)


class ContactStatusHistoryResponse(BaseModel):
    id: int
    contact_id: int
    from_status: str | None = None
    to_status: str
    reason: str | None = None
    actor: str
    changed_at: str


class ContactInteractionCreate(BaseModel):
    interaction_at: str | None = Field(default=None, description="ISO-8601 UTC timestamp; defaults to now")
    channel: InteractionChannel
    direction: InteractionDirection = "outgoing"
    interaction_type: InteractionType
    summary: str = Field(..., min_length=2, max_length=500)
    private_notes: str | None = Field(default=None, max_length=4000)
    outcome: str | None = Field(default=None, max_length=500)
    follow_up_required: bool = False
    company_id: int | None = Field(default=None, ge=1)
    job_id: int | None = Field(default=None, ge=1)
    application_id: int | None = Field(default=None, ge=1)
    outreach_draft_id: int | None = Field(default=None, ge=1)
    complete_follow_up_id: int | None = Field(default=None, ge=1)
    new_relationship_status: RelationshipStatus | None = None


class ContactInteractionNotesUpdate(BaseModel):
    summary: str | None = Field(default=None, min_length=2, max_length=500)
    private_notes: str | None = Field(default=None, max_length=4000)
    outcome: str | None = Field(default=None, max_length=500)
    reason: str = Field(default="manual_note_correction", min_length=2, max_length=300)


class ContactInteractionAuditLogResponse(BaseModel):
    id: int
    interaction_id: int
    action: str
    previous_snapshot: dict[str, Any] = Field(default_factory=dict)
    new_snapshot: dict[str, Any] = Field(default_factory=dict)
    reason: str | None = None
    created_at: str


class ContactInteractionResponse(BaseModel):
    id: int
    contact_id: int
    company_id: int | None = None
    company_name: str | None = None
    job_id: int | None = None
    job_title: str | None = None
    application_id: int | None = None
    outreach_draft_id: int | None = None
    interaction_at: str
    channel: InteractionChannel
    direction: InteractionDirection
    interaction_type: InteractionType
    summary: str
    private_notes: str | None = None
    outcome: str | None = None
    follow_up_required: bool
    follow_up_id: int | None = None
    is_edited: bool = False
    audit_logs: list[ContactInteractionAuditLogResponse] = Field(default_factory=list)
    created_at: str
    updated_at: str


class ContactFollowUpScheduleRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=200)
    due_date: str = Field(..., description="YYYY-MM-DD local date")
    due_time: str | None = None
    reason: str | None = Field(default=None, max_length=1500)
    application_id: int | None = Field(default=None, ge=1)
    company_id: int | None = Field(default=None, ge=1)
    priority: Literal["high", "medium", "low"] = "medium"

    @field_validator("due_date")
    @classmethod
    def _val_date(cls, v: str) -> str:
        parsed = validate_iso_date(v, "due_date")
        if not parsed:
            raise ValueError("due_date is required.")
        return parsed

    @field_validator("due_time")
    @classmethod
    def _val_time(cls, v: str | None) -> str | None:
        return validate_hhmm_time(v, "due_time")


class ContactMergeRequest(BaseModel):
    duplicate_contact_id: int = Field(..., ge=1)
    prefer_fields_from_duplicate: list[str] = Field(default_factory=list)
    notes: str | None = Field(default=None, max_length=500)


class ContactMarkDistinctRequest(BaseModel):
    other_contact_id: int = Field(..., ge=1)
    notes: str | None = Field(default=None, max_length=500)


class ContactDedupDecisionResponse(BaseModel):
    id: int
    survivor_contact_id: int
    merged_contact_id: int
    decision: Literal["merged", "marked_distinct"]
    match_reasons: list[str] = Field(default_factory=list)
    notes: str | None = None
    decided_at: str


class ContactSummaryResponse(BaseModel):
    id: int
    full_name: str
    current_title: str | None = None
    organization_name: str | None = None
    primary_company_id: int | None = None
    primary_company_name: str | None = None
    category: ContactCategory
    email: str | None = None
    linkedin_url: str | None = None
    phone: str | None = None
    preferred_channel: PreferredChannel
    relationship_status: RelationshipStatus
    do_not_contact: bool
    do_not_contact_reason: str | None = None
    last_interaction_at: str | None = None
    last_interaction_channel: str | None = None
    next_follow_up_date: str | None = None
    linked_jobs_count: int = 0
    interactions_count: int = 0
    open_follow_ups_count: int = 0
    duplicate_candidates_count: int = 0
    is_archived: bool = False
    created_at: str
    updated_at: str


class ContactDetailResponse(ContactSummaryResponse):
    other_url: str | None = None
    location_or_timezone: str | None = None
    discovery_source: str | None = None
    relationship_context: str | None = None
    private_notes: str | None = None
    merged_into_contact_id: int | None = None
    recent_contact_warning: str | None = None
    opportunity_links: list[ContactOpportunityLinkResponse] = Field(default_factory=list)
    interactions: list[ContactInteractionResponse] = Field(default_factory=list)
    status_history: list[ContactStatusHistoryResponse] = Field(default_factory=list)
    follow_ups: list[FollowUpResponse] = Field(default_factory=list)
    duplicate_candidates: list[ContactDuplicateCandidate] = Field(default_factory=list)
