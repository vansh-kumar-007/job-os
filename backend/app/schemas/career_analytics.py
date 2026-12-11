"""P12.01 Pydantic v2 schemas for Conversion, Role/Source/Resume-Version & Response-Time Analytics."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.core.helpers import clean_optional_str

PeriodPresetChoice = Literal["30d", "90d", "6m", "12m", "all", "custom"]

RoleCategoryChoice = Literal[
    "Software Engineering",
    "Backend Development",
    "Python Development",
    "AI/ML",
    "Data/Analytics",
    "Full-Stack / Web",
    "Other",
    "Unclassified",
]


class AnalyticsFilterEcho(BaseModel):
    period_preset: PeriodPresetChoice = "all"
    timezone: str
    today_local: str
    date_from: str | None = None
    date_to: str | None = None
    boundary_note: str
    company_id: int | None = None
    role_category: RoleCategoryChoice | None = None
    source: str | None = None
    application_status: str | None = None
    resume_version_id: int | None = None


class CareerSummaryOverview(BaseModel):
    jobs_discovered: int = 0
    jobs_shortlisted: int = 0
    applications_started: int = 0
    applications_submitted: int = 0
    applications_confirmed_submitted: int = 0
    applications_uncertain_submission: int = 0
    applications_with_responses: int = 0
    interviews: int = 0
    offers: int = 0
    offers_accepted: int = 0
    rejections: int = 0
    withdrawals: int = 0
    pending_applications: int = 0
    upcoming_followups: int = 0
    overdue_followups: int = 0
    pipeline_stage_distribution: dict[str, int] = Field(default_factory=dict)


class ConversionTransitionMetric(BaseModel):
    key: str
    label: str
    from_stage: str
    to_stage: str
    entity: Literal["job", "application"]
    numerator: int
    denominator: int
    rate_pct: float | None = None
    status: Literal["computed", "unavailable_insufficient_data"]
    date_range: str
    cohort_method: str
    data_coverage_note: str


class CareerConversionFunnelResponse(BaseModel):
    filters: AnalyticsFilterEcho
    summary: CareerSummaryOverview
    transitions: list[ConversionTransitionMetric] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class RateRatioOut(BaseModel):
    numerator: int
    denominator: int
    rate_pct: float | None = None


class RoleCategoryStatsItem(BaseModel):
    role_category: RoleCategoryChoice
    jobs_count: int
    applications_count: int
    submitted_count: int
    confirmed_submitted_count: int
    responses_count: int
    interviews_count: int
    offers_count: int
    accepted_count: int
    rejections_count: int
    withdrawals_count: int
    response_rate: RateRatioOut
    interview_rate: RateRatioOut
    offer_rate: RateRatioOut
    pipeline_distribution: dict[str, int] = Field(default_factory=dict)


class JobRoleClassificationItem(BaseModel):
    job_id: int
    title: str
    company_name: str
    role_category: RoleCategoryChoice
    classification_source: Literal["auto_keyword", "user_override"]
    confidence: Literal["high", "medium", "low"]
    reason: str | None = None
    updated_at: str | None = None


class RoleClassificationUpdateRequest(BaseModel):
    role_category: RoleCategoryChoice
    reason: str | None = Field(default=None, max_length=300)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, v: str | None) -> str | None:
        return clean_optional_str(v)


class RoleCategoryAnalyticsResponse(BaseModel):
    filters: AnalyticsFilterEcho
    categories: list[RoleCategoryStatsItem] = Field(default_factory=list)
    job_classifications: list[JobRoleClassificationItem] = Field(default_factory=list)


class JobSourceStatsItem(BaseModel):
    source_key: str
    discovery_source: str
    ats_platform: str
    jobs_discovered: int
    jobs_shortlisted: int
    applications_submitted: int
    confirmed_submitted: int
    responses_count: int
    interviews_count: int
    offers_count: int
    response_rate: RateRatioOut
    interview_rate: RateRatioOut
    offer_rate: RateRatioOut


class JobSourceAnalyticsResponse(BaseModel):
    filters: AnalyticsFilterEcho
    sources: list[JobSourceStatsItem] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class ResumeVersionAnalyticsItem(BaseModel):
    version_ref_key: str
    resume_version_id: int | None = None
    version_label: str
    job_id_origin: int | None = None
    version_status: str
    is_created: bool = False
    is_approved: bool = False
    is_released: bool = False
    role_categories_targeted: list[str] = Field(default_factory=list)
    applications_associated: int = 0
    submitted_count: int = 0
    responses_count: int = 0
    interviews_count: int = 0
    offers_count: int = 0
    rejections_count: int = 0
    response_rate: RateRatioOut
    interview_rate: RateRatioOut
    offer_rate: RateRatioOut
    association_note: str


class ResumeVersionAnalyticsResponse(BaseModel):
    filters: AnalyticsFilterEcho
    versions_created_count: int = 0
    versions_approved_count: int = 0
    versions_released_count: int = 0
    associated_submitted_apps_count: int = 0
    unlinked_submitted_apps_count: int = 0
    items: list[ResumeVersionAnalyticsItem] = Field(default_factory=list)
    observational_disclaimer: str


class ResponseTimeObservationSample(BaseModel):
    application_id: int
    job_id: int
    company_name: str
    job_title: str
    days: float
    start_at: str
    end_at: str
    start_source: str
    end_source: str


class ResponseTimeMetricStats(BaseModel):
    metric_key: str
    label: str
    median_days: float | None = None
    mean_days: float | None = None
    min_days: float | None = None
    max_days: float | None = None
    observation_count: int = 0
    missing_data_count: int = 0
    unanswered_count: int = 0
    date_range: str
    methodology_note: str
    samples: list[ResponseTimeObservationSample] = Field(default_factory=list)


class ResponseTimeAnalyticsResponse(BaseModel):
    filters: AnalyticsFilterEcho
    metrics: list[ResponseTimeMetricStats] = Field(default_factory=list)
    unanswered_applications_count: int = 0
    recorded_response_disclaimer: str


class AnalyticsDataQualityReport(BaseModel):
    total_jobs: int = 0
    jobs_with_recorded_source: int = 0
    jobs_unknown_source: int = 0
    jobs_unclassified_role: int = 0
    total_applications: int = 0
    submitted_applications: int = 0
    confirmed_submitted_applications: int = 0
    uncertain_submission_applications: int = 0
    apps_missing_applied_at: int = 0
    submitted_apps_linked_resume: int = 0
    submitted_apps_unlinked_resume: int = 0
    submitted_apps_with_recorded_response: int = 0
    submitted_apps_unanswered: int = 0
    warnings: list[str] = Field(default_factory=list)


class CareerTrendPoint(BaseModel):
    bucket_label: str
    bucket_start: str
    bucket_end: str
    jobs_discovered: int = 0
    applications_submitted: int = 0
    responses_recorded: int = 0
    interviews_reached: int = 0


class CareerAnalyticsDashboardResponse(BaseModel):
    filters: AnalyticsFilterEcho
    summary: CareerSummaryOverview
    funnel_transitions: list[ConversionTransitionMetric] = Field(default_factory=list)
    role_categories: list[RoleCategoryStatsItem] = Field(default_factory=list)
    job_classifications: list[JobRoleClassificationItem] = Field(default_factory=list)
    sources: list[JobSourceStatsItem] = Field(default_factory=list)
    resume_versions: ResumeVersionAnalyticsResponse
    response_times: ResponseTimeAnalyticsResponse
    trend_series: list[CareerTrendPoint] = Field(default_factory=list)
    data_quality: AnalyticsDataQualityReport
    filter_options: dict[str, list[dict[str, str | int]]] = Field(default_factory=dict)
