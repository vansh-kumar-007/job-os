"""Deterministic normalization helpers shared across public feeds, CSV import, and ATS providers."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any

from app.core.helpers import clean_str_list, normalize_canonical_name
from app.schemas.jobs import EmploymentTypeChoice, SalaryPeriodChoice, WorkModeChoice
from app.services.ats.base import build_minimum_jd_text, html_to_clean_text
from app.services.ingestion.models import NormalizedJobCandidate
from app.services.job_parser import canonicalize_url, extract_job_details

_INDIA_CITY_OR_COUNTRY_RE = re.compile(
    r"\b(?:india|bengaluru|bangalore|delhi|ncr|new delhi|noida|gurugram|gurgaon|hyderabad|pune|mumbai|chennai|kolkata)\b",
    re.I,
)
_WORLDWIDE_RE = re.compile(
    r"\b(?:anywhere|worldwide|global|remote\s*[-–]?\s*worldwide|work from anywhere|anywhere in the world)\b",
    re.I,
)
_NON_INDIA_REGION_RE = re.compile(
    r"\b(?:us\s+only|u\.s\.?\s+only|usa\s+only|united\s+states|north\s+america|canada\s+only|uk\s+only|united\s+kingdom|europe\s+only|eu\s+only|emea|latam|latin\s+america|americas\s+only|australia\s+only|usa|canada|uk|germany|france|brazil|poland|spain|netherlands|singapore\s+only|japan\s+only)\b",
    re.I,
)
_APAC_RE = re.compile(r"\bapac\b|\basia\b", re.I)

_NON_USD_SALARY_RE = re.compile(
    r"(?i)(?:(\$)\s*(\d+(?:,\d+)*(?:\.\d+)?)\s*([kKmM])?(?:\s*(?:-|to|–)\s*\$?\s*(\d+(?:,\d+)*(?:\.\d+)?)\s*([kKmM])?)?(?:\s*(?:/|per\s+)?(year|yr|annual|annually|month|mo|monthly|hour|hr|hourly))?|"
    r"(EUR|€|GBP|£|USD|INR|₹|CAD|AUD)\s*(\d+(?:,\d+)*(?:\.\d+)?)\s*([kKmM]|lpa)?(?:\s*(?:-|to|–)\s*(?:EUR|€|GBP|£|USD|INR|₹|CAD|AUD)?\s*(\d+(?:,\d+)*(?:\.\d+)?)\s*([kKmM]|lpa)?)?(?:\s*(?:/|per\s+)?(year|yr|annual|annually|month|mo|monthly|hour|hr|hourly))?)"
)

SENIORITY_KEYWORDS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("intern", re.compile(r"\b(?:intern|internship|trainee|apprentice)\b", re.I)),
    ("entry", re.compile(r"\b(?:junior|jr\.?|entry[\s-]*level|associate|new[\s-]*grad|fresher|sde[\s-]*1|l1|graduate)\b", re.I)),
    ("lead", re.compile(r"\b(?:staff|principal|lead|architect|manager|director|vp|head of)\b", re.I)),
    ("senior", re.compile(r"\b(?:senior|sr\.?|iii|sde[\s-]*3)\b", re.I)),
    ("mid", re.compile(r"\b(?:mid[\s-]*level|intermediate|ii|sde[\s-]*2)\b", re.I)),
)


def parse_flexible_date(raw_value: str | int | float | None) -> tuple[str | None, bool]:
    """Parse ISO strings or epoch timestamps into (YYYY-MM-DD, is_expired_utc)."""
    if raw_value is None:
        return None, False
    now_date = datetime.now(timezone.utc).date()
    if isinstance(raw_value, (int, float)):
        if raw_value <= 0:
            return None, False
        seconds = float(raw_value) / 1000.0 if abs(float(raw_value)) > 1e11 else float(raw_value)
        try:
            dt = datetime.fromtimestamp(seconds, tz=timezone.utc)
        except (OSError, OverflowError, ValueError):
            return None, False
        return dt.strftime("%Y-%m-%d"), dt.date() < now_date

    text = str(raw_value).strip()
    if not text:
        return None, False
    # Accept YYYY-MM-DD prefix or RFC/datetime ISO forms
    m = re.match(r"^(\d{4}-\d{2}-\d{2})", text)
    if m:
        try:
            parsed = datetime.strptime(m.group(1), "%Y-%m-%d").date()
            return parsed.isoformat(), parsed < now_date
        except ValueError:
            return None, False
    return None, False


def _scale_salary_num(num_str: str, suffix: str | None) -> float:
    base = float(num_str.replace(",", ""))
    suf = (suffix or "").lower()
    if suf == "k":
        return base * 1000.0
    if suf == "m":
        return base * 1_000_000.0
    if suf == "lpa":
        return base * 100_000.0
    return base


def _map_period_word(word: str | None) -> SalaryPeriodChoice:
    if not word:
        return "unspecified"
    w = word.lower()
    if w in {"year", "yr", "annual", "annually", "yearly", "per-year-salary", "per_year"}:
        return "annual"
    if w in {"month", "mo", "monthly", "per_month"}:
        return "monthly"
    if w in {"hour", "hr", "hourly", "per_hour"}:
        return "hourly"
    return "unspecified"


def parse_raw_salary_text(
    raw_salary: str | None,
) -> tuple[bool, float | None, float | None, str | None, SalaryPeriodChoice]:
    """Conservatively parse explicit salary range strings without fabricating or converting currency."""
    if not raw_salary or not raw_salary.strip():
        return False, None, None, None, "unspecified"
    cleaned = raw_salary.strip()
    m = _NON_USD_SALARY_RE.search(cleaned)
    if not m:
        return False, None, None, None, "unspecified"
    if m.group(1) == "$":
        currency = "USD"
        low = _scale_salary_num(m.group(2), m.group(3) or m.group(5))
        high = _scale_salary_num(m.group(4), m.group(5)) if m.group(4) else None
        period = _map_period_word(m.group(6))
        if period == "unspecified" and low >= 20000:
            period = "annual"
        return True, low, high, currency, period

    sym_map = {
        "$": "USD",
        "USD": "USD",
        "€": "EUR",
        "EUR": "EUR",
        "£": "GBP",
        "GBP": "GBP",
        "₹": "INR",
        "INR": "INR",
        "CAD": "CAD",
        "AUD": "AUD",
    }
    raw_curr = (m.group(7) or "").upper()
    currency = sym_map.get(raw_curr, sym_map.get(m.group(7) or "", "USD"))
    low = _scale_salary_num(m.group(8), m.group(9) or m.group(11))
    high = _scale_salary_num(m.group(10), m.group(11)) if m.group(10) else None
    period = _map_period_word(m.group(12))
    if (m.group(9) or "").lower() == "lpa" or (m.group(11) or "").lower() == "lpa":
        period = "annual"
    elif period == "unspecified" and low >= 20000:
        period = "annual"
    return True, low, high, currency, period


def evaluate_india_remote_eligibility(
    *,
    location_text: str | None,
    geo_restrictions: list[str],
    work_mode: WorkModeChoice,
    empty_means_worldwide: bool = False,
) -> tuple[bool | None, str]:
    """Never assume generic 'Remote' accepts India candidates unless explicitly verified."""
    parts = [p.strip() for p in [location_text or "", *geo_restrictions] if p and p.strip()]
    combined = " | ".join(parts)

    if empty_means_worldwide and not geo_restrictions and work_mode == "remote":
        return True, "Worldwide remote (empty locationRestrictions on Himalayas)"

    if not combined:
        return None, "Unspecified — verify geographic eligibility"

    if _INDIA_CITY_OR_COUNTRY_RE.search(combined):
        return True, f"Matches India / Indian city ({combined})"

    if _WORLDWIDE_RE.search(combined):
        return True, f"Worldwide / Anywhere remote ({combined})"

    if _NON_INDIA_REGION_RE.search(combined):
        return False, f"Restricted outside India ({combined})"

    if _APAC_RE.search(combined):
        return None, f"APAC specified — verify India eligibility ({combined})"

    if normalize_canonical_name(combined) == "remote":
        return None, "Marked 'Remote' without country scope — verify India eligibility"

    return None, f"Geographic scope unclear ({combined})"


def detect_seniority(
    title: str,
    *,
    explicit_levels: list[str] | None = None,
    jd_text: str = "",
) -> str:
    """Deterministically detect seniority bucket without guessing ambiguous roles."""
    haystack_parts = [title] + (explicit_levels or [])
    haystack = " ".join(p for p in haystack_parts if p)
    for label, pattern in SENIORITY_KEYWORDS:
        if pattern.search(haystack):
            return label
    if jd_text:
        for label, pattern in SENIORITY_KEYWORDS[:2]:
            if pattern.search(jd_text[:600]):
                return label
    return "unspecified"


def map_work_mode_value(raw: str | None, *, fallback: WorkModeChoice = "unknown") -> WorkModeChoice:
    if not raw:
        return fallback
    norm = raw.strip().lower().replace("-", "").replace("_", "").replace(" ", "")
    if "remote" in norm or "anywhere" in norm or "wfh" in norm:
        return "remote"
    if "hybrid" in norm:
        return "hybrid"
    if "onsite" in norm or "inoffice" in norm:
        return "onsite"
    return fallback


def map_employment_type_value(
    raw: str | None, *, fallback: EmploymentTypeChoice = "unknown"
) -> EmploymentTypeChoice:
    if not raw:
        return fallback
    norm = raw.strip().lower().replace("-", "").replace("_", "").replace(" ", "")
    if "interntofte" in norm or "ppo" in norm:
        return "intern_to_fte"
    if "intern" in norm:
        return "internship"
    if "contract" in norm or "freelance" in norm or "temp" in norm:
        return "contract"
    if "fulltime" in norm or "permanent" in norm:
        return "full_time"
    return fallback


def build_normalized_candidate(
    *,
    source_provider: str,
    external_job_id: str,
    title: str,
    company_name: str,
    source_job_url: str | None,
    apply_url: str | None,
    attribution_text: str | None = None,
    attribution_url: str | None = None,
    source_company_name: str | None = None,
    source_company_id: str | None = None,
    company_logo_url: str | None = None,
    requisition_id: str | None = None,
    location: str | None = None,
    geo_restrictions: list[str] | None = None,
    empty_geo_means_worldwide: bool = False,
    raw_work_mode: str | None = None,
    raw_employment_type: str | None = None,
    explicit_levels: list[str] | None = None,
    categories: list[str] | None = None,
    jd_raw_or_html: str | None = None,
    yoe_min: float | None = None,
    yoe_max: float | None = None,
    salary_disclosed: bool = False,
    salary_min: float | None = None,
    salary_max: float | None = None,
    salary_currency: str | None = None,
    salary_period: SalaryPeriodChoice = "unspecified",
    salary_is_estimated: bool = False,
    salary_raw_text: str | None = None,
    min_cgpa: float | None = None,
    eligible_grad_years: list[int] | None = None,
    allowed_degrees: list[str] | None = None,
    explicit_skills: list[str] | None = None,
    posted_at_raw: str | int | float | None = None,
    expiry_at_raw: str | int | float | None = None,
    source_status_closed: bool = False,
    preserve_exact_apply_url: bool = False,
    source_metadata: dict[str, Any] | None = None,
    raw_item: Any = None,
) -> NormalizedJobCandidate:
    """Construct a fully enriched NormalizedJobCandidate using JOB OS's shared JD parser."""
    cleaned_body = html_to_clean_text(jd_raw_or_html or "")
    canonical_src_url = canonicalize_url(source_job_url)
    if preserve_exact_apply_url and apply_url and apply_url.strip():
        canonical_apply_url: str | None = apply_url.strip()
    else:
        canonical_apply_url = canonicalize_url(apply_url) if apply_url else None
    canonical_url = canonical_src_url or canonicalize_url(canonical_apply_url)

    geo_list = clean_str_list(geo_restrictions or [])
    final_location = (
        location.strip()
        if location and location.strip()
        else (", ".join(geo_list) if geo_list else None)
    )
    cats_list = clean_str_list(categories or [])

    jd_raw_text = build_minimum_jd_text(
        title=title.strip(),
        company_name=company_name.strip(),
        location=final_location,
        departments=cats_list,
        canonical_url=canonical_url,
        body_text=cleaned_body,
    )

    draft, _, _, warnings = extract_job_details(
        jd_raw_text,
        source_url=canonical_url,
        title_hint=title.strip(),
        company_hint=company_name.strip(),
    )

    if not final_location and draft.location:
        final_location = draft.location

    work_mode = map_work_mode_value(raw_work_mode, fallback=draft.work_mode)
    if work_mode == "unknown" and final_location and "remote" in final_location.lower():
        work_mode = "remote"
    employment_type = map_employment_type_value(raw_employment_type, fallback=draft.employment_type)

    # Geographic eligibility check (never assumes 'Remote' means India-eligible)
    india_eligible, india_reason = evaluate_india_remote_eligibility(
        location_text=final_location,
        geo_restrictions=geo_list,
        work_mode=work_mode,
        empty_means_worldwide=empty_geo_means_worldwide,
    )

    # Salary resolution: explicit API values first -> raw salary string -> JD parser
    final_sal_disc = salary_disclosed
    final_sal_min = salary_min
    final_sal_max = salary_max
    final_sal_curr = salary_currency.upper() if salary_currency else None
    final_sal_period = salary_period
    if not final_sal_disc and salary_raw_text:
        p_disc, p_min, p_max, p_curr, p_per = parse_raw_salary_text(salary_raw_text)
        if p_disc:
            final_sal_disc, final_sal_min, final_sal_max, final_sal_curr, final_sal_period = (
                p_disc,
                p_min,
                p_max,
                p_curr,
                p_per,
            )
    if not final_sal_disc and draft.salary_disclosed and not salary_is_estimated:
        final_sal_disc = True
        final_sal_min = draft.salary_min
        final_sal_max = draft.salary_max
        final_sal_curr = draft.salary_currency
        final_sal_period = draft.salary_period

    # If provider marks salary as estimated (e.g. Adzuna salary_is_predicted==1), keep salary_disclosed=False so estimated figures aren't treated as verified compensation
    if salary_is_estimated:
        final_sal_disc = False
        final_sal_min = None
        final_sal_max = None
        final_sal_curr = None
        final_sal_period = "unspecified"

    pub_date, _ = parse_flexible_date(posted_at_raw)
    exp_date, is_expired = parse_flexible_date(expiry_at_raw)
    is_active = not source_status_closed and not is_expired

    merged_skills = clean_str_list([*(explicit_skills or []), *draft.extracted_skills])
    seniority = detect_seniority(title, explicit_levels=explicit_levels, jd_text=jd_raw_text)

    combined_meta = {
        "provider": source_provider,
        "external_job_id": external_job_id,
        "requisition_id": requisition_id,
        "categories": cats_list,
        "geo_restrictions": geo_list,
        "india_eligible": india_eligible,
        "india_eligibility_reason": india_reason,
        "seniority": seniority,
        "salary_is_estimated": salary_is_estimated,
        "salary_raw_text": salary_raw_text,
        "apply_url": canonical_apply_url,
        "attribution_text": attribution_text,
        "attribution_url": attribution_url,
        **(source_metadata or {}),
    }

    jd_parsed: dict[str, Any] = {
        "sections": draft.sections,
        "warnings": warnings,
        "source_metadata": combined_meta,
    }

    checksum_payload = json.dumps(
        {
            "title": title.strip(),
            "company": company_name.strip(),
            "canonical_url": canonical_url,
            "apply_url": canonical_apply_url,
            "location": final_location,
            "work_mode": work_mode,
            "employment_type": employment_type,
            "salary_disclosed": final_sal_disc,
            "salary_min": final_sal_min,
            "salary_max": final_sal_max,
            "salary_currency": final_sal_curr,
            "salary_period": final_sal_period,
            "jd_raw_text": jd_raw_text,
            "pub_date": pub_date,
            "exp_date": exp_date,
            "is_active": is_active,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    content_checksum = hashlib.sha256(checksum_payload.encode("utf-8")).hexdigest()

    if isinstance(raw_item, (dict, list)):
        raw_snapshot = json.dumps(raw_item, ensure_ascii=False, indent=2)
    elif raw_item is not None:
        raw_snapshot = str(raw_item)
    else:
        raw_snapshot = checksum_payload
    if len(raw_snapshot) > 80000:
        raw_snapshot = raw_snapshot[:80000] + "\n... [truncated]"

    return NormalizedJobCandidate(
        source_provider=source_provider,
        external_job_id=external_job_id,
        title=title.strip(),
        company_name=company_name.strip(),
        source_job_url=canonical_src_url,
        apply_url=canonical_apply_url,
        canonical_url=canonical_url,
        attribution_text=attribution_text,
        attribution_url=attribution_url,
        source_company_name=source_company_name or company_name.strip(),
        source_company_id=source_company_id,
        company_logo_url=company_logo_url,
        requisition_id=requisition_id,
        location=final_location,
        geo_restrictions=geo_list,
        india_eligible=india_eligible,
        india_eligibility_reason=india_reason,
        work_mode=work_mode,
        employment_type=employment_type,
        seniority=seniority,
        categories=cats_list,
        yoe_min=yoe_min if yoe_min is not None else draft.yoe_min,
        yoe_max=yoe_max if yoe_max is not None else draft.yoe_max,
        salary_disclosed=final_sal_disc,
        salary_min=final_sal_min,
        salary_max=final_sal_max,
        salary_currency=final_sal_curr,
        salary_period=final_sal_period,
        salary_is_estimated=salary_is_estimated,
        salary_raw_text=salary_raw_text,
        min_cgpa=min_cgpa if min_cgpa is not None else draft.min_cgpa,
        eligible_grad_years=eligible_grad_years if eligible_grad_years else draft.eligible_grad_years,
        allowed_degrees=allowed_degrees if allowed_degrees else draft.allowed_degrees,
        extracted_skills=merged_skills,
        jd_raw_text=jd_raw_text,
        jd_parsed=jd_parsed,
        source_publication_date=pub_date,
        source_expiry_date=exp_date,
        is_active_on_source=is_active,
        content_checksum=content_checksum,
        source_metadata=combined_meta,
        raw_snapshot_text=raw_snapshot,
    )
