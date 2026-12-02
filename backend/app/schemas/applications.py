"""Pydantic schemas for Application Lifecycle Tracking & Immutable Event History."""

from __future__ import annotations

from typing import Any, Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator

from app.core.helpers import clean_optional_str, validate_iso_date
from app.services.application_states import (
    ApplicationEventType,
    ApplicationState,
    AttentionFlag,
    INITIAL_ALLOWED_STATES,
    OutcomeDisposition,
)


def _validate_http_url(value: str | None) -> str | None:
    cleaned = clean_optional_str(value)
    if cleaned is None:
        return None
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise ValueError("application_url must use http:// or https:// with a valid host.")
    return cleaned


class ApplicationStateSpecResponse(BaseModel):
    """Serialized definition of one canonical lifecycle state."""

    id: ApplicationState
    label: str
    description: str
    is_terminal: bool
    stage_group: str
    allowed_transitions: list[ApplicationState]


class ApplicationCreate(BaseModel):
    """Explicitly create an application tracking attempt from a saved job."""

    job_id: int = Field(..., ge=1)
    initial_status: ApplicationState = "shortlisted"
    application_date: str | None = Field(default=None, max_length=20)
    application_url: str | None = Field(default=None, max_length=1500)
    resume_version_ref: str | None = Field(default=None, max_length=300)
    cover_letter_ref: str | None = Field(default=None, max_length=300)
    application_source: str | None = Field(default=None, max_length=120)
    referral_details: str | None = Field(default=None, max_length=500)
    recruiter_contact: str | None = Field(default=None, max_length=300)
    assessment_deadline_at: str | None = Field(default=None, max_length=20)
    interview_date_at: str | None = Field(default=None, max_length=20)
    next_action: str | None = Field(default=None, max_length=300)
    notes: str | None = Field(default=None, max_length=4000)
    allow_new_attempt: bool = False

    @field_validator("initial_status")
    @classmethod
    def _validate_initial_state(cls, value: ApplicationState) -> ApplicationState:
        if value not in INITIAL_ALLOWED_STATES:
            raise ValueError(
                f"Cannot create application directly in '{value}'. Allowed initial states: {sorted(INITIAL_ALLOWED_STATES)}."
            )
        return value

    @field_validator("application_url")
    @classmethod
    def _validate_url(cls, value: str | None) -> str | None:
        return _validate_http_url(value)

    @field_validator("application_date", "assessment_deadline_at", "interview_date_at")
    @classmethod
    def _validate_dates(cls, value: str | None) -> str | None:
        return validate_iso_date(value, "date")

    @field_validator(
        "resume_version_ref",
        "cover_letter_ref",
        "application_source",
        "referral_details",
        "recruiter_contact",
        "next_action",
        "notes",
    )
    @classmethod
    def _clean_opt(cls, value: str | None) -> str | None:
        return clean_optional_str(value)


class ApplicationUpdate(BaseModel):
    """Update mutable operational fields on an application (history remains append-only)."""

    application_date: str | None = Field(default=None, max_length=20)
    application_url: str | None = Field(default=None, max_length=1500)
    outcome_disposition: OutcomeDisposition | None = None
    attention_flag: AttentionFlag | None = None
    resume_version_ref: str | None = Field(default=None, max_length=300)
    cover_letter_ref: str | None = Field(default=None, max_length=300)
    application_source: str | None = Field(default=None, max_length=120)
    referral_details: str | None = Field(default=None, max_length=500)
    recruiter_contact: str | None = Field(default=None, max_length=300)
    assessment_deadline_at: str | None = Field(default=None, max_length=20)
    interview_date_at: str | None = Field(default=None, max_length=20)
    next_action: str | None = Field(default=None, max_length=300)
    notes: str | None = Field(default=None, max_length=4000)

    @field_validator("application_url")
    @classmethod
    def _validate_url(cls, value: str | None) -> str | None:
        return _validate_http_url(value)

    @field_validator("application_date", "assessment_deadline_at", "interview_date_at")
    @classmethod
    def _validate_dates(cls, value: str | None) -> str | None:
        return validate_iso_date(value, "date")

    @field_validator(
        "resume_version_ref",
        "cover_letter_ref",
        "application_source",
        "referral_details",
        "recruiter_contact",
        "next_action",
        "notes",
    )
    @classmethod
    def _clean_opt(cls, value: str | None) -> str | None:
        return clean_optional_str(value)


class ApplicationTransitionRequest(BaseModel):
    """Explicit state transition validated against canonical transition graph."""

    to_status: ApplicationState
    notes: str | None = Field(default=None, max_length=2000)
    application_date: str | None = Field(default=None, max_length=20)
    next_action: str | None = Field(default=None, max_length=300)
    actor: Literal["user", "system"] = "user"
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("notes", "next_action")
    @classmethod
    def _clean_opt(cls, value: str | None) -> str | None:
        return clean_optional_str(value)

    @field_validator("application_date")
    @classmethod
    def _validate_date(cls, value: str | None) -> str | None:
        return validate_iso_date(value, "application_date")


class ApplicationEventCreateRequest(BaseModel):
    """Append a non-destructive event (note, correction, interview, assessment, outreach)."""

    event_type: Literal[
        "note",
        "correction",
        "outcome_decision",
        "assessment",
        "interview",
        "outreach",
    ]
    notes: str = Field(..., min_length=1, max_length=2000)
    actor: Literal["user", "system"] = "user"
    outcome_disposition: OutcomeDisposition | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("notes")
    @classmethod
    def _validate_notes(cls, value: str) -> str:
        cleaned = clean_optional_str(value)
        if cleaned is None:
            raise ValueError("notes cannot be blank.")
        return cleaned


class ApplicationEventResponse(BaseModel):
    """Immutable application_events ledger row."""

    id: int
    application_id: int
    previous_state: ApplicationState | None = None
    new_state: ApplicationState
    event_type: ApplicationEventType
    occurred_at: str
    actor: Literal["user", "system"]
    notes: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class ApplicationResponse(BaseModel):
    """Application summary returned by list/create/update endpoints."""

    id: int
    job_id: int
    company_id: int | None = None
    attempt_number: int
    job_title_snapshot: str
    company_name_snapshot: str
    application_date: str | None = None
    applied_at: str | None = None
    application_url: str | None = None
    current_status: ApplicationState
    status_label: str
    is_terminal: bool
    allowed_transitions: list[ApplicationState]
    outcome_disposition: OutcomeDisposition
    attention_flag: AttentionFlag
    resume_version_ref: str | None = None
    cover_letter_ref: str | None = None
    application_source: str | None = None
    referral_details: str | None = None
    recruiter_contact: str | None = None
    assessment_deadline_at: str | None = None
    interview_date_at: str | None = None
    last_activity_at: str
    next_action: str | None = None
    notes: str | None = None
    created_at: str
    updated_at: str


class ApplicationDetailResponse(ApplicationResponse):
    """Application view including immutable timeline events and history agreement check."""

    events: list[ApplicationEventResponse] = Field(default_factory=list)
    history_consistent: bool = True
