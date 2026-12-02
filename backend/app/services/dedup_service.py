"""Deterministic multi-signal job deduplication engine, queue, safe merge & audit log."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from difflib import SequenceMatcher
import hashlib
import json
import re
import sqlite3
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.core.helpers import decode_json_list, normalize_canonical_name, utc_now_iso
from app.db import DatabaseManager
from app.schemas.dedup import (
    DedupCandidateResponse,
    DedupConfidenceTier,
    DedupDecisionLogResponse,
    DedupJobSideSummary,
    DedupMergeResponse,
    DedupResolveRequest,
    DedupScanResponse,
    DedupSignalBreakdown,
)
from app.schemas.jobs import DuplicateJobMatch
from app.services.ingestion.models import NormalizedJobCandidate

_LEGAL_SUFFIXES = frozenset(
    {
        "inc",
        "incorporated",
        "ltd",
        "limited",
        "llc",
        "corp",
        "corporation",
        "pvt",
        "private",
        "llp",
        "plc",
        "gmbh",
        "co",
        "sa",
        "bv",
    }
)
_OPTIONAL_DESCRIPTOR_SUFFIXES = frozenset(
    {"technologies", "technology", "systems", "solutions", "software", "labs", "india", "group", "holdings", "ai"}
)
_TRACKING_QUERY_PARAMS = frozenset(
    {
        "utm_source",
        "utm_medium",
        "utm_campaign",
        "utm_term",
        "utm_content",
        "ref",
        "referer",
        "source",
        "src",
        "fbclid",
        "gclid",
        "trk",
        "lever-source",
        "gh_src",
    }
)
_GENERIC_ROOT_PATHS = frozenset({"", "/", "/careers", "/jobs", "/job", "/work-with-us"})

_CITY_ALIASES = {
    "bangalore": "bengaluru",
    "blr": "bengaluru",
    "gurgaon": "gurugram",
    "ggn": "gurugram",
    "bombay": "mumbai",
    "madras": "chennai",
    "calcutta": "kolkata",
    "hyd": "hyderabad",
    "sf": "sanfrancisco",
    "nyc": "newyork",
}
_NON_CITY_LOCATION_WORDS = frozenset(
    {
        "india",
        "usa",
        "united",
        "states",
        "us",
        "uk",
        "kingdom",
        "remote",
        "hybrid",
        "onsite",
        "on-site",
        "in-office",
        "work",
        "from",
        "home",
        "wfh",
        "anywhere",
        "worldwide",
        "global",
        "apac",
        "emea",
        "latam",
        "only",
        "preferred",
        "office",
        "karnataka",
        "maharashtra",
        "telangana",
        "tamil",
        "nadu",
        "haryana",
        "delhi",
        "ncr",
        "ka",
        "mh",
        "ca",
        "tx",
        "ny",
        "wa",
    }
)

_REQ_ID_RE = re.compile(
    r"(?:req(?:uisition)?\s*(?:id|no\.?|number|#|:)\s*|job\s*id\s*[:#]\s*)([A-Za-z0-9][A-Za-z0-9_-]{2,24})",
    re.IGNORECASE,
)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_PUNCT_RE = re.compile(r"[^a-z0-9\s]+")
_TRAILING_TAG_RE = re.compile(r"\s*(?:\([^)]{1,40}\)|\[[^\]]{1,40}\]|[-|–—]\s*(?:remote|hybrid|onsite|full[- ]?time|part[- ]?time|contract|india|bengaluru|bangalore|hyderabad|mumbai|delhi|pune|chennai))\s*$", re.IGNORECASE)

_SENIORITY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("intern", re.compile(r"\b(intern|internship|co-op|coop|trainee|apprentice)\b", re.IGNORECASE)),
    (
        "entry",
        re.compile(
            r"\b(junior|jr\.?|entry[- ]?level|associate|new\s+grad|graduate|fresher|sde[- ]?(?:i|1)|l3|ic1)\b",
            re.IGNORECASE,
        ),
    ),
    ("mid", re.compile(r"\b(mid[- ]?level|sde[- ]?(?:ii|2)|l4|ic2)\b", re.IGNORECASE)),
    ("senior", re.compile(r"\b(senior|sr\.?|sde[- ]?(?:iii|3)|l5|ic3)\b", re.IGNORECASE)),
    (
        "staff_plus",
        re.compile(
            r"\b(staff|principal|distinguished|architect|lead|l6|l7|director|vp|manager|head\s+of)\b",
            re.IGNORECASE,
        ),
    ),
)

_SPECIALIZATION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("frontend", re.compile(r"\b(frontend|front-end|front\s+end|react|angular|vue|ui\s+engineer)\b", re.IGNORECASE)),
    ("backend", re.compile(r"\b(backend|back-end|back\s+end|server[- ]side|api\s+engineer)\b", re.IGNORECASE)),
    ("fullstack", re.compile(r"\b(fullstack|full-stack|full\s+stack)\b", re.IGNORECASE)),
    ("mobile_ios", re.compile(r"\b(ios|swift|swiftui)\b", re.IGNORECASE)),
    ("mobile_android", re.compile(r"\b(android|kotlin)\b", re.IGNORECASE)),
    (
        "ml_ai",
        re.compile(
            r"\b(machine\s+learning|\bml\b|deep\s+learning|\bllm\b|\bnlp\b|computer\s+vision|applied\s+ai|ai\s+engineer|genai)\b",
            re.IGNORECASE,
        ),
    ),
    ("data_eng", re.compile(r"\b(data\s+engineer|etl|data\s+platform)\b", re.IGNORECASE)),
    ("data_sci", re.compile(r"\b(data\s+scientist)\b", re.IGNORECASE)),
    ("devops_sre", re.compile(r"\b(devops|\bsre\b|site\s+reliability|infrastructure\s+engineer|cloud\s+engineer)\b", re.IGNORECASE)),
    ("security", re.compile(r"\b(security\s+engineer|appsec|infosec|cybersecurity)\b", re.IGNORECASE)),
    ("qa", re.compile(r"\b(\bqa\b|quality\s+assurance|sdet|test\s+engineer)\b", re.IGNORECASE)),
)


@dataclass
class _ComparableJob:
    """In-memory normalized projection of a saved job row or incoming candidate."""

    job_id: int | None
    title: str
    company_name: str
    canonical_url: str | None
    urls: set[str]
    requisition_ids: set[str]
    location: str | None
    work_mode: str
    employment_type: str
    salary_disclosed: bool
    salary_min: float | None
    salary_max: float | None
    salary_currency: str | None
    salary_period: str | None
    posted_at: str | None
    deadline_at: str | None
    is_active: bool
    extracted_skills: list[str]
    jd_raw_text: str
    source_providers: list[str]
    source_links_count: int = 0
    applications_count: int = 0
    has_ats_link: bool = False
    user_edited_fields: list[str] = field(default_factory=list)
    primary_apply_url: str | None = None
    created_at: str = ""


@dataclass
class PairMatchEvaluation:
    """Detailed deterministic score breakdown between two job snapshots."""

    recommended_survivor_job_id: int | None
    confidence_tier: DedupConfidenceTier
    confidence_score: float
    matched_signals: list[str]
    mismatch_blockers: list[str]
    differences: dict[str, Any]
    breakdown: DedupSignalBreakdown


def normalize_matching_url(raw_url: str | None) -> str | None:
    """Normalize a posting or apply URL by removing tracking query params and fragments."""
    if not raw_url or not raw_url.strip():
        return None
    try:
        parsed = urlparse(raw_url.strip())
    except ValueError:
        return None
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return None
    host = parsed.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    path = parsed.path.rstrip("/") or "/"
    filtered_q = [
        (k.lower(), v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if k.lower() not in _TRACKING_QUERY_PARAMS
    ]
    filtered_q.sort()
    query_str = urlencode(filtered_q)
    if path.lower() in _GENERIC_ROOT_PATHS and not query_str:
        return None
    return urlunparse(("https", host, path, "", query_str, ""))


def _normalize_company_base(name: str) -> tuple[str, str]:
    """Return (strict_legal_stripped_name, descriptor_stripped_base)."""
    cleaned = _PUNCT_RE.sub(" ", (name or "").lower()).strip()
    tokens = cleaned.split()
    while tokens and tokens[-1] in _LEGAL_SUFFIXES:
        tokens.pop()
    strict_name = " ".join(tokens)
    base_tokens = list(tokens)
    while len(base_tokens) > 1 and base_tokens[-1] in _OPTIONAL_DESCRIPTOR_SUFFIXES:
        base_tokens.pop()
    return strict_name, " ".join(base_tokens)


def _company_similarity(name_a: str, name_b: str) -> tuple[float, bool]:
    strict_a, base_a = _normalize_company_base(name_a)
    strict_b, base_b = _normalize_company_base(name_b)
    if not strict_a or not strict_b:
        return 0.0, False
    if strict_a == strict_b:
        return 1.0, True
    if base_a == base_b and base_a:
        return 0.90, False
    seq = SequenceMatcher(None, strict_a, strict_b).ratio()
    tok_a, tok_b = set(strict_a.split()), set(strict_b.split())
    jacc = len(tok_a & tok_b) / max(1, len(tok_a | tok_b))
    return max(seq, jacc), False


def _clean_title_for_matching(title: str) -> str:
    curr = (title or "").strip()
    for _ in range(3):
        updated = _TRAILING_TAG_RE.sub("", curr).strip()
        if updated == curr:
            break
        curr = updated
    cleaned = _PUNCT_RE.sub(" ", curr.lower())
    return " ".join(cleaned.split())


def extract_seniority_band(title: str) -> str | None:
    """Return coarse seniority band if explicitly named in a role title."""
    for band, pattern in _SENIORITY_PATTERNS:
        if pattern.search(title or ""):
            return band
    return None


def extract_specializations(title: str) -> set[str]:
    """Return explicit functional specialization families detected in a title."""
    found: set[str] = set()
    for spec, pattern in _SPECIALIZATION_PATTERNS:
        if pattern.search(title or ""):
            found.add(spec)
    return found


def extract_requisition_ids_from_text(text: str) -> set[str]:
    """Conservatively extract explicit requisition IDs labeled in title/JD text."""
    return {m.group(1).upper() for m in _REQ_ID_RE.finditer(text or "")}


def _clean_jd_text(raw: str) -> str:
    stripped = _HTML_TAG_RE.sub(" ", raw or "")
    stripped = _PUNCT_RE.sub(" ", stripped.lower())
    return " ".join(stripped.split())


def _word_shingles(cleaned_text: str, k: int = 4) -> set[str]:
    words = cleaned_text.split()
    if len(words) < 12:
        return set(words)
    n = k if len(words) >= 30 else min(3, len(words))
    return {" ".join(words[i : i + n]) for i in range(len(words) - n + 1)}


def _extract_city_tokens(location: str | None) -> tuple[set[str], bool]:
    if not location:
        return set(), False
    lowered = _PUNCT_RE.sub(" ", location.lower())
    words = lowered.split()
    is_remote = "remote" in words or "wfh" in words or "anywhere" in words
    cities: set[str] = set()
    for w in words:
        canonical = _CITY_ALIASES.get(w, w)
        if canonical in _NON_CITY_LOCATION_WORDS or len(canonical) < 2:
            continue
        cities.add(canonical)
    return cities, is_remote


def _parse_date(val: str | None) -> date | None:
    if not val:
        return None
    s = val.strip()
    if len(s) >= 10:
        try:
            return date.fromisoformat(s[:10])
        except ValueError:
            pass
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def _location_assessment(
    loc_a: str | None, wm_a: str, loc_b: str | None, wm_b: str
) -> tuple[float, bool, str | None]:
    """Return (score_bonus, is_material_mismatch, explanation)."""
    cities_a, rem_a = _extract_city_tokens(loc_a)
    cities_b, rem_b = _extract_city_tokens(loc_b)
    remote_a = wm_a == "remote" or rem_a
    remote_b = wm_b == "remote" or rem_b

    if remote_a and remote_b:
        return 8.0, False, "Both roles are remote-compatible"
    if cities_a and cities_b:
        if cities_a & cities_b:
            return 8.0, False, f"Matching location ({', '.join(sorted(cities_a & cities_b))})"
        # Only raise hard mismatch if neither side is purely remote, OR both specify disjoint cities cleanly
        if not (remote_a and remote_b):
            return 0.0, True, f"Locations differ materially ({loc_a} vs {loc_b})"
    if loc_a and loc_b and normalize_canonical_name(loc_a) == normalize_canonical_name(loc_b):
        return 8.0, False, f"Same location ({loc_a})"
    if wm_a != "unknown" and wm_b != "unknown" and wm_a == wm_b:
        return 4.0, False, f"Same work mode ({wm_a})"
    return 0.0, False, None


def _salary_overlaps(a: _ComparableJob, b: _ComparableJob) -> bool:
    if not (a.salary_disclosed and b.salary_disclosed):
        return False
    if a.salary_currency and b.salary_currency and a.salary_currency.upper() != b.salary_currency.upper():
        return False
    if a.salary_period and b.salary_period and a.salary_period != b.salary_period:
        return False
    min_a = a.salary_min if a.salary_min is not None else a.salary_max
    max_a = a.salary_max if a.salary_max is not None else a.salary_min
    min_b = b.salary_min if b.salary_min is not None else b.salary_max
    max_b = b.salary_max if b.salary_max is not None else b.salary_min
    if min_a is None or max_a is None or min_b is None or max_b is None:
        return False
    # 15% tolerance window to allow rounded bounds across aggregators
    lo_a, hi_a = min_a * 0.85, max_a * 1.15
    return lo_a <= max_b and min_b <= hi_a * 1.0


def _choose_recommended_survivor(a: _ComparableJob, b: _ComparableJob) -> int | None:
    if a.job_id is None:
        return b.job_id
    if b.job_id is None:
        return a.job_id

    def _rank(item: _ComparableJob) -> tuple[int, int, int, int, int, int]:
        return (
            1 if item.applications_count > 0 else 0,
            len(item.user_edited_fields),
            1 if item.has_ats_link else 0,
            item.source_links_count + len(item.source_providers),
            (1 if item.salary_disclosed else 0) + (1 if len(item.jd_raw_text) >= 150 else 0),
            -item.job_id if item.job_id is not None else 0,
        )

    return a.job_id if _rank(a) >= _rank(b) else b.job_id


def score_job_snapshots(a: _ComparableJob, b: _ComparableJob) -> PairMatchEvaluation:
    """Deterministically score two jobs with strong/medium/supporting signals and hard blockers."""
    matched_signals: list[str] = []
    blockers: list[str] = []
    differences: dict[str, Any] = {}
    bd = DedupSignalBreakdown()

    comp_sim, comp_exact = _company_similarity(a.company_name, b.company_name)
    url_overlap = a.urls & b.urls
    req_overlap = a.requisition_ids & b.requisition_ids

    if comp_exact:
        bd.company_score = 20.0
        matched_signals.append(f"Same company ({a.company_name})")
    elif comp_sim >= 0.82:
        bd.company_score = 14.0
        matched_signals.append(f"Matching company base ({a.company_name} / {b.company_name})")
    elif not url_overlap:
        blockers.append("different_company")
        differences["company_name"] = {"job_a": a.company_name, "job_b": b.company_name}
        bd.mismatch_penalty = 50.0
        bd.final_score = min(20.0, bd.company_score)
        return PairMatchEvaluation(
            recommended_survivor_job_id=_choose_recommended_survivor(a, b),
            confidence_tier="distinct_job",
            confidence_score=bd.final_score,
            matched_signals=[],
            mismatch_blockers=blockers,
            differences=differences,
            breakdown=bd,
        )

    # Strong URL signal
    if url_overlap:
        bd.url_score = 55.0
        matched_signals.append("Same normalized job/apply URL")

    # Requisition ID signal & hard mismatch check
    if req_overlap:
        bd.requisition_score = 45.0
        matched_signals.append(f"Matching requisition ID ({', '.join(sorted(req_overlap))})")
    elif a.requisition_ids and b.requisition_ids and not url_overlap:
        blockers.append("different_requisition_id")
        differences["requisition_id"] = {
            "job_a": sorted(a.requisition_ids),
            "job_b": sorted(b.requisition_ids),
        }

    # Hard check: Seniority (both explicit and differing, OR intern vs non-intern without exact URL/req match)
    sen_a = extract_seniority_band(a.title)
    sen_b = extract_seniority_band(b.title)
    if sen_a and sen_b and sen_a != sen_b and not url_overlap and not req_overlap:
        blockers.append("different_seniority")
        differences["seniority"] = {"job_a": sen_a, "job_b": sen_b}
    elif ((sen_a == "intern") != (sen_b == "intern")) and not url_overlap and not req_overlap:
        blockers.append("different_seniority")
        differences["seniority"] = {"job_a": sen_a or "regular", "job_b": sen_b or "regular"}

    # Hard check: Employment type
    if (
        a.employment_type != "unknown"
        and b.employment_type != "unknown"
        and a.employment_type != b.employment_type
        and not ({a.employment_type, b.employment_type} == {"internship", "intern_to_fte"})
        and not url_overlap
        and not req_overlap
    ):
        blockers.append("different_employment_type")
        differences["employment_type"] = {"job_a": a.employment_type, "job_b": b.employment_type}

    # Hard check: Specialization family
    spec_a = extract_specializations(a.title)
    spec_b = extract_specializations(b.title)
    if spec_a and spec_b and not (spec_a & spec_b) and not url_overlap and not req_overlap:
        blockers.append("different_role_specialization")
        differences["specialization"] = {
            "job_a": sorted(spec_a),
            "job_b": sorted(spec_b),
        }

    # Title similarity
    t_a = _clean_title_for_matching(a.title)
    t_b = _clean_title_for_matching(b.title)
    title_seq = SequenceMatcher(None, t_a, t_b).ratio() if (t_a and t_b) else 0.0
    tok_a, tok_b = set(t_a.split()), set(t_b.split())
    title_jacc = len(tok_a & tok_b) / max(1, len(tok_a | tok_b)) if (tok_a or tok_b) else 0.0
    title_sim = max(title_seq, title_jacc)

    if t_a and t_a == t_b:
        bd.title_score = 28.0
        matched_signals.append("Exact normalized role title")
    elif title_sim >= 0.82:
        bd.title_score = 22.0
        matched_signals.append(f"High role title similarity ({int(title_sim * 100)}%)")
    elif title_sim >= 0.62:
        bd.title_score = 14.0
        matched_signals.append(f"Related role title ({int(title_sim * 100)}%)")
    elif title_sim >= 0.45:
        bd.title_score = 6.0

    if a.title != b.title:
        differences["title"] = {"job_a": a.title, "job_b": b.title}

    # JD similarity / exact hash
    jd_a = _clean_jd_text(a.jd_raw_text)
    jd_b = _clean_jd_text(b.jd_raw_text)
    if len(jd_a) >= 100 and len(jd_b) >= 100:
        hash_a = hashlib.sha256(jd_a.encode("utf-8")).hexdigest()
        hash_b = hashlib.sha256(jd_b.encode("utf-8")).hexdigest()
        if hash_a == hash_b:
            bd.description_score = 40.0
            matched_signals.append("Identical job description text fingerprint")
        else:
            sh_a, sh_b = _word_shingles(jd_a), _word_shingles(jd_b)
            jd_jacc = len(sh_a & sh_b) / max(1, len(sh_a | sh_b)) if (sh_a and sh_b) else 0.0
            if jd_jacc >= 0.80:
                bd.description_score = 32.0
                matched_signals.append(f"Very high description overlap ({int(jd_jacc * 100)}%)")
            elif jd_jacc >= 0.58:
                bd.description_score = 22.0
                matched_signals.append(f"Strong description overlap ({int(jd_jacc * 100)}%)")
            elif jd_jacc >= 0.38:
                bd.description_score = 12.0
                matched_signals.append(f"Moderate description overlap ({int(jd_jacc * 100)}%)")
            elif jd_jacc >= 0.22:
                bd.description_score = 5.0

    # Location & work mode
    loc_score, loc_mismatch, loc_reason = _location_assessment(
        a.location, a.work_mode, b.location, b.work_mode
    )
    if loc_mismatch and not url_overlap and not req_overlap:
        blockers.append("materially_different_location")
        differences["location"] = {"job_a": a.location, "job_b": b.location}
    else:
        bd.location_work_mode_score = loc_score
        if loc_reason and loc_score > 0:
            matched_signals.append(loc_reason)
    if (a.location or "") != (b.location or "") and "location" not in differences:
        differences["location"] = {"job_a": a.location, "job_b": b.location}

    # Skills overlap
    sk_a = {s.lower().strip() for s in a.extracted_skills if s.strip()}
    sk_b = {s.lower().strip() for s in b.extracted_skills if s.strip()}
    if sk_a and sk_b:
        shared_sk = sk_a & sk_b
        sk_jacc = len(shared_sk) / max(1, len(sk_a | sk_b))
        if sk_jacc >= 0.60 and len(shared_sk) >= 2:
            bd.skills_score = 7.0
            matched_signals.append(f"High extracted skill overlap ({len(shared_sk)} shared skills)")
        elif sk_jacc >= 0.35 and len(shared_sk) >= 2:
            bd.skills_score = 4.0
            matched_signals.append(f"Shared skills ({len(shared_sk)})")

    # Salary range overlap
    if _salary_overlaps(a, b):
        bd.salary_score = 5.0
        matched_signals.append("Consistent disclosed salary range")
    elif a.salary_disclosed != b.salary_disclosed or a.salary_min != b.salary_min or a.salary_max != b.salary_max:
        differences["salary"] = {
            "job_a": f"{a.salary_currency or ''} {a.salary_min or ''}-{a.salary_max or ''}".strip() if a.salary_disclosed else "Not disclosed",
            "job_b": f"{b.salary_currency or ''} {b.salary_min or ''}-{b.salary_max or ''}".strip() if b.salary_disclosed else "Not disclosed",
        }

    # Posting date window
    d_a, d_b = _parse_date(a.posted_at), _parse_date(b.posted_at)
    if d_a is not None and d_b is not None:
        gap_days = abs((d_a - d_b).days)
        if gap_days >= 90 and not url_overlap and not req_overlap:
            blockers.append("separate_hiring_window")
            differences["posted_at"] = {"job_a": a.posted_at, "job_b": b.posted_at}
        elif gap_days <= 30:
            bd.window_score = 5.0
            matched_signals.append(f"Posted within {gap_days}d window")

    raw_total = (
        bd.company_score
        + bd.url_score
        + bd.requisition_score
        + bd.title_score
        + bd.description_score
        + bd.location_work_mode_score
        + bd.skills_score
        + bd.salary_score
        + bd.window_score
    )
    bd.raw_total = round(min(100.0, raw_total), 1)

    if blockers:
        bd.mismatch_penalty = round(max(0.0, bd.raw_total - 48.0), 1)
        bd.final_score = round(min(bd.raw_total, 48.0), 1)
        tier: DedupConfidenceTier = (
            "similar_opportunity" if bd.raw_total >= 35.0 else "distinct_job"
        )
    else:
        bd.final_score = bd.raw_total
        if bd.final_score >= 92.0:
            tier = "exact_match"
        elif bd.final_score >= 75.0:
            tier = "high_confidence_duplicate"
        elif bd.final_score >= 55.0:
            tier = "possible_duplicate"
        elif bd.final_score >= 35.0:
            tier = "similar_opportunity"
        else:
            tier = "distinct_job"

    return PairMatchEvaluation(
        recommended_survivor_job_id=_choose_recommended_survivor(a, b),
        confidence_tier=tier,
        confidence_score=bd.final_score,
        matched_signals=matched_signals,
        mismatch_blockers=blockers,
        differences=differences,
        breakdown=bd,
    )


def _load_comparable_jobs(
    conn: sqlite3.Connection, *, job_ids: list[int] | None = None
) -> dict[int, _ComparableJob]:
    if job_ids is not None and not job_ids:
        return {}
    if job_ids is None:
        job_rows = conn.execute("SELECT * FROM jobs ORDER BY id ASC;").fetchall()
    else:
        placeholders = ",".join("?" for _ in job_ids)
        job_rows = conn.execute(
            f"SELECT * FROM jobs WHERE id IN ({placeholders}) ORDER BY id ASC;",
            tuple(job_ids),
        ).fetchall()
    if not job_rows:
        return {}

    loaded_ids = [int(r["id"]) for r in job_rows]
    ph = ",".join("?" for _ in loaded_ids)

    links_by_job: dict[int, list[sqlite3.Row]] = {jid: [] for jid in loaded_ids}
    for lr in conn.execute(
        f"SELECT * FROM job_source_links WHERE job_id IN ({ph}) ORDER BY id ASC;", tuple(loaded_ids)
    ).fetchall():
        links_by_job[int(lr["job_id"])].append(lr)

    ats_by_job: dict[int, list[sqlite3.Row]] = {jid: [] for jid in loaded_ids}
    for ar in conn.execute(
        f"""
        SELECT l.job_id, l.provider, l.external_posting_id, l.internal_job_id, l.apply_url, l.user_edited_fields_json
        FROM ats_posting_links l
        WHERE l.job_id IN ({ph});
        """,
        tuple(loaded_ids),
    ).fetchall():
        ats_by_job[int(ar["job_id"])].append(ar)

    sources_by_job: dict[int, list[sqlite3.Row]] = {jid: [] for jid in loaded_ids}
    for sr in conn.execute(
        f"SELECT job_id, source_name, source_url FROM job_sources WHERE job_id IN ({ph});",
        tuple(loaded_ids),
    ).fetchall():
        sources_by_job[int(sr["job_id"])].append(sr)

    app_counts: dict[int, int] = {}
    for apr in conn.execute(
        f"SELECT job_id, COUNT(*) AS cnt FROM applications WHERE job_id IN ({ph}) GROUP BY job_id;",
        tuple(loaded_ids),
    ).fetchall():
        app_counts[int(apr["job_id"])] = int(apr["cnt"])

    out: dict[int, _ComparableJob] = {}
    for row in job_rows:
        jid = int(row["id"])
        urls: set[str] = set()
        canon_n = normalize_matching_url(row["canonical_url"])
        if canon_n:
            urls.add(canon_n)

        req_ids = extract_requisition_ids_from_text(f"{row['title']}\n{row['jd_raw_text']}")
        providers: list[str] = []
        edited: set[str] = set()
        primary_apply_url: str | None = None

        for lr in links_by_job[jid]:
            p = str(lr["source_provider"])
            if p and p not in providers:
                providers.append(p)
            if lr["requisition_id"]:
                req_ids.add(str(lr["requisition_id"]).strip().upper())
            for u_col in (lr["apply_url"], lr["source_job_url"]):
                nu = normalize_matching_url(u_col)
                if nu:
                    urls.add(nu)
            if primary_apply_url is None and lr["apply_url"]:
                primary_apply_url = str(lr["apply_url"])
            edited.update(decode_json_list(lr["user_edited_fields_json"]))

        for ar in ats_by_job[jid]:
            p = str(ar["provider"])
            if p and p not in providers:
                providers.append(p)
            if ar["internal_job_id"]:
                req_ids.add(str(ar["internal_job_id"]).strip().upper())
            nu = normalize_matching_url(ar["apply_url"])
            if nu:
                urls.add(nu)
            if primary_apply_url is None and ar["apply_url"]:
                primary_apply_url = str(ar["apply_url"])
            edited.update(decode_json_list(ar["user_edited_fields_json"]))

        for sr in sources_by_job[jid]:
            sn = str(sr["source_name"])
            if sn and sn not in providers:
                providers.append(sn)
            nu = normalize_matching_url(sr["source_url"])
            if nu:
                urls.add(nu)

        if primary_apply_url is None:
            primary_apply_url = row["canonical_url"]

        out[jid] = _ComparableJob(
            job_id=jid,
            title=row["title"],
            company_name=row["company_name"],
            canonical_url=row["canonical_url"],
            urls=urls,
            requisition_ids=req_ids,
            location=row["location"],
            work_mode=row["work_mode"],
            employment_type=row["employment_type"],
            salary_disclosed=bool(row["salary_disclosed"]),
            salary_min=row["salary_min"],
            salary_max=row["salary_max"],
            salary_currency=row["salary_currency"],
            salary_period=row["salary_period"],
            posted_at=row["posted_at"],
            deadline_at=row["deadline_at"],
            is_active=bool(row["is_active"]),
            extracted_skills=decode_json_list(row["extracted_skills_json"]),
            jd_raw_text=row["jd_raw_text"] or "",
            source_providers=providers,
            source_links_count=len(links_by_job[jid]) + len(ats_by_job[jid]),
            applications_count=app_counts.get(jid, 0),
            has_ats_link=len(ats_by_job[jid]) > 0,
            user_edited_fields=sorted(edited),
            primary_apply_url=primary_apply_url,
            created_at=row["created_at"],
        )
    return out


def comparable_from_candidate(candidate: NormalizedJobCandidate) -> _ComparableJob:
    """Project an incoming NormalizedJobCandidate into comparable snapshot form."""
    urls: set[str] = set()
    for raw_u in (candidate.canonical_url, candidate.apply_url, candidate.source_job_url):
        nu = normalize_matching_url(raw_u)
        if nu:
            urls.add(nu)
    reqs = extract_requisition_ids_from_text(f"{candidate.title}\n{candidate.jd_raw_text}")
    if candidate.requisition_id:
        reqs.add(candidate.requisition_id.strip().upper())
    return _ComparableJob(
        job_id=None,
        title=candidate.title,
        company_name=candidate.company_name,
        canonical_url=candidate.canonical_url,
        urls=urls,
        requisition_ids=reqs,
        location=candidate.location,
        work_mode=candidate.work_mode,
        employment_type=candidate.employment_type,
        salary_disclosed=candidate.salary_disclosed,
        salary_min=candidate.salary_min,
        salary_max=candidate.salary_max,
        salary_currency=candidate.salary_currency,
        salary_period=candidate.salary_period,
        posted_at=candidate.source_publication_date,
        deadline_at=candidate.source_expiry_date,
        is_active=candidate.is_active_on_source,
        extracted_skills=list(candidate.extracted_skills),
        jd_raw_text=candidate.jd_raw_text,
        source_providers=[candidate.source_provider],
        primary_apply_url=candidate.apply_url or candidate.source_job_url or candidate.canonical_url,
    )


def find_multi_signal_matches_for_snapshot(
    conn: sqlite3.Connection,
    incoming: _ComparableJob,
    *,
    exclude_job_id: int | None = None,
    min_score: float = 55.0,
) -> list[tuple[int, PairMatchEvaluation]]:
    """Compare an incoming job snapshot against saved DB jobs using multi-signal scoring."""
    saved_map = _load_comparable_jobs(conn)
    scored: list[tuple[int, PairMatchEvaluation]] = []
    for jid, existing in saved_map.items():
        if exclude_job_id is not None and jid == exclude_job_id:
            continue
        ev = score_job_snapshots(incoming, existing)
        if ev.confidence_score >= min_score and not ev.mismatch_blockers:
            scored.append((jid, ev))
    scored.sort(key=lambda item: (-item[1].confidence_score, item[0]))
    return scored


def evaluate_draft_duplicates(
    conn: sqlite3.Connection,
    *,
    canonical_url: str | None = None,
    company_name: str | None = None,
    title: str | None = None,
    location: str | None = None,
    work_mode: str = "unknown",
    employment_type: str = "unknown",
    jd_raw_text: str = "",
    extracted_skills: list[str] | None = None,
    requisition_id: str | None = None,
    exclude_job_id: int | None = None,
) -> list[DuplicateJobMatch]:
    """Return enriched DuplicateJobMatch rows compatible with existing import/preview flows."""
    urls: set[str] = set()
    nu = normalize_matching_url(canonical_url)
    if nu:
        urls.add(nu)
    reqs = extract_requisition_ids_from_text(f"{title or ''}\n{jd_raw_text}")
    if requisition_id:
        reqs.add(requisition_id.strip().upper())

    snap = _ComparableJob(
        job_id=None,
        title=title or "",
        company_name=company_name or "",
        canonical_url=canonical_url,
        urls=urls,
        requisition_ids=reqs,
        location=location,
        work_mode=work_mode,
        employment_type=employment_type,
        salary_disclosed=False,
        salary_min=None,
        salary_max=None,
        salary_currency=None,
        salary_period=None,
        posted_at=None,
        deadline_at=None,
        is_active=True,
        extracted_skills=extracted_skills or [],
        jd_raw_text=jd_raw_text,
        source_providers=[],
    )

    saved_map = _load_comparable_jobs(conn)
    results: list[tuple[float, DuplicateJobMatch]] = []
    for jid, existing in saved_map.items():
        if exclude_job_id is not None and jid == exclude_job_id:
            continue
        # Preserve legacy exact URL OR exact normalized company+title detection as fallback when JD text is absent
        exact_url_hit = bool(snap.urls and (snap.urls & existing.urls))
        strict_a, _ = _normalize_company_base(snap.company_name)
        strict_b, _ = _normalize_company_base(existing.company_name)
        same_title_company = (
            bool(strict_a and strict_a == strict_b)
            and bool(snap.title)
            and _clean_title_for_matching(snap.title) == _clean_title_for_matching(existing.title)
        )
        ev = score_job_snapshots(snap, existing)
        qualifies = (ev.confidence_score >= 55.0 and not ev.mismatch_blockers) or (
            exact_url_hit and not ev.mismatch_blockers
        ) or (same_title_company and not ev.mismatch_blockers)
        if not qualifies:
            continue

        reason = "; ".join(ev.matched_signals[:3]) if ev.matched_signals else "Multi-signal match"
        score_val = max(ev.confidence_score, 95.0 if exact_url_hit else 65.0)
        tier_val = ev.confidence_tier if ev.confidence_score >= 55.0 else (
            "exact_match" if exact_url_hit else "possible_duplicate"
        )
        results.append(
            (
                score_val,
                DuplicateJobMatch(
                    id=jid,
                    title=existing.title,
                    company_name=existing.company_name,
                    canonical_url=existing.canonical_url,
                    match_reason=reason,
                    confidence_tier=tier_val,
                    confidence_score=round(score_val, 1),
                    matched_signals=ev.matched_signals,
                ),
            )
        )
    results.sort(key=lambda item: (-item[0], item[1].id))
    return [m for _, m in results]


def _to_side_summary(item: _ComparableJob) -> DedupJobSideSummary:
    excerpt = re.sub(r"\s+", " ", (item.jd_raw_text or "").strip())[:240]
    return DedupJobSideSummary(
        id=item.job_id or 0,
        title=item.title,
        company_name=item.company_name,
        canonical_url=item.canonical_url,
        primary_apply_url=item.primary_apply_url,
        location=item.location,
        work_mode=item.work_mode,
        employment_type=item.employment_type,
        salary_disclosed=item.salary_disclosed,
        salary_min=item.salary_min,
        salary_max=item.salary_max,
        salary_currency=item.salary_currency,
        salary_period=item.salary_period,
        posted_at=item.posted_at,
        deadline_at=item.deadline_at,
        is_active=item.is_active,
        extracted_skills=item.extracted_skills,
        requisition_ids=sorted(item.requisition_ids),
        source_providers=item.source_providers,
        source_links_count=item.source_links_count,
        applications_count=item.applications_count,
        user_edited_fields=item.user_edited_fields,
        jd_excerpt=excerpt,
        created_at=item.created_at,
    )


def _row_to_candidate_response(
    row: sqlite3.Row, comp_map: dict[int, _ComparableJob]
) -> DedupCandidateResponse:
    job_a = comp_map[int(row["job_a_id"])]
    job_b = comp_map[int(row["job_b_id"])]
    breakdown_dict = json.loads(row["signal_breakdown_json"] or "{}")
    return DedupCandidateResponse(
        id=row["id"],
        job_a_id=row["job_a_id"],
        job_b_id=row["job_b_id"],
        recommended_survivor_job_id=row["recommended_survivor_job_id"],
        confidence_tier=row["confidence_tier"],
        confidence_score=row["confidence_score"],
        matched_signals=decode_json_list(row["matched_signals_json"]),
        mismatch_blockers=decode_json_list(row["mismatch_blockers_json"]),
        differences=json.loads(row["differences_json"] or "{}"),
        signal_breakdown=DedupSignalBreakdown(**breakdown_dict),
        status=row["status"],
        decision_note=row["decision_note"],
        detected_at=row["detected_at"],
        updated_at=row["updated_at"],
        resolved_at=row["resolved_at"],
        job_a=_to_side_summary(job_a),
        job_b=_to_side_summary(job_b),
    )


def _upsert_candidate_pair_in_conn(
    conn: sqlite3.Connection,
    a: _ComparableJob,
    b: _ComparableJob,
    ev: PairMatchEvaluation,
    *,
    now: str,
) -> str:
    """Insert or refresh one ordered pair in dedup_candidates unless user already resolved it."""
    assert a.job_id is not None and b.job_id is not None
    low_id, high_id = (a.job_id, b.job_id) if a.job_id < b.job_id else (b.job_id, a.job_id)
    survivor = ev.recommended_survivor_job_id or low_id

    existing = conn.execute(
        "SELECT id, status, confidence_score, confidence_tier FROM dedup_candidates WHERE job_a_id = ? AND job_b_id = ?;",
        (low_id, high_id),
    ).fetchone()
    if existing is not None:
        if existing["status"] in {"kept_separate", "similar_distinct", "dismissed", "merged"}:
            return "unchanged"
        if (
            abs(float(existing["confidence_score"]) - ev.confidence_score) < 0.1
            and existing["confidence_tier"] == ev.confidence_tier
        ):
            return "unchanged"
        conn.execute(
            """
            UPDATE dedup_candidates
            SET recommended_survivor_job_id = ?,
                confidence_tier = ?,
                confidence_score = ?,
                matched_signals_json = ?,
                mismatch_blockers_json = ?,
                differences_json = ?,
                signal_breakdown_json = ?,
                updated_at = ?
            WHERE id = ?;
            """,
            (
                survivor,
                ev.confidence_tier,
                ev.confidence_score,
                json.dumps(ev.matched_signals, ensure_ascii=False),
                json.dumps(ev.mismatch_blockers, ensure_ascii=False),
                json.dumps(ev.differences, ensure_ascii=False),
                ev.breakdown.model_dump_json(),
                now,
                existing["id"],
            ),
        )
        return "updated"

    conn.execute(
        """
        INSERT INTO dedup_candidates (
            job_a_id, job_b_id, recommended_survivor_job_id,
            confidence_tier, confidence_score,
            matched_signals_json, mismatch_blockers_json,
            differences_json, signal_breakdown_json,
            status, detected_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending_review', ?, ?);
        """,
        (
            low_id,
            high_id,
            survivor,
            ev.confidence_tier,
            ev.confidence_score,
            json.dumps(ev.matched_signals, ensure_ascii=False),
            json.dumps(ev.mismatch_blockers, ensure_ascii=False),
            json.dumps(ev.differences, ensure_ascii=False),
            ev.breakdown.model_dump_json(),
            now,
            now,
        ),
    )
    return "new"


def queue_candidates_for_job_in_conn(
    conn: sqlite3.Connection, job_id: int, *, min_score: float = 55.0
) -> int:
    """Incrementally evaluate one newly created/updated job against existing company peers."""
    all_jobs = _load_comparable_jobs(conn)
    target = all_jobs.get(job_id)
    if target is None:
        return 0
    now = utc_now_iso()
    created_or_updated = 0
    for peer_id, peer in all_jobs.items():
        if peer_id == job_id:
            continue
        ev = score_job_snapshots(target, peer)
        if ev.confidence_score >= min_score and not ev.mismatch_blockers:
            res = _upsert_candidate_pair_in_conn(conn, target, peer, ev, now=now)
            if res in {"new", "updated"}:
                created_or_updated += 1
    return created_or_updated


def scan_duplicate_candidates(
    db: DatabaseManager, *, min_score: float = 55.0, include_similar: bool = False
) -> DedupScanResponse:
    """Run deterministic multi-signal comparison across saved jobs and refresh review queue."""
    effective_min = 35.0 if include_similar else min_score
    now = utc_now_iso()
    new_cnt = 0
    upd_cnt = 0
    unch_cnt = 0
    pairs_evaluated = 0

    with db.transaction() as conn:
        comp_map = _load_comparable_jobs(conn)
        ordered_ids = sorted(comp_map.keys())
        for idx, id_a in enumerate(ordered_ids):
            a = comp_map[id_a]
            for id_b in ordered_ids[idx + 1 :]:
                b = comp_map[id_b]
                # Fast pre-filter: either shared normalized company base or shared URL
                comp_sim, _ = _company_similarity(a.company_name, b.company_name)
                if comp_sim < 0.72 and not (a.urls & b.urls):
                    continue
                pairs_evaluated += 1
                ev = score_job_snapshots(a, b)
                qualifies = ev.confidence_score >= effective_min and (
                    include_similar or not ev.mismatch_blockers
                )
                if not qualifies:
                    # Clean up stale pending_review candidate if edits lowered score below threshold
                    conn.execute(
                        """
                        DELETE FROM dedup_candidates
                        WHERE job_a_id = ? AND job_b_id = ? AND status = 'pending_review';
                        """,
                        (id_a, id_b),
                    )
                    continue
                res = _upsert_candidate_pair_in_conn(conn, a, b, ev, now=now)
                if res == "new":
                    new_cnt += 1
                elif res == "updated":
                    upd_cnt += 1
                else:
                    unch_cnt += 1

        pending_rows = conn.execute(
            """
            SELECT * FROM dedup_candidates
            WHERE status = 'pending_review'
            ORDER BY confidence_score DESC, id ASC;
            """
        ).fetchall()
        candidates = [_row_to_candidate_response(r, comp_map) for r in pending_rows]

    return DedupScanResponse(
        scanned_jobs=len(ordered_ids),
        pairs_evaluated=pairs_evaluated,
        new_candidates=new_cnt,
        updated_candidates=upd_cnt,
        unchanged_candidates=unch_cnt,
        pending_count=len(candidates),
        candidates=candidates,
    )


def list_dedup_candidates(
    db: DatabaseManager, *, status: str | None = "pending_review"
) -> list[DedupCandidateResponse]:
    """List deduplication candidate pairs filtered optionally by queue status."""
    with db.connection() as conn:
        if status and status != "all":
            rows = conn.execute(
                """
                SELECT * FROM dedup_candidates
                WHERE status = ?
                ORDER BY confidence_score DESC, id ASC;
                """,
                (status,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM dedup_candidates ORDER BY confidence_score DESC, id ASC;"
            ).fetchall()
        if not rows:
            return []
        needed_ids = sorted({int(r["job_a_id"]) for r in rows} | {int(r["job_b_id"]) for r in rows})
        comp_map = _load_comparable_jobs(conn, job_ids=needed_ids)
        return [_row_to_candidate_response(r, comp_map) for r in rows]


def get_dedup_candidate_detail(db: DatabaseManager, candidate_id: int) -> DedupCandidateResponse:
    """Return side-by-side detail for one candidate pair."""
    with db.connection() as conn:
        row = conn.execute(
            "SELECT * FROM dedup_candidates WHERE id = ?;", (candidate_id,)
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Dedup candidate {candidate_id} was not found.")
        comp_map = _load_comparable_jobs(
            conn, job_ids=[int(row["job_a_id"]), int(row["job_b_id"])]
        )
        return _row_to_candidate_response(row, comp_map)


def _merge_jobs_in_conn(
    conn: sqlite3.Connection,
    *,
    canonical_job_id: int,
    duplicate_job_id: int,
    candidate_id: int | None,
    confidence_tier: str,
    confidence_score: float,
    matched_signals: list[str],
    mismatch_blockers: list[str],
    note: str | None,
) -> DedupMergeResponse:
    if canonical_job_id == duplicate_job_id:
        raise BadRequestError("canonical_job_id and duplicate_job_id must be distinct jobs.")

    row_c = conn.execute("SELECT * FROM jobs WHERE id = ?;", (canonical_job_id,)).fetchone()
    row_d = conn.execute("SELECT * FROM jobs WHERE id = ?;", (duplicate_job_id,)).fetchone()
    if row_c is None:
        raise NotFoundError(f"Canonical job {canonical_job_id} was not found.")
    if row_d is None:
        raise NotFoundError(f"Duplicate job {duplicate_job_id} was not found.")

    apps_c = conn.execute(
        "SELECT id FROM applications WHERE job_id = ?;", (canonical_job_id,)
    ).fetchall()
    apps_d = conn.execute(
        "SELECT id FROM applications WHERE job_id = ?;", (duplicate_job_id,)
    ).fetchall()
    if apps_c and apps_d:
        raise ConflictError(
            "Cannot merge two jobs that both have existing applications; resolve applications independently to preserve immutable history.",
            details={
                "canonical_job_id": canonical_job_id,
                "duplicate_job_id": duplicate_job_id,
                "canonical_applications_count": len(apps_c),
                "duplicate_applications_count": len(apps_d),
            },
        )

    swapped = False
    if apps_d and not apps_c:
        survivor_id, merged_id = duplicate_job_id, canonical_job_id
        survivor_row, merged_row = row_d, row_c
        swapped = True
    else:
        survivor_id, merged_id = canonical_job_id, duplicate_job_id
        survivor_row, merged_row = row_c, row_d

    now = utc_now_iso()
    merged_sources = conn.execute(
        "SELECT source_name, source_url FROM job_sources WHERE job_id = ?;", (merged_id,)
    ).fetchall()
    merged_links = conn.execute(
        "SELECT source_provider, external_job_id, apply_url FROM job_source_links WHERE job_id = ?;",
        (merged_id,),
    ).fetchall()
    merged_snapshot = {
        "id": merged_id,
        "title": merged_row["title"],
        "company_name": merged_row["company_name"],
        "canonical_url": merged_row["canonical_url"],
        "location": merged_row["location"],
        "work_mode": merged_row["work_mode"],
        "employment_type": merged_row["employment_type"],
        "sources": [dict(r) for r in merged_sources],
        "source_links": [dict(r) for r in merged_links],
        "created_at": merged_row["created_at"],
    }

    # Check survivor user-edited locks across ats_posting_links and job_source_links
    edited_fields: set[str] = set()
    for er in conn.execute(
        "SELECT user_edited_fields_json FROM job_source_links WHERE job_id = ?;", (survivor_id,)
    ).fetchall():
        edited_fields.update(decode_json_list(er["user_edited_fields_json"]))
    for er in conn.execute(
        "SELECT user_edited_fields_json FROM ats_posting_links WHERE job_id = ?;", (survivor_id,)
    ).fetchall():
        edited_fields.update(decode_json_list(er["user_edited_fields_json"]))

    # Enrich empty/missing fields on survivor without overwriting user-edited or fuller data
    new_url = survivor_row["canonical_url"] or merged_row["canonical_url"]
    new_loc = survivor_row["location"] or merged_row["location"]
    new_wm = (
        merged_row["work_mode"]
        if survivor_row["work_mode"] == "unknown" and "work_mode" not in edited_fields
        else survivor_row["work_mode"]
    )
    new_emp = (
        merged_row["employment_type"]
        if survivor_row["employment_type"] == "unknown" and "employment_type" not in edited_fields
        else survivor_row["employment_type"]
    )
    if not bool(survivor_row["salary_disclosed"]) and bool(merged_row["salary_disclosed"]) and "salary_disclosed" not in edited_fields:
        sal_disc = int(merged_row["salary_disclosed"])
        sal_min = merged_row["salary_min"]
        sal_max = merged_row["salary_max"]
        sal_curr = merged_row["salary_currency"]
        sal_per = merged_row["salary_period"]
    else:
        sal_disc = int(survivor_row["salary_disclosed"])
        sal_min = survivor_row["salary_min"]
        sal_max = survivor_row["salary_max"]
        sal_curr = survivor_row["salary_currency"]
        sal_per = survivor_row["salary_period"]

    merged_skills = decode_json_list(survivor_row["extracted_skills_json"])
    existing_sk_lower = {s.lower() for s in merged_skills}
    for s in decode_json_list(merged_row["extracted_skills_json"]):
        if s.lower() not in existing_sk_lower:
            merged_skills.append(s)
            existing_sk_lower.add(s.lower())

    new_posted = survivor_row["posted_at"] or merged_row["posted_at"]
    new_deadline = survivor_row["deadline_at"] or merged_row["deadline_at"]
    new_jd = (
        merged_row["jd_raw_text"]
        if len(survivor_row["jd_raw_text"] or "") < 100 and len(merged_row["jd_raw_text"] or "") > len(survivor_row["jd_raw_text"] or "")
        else survivor_row["jd_raw_text"]
    )

    conn.execute(
        """
        UPDATE jobs
        SET canonical_url = ?,
            location = ?,
            work_mode = ?,
            employment_type = ?,
            salary_disclosed = ?,
            salary_min = ?,
            salary_max = ?,
            salary_currency = ?,
            salary_period = ?,
            extracted_skills_json = ?,
            posted_at = ?,
            deadline_at = ?,
            jd_raw_text = ?,
            updated_at = ?
        WHERE id = ?;
        """,
        (
            new_url,
            new_loc,
            new_wm,
            new_emp,
            sal_disc,
            sal_min,
            sal_max,
            sal_curr,
            sal_per,
            json.dumps(merged_skills, ensure_ascii=False),
            new_posted,
            new_deadline,
            new_jd,
            now,
            survivor_id,
        ),
    )

    moved: dict[str, int] = {}

    cur = conn.execute(
        "UPDATE job_sources SET job_id = ? WHERE job_id = ?;", (survivor_id, merged_id)
    )
    moved["job_sources"] = cur.rowcount

    cur = conn.execute(
        "UPDATE job_source_links SET job_id = ? WHERE job_id = ?;", (survivor_id, merged_id)
    )
    moved["job_source_links"] = cur.rowcount

    cur = conn.execute(
        "UPDATE ats_posting_links SET job_id = ? WHERE job_id = ?;", (survivor_id, merged_id)
    )
    moved["ats_posting_links"] = cur.rowcount

    # Merge job_requirements carefully without duplicating existing normalized keys
    existing_req_keys = {
        (r["subcategory"], r["normalized_key"]): (int(r["id"]), int(r["user_confirmed"]))
        for r in conn.execute(
            "SELECT id, subcategory, normalized_key, user_confirmed FROM job_requirements WHERE job_id = ?;",
            (survivor_id,),
        ).fetchall()
    }
    req_moved = 0
    for mr in conn.execute(
        "SELECT id, subcategory, normalized_key, user_confirmed FROM job_requirements WHERE job_id = ?;",
        (merged_id,),
    ).fetchall():
        key = (mr["subcategory"], mr["normalized_key"])
        if key not in existing_req_keys:
            conn.execute("UPDATE job_requirements SET job_id = ? WHERE id = ?;", (survivor_id, mr["id"]))
            req_moved += 1
        elif bool(mr["user_confirmed"]) and not bool(existing_req_keys[key][1]):
            conn.execute(
                "UPDATE job_requirements SET user_confirmed = 1, updated_at = ? WHERE id = ?;",
                (now, existing_req_keys[key][0]),
            )
    moved["job_requirements"] = req_moved

    surv_elig = conn.execute(
        "SELECT COUNT(*) FROM eligibility_assessments WHERE job_id = ?;", (survivor_id,)
    ).fetchone()[0]
    if surv_elig == 0:
        cur = conn.execute(
            "UPDATE eligibility_assessments SET job_id = ? WHERE job_id = ?;",
            (survivor_id, merged_id),
        )
        moved["eligibility_assessments"] = cur.rowcount

    surv_fit = conn.execute(
        "SELECT COUNT(*) FROM job_fit_assessments WHERE job_id = ?;", (survivor_id,)
    ).fetchone()[0]
    if surv_fit == 0:
        cur = conn.execute(
            "UPDATE job_fit_assessments SET job_id = ? WHERE job_id = ?;",
            (survivor_id, merged_id),
        )
        moved["job_fit_assessments"] = cur.rowcount

    cur = conn.execute(
        "UPDATE csv_import_rows SET imported_job_id = ? WHERE imported_job_id = ?;",
        (survivor_id, merged_id),
    )
    moved["csv_import_rows"] = cur.rowcount

    # Mark candidate row status before deletion cleans FK references cleanly
    if candidate_id is not None:
        conn.execute(
            """
            UPDATE dedup_candidates
            SET status = 'merged', decision_note = ?, resolved_at = ?, updated_at = ?
            WHERE id = ?;
            """,
            (note, now, now, candidate_id),
        )

    # Record immutable decision log
    log_cur = conn.execute(
        """
        INSERT INTO dedup_decision_logs (
            candidate_id, survivor_job_id, merged_job_id, action,
            confidence_tier, confidence_score,
            matched_signals_json, mismatch_blockers_json,
            moved_records_json, merged_job_snapshot_json,
            note, created_at
        ) VALUES (?, ?, ?, 'merged', ?, ?, ?, ?, ?, ?, ?, ?);
        """,
        (
            candidate_id,
            survivor_id,
            merged_id,
            confidence_tier,
            confidence_score,
            json.dumps(matched_signals, ensure_ascii=False),
            json.dumps(mismatch_blockers, ensure_ascii=False),
            json.dumps(moved, ensure_ascii=False),
            json.dumps(merged_snapshot, ensure_ascii=False),
            note,
            now,
        ),
    )
    decision_log_id = int(log_cur.lastrowid)

    # Delete merged duplicate (cascades obsolete candidate/requirements rows safely, FTS triggers update jobs_fts)
    conn.execute("DELETE FROM jobs WHERE id = ?;", (merged_id,))

    msg = (
        f"Merged Job #{merged_id} into Job #{survivor_id} (automatically kept #{survivor_id} to preserve existing applications)."
        if swapped
        else f"Merged Job #{merged_id} into Job #{survivor_id} with all sources preserved."
    )
    return DedupMergeResponse(
        action="merged",
        candidate_id=candidate_id,
        survivor_job_id=survivor_id,
        merged_job_id=merged_id,
        swapped_survivor=swapped,
        moved_records=moved,
        decision_log_id=decision_log_id,
        message=msg,
    )


def resolve_dedup_candidate(
    db: DatabaseManager, candidate_id: int, payload: DedupResolveRequest
) -> DedupMergeResponse:
    """Resolve one queued duplicate candidate pair (merge, keep_separate, similar_distinct, dismiss)."""
    now = utc_now_iso()
    with db.transaction() as conn:
        row = conn.execute(
            "SELECT * FROM dedup_candidates WHERE id = ?;", (candidate_id,)
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Dedup candidate {candidate_id} was not found.")
        if row["status"] == "merged":
            raise ConflictError(f"Dedup candidate {candidate_id} has already been merged.")

        job_a_id = int(row["job_a_id"])
        job_b_id = int(row["job_b_id"])
        matched = decode_json_list(row["matched_signals_json"])
        blockers = decode_json_list(row["mismatch_blockers_json"])

        if payload.action == "merge":
            chosen = payload.canonical_job_id or int(row["recommended_survivor_job_id"])
            if chosen not in {job_a_id, job_b_id}:
                raise BadRequestError(
                    f"canonical_job_id must be either {job_a_id} or {job_b_id} for candidate {candidate_id}."
                )
            other = job_b_id if chosen == job_a_id else job_a_id
            return _merge_jobs_in_conn(
                conn,
                canonical_job_id=chosen,
                duplicate_job_id=other,
                candidate_id=candidate_id,
                confidence_tier=row["confidence_tier"],
                confidence_score=float(row["confidence_score"]),
                matched_signals=matched,
                mismatch_blockers=blockers,
                note=payload.note,
            )

        status_map = {
            "keep_separate": ("kept_separate", "kept_separate"),
            "similar_distinct": ("similar_distinct", "similar_distinct"),
            "dismiss": ("dismissed", "dismissed"),
        }
        new_status, log_action = status_map[payload.action]
        conn.execute(
            """
            UPDATE dedup_candidates
            SET status = ?, decision_note = ?, resolved_at = ?, updated_at = ?
            WHERE id = ?;
            """,
            (new_status, payload.note, now, now, candidate_id),
        )
        log_cur = conn.execute(
            """
            INSERT INTO dedup_decision_logs (
                candidate_id, survivor_job_id, merged_job_id, action,
                confidence_tier, confidence_score,
                matched_signals_json, mismatch_blockers_json,
                moved_records_json, merged_job_snapshot_json,
                note, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, '{}', '{}', ?, ?);
            """,
            (
                candidate_id,
                job_a_id,
                job_b_id,
                log_action,
                row["confidence_tier"],
                float(row["confidence_score"]),
                row["matched_signals_json"],
                row["mismatch_blockers_json"],
                payload.note,
                now,
            ),
        )
        return DedupMergeResponse(
            action=log_action,  # type: ignore[arg-type]
            candidate_id=candidate_id,
            survivor_job_id=job_a_id,
            merged_job_id=None,
            swapped_survivor=False,
            moved_records={},
            decision_log_id=int(log_cur.lastrowid),
            message=f"Marked Jobs #{job_a_id} and #{job_b_id} as {new_status.replace('_', ' ')}.",
        )


def merge_jobs_directly(
    db: DatabaseManager, *, canonical_job_id: int, duplicate_job_id: int, note: str | None = None
) -> DedupMergeResponse:
    """Directly merge two saved jobs transactionally with full audit logging."""
    with db.transaction() as conn:
        comp_map = _load_comparable_jobs(conn, job_ids=[canonical_job_id, duplicate_job_id])
        if canonical_job_id not in comp_map:
            raise NotFoundError(f"Canonical job {canonical_job_id} was not found.")
        if duplicate_job_id not in comp_map:
            raise NotFoundError(f"Duplicate job {duplicate_job_id} was not found.")
        ev = score_job_snapshots(comp_map[canonical_job_id], comp_map[duplicate_job_id])
        low_id, high_id = (
            (canonical_job_id, duplicate_job_id)
            if canonical_job_id < duplicate_job_id
            else (duplicate_job_id, canonical_job_id)
        )
        cand = conn.execute(
            "SELECT id FROM dedup_candidates WHERE job_a_id = ? AND job_b_id = ?;",
            (low_id, high_id),
        ).fetchone()
        return _merge_jobs_in_conn(
            conn,
            canonical_job_id=canonical_job_id,
            duplicate_job_id=duplicate_job_id,
            candidate_id=int(cand["id"]) if cand is not None else None,
            confidence_tier=ev.confidence_tier,
            confidence_score=ev.confidence_score,
            matched_signals=ev.matched_signals,
            mismatch_blockers=ev.mismatch_blockers,
            note=note,
        )


def list_dedup_decisions(db: DatabaseManager, *, limit: int = 100) -> list[DedupDecisionLogResponse]:
    """Return recent deduplication merge/keep-separate audit logs."""
    with db.connection() as conn:
        rows = conn.execute(
            "SELECT * FROM dedup_decision_logs ORDER BY created_at DESC, id DESC LIMIT ?;",
            (limit,),
        ).fetchall()
    return [
        DedupDecisionLogResponse(
            id=r["id"],
            candidate_id=r["candidate_id"],
            survivor_job_id=r["survivor_job_id"],
            merged_job_id=r["merged_job_id"],
            action=r["action"],
            confidence_tier=r["confidence_tier"],
            confidence_score=r["confidence_score"],
            matched_signals=decode_json_list(r["matched_signals_json"]),
            mismatch_blockers=decode_json_list(r["mismatch_blockers_json"]),
            moved_records=json.loads(r["moved_records_json"] or "{}"),
            merged_job_snapshot=json.loads(r["merged_job_snapshot_json"] or "{}"),
            note=r["note"],
            created_at=r["created_at"],
        )
        for r in rows
    ]
