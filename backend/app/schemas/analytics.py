"""Pydantic schemas for database-backed Phase 3 analytics, KPIs, funnel, activity, and eligible queue."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.followups import DashboardActionQueueResponse


class PeriodDelta(BaseModel):
    current: int
    previous: int | None = None
    delta: int | None = None
    change_pct: float | None = None
    trend: Literal["up", "down", "flat", "insufficient_history"] = "insufficient_history"
    note: str | None = None


class JobsKPIStats(BaseModel):
    total_jobs: int
    active_jobs: int
    eligible_jobs: int
    ineligible_jobs: int
    needs_review_jobs: int
    unassessed_jobs: int
    jobs_awaiting_application: int
    expired_or_closed_jobs: int


class ApplicationsKPIStats(BaseModel):
    total_applications: int
    pre_apply_count: int
    submitted_count: int
    active_applications: int
    recruiter_responses: int
    assessments_current: int
    assessments_reached: int
    interviews_current: int
    interviews_reached: int
    final_rounds_current: int
    final_rounds_reached: int
    offers_current: int
    offers_reached: int
    rejections: int
    withdrawn: int
    ghosted: int
    job_closed: int
    on_hold: int
    by_status: dict[str, int] = Field(default_factory=dict)


class FollowUpsKPIStats(BaseModel):
    due_today: int
    overdue: int
    upcoming: int
    completed: int
    snoozed: int
    dismissed: int
    stale: int


class CareerActivityKPIStats(BaseModel):
    period_label: str
    date_from: str | None = None
    date_to: str | None = None
    new_jobs_imported: int
    companies_added: int
    applications_created: int
    applications_submitted: int
    application_transitions: int
    interviews_scheduled: int
    followups_completed: int


class MetricComparisons(BaseModel):
    jobs_imported: PeriodDelta
    applications_submitted: PeriodDelta
    interviews_scheduled: PeriodDelta
    followups_completed: PeriodDelta


class UnavailableModuleMetric(BaseModel):
    key: str
    label: str
    status: Literal["unavailable_module"] = "unavailable_module"
    planned_phase: str
    reason: str


class AnalyticsKPIResponse(BaseModel):
    timezone: str
    today_local: str
    computed_at: str
    date_from: str | None = None
    date_to: str | None = None
    jobs: JobsKPIStats
    applications: ApplicationsKPIStats
    follow_ups: FollowUpsKPIStats
    career_activity: CareerActivityKPIStats
    comparisons: MetricComparisons
    unavailable_modules: list[UnavailableModuleMetric] = Field(default_factory=list)


class FunnelStageItem(BaseModel):
    stage_key: str
    label: str
    entity: Literal["job", "application"]
    count: int
    step_conversion_pct: float | None = None
    cumulative_pct: float | None = None
    filter_href: str
    definition: str


class ConversionRateMetric(BaseModel):
    key: str
    label: str
    numerator: int
    denominator: int
    numerator_label: str
    denominator_label: str
    rate_pct: float | None = None
    status: Literal["computed", "zero_denominator"] = "computed"
    formula_note: str


class ApplicationFunnelResponse(BaseModel):
    timezone: str
    computed_at: str
    date_from: str | None = None
    date_to: str | None = None
    entity_note: str
    stages: list[FunnelStageItem]
    conversions: list[ConversionRateMetric]


class WeeklyActivityPoint(BaseModel):
    week_start: str
    week_end: str
    label: str
    jobs_discovered: int
    applications_created: int
    applications_submitted: int
    recruiter_responses: int
    interviews: int
    offers: int
    followups_completed: int


class WeeklyActivityResponse(BaseModel):
    timezone: str
    today_local: str
    computed_at: str
    weeks_requested: int
    date_from: str
    date_to: str
    series: list[WeeklyActivityPoint]


class EligibleQueueJobItem(BaseModel):
    job_id: int
    company_id: int | None = None
    company_name: str
    title: str
    location: str | None = None
    work_mode: str
    employment_type: str
    canonical_url: str | None = None
    eligibility_status: Literal["eligible", "needs_review", "unknown"]
    fit_score: float | None = None
    data_confidence_pct: float | None = None
    priority_recommendation: str | None = None
    has_draft_application: bool = False
    draft_application_id: int | None = None
    draft_application_status: str | None = None
    deadline_at: str | None = None
    days_until_deadline: int | None = None
    imported_at: str
    suggested_next_action: str
    priority_rank_score: float


class EligibleQueueResponse(BaseModel):
    timezone: str
    today_local: str
    computed_at: str
    eligibility_filter: Literal["eligible", "needs_review", "all_actionable"]
    fit_tier: str | None = None
    closing_soon: bool = False
    total: int
    limit: int
    offset: int
    priority_rule: str
    items: list[EligibleQueueJobItem]


class RecentApplicationActivityItem(BaseModel):
    event_id: int
    application_id: int
    job_id: int
    job_title_snapshot: str
    company_name_snapshot: str
    event_type: str
    previous_state: str | None = None
    new_state: str
    state_label: str
    notes: str | None = None
    occurred_at: str


class AnalyticsOverviewResponse(BaseModel):
    timezone: str
    today_local: str
    computed_at: str
    kpis: AnalyticsKPIResponse
    funnel: ApplicationFunnelResponse
    activity: WeeklyActivityResponse
    eligible_queue: EligibleQueueResponse
    follow_ups_queue: DashboardActionQueueResponse
    recent_application_activity: list[RecentApplicationActivityItem]
