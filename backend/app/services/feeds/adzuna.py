"""Optional Personal-Use Adzuna India (in) API adapter — disabled unless explicitly configured."""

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
    redact_url_secrets,
)
from app.services.ingestion.normalizer import build_normalized_candidate

ADZUNA_INDIA_BASE = "https://api.adzuna.com/v1/api/jobs/in/search"
ADZUNA_UPSTREAM_FILTERS = frozenset({"keyword", "location", "salary_min", "employment_type"})


class AdzunaIndiaConnector(JobFeedConnector):
    """Strict opt-in personal Adzuna India connector (never active without local credentials)."""

    provider = "adzuna_in"

    def fetch_jobs(
        self,
        query: FeedSearchQuery,
        *,
        settings: Settings | None = None,
        transport: httpx.BaseTransport | None = None,
        sleep_fn: SleepFn | None = None,
    ) -> FeedFetchResult:
        app_id = (
            settings.adzuna_app_id.get_secret_value().strip()
            if settings and settings.adzuna_app_id
            else ""
        )
        app_key = (
            settings.adzuna_app_key.get_secret_value().strip()
            if settings and settings.adzuna_app_key
            else ""
        )
        if not app_id or not app_key:
            raise ATSFetchError(
                "Adzuna India requires personal ADZUNA_APP_ID and ADZUNA_APP_KEY configured in local .env "
                "and explicit user activation.",
                status_kind="credentials_required",
                status_code=400,
                provider=self.provider,
            )

        results_per_page = min(max(1, query.limit or 20), 50)
        params: dict[str, Any] = {
            "app_id": app_id,
            "app_key": app_key,
            "results_per_page": results_per_page,
            "content-type": "application/json",
        }
        if query.keyword and query.keyword.strip():
            params["what"] = query.keyword.strip()
        if query.location and query.location.strip():
            params["where"] = query.location.strip()
        if query.salary_min is not None:
            params["salary_min"] = int(query.salary_min)
        if query.employment_type == "full_time":
            params["full_time"] = 1
        elif query.employment_type == "contract":
            params["contract"] = 1

        url = f"{ADZUNA_INDIA_BASE}/1?{urlencode(params)}"
        payload, final_url = fetch_provider_json(
            url,
            provider=self.provider,
            board_identifier="adzuna-india",
            transport=transport,
            sleep_fn=sleep_fn,
        )
        safe_endpoint = redact_url_secrets(final_url)

        if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
            raise ATSFetchError(
                "Adzuna India API response missing 'results' array.",
                status_kind="invalid_payload",
                status_code=200,
                provider=self.provider,
            )

        raw_items: list[Any] = payload["results"]
        candidates = []
        warnings: list[str] = []

        for idx, item in enumerate(raw_items):
            if not isinstance(item, dict):
                warnings.append(f"Skipped malformed Adzuna result at index {idx}.")
                continue
            ext_id = str(item.get("id") or "").strip()
            title = str(item.get("title") or "").strip()
            comp_obj = item.get("company") if isinstance(item.get("company"), dict) else {}
            company = str(comp_obj.get("display_name") or "").strip()
            redirect_url = str(item.get("redirect_url") or "").strip() or None
            if not ext_id or not title or not company or not redirect_url:
                warnings.append(f"Skipped Adzuna item at index {idx}: missing id/title/company/redirect_url.")
                continue

            loc_obj = item.get("location") if isinstance(item.get("location"), dict) else {}
            loc_display = str(loc_obj.get("display_name") or "").strip() or "India"
            area = [
                str(a).strip() for a in (loc_obj.get("area") or []) if isinstance(a, str) and a.strip()
            ]
            cat_obj = item.get("category") if isinstance(item.get("category"), dict) else {}
            cat_label = str(cat_obj.get("label") or "").strip()

            s_min = item.get("salary_min")
            s_max = item.get("salary_max")
            is_predicted = bool(item.get("salary_is_predicted") == 1 or str(item.get("salary_is_predicted")) == "1")
            sal_disc = (isinstance(s_min, (int, float)) or isinstance(s_max, (int, float))) and not is_predicted

            candidates.append(
                build_normalized_candidate(
                    source_provider="adzuna_in",
                    external_job_id=ext_id,
                    title=title,
                    company_name=company,
                    source_job_url=redirect_url,
                    apply_url=redirect_url,
                    attribution_text="Adzuna India",
                    attribution_url="https://www.adzuna.in/",
                    source_company_name=company,
                    location=loc_display,
                    geo_restrictions=area or [loc_display],
                    raw_employment_type=item.get("contract_type")
                    if isinstance(item.get("contract_type"), str)
                    else None,
                    categories=[cat_label] if cat_label else [],
                    jd_raw_or_html=item.get("description")
                    if isinstance(item.get("description"), str)
                    else "",
                    salary_disclosed=sal_disc,
                    salary_min=float(s_min) if sal_disc and isinstance(s_min, (int, float)) else None,
                    salary_max=float(s_max) if sal_disc and isinstance(s_max, (int, float)) else None,
                    salary_currency="INR" if sal_disc else None,
                    salary_period="annual" if sal_disc else "unspecified",
                    salary_is_estimated=is_predicted,
                    posted_at_raw=item.get("created"),
                    source_metadata={"location_area": area, "salary_is_predicted": is_predicted},
                    raw_item=item,
                )
            )

        filtered, local_notes = apply_local_feed_filters(
            candidates, query, upstream_supported=ADZUNA_UPSTREAM_FILTERS
        )
        safe_params = {k: v for k, v in params.items() if k not in {"app_id", "app_key"}}
        return FeedFetchResult(
            provider=self.provider,
            endpoint_url=safe_endpoint,
            total_raw_items=len(raw_items),
            postings=filtered,
            applied_upstream_filters=safe_params,
            local_filters_applied=local_notes,
            item_warnings=warnings,
        )
