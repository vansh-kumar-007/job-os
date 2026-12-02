"""Pydantic schemas for P6.03 Prompt-Injection-Quarantined Public Company Research Engine."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.core.helpers import clean_optional_str

ResearchMode = Literal["deterministic", "ollama", "gemini_free"]
ConfidenceLevel = Literal["Verified", "Likely", "Unverified"]
SourceTier = Literal["tier1_official", "tier2_secondary", "tier3_unverified"]
SourceKind = Literal[
    "official_website",
    "careers_page",
    "about_page",
    "engineering_blog",
    "docs_page",
    "github_org",
    "news_release",
    "user_added",
    "other_public",
]
ClaimCategory = Literal[
    "product_overview",
    "business_model",
    "tech_stack",
    "engineering_culture",
    "hiring_signal",
    "interview_process",
    "leadership",
    "recent_news",
    "suggested_resource",
    "other",
]
ClaimVerificationStatus = Literal[
    "auto",
    "user_verified",
    "user_edited",
    "archived",
    "flagged_stale",
]
FreshnessStatus = Literal["fresh", "aging", "outdated", "inaccessible", "manual"]


class CompanyResearchRunRequest(BaseModel):
    urls: list[str] = Field(
        default_factory=list,
        description="Optional explicit public URLs (official site, careers page, engineering blog, docs).",
    )
    execution_mode: ResearchMode = "deterministic"
    discover_subpages: bool = Field(
        default=False,
        description="When true and official website_url is set, also probe safe /about and /careers paths.",
    )
    max_sources: int = Field(default=6, ge=1, le=10)
    approval_token: str | None = Field(default=None, max_length=160)

    @field_validator("approval_token", mode="before")
    @classmethod
    def _clean_opt(cls, value: Any) -> Any:
        if isinstance(value, str):
            return clean_optional_str(value)
        return value


class ManualResearchSourceCreateRequest(BaseModel):
    url: str = Field(..., min_length=8, max_length=1000)
    source_kind: SourceKind = "user_added"
    page_title: str | None = Field(default=None, max_length=300)
    public_excerpt: str | None = Field(default=None, max_length=2500)
    claim_category: ClaimCategory = "other"
    claim_text: str | None = Field(default=None, max_length=1000)
    confidence_level: ConfidenceLevel = "Unverified"
    fetch_live: bool = False


class ResearchClaimUpdateRequest(BaseModel):
    claim_text: str | None = Field(default=None, min_length=3, max_length=1200)
    confidence_level: ConfidenceLevel | None = None
    verification_status: ClaimVerificationStatus | None = None
    user_note: str | None = Field(default=None, max_length=800)


class DiscoveredPublicLink(BaseModel):
    url: str
    label: str
    suggested_type: str
    domain: str


class ResearchSourceResponse(BaseModel):
    id: int
    company_id: int
    research_run_id: int | None = None
    url: str
    canonical_url: str
    domain: str
    source_kind: SourceKind
    source_tier: SourceTier
    fetch_status: str
    http_status: int | None = None
    content_type: str | None = None
    page_title: str | None = None
    content_hash: str | None = None
    content_bytes: int | None = None
    quarantined_excerpt: str | None = None
    discovered_links: list[DiscoveredPublicLink] = Field(default_factory=list)
    injection_detected: bool
    injection_signals: list[str] = Field(default_factory=list)
    freshness_status: FreshnessStatus
    published_date: str | None = None
    fetched_at: str
    last_checked_at: str
    is_archived: bool


class ResearchClaimResponse(BaseModel):
    id: int
    company_id: int
    source_id: int
    research_run_id: int | None = None
    claim_category: ClaimCategory
    claim_text: str
    evidence_excerpt: str | None = None
    source_url: str
    source_tier: SourceTier | None = None
    confidence_level: ConfidenceLevel
    verification_status: ClaimVerificationStatus
    extracted_by: str
    injection_quarantined: bool
    freshness_status: FreshnessStatus
    user_note: str | None = None
    created_at: str
    updated_at: str


class ResearchRunSummaryResponse(BaseModel):
    id: int
    company_id: int
    agent_run_id: int | None = None
    execution_mode: str
    status: str
    requested_urls: list[str] = Field(default_factory=list)
    summary_text: str | None = None
    brief_md_rel_path: str | None = None
    injection_signals_count: int
    sources_attempted: int
    sources_succeeded: int
    claims_extracted: int
    safe_error_summary: str | None = None
    started_at: str
    completed_at: str | None = None


class ResearchHistoryEntryResponse(BaseModel):
    id: int
    company_id: int
    research_run_id: int | None = None
    action_type: str
    summary: str
    snapshot: dict[str, Any] = Field(default_factory=dict)
    created_at: str


class CompanyResearchDossierResponse(BaseModel):
    company_id: int
    company_name: str
    company_slug: str
    website_url: str | None = None
    careers_url: str | None = None
    brief_md_rel_path: str | None = None
    confidence_counts: dict[str, int] = Field(default_factory=dict)
    freshness_counts: dict[str, int] = Field(default_factory=dict)
    injection_warnings_total: int = 0
    latest_run: ResearchRunSummaryResponse | None = None
    runs: list[ResearchRunSummaryResponse] = Field(default_factory=list)
    sources: list[ResearchSourceResponse] = Field(default_factory=list)
    claims: list[ResearchClaimResponse] = Field(default_factory=list)
    suggested_links: list[DiscoveredPublicLink] = Field(default_factory=list)
    history: list[ResearchHistoryEntryResponse] = Field(default_factory=list)


class ResearchCompanyOverviewItem(BaseModel):
    company_id: int
    company_name: str
    company_slug: str
    website_url: str | None = None
    careers_url: str | None = None
    sources_count: int
    verified_claims: int
    likely_claims: int
    unverified_claims: int
    injection_warnings: int
    last_researched_at: str | None = None
    latest_run_status: str | None = None
