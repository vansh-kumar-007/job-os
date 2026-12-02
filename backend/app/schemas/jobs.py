"""Pydantic schemas for Manual Job Import, Safe URL Preview, and Structured Parsing."""

from __future__ import annotations

from typing import Any, Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.helpers import clean_optional_str, clean_str_list, validate_iso_date
from app.schemas.companies import CompanyMatchCheckResponse

WorkModeChoice = Literal["remote", "hybrid", "onsite", "unknown"]
EmploymentTypeChoice = Literal["full_time", "internship", "intern_to_fte", "contract", "unknown"]
SalaryPeriodChoice = Literal["annual", "monthly", "hourly", "unspecified"]
ImportMethodChoice = Literal["url_fetch", "manual_paste", "manual_entry"]
FetchStatusChoice = Literal[
    "fetched",
    "blocked_by_robots",
    "blocked_fallback",
    "fetch_failed",
    "unsafe_url",
    "manual_paste",
]
ConfidenceChoice = Literal["high", "medium", "low"]


def _validate_optional_http_url(value: str | None) -> str | None:
    cleaned = clean_optional_str(value)
    if cleaned is None:
        return None
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise ValueError("source_url / canonical_url must use http:// or https:// with a valid host.")
    return cleaned


class JobUrlPreviewRequest(BaseModel):
    """Request to safely fetch a public job URL and parse it for user review."""

    url: str = Field(..., min_length=8, max_length=1500)

    @field_validator("url")
    @classmethod
    def _clean_url(cls, value: str) -> str:
        cleaned = clean_optional_str(value)
        if cleaned is None:
            raise ValueError("URL cannot be blank.")
        return cleaned


class JobTextParseRequest(BaseModel):
    """Request to deterministically parse a pasted raw job description."""

    jd_raw_text: str = Field(..., min_length=20, max_length=100000)
    source_url: str | None = Field(default=None, max_length=1500)
    title_hint: str | None = Field(default=None, max_length=200)
    company_hint: str | None = Field(default=None, max_length=200)

    @field_validator("jd_raw_text")
    @classmethod
    def _validate_raw_text(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 20:
            raise ValueError("Please paste at least 20 characters of job description text.")
        return cleaned

    @field_validator("source_url")
    @classmethod
    def _validate_source_url(cls, value: str | None) -> str | None:
        return _validate_optional_http_url(value)

    @field_validator("title_hint", "company_hint")
    @classmethod
    def _clean_hints(cls, value: str | None) -> str | None:
        return clean_optional_str(value)


class DuplicateJobMatch(BaseModel):
    """Existing saved job flagged as a potential duplicate."""

    id: int
    title: str
    company_name: str
    canonical_url: str | None = None
    match_reason: str
    confidence_tier: str | None = None
    confidence_score: float | None = None
    matched_signals: list[str] = Field(default_factory=list)


class ExtractedJobDraft(BaseModel):
    """Reviewable structured job draft produced deterministically before save."""

    title: str | None = None
    company_name: str | None = None
    canonical_url: str | None = None
    location: str | None = None
    work_mode: WorkModeChoice = "unknown"
    employment_type: EmploymentTypeChoice = "unknown"
    yoe_min: float | None = None
    yoe_max: float | None = None
    salary_disclosed: bool = False
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_period: SalaryPeriodChoice = "unspecified"
    min_cgpa: float | None = None
    eligible_grad_years: list[int] = Field(default_factory=list)
    allowed_degrees: list[str] = Field(default_factory=list)
    extracted_skills: list[str] = Field(default_factory=list)
    sections: dict[str, list[str]] = Field(default_factory=dict)
    jd_raw_text: str = ""


class JobImportPreviewResponse(BaseModel):
    """Preview response returned by preview-url and parse endpoints before saving."""

    fetch_status: FetchStatusChoice
    import_method: ImportMethodChoice
    extraction_confidence: ConfidenceChoice
    missing_fields: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    draft: ExtractedJobDraft
    duplicate_candidates: list[DuplicateJobMatch] = Field(default_factory=list)
    company_match: CompanyMatchCheckResponse | None = None


class JobCreatePayload(BaseModel):
    """Validated user-reviewed job payload ready for SQLite persistence."""

    title: str = Field(..., min_length=2, max_length=200)
    company_name: str = Field(..., min_length=1, max_length=200)
    company_id: int | None = Field(default=None, ge=1)
    auto_create_company: bool = True
    canonical_url: str | None = Field(default=None, max_length=1500)
    location: str | None = Field(default=None, max_length=200)
    work_mode: WorkModeChoice = "unknown"
    employment_type: EmploymentTypeChoice = "unknown"
    yoe_min: float | None = Field(default=None, ge=0, le=30)
    yoe_max: float | None = Field(default=None, ge=0, le=30)
    salary_disclosed: bool = False
    salary_min: float | None = Field(default=None, ge=0)
    salary_max: float | None = Field(default=None, ge=0)
    salary_currency: str | None = Field(default=None, max_length=16)
    salary_period: SalaryPeriodChoice | None = "unspecified"
    min_cgpa: float | None = Field(default=None, ge=0, le=100)
    eligible_grad_years: list[int] = Field(default_factory=list)
    allowed_degrees: list[str] = Field(default_factory=list)
    extracted_skills: list[str] = Field(default_factory=list)
    jd_raw_text: str = Field(..., min_length=20, max_length=100000)
    jd_parsed: dict[str, Any] = Field(default_factory=dict)
    import_method: ImportMethodChoice = "manual_paste"
    posted_at: str | None = Field(default=None, max_length=32)
    deadline_at: str | None = Field(default=None, max_length=32)
    allow_duplicate: bool = False

    @field_validator("title", "company_name")
    @classmethod
    def _validate_required(cls, value: str) -> str:
        cleaned = clean_optional_str(value)
        if cleaned is None:
            raise ValueError("Title and company_name cannot be blank.")
        return cleaned

    @field_validator("canonical_url")
    @classmethod
    def _validate_url(cls, value: str | None) -> str | None:
        return _validate_optional_http_url(value)

    @field_validator("location", "salary_currency")
    @classmethod
    def _clean_opt(cls, value: str | None) -> str | None:
        return clean_optional_str(value)

    @field_validator("jd_raw_text")
    @classmethod
    def _validate_raw(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 20:
            raise ValueError("jd_raw_text must contain at least 20 characters.")
        return cleaned

    @field_validator("posted_at", "deadline_at")
    @classmethod
    def _validate_dates(cls, value: str | None) -> str | None:
        return validate_iso_date(value, "date")

    @field_validator("allowed_degrees", "extracted_skills")
    @classmethod
    def _clean_lists(cls, values: list[str]) -> list[str]:
        return clean_str_list(values)

    @field_validator("eligible_grad_years")
    @classmethod
    def _validate_years(cls, years: list[int]) -> list[int]:
        cleaned: list[int] = []
        for year in years:
            if not (2000 <= year <= 2045):
                raise ValueError("eligible_grad_years entries must be between 2000 and 2045.")
            if year not in cleaned:
                cleaned.append(year)
        return sorted(cleaned)

    @model_validator(mode="after")
    def _validate_ranges(self) -> JobCreatePayload:
        if self.yoe_min is not None and self.yoe_max is not None and self.yoe_max < self.yoe_min:
            raise ValueError("yoe_max cannot be less than yoe_min.")
        if (
            self.salary_min is not None
            and self.salary_max is not None
            and self.salary_max < self.salary_min
        ):
            raise ValueError("salary_max cannot be less than salary_min.")
        if not self.salary_disclosed:
            self.salary_min = None
            self.salary_max = None
            self.salary_currency = None
        return self


class JobUpdatePayload(BaseModel):
    """Partial update payload for editing saved job metadata."""

    title: str | None = Field(default=None, min_length=2, max_length=200)
    company_name: str | None = Field(default=None, min_length=1, max_length=200)
    company_id: int | None = Field(default=None, ge=1)
    canonical_url: str | None = Field(default=None, max_length=1500)
    location: str | None = Field(default=None, max_length=200)
    work_mode: WorkModeChoice | None = None
    employment_type: EmploymentTypeChoice | None = None
    yoe_min: float | None = Field(default=None, ge=0, le=30)
    yoe_max: float | None = Field(default=None, ge=0, le=30)
    salary_disclosed: bool | None = None
    salary_min: float | None = Field(default=None, ge=0)
    salary_max: float | None = Field(default=None, ge=0)
    salary_currency: str | None = Field(default=None, max_length=16)
    salary_period: SalaryPeriodChoice | None = None
    min_cgpa: float | None = Field(default=None, ge=0, le=100)
    eligible_grad_years: list[int] | None = None
    allowed_degrees: list[str] | None = None
    extracted_skills: list[str] | None = None
    posted_at: str | None = Field(default=None, max_length=32)
    deadline_at: str | None = Field(default=None, max_length=32)
    is_active: bool | None = None

    @field_validator("canonical_url")
    @classmethod
    def _validate_url(cls, value: str | None) -> str | None:
        return _validate_optional_http_url(value)

    @field_validator("posted_at", "deadline_at")
    @classmethod
    def _validate_dates(cls, value: str | None) -> str | None:
        return validate_iso_date(value, "date")


class JobSourceResponse(BaseModel):
    """Recorded source attribution for an imported job."""

    id: int
    job_id: int
    source_name: str
    source_url: str | None = None
    fetch_status: str
    fetched_at: str


class JobSourceLinkSummary(BaseModel):
    """Rich consolidated provenance & exact apply-link record per upstream provider."""

    source_provider: str
    external_job_id: str
    requisition_id: str | None = None
    source_job_url: str | None = None
    apply_url: str | None = None
    attribution_text: str | None = None
    attribution_url: str | None = None
    source_publication_date: str | None = None
    source_expiry_date: str | None = None
    is_active_on_source: bool = True
    first_seen_at: str
    last_seen_at: str


class JobResponse(BaseModel):
    """Saved job summary returned by list endpoints."""

    id: int
    company_id: int | None = None
    dedup_fingerprint: str
    title: str
    company_name: str
    canonical_url: str | None = None
    primary_apply_url: str | None = None
    source_providers: list[str] = Field(default_factory=list)
    location: str | None = None
    work_mode: WorkModeChoice
    employment_type: EmploymentTypeChoice
    yoe_min: float | None = None
    yoe_max: float | None = None
    salary_disclosed: bool
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_period: SalaryPeriodChoice | None = None
    min_cgpa: float | None = None
    eligible_grad_years: list[int] = Field(default_factory=list)
    allowed_degrees: list[str] = Field(default_factory=list)
    extracted_skills: list[str] = Field(default_factory=list)
    import_method: ImportMethodChoice
    posted_at: str | None = None
    deadline_at: str | None = None
    workspace_jd_path: str | None = None
    is_active: bool
    latest_eligibility_status: str | None = None
    latest_fit_score: float | None = None
    created_at: str
    updated_at: str


class JobDetailResponse(JobResponse):
    """Detailed job view including raw JD, parsed sections, and source attribution."""

    jd_raw_text: str
    jd_parsed: dict[str, Any] = Field(default_factory=dict)
    sources: list[JobSourceResponse] = Field(default_factory=list)
    source_links: list[JobSourceLinkSummary] = Field(default_factory=list)
