"""Pydantic schemas for Explainable Job-Fit Scoring and Priority Recommendations."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.eligibility import EligibilityOverallStatus

FactorPolarity = Literal["positive", "negative", "unknown"]
PriorityRecommendation = Literal[
    "high_priority", "medium_priority", "low_priority", "review_required"
]


class FitFactorResponse(BaseModel):
    """Single traceable factor contribution inside a Job Fit assessment."""

    id: int
    fit_assessment_id: int
    factor_key: str
    factor_label: str
    max_weight: float
    actual_match_ratio: float | None = None
    earned_points: float
    normalized_contribution: float
    missed_points: float
    polarity: FactorPolarity
    explanation: str
    supporting_evidence: list[str] = Field(default_factory=list)
    is_unknown: bool


class FitAssessmentResponse(BaseModel):
    """Reproducible Job-Fit Score snapshot kept strictly separate from Eligibility."""

    id: int
    job_id: int
    eligibility_assessment_id: int | None = None
    formula_version: str
    fit_score: float
    raw_earned_points: float
    evaluated_max_points: float
    data_confidence_pct: float
    eligibility_status_snapshot: EligibilityOverallStatus
    priority_recommendation: PriorityRecommendation
    priority_reason: str
    disclaimer_note: str
    evaluated_at: str
    factors: list[FitFactorResponse] = Field(default_factory=list)


class FitBundleResponse(BaseModel):
    """Latest Job Fit assessment alongside historical scoring snapshots."""

    job_id: int
    latest: FitAssessmentResponse | None = None
    history: list[FitAssessmentResponse] = Field(default_factory=list)
