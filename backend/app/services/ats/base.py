"""Shared ATS connector models, URL/token extractors, and HTML normalization."""

from __future__ import annotations

import hashlib
import html
import json
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from html.parser import HTMLParser
from typing import Any, Literal
from urllib.parse import quote, urlparse

import httpx

from app.core.exceptions import BadRequestError
from app.schemas.jobs import EmploymentTypeChoice, SalaryPeriodChoice, WorkModeChoice
from app.services.ats.http_client import SleepFn
from app.services.job_parser import canonicalize_url, extract_job_details

ATSProvider = Literal["greenhouse", "lever", "ashby"]
ATSRegion = Literal["global", "eu"]

_TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_HTML_TAG_HINT = re.compile(r"<(?:p|div|ul|ol|li|br|h[1-6]|span|strong|em|b|section|article)\b", re.I)
_ESCAPED_TAG_HINT = re.compile(r"&lt;(?:p|div|ul|ol|li|br|h[1-6]|span|strong|em|b|section|article)\b", re.I)


@dataclass(frozen=True)
class ExtractedBoardIdentifier:
    """Normalized ATS provider/board metadata parsed from a public URL or bare token."""

    provider: ATSProvider
    board_identifier: str
    ats_region: ATSRegion
    board_url: str
    inferred_company_name: str


@dataclass
class NormalizedATSPosting:
    """Normalized official ATS job posting ready for preview or deterministic persistence."""

    provider: ATSProvider
    external_posting_id: str
    internal_job_id: str | None
    title: str
    company_name: str
    canonical_url: str | None
    apply_url: str | None
    location: str | None
    secondary_locations: list[str]
    departments: list[str]
    offices: list[str]
    work_mode: WorkModeChoice
    employment_type: EmploymentTypeChoice
    yoe_min: float | None
    yoe_max: float | None
    salary_disclosed: bool
    salary_min: float | None
    salary_max: float | None
    salary_currency: str | None
    salary_period: SalaryPeriodChoice
    min_cgpa: float | None
    eligible_grad_years: list[int]
    allowed_degrees: list[str]
    extracted_skills: list[str]
    jd_raw_text: str
    jd_parsed: dict[str, Any]
    posted_at: str | None
    provider_updated_at: str | None
    content_checksum: str
    raw_snapshot_text: str


@dataclass
class ATSBoardFetchResult:
    """Full result of fetching and normalizing one public ATS job board."""

    provider: ATSProvider
    board_identifier: str
    ats_region: ATSRegion
    endpoint_url: str
    postings: list[NormalizedATSPosting] = field(default_factory=list)
    total_raw_items: int = 0
    excluded_unlisted_count: int = 0
    item_warnings: list[str] = field(default_factory=list)


class _ATSHtmlStripper(HTMLParser):
    """Strip unsafe tags and convert block/list HTML safely to readable plain text."""

    _BLOCK_TAGS = frozenset(
        {"p", "div", "section", "article", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "blockquote"}
    )

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._chunks: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_l = tag.lower()
        if tag_l in {"script", "style", "noscript"}:
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if tag_l == "br":
            self._chunks.append("\n")
        elif tag_l == "li":
            self._chunks.append("\n- ")
        elif tag_l in self._BLOCK_TAGS:
            self._chunks.append("\n")

    def handle_endtag(self, tag: str) -> None:
        tag_l = tag.lower()
        if tag_l in {"script", "style", "noscript"} and self._skip_depth > 0:
            self._skip_depth -= 1
            return
        if self._skip_depth:
            return
        if tag_l in self._BLOCK_TAGS or tag_l in {"ul", "ol", "li"}:
            self._chunks.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip_depth and data:
            self._chunks.append(data)

    def get_text(self) -> str:
        raw = "".join(self._chunks)
        lines = [re.sub(r"[ \t\xa0]+", " ", line).strip() for line in raw.splitlines()]
        cleaned: list[str] = []
        prev_blank = False
        for line in lines:
            if not line:
                if not prev_blank and cleaned:
                    cleaned.append("")
                prev_blank = True
            else:
                cleaned.append(line)
                prev_blank = False
        return "\n".join(cleaned).strip()


def html_to_clean_text(raw_content: str | None) -> str:
    """Safely unescape double-encoded HTML fragments and render clean plain text."""
    if not raw_content or not raw_content.strip():
        return ""
    candidate = raw_content.strip()
    if _ESCAPED_TAG_HINT.search(candidate):
        candidate = html.unescape(candidate)
    if _HTML_TAG_HINT.search(candidate):
        parser = _ATSHtmlStripper()
        parser.feed(candidate)
        parser.close()
        return parser.get_text()
    return "\n".join(
        line.strip() for line in html.unescape(candidate).splitlines()
    ).strip()


def validate_board_identifier(token: str) -> str:
    """Verify board token/slug contains only safe URL path characters."""
    cleaned = (token or "").strip()
    if not cleaned or not _TOKEN_PATTERN.match(cleaned) or ".." in cleaned:
        raise BadRequestError(
            "Invalid ATS board token/slug. Use only letters, digits, hyphens, underscores, or dots.",
            details={"board_identifier": token},
        )
    return cleaned


def encode_board_segment(token: str) -> str:
    """URL-encode a validated single path segment safely."""
    return quote(validate_board_identifier(token), safe="-_.")


def infer_company_name_from_identifier(board_identifier: str) -> str:
    """Create a human-readable default company name hint from an ATS board token."""
    parts = [p for p in re.split(r"[-_.]+", board_identifier.strip()) if p]
    if not parts:
        return board_identifier.strip()
    return " ".join(part.upper() if len(part) <= 2 else part.capitalize() for part in parts)


def _canonical_board_url(provider: ATSProvider, board_identifier: str, ats_region: ATSRegion) -> str:
    seg = encode_board_segment(board_identifier)
    if provider == "greenhouse":
        return f"https://boards.greenhouse.io/{seg}"
    if provider == "lever":
        host = "jobs.eu.lever.co" if ats_region == "eu" else "jobs.lever.co"
        return f"https://{host}/{seg}"
    return f"https://jobs.ashbyhq.com/{seg}"


def extract_board_identifier(
    raw_input: str,
    *,
    provider_hint: ATSProvider | None = None,
    region_hint: ATSRegion | None = None,
) -> ExtractedBoardIdentifier:
    """Parse a Greenhouse/Lever/Ashby public board URL or raw token cleanly."""
    cleaned = (raw_input or "").strip()
    if not cleaned:
        raise BadRequestError("Board URL or board identifier is required.")

    if "://" not in cleaned and not cleaned.startswith(("boards.", "jobs.", "job-boards.", "api.")):
        if provider_hint is None:
            raise BadRequestError(
                "Please select an ATS provider or paste a full Greenhouse, Lever, or Ashby board URL."
            )
        token = validate_board_identifier(cleaned.strip("/"))
        region: ATSRegion = region_hint if provider_hint == "lever" and region_hint else "global"
        return ExtractedBoardIdentifier(
            provider=provider_hint,
            board_identifier=token,
            ats_region=region,
            board_url=_canonical_board_url(provider_hint, token, region),
            inferred_company_name=infer_company_name_from_identifier(token),
        )

    url_candidate = cleaned if "://" in cleaned else f"https://{cleaned}"
    parsed = urlparse(url_candidate)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise BadRequestError("Provided ATS board URL is invalid.")
    host = (parsed.hostname or "").lower()
    segments = [seg for seg in parsed.path.split("/") if seg]

    detected_provider: ATSProvider | None = None
    detected_region: ATSRegion = "global"
    token: str | None = None

    if host in {"boards.greenhouse.io", "job-boards.greenhouse.io", "job-boards.eu.greenhouse.io"}:
        detected_provider = "greenhouse"
        token = segments[0] if segments else None
    elif host == "boards-api.greenhouse.io":
        detected_provider = "greenhouse"
        if len(segments) >= 3 and segments[0] == "v1" and segments[1] == "boards":
            token = segments[2]
    elif host in {"jobs.lever.co", "api.lever.co"}:
        detected_provider = "lever"
        detected_region = "global"
        if host == "api.lever.co":
            if len(segments) >= 3 and segments[0] == "v0" and segments[1] == "postings":
                token = segments[2]
        else:
            token = segments[0] if segments else None
    elif host in {"jobs.eu.lever.co", "api.eu.lever.co"}:
        detected_provider = "lever"
        detected_region = "eu"
        if host == "api.eu.lever.co":
            if len(segments) >= 3 and segments[0] == "v0" and segments[1] == "postings":
                token = segments[2]
        else:
            token = segments[0] if segments else None
    elif host in {"jobs.ashbyhq.com", "api.ashbyhq.com"}:
        detected_provider = "ashby"
        if host == "api.ashbyhq.com":
            if len(segments) >= 3 and segments[0] == "posting-api" and segments[1] == "job-board":
                token = segments[2]
        else:
            token = segments[0] if segments else None
    else:
        raise BadRequestError(
            f"Unsupported ATS URL host '{host}'. Supported public boards: Greenhouse, Lever (global/EU), Ashby."
        )

    if provider_hint is not None and detected_provider != provider_hint:
        raise BadRequestError(
            f"URL belongs to '{detected_provider}', which does not match selected provider '{provider_hint}'."
        )
    if not token:
        raise BadRequestError(
            f"Could not find a board token/slug in {detected_provider.title()} URL: {cleaned}"
        )

    valid_token = validate_board_identifier(token)
    final_region: ATSRegion = (
        region_hint if detected_provider == "lever" and host == "jobs.lever.co" and region_hint == "eu" else detected_region
    )
    if detected_provider != "lever":
        final_region = "global"
    elif "eu." in host:
        final_region = "eu"

    return ExtractedBoardIdentifier(
        provider=detected_provider,
        board_identifier=valid_token,
        ats_region=final_region,
        board_url=_canonical_board_url(detected_provider, valid_token, final_region),
        inferred_company_name=infer_company_name_from_identifier(valid_token),
    )


def _normalize_iso_date_only(raw_value: str | int | float | None) -> tuple[str | None, str | None]:
    """Return (YYYY-MM-DD, full_iso_utc_or_raw) without guessing missing dates."""
    if raw_value is None:
        return None, None
    if isinstance(raw_value, (int, float)):
        # Lever timestamps use epoch milliseconds
        seconds = float(raw_value) / 1000.0 if abs(float(raw_value)) > 1e11 else float(raw_value)
        dt = datetime.fromtimestamp(seconds, tz=timezone.utc)
        iso_full = dt.replace(microsecond=0).isoformat().replace("+00:00", "Z")
        return dt.strftime("%Y-%m-%d"), iso_full
    if isinstance(raw_value, str):
        text = raw_value.strip()
        if not text:
            return None, None
        m = re.match(r"^(\d{4}-\d{2}-\d{2})", text)
        return (m.group(1) if m else None), text
    return None, None


def _map_work_mode(raw: str | None, *, is_remote: bool | None = None, fallback: WorkModeChoice = "unknown") -> WorkModeChoice:
    if is_remote is True:
        return "remote"
    if isinstance(raw, str):
        lowered = raw.strip().lower().replace("-", "").replace("_", "")
        if lowered == "remote":
            return "remote"
        if lowered == "hybrid":
            return "hybrid"
        if lowered in {"onsite", "inoffice"}:
            return "onsite"
    return fallback


def _map_employment_type(raw: str | None, *, fallback: EmploymentTypeChoice = "unknown") -> EmploymentTypeChoice:
    if isinstance(raw, str):
        lowered = raw.strip().lower().replace("-", "").replace("_", "").replace(" ", "")
        if "intern" in lowered:
            return "internship"
        if "contract" in lowered or "temp" in lowered:
            return "contract"
        if "fulltime" in lowered or lowered == "full":
            return "full_time"
    return fallback


def build_minimum_jd_text(
    *,
    title: str,
    company_name: str,
    location: str | None,
    departments: list[str],
    canonical_url: str | None,
    body_text: str,
) -> str:
    """Ensure non-empty clean JD text containing factual API fields only."""
    cleaned_body = body_text.strip()
    if len(cleaned_body) >= 20:
        return cleaned_body
    header_parts = [f"Role: {title}", f"Company: {company_name}"]
    if location:
        header_parts.append(f"Location: {location}")
    if departments:
        header_parts.append(f"Departments: {', '.join(departments)}")
    if canonical_url:
        header_parts.append(f"Posting URL: {canonical_url}")
    if cleaned_body:
        header_parts.append("")
        header_parts.append(cleaned_body)
    return "\n".join(header_parts)


def finalize_normalized_posting(
    *,
    provider: ATSProvider,
    external_posting_id: str,
    internal_job_id: str | None,
    title: str,
    company_name: str,
    raw_canonical_url: str | None,
    raw_apply_url: str | None,
    location: str | None,
    secondary_locations: list[str],
    departments: list[str],
    offices: list[str],
    raw_work_mode: str | None,
    is_remote: bool | None,
    raw_employment_type: str | None,
    jd_body_text: str,
    posted_at_raw: str | int | float | None,
    updated_at_raw: str | int | float | None,
    salary_disclosed: bool = False,
    salary_min: float | None = None,
    salary_max: float | None = None,
    salary_currency: str | None = None,
    salary_period: SalaryPeriodChoice = "unspecified",
    extra_metadata: dict[str, Any] | None = None,
    raw_item: dict[str, Any],
) -> NormalizedATSPosting:
    """Run deterministic parser enrichment and compute stable change checksum."""
    canonical_url = canonicalize_url(raw_canonical_url)
    apply_url = canonicalize_url(raw_apply_url) if raw_apply_url else None
    jd_raw_text = build_minimum_jd_text(
        title=title,
        company_name=company_name,
        location=location,
        departments=departments,
        canonical_url=canonical_url,
        body_text=jd_body_text,
    )
    draft, _, _, warnings = extract_job_details(
        jd_raw_text,
        source_url=canonical_url,
        title_hint=title,
        company_hint=company_name,
    )

    final_location = location.strip() if location and location.strip() else draft.location
    final_work_mode = _map_work_mode(raw_work_mode, is_remote=is_remote, fallback=draft.work_mode)
    if final_work_mode == "unknown" and final_location and "remote" in final_location.lower():
        final_work_mode = "remote"
    final_emp_type = _map_employment_type(raw_employment_type, fallback=draft.employment_type)

    posted_date, posted_full = _normalize_iso_date_only(posted_at_raw)
    _, updated_full = _normalize_iso_date_only(updated_at_raw)
    provider_updated_at = updated_full or posted_full

    final_salary_disclosed = bool(salary_disclosed or draft.salary_disclosed)
    final_salary_min = salary_min if salary_disclosed else draft.salary_min
    final_salary_max = salary_max if salary_disclosed else draft.salary_max
    final_salary_currency = salary_currency if salary_disclosed else draft.salary_currency
    final_salary_period: SalaryPeriodChoice = salary_period if salary_disclosed else draft.salary_period

    jd_parsed: dict[str, Any] = {
        "sections": draft.sections,
        "warnings": warnings,
        "ats_metadata": {
            "provider": provider,
            "external_posting_id": external_posting_id,
            "internal_job_id": internal_job_id,
            "departments": departments,
            "offices": offices,
            "secondary_locations": secondary_locations,
            "apply_url": apply_url,
            **(extra_metadata or {}),
        },
    }

    checksum_payload = json.dumps(
        {
            "title": title,
            "canonical_url": canonical_url,
            "location": final_location,
            "secondary_locations": secondary_locations,
            "departments": departments,
            "offices": offices,
            "work_mode": final_work_mode,
            "employment_type": final_emp_type,
            "salary_disclosed": final_salary_disclosed,
            "salary_min": final_salary_min,
            "salary_max": final_salary_max,
            "salary_currency": final_salary_currency,
            "salary_period": final_salary_period,
            "jd_raw_text": jd_raw_text,
            "provider_updated_at": provider_updated_at,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    content_checksum = hashlib.sha256(checksum_payload.encode("utf-8")).hexdigest()

    raw_snapshot = json.dumps(raw_item, ensure_ascii=False, indent=2)
    if len(raw_snapshot) > 80000:
        raw_snapshot = raw_snapshot[:80000] + "\n... [truncated]"

    return NormalizedATSPosting(
        provider=provider,
        external_posting_id=external_posting_id,
        internal_job_id=internal_job_id,
        title=title,
        company_name=company_name,
        canonical_url=canonical_url,
        apply_url=apply_url,
        location=final_location,
        secondary_locations=secondary_locations,
        departments=departments,
        offices=offices,
        work_mode=final_work_mode,
        employment_type=final_emp_type,
        yoe_min=draft.yoe_min,
        yoe_max=draft.yoe_max,
        salary_disclosed=final_salary_disclosed,
        salary_min=final_salary_min,
        salary_max=final_salary_max,
        salary_currency=final_salary_currency,
        salary_period=final_salary_period,
        min_cgpa=draft.min_cgpa,
        eligible_grad_years=draft.eligible_grad_years,
        allowed_degrees=draft.allowed_degrees,
        extracted_skills=draft.extracted_skills,
        jd_raw_text=jd_raw_text,
        jd_parsed=jd_parsed,
        posted_at=posted_date,
        provider_updated_at=provider_updated_at,
        content_checksum=content_checksum,
        raw_snapshot_text=raw_snapshot,
    )


class ATSProviderConnector(ABC):
    """Unified contract implemented by Greenhouse, Lever, and Ashby connectors."""

    provider: ATSProvider

    @abstractmethod
    def build_endpoint_url(self, board_identifier: str, *, ats_region: ATSRegion = "global") -> str:
        """Build the primary read-only public API URL for a validated board."""

    @abstractmethod
    def fetch_board_postings(
        self,
        board_identifier: str,
        *,
        company_name: str,
        ats_region: ATSRegion = "global",
        transport: httpx.BaseTransport | None = None,
        sleep_fn: SleepFn | None = None,
    ) -> ATSBoardFetchResult:
        """Fetch, normalize, and validate all currently public postings from the ATS board."""
