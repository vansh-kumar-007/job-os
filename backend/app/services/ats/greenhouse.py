"""Official Greenhouse Public Job Board API connector."""

from __future__ import annotations

from typing import Any

import httpx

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


class GreenhouseConnector(ATSProviderConnector):
    """Connector for https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true."""

    provider = "greenhouse"

    def build_endpoint_url(self, board_identifier: str, *, ats_region: ATSRegion = "global") -> str:
        seg = encode_board_segment(board_identifier)
        return f"https://boards-api.greenhouse.io/v1/boards/{seg}/jobs?content=true"

    def fetch_board_postings(
        self,
        board_identifier: str,
        *,
        company_name: str,
        ats_region: ATSRegion = "global",
        transport: httpx.BaseTransport | None = None,
        sleep_fn: SleepFn | None = None,
    ) -> ATSBoardFetchResult:
        token = validate_board_identifier(board_identifier)
        endpoint = self.build_endpoint_url(token, ats_region=ats_region)
        payload, final_url = fetch_provider_json(
            endpoint,
            provider=self.provider,
            board_identifier=token,
            transport=transport,
            sleep_fn=sleep_fn,
        )
        if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
            raise ATSFetchError(
                "Greenhouse response missing expected 'jobs' array.",
                status_kind="invalid_payload",
                status_code=200,
                provider=self.provider,
            )

        raw_jobs: list[Any] = payload["jobs"]
        result = ATSBoardFetchResult(
            provider=self.provider,
            board_identifier=token,
            ats_region="global",
            endpoint_url=final_url,
            total_raw_items=len(raw_jobs),
        )

        for idx, item in enumerate(raw_jobs):
            if not isinstance(item, dict):
                result.item_warnings.append(f"Skipped malformed Greenhouse item at index {idx}.")
                continue
            ext_id = item.get("id")
            title = str(item.get("title") or "").strip()
            if ext_id is None or not str(ext_id).strip() or not title:
                result.item_warnings.append(
                    f"Skipped Greenhouse posting at index {idx}: missing id or title."
                )
                continue

            loc_obj = item.get("location")
            location_name: str | None = None
            if isinstance(loc_obj, dict) and isinstance(loc_obj.get("name"), str):
                location_name = loc_obj["name"].strip() or None
            elif isinstance(loc_obj, str):
                location_name = loc_obj.strip() or None

            departments = [
                str(d["name"]).strip()
                for d in (item.get("departments") or [])
                if isinstance(d, dict) and isinstance(d.get("name"), str) and d["name"].strip()
            ]
            offices = [
                str(o["name"]).strip()
                for o in (item.get("offices") or [])
                if isinstance(o, dict) and isinstance(o.get("name"), str) and o["name"].strip()
            ]
            body_text = html_to_clean_text(
                item.get("content") if isinstance(item.get("content"), str) else ""
            )

            extra_meta: dict[str, Any] = {}
            if item.get("requisition_id") is not None:
                extra_meta["requisition_id"] = str(item["requisition_id"])
            if item.get("metadata") is not None:
                extra_meta["custom_metadata"] = item["metadata"]

            internal_id = (
                str(item["internal_job_id"]).strip()
                if item.get("internal_job_id") is not None
                else None
            )

            result.postings.append(
                finalize_normalized_posting(
                    provider=self.provider,
                    external_posting_id=str(ext_id).strip(),
                    internal_job_id=internal_id,
                    title=title,
                    company_name=company_name,
                    raw_canonical_url=item.get("absolute_url")
                    if isinstance(item.get("absolute_url"), str)
                    else None,
                    raw_apply_url=None,
                    location=location_name,
                    secondary_locations=[],
                    departments=departments,
                    offices=offices,
                    raw_work_mode=None,
                    is_remote=None,
                    raw_employment_type=None,
                    jd_body_text=body_text,
                    posted_at_raw=item.get("first_published") or item.get("updated_at"),
                    updated_at_raw=item.get("updated_at"),
                    extra_metadata=extra_meta,
                    raw_item=item,
                )
            )
        return result
