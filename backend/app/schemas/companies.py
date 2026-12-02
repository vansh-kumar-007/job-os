"""Pydantic schemas for Company Records and Automatic Workspace Generation."""

from __future__ import annotations

from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator

from app.core.helpers import clean_optional_str, clean_str_list

CompanyPriority = Literal["high", "medium", "low"]
WorkspaceStatus = Literal["pending", "initialized", "failed"]


def _validate_http_url(value: str | None, field_name: str) -> str | None:
    cleaned = clean_optional_str(value)
    if cleaned is None:
        return None
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"{field_name} must be a valid http:// or https:// URL.")
    return cleaned


class CompanyCreate(BaseModel):
    """Create a company record and generate its Companies/<Slug>/ workspace."""

    name: str = Field(..., min_length=1, max_length=200)
    website_url: str | None = Field(default=None, max_length=500)
    careers_url: str | None = Field(default=None, max_length=500)
    industry: str | None = Field(default=None, max_length=120)
    company_size: str | None = Field(default=None, max_length=80)
    hq_location: str | None = Field(default=None, max_length=160)
    india_locations: list[str] = Field(default_factory=list)
    priority: CompanyPriority = "medium"
    notes: str | None = Field(default=None, max_length=4000)
    allow_similar_duplicate: bool = False

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        cleaned = clean_optional_str(value)
        if cleaned is None:
            raise ValueError("Company name is required.")
        return cleaned

    @field_validator("website_url")
    @classmethod
    def _validate_website(cls, value: str | None) -> str | None:
        return _validate_http_url(value, "website_url")

    @field_validator("careers_url")
    @classmethod
    def _validate_careers(cls, value: str | None) -> str | None:
        return _validate_http_url(value, "careers_url")

    @field_validator("industry", "company_size", "hq_location", "notes")
    @classmethod
    def _clean_text(cls, value: str | None) -> str | None:
        return clean_optional_str(value)

    @field_validator("india_locations")
    @classmethod
    def _clean_locs(cls, values: list[str]) -> list[str]:
        return clean_str_list(values)


class CompanyUpdate(BaseModel):
    """Partial update payload for editable company metadata."""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    website_url: str | None = Field(default=None, max_length=500)
    careers_url: str | None = Field(default=None, max_length=500)
    industry: str | None = Field(default=None, max_length=120)
    company_size: str | None = Field(default=None, max_length=80)
    hq_location: str | None = Field(default=None, max_length=160)
    india_locations: list[str] | None = None
    priority: CompanyPriority | None = None
    notes: str | None = Field(default=None, max_length=4000)

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = clean_optional_str(value)
        if cleaned is None:
            raise ValueError("Company name cannot be blank.")
        return cleaned

    @field_validator("website_url")
    @classmethod
    def _validate_website(cls, value: str | None) -> str | None:
        return _validate_http_url(value, "website_url")

    @field_validator("careers_url")
    @classmethod
    def _validate_careers(cls, value: str | None) -> str | None:
        return _validate_http_url(value, "careers_url")

    @field_validator("industry", "company_size", "hq_location", "notes")
    @classmethod
    def _clean_text(cls, value: str | None) -> str | None:
        return clean_optional_str(value)

    @field_validator("india_locations")
    @classmethod
    def _clean_locs(cls, values: list[str] | None) -> list[str] | None:
        if values is None:
            return None
        return clean_str_list(values)


class CompanyMatchCandidate(BaseModel):
    """Matched existing company during dedup check."""

    id: int
    slug: str
    name: str
    workspace_rel_path: str
    workspace_status: WorkspaceStatus
    match_type: Literal["exact", "similar"]


class CompanyMatchCheckResponse(BaseModel):
    """Lookup response for exact & similar existing companies."""

    query_name: str
    normalized_name: str
    exact_match: CompanyMatchCandidate | None = None
    similar_matches: list[CompanyMatchCandidate] = Field(default_factory=list)


class CompanyResponse(BaseModel):
    """Summary company record stored in SQLite."""

    id: int
    slug: str
    normalized_name: str
    name: str
    website_url: str | None = None
    careers_url: str | None = None
    industry: str | None = None
    company_size: str | None = None
    hq_location: str | None = None
    india_locations: list[str] = Field(default_factory=list)
    priority: CompanyPriority
    workspace_rel_path: str
    workspace_status: WorkspaceStatus
    workspace_error: str | None = None
    notes: str | None = None
    linked_job_count: int = 0
    created_at: str
    updated_at: str


class WorkspaceSubdirStatus(BaseModel):
    """Disk inspection status for a single numbered company subfolder."""

    name: str
    relative_path: str
    exists: bool
    file_count: int = 0
    files: list[str] = Field(default_factory=list)


class CompanyLinkedJobSummary(BaseModel):
    """Compact linked job summary rendered inside Company Detail."""

    id: int
    title: str
    location: str | None = None
    work_mode: str
    employment_type: str
    workspace_jd_path: str | None = None
    created_at: str


class CompanyDetailResponse(CompanyResponse):
    """Full company detail with disk workspace verification and linked jobs."""

    company_json_exists: bool
    workspace_subdirs: list[WorkspaceSubdirStatus] = Field(default_factory=list)
    linked_jobs: list[CompanyLinkedJobSummary] = Field(default_factory=list)
