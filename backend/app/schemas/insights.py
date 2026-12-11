"""Pydantic v2 schemas for Market Insights (/insights) and Dashboard Onboarding Checklist."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.career_analytics import RoleCategoryChoice
from app.schemas.skill_gaps import GapClassification, IncompleteJobNotice, JobGapScope

RequirementClassificationFilter = Literal["all", "mandatory", "preferred"]

OnboardingImportance = Literal[
    "essential",
    "recommended",
    "optional",
    "essential_when_applying",
    "ongoing_maintenance",
]

OnboardingStatus = Literal[
    "not_started",
    "in_progress",
    "complete",
    "blocked_manual",
    "not_applicable",
]


class InsightsContributingJobRef(BaseModel):
    job_id: int
    title: str
    company_name: str
    classification: str
    raw_wording: str
    role_category: RoleCategoryChoice
    discovery_source: str


class RequestedSkillInsight(BaseModel):
    canonical_key: str
    display_name: str
    category: str
    jobs_mentioning: int
    demand_pct: float | None = None
    mandatory_job_count: int
    preferred_job_count: int
    optional_job_count: int
    needs_review_job_count: int
    aliases_found: list[str] = Field(default_factory=list)
    alias_review_needed: bool = False
    candidate_proficiency: str | None = None
    evidence_status: str = "none"
    gap_classification: GapClassification
    linked_track_id: int | None = None
    linked_track_title: str | None = None
    contributing_jobs: list[InsightsContributingJobRef] = Field(default_factory=list)


class RoleSkillCountItem(BaseModel):
    canonical_key: str
    display_name: str
    jobs_mentioning: int
    demand_pct: float | None = None
    mandatory_job_count: int
    preferred_job_count: int


class RoleDemandInsight(BaseModel):
    role_category: RoleCategoryChoice
    total_jobs_in_role: int
    analyzed_jobs_count: int
    unextracted_jobs_count: int
    requirement_coverage_pct: float | None = None
    top_skills: list[RoleSkillCountItem] = Field(default_factory=list)


class RequirementPatternValueCount(BaseModel):
    value_label: str
    jobs_count: int
    classification_breakdown: dict[str, int] = Field(default_factory=dict)


class RequirementPatternGroup(BaseModel):
    pattern_group: Literal["experience", "educational", "graduation_batch", "cgpa", "certifications", "other_conditions"]
    subcategory: str
    label: str
    jobs_mentioning: int
    values: list[RequirementPatternValueCount] = Field(default_factory=list)


class MarketInsightsFilterEcho(BaseModel):
    job_scope: JobGapScope = "all"
    role_category: RoleCategoryChoice | None = None
    source: str | None = None
    classification_filter: RequirementClassificationFilter = "all"
    date_from: str | None = None
    date_to: str | None = None
    timezone: str = "Asia/Kolkata"


class MarketInsightsResponse(BaseModel):
    scope_disclaimer: str
    has_data: bool
    total_jobs_tracked: int
    filtered_jobs_count: int
    analyzed_jobs_count: int
    excluded_unextracted_jobs_count: int
    stale_extraction_jobs_count: int
    excluded_jobs: list[IncompleteJobNotice] = Field(default_factory=list)
    applied_filters: MarketInsightsFilterEcho
    available_roles: list[RoleCategoryChoice] = Field(default_factory=list)
    available_sources: list[str] = Field(default_factory=list)
    top_skills: list[RequestedSkillInsight] = Field(default_factory=list)
    role_demands: list[RoleDemandInsight] = Field(default_factory=list)
    recurring_gaps: list[RequestedSkillInsight] = Field(default_factory=list)
    requirement_patterns: list[RequirementPatternGroup] = Field(default_factory=list)


class OnboardingChecklistItem(BaseModel):
    step_number: int
    key: str
    title: str
    description: str
    importance: OnboardingImportance
    status: OnboardingStatus
    status_detail: str
    route_path: str
    action_label: str


class DashboardOnboardingChecklistResponse(BaseModel):
    completed_count: int
    total_steps: int
    essential_completed_count: int
    essential_total_count: int
    p701_bundle_cached: bool
    p701_tex_uploaded: bool
    p701_baseline_verified: bool
    empty_career_vault: bool
    items: list[OnboardingChecklistItem] = Field(default_factory=list)
