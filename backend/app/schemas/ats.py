"""Pydantic schemas for Official/Public ATS Board Connectors, Preview, and Sync."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.helpers import clean_optional_str
from app.schemas.companies import CompanyMatchCheckResponse
from app.schemas.jobs import DuplicateJobMatch, EmploymentTypeChoice, SalaryPeriodChoice, WorkModeChoice

ATSProviderChoice = Literal["greenhouse", "lever", "ashby"]
ATSRegionChoice = Literal["global", "eu"]
ATSValidationStatusChoice = Literal["unvalidated", "valid", "invalid", "error"]
ATSSyncModeChoice = Literal["test", "preview", "import"]
ATSSyncStatusChoice = Literal["running", "completed", "partial_success", "failed"]
ATSPreviewPostingStatusChoice = Literal[
    "new",
    "updated",
    "unchanged",
    "potential_duplicate",
]
ATSSyncItemOutcomeChoice = Literal[
    "imported",
    "updated",
    "unchanged",
    "duplicate_skipped",
    "failed",
]


class ATSIdentifierExtractRequest(BaseModel):
    """Parse a pasted Greenhouse/Lever/Ashby board URL or identifier without network I/O."""

    input_value: str = Field(..., min_length=1, max_length=1000)
    provider_hint: ATSProviderChoice | None = None
    ats_region: ATSRegionChoice | None = None

    @field_validator("input_value")
    @classmethod
    def _clean_input(cls, value: str) -> str:
        cleaned = clean_optional_str(value)
        if cleaned is None:
            raise ValueError("Board URL or identifier cannot be blank.")
        return cleaned


class ATSSourceSummaryRef(BaseModel):
    """Compact summary if an extracted board matches an already registered ATS source."""

    id: int
    company_id: int
    company_name: str
    provider: ATSProviderChoice
    board_identifier: str
    ats_region: ATSRegionChoice
    enabled: bool


class ATSIdentifierExtractResponse(BaseModel):
    """Resolved provider/board details plus company and duplicate board checks."""

    provider: ATSProviderChoice
    board_identifier: str
    ats_region: ATSRegionChoice
    board_url: str
    inferred_company_name: str
    company_match: CompanyMatchCheckResponse | None = None
    existing_source: ATSSourceSummaryRef | None = None


class ATSTestConnectionRequest(BaseModel):
    """Validate connectivity to an unsaved or registered public ATS board."""

    source_id: int | None = Field(default=None, ge=1)
    board_url_or_token: str | None = Field(default=None, max_length=1000)
    provider: ATSProviderChoice | None = None
    ats_region: ATSRegionChoice = "global"

    @model_validator(mode="after")
    def _check_input(self) -> ATSTestConnectionRequest:
        if self.source_id is None and not clean_optional_str(self.board_url_or_token):
            raise ValueError("Provide either source_id or board_url_or_token.")
        return self


class ATSTestConnectionResponse(BaseModel):
    """Diagnostic connectivity check against the official public ATS endpoint."""

    ok: bool
    provider: ATSProviderChoice
    board_identifier: str
    ats_region: ATSRegionChoice
    endpoint_url: str
    status_kind: str
    message: str
    total_postings: int = 0
    excluded_unlisted_count: int = 0
    sample_titles: list[str] = Field(default_factory=list)
    latency_ms: int = 0


class ATSSourceCreate(BaseModel):
    """Register an official public ATS board attached to a company record."""

    company_id: int | None = Field(default=None, ge=1)
    company_name: str | None = Field(default=None, max_length=200)
    board_url_or_token: str = Field(..., min_length=1, max_length=1000)
    provider: ATSProviderChoice | None = None
    ats_region: ATSRegionChoice | None = None
    enabled: bool = True
    notes: str | None = Field(default=None, max_length=2000)
    validate_connection: bool = False

    @field_validator("board_url_or_token")
    @classmethod
    def _clean_token(cls, value: str) -> str:
        cleaned = clean_optional_str(value)
        if cleaned is None:
            raise ValueError("Board URL or identifier cannot be blank.")
        return cleaned

    @field_validator("company_name", "notes")
    @classmethod
    def _clean_opt(cls, value: str | None) -> str | None:
        return clean_optional_str(value)


class ATSSourceUpdate(BaseModel):
    """Partial update to an ATS board configuration."""

    enabled: bool | None = None
    ats_region: ATSRegionChoice | None = None
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("notes")
    @classmethod
    def _clean_notes(cls, value: str | None) -> str | None:
        return clean_optional_str(value)


class ATSSyncRunResponse(BaseModel):
    """Recorded ATS test, preview, or import run audit log."""

    id: int
    source_id: int
    provider: ATSProviderChoice
    mode: ATSSyncModeChoice
    status: ATSSyncStatusChoice
    started_at: str
    finished_at: str | None = None
    total_retrieved: int = 0
    new_count: int = 0
    updated_count: int = 0
    unchanged_count: int = 0
    duplicate_count: int = 0
    failed_count: int = 0
    delisted_count: int = 0
    error_summary: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class ATSSourceResponse(BaseModel):
    """Registered ATS board source joined with company workspace and sync status."""

    id: int
    company_id: int
    company_name: str
    company_slug: str
    workspace_rel_path: str
    provider: ATSProviderChoice
    board_identifier: str
    ats_region: ATSRegionChoice
    board_url: str | None = None
    enabled: bool
    validation_status: ATSValidationStatusChoice
    last_error: str | None = None
    last_validated_at: str | None = None
    last_sync_attempt_at: str | None = None
    last_successful_sync_at: str | None = None
    last_posting_count: int | None = None
    notes: str | None = None
    linked_active_postings_count: int = 0
    delisted_postings_count: int = 0
    latest_run: ATSSyncRunResponse | None = None
    created_at: str
    updated_at: str


class ATSPreviewPostingItem(BaseModel):
    """Normalized ATS posting classified prior to explicit user import confirmation."""

    external_posting_id: str
    internal_job_id: str | None = None
    title: str
    company_name: str
    canonical_url: str | None = None
    apply_url: str | None = None
    location: str | None = None
    secondary_locations: list[str] = Field(default_factory=list)
    departments: list[str] = Field(default_factory=list)
    offices: list[str] = Field(default_factory=list)
    work_mode: WorkModeChoice
    employment_type: EmploymentTypeChoice
    salary_disclosed: bool
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_period: SalaryPeriodChoice
    extracted_skills: list[str] = Field(default_factory=list)
    posted_at: str | None = None
    provider_updated_at: str | None = None
    status: ATSPreviewPostingStatusChoice
    existing_job_id: int | None = None
    changed_fields: list[str] = Field(default_factory=list)
    preserved_user_fields: list[str] = Field(default_factory=list)
    duplicate_candidates: list[DuplicateJobMatch] = Field(default_factory=list)


class ATSPreviewResponse(BaseModel):
    """Live preview table returned before importing postings into JOB OS."""

    source: ATSSourceResponse
    run_id: int
    endpoint_url: str
    fetched_at: str
    total_retrieved: int
    excluded_unlisted_count: int = 0
    new_count: int
    updated_count: int
    unchanged_count: int
    potential_duplicate_count: int
    would_delist_count: int = 0
    warnings: list[str] = Field(default_factory=list)
    postings: list[ATSPreviewPostingItem] = Field(default_factory=list)


class ATSSyncRequest(BaseModel):
    """User-confirmed import instruction for an ATS board source."""

    import_all: bool = False
    selected_external_ids: list[str] = Field(default_factory=list)
    allow_duplicate_external_ids: list[str] = Field(default_factory=list)
    allow_all_duplicates: bool = False
    mark_missing_delisted: bool = True

    @model_validator(mode="after")
    def _validate_selection(self) -> ATSSyncRequest:
        if not self.import_all and not [x.strip() for x in self.selected_external_ids if x.strip()]:
            raise ValueError("Select at least one posting or set import_all=true.")
        return self


class ATSSyncItemResult(BaseModel):
    """Per-posting outcome produced during ATS import/sync execution."""

    external_posting_id: str
    title: str
    outcome: ATSSyncItemOutcomeChoice
    job_id: int | None = None
    reason: str | None = None


class ATSSyncExecutionResponse(BaseModel):
    """Full transactional summary and sync audit trail after importing ATS postings."""

    source: ATSSourceResponse
    run: ATSSyncRunResponse
    excluded_unlisted_count: int = 0
    warnings: list[str] = Field(default_factory=list)
    items: list[ATSSyncItemResult] = Field(default_factory=list)
