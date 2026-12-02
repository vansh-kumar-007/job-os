"""Official Lever Public Postings API connector (global + EU endpoints)."""

from __future__ import annotations

from typing import Any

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

LEVER_PAGE_LIMIT = 100
LEVER_MAX_PAGES = 20


def _compose_lever_body(item: dict[str, Any]) -> str:
    sections: list[str] = []

    opening = item.get("openingPlain") or html_to_clean_text(item.get("opening"))
    if isinstance(opening, str) and opening.strip():
        sections.append(opening.strip())

    desc = item.get("descriptionPlain") or html_to_clean_text(item.get("description"))
    if isinstance(desc, str) and desc.strip():
        sections.append(desc.strip())

    raw_lists = item.get("lists")
    if isinstance(raw_lists, list):
        for lst in raw_lists:
            if not isinstance(lst, dict):
                continue
            heading = str(lst.get("text") or "").strip()
            content = html_to_clean_text(
                lst.get("content") if isinstance(lst.get("content"), str) else ""
            )
            block_lines: list[str] = []
            if heading:
                block_lines.append(heading)
            if content:
                block_lines.append(content)
            if block_lines:
                sections.append("\n".join(block_lines))

    additional = item.get("additionalPlain") or html_to_clean_text(item.get("additional"))
    if isinstance(additional, str) and additional.strip():
        sections.append(additional.strip())

    return "\n\n".join(sections).strip()


def _extract_lever_salary(
    item: dict[str, Any],
) -> tuple[bool, float | None, float | None, str | None, SalaryPeriodChoice]:
    sal = item.get("salaryRange")
    if not isinstance(sal, dict):
        return False, None, None, None, "unspecified"
    s_min = sal.get("min")
    s_max = sal.get("max")
    if not isinstance(s_min, (int, float)) and not isinstance(s_max, (int, float)):
        return False, None, None, None, "unspecified"
    currency = (
        str(sal["currency"]).strip().upper()
        if isinstance(sal.get("currency"), str) and sal["currency"].strip()
        else None
    )
    interval_raw = str(sal.get("interval") or "").strip().lower()
    period: SalaryPeriodChoice = "unspecified"
    if "year" in interval_raw or "annual" in interval_raw:
        period = "annual"
    elif "month" in interval_raw:
        period = "monthly"
    elif "hour" in interval_raw:
        period = "hourly"
    return (
        True,
        float(s_min) if isinstance(s_min, (int, float)) else None,
        float(s_max) if isinstance(s_max, (int, float)) else None,
        currency,
        period,
    )


class LeverConnector(ATSProviderConnector):
    """Connector for https://api[.eu].lever.co/v0/postings/{site}."""

    provider = "lever"

    def build_endpoint_url(
        self,
        board_identifier: str,
        *,
        ats_region: ATSRegion = "global",
        skip: int = 0,
        limit: int = LEVER_PAGE_LIMIT,
    ) -> str:
        seg = encode_board_segment(board_identifier)
        host = "api.eu.lever.co" if ats_region == "eu" else "api.lever.co"
        return f"https://{host}/v0/postings/{seg}?mode=json&skip={skip}&limit={limit}"

    def fetch_board_postings(
        self,
        board_identifier: str,
        *,
        company_name: str,
        ats_region: ATSRegion = "global",
        transport: httpx.BaseTransport | None = None,
        sleep_fn: SleepFn | None = None,
    ) -> ATSBoardFetchResult:
        site = validate_board_identifier(board_identifier)
        seen_ids: set[str] = set()
        raw_items: list[Any] = []
        last_endpoint = self.build_endpoint_url(site, ats_region=ats_region, skip=0, limit=LEVER_PAGE_LIMIT)

        for page_idx in range(LEVER_MAX_PAGES):
            skip = page_idx * LEVER_PAGE_LIMIT
            page_url = self.build_endpoint_url(
                site, ats_region=ats_region, skip=skip, limit=LEVER_PAGE_LIMIT
            )
            payload, final_url = fetch_provider_json(
                page_url,
                provider=self.provider,
                board_identifier=site,
                transport=transport,
                sleep_fn=sleep_fn,
            )
            last_endpoint = final_url
            if not isinstance(payload, list):
                raise ATSFetchError(
                    "Lever response must be a JSON array of job postings.",
                    status_kind="invalid_payload",
                    status_code=200,
                    provider=self.provider,
                )
            if not payload:
                break

            page_new_count = 0
            for item in payload:
                item_id = str(item.get("id")).strip() if isinstance(item, dict) and item.get("id") else None
                if item_id and item_id in seen_ids:
                    continue
                if item_id:
                    seen_ids.add(item_id)
                raw_items.append(item)
                page_new_count += 1

            # Stop when final partial page reached or pagination endpoint ignores skip
            if len(payload) < LEVER_PAGE_LIMIT or page_new_count == 0:
                break

        result = ATSBoardFetchResult(
            provider=self.provider,
            board_identifier=site,
            ats_region=ats_region,
            endpoint_url=last_endpoint,
            total_raw_items=len(raw_items),
        )

        for idx, item in enumerate(raw_items):
            if not isinstance(item, dict):
                result.item_warnings.append(f"Skipped malformed Lever item at index {idx}.")
                continue
            ext_id = str(item.get("id") or "").strip()
            title = str(item.get("text") or "").strip()
            if not ext_id or not title:
                result.item_warnings.append(
                    f"Skipped Lever posting at index {idx}: missing id or text."
                )
                continue

            cats = item.get("categories") if isinstance(item.get("categories"), dict) else {}
            location = str(cats.get("location") or "").strip() or None
            all_locs = [
                str(loc).strip()
                for loc in (cats.get("allLocations") or [])
                if isinstance(loc, str) and loc.strip() and loc.strip() != location
            ]
            departments: list[str] = []
            for key in ("department", "team"):
                val = cats.get(key)
                if isinstance(val, str) and val.strip() and val.strip() not in departments:
                    departments.append(val.strip())

            body_text = _compose_lever_body(item)
            sal_disclosed, sal_min, sal_max, sal_curr, sal_period = _extract_lever_salary(item)
            extra_meta: dict[str, Any] = {}
            if item.get("workplaceType"):
                extra_meta["workplace_type"] = item["workplaceType"]
            if cats.get("commitment"):
                extra_meta["commitment"] = cats["commitment"]
            if item.get("country"):
                extra_meta["country"] = item["country"]

            result.postings.append(
                finalize_normalized_posting(
                    provider=self.provider,
                    external_posting_id=ext_id,
                    internal_job_id=None,
                    title=title,
                    company_name=company_name,
                    raw_canonical_url=item.get("hostedUrl")
                    if isinstance(item.get("hostedUrl"), str)
                    else None,
                    raw_apply_url=item.get("applyUrl")
                    if isinstance(item.get("applyUrl"), str)
                    else None,
                    location=location,
                    secondary_locations=all_locs,
                    departments=departments,
                    offices=[],
                    raw_work_mode=item.get("workplaceType")
                    if isinstance(item.get("workplaceType"), str)
                    else None,
                    is_remote=None,
                    raw_employment_type=cats.get("commitment")
                    if isinstance(cats.get("commitment"), str)
                    else None,
                    jd_body_text=body_text,
                    posted_at_raw=item.get("createdAt"),
                    updated_at_raw=item.get("updatedAt") or item.get("createdAt"),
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
