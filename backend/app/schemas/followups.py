"""Pydantic schemas for follow-up dates, reminders, suggestions, and dashboard queue (P2.09)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.core.helpers import clean_optional_str, validate_hhmm_time, validate_iso_date

ReminderType = Literal[
    "application_follow_up",
    "assessment_deadline",
    "interview_prep",
    "recruiter_ping",
    "general",
]
ReminderPriority = Literal["high", "medium", "low"]
ReminderBaseStatus = Literal["open", "completed", "dismissed", "snoozed"]
ReminderBucket = Literal[
    "overdue",
    "due_today",
    "upcoming",
    "completed",
    "dismissed",
    "snoozed",
]


class FollowUpCreate(BaseModel):
    application_id: int | None = None
    company_id: int | None = None
    contact_id: int | None = Field(default=None, ge=1)
    contact_name: str | None = Field(default=None, max_length=160)
    title: str = Field(..., min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    due_date: str = Field(..., description="YYYY-MM-DD evaluated in user's configured timezone")
    due_time: str | None = Field(default=None, description="Optional 24h HH:MM time")
    reminder_type: ReminderType = "application_follow_up"
    priority: ReminderPriority = "medium"
    dedup_key: str | None = Field(default=None, max_length=180)
    source_event_id: int | None = None

    @field_validator("due_date")
    @classmethod
    def _val_due_date(cls, value: str) -> str:
        parsed = validate_iso_date(value, "due_date")
        if not parsed:
            raise ValueError("due_date is required.")
        return parsed

    @field_validator("due_time")
    @classmethod
    def _val_due_time(cls, value: str | None) -> str | None:
        return validate_hhmm_time(value, "due_time")

    @field_validator("title")
    @classmethod
    def _val_title(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("title must contain at least 2 characters.")
        return cleaned

    @field_validator("contact_name", "description", "dedup_key")
    @classmethod
    def _val_opt(cls, value: str | None) -> str | None:
        return clean_optional_str(value)


class FollowUpUpdate(BaseModel):
    application_id: int | None = None
    company_id: int | None = None
    contact_id: int | None = Field(default=None, ge=1)
    contact_name: str | None = Field(default=None, max_length=160)
    title: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    due_date: str | None = None
    due_time: str | None = None
    reminder_type: ReminderType | None = None
    priority: ReminderPriority | None = None
    clear_stale: bool | None = None

    @field_validator("due_date")
    @classmethod
    def _val_due_date(cls, value: str | None) -> str | None:
        return validate_iso_date(value, "due_date")

    @field_validator("due_time")
    @classmethod
    def _val_due_time(cls, value: str | None) -> str | None:
        return validate_hhmm_time(value, "due_time")

    @field_validator("title")
    @classmethod
    def _val_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("title must contain at least 2 characters.")
        return cleaned

    @field_validator("contact_name", "description")
    @classmethod
    def _val_opt(cls, value: str | None) -> str | None:
        return clean_optional_str(value)


class FollowUpSnoozeRequest(BaseModel):
    snoozed_until: str = Field(..., description="YYYY-MM-DD local date to resurface reminder")

    @field_validator("snoozed_until")
    @classmethod
    def _val_snooze(cls, value: str) -> str:
        parsed = validate_iso_date(value, "snoozed_until")
        if not parsed:
            raise ValueError("snoozed_until is required.")
        return parsed


class FollowUpResponse(BaseModel):
    id: int
    application_id: int | None
    company_id: int | None
    contact_id: int | None = None
    job_title_snapshot: str | None = None
    company_name_snapshot: str | None = None
    application_status: str | None = None
    contact_name: str | None
    title: str
    description: str | None
    due_date: str
    due_time: str | None
    effective_due_date: str
    reminder_type: ReminderType
    priority: ReminderPriority
    base_status: ReminderBaseStatus
    display_bucket: ReminderBucket
    days_delta: int
    snoozed_until: str | None
    source_event_id: int | None
    dedup_key: str | None
    stale_flag: bool
    stale_reason: str | None
    completed_at: str | None
    created_at: str
    updated_at: str


class FollowUpSuggestionItem(BaseModel):
    rule_code: str
    title: str
    description: str
    recommended_due_date: str
    reminder_type: ReminderType
    priority: ReminderPriority
    dedup_key: str
    already_exists: bool
    warning_note: str | None = None


class FollowUpSuggestionsResponse(BaseModel):
    application_id: int
    application_status: str
    timezone: str
    default_follow_up_days: int
    company_policy_warning: str | None = None
    suggestions: list[FollowUpSuggestionItem]


class FollowUpApplySuggestionRequest(BaseModel):
    rule_code: str = Field(..., min_length=1, max_length=100)


class ApplicationActionSummary(BaseModel):
    application_id: int
    job_id: int
    job_title_snapshot: str
    company_name_snapshot: str
    current_status: str
    status_label: str
    attention_flag: str
    next_action: str | None
    last_activity_at: str
    reason: str


class QueueCounts(BaseModel):
    overdue: int
    due_today: int
    upcoming: int
    snoozed: int
    completed: int
    dismissed: int
    stale: int


class DashboardActionQueueResponse(BaseModel):
    timezone: str
    today_local: str
    counts: QueueCounts
    overdue: list[FollowUpResponse]
    due_today: list[FollowUpResponse]
    upcoming: list[FollowUpResponse]
    completed_recently: list[FollowUpResponse]
    applications_awaiting_action: list[ApplicationActionSummary]
