"""P12.02 Pydantic v2 schemas for Transparent Readiness, Competitiveness & Pipeline Health Indicators."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.core.helpers import clean_optional_str
from app.schemas.career_analytics import RoleCategoryChoice

IndicatorKind = Literal["readiness", "competitiveness", "pipeline_health"]
ComponentStatusChoice = Literal["complete", "needs_attention", "incomplete", "not_assessed", "stale"]
RecommendationStatusChoice = Literal["open", "completed", "dismissed"]


class FormulaTransparency(BaseModel):
    formula_version: str
    formula_expression: str
    weights: dict[str, float] = Field(default_factory=dict)
    numerator: float | None = None
    denominator: float | None = None
    required_data: list[str] = Field(default_factory=list)
    contributing_records: dict[str, int] = Field(default_factory=dict)
    missing_data_treatment: str
    exclusions: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    data_freshness: str | None = None
    calculated_at: str


class ReadinessComponentItem(BaseModel):
    component_key: str
    label: str
    status: ComponentStatusChoice
    weight: float
    earned_points: float | None = None
    max_points: float
    summary: str
    contributing_records: list[str] = Field(default_factory=list)
    missing_items: list[str] = Field(default_factory=list)
    freshness_at: str | None = None
    limitation_note: str


class ReadinessIndicatorReport(BaseModel):
    indicator_kind: Literal["readiness"] = "readiness"
    title: str = "Candidate Preparation Readiness"
    status_label: str
    score_pct: float | None = None
    completeness_coverage_pct: float
    evaluated_components_count: int
    not_assessed_components_count: int
    stale_components_count: int
    components: list[ReadinessComponentItem] = Field(default_factory=list)
    transparency: FormulaTransparency
    disclaimer: str


class RequirementCoverageBreakdown(BaseModel):
    demonstrated_verified: int = 0
    user_confirmed: int = 0
    transferable_only: int = 0
    insufficient_evidence: int = 0
    missing_skill: int = 0
    unmapped_requirement: int = 0
    unextracted_or_stale_jobs: int = 0


class RoleCompetitivenessComparison(BaseModel):
    role_category: RoleCategoryChoice
    target_jobs_count: int
    extracted_jobs_count: int
    mandatory_coverage_pct: float | None = None
    preferred_coverage_pct: float | None = None
    competitiveness_pct: float | None = None
    status_label: str
    breakdown: RequirementCoverageBreakdown
    gap_skills: list[str] = Field(default_factory=list)


class CompetitivenessIndicatorReport(BaseModel):
    indicator_kind: Literal["competitiveness"] = "competitiveness"
    title: str = "Role & Requirement Evidence Alignment"
    status_label: str
    score_pct: float | None = None
    is_ats_score: bool = False
    target_jobs_selected: int
    jobs_with_extracted_requirements: int
    jobs_unextracted_or_stale: int
    mandatory_coverage_pct: float | None = None
    preferred_coverage_pct: float | None = None
    proficiency_alignment_pct: float | None = None
    resume_keyword_coverage_pct: float | None = None
    breakdown: RequirementCoverageBreakdown
    role_comparisons: list[RoleCompetitivenessComparison] = Field(default_factory=list)
    transparency: FormulaTransparency
    disclaimer: str


class PipelineHealthConfig(BaseModel):
    stale_stage_days: int = Field(default=14, ge=3, le=90)
    overdue_followup_warning_threshold: int = Field(default=1, ge=1, le=50)
    target_active_min: int = Field(default=3, ge=0, le=100)
    target_active_max: int = Field(default=25, ge=1, le=200)
    intentionally_paused: bool = False


class PipelineHealthConfigUpdateRequest(BaseModel):
    stale_stage_days: int | None = Field(default=None, ge=3, le=90)
    overdue_followup_warning_threshold: int | None = Field(default=None, ge=1, le=50)
    target_active_min: int | None = Field(default=None, ge=0, le=100)
    target_active_max: int | None = Field(default=None, ge=1, le=200)
    intentionally_paused: bool | None = None


class PipelineResponseDistinction(BaseModel):
    no_response_recorded: int = 0
    no_response_received: int = 0
    response_unknown: int = 0
    explanation: str


class PipelineHealthIndicatorReport(BaseModel):
    indicator_kind: Literal["pipeline_health"] = "pipeline_health"
    title: str = "Application Pipeline Health"
    status_label: str
    is_neutral_idle_or_paused: bool = False
    neutral_reason: str | None = None
    score_pct: float | None = None
    config: PipelineHealthConfig
    active_opportunities_count: int = 0
    total_applications_count: int = 0
    active_applications_count: int = 0
    awaiting_response_count: int = 0
    pending_followups_count: int = 0
    overdue_followups_count: int = 0
    stale_stage_count: int = 0
    uncertain_submissions_count: int = 0
    contact_interactions_30d: int = 0
    missing_tracking_metadata_count: int = 0
    recent_movement_14d: int = 0
    response_distinction: PipelineResponseDistinction
    attention_items: list[str] = Field(default_factory=list)
    transparency: FormulaTransparency
    disclaimer: str


class ReadinessRecommendationItem(BaseModel):
    recommendation_key: str
    indicator_kind: IndicatorKind
    priority: Literal["high", "medium", "low"]
    title: str
    rationale: str
    target_route: str
    target_entity_type: str | None = None
    target_entity_id: int | None = None
    status: RecommendationStatusChoice = "open"
    user_note: str | None = None
    updated_at: str | None = None


class RecommendationStateUpdateRequest(BaseModel):
    status: RecommendationStatusChoice
    note: str | None = Field(default=None, max_length=500)

    @field_validator("note")
    @classmethod
    def _clean_note(cls, v: str | None) -> str | None:
        return clean_optional_str(v)


class ReadinessSnapshotItem(BaseModel):
    id: int
    indicator_kind: IndicatorKind
    formula_version: str
    status_label: str
    score_pct: float | None = None
    numerator: float | None = None
    denominator: float | None = None
    data_freshness: str | None = None
    missing_components_count: int = 0
    calculated_at: str


class ReadinessOverviewResponse(BaseModel):
    calculated_at: str
    non_combining_notice: str
    readiness: ReadinessIndicatorReport
    competitiveness: CompetitivenessIndicatorReport
    pipeline_health: PipelineHealthIndicatorReport
    recommendations: list[ReadinessRecommendationItem] = Field(default_factory=list)
    recent_snapshots: list[ReadinessSnapshotItem] = Field(default_factory=list)
