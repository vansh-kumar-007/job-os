"""Official Himalayas Public Remote Jobs API connector (cursor pagination + exact applicationLink)."""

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

HIMALAYAS_BROWSE_URL = "https://himalayas.app/jobs/api"
HIMALAYAS_SEARCH_URL = "https://himalayas.app/jobs/api/search"
HIMALAYAS_PAGE_LIMIT = 20
HIMALAYAS_MAX_PAGES = 5
HIMALAYAS_UPSTREAM_FILTERS = frozenset(
    {"keyword", "country", "company", "seniority", "employment_type"}
)


def _extract_himalayas_geo(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for entry in raw:
        if isinstance(entry, str) and entry.strip():
            out.append(entry.strip())
        elif isinstance(entry, dict):
            name = entry.get("name") or entry.get("alpha2") or entry.get("slug")
            if isinstance(name, str) and name.strip():
                out.append(name.strip())
    return out


class HimalayasConnector(JobFeedConnector):
    """Keyless-first Himalayas API adapter enforcing cursor pagination & exact applicationLink."""

    provider = "himalayas"

    def _build_page_url(
        self, query: FeedSearchQuery, *, cursor: str | None = None
    ) -> tuple[str, dict[str, Any]]:
        has_search_filter = any(
            [
                query.keyword and query.keyword.strip(),
                query.country and query.country.strip(),
                query.company and query.company.strip(),
                query.seniority and query.seniority.strip(),
                query.employment_type and query.employment_type.strip(),
                query.timezone and query.timezone.strip(),
            ]
        )
        base = HIMALAYAS_SEARCH_URL if has_search_filter else HIMALAYAS_BROWSE_URL
        params: dict[str, Any] = {"limit": HIMALAYAS_PAGE_LIMIT}
        if cursor:
            params["cursor"] = cursor
        if has_search_filter:
            if query.keyword and query.keyword.strip():
                params["keyword"] = query.keyword.strip()
            if query.country and query.country.strip():
                params["country"] = query.country.strip()
            if query.company and query.company.strip():
                params["company"] = query.company.strip()
            if query.seniority and query.seniority.strip():
                params["seniority"] = query.seniority.strip()
            if query.employment_type and query.employment_type.strip():
                params["employmentType"] = query.employment_type.strip()
            if query.timezone and query.timezone.strip():
                params["timezone"] = query.timezone.strip()
        return f"{base}?{urlencode(params)}", params

    def fetch_jobs(
        self,
        query: FeedSearchQuery,
        *,
        settings: Settings | None = None,
        transport: httpx.BaseTransport | None = None,
        sleep_fn: SleepFn | None = None,
    ) -> FeedFetchResult:
        extra_headers: dict[str, str] = {}
        if settings and settings.himalayas_api_key:
            key = settings.himalayas_api_key.get_secret_value().strip()
            if key:
                extra_headers["Authorization"] = f"Bearer {key}"

        raw_items: list[Any] = []
        seen_cursors: set[str] = set()
        cursor: str | None = None
        last_endpoint, applied_params = self._build_page_url(query, cursor=None)
        target_cap = max(HIMALAYAS_PAGE_LIMIT, min(100, query.limit or 40))

        for _ in range(HIMALAYAS_MAX_PAGES):
            url, page_params = self._build_page_url(query, cursor=cursor)
            payload, final_url = fetch_provider_json(
                url,
                provider=self.provider,
                board_identifier="himalayas-jobs",
                extra_headers=extra_headers or None,
                transport=transport,
                sleep_fn=sleep_fn,
            )
            last_endpoint = final_url
            applied_params = page_params
            if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
                raise ATSFetchError(
                    "Himalayas API response missing 'jobs' array.",
                    status_kind="invalid_payload",
                    status_code=200,
                    provider=self.provider,
                )

            batch = payload["jobs"]
            raw_items.extend(batch)
            next_cursor = payload.get("nextCursor")
            if (
                not batch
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
                warnings.append(f"Skipped malformed Himalayas job at index {idx}.")
                continue
            guid_raw = str(item.get("guid") or item.get("id") or "").strip()
            title = str(item.get("title") or "").strip()
            company = str(item.get("companyName") or "").strip()
            app_link = str(item.get("applicationLink") or "").strip() or None
            if not guid_raw or not title or not company:
                warnings.append(f"Skipped Himalayas item at index {idx}: missing guid/title/companyName.")
                continue

            comp_slug = str(item.get("companySlug") or "").strip() or None
            if guid_raw.startswith(("http://", "https://")):
                src_url = guid_raw
            elif comp_slug:
                src_url = f"https://himalayas.app/companies/{comp_slug}/jobs/{guid_raw}"
            else:
                src_url = "https://himalayas.app/jobs"

            # Contractual compliance: NEVER alter applicationLink! Fall back to src_url only if missing.
            exact_apply_url = app_link or src_url

            geo_list = _extract_himalayas_geo(item.get("locationRestrictions"))
            seniority_list = [
                str(s).strip()
                for s in (item.get("seniority") or [])
                if isinstance(s, str) and s.strip()
            ]
            cats = [
                str(c).strip()
                for c in (item.get("categories") or item.get("parentCategories") or [])
                if isinstance(c, str) and c.strip()
            ]

            s_min = item.get("minSalary")
            s_max = item.get("maxSalary")
            sal_disc = isinstance(s_min, (int, float)) or isinstance(s_max, (int, float))
            currency = (
                str(item["currency"]).strip().upper()
                if isinstance(item.get("currency"), str) and item["currency"].strip()
                else None
            )
            raw_sal_per = str(item.get("salaryPeriod") or "").lower()
            sal_per = (
                "annual"
                if "year" in raw_sal_per or "annual" in raw_sal_per
                else "monthly"
                if "month" in raw_sal_per
                else "hourly"
                if "hour" in raw_sal_per
                else ("annual" if sal_disc else "unspecified")
            )

            cand = build_normalized_candidate(
                source_provider="himalayas",
                external_job_id=guid_raw,
                title=title,
                company_name=company,
                source_job_url=src_url,
                apply_url=exact_apply_url,
                preserve_exact_apply_url=True,
                attribution_text="Himalayas",
                attribution_url="https://himalayas.app/",
                source_company_name=company,
                source_company_id=comp_slug,
                company_logo_url=item.get("companyLogo")
                if isinstance(item.get("companyLogo"), str)
                else None,
                location=", ".join(geo_list) if geo_list else "Remote (Worldwide)",
                geo_restrictions=geo_list,
                empty_geo_means_worldwide=True,
                raw_work_mode="remote",
                raw_employment_type=item.get("employmentType")
                if isinstance(item.get("employmentType"), str)
                else None,
                explicit_levels=seniority_list,
                categories=cats,
                jd_raw_or_html=item.get("description") or item.get("excerpt") or "",
                salary_disclosed=sal_disc,
                salary_min=float(s_min) if isinstance(s_min, (int, float)) else None,
                salary_max=float(s_max) if isinstance(s_max, (int, float)) else None,
                salary_currency=currency,
                salary_period=sal_per,  # type: ignore[arg-type]
                posted_at_raw=item.get("pubDate"),
                expiry_at_raw=item.get("expiryDate"),
                source_metadata={
                    "location_restrictions": geo_list,
                    "timezone_restrictions": item.get("timezoneRestrictions") or [],
                    "exact_application_link_preserved": bool(app_link),
                },
                raw_item=item,
            )
            if not cand.is_active_on_source:
                expired_ids.append(guid_raw)
            else:
                candidates.append(cand)

        filtered, local_notes = apply_local_feed_filters(
            candidates, query, upstream_supported=HIMALAYAS_UPSTREAM_FILTERS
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
