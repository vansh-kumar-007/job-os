"""Shared normalized job ingestion models reused across public feeds, CSV import, and deduplication."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.schemas.jobs import EmploymentTypeChoice, SalaryPeriodChoice, WorkModeChoice


@dataclass
class NormalizedJobCandidate:
    """Provider-agnostic job payload ready for preview, dedup comparison, or SQLite persistence."""

    source_provider: str
    external_job_id: str
    title: str
    company_name: str
    source_job_url: str | None = None
    apply_url: str | None = None
    canonical_url: str | None = None
    attribution_text: str | None = None
    attribution_url: str | None = None
    source_company_name: str | None = None
    source_company_id: str | None = None
    company_logo_url: str | None = None
    requisition_id: str | None = None
    location: str | None = None
    geo_restrictions: list[str] = field(default_factory=list)
    india_eligible: bool | None = None
    india_eligibility_reason: str = "Unspecified — verify geographic eligibility"
    work_mode: WorkModeChoice = "unknown"
    employment_type: EmploymentTypeChoice = "unknown"
    seniority: str = "unspecified"
    categories: list[str] = field(default_factory=list)
    yoe_min: float | None = None
    yoe_max: float | None = None
    salary_disclosed: bool = False
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_period: SalaryPeriodChoice = "unspecified"
    salary_is_estimated: bool = False
    salary_raw_text: str | None = None
    min_cgpa: float | None = None
    eligible_grad_years: list[int] = field(default_factory=list)
    allowed_degrees: list[str] = field(default_factory=list)
    extracted_skills: list[str] = field(default_factory=list)
    jd_raw_text: str = ""
    jd_parsed: dict[str, Any] = field(default_factory=dict)
    source_publication_date: str | None = None
    source_expiry_date: str | None = None
    is_active_on_source: bool = True
    content_checksum: str = ""
    source_metadata: dict[str, Any] = field(default_factory=dict)
    raw_snapshot_text: str = ""
