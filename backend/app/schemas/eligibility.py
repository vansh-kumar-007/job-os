"""Pydantic schemas for Deterministic Eligibility Evaluation and Assessment History."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

EligibilityOverallStatus = Literal["eligible", "ineligible", "needs_review", "unknown"]
EligibilityItemStatus = Literal["pass", "fail", "unknown", "not_applicable"]
EligibilityCategory = Literal[
    "education", "graduation", "academic", "experience", "other", "technical"
]


class EligibilityItemResponse(BaseModel):
    """Per-requirement deterministic eligibility outcome with full reasoning."""

    id: int
    assessment_id: int
    requirement_id: int | None = None
    category: EligibilityCategory
    criterion_label: str
    classification: str
    item_status: EligibilityItemStatus
    expected_value: str | None = None
    candidate_value: str | None = None
    reason: str
    action_required: str | None = None


class EligibilityAssessmentResponse(BaseModel):
    """Complete deterministic eligibility report snapshot."""

    id: int
    job_id: int
    rule_version: str
    overall_status: EligibilityOverallStatus
    passed_count: int
    failed_count: int
    unknown_count: int
    not_applicable_count: int
    reasons: list[str] = Field(default_factory=list)
    missing_profile_fields: list[str] = Field(default_factory=list)
    suggested_actions: list[str] = Field(default_factory=list)
    profile_updated_at: str | None = None
    requirements_count: int
    evaluated_at: str
    is_stale: bool = False
    items: list[EligibilityItemResponse] = Field(default_factory=list)


class EligibilityBundleResponse(BaseModel):
    """Latest eligibility assessment alongside immutable audit history."""

    job_id: int
    latest: EligibilityAssessmentResponse | None = None
    history: list[EligibilityAssessmentResponse] = Field(default_factory=list)
