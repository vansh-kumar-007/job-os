"""P7.04 PDF Quality Assurance Suite: Text Integrity, Hyperlinks, Length Policy, Offline Spelling & JD Coverage."""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import re
import sqlite3
from typing import Any, Literal
from urllib.parse import urlparse

import httpx
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.core.config import Settings
from app.core.exceptions import BadRequestError, NotFoundError
from app.core.helpers import clean_optional_str, normalize_canonical_name, utc_now_iso
from app.db import DatabaseManager
from app.schemas.resume_qa import (
    CustomDictionaryTermCreate,
    CustomDictionaryTermResponse,
    JDKeywordMatchItem,
    JDKnowledgeCoverageReport,
    PDFHyperlinkFinding,
    PageLimitPolicy,
    PdfQaHistoryResponse,
    PdfQaRunRequest,
    PdfQaRunResponse,
    QACheckResult,
    SpellingFinding,
)
from app.services import job_parser, requirements_service, resume_intelligence_service, resume_parser, resume_version_service
from app.services.vault import WorkspaceVaultManager

try:
    from spellchecker import SpellChecker as _PySpellChecker
except ImportError:  # pragma: no cover - surfaced explicitly if dictionary package absent
    _PySpellChecker = None

QA_POLICY_VERSION = "pdf_qa_v1.0"

_URL_CANDIDATE_RE = re.compile(
    r"(?:https?|htp|ftp)://[^\s<>()\"'\]]+|www\.[^\s<>()\"'\]]+",
    re.IGNORECASE,
)
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_FILE_PATH_RE = re.compile(r"(?:[A-Za-z]:\\|/)[\w.\\/-]+|\b[\w-]+/[\w./-]+\.[A-Za-z0-9]{1,5}\b")
_WORD_RE = re.compile(r"\b[A-Za-z][A-Za-z']{2,}\b")

# Built-in curated domain vocabulary preserved offline cleanly (never treated as spelling errors)
_BUILTIN_TECH_VOCAB: frozenset[str] = frozenset(
    {
        "python", "fastapi", "pytorch", "tensorflow", "scikit", "sklearn", "pandas", "numpy",
        "sqlite", "postgresql", "postgres", "mysql", "mongodb", "redis", "kafka", "graphql",
        "pydantic", "uvicorn", "starlette", "httpx", "pytest", "vitest", "playwright", "react",
        "reactjs", "typescript", "javascript", "nextjs", "nodejs", "tailwind", "tailwindcss",
        "vite", "pnpm", "docker", "kubernetes", "terraform", "github", "gitlab", "linkedin",
        "leetcode", "hackerrank", "coursera", "udemy", "kaggle", "huggingface", "ollama",
        "gemini", "openai", "langchain", "rag", "llm", "llms", "genai", "mlops", "devops",
        "backend", "frontend", "fullstack", "microservices", "restful", "webhook", "webhooks",
        "oauth", "jwt", "tls", "ssl", "ssrf", "rbac", "cors", "csrf", "wal", "fts", "json",
        "yaml", "toml", "csv", "tsv", "html", "css", "sql", "nosql", "crud", "cli", "gui",
        "sdk", "api", "apis", "http", "https", "tectonic", "latex", "miktex", "poppler",
        "pdftotext", "pdftoppm", "pypdf", "btech", "mtech", "cgpa", "gpa", "sgpa", "internship",
        "bengaluru", "bangalore", "hyderabad", "pune", "gurgaon", "gurugram", "noida", "mumbai",
        "chennai", "kolkata", "india", "vansh", "kumar", "hackathon", "async", "asyncio",
        "multithreading", "concurrency", "serialization", "deserialization", "vectorized",
        "embeddings", "tokenization", "quantized", "quantization", "vram", "gpu", "rtx",
    }
)


def _load_target_pdf_info(
    conn: sqlite3.Connection, vault: WorkspaceVaultManager, req: PdfQaRunRequest
) -> tuple[str, int, Path, str, int | None, int | None, int | None]:
    """Resolve target PDF file inside vault without mutating it cleanly."""
    if req.target_kind == "tailored_version":
        if req.tailored_version_id is None:
            raise BadRequestError("tailored_version_id is required when target_kind='tailored_version'.")
        ver = conn.execute(
            "SELECT * FROM resume_tailored_versions WHERE id = ?;",
            (req.tailored_version_id,),
        ).fetchone()
        if ver is None:
            raise NotFoundError(f"Tailored resume version {req.tailored_version_id} was not found.")
        if not ver["compiled_pdf_rel_path"]:
            raise BadRequestError(
                f"Tailored version v{ver['version_number']} has no compiled PDF yet ({ver['compile_status']})."
            )
        rel = str(ver["compiled_pdf_rel_path"])
        p = vault.resolve_safe_path(rel)
        if not p.is_file():
            raise NotFoundError(f"Tailored PDF file missing on disk at {rel}.")
        eff_job = req.job_id if req.job_id is not None else int(ver["job_id"])
        return ("tailored_version", int(ver["id"]), p, rel, int(ver["id"]), None, eff_job)

    if req.resume_document_id is None:
        raise BadRequestError("resume_document_id is required when target_kind='resume_document'.")
    doc = conn.execute(
        "SELECT * FROM resume_documents WHERE id = ?;", (req.resume_document_id,)
    ).fetchone()
    if doc is None:
        raise NotFoundError(f"Resume document {req.resume_document_id} was not found.")
    if str(doc["file_kind"]) != "pdf":
        raise BadRequestError("PDF QA can only run against a PDF resume document (file_kind='pdf').")
    rel = str(doc["stored_rel_path"])
    p = vault.resolve_safe_path(rel)
    if not p.is_file():
        raise NotFoundError(f"Uploaded PDF file missing on disk at {rel}.")
    return ("resume_document", int(doc["id"]), p, rel, None, int(doc["id"]), req.job_id)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _load_custom_and_candidate_vocab(conn: sqlite3.Connection) -> set[str]:
    vocab: set[str] = set(_BUILTIN_TECH_VOCAB)
    for row in conn.execute("SELECT normalized_term FROM pdf_qa_custom_dictionary;").fetchall():
        vocab.add(str(row["normalized_term"]).lower())
    for tbl, cols in (
        ("skills", ("canonical_name", "display_name")),
        ("certifications", ("name", "issuing_organization")),
        ("github_repositories", ("name", "primary_language")),
        ("companies", ("name",)),
    ):
        for row in conn.execute(f"SELECT {', '.join(cols)} FROM {tbl};").fetchall():
            for col in cols:
                val = str(row[col] or "")
                for tok in re.findall(r"[A-Za-z][A-Za-z']{1,}", val):
                    vocab.add(tok.lower())
    prof = conn.execute(
        "SELECT full_name, current_city, university, degree, branch FROM candidate_profile LIMIT 1;"
    ).fetchone()
    if prof is not None:
        for col in ("full_name", "current_city", "university", "degree", "branch"):
            for tok in re.findall(r"[A-Za-z][A-Za-z']{1,}", str(prof[col] or "")):
                vocab.add(tok.lower())
    return vocab


def _detect_reading_order_anomalies(pages_text: list[str]) -> list[str]:
    notes: list[str] = []
    full = "\n".join(pages_text)
    words = re.findall(r"\S+", full)
    if len(words) >= 25:
        single_chars = sum(1 for w in words if len(w) == 1 and w.isalpha())
        if single_chars / len(words) > 0.38:
            notes.append(
                f"Suspicious text fragmentation detected ({single_chars}/{len(words)} single-letter tokens); reading order may be garbled."
            )
    for idx, ptxt in enumerate(pages_text, start=1):
        if idx < len(pages_text) and len(re.sub(r"\W+", "", ptxt)) == 0:
            notes.append(f"Page {idx} appears blank or non-extractable before following pages.")
    return notes


def _validate_single_external_url(
    url: str,
    *,
    dns_resolver: job_parser.DnsResolver | None = None,
    transport: httpx.BaseTransport | None = None,
) -> tuple[str, str | None, int | None]:
    """Perform SSRF-safe external HEAD/GET reachability check; network errors become 'unverified'."""
    ok, err = job_parser.validate_public_url(url, dns_resolver=dns_resolver)
    if not ok:
        return "ssrf_blocked", err, None

    robots_ok, robots_reason = job_parser._check_robots_txt(
        url, dns_resolver=dns_resolver, transport=transport
    )
    if not robots_ok:
        return (
            "unverified",
            robots_reason or "Blocked by remote robots.txt policy (not treated as broken link).",
            None,
        )

    current_url = url
    try:
        client_kwargs: dict[str, Any] = {
            "timeout": httpx.Timeout(5.0, connect=3.0),
            "follow_redirects": False,
            "headers": {"User-Agent": job_parser.USER_AGENT},
            "trust_env": False,
        }
        if transport is not None:
            client_kwargs["transport"] = transport
        with httpx.Client(**client_kwargs) as client:
            for _ in range(job_parser.MAX_REDIRECTS + 1):
                ok_step, err_step = job_parser.validate_public_url(
                    current_url, dns_resolver=dns_resolver
                )
                if not ok_step:
                    return "ssrf_blocked", err_step, None
                resp = client.head(current_url)
                if resp.status_code == 405:
                    resp = client.get(current_url)
                if resp.status_code in {301, 302, 303, 307, 308}:
                    loc = resp.headers.get("location")
                    if not loc:
                        return "unverified", "Redirect response missing Location header.", resp.status_code
                    from urllib.parse import urljoin

                    current_url = urljoin(current_url, loc)
                    continue
                if resp.status_code in {404, 410}:
                    return "broken_not_found", f"HTTP {resp.status_code} Not Found", resp.status_code
                if resp.status_code in {401, 403, 429} or resp.status_code >= 500:
                    return (
                        "unverified",
                        f"HTTP {resp.status_code} (access-restricted or temporary upstream response; not treated as broken).",
                        resp.status_code,
                    )
                if 200 <= resp.status_code < 400:
                    return "reachable", None, resp.status_code
                return "unverified", f"HTTP {resp.status_code}", resp.status_code
            return "unverified", "Exceeded maximum redirects without resolution.", None
    except (httpx.HTTPError, OSError) as exc:
        return "unverified", f"Network unreachable or timeout ({type(exc).__name__}); verify manually.", None


def _classify_link_type(url: str) -> str:
    low = url.lower()
    if low.startswith("mailto:"):
        return "email"
    if "github.com" in low:
        return "github"
    if "linkedin.com" in low:
        return "linkedin"
    return "external_http"


def _extract_and_validate_links(
    reader: PdfReader,
    pages_text: list[str],
    *,
    check_external: bool,
    max_external_checks: int,
    dns_resolver: job_parser.DnsResolver | None = None,
    transport: httpx.BaseTransport | None = None,
) -> list[PDFHyperlinkFinding]:
    raw_entries: list[tuple[int, str, str | None, bool]] = []  # (page_no, url, display_text, is_internal)

    for page_idx, page in enumerate(reader.pages, start=1):
        annots = page.get("/Annots")
        if annots:
            try:
                for annot_ref in annots:
                    annot = annot_ref.get_object()
                    action = annot.get("/A")
                    if action and "/URI" in action:
                        raw_entries.append((page_idx, str(action["/URI"]).strip(), None, False))
                    elif action and str(action.get("/S") or "") == "/GoTo":
                        raw_entries.append((page_idx, f"internal:{action.get('/D', 'dest')}", None, True))
                    elif "/Dest" in annot:
                        raw_entries.append((page_idx, f"internal:{annot.get('/Dest')}", None, True))
            except Exception:  # noqa: BLE001
                pass

        # Consume 1 visible inline mirror per annotation URI on the same page; preserve true duplicate occurrences cleanly
        annot_budget: dict[str, int] = {}
        for p, u, disp, is_int in raw_entries:
            if p == page_idx and not is_int and disp is None:
                annot_budget[u] = annot_budget.get(u, 0) + 1

        page_txt = pages_text[page_idx - 1] if page_idx - 1 < len(pages_text) else ""
        for m in _URL_CANDIDATE_RE.finditer(page_txt):
            cand = m.group(0).strip().rstrip(".,;:)")
            if annot_budget.get(cand, 0) > 0:
                annot_budget[cand] -= 1
                continue
            raw_entries.append((page_idx, cand, cand[:60], False))

    seen_urls: set[str] = set()
    domain_hits: dict[str, int] = {}
    ext_checked = 0
    findings: list[PDFHyperlinkFinding] = []

    for page_no, raw_url, disp, is_internal in raw_entries:
        if is_internal:
            findings.append(
                PDFHyperlinkFinding(
                    page_number=page_no,
                    display_text=disp,
                    destination_url=raw_url,
                    link_type="internal_dest",
                    validation_status="internal_dest",
                )
            )
            continue

        if not raw_url or any(ch.isspace() for ch in raw_url):
            findings.append(
                PDFHyperlinkFinding(
                    page_number=page_no,
                    display_text=disp,
                    destination_url=raw_url or "<empty>",
                    link_type="malformed",
                    validation_status="malformed",
                    failure_reason="Empty or whitespace-containing URL destination.",
                )
            )
            continue

        if raw_url.lower().startswith("mailto:"):
            addr = raw_url[7:].strip()
            valid_email = bool(_EMAIL_RE.fullmatch(addr))
            findings.append(
                PDFHyperlinkFinding(
                    page_number=page_no,
                    display_text=disp or addr,
                    destination_url=raw_url,
                    link_type="email",
                    validation_status="valid_syntax" if valid_email else "malformed",
                    failure_reason=None if valid_email else "Malformed mailto: email address.",
                )
            )
            continue

        normalized = f"https://{raw_url}" if raw_url.lower().startswith("www.") else raw_url
        parsed = urlparse(normalized)
        ltype = _classify_link_type(normalized)

        if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc or "." not in parsed.netloc:
            findings.append(
                PDFHyperlinkFinding(
                    page_number=page_no,
                    display_text=disp,
                    destination_url=raw_url,
                    link_type="malformed",
                    validation_status="malformed",
                    failure_reason=f"Invalid URL scheme or host ({parsed.scheme or 'missing'}).",
                )
            )
            continue

        # Profile-specific structural sanity checks (empty GitHub user or LinkedIn profile handle)
        path_clean = parsed.path.strip("/")
        if ltype == "github" and not path_clean:
            findings.append(
                PDFHyperlinkFinding(
                    page_number=page_no,
                    display_text=disp,
                    destination_url=raw_url,
                    link_type=ltype,
                    validation_status="malformed",
                    failure_reason="GitHub link does not specify a username or repository path.",
                )
            )
            continue
        if ltype == "linkedin" and path_clean in {"in", "company", ""}:
            findings.append(
                PDFHyperlinkFinding(
                    page_number=page_no,
                    display_text=disp,
                    destination_url=raw_url,
                    link_type=ltype,
                    validation_status="malformed",
                    failure_reason="LinkedIn link is missing a specific handle or company slug.",
                )
            )
            continue

        canon_key = normalized.lower()
        if canon_key in seen_urls:
            findings.append(
                PDFHyperlinkFinding(
                    page_number=page_no,
                    display_text=disp,
                    destination_url=raw_url,
                    link_type=ltype,
                    validation_status="duplicate",
                    failure_reason="Duplicate hyperlink URL appears multiple times in PDF.",
                )
            )
            continue
        seen_urls.add(canon_key)

        status: Any = "insecure_http" if parsed.scheme.lower() == "http" else "valid_syntax"
        failure_reason: str | None = (
            "Uses insecure http:// instead of https://." if status == "insecure_http" else None
        )
        http_code: int | None = None

        if check_external and ext_checked < max_external_checks:
            host = (parsed.hostname or "").lower()
            if domain_hits.get(host, 0) < 2:
                domain_hits[host] = domain_hits.get(host, 0) + 1
                ext_checked += 1
                ext_status, ext_reason, ext_code = _validate_single_external_url(
                    normalized, dns_resolver=dns_resolver, transport=transport
                )
                status = ext_status
                failure_reason = ext_reason or failure_reason
                http_code = ext_code

        findings.append(
            PDFHyperlinkFinding(
                page_number=page_no,
                display_text=disp,
                destination_url=raw_url,
                link_type=ltype,
                validation_status=status,
                failure_reason=failure_reason,
                external_http_status=http_code,
            )
        )

    return findings


def _evaluate_page_policy(
    pages_text: list[str], policy: PageLimitPolicy, strict: bool
) -> tuple[QACheckResult, list[str]]:
    page_count = len(pages_text)
    warnings: list[str] = []

    policy_pass = True
    target_desc = "No strict page limit"
    if policy == "exact_one_page":
        target_desc = "Exactly 1 page"
        policy_pass = page_count == 1
    elif policy == "max_one_page":
        target_desc = "Maximum 1 page"
        policy_pass = page_count <= 1
    elif policy == "max_two_pages":
        target_desc = "Maximum 2 pages"
        policy_pass = page_count <= 2

    # Check awkward trailing spillover page regardless of policy!
    if page_count >= 2:
        last_chars = len(re.sub(r"\W+", "", pages_text[-1]))
        if 0 < last_chars < 180:
            warnings.append(
                f"Awkward page split: final page {page_count} contains only {last_chars} alphanumeric characters. "
                "Consider trimming bullet wording rather than shrinking template fonts or margins."
            )

    if policy_pass:
        status: Any = "warning" if warnings else "passed"
        summary = f"PDF page count is {page_count} page(s) (target: {target_desc})."
        return (
            QACheckResult(
                check_key="page_count",
                title="Page Count & Length Policy",
                status=status,
                blocking=False,
                summary=summary,
                details=warnings,
            ),
            warnings,
        )

    msg = (
        f"Page count {page_count} violates policy '{target_desc}'. "
        "Edit bullet content rather than altering template fonts, margins, or spacing."
    )
    warnings.append(msg)
    return (
        QACheckResult(
            check_key="page_count",
            title="Page Count & Length Policy",
            status="failed" if strict else "warning",
            blocking=strict,
            summary=msg,
            details=warnings,
        ),
        warnings,
    )


def _run_offline_spelling(
    pages_text: list[str], vocab: set[str]
) -> tuple[QACheckResult, list[SpellingFinding], list[str]]:
    if _PySpellChecker is None:
        msg = "Offline spelling dictionary package (pyspellchecker) is unavailable; install it before claiming spell-check coverage."
        return (
            QACheckResult(
                check_key="spelling",
                title="Offline Spelling & Vocabulary Check",
                status="not_applicable",
                blocking=False,
                summary=msg,
                details=[msg],
            ),
            [],
            [msg],
        )

    sc = _PySpellChecker()
    findings: list[SpellingFinding] = []
    seen_words: set[tuple[int, str]] = set()

    for page_idx, raw_page in enumerate(pages_text, start=1):
        # Mask URLs, emails & file paths before extracting English prose words cleanly
        scrubbed = _URL_CANDIDATE_RE.sub(" ", raw_page)
        scrubbed = _EMAIL_RE.sub(" ", scrubbed)
        scrubbed = _FILE_PATH_RE.sub(" ", scrubbed)

        for match in _WORD_RE.finditer(scrubbed):
            word = match.group(0)
            low = word.lower()
            if word.isupper() and len(word) <= 6:
                continue  # Ignore technical/institution acronyms like SQL, API, IIT, BTECH
            # Ignore CamelCase compound tokens (FastAPI, TypeScript, resumeItem)
            if any(c.isupper() for c in word[1:]):
                continue
            if low in vocab:
                continue
            if low in sc:
                continue
            if (page_idx, low) in seen_words:
                continue
            seen_words.add((page_idx, low))

            start = max(0, match.start() - 30)
            end = min(len(scrubbed), match.end() + 30)
            ctx = re.sub(r"\s+", " ", scrubbed[start:end]).strip()
            raw_cands = sc.candidates(low) or set()
            suggestions = sorted(c for c in raw_cands if c != low)[:3]
            kind: Literal["likely_spelling_error", "unknown_word"] = (
                "likely_spelling_error" if suggestions else "unknown_word"
            )
            findings.append(
                SpellingFinding(
                    word=word,
                    page_number=page_idx,
                    kind=kind,
                    context_excerpt=ctx,
                    suggestions=suggestions,
                )
            )
            if len(findings) >= 40:
                break

    if not findings:
        return (
            QACheckResult(
                check_key="spelling",
                title="Offline Spelling & Vocabulary Check",
                status="passed",
                blocking=False,
                summary="No spelling errors detected (technical vocabulary & custom dictionary preserved).",
            ),
            [],
            [],
        )

    errors_only = [f for f in findings if f.kind == "likely_spelling_error"]
    warn_msg = (
        f"Found {len(errors_only)} likely spelling issue(s) and {len(findings) - len(errors_only)} unknown word(s); "
        "review manually or add valid proper nouns/terms to your custom dictionary."
    )
    return (
        QACheckResult(
            check_key="spelling",
            title="Offline Spelling & Vocabulary Check",
            status="warning",
            blocking=False,
            summary=warn_msg,
            details=[f"p.{f.page_number}: '{f.word}' -> {f.suggestions or ['custom?']}" for f in findings[:10]],
        ),
        findings,
        [warn_msg],
    )


def _find_keyword_pages(
    pages_lower: list[str], phrases: list[str]
) -> tuple[str | None, list[int], bool]:
    """Return (matched_phrase, page_numbers, is_exact)."""
    for idx_phrase, phr in enumerate(phrases):
        cleaned = phr.strip().lower()
        if not cleaned or len(cleaned) < 2:
            continue
        pat = re.compile(rf"(?<![A-Za-z0-9]){re.escape(cleaned)}(?![A-Za-z0-9])")
        hit_pages: list[int] = [
            pno for pno, txt in enumerate(pages_lower, start=1) if pat.search(txt)
        ]
        if hit_pages:
            return phr, hit_pages, (idx_phrase == 0)
    return None, [], False


def _compute_jd_coverage_in_conn(
    db: DatabaseManager,
    conn: sqlite3.Connection,
    job_id: int,
    pages_text: list[str],
) -> tuple[JDKnowledgeCoverageReport | None, QACheckResult | None, list[str]]:
    job_row = conn.execute("SELECT id, title FROM jobs WHERE id = ?;", (job_id,)).fetchone()
    if job_row is None:
        return None, None, [f"Associated job_id={job_id} was not found; skipped JD keyword coverage."]

    req_rows = conn.execute(
        "SELECT id FROM job_requirements WHERE job_id = ? LIMIT 1;", (job_id,)
    ).fetchone()
    if req_rows is None:
        # Ensure P7.02 extracted structured JD requirements deterministically cleanly outside conn
        resume_intelligence_service.analyze_job_resume_intelligence(db, job_id, replace_unconfirmed=True)

    dossier = resume_intelligence_service.get_job_resume_intelligence_dossier(db, job_id)
    if not dossier.items:
        return (
            JDKnowledgeCoverageReport(
                job_id=job_id,
                job_title=str(job_row["title"]),
                limitations=["No structured JD requirements found to measure keyword coverage."],
            ),
            QACheckResult(
                check_key="jd_coverage",
                title="JD Keyword Coverage Report",
                status="not_applicable",
                blocking=False,
                summary="JD contains no structured requirements for keyword comparison.",
            ),
            [],
        )

    pages_lower = [p.lower() for p in pages_text]
    items_out: list[JDKeywordMatchItem] = []
    missing_kw: list[str] = []
    evidenced_missing: list[str] = []
    in_pdf_unverified: list[str] = []
    matched_count = 0

    # Reuse canonical alias sets cleanly from requirements_service & P7.02 synonym clusters
    tech_aliases_by_canon: dict[str, list[str]] = {}
    for canon, _, _, _, _, aliases_tuple in requirements_service._TECH_PATTERNS:
        nc = resume_intelligence_service._norm_token(canon)
        tech_aliases_by_canon.setdefault(nc, []).extend(aliases_tuple)
    for alias_raw, target_canon in resume_intelligence_service._SYNONYM_CLUSTER_MAP.items():
        if alias_raw != target_canon:
            tech_aliases_by_canon.setdefault(target_canon, []).append(alias_raw)

    for item in dossier.items:
        aliases: list[str] = [item.display_label]
        if item.value_text and item.value_text not in aliases:
            aliases.append(item.value_text)
        if item.annotation:
            for al in item.annotation.aliases_matched:
                if al and al not in aliases:
                    aliases.append(al)
        norm_c = resume_intelligence_service._norm_token(item.normalized_key)
        for al in tech_aliases_by_canon.get(norm_c, []):
            if al and al not in aliases:
                aliases.append(al)

        matched_phr, hit_pages, is_exact = _find_keyword_pages(pages_lower, aliases)
        ev_cls = (
            "unsupported"
            if (item.primary_mapping and item.primary_mapping.human_review_status == "rejected")
            else (item.primary_mapping.match_classification if item.primary_mapping else "unsupported")
        )
        has_verified_ev = ev_cls == "direct_evidence" or (
            item.primary_mapping is not None
            and item.primary_mapping.human_review_status in {"confirmed", "edited"}
            and ev_cls in {"direct_evidence", "partial_evidence"}
        )

        if matched_phr is not None:
            matched_count += 1
            m_status: Any = "exact_match" if is_exact else "normalized_or_synonym_match"
            flag_unverified = ev_cls in {"unsupported", "needs_review"}
            flag_ev_missing = False
            if flag_unverified:
                in_pdf_unverified.append(item.display_label)
        else:
            m_status = "missing_from_pdf"
            missing_kw.append(item.display_label)
            flag_unverified = False
            flag_ev_missing = has_verified_ev
            if flag_ev_missing:
                evidenced_missing.append(item.display_label)

        items_out.append(
            JDKeywordMatchItem(
                requirement_id=item.requirement_id,
                display_label=item.display_label,
                classification=item.classification,
                category_group=item.category_group,
                match_status=m_status,
                found_pages=hit_pages,
                matched_phrase=matched_phr,
                evidence_classification=ev_cls,
                in_pdf_without_verified_evidence=flag_unverified,
                evidenced_but_missing_from_pdf=flag_ev_missing,
            )
        )

    total = len(items_out)
    pct = round((matched_count / total) * 100.0, 1) if total > 0 else 0.0
    warnings: list[str] = []
    if in_pdf_unverified:
        warnings.append(
            "Keywords present in PDF without verified JobOS evidence (do not overclaim): "
            + ", ".join(in_pdf_unverified[:6])
        )
    if evidenced_missing:
        warnings.append(
            "Verified candidate evidence missing from final PDF text (consider highlighting cleanly if relevant): "
            + ", ".join(evidenced_missing[:6])
        )

    rep = JDKnowledgeCoverageReport(
        job_id=job_id,
        job_title=str(job_row["title"]),
        total_requirements=total,
        matched_count=matched_count,
        missing_count=len(missing_kw),
        coverage_pct=pct,
        items=items_out,
        missing_keywords=missing_kw,
        evidenced_but_missing_from_pdf=evidenced_missing,
        in_pdf_without_verified_evidence=in_pdf_unverified,
        limitations=[
            "Measures literal/synonym phrase presence in extracted PDF text only; does NOT verify narrative responsibility quality.",
            "Missing keywords should NEVER be added unless backed by real verified candidate evidence.",
        ],
    )
    chk = QACheckResult(
        check_key="jd_coverage",
        title="JD Keyword Coverage Report (Non-ATS)",
        status="warning" if warnings or missing_kw else "passed",
        blocking=False,
        summary=f"PDF text covers {matched_count}/{total} ({pct}%) structured JD requirements (NOT an ATS score).",
        details=warnings,
    )
    return rep, chk, warnings


def _render_markdown_report(run: PdfQaRunResponse) -> str:
    lines = [
        f"# PDF Quality Assurance Report (Run #{run.id})",
        "",
        f"- **Target:** `{run.target_kind}` (ID: `{run.tailored_version_id or run.resume_document_id}`)",
        f"- **PDF Path:** `{run.pdf_rel_path}`",
        f"- **PDF SHA-256:** `{run.pdf_sha256}`",
        f"- **Overall Status:** **{run.overall_status.upper()}**",
        f"- **Page Count:** `{run.page_count}` (Policy: `{run.page_limit_policy}`)",
        f"- **Timestamp:** `{run.created_at}`",
        "",
        "## Checks",
    ]
    for chk in run.checks:
        lines.append(f"- **[{chk.status.upper()}] {chk.title}**: {chk.summary}")
    if run.hyperlinks:
        lines.extend(["", "## Hyperlinks"])
        for h in run.hyperlinks:
            lines.append(f"- p.{h.page_number} `{h.destination_url}` -> **{h.validation_status}** ({h.failure_reason or 'ok'})")
    if run.spelling_findings:
        lines.extend(["", "## Spelling Findings"])
        for sf in run.spelling_findings:
            lines.append(f"- p.{sf.page_number} `{sf.word}` ({sf.kind}) — suggestions: {sf.suggestions}; context: \"{sf.context_excerpt}\"")
    if run.coverage_report is not None:
        cov = run.coverage_report
        lines.extend(
            [
                "",
                "## JD Keyword Coverage (Non-ATS)",
                f"> {cov.disclaimer}",
                f"- Coverage: **{cov.matched_count}/{cov.total_requirements} ({cov.coverage_pct}%)**",
                f"- Missing Keywords: {', '.join(cov.missing_keywords) or 'None'}",
                f"- Evidenced But Missing in PDF: {', '.join(cov.evidenced_but_missing_from_pdf) or 'None'}",
                f"- In PDF Without Verified Evidence: {', '.join(cov.in_pdf_without_verified_evidence) or 'None'}",
            ]
        )
    return "\n".join(lines) + "\n"


def _row_to_qa_run(
    row: sqlite3.Row,
    *,
    vault: WorkspaceVaultManager | None = None,
    current_pdf_sha256: str | None = None,
) -> PdfQaRunResponse:
    checks = [QACheckResult(**c) for c in json.loads(row["checks_json"] or "[]")]
    links = [PDFHyperlinkFinding(**l) for l in json.loads(row["hyperlinks_json"] or "[]")]
    spells = [SpellingFinding(**s) for s in json.loads(row["spelling_findings_json"] or "[]")]
    cov_raw = json.loads(row["coverage_report_json"]) if row["coverage_report_json"] else None
    cov = JDKnowledgeCoverageReport(**cov_raw) if cov_raw else None

    preview_txt = ""
    if row["extracted_text_rel_path"] and vault is not None:
        try:
            preview_txt = vault.read_text_file(row["extracted_text_rel_path"])[:1800]
        except Exception:  # noqa: BLE001
            preview_txt = ""

    stale = bool(current_pdf_sha256 is not None and current_pdf_sha256 != str(row["pdf_sha256"]))
    return PdfQaRunResponse(
        id=int(row["id"]),
        target_kind=row["target_kind"],
        tailored_version_id=row["tailored_version_id"],
        resume_document_id=row["resume_document_id"],
        job_id=row["job_id"],
        agent_run_id=row["agent_run_id"],
        pdf_rel_path=row["pdf_rel_path"],
        pdf_sha256=row["pdf_sha256"],
        is_stale_hash=stale,
        qa_policy_version=row["qa_policy_version"],
        page_limit_policy=row["page_limit_policy"],
        strict_page_limit=bool(row["strict_page_limit"]),
        check_external_links=bool(row["check_external_links"]),
        overall_status=row["overall_status"],
        page_count=row["page_count"],
        text_char_count=int(row["text_char_count"]),
        extracted_text_preview=preview_txt,
        extracted_text_rel_path=row["extracted_text_rel_path"],
        json_report_rel_path=row["json_report_rel_path"],
        markdown_report_rel_path=row["markdown_report_rel_path"],
        checks=checks,
        hyperlinks=links,
        spelling_findings=spells,
        coverage_report=cov,
        warnings=json.loads(row["warnings_json"] or "[]"),
        blocking_errors=json.loads(row["blocking_errors_json"] or "[]"),
        summary_text=row["summary_text"],
        created_at=row["created_at"],
    )


def run_pdf_qa(
    db: DatabaseManager,
    vault: WorkspaceVaultManager | None,
    settings: Settings,
    req: PdfQaRunRequest,
    *,
    agent_run_id: int | None = None,
    dns_resolver: job_parser.DnsResolver | None = None,
    http_transport: httpx.BaseTransport | None = None,
) -> PdfQaRunResponse:
    """Execute independent, deterministic PDF QA without altering PDF bytes or prior successful QA runs."""
    if vault is None:
        raise BadRequestError("WorkspaceVaultManager is required for PDF QA.")
    now = utc_now_iso()

    with db.connection() as conn:
        t_kind, t_id, pdf_path, pdf_rel, tv_id, doc_id, eff_job_id = _load_target_pdf_info(
            conn, vault, req
        )
        vocab = _load_custom_and_candidate_vocab(conn)

    pdf_bytes = pdf_path.read_bytes()
    pdf_sha = _sha256_bytes(pdf_bytes)

    checks: list[QACheckResult] = []
    warnings: list[str] = []
    blocking_errors: list[str] = []
    links: list[PDFHyperlinkFinding] = []
    spells: list[SpellingFinding] = []
    cov_report: JDKnowledgeCoverageReport | None = None
    pages_text: list[str] = []
    page_count: int | None = None
    full_text = ""

    # 1. Text Extraction & Structural Integrity
    reader: PdfReader | None = None
    if not pdf_bytes or not pdf_bytes.lstrip()[:16].startswith(b"%PDF-"):
        err = "File lacks valid %PDF- header and cannot be read as a PDF document."
        blocking_errors.append(err)
        checks.append(
            QACheckResult(
                check_key="text_extraction",
                title="PDF Integrity & Text Extraction",
                status="failed",
                blocking=True,
                summary=err,
                details=[err],
            )
        )
        overall_status: Any = "failed"
    else:
        try:
            reader = PdfReader(io.BytesIO(pdf_bytes))
            if reader.is_encrypted:
                dec = 0
                try:
                    dec = int(reader.decrypt("") or 0)
                except Exception:  # noqa: BLE001
                    dec = 0
                if not dec:
                    err = "PDF is encrypted/password-protected and cannot be inspected automatically."
                    blocking_errors.append(err)
                    checks.append(
                        QACheckResult(
                            check_key="text_extraction",
                            title="PDF Integrity & Text Extraction",
                            status="blocked",
                            blocking=True,
                            summary=err,
                            details=[err],
                        )
                    )
                    reader = None
                    overall_status = "blocked"
        except (PdfReadError, Exception) as exc:
            err = f"Corrupt or malformed PDF structure ({type(exc).__name__}: {exc})."
            blocking_errors.append(err)
            checks.append(
                QACheckResult(
                    check_key="text_extraction",
                    title="PDF Integrity & Text Extraction",
                    status="failed",
                    blocking=True,
                    summary=err,
                    details=[err],
                )
            )
            reader = None
            overall_status = "failed"

    if reader is not None:
        page_count = len(reader.pages)
        for pg in reader.pages:
            try:
                pages_text.append((pg.extract_text() or "").strip())
            except Exception:  # noqa: BLE001
                pages_text.append("")
        full_text = "\n\n".join(p for p in pages_text if p).strip()

        used_pdftotext = False
        if len(re.sub(r"\W+", "", full_text)) < 25:
            pop = resume_parser._run_pdftotext_fallback(pdf_path)
            if pop and len(re.sub(r"\W+", "", pop)) > len(re.sub(r"\W+", "", full_text)):
                used_pdftotext = True
                full_text = pop.strip()
                pages_text = [s.strip() for s in pop.split("\x0c") if s.strip()] or [full_text]

        alnum_count = len(re.sub(r"[^A-Za-z0-9]+", "", full_text))
        is_scanned = page_count == 0 or alnum_count < 35 or (alnum_count / max(1, page_count) < 25)
        ro_notes = _detect_reading_order_anomalies(pages_text)

        if is_scanned:
            err = "No extractable text layer detected (likely scanned/image-only PDF). OCR was NOT performed."
            blocking_errors.append(err)
            checks.append(
                QACheckResult(
                    check_key="text_extraction",
                    title="PDF Integrity & Text Extraction",
                    status="blocked",
                    blocking=True,
                    summary=err,
                    details=[err],
                )
            )
            overall_status = "blocked"
        else:
            ext_details: list[str] = []
            if used_pdftotext:
                ext_details.append("Extracted text via Poppler pdftotext fallback (no OCR).")
            ext_details.extend(ro_notes)
            if ro_notes:
                warnings.extend(ro_notes)
            checks.append(
                QACheckResult(
                    check_key="text_extraction",
                    title="PDF Integrity & Text Extraction",
                    status="warning" if ro_notes else "passed",
                    blocking=False,
                    summary=f"Extracted {alnum_count} alphanumeric characters across {page_count} page(s).",
                    details=ext_details,
                )
            )

            # 2. Hyperlink Validation
            links = _extract_and_validate_links(
                reader,
                pages_text,
                check_external=req.check_external_links,
                max_external_checks=req.max_external_checks,
                dns_resolver=dns_resolver,
                transport=http_transport,
            )
            broken_links = [
                l for l in links
                if l.validation_status in {"malformed", "broken_not_found", "ssrf_blocked"}
            ]
            warn_links = [
                l for l in links
                if l.validation_status in {"insecure_http", "duplicate", "unverified"}
            ]
            if broken_links or warn_links:
                all_details = [
                    f"p.{l.page_number}: {l.destination_url} -> {l.failure_reason}" for l in broken_links
                ] + [
                    f"p.{l.page_number}: {l.destination_url} -> {l.validation_status}" for l in warn_links
                ]
                if broken_links:
                    b_msg = f"{len(broken_links)} invalid/broken/blocked hyperlink(s) found."
                    blocking_errors.append(b_msg)
                if warn_links:
                    w_msg = f"{len(links)} link(s) scanned; {len(warn_links)} advisory warning(s)."
                    warnings.append(w_msg)
                checks.append(
                    QACheckResult(
                        check_key="hyperlinks",
                        title="Hyperlink Validation",
                        status="failed" if broken_links else "warning",
                        blocking=bool(broken_links),
                        summary=(
                            f"{len(broken_links)} invalid/broken/blocked hyperlink(s) found."
                            if broken_links
                            else f"{len(links)} link(s) scanned; {len(warn_links)} advisory warning(s)."
                        ),
                        details=all_details,
                    )
                )
            else:
                checks.append(
                    QACheckResult(
                        check_key="hyperlinks",
                        title="Hyperlink Validation",
                        status="passed",
                        blocking=False,
                        summary=f"Validated {len(links)} hyperlink(s) with zero structural issues.",
                    )
                )

            # 3. Configurable Page Count Policy
            page_chk, page_warns = _evaluate_page_policy(
                pages_text, req.page_limit_policy, req.strict_page_limit
            )
            checks.append(page_chk)
            if page_chk.blocking:
                blocking_errors.append(page_chk.summary)
            for pw in page_warns:
                if not page_chk.blocking or pw != page_chk.summary:
                    warnings.append(pw)

            # 4. Offline Spelling Check
            spell_chk, spells, spell_warns = _run_offline_spelling(pages_text, vocab)
            checks.append(spell_chk)
            warnings.extend(spell_warns)

            # 5. JD Keyword Coverage (if job_id associated!)
            if eff_job_id is not None:
                with db.connection() as cov_conn:
                    cov_report, cov_chk, cov_warns = _compute_jd_coverage_in_conn(
                        db, cov_conn, eff_job_id, pages_text
                    )
                if cov_chk is not None:
                    checks.append(cov_chk)
                warnings.extend(cov_warns)

            if blocking_errors:
                overall_status = "failed"
            elif warnings:
                overall_status = "passed_with_warnings"
            else:
                overall_status = "passed"

    # Persist artifacts strictly inside E:/D: vault (companies/<slug>/02_Resume/.../qa or System/QA)
    if tv_id is not None:
        artifact_dir_rel = f"{Path(pdf_rel).parent.as_posix()}/qa"
    else:
        artifact_dir_rel = "System/QA"

    summary_text = (
        f"PDF QA {overall_status.upper()}: {len(checks)} check(s), "
        f"{len(blocking_errors)} blocking issue(s), {len(warnings)} warning(s)."
    )

    with db.transaction() as conn:
        cur = conn.execute(
            """
            INSERT INTO pdf_qa_runs (
                target_kind, tailored_version_id, resume_document_id, job_id, agent_run_id,
                pdf_rel_path, pdf_sha256, qa_policy_version, page_limit_policy,
                strict_page_limit, check_external_links, overall_status,
                page_count, text_char_count, checks_json, hyperlinks_json,
                spelling_findings_json, coverage_report_json, warnings_json,
                blocking_errors_json, summary_text, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                t_kind,
                tv_id,
                doc_id,
                eff_job_id,
                agent_run_id,
                pdf_rel,
                pdf_sha,
                QA_POLICY_VERSION,
                req.page_limit_policy,
                int(req.strict_page_limit),
                int(req.check_external_links),
                overall_status,
                page_count,
                len(full_text),
                json.dumps([c.model_dump() for c in checks]),
                json.dumps([l.model_dump() for l in links]),
                json.dumps([s.model_dump() for s in spells]),
                json.dumps(cov_report.model_dump()) if cov_report is not None else None,
                json.dumps(warnings),
                json.dumps(blocking_errors),
                summary_text,
                now,
            ),
        )
        run_id = int(cur.lastrowid)

    # Write extracted text, JSON, and Markdown reports to vault safely
    txt_rel: str | None = None
    if full_text:
        vault.write_file_bytes(
            artifact_dir_rel,
            f"qa_{run_id}_extracted.txt",
            full_text.encode("utf-8"),
            allowed_extensions=frozenset({".txt"}),
        )
        txt_rel = f"{artifact_dir_rel}/qa_{run_id}_extracted.txt"

    with db.connection() as conn:
        row = conn.execute("SELECT * FROM pdf_qa_runs WHERE id = ?;", (run_id,)).fetchone()
    run_obj = _row_to_qa_run(row, vault=vault, current_pdf_sha256=pdf_sha)

    json_rel = f"{artifact_dir_rel}/qa_{run_id}_report.json"
    md_rel = f"{artifact_dir_rel}/qa_{run_id}_report.md"
    vault.write_file_bytes(
        artifact_dir_rel,
        f"qa_{run_id}_report.json",
        (json.dumps(run_obj.model_dump(), indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
        allowed_extensions=frozenset({".json"}),
    )
    vault.write_file_bytes(
        artifact_dir_rel,
        f"qa_{run_id}_report.md",
        _render_markdown_report(run_obj).encode("utf-8"),
        allowed_extensions=frozenset({".md"}),
    )

    with db.transaction() as conn:
        conn.execute(
            """
            UPDATE pdf_qa_runs
            SET extracted_text_rel_path = ?, json_report_rel_path = ?, markdown_report_rel_path = ?
            WHERE id = ?;
            """,
            (txt_rel, json_rel, md_rel, run_id),
        )
        if tv_id is not None:
            resume_version_service.record_qa_result_for_version_in_conn(
                conn,
                tv_id,
                run_id,
                overall_status,
                pdf_sha,
                now=now,
            )
        updated = conn.execute("SELECT * FROM pdf_qa_runs WHERE id = ?;", (run_id,)).fetchone()
        return _row_to_qa_run(updated, vault=vault, current_pdf_sha256=pdf_sha)


def get_qa_history(
    db: DatabaseManager,
    vault: WorkspaceVaultManager | None,
    *,
    target_kind: Literal["tailored_version", "resume_document"],
    target_id: int,
) -> PdfQaHistoryResponse:
    """List QA history and detect hash staleness if PDF bytes changed since last QA run."""
    with db.connection() as conn:
        cur_sha: str | None = None
        if target_kind == "tailored_version":
            ver = conn.execute(
                "SELECT * FROM resume_tailored_versions WHERE id = ?;", (target_id,)
            ).fetchone()
            if ver is None:
                raise NotFoundError(f"Tailored resume version {target_id} was not found.")
            if vault is not None and ver["compiled_pdf_rel_path"]:
                p = vault.resolve_safe_path(ver["compiled_pdf_rel_path"])
                if p.is_file():
                    cur_sha = _sha256_bytes(p.read_bytes())
            rows = conn.execute(
                "SELECT * FROM pdf_qa_runs WHERE tailored_version_id = ? ORDER BY id DESC;",
                (target_id,),
            ).fetchall()
        else:
            doc = conn.execute(
                "SELECT * FROM resume_documents WHERE id = ?;", (target_id,)
            ).fetchone()
            if doc is None:
                raise NotFoundError(f"Resume document {target_id} was not found.")
            if vault is not None:
                p = vault.resolve_safe_path(doc["stored_rel_path"])
                if p.is_file():
                    cur_sha = _sha256_bytes(p.read_bytes())
            rows = conn.execute(
                "SELECT * FROM pdf_qa_runs WHERE resume_document_id = ? ORDER BY id DESC;",
                (target_id,),
            ).fetchall()

    runs = [_row_to_qa_run(r, vault=vault, current_pdf_sha256=cur_sha) for r in rows]
    latest = runs[0] if runs else None
    latest_passed = next(
        (
            r for r in runs
            if r.overall_status in {"passed", "passed_with_warnings"} and not r.is_stale_hash
        ),
        None,
    )
    return PdfQaHistoryResponse(
        target_kind=target_kind,
        target_id=target_id,
        current_pdf_sha256=cur_sha,
        latest_run=latest,
        latest_passed_run=latest_passed,
        history=runs,
    )


def get_qa_report_file(
    db: DatabaseManager,
    vault: WorkspaceVaultManager | None,
    qa_run_id: int,
    fmt: Literal["json", "markdown"],
) -> tuple[Path, str, str]:
    if vault is None:
        raise BadRequestError("WorkspaceVaultManager is required.")
    with db.connection() as conn:
        row = conn.execute("SELECT * FROM pdf_qa_runs WHERE id = ?;", (qa_run_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"QA run {qa_run_id} was not found.")
    rel = row["json_report_rel_path"] if fmt == "json" else row["markdown_report_rel_path"]
    if not rel:
        raise NotFoundError(f"QA report artifact ({fmt}) not found for run {qa_run_id}.")
    p = vault.resolve_safe_path(rel)
    if not p.is_file():
        raise NotFoundError("QA report artifact missing on disk.")
    ext = "json" if fmt == "json" else "md"
    mime = "application/json" if fmt == "json" else "text/markdown"
    return p, f"pdf_qa_run_{qa_run_id}.{ext}", mime


def list_custom_dictionary_terms(db: DatabaseManager) -> list[CustomDictionaryTermResponse]:
    with db.connection() as conn:
        rows = conn.execute(
            "SELECT * FROM pdf_qa_custom_dictionary ORDER BY normalized_term ASC;"
        ).fetchall()
    return [
        CustomDictionaryTermResponse(
            id=int(r["id"]),
            term=r["term"],
            normalized_term=r["normalized_term"],
            category=r["category"],
            notes=r["notes"],
            created_at=r["created_at"],
        )
        for r in rows
    ]


def add_custom_dictionary_term(
    db: DatabaseManager, payload: CustomDictionaryTermCreate
) -> CustomDictionaryTermResponse:
    cleaned = payload.term.strip()
    norm = normalize_canonical_name(cleaned)
    if not norm or " " in norm:
        raise BadRequestError("Custom dictionary term must be a single non-empty word/token.")
    now = utc_now_iso()
    with db.transaction() as conn:
        existing = conn.execute(
            "SELECT * FROM pdf_qa_custom_dictionary WHERE normalized_term = ?;", (norm,)
        ).fetchone()
        if existing is not None:
            return CustomDictionaryTermResponse(
                id=int(existing["id"]),
                term=existing["term"],
                normalized_term=existing["normalized_term"],
                category=existing["category"],
                notes=existing["notes"],
                created_at=existing["created_at"],
            )
        cur = conn.execute(
            """
            INSERT INTO pdf_qa_custom_dictionary (term, normalized_term, category, notes, created_at)
            VALUES (?, ?, ?, ?, ?);
            """,
            (cleaned, norm, payload.category, clean_optional_str(payload.notes), now),
        )
        row = conn.execute(
            "SELECT * FROM pdf_qa_custom_dictionary WHERE id = ?;", (int(cur.lastrowid),)
        ).fetchone()
    return CustomDictionaryTermResponse(
        id=int(row["id"]),
        term=row["term"],
        normalized_term=row["normalized_term"],
        category=row["category"],
        notes=row["notes"],
        created_at=row["created_at"],
    )


def delete_custom_dictionary_term(db: DatabaseManager, term_id: int) -> dict[str, int]:
    with db.transaction() as conn:
        existing = conn.execute(
            "SELECT id FROM pdf_qa_custom_dictionary WHERE id = ?;", (term_id,)
        ).fetchone()
        if existing is None:
            raise NotFoundError(f"Custom dictionary term {term_id} was not found.")
        conn.execute("DELETE FROM pdf_qa_custom_dictionary WHERE id = ?;", (term_id,))
    return {"deleted_id": term_id}
