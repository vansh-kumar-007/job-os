"""Unified Job Feed Connector interface, query filters, URL secret redaction, and local filter engine."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Literal
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import httpx

from app.core.config import Settings
from app.services.ats.http_client import SleepFn
from app.services.ingestion.models import NormalizedJobCandidate

FeedProvider = Literal["remotive", "himalayas", "jobicy", "the_muse", "adzuna_in"]

_SENSITIVE_QUERY_KEYS = frozenset({"app_id", "app_key", "api_key", "key", "token"})


def redact_url_secrets(raw_url: str) -> str:
    """Strip sensitive query params (app_id, app_key, api_key) before logging or returning URLs."""
    parsed = urlparse(raw_url)
    if not parsed.query:
        return raw_url
    cleaned_pairs = [
        (k, "[REDACTED]" if k.lower() in _SENSITIVE_QUERY_KEYS else v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=True)
    ]
    return urlunparse(
        (parsed.scheme, parsed.netloc, parsed.path, parsed.params, urlencode(cleaned_pairs), parsed.fragment)
    )


@dataclass
class FeedSearchQuery:
    """User-supplied search parameters across permitted public job feed providers."""

    keyword: str | None = None
    company: str | None = None
    location: str | None = None
    country: str | None = None
    geo: str | None = None
    category: str | None = None
    industry: str | None = None
    seniority: str | None = None
    employment_type: str | None = None
    work_mode: str | None = None
    india_remote_only: bool = False
    salary_min: float | None = None
    posted_after: str | None = None
    timezone: str | None = None
    limit: int = 25


@dataclass
class FeedFetchResult:
    """Normalized response returned by every public job feed connector."""

    provider: FeedProvider
    endpoint_url: str
    total_raw_items: int
    postings: list[NormalizedJobCandidate] = field(default_factory=list)
    expired_external_ids: list[str] = field(default_factory=list)
    applied_upstream_filters: dict[str, Any] = field(default_factory=dict)
    local_filters_applied: list[str] = field(default_factory=list)
    item_warnings: list[str] = field(default_factory=list)


def apply_local_feed_filters(
    postings: list[NormalizedJobCandidate],
    query: FeedSearchQuery,
    *,
    upstream_supported: frozenset[str],
) -> tuple[list[NormalizedJobCandidate], list[str]]:
    """Apply truthful local filtering strictly for attributes unsupported by the upstream API."""
    filtered = list(postings)
    local_notes: list[str] = []

    if query.keyword and query.keyword.strip() and "keyword" not in upstream_supported:
        kw = query.keyword.strip().lower()
        filtered = [
            p
            for p in filtered
            if kw in p.title.lower()
            or kw in p.company_name.lower()
            or kw in p.jd_raw_text.lower()
            or any(kw in s.lower() for s in p.extracted_skills)
        ]
        local_notes.append("keyword (local)")

    if query.company and query.company.strip() and "company" not in upstream_supported:
        comp = query.company.strip().lower()
        filtered = [p for p in filtered if comp in p.company_name.lower()]
        local_notes.append("company (local)")

    if query.location and query.location.strip() and "location" not in upstream_supported:
        loc = query.location.strip().lower()
        filtered = [
            p
            for p in filtered
            if (p.location and loc in p.location.lower())
            or any(loc in g.lower() for g in p.geo_restrictions)
        ]
        local_notes.append("location (local)")

    if query.work_mode and query.work_mode.strip():
        wm = query.work_mode.strip().lower()
        filtered = [p for p in filtered if p.work_mode == wm]
        local_notes.append("work_mode (local)")

    if query.employment_type and query.employment_type.strip() and "employment_type" not in upstream_supported:
        et = query.employment_type.strip().lower()
        filtered = [p for p in filtered if p.employment_type == et]
        local_notes.append("employment_type (local)")

    if query.seniority and query.seniority.strip() and "seniority" not in upstream_supported:
        sen = query.seniority.strip().lower()
        filtered = [
            p for p in filtered if p.seniority == sen or sen in p.title.lower()
        ]
        local_notes.append("seniority (local)")

    if query.india_remote_only:
        filtered = [p for p in filtered if p.india_eligible is True]
        local_notes.append("india_remote_only (verified local geographic filter)")

    if query.salary_min is not None and "salary_min" not in upstream_supported:
        smin = float(query.salary_min)
        filtered = [
            p
            for p in filtered
            if p.salary_disclosed
            and ((p.salary_max is not None and p.salary_max >= smin) or (p.salary_min is not None and p.salary_min >= smin))
        ]
        local_notes.append("salary_min (local)")

    if query.posted_after and query.posted_after.strip():
        pa = query.posted_after.strip()[:10]
        filtered = [
            p
            for p in filtered
            if p.source_publication_date is not None and p.source_publication_date >= pa
        ]
        local_notes.append("posted_after (local)")

    if query.limit > 0 and len(filtered) > query.limit:
        filtered = filtered[: query.limit]

    return filtered, local_notes


class JobFeedConnector(ABC):
    """Unified interface for all permitted public job discovery feed connectors."""

    provider: FeedProvider

    @abstractmethod
    def fetch_jobs(
        self,
        query: FeedSearchQuery,
        *,
        settings: Settings | None = None,
        transport: httpx.BaseTransport | None = None,
        sleep_fn: SleepFn | None = None,
    ) -> FeedFetchResult:
        """Fetch live listings from upstream public API and normalize cleanly."""
