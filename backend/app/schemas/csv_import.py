"""Pydantic schemas for Bulk CSV Job Importer, Column Mapping, Preview, and Formula-Safe Export."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

CSV_TARGET_FIELDS: tuple[str, ...] = (
    "title",
    "company_name",
    "location",
    "jd_raw_text",
    "apply_url",
    "source_url",
    "source_name",
    "work_mode",
    "employment_type",
    "salary_raw",
    "experience_raw",
    "skills",
    "posted_at",
    "deadline_at",
    "min_cgpa",
    "eligible_grad_years",
    "allowed_degrees",
    "requisition_id",
    "external_job_id",
)

CsvValidationStatusChoice = Literal["valid", "invalid", "potential_duplicate"]
CsvBatchStatusChoice = Literal["previewed", "completed", "partial_success", "failed", "cancelled"]
CsvRowOutcomeChoice = Literal[
    "pending",
    "imported",
    "updated",
    "unchanged",
    "skipped_invalid",
    "skipped_duplicate",
    "failed",
    "cancelled",
]


class CsvPreviewRequest(BaseModel):
    """Upload CSV content (UTF-8 / UTF-8 BOM via raw text or base64) for dry-run validation."""

    filename: str = Field(..., min_length=1, max_length=255)
    csv_content: str | None = Field(default=None, max_length=6_000_000)
    csv_base64: str | None = Field(default=None, max_length=8_000_000)
    column_mapping: dict[str, str | None] = Field(default_factory=dict)
    remember_mappings: bool = True


class CsvRemapRequest(BaseModel):
    """Re-apply explicit header mappings to an existing staged CSV batch."""

    column_mapping: dict[str, str | None]
    remember_mappings: bool = True


class CsvRowValidationErrorItem(BaseModel):
    row_number: int
    field_name: str
    problem: str
    suggested_correction: str


class CsvDuplicateRef(BaseModel):
    id: int | None = None
    csv_row_number: int | None = None
    title: str
    company_name: str
    match_reason: str


class CsvPreviewRowItem(BaseModel):
    row_number: int
    validation_status: CsvValidationStatusChoice
    outcome: CsvRowOutcomeChoice
    outcome_reason: str | None = None
    imported_job_id: int | None = None
    raw_row: dict[str, str] = Field(default_factory=dict)
    title: str | None = None
    company_name: str | None = None
    location: str | None = None
    work_mode: str = "unknown"
    employment_type: str = "unknown"
    apply_url: str | None = None
    source_name: str = "csv_import"
    posted_at: str | None = None
    deadline_at: str | None = None
    extracted_skills: list[str] = Field(default_factory=list)
    errors: list[CsvRowValidationErrorItem] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    duplicate_candidates: list[CsvDuplicateRef] = Field(default_factory=list)


class CsvBatchPreviewResponse(BaseModel):
    batch_id: int
    filename: str
    encoding: str
    status: CsvBatchStatusChoice
    total_rows: int
    valid_rows: int
    invalid_rows: int
    duplicate_rows: int
    imported_count: int
    updated_count: int
    skipped_count: int
    failed_count: int
    missing_required_count: int = 0
    headers: list[str] = Field(default_factory=list)
    column_mapping: dict[str, str | None] = Field(default_factory=dict)
    unknown_headers: list[str] = Field(default_factory=list)
    available_target_fields: list[str] = Field(default_factory=lambda: list(CSV_TARGET_FIELDS))
    warnings: list[str] = Field(default_factory=list)
    rows: list[CsvPreviewRowItem] = Field(default_factory=list)
    created_at: str
    completed_at: str | None = None


class CsvCommitRequest(BaseModel):
    """Explicit confirmation to import valid/selected rows or cancel staged batch."""

    mode: Literal["valid_only", "selected"] = "valid_only"
    selected_row_numbers: list[int] = Field(default_factory=list)
    allow_duplicate_row_numbers: list[int] = Field(default_factory=list)
    allow_all_duplicates: bool = False
    cancel: bool = False
