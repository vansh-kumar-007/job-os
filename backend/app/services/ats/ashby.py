"""Official Ashby Public Job Posting API connector."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

import httpx

from app.schemas.jobs import SalaryPeriodChoice
from app.services.ats.base import (
    ATSBoardFetchResult,
    ATSProviderConnector,
    ATSRegion,
    encode_board_segment,
    finalize_normalized_posting,
    html_to_clean_text,
    validate_board_identifier,
)
from app.services.ats.http_client import ATSFetchError, SleepFn, fetch_provider_json


def _map_ashby_interval(raw_interval: str | None) -> SalaryPeriodChoice:
    if not raw_interval:
        return "unspecified"
    lowered = raw_interval.strip().lower()
    if "year" in lowered or "annual" in lowered:
        return "annual"
    if "month" in lowered:
        return "monthly"
    if "hour" in lowered:
        return "hourly"
    return "unspecified"


def _extract_ashby_compensation(
    item: dict[str, Any],
) -> tuple[bool, float | None, float | None, str | None, SalaryPeriodChoice, str | None]:
    comp = item.get("compensation")
    if not isinstance(comp, dict):
        return False, None, None, None, "unspecified", None

    summary_text = (
        str(comp.get("compensationTierSummary") or comp.get("scrapeableCompensationSalarySummary") or "").strip()
        or None
    )
    components = comp.get("summaryComponents")
    if isinstance(components, list):
        for entry in components:
            if not isinstance(entry, dict):
                continue
            comp_type = str(entry.get("compensationType") or "").lower()
            if comp_type and comp_type not in {"salary", "base_salary", "compensation"}:
                continue
            min_v = entry.get("minValue")
            max_v = entry.get("maxValue")
            if isinstance(min_v, (int, float)) or isinstance(max_v, (int, float)):
                currency = (
                    str(entry["currencyCode"]).strip().upper()
                    if isinstance(entry.get("currencyCode"), str) and entry["currencyCode"].strip()
                    else None
                )
                period = _map_ashby_interval(
                    entry.get("interval") if isinstance(entry.get("interval"), str) else None
                )
                return (
                    True,
                    float(min_v) if isinstance(min_v, (int, float)) else None,
                    float(max_v) if isinstance(max_v, (int, float)) else None,
                    currency,
                    period,
                    summary_text,
                )

    return False, None, None, None, "unspecified", summary_text


def _derive_ashby_posting_id(item: dict[str, Any]) -> str | None:
    if item.get("id") is not None and str(item["id"]).strip():
        return str(item["id"]).strip()
    job_url = item.get("jobUrl")
    if isinstance(job_url, str) and job_url.strip():
        segments = [seg for seg in urlparse(job_url.strip()).path.split("/") if seg]
        if segments:
            return segments[-1]
    return None


class AshbyConnector(ATSProviderConnector):
    """Connector for https://api.ashbyhq.com/posting-api/job-board/{name}?includeCompensation=true."""

    provider = "ashby"

    def build_endpoint_url(self, board_identifier: str, *, ats_region: ATSRegion = "global") -> str:
        seg = encode_board_segment(board_identifier)
        return f"https://api.ashbyhq.com/posting-api/job-board/{seg}?includeCompensation=true"

    def fetch_board_postings(
        self,
        board_identifier: str,
        *,
        company_name: str,
        ats_region: ATSRegion = "global",
        transport: httpx.BaseTransport | None = None,
        sleep_fn: SleepFn | None = None,
    ) -> ATSBoardFetchResult:
        board_name = validate_board_identifier(board_identifier)
        endpoint = self.build_endpoint_url(board_name, ats_region=ats_region)
        payload, final_url = fetch_provider_json(
            endpoint,
            provider=self.provider,
            board_identifier=board_name,
            transport=transport,
            sleep_fn=sleep_fn,
        )
        if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
            raise ATSFetchError(
                "Ashby response missing expected 'jobs' array.",
                status_kind="invalid_payload",
                status_code=200,
                provider=self.provider,
            )

        raw_jobs: list[Any] = payload["jobs"]
        result = ATSBoardFetchResult(
            provider=self.provider,
            board_identifier=board_name,
            ats_region="global",
            endpoint_url=final_url,
            total_raw_items=len(raw_jobs),
        )

        for idx, item in enumerate(raw_jobs):
            if not isinstance(item, dict):
                result.item_warnings.append(f"Skipped malformed Ashby item at index {idx}.")
                continue

            # Strictly exclude unlisted postings (only isListed == True is exposed publicly)
            if item.get("isListed") is not True:
                result.excluded_unlisted_count += 1
                continue

            ext_id = _derive_ashby_posting_id(item)
            title = str(item.get("title") or "").strip()
            if not ext_id or not title:
                result.item_warnings.append(
                    f"Skipped Ashby posting at index {idx}: missing id/jobUrl or title."
                )
                continue

            location = (
                item["location"].strip()
                if isinstance(item.get("location"), str) and item["location"].strip()
                else None
            )
            secondary_locations: list[str] = []
            for sec in item.get("secondaryLocations") or []:
                if isinstance(sec, dict) and isinstance(sec.get("location"), str) and sec["location"].strip():
                    secondary_locations.append(sec["location"].strip())
                elif isinstance(sec, str) and sec.strip():
                    secondary_locations.append(sec.strip())

            departments: list[str] = []
            for key in ("department", "team"):
                val = item.get(key)
                if isinstance(val, str) and val.strip() and val.strip() not in departments:
                    departments.append(val.strip())

            body_plain = item.get("descriptionPlain")
            body_html = item.get("descriptionHtml")
            if isinstance(body_plain, str) and body_plain.strip():
                body_text = body_plain.strip()
            elif isinstance(body_html, str) and body_html.strip():
                body_text = html_to_clean_text(body_html)
            else:
                body_text = ""

            sal_disclosed, sal_min, sal_max, sal_curr, sal_period, comp_summary = (
                _extract_ashby_compensation(item)
            )
            extra_meta: dict[str, Any] = {}
            if comp_summary:
                extra_meta["compensation_summary"] = comp_summary
            if item.get("workplaceType"):
                extra_meta["workplace_type"] = item["workplaceType"]
            if item.get("isRemote") is not None:
                extra_meta["is_remote"] = bool(item["isRemote"])

            result.postings.append(
                finalize_normalized_posting(
                    provider=self.provider,
                    external_posting_id=ext_id,
                    internal_job_id=None,
                    title=title,
                    company_name=company_name,
                    raw_canonical_url=item.get("jobUrl")
                    if isinstance(item.get("jobUrl"), str)
                    else None,
                    raw_apply_url=item.get("applyUrl")
                    if isinstance(item.get("applyUrl"), str)
                    else None,
                    location=location,
                    secondary_locations=secondary_locations,
                    departments=departments,
                    offices=[],
                    raw_work_mode=item.get("workplaceType")
                    if isinstance(item.get("workplaceType"), str)
                    else None,
                    is_remote=item.get("isRemote")
                    if isinstance(item.get("isRemote"), bool)
                    else None,
                    raw_employment_type=item.get("employmentType")
                    if isinstance(item.get("employmentType"), str)
                    else None,
                    jd_body_text=body_text,
                    posted_at_raw=item.get("publishedAt"),
                    updated_at_raw=item.get("updatedAt") or item.get("publishedAt"),
                    salary_disclosed=sal_disclosed,
                    salary_min=sal_min,
                    salary_max=sal_max,
                    salary_currency=sal_curr,
                    salary_period=sal_period,
                    extra_metadata=extra_meta,
                    raw_item=item,
                )
            )
        return result
