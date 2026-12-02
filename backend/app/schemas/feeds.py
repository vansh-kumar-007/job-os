"""Pydantic schemas for Permitted Free Job Feed Connectors & Source Manager."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.jobs import DuplicateJobMatch, EmploymentTypeChoice, SalaryPeriodChoice, WorkModeChoice

FeedProviderChoice = Literal["remotive", "himalayas", "jobicy", "the_muse", "adzuna_in"]
FeedAvailabilityChoice = Literal[
    "available",
    "optional_credentials_required",
    "blocked",
    "disabled",
]
FeedSyncModeChoice = Literal["test", "search_preview", "sync"]
FeedSyncStatusChoice = Literal[
    "running",
    "completed",
    "partial_success",
    "failed",
    "rate_limited",
    "blocked",
]


class FeedSearchParams(BaseModel):
    """Search and filter parameters across permitted free job feeds."""

    keyword: str | None = Field(default=None, max_length=200)
    company: str | None = Field(default=None, max_length=200)
    location: str | None = Field(default=None, max_length=200)
    country: str | None = Field(default=None, max_length=64)
    geo: str | None = Field(default=None, max_length=64)
    category: str | None = Field(default=None, max_length=120)
    industry: str | None = Field(default=None, max_length=120)
    seniority: str | None = Field(default=None, max_length=64)
    employment_type: EmploymentTypeChoice | None = None
    work_mode: WorkModeChoice | None = None
    india_remote_only: bool = False
    salary_min: float | None = Field(default=None, ge=0)
    posted_after: str | None = Field(default=None, max_length=32)
    timezone: str | None = Field(default=None, max_length=64)
    limit: int = Field(default=25, ge=1, le=100)


class FeedSyncRunResponse(BaseModel):
    """Audit trail record for a feed test, preview search, or sync."""

    id: int
    source_id: int
    provider: FeedProviderChoice
    mode: FeedSyncModeChoice
    status: FeedSyncStatusChoice
    query_params: dict[str, Any] = Field(default_factory=dict)
    started_at: str
    finished_at: str | None = None
    total_retrieved: int = 0
    after_local_filter_count: int = 0
    new_count: int = 0
    updated_count: int = 0
    unchanged_count: int = 0
    duplicate_count: int = 0
    expired_count: int = 0
    failed_count: int = 0
    error_summary: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class FeedSourceResponse(BaseModel):
    """Status, attribution, rate-limit policy, and run summary for one feed provider."""

    id: int
    provider: FeedProviderChoice
    display_name: str
    enabled: bool
    availability_status: FeedAvailabilityChoice
    availability_reason: str | None = None
    base_url: str
    docs_url: str
    attribution_text: str
    attribution_url: str
    requires_key: bool
    optional_key_supported: bool
    credentials_configured: bool
    rate_limit_rule: dict[str, Any] = Field(default_factory=dict)
    default_query: dict[str, Any] = Field(default_factory=dict)
    last_sync_attempt_at: str | None = None
    last_successful_sync_at: str | None = None
    last_error: str | None = None
    last_rate_limit_reset_at: str | None = None
    last_available_count: int | None = None
    syncs_today_count: int = 0
    syncs_today_date: str | None = None
    rate_limit_status: str = "ready"
    linked_jobs_count: int = 0
    active_jobs_count: int = 0
    latest_run: FeedSyncRunResponse | None = None
    created_at: str
    updated_at: str


class FeedSourceUpdate(BaseModel):
    """Toggle feed source activation or update default query preferences."""

    enabled: bool | None = None
    default_query: FeedSearchParams | None = None


class FeedTestConnectionResponse(BaseModel):
    """Connectivity check result for a public feed provider."""

    ok: bool
    provider: FeedProviderChoice
    status_kind: str
    message: str
    endpoint_url: str
    total_postings: int = 0
    sample_titles: list[str] = Field(default_factory=list)
    latency_ms: int = 0


class FeedPreviewPostingItem(BaseModel):
    """Preview item classified against SQLite prior to user-confirmed import."""

    external_job_id: str
    title: str
    company_name: str
    source_provider: FeedProviderChoice
    source_job_url: str | None = None
    apply_url: str | None = None
    attribution_text: str | None = None
    attribution_url: str | None = None
    location: str | None = None
    geo_restrictions: list[str] = Field(default_factory=list)
    india_eligible: bool | None = None
    india_eligibility_reason: str
    work_mode: WorkModeChoice
    employment_type: EmploymentTypeChoice
    seniority: str
    categories: list[str] = Field(default_factory=list)
    salary_disclosed: bool
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_period: SalaryPeriodChoice
    salary_is_estimated: bool = False
    salary_raw_text: str | None = None
    extracted_skills: list[str] = Field(default_factory=list)
    source_publication_date: str | None = None
    source_expiry_date: str | None = None
    status: Literal["new", "updated", "unchanged", "potential_duplicate"]
    existing_job_id: int | None = None
    changed_fields: list[str] = Field(default_factory=list)
    preserved_user_fields: list[str] = Field(default_factory=list)
    duplicate_candidates: list[DuplicateJobMatch] = Field(default_factory=list)


class FeedSearchPreviewResponse(BaseModel):
    """Live feed search preview before saving to SQLite."""

    source: FeedSourceResponse
    run_id: int
    endpoint_url: str
    fetched_at: str
    total_retrieved: int
    after_local_filter_count: int
    applied_upstream_filters: dict[str, Any] = Field(default_factory=dict)
    local_filters_applied: list[str] = Field(default_factory=list)
    new_count: int
    updated_count: int
    unchanged_count: int
    potential_duplicate_count: int
    warnings: list[str] = Field(default_factory=list)
    postings: list[FeedPreviewPostingItem] = Field(default_factory=list)


class FeedSyncRequest(BaseModel):
    """Explicit user confirmation to sync/import roles from a public feed."""

    query: FeedSearchParams = Field(default_factory=FeedSearchParams)
    import_all: bool = False
    selected_external_ids: list[str] = Field(default_factory=list)
    allow_all_duplicates: bool = False
    allow_duplicate_external_ids: list[str] = Field(default_factory=list)
    auto_link_exact: bool = False
    force_bypass_cooldown: bool = False


class FeedSyncItemResult(BaseModel):
    external_job_id: str
    title: str
    outcome: Literal["imported", "updated", "unchanged", "auto_linked", "duplicate_skipped", "failed"]
    job_id: int | None = None
    reason: str | None = None


class FeedSyncExecutionResponse(BaseModel):
    source: FeedSourceResponse
    run: FeedSyncRunResponse
    applied_upstream_filters: dict[str, Any] = Field(default_factory=dict)
    local_filters_applied: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    items: list[FeedSyncItemResult] = Field(default_factory=list)


class FeedInterestPresetsResponse(BaseModel):
    target_roles: list[str]
    target_locations: list[str]
    india_cities: list[str]
