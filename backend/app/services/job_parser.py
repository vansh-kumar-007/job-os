"""SSRF-safe job URL fetcher and deterministic JD parser (zero LLM dependency)."""

from __future__ import annotations

import ipaddress
import json
import re
import socket
from collections.abc import Callable
from html.parser import HTMLParser
from typing import Any
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse
from urllib.robotparser import RobotFileParser

import httpx

from app.schemas.jobs import ExtractedJobDraft, FetchStatusChoice

MAX_FETCH_BYTES = 2 * 1024 * 1024  # 2 MiB
MAX_ROBOTS_BYTES = 256 * 1024  # 256 KiB
MAX_REDIRECTS = 5
USER_AGENT = "JobOS-LocalAssistant/1.0 (+local-personal-use)"
ALLOWED_CONTENT_TYPES = (
    "text/html",
    "application/xhtml+xml",
    "text/plain",
    "application/json",
)
TRACKING_QUERY_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
    "trk",
}

DnsResolver = Callable[[str], list[str]]


def canonicalize_url(raw_url: str | None) -> str | None:
    """Normalize HTTP(S) URL by removing fragments and common tracking query parameters."""
    if not raw_url:
        return None
    cleaned = raw_url.strip()
    if not cleaned:
        return None
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return None
    filtered_query = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=True)
        if k.lower() not in TRACKING_QUERY_PARAMS
    ]
    normalized_path = parsed.path or "/"
    if normalized_path != "/" and normalized_path.endswith("/"):
        normalized_path = normalized_path.rstrip("/")
    return urlunparse(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            normalized_path,
            "",
            urlencode(filtered_query),
            "",
        )
    )


def _is_disallowed_ip(ip_str: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip_str.split("%")[0])
    except ValueError:
        return True
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        if _is_disallowed_ip(str(addr.ipv4_mapped)):
            return True
    return bool(
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
        or not addr.is_global
    )


def _default_dns_resolver(hostname: str) -> list[str]:
    infos = socket.getaddrinfo(hostname, None, type=socket.SOCK_STREAM)
    return list({info[4][0] for info in infos if info[4]})


def validate_public_url(
    url: str, *, dns_resolver: DnsResolver | None = None
) -> tuple[bool, str | None]:
    """Ensure target URL uses public HTTP(S) and never resolves to loopback/private/metadata IPs."""
    parsed = urlparse(url)
    if parsed.scheme.lower() not in {"http", "https"}:
        return False, "Only http:// and https:// URLs are permitted."
    if not parsed.netloc or not parsed.hostname:
        return False, "URL does not contain a valid hostname."
    if parsed.username or parsed.password:
        return False, "URLs containing embedded credentials are blocked."

    host = parsed.hostname.strip().lower().rstrip(".")
    if (
        host in {"localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback"}
        or host.endswith(".local")
        or host.endswith(".internal")
        or host.endswith(".localhost")
    ):
        return False, f"Blocked non-public or local hostname: {host}"

    # Literal IP check first
    try:
        ipaddress.ip_address(host)
        if _is_disallowed_ip(host):
            return False, f"Blocked private, loopback, link-local, or reserved IP address: {host}"
        return True, None
    except ValueError:
        pass

    if "." not in host:
        return False, f"Blocked single-label intranet hostname: {host}"

    resolver = dns_resolver or _default_dns_resolver
    try:
        ips = resolver(host)
    except OSError as exc:
        return False, f"DNS resolution failed for {host}: {exc}"

    if not ips:
        return False, f"DNS returned no IP addresses for {host}."
    for resolved_ip in ips:
        if _is_disallowed_ip(resolved_ip):
            return (
                False,
                f"Blocked target resolving to private/internal IP ({resolved_ip}).",
            )
    return True, None


def _read_bounded_response(
    client: httpx.Client, url: str, max_bytes: int
) -> tuple[httpx.Response, bytes, bool]:
    with client.stream("GET", url, follow_redirects=False) as resp:
        chunks: list[bytes] = []
        total = 0
        truncated = False
        for chunk in resp.iter_bytes():
            if not chunk:
                continue
            total += len(chunk)
            if total > max_bytes:
                truncated = True
                remaining = max_bytes - (total - len(chunk))
                if remaining > 0:
                    chunks.append(chunk[:remaining])
                break
            chunks.append(chunk)
        return resp, b"".join(chunks), truncated


def _safe_get_with_redirects(
    url: str,
    *,
    timeout: float = 10.0,
    max_bytes: int = MAX_FETCH_BYTES,
    dns_resolver: DnsResolver | None = None,
    transport: httpx.BaseTransport | None = None,
) -> tuple[str, httpx.Response | None, bytes, str | None]:
    """Fetch URL with per-hop SSRF validation on redirects and strict timeout/byte caps."""
    current_url = url
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.8",
    }
    client_kwargs: dict[str, Any] = {
        "timeout": httpx.Timeout(timeout, connect=5.0),
        "headers": headers,
        "trust_env": False,
    }
    if transport is not None:
        client_kwargs["transport"] = transport

    with httpx.Client(**client_kwargs) as client:
        for _ in range(MAX_REDIRECTS + 1):
            ok, reason = validate_public_url(current_url, dns_resolver=dns_resolver)
            if not ok:
                return current_url, None, b"", reason
            resp, body, truncated = _read_bounded_response(client, current_url, max_bytes)
            if resp.status_code in {301, 302, 303, 307, 308}:
                location = resp.headers.get("location")
                if not location:
                    return current_url, resp, b"", "Redirect response missing Location header."
                current_url = urljoin(current_url, location.strip())
                continue
            if truncated:
                return (
                    current_url,
                    resp,
                    body,
                    f"Page exceeded {max_bytes // (1024 * 1024)} MiB fetch limit.",
                )
            return current_url, resp, body, None
    return current_url, None, b"", f"Exceeded maximum redirect hops ({MAX_REDIRECTS})."


def _check_robots_txt(
    url: str,
    *,
    dns_resolver: DnsResolver | None = None,
    transport: httpx.BaseTransport | None = None,
) -> tuple[bool, str | None]:
    parsed = urlparse(url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    try:
        _, resp, body, err = _safe_get_with_redirects(
            robots_url,
            timeout=4.0,
            max_bytes=MAX_ROBOTS_BYTES,
            dns_resolver=dns_resolver,
            transport=transport,
        )
    except httpx.HTTPError:
        # Missing/unreachable robots.txt should not crash user-initiated single-URL import
        return True, None
    if err or resp is None or resp.status_code != 200:
        return True, None

    parser = RobotFileParser()
    parser.parse(body.decode("utf-8", errors="ignore").splitlines())
    if not parser.can_fetch(USER_AGENT, url) and not parser.can_fetch("*", url):
        return (
            False,
            "Target site's robots.txt disallows automated fetching. Please paste the raw job description instead.",
        )
    return True, None


class _JobHTMLParser(HTMLParser):
    """Extract clean readable text, title, meta tags, and schema.org JSON-LD blocks."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._in_title = False
        self._in_h1 = False
        self._in_json_ld = False
        self._json_ld_buf: list[str] = []
        self.json_ld_blocks: list[Any] = []
        self.title_text: str = ""
        self.h1_text: str = ""
        self.og_title: str = ""
        self.og_site_name: str = ""
        self.chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if t == "script":
            if attr_map.get("type", "").lower() == "application/ld+json":
                self._in_json_ld = True
                self._json_ld_buf = []
            else:
                self._skip_depth += 1
            return
        if t in {"style", "noscript", "svg", "iframe"}:
            self._skip_depth += 1
            return
        if t == "meta":
            prop = attr_map.get("property", "").lower() or attr_map.get("name", "").lower()
            content = attr_map.get("content", "").strip()
            if prop == "og:title" and content and not self.og_title:
                self.og_title = content
            elif prop == "og:site_name" and content and not self.og_site_name:
                self.og_site_name = content
        if self._skip_depth > 0:
            return
        if t == "title":
            self._in_title = True
        elif t == "h1" and not self.h1_text:
            self._in_h1 = True
        if t in {"p", "div", "li", "br", "h1", "h2", "h3", "h4", "section", "article", "tr"}:
            self.chunks.append("\n")
        if t == "li":
            self.chunks.append("- ")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "script" and self._in_json_ld:
            raw = "".join(self._json_ld_buf).strip()
            self._in_json_ld = False
            self._json_ld_buf = []
            if raw:
                try:
                    self.json_ld_blocks.append(json.loads(raw))
                except json.JSONDecodeError:
                    pass
            return
        if t in {"script", "style", "noscript", "svg", "iframe"}:
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if t == "title":
            self._in_title = False
        elif t == "h1":
            self._in_h1 = False
        if self._skip_depth == 0 and t in {"p", "div", "li", "h1", "h2", "h3", "h4", "tr"}:
            self.chunks.append("\n")

    def handle_data(self, data: str) -> None:
        if self._in_json_ld:
            self._json_ld_buf.append(data)
            return
        if self._skip_depth > 0:
            return
        if self._in_title:
            self.title_text += data
        if self._in_h1:
            self.h1_text += data
        self.chunks.append(data)


def _find_jobposting_jsonld(blocks: list[Any]) -> dict[str, Any] | None:
    def _walk(node: Any) -> dict[str, Any] | None:
        if isinstance(node, list):
            for item in node:
                found = _walk(item)
                if found:
                    return found
        elif isinstance(node, dict):
            node_type = node.get("@type")
            types = node_type if isinstance(node_type, list) else [node_type]
            if any(str(t).lower() == "jobposting" for t in types if t):
                return node
            if "@graph" in node:
                return _walk(node["@graph"])
        return None

    for block in blocks:
        found = _walk(block)
        if found:
            return found
    return None


def _normalize_text_lines(raw_text: str) -> str:
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in raw_text.splitlines()]
    compact: list[str] = []
    prev_blank = False
    for line in lines:
        if not line:
            if not prev_blank and compact:
                compact.append("")
            prev_blank = True
        else:
            compact.append(line)
            prev_blank = False
    return "\n".join(compact).strip()


def _detect_bot_or_login_wall(status_code: int, body_text: str) -> str | None:
    lowered = body_text[:6000].lower()
    if status_code in {401, 403, 429}:
        return f"HTTP {status_code} access denied or rate-limited; automated fetching stopped cleanly."
    markers = (
        "cf-browser-verification",
        "challenge-platform",
        "enable javascript and cookies to continue",
        "verify you are human",
        "checking your browser before accessing",
    )
    if any(m in lowered for m in markers):
        return "Site presented an anti-bot or login challenge; please copy and paste the raw job description."
    return None


# Common deterministic tech lexicon (matched cleanly at boundaries)
_SKILL_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (label, re.compile(pattern, re.IGNORECASE))
    for label, pattern in [
        ("Python", r"\bpython\b"),
        ("FastAPI", r"\bfastapi\b"),
        ("Django", r"\bdjango\b"),
        ("Flask", r"\bflask\b"),
        ("SQL", r"\bsql\b"),
        ("PostgreSQL", r"\bpostgres(?:ql)?\b"),
        ("SQLite", r"\bsqlite\b"),
        ("MySQL", r"\bmysql\b"),
        ("MongoDB", r"\bmongodb\b"),
        ("Redis", r"\bredis\b"),
        ("React", r"\breact(?:\.js)?\b"),
        ("TypeScript", r"\btypescript\b"),
        ("JavaScript", r"\bjavascript\b"),
        ("Node.js", r"\bnode\.?js\b"),
        ("Docker", r"\bdocker\b"),
        ("Kubernetes", r"\bkubernetes\b|\bk8s\b"),
        ("Git", r"\bgit\b"),
        ("Linux", r"\blinux\b"),
        ("AWS", r"\baws\b|amazon web services"),
        ("GCP", r"\bgcp\b|google cloud"),
        ("PyTorch", r"\bpytorch\b"),
        ("TensorFlow", r"\btensorflow\b"),
        ("Scikit-learn", r"\bscikit-?learn\b|\bsklearn\b"),
        ("Pandas", r"\bpandas\b"),
        ("NumPy", r"\bnumpy\b"),
        ("LangChain", r"\blangchain\b"),
        ("REST APIs", r"\brest(?:ful)?\s+api"),
        ("GraphQL", r"\bgraphql\b"),
        ("Machine Learning", r"\bmachine learning\b"),
        ("NLP", r"\bnlp\b|natural language processing"),
        ("LLM / GenAI", r"\bllm\b|\bgenerative ai\b|\brag\b"),
        ("Java", r"\bjava\b"),
        ("Go", r"\bgolang\b"),
        ("C++", r"(?:^|[\s,(/])c\+\+(?:$|[\s,)/.])"),
        ("Playwright", r"\bplaywright\b"),
        ("Tailwind CSS", r"\btailwind"),
        ("CI/CD", r"\bci/cd\b"),
    ]
)

_SECTION_ALIASES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("responsibilities", ("responsibilities", "what you will do", "what you'll do", "role overview", "the role")),
    ("requirements", ("requirements", "qualifications", "what you bring", "must have", "required skills", "eligibility")),
    ("preferred", ("preferred", "nice to have", "bonus", "good to have", "plus")),
    ("compensation", ("compensation", "salary", "stipend", "pay range", "benefits")),
    ("about_company", ("about us", "about the company", "who we are")),
)


def _split_sections(raw_text: str) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {}
    current_key: str | None = None
    for raw_line in raw_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        clean_heading = re.sub(r"^[#*\s-]+|[:\s]+$", "", line).lower()
        matched_section: str | None = None
        if len(clean_heading) <= 45:
            for key, aliases in _SECTION_ALIASES:
                if any(clean_heading == alias or clean_heading.startswith(f"{alias}:") for alias in aliases):
                    matched_section = key
                    break
        if matched_section:
            current_key = matched_section
            sections.setdefault(current_key, [])
            continue
        if current_key:
            stripped_bullet = re.sub(r"^[-*•]\s+", "", line)
            sections.setdefault(current_key, []).append(stripped_bullet)
    return {k: v for k, v in sections.items() if v}


def extract_job_details(
    raw_text: str,
    *,
    source_url: str | None = None,
    title_hint: str | None = None,
    company_hint: str | None = None,
    jsonld: dict[str, Any] | None = None,
    og_title: str | None = None,
    og_site_name: str | None = None,
    h1_text: str | None = None,
) -> tuple[ExtractedJobDraft, str, list[str], list[str]]:
    """Deterministically extract structured fields without fabricating missing data."""
    normalized_raw = _normalize_text_lines(raw_text)
    warnings: list[str] = []

    title: str | None = title_hint.strip() if title_hint and title_hint.strip() else None
    company: str | None = company_hint.strip() if company_hint and company_hint.strip() else None
    location: str | None = None
    work_mode = "unknown"
    employment_type = "unknown"
    salary_disclosed = False
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_period = "unspecified"

    if jsonld:
        if not title and isinstance(jsonld.get("title"), str):
            title = jsonld["title"].strip() or None
        org = jsonld.get("hiringOrganization")
        if not company and isinstance(org, dict) and isinstance(org.get("name"), str):
            company = org["name"].strip() or None
        emp = jsonld.get("employmentType")
        if isinstance(emp, list) and emp:
            emp = emp[0]
        if isinstance(emp, str):
            emp_l = emp.lower()
            if "intern" in emp_l:
                employment_type = "internship"
            elif "contract" in emp_l:
                employment_type = "contract"
            elif "full" in emp_l:
                employment_type = "full_time"
        if str(jsonld.get("jobLocationType", "")).upper() == "TELECOMMUTE":
            work_mode = "remote"
        loc = jsonld.get("jobLocation")
        if isinstance(loc, list) and loc:
            loc = loc[0]
        if isinstance(loc, dict):
            addr = loc.get("address")
            if isinstance(addr, dict):
                parts = [
                    str(addr.get(k)).strip()
                    for k in ("addressLocality", "addressRegion", "addressCountry")
                    if addr.get(k)
                ]
                if parts:
                    location = ", ".join(parts)
        base_sal = jsonld.get("baseSalary")
        if isinstance(base_sal, dict):
            val = base_sal.get("value")
            if isinstance(val, dict):
                s_min = val.get("minValue") or val.get("value")
                s_max = val.get("maxValue")
                if isinstance(s_min, (int, float)):
                    salary_disclosed = True
                    salary_min = float(s_min)
                if isinstance(s_max, (int, float)):
                    salary_disclosed = True
                    salary_max = float(s_max)
                unit = str(val.get("unitText", "")).lower()
                if unit in {"year", "annual", "yr"}:
                    salary_period = "annual"
                elif unit in {"month", "mo"}:
                    salary_period = "monthly"
                elif unit in {"hour", "hr"}:
                    salary_period = "hourly"
            if salary_disclosed and isinstance(base_sal.get("currency"), str):
                salary_currency = base_sal["currency"].strip().upper()

    if not title and h1_text and h1_text.strip():
        title = h1_text.strip()
    elif not title and og_title and og_title.strip():
        title = og_title.strip()

    if not company and og_site_name and og_site_name.strip():
        company = og_site_name.strip()

    # Deterministic key-value patterns in pasted or fetched JD text
    if not title:
        m = re.search(
            r"(?im)^(?:role|job title|position|title)\s*[:\-]\s*(.+)$", normalized_raw
        )
        if m:
            title = m.group(1).strip()
    if not company:
        m = re.search(
            r"(?im)^(?:company|organization|employer)\s*[:\-]\s*(.+)$", normalized_raw
        )
        if m:
            company = m.group(1).strip()
    if not location:
        m = re.search(r"(?im)^(?:location|job location)\s*[:\-]\s*(.+)$", normalized_raw)
        if m:
            location = m.group(1).strip()

    # Work mode check
    lower_raw = normalized_raw.lower()
    if work_mode == "unknown":
        if re.search(r"\bhybrid\b", lower_raw):
            work_mode = "hybrid"
        elif re.search(r"\b(remote|work from home|wfh)\b", lower_raw):
            work_mode = "remote"
        elif re.search(r"\b(on-?site|in-?office)\b", lower_raw):
            work_mode = "onsite"

    # Employment type check
    if employment_type == "unknown":
        if re.search(r"\bintern(?:ship)?\s*(?:to|->|\+)?\s*(?:fte|full[- ]time|ppo)\b", lower_raw):
            employment_type = "intern_to_fte"
        elif re.search(r"\b(internship|intern)\b", lower_raw):
            employment_type = "internship"
        elif re.search(r"\b(contract|freelance)\b", lower_raw):
            employment_type = "contract"
        elif re.search(r"\b(full[- ]time|fte|permanent)\b", lower_raw):
            employment_type = "full_time"

    # YOE range or minimum (strict explicit regex, never guess)
    yoe_min: float | None = None
    yoe_max: float | None = None
    yoe_range = re.search(
        r"\b(\d+(?:\.\d+)?)\s*(?:-|to|–)\s*(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)\b",
        lower_raw,
    )
    if yoe_range:
        yoe_min = float(yoe_range.group(1))
        yoe_max = float(yoe_range.group(2))
    else:
        yoe_single = re.search(
            r"\b(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)\s+(?:of\s+)?experience\b",
            lower_raw,
        )
        if yoe_single:
            yoe_min = float(yoe_single.group(1))
        elif re.search(r"\b(fresher|freshers|0\s+years)\b", lower_raw):
            yoe_min = 0.0

    # Min CGPA regex (explicit mention only)
    min_cgpa: float | None = None
    cgpa_match = re.search(
        r"(?:min(?:imum)?\s+)?(?:cgpa|gpa)\s*(?:of|:|>=|>|above|at least)?\s*(\d+(?:\.\d+)?)",
        lower_raw,
    )
    if cgpa_match:
        val = float(cgpa_match.group(1))
        if 0 <= val <= 10.0 or 35.0 <= val <= 100.0:
            min_cgpa = val

    # Graduation years (batch 2025/2026/2027/2028)
    grad_years: list[int] = []
    if re.search(r"\b(?:batch|graduat(?:ing|ion)|class of|passout)\b", lower_raw):
        for y in re.findall(r"\b(202[4-9]|2030)\b", lower_raw):
            yi = int(y)
            if yi not in grad_years:
                grad_years.append(yi)
        grad_years.sort()

    # Degree mentions
    allowed_degrees: list[str] = []
    degree_checks = (
        ("B.Tech", r"\bb\.?\s?tech\b"),
        ("B.E.", r"\bb\.?\s?e\.?\b"),
        ("M.Tech", r"\bm\.?\s?tech\b"),
        ("MCA", r"\bmca\b"),
        ("B.Sc", r"\bb\.?\s?sc\b"),
        ("Any Graduate", r"\bany graduate\b"),
    )
    for deg_label, pat in degree_checks:
        if re.search(pat, normalized_raw, re.IGNORECASE):
            allowed_degrees.append(deg_label)

    # Salary regex only if not disclosed via JSON-LD and explicit INR/USD numbers are present
    if not salary_disclosed:
        inr_lpa = re.search(
            r"(?:₹|rs\.?|inr)\s*(\d+(?:\.\d+)?)\s*(?:(?:-|to|–)\s*(\d+(?:\.\d+)?))?\s*(lpa|lakhs?|k|/month|per month)\b",
            lower_raw,
        )
        if inr_lpa:
            salary_disclosed = True
            salary_currency = "INR"
            low = float(inr_lpa.group(1))
            high = float(inr_lpa.group(2)) if inr_lpa.group(2) else None
            unit = inr_lpa.group(3)
            if unit in {"lpa", "lakh", "lakhs"}:
                salary_min = low * 100000
                salary_max = high * 100000 if high is not None else None
                salary_period = "annual"
            elif unit == "k":
                salary_min = low * 1000
                salary_max = high * 1000 if high is not None else None
                salary_period = "monthly"
            else:
                salary_min = low
                salary_max = high
                salary_period = "monthly"

    # Explicit skills scan
    extracted_skills: list[str] = []
    for label, pattern in _SKILL_PATTERNS:
        if pattern.search(normalized_raw):
            extracted_skills.append(label)

    sections = _split_sections(normalized_raw)

    # Conservative fallback for top plain line title ONLY if still missing and unambiguous short header
    if not title:
        first_lines = [ln.strip() for ln in normalized_raw.splitlines() if ln.strip()][:2]
        if first_lines and 3 <= len(first_lines[0]) <= 80 and ":" not in first_lines[0]:
            title = first_lines[0]
            warnings.append("Inferred role title from top line — please verify before saving.")

    missing_fields: list[str] = []
    if not title:
        missing_fields.append("title")
    if not company:
        missing_fields.append("company_name")
    if not location:
        missing_fields.append("location")
    if not salary_disclosed:
        missing_fields.append("salary (not disclosed)")
    if not extracted_skills:
        missing_fields.append("extracted_skills")

    score = sum(
        [
            bool(title),
            bool(company),
            bool(location),
            work_mode != "unknown",
            employment_type != "unknown",
            bool(extracted_skills),
        ]
    )
    confidence = "high" if score >= 5 else "medium" if score >= 3 else "low"

    draft = ExtractedJobDraft(
        title=title,
        company_name=company,
        canonical_url=canonicalize_url(source_url),
        location=location,
        work_mode=work_mode,  # type: ignore[arg-type]
        employment_type=employment_type,  # type: ignore[arg-type]
        yoe_min=yoe_min,
        yoe_max=yoe_max,
        salary_disclosed=salary_disclosed,
        salary_min=salary_min,
        salary_max=salary_max,
        salary_currency=salary_currency,
        salary_period=salary_period,  # type: ignore[arg-type]
        min_cgpa=min_cgpa,
        eligible_grad_years=grad_years,
        allowed_degrees=allowed_degrees,
        extracted_skills=extracted_skills,
        sections=sections,
        jd_raw_text=normalized_raw,
    )
    return draft, confidence, missing_fields, warnings


def fetch_and_extract_job_url(
    url: str,
    *,
    dns_resolver: DnsResolver | None = None,
    transport: httpx.BaseTransport | None = None,
) -> tuple[FetchStatusChoice, ExtractedJobDraft, str, list[str], list[str]]:
    """Safely inspect robots.txt + fetch permitted URL + parse JD without bypassing walls."""
    canonical = canonicalize_url(url) or url.strip()
    ok, unsafe_reason = validate_public_url(url, dns_resolver=dns_resolver)
    if not ok:
        draft = ExtractedJobDraft(canonical_url=canonical, jd_raw_text="")
        return "unsafe_url", draft, "low", ["title", "company_name", "jd_raw_text"], [unsafe_reason or "Unsafe URL blocked."]

    allowed_robots, robots_msg = _check_robots_txt(
        url, dns_resolver=dns_resolver, transport=transport
    )
    if not allowed_robots:
        draft = ExtractedJobDraft(canonical_url=canonical, jd_raw_text="")
        return (
            "blocked_by_robots",
            draft,
            "low",
            ["title", "company_name", "jd_raw_text"],
            [robots_msg or "Blocked by robots.txt; paste the raw job description instead."],
        )

    try:
        final_url, resp, body, err = _safe_get_with_redirects(
            url,
            timeout=10.0,
            max_bytes=MAX_FETCH_BYTES,
            dns_resolver=dns_resolver,
            transport=transport,
        )
    except httpx.TimeoutException:
        draft = ExtractedJobDraft(canonical_url=canonical, jd_raw_text="")
        return (
            "fetch_failed",
            draft,
            "low",
            ["title", "company_name", "jd_raw_text"],
            ["URL request timed out. Please paste the raw job description instead."],
        )
    except httpx.HTTPError as exc:
        draft = ExtractedJobDraft(canonical_url=canonical, jd_raw_text="")
        return (
            "fetch_failed",
            draft,
            "low",
            ["title", "company_name", "jd_raw_text"],
            [f"Network request failed ({type(exc).__name__}). Paste the raw job description manually."],
        )

    if err or resp is None:
        draft = ExtractedJobDraft(canonical_url=canonical, jd_raw_text="")
        return (
            "unsafe_url" if err and "Blocked" in err else "fetch_failed",
            draft,
            "low",
            ["title", "company_name", "jd_raw_text"],
            [err or "Unable to fetch URL; please paste the raw job description."],
        )

    content_type = resp.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type and not any(content_type.startswith(allowed) for allowed in ALLOWED_CONTENT_TYPES):
        draft = ExtractedJobDraft(canonical_url=canonicalize_url(final_url), jd_raw_text="")
        return (
            "fetch_failed",
            draft,
            "low",
            ["title", "company_name", "jd_raw_text"],
            [
                f"Unsupported content type ({content_type}). Copy and paste the raw job text manually."
            ],
        )

    decoded = body.decode("utf-8", errors="replace")
    wall_warning = _detect_bot_or_login_wall(resp.status_code, decoded)
    if wall_warning:
        draft = ExtractedJobDraft(canonical_url=canonicalize_url(final_url), jd_raw_text="")
        return (
            "blocked_fallback",
            draft,
            "low",
            ["title", "company_name", "jd_raw_text"],
            [wall_warning],
        )

    if resp.status_code >= 400:
        draft = ExtractedJobDraft(canonical_url=canonicalize_url(final_url), jd_raw_text="")
        return (
            "fetch_failed",
            draft,
            "low",
            ["title", "company_name", "jd_raw_text"],
            [f"Server returned HTTP {resp.status_code}. Paste the raw job description instead."],
        )

    if content_type in {"text/plain", "application/json"}:
        text_content = decoded
        jsonld = None
        if content_type == "application/json":
            try:
                parsed_json = json.loads(decoded)
                jsonld = _find_jobposting_jsonld([parsed_json])
                if isinstance(parsed_json, dict) and isinstance(
                    parsed_json.get("description"), str
                ):
                    text_content = parsed_json["description"]
            except json.JSONDecodeError:
                pass
        draft, confidence, missing, warnings = extract_job_details(
            text_content,
            source_url=final_url,
            jsonld=jsonld,
        )
        return "fetched", draft, confidence, missing, warnings

    html_parser = _JobHTMLParser()
    html_parser.feed(decoded)
    html_parser.close()
    jsonld = _find_jobposting_jsonld(html_parser.json_ld_blocks)
    extracted_text = "".join(html_parser.chunks)
    if jsonld and isinstance(jsonld.get("description"), str) and len(extracted_text.strip()) < 80:
        # Clean HTML tags inside JSON-LD description if page body was sparse
        desc_parser = _JobHTMLParser()
        desc_parser.feed(jsonld["description"])
        desc_parser.close()
        extracted_text = "".join(desc_parser.chunks)

    draft, confidence, missing, warnings = extract_job_details(
        extracted_text,
        source_url=final_url,
        jsonld=jsonld,
        og_title=html_parser.og_title,
        og_site_name=html_parser.og_site_name,
        h1_text=html_parser.h1_text,
    )
    if len(draft.jd_raw_text) < 40:
        return (
            "blocked_fallback",
            draft,
            "low",
            ["title", "company_name", "jd_raw_text"],
            [
                "Fetched page contained very little readable job text (likely client-side rendered). Please copy and paste the job description manually."
            ],
        )
    return "fetched", draft, confidence, missing, warnings
