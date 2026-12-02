"""Official Jobicy Public Remote Jobs API connector (strictly keyless public tier)."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

import httpx

from app.core.config import Settings
from app.schemas.jobs import SalaryPeriodChoice
from app.services.ats.http_client import ATSFetchError, SleepFn, fetch_provider_json
from app.services.feeds.base import (
    FeedFetchResult,
    FeedSearchQuery,
    JobFeedConnector,
    apply_local_feed_filters,
)
from app.services.ingestion.normalizer import build_normalized_candidate

JOBICY_PUBLIC_URL = "https://jobicy.com/api/jobs"
JOBICY_STATUS_URL = "https://jobicy.com/api/jobs/status"
JOBICY_MAX_PAGES = 4
JOBICY_UPSTREAM_FILTERS = frozenset(
    {"keyword", "geo", "industry", "seniority", "employment_type"}
)


def _map_jobicy_period(raw: str | None) -> SalaryPeriodChoice:
    if not raw:
        return "unspecified"
    low = raw.strip().lower()
    if "year" in low or "annual" in low:
        return "annual"
    if "month" in low:
        return "monthly"
    if "hour" in low:
        return "hourly"
    return "unspecified"


class JobicyConnector(JobFeedConnector):
    """Strictly keyless public Jobicy API adapter (zero Commercial API / wallet usage)."""

    provider = "jobicy"

    def _build_page_url(
        self, query: FeedSearchQuery, *, cursor: str | None = None
    ) -> tuple[str, dict[str, Any]]:
        count = min(max(1, query.limit or 50), 100)
        params: dict[str, Any] = {"count": count}
        if cursor:
            params["cursor"] = cursor
        if query.geo and query.geo.strip():
            params["geo"] = query.geo.strip()
        if query.industry and query.industry.strip():
            params["industry"] = query.industry.strip()
        elif query.category and query.category.strip():
            params["industry"] = query.category.strip()
        if query.keyword and query.keyword.strip():
            params["tag"] = query.keyword.strip()
        if query.seniority and query.seniority.strip():
            params["level"] = query.seniority.strip()
        if query.employment_type and query.employment_type.strip():
            params["type"] = query.employment_type.strip()
        return f"{JOBICY_PUBLIC_URL}?{urlencode(params)}", params

    def fetch_jobs(
        self,
        query: FeedSearchQuery,
        *,
        settings: Settings | None = None,
        transport: httpx.BaseTransport | None = None,
        sleep_fn: SleepFn | None = None,
    ) -> FeedFetchResult:
        raw_items: list[Any] = []
        seen_cursors: set[str] = set()
        cursor: str | None = None
        last_endpoint, applied_params = self._build_page_url(query, cursor=None)
        target_cap = max(20, min(200, query.limit or 50))

        for _ in range(JOBICY_MAX_PAGES):
            url, page_params = self._build_page_url(query, cursor=cursor)
            payload, final_url = fetch_provider_json(
                url,
                provider=self.provider,
                board_identifier="jobicy-public",
                # Strict guard: never pass Bearer/Authorization headers to commercial endpoints
                transport=transport,
                sleep_fn=sleep_fn,
            )
            last_endpoint = final_url
            applied_params = page_params
            if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
                raise ATSFetchError(
                    "Jobicy public API response missing 'jobs' array.",
                    status_kind="invalid_payload",
                    status_code=200,
                    provider=self.provider,
                )

            batch = payload["jobs"]
            raw_items.extend(batch)
            next_cursor = payload.get("nextCursor")
            has_more = bool(payload.get("hasMore"))
            if (
                not has_more
                or not batch
                or not isinstance(next_cursor, str)
                or not next_cursor.strip()
                or next_cursor in seen_cursors
                or len(raw_items) >= target_cap
            ):
                break
            seen_cursors.add(next_cursor)
            cursor = next_cursor

        candidates = []
        expired_ids: list[str] = []
        warnings: list[str] = []

        for idx, item in enumerate(raw_items):
            if not isinstance(item, dict):
                warnings.append(f"Skipped malformed Jobicy item at index {idx}.")
                continue
            ext_id = str(item.get("id") or "").strip()
            title = str(item.get("jobTitle") or "").strip()
            company = str(item.get("companyName") or "").strip()
            listing_url = str(item.get("url") or "").strip() or None
            if not ext_id or not title or not company or not listing_url:
                warnings.append(f"Skipped Jobicy item at index {idx}: missing id/jobTitle/companyName/url.")
                continue

            job_geo = str(item.get("jobGeo") or "").strip() or None
            geo_list = [job_geo] if job_geo else []
            industries = [
                str(i).strip()
                for i in (item.get("jobIndustry") or [])
                if isinstance(i, str) and i.strip()
            ]
            job_types = [
                str(t).strip()
                for t in (item.get("jobType") or [])
                if isinstance(t, str) and t.strip()
            ]
            job_level = str(item.get("jobLevel") or "").strip() or None

            s_min = item.get("salaryMin")
            s_max = item.get("salaryMax")
            sal_disc = isinstance(s_min, (int, float)) or isinstance(s_max, (int, float))
            sal_curr = (
                str(item["salaryCurrency"]).strip().upper()
                if isinstance(item.get("salaryCurrency"), str) and item["salaryCurrency"].strip()
                else None
            )
            sal_per = _map_jobicy_period(
                item.get("salaryPeriod") if isinstance(item.get("salaryPeriod"), str) else None
            )

            # Policy compliance: Keep Jobicy public URL as apply_url; credit Jobicy visibly
            cand = build_normalized_candidate(
                source_provider="jobicy",
                external_job_id=ext_id,
                title=title,
                company_name=company,
                source_job_url=listing_url,
                apply_url=listing_url,
                attribution_text="Jobicy",
                attribution_url="https://jobicy.com/",
                source_company_name=company,
                source_company_id=str(item.get("companySlug") or "").strip() or None,
                company_logo_url=item.get("companyLogo")
                if isinstance(item.get("companyLogo"), str)
                else None,
                location=job_geo,
                geo_restrictions=geo_list,
                raw_work_mode="remote",
                raw_employment_type=job_types[0] if job_types else None,
                explicit_levels=[job_level] if job_level else None,
                categories=industries,
                jd_raw_or_html=item.get("jobDescription") or item.get("jobExcerpt") or "",
                salary_disclosed=sal_disc,
                salary_min=float(s_min) if isinstance(s_min, (int, float)) else None,
                salary_max=float(s_max) if isinstance(s_max, (int, float)) else None,
                salary_currency=sal_curr,
                salary_period=sal_per,
                posted_at_raw=item.get("pubDate"),
                expiry_at_raw=item.get("expiryDate"),
                source_metadata={
                    "job_geo": job_geo,
                    "job_level": job_level,
                    "rolling_7day_window_notice": "Disappearance from 7-day feed does not imply closed",
                },
                raw_item=item,
            )
            if not cand.is_active_on_source:
                expired_ids.append(ext_id)
            else:
                candidates.append(cand)

        filtered, local_notes = apply_local_feed_filters(
            candidates, query, upstream_supported=JOBICY_UPSTREAM_FILTERS
        )
        return FeedFetchResult(
            provider=self.provider,
            endpoint_url=last_endpoint,
            total_raw_items=len(raw_items),
            postings=filtered,
            expired_external_ids=expired_ids,
            applied_upstream_filters=applied_params,
            local_filters_applied=local_notes,
            item_warnings=warnings,
        )

    def check_listing_statuses(
        self,
        external_ids: list[str],
        *,
        transport: httpx.BaseTransport | None = None,
        sleep_fn: SleepFn | None = None,
    ) -> dict[str, str]:
        """Batch-check whether previously synced Jobicy listings remain active or closed."""
        cleaned = [x.strip() for x in external_ids if x.strip()]
        if not cleaned:
            return {}
        statuses: dict[str, str] = {}
        for i in range(0, len(cleaned), 50):
            chunk = cleaned[i : i + 50]
            url = f"{JOBICY_STATUS_URL}?{urlencode({'ids': ','.join(chunk)})}"
            payload, _ = fetch_provider_json(
                url,
                provider=self.provider,
                board_identifier="jobicy-status",
                transport=transport,
                sleep_fn=sleep_fn,
            )
            items = payload.get("statuses") if isinstance(payload, dict) else payload
            if isinstance(items, dict):
                for k, v in items.items():
                    statuses[str(k)] = str(v).lower()
            elif isinstance(items, list):
                for entry in items:
                    if isinstance(entry, dict) and entry.get("id") is not None:
                        statuses[str(entry["id"])] = str(entry.get("status") or "unknown").lower()
        return statuses
