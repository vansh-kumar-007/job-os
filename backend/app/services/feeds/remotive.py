"""Official Remotive Public Remote Jobs API connector."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

import httpx

from app.core.config import Settings
from app.services.ats.http_client import ATSFetchError, SleepFn, fetch_provider_json
from app.services.feeds.base import (
    FeedFetchResult,
    FeedSearchQuery,
    JobFeedConnector,
    apply_local_feed_filters,
)
from app.services.ingestion.normalizer import build_normalized_candidate

REMOTIVE_ENDPOINT = "https://remotive.com/api/remote-jobs"
REMOTIVE_UPSTREAM_FILTERS = frozenset({"keyword", "company", "category"})


class RemotiveConnector(JobFeedConnector):
    """Keyless public Remotive feed adapter obeying attribution, 24h delay & 4/day policy."""

    provider = "remotive"

    def build_url(self, query: FeedSearchQuery) -> tuple[str, dict[str, Any]]:
        params: dict[str, Any] = {}
        if query.category and query.category.strip():
            params["category"] = query.category.strip()
        if query.keyword and query.keyword.strip():
            params["search"] = query.keyword.strip()
        if query.company and query.company.strip():
            params["company_name"] = query.company.strip()
        if query.limit > 0:
            params["limit"] = min(max(1, query.limit), 100)
        qs = urlencode(params)
        return (f"{REMOTIVE_ENDPOINT}?{qs}" if qs else REMOTIVE_ENDPOINT), params

    def fetch_jobs(
        self,
        query: FeedSearchQuery,
        *,
        settings: Settings | None = None,
        transport: httpx.BaseTransport | None = None,
        sleep_fn: SleepFn | None = None,
    ) -> FeedFetchResult:
        url, params = self.build_url(query)
        payload, final_url = fetch_provider_json(
            url,
            provider=self.provider,
            board_identifier="remote-jobs",
            transport=transport,
            sleep_fn=sleep_fn,
        )
        if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
            raise ATSFetchError(
                "Remotive API response missing 'jobs' array.",
                status_kind="invalid_payload",
                status_code=200,
                provider=self.provider,
            )

        raw_jobs: list[Any] = payload["jobs"]
        candidates = []
        warnings: list[str] = []

        for idx, item in enumerate(raw_jobs):
            if not isinstance(item, dict):
                warnings.append(f"Skipped malformed Remotive entry at index {idx}.")
                continue
            ext_id = str(item.get("id") or "").strip()
            title = str(item.get("title") or "").strip()
            company = str(item.get("company_name") or "").strip()
            listing_url = str(item.get("url") or "").strip() or None
            if not ext_id or not title or not company or not listing_url:
                warnings.append(f"Skipped Remotive item at index {idx}: missing id/title/company/url.")
                continue

            req_loc = str(item.get("candidate_required_location") or "").strip() or None
            geo_list = [req_loc] if req_loc else []
            tags = [str(t).strip() for t in (item.get("tags") or []) if isinstance(t, str) and t.strip()]
            cat = str(item.get("category") or "").strip()
            categories = [cat] if cat else []

            candidates.append(
                build_normalized_candidate(
                    source_provider="remotive",
                    external_job_id=ext_id,
                    title=title,
                    company_name=company,
                    source_job_url=listing_url,
                    apply_url=listing_url,
                    attribution_text="Remotive",
                    attribution_url="https://remotive.com/",
                    source_company_name=company,
                    company_logo_url=item.get("company_logo")
                    if isinstance(item.get("company_logo"), str)
                    else None,
                    location=req_loc,
                    geo_restrictions=geo_list,
                    raw_work_mode="remote",
                    raw_employment_type=item.get("job_type")
                    if isinstance(item.get("job_type"), str)
                    else None,
                    categories=categories,
                    explicit_skills=tags,
                    jd_raw_or_html=item.get("description")
                    if isinstance(item.get("description"), str)
                    else "",
                    salary_raw_text=item.get("salary")
                    if isinstance(item.get("salary"), str)
                    else None,
                    posted_at_raw=item.get("publication_date"),
                    source_metadata={
                        "candidate_required_location": req_loc,
                        "data_delay_notice": "Remotive public feed delays listings by 24h",
                        "tags": tags,
                    },
                    raw_item=item,
                )
            )

        filtered, local_notes = apply_local_feed_filters(
            candidates, query, upstream_supported=REMOTIVE_UPSTREAM_FILTERS
        )
        return FeedFetchResult(
            provider=self.provider,
            endpoint_url=final_url,
            total_raw_items=len(raw_jobs),
            postings=filtered,
            applied_upstream_filters=params,
            local_filters_applied=local_notes,
            item_warnings=warnings,
        )
