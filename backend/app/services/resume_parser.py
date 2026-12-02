"""Static, non-executing PDF & LaTeX parser, Poppler preview renderer, consistency checker & fact extractor."""

from __future__ import annotations

from dataclasses import dataclass, field
import io
import os
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any
from urllib.parse import urlparse

from pypdf import PdfReader
from pypdf.errors import PdfReadError

_URL_RE = re.compile(r"https?://[^\s<>()\"'}\]]+", re.IGNORECASE)
_YEAR_RE = re.compile(r"\b(20\d{2}|19\d{2})\b")
_CGPA_RE = re.compile(r"(?:cgpa|gpa|cpi)\s*[:=-]?\s*(\d(?:\.\d{1,2})?)\s*(?:/\s*(\d+(?:\.\d+)?))?", re.IGNORECASE)
_DEGREE_RE = re.compile(
    r"\b(B\.?Tech|B\.?E\.?|B\.?Sc|M\.?Tech|M\.?S\.?|M\.?Sc|MBA|Ph\.?D|Bachelor(?:'s)?(?:\s+of\s+[A-Za-z &]+)?|Master(?:'s)?(?:\s+of\s+[A-Za-z &]+)?)\b",
    re.IGNORECASE,
)

_SECTION_ALIASES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("education", ("education", "academic background", "academics", "qualifications")),
    ("skills", ("skills", "technical skills", "core competencies", "technologies", "tech stack")),
    ("projects", ("projects", "academic projects", "personal projects", "key projects", "selected projects")),
    ("internship", ("internship", "internships", "training")),
    ("experience", ("experience", "work experience", "employment", "professional experience")),
    ("certification", ("certifications", "certificates", "licenses", "courses")),
    ("award", ("awards", "honors", "honours")),
    ("achievement", ("achievements", "accomplishments", "extracurricular", "leadership", "activities")),
    ("summary", ("summary", "objective", "profile", "about")),
)

_DOC_CLASS_RE = re.compile(r"\\documentclass(?:\[(?P<opts>[^\]]*)\])?\{(?P<cls>[^{}]+)\}")
_USE_PKG_RE = re.compile(r"\\usepackage(?:\[(?P<opts>[^\]]*)\])?\{(?P<pkgs>[^{}]+)\}")
_SECTION_CMD_RE = re.compile(
    r"\\(?:section|subsection|section\*|subsection\*)\*?\s*\{(?P<title>[^{}]{1,120})\}"
)
_HREF_RE = re.compile(r"\\href\{(?P<url>[^{}]+)\}\{(?P<label>[^{}]*)\}")
_URL_CMD_RE = re.compile(r"\\url\{(?P<url>[^{}]+)\}")
_GEOMETRY_RE = re.compile(r"\\geometry\{(?P<cfg>[^}]{1,400})\}")
_CUSTOM_CMD_RE = re.compile(r"\\(?:newcommand|renewcommand)\*?\s*\{\\([A-Za-z@]+)\}")
_TEX_DANGER_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Shell escape primitive (\\write18)", re.compile(r"\\write18\b", re.IGNORECASE)),
    ("TeX output stream primitive (\\openout)", re.compile(r"\\openout\b", re.IGNORECASE)),
    ("TeX immediate execution primitive (\\immediate)", re.compile(r"\\immediate\b", re.IGNORECASE)),
    ("Absolute filesystem \\input/\\include", re.compile(r"\\(?:input|include)\s*\{\s*(?:/|[A-Za-z]:)", re.IGNORECASE)),
)
_TEX_COMMENT_RE = re.compile(r"(?<!\\)%.*$")
_TEX_CMD_WITH_ARG_RE = re.compile(
    r"\\(?:textbf|textit|emph|underline|texttt|textsc|section\*?|subsection\*?|small|large|Large|huge|Huge)\s*\{([^{}]*)\}"
)
_TEX_SIMPLE_CMD_RE = re.compile(r"\\[A-Za-z@]+\*?(?:\[[^\]]*\])?")
_SKILL_SPLIT_RE = re.compile(r"[,|;/•·]+")


@dataclass
class PdfExtractionResult:
    """Result of validating and extracting metadata/text/links from an original PDF."""

    page_count: int
    is_scanned_suspect: bool
    extraction_status: str  # completed | scanned_manual_review | failed
    extraction_error: str | None
    pdf_metadata: dict[str, Any]
    pages_text: list[str]
    full_text: str
    detected_sections: list[str]
    hyperlinks: list[str]
    warnings: list[str] = field(default_factory=list)
    preview_rel_paths: list[str] = field(default_factory=list)


@dataclass
class TexExtractionResult:
    """Result of static, non-executing inspection of an original LaTeX source file."""

    document_class: str | None
    document_class_options: str | None
    packages: list[dict[str, str | None]]
    layout_configs: list[str]
    custom_commands: list[str]
    sections: list[dict[str, Any]]
    plain_text: str
    hyperlinks: list[str]
    line_count: int
    security_warnings: list[str] = field(default_factory=list)


@dataclass
class ExtractedFactDraft:
    """Candidate fact extracted deterministically for user review before promotion."""

    fact_type: str
    source_kind: str
    page_number: int | None
    section_name: str | None
    label: str
    fact_payload: dict[str, Any]
    source_excerpt: str | None
    confidence: str = "medium"


def _normalize_url_list(urls: list[str]) -> list[str]:
    seen: set[str] = set()
    cleaned: list[str] = []
    for raw in urls:
        u = raw.strip().rstrip(".,;:")
        try:
            parsed = urlparse(u)
        except ValueError:
            continue
        if parsed.scheme.lower() in {"http", "https"} and parsed.netloc:
            if u not in seen:
                seen.add(u)
                cleaned.append(u)
    return cleaned


def find_poppler_binary(binary_name: str, *, poppler_bin_dir: Path | None = None) -> str | None:
    """Locate a Poppler CLI binary cleanly (PATH or verified E:\\Win_Softwares install)."""
    found = shutil.which(binary_name)
    if found:
        return found
    candidates: list[Path] = []
    if poppler_bin_dir is not None:
        candidates.append(poppler_bin_dir / f"{binary_name}.exe")
        candidates.append(poppler_bin_dir / binary_name)
    win_soft = Path(r"E:\Win_Softwares")
    if win_soft.is_dir():
        for entry in sorted(win_soft.glob("poppler*"), reverse=True):
            candidates.append(entry / "Library" / "bin" / f"{binary_name}.exe")
            candidates.append(entry / "bin" / f"{binary_name}.exe")
    for cand in candidates:
        if cand.is_file():
            return str(cand)
    return None


def _run_pdftotext_fallback(pdf_path: Path, *, poppler_bin_dir: Path | None = None) -> str | None:
    exe = find_poppler_binary("pdftotext", poppler_bin_dir=poppler_bin_dir)
    if not exe or not pdf_path.is_file():
        return None
    try:
        proc = subprocess.run(
            [exe, "-layout", str(pdf_path), "-"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            shell=False,
        )
        if proc.returncode == 0:
            return proc.stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return None


def render_pdf_previews(
    pdf_path: Path,
    out_dir: Path,
    *,
    max_pages: int = 8,
    poppler_bin_dir: Path | None = None,
) -> tuple[list[Path], str]:
    """Render visual PNG preview pages using Poppler pdftoppm (never installing external tools)."""
    exe = find_poppler_binary("pdftoppm", poppler_bin_dir=poppler_bin_dir)
    if not exe:
        return [], "pdftoppm_unavailable"
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("page*.png"):
        old.unlink(missing_ok=True)
    prefix = out_dir / "rawpage"
    try:
        proc = subprocess.run(
            [exe, "-png", "-r", "120", "-f", "1", "-l", str(max_pages), str(pdf_path), str(prefix)],
            capture_output=True,
            text=True,
            timeout=25,
            shell=False,
        )
        if proc.returncode != 0:
            return [], f"pdftoppm_error: {(proc.stderr or '').strip()[:200]}"
    except (OSError, subprocess.SubprocessError) as exc:
        return [], f"pdftoppm_error: {exc}"

    rendered: list[Path] = []
    raw_files = sorted(out_dir.glob("rawpage-*.png"))
    for idx, src in enumerate(raw_files, start=1):
        target = out_dir / f"page_{idx}.png"
        os.replace(src, target)
        rendered.append(target)
    return rendered, ("rendered" if rendered else "no_pages_rendered")


def _classify_heading_line(line: str) -> str | None:
    stripped = re.sub(r"^[\s•·\-*#]+|[:\s]+$", "", line.strip()).lower()
    if not stripped or len(stripped) > 45:
        return None
    for canonical, aliases in _SECTION_ALIASES:
        if stripped in aliases:
            return canonical
    return None


def _detect_sections_from_text(text: str) -> list[str]:
    sections: list[str] = []
    seen: set[str] = set()
    for line in text.splitlines():
        cat = _classify_heading_line(line)
        if cat and cat not in seen:
            seen.add(cat)
            sections.append(cat)
    return sections


def inspect_pdf_bytes(
    pdf_bytes: bytes,
    *,
    saved_pdf_path: Path | None = None,
    poppler_bin_dir: Path | None = None,
) -> PdfExtractionResult:
    """Validate %PDF- signature and deterministically extract pages, metadata, text & links."""
    if not pdf_bytes or not pdf_bytes.lstrip()[:16].startswith(b"%PDF-"):
        raise ValueError("Uploaded file is not a valid PDF (missing %PDF- header).")

    warnings: list[str] = []
    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
    except PdfReadError as exc:
        raise ValueError(f"Malformed or unreadable PDF document: {exc}") from exc

    if reader.is_encrypted:
        try:
            decrypted = reader.decrypt("")
        except Exception:  # noqa: BLE001
            decrypted = 0
        if not decrypted:
            return PdfExtractionResult(
                page_count=0,
                is_scanned_suspect=True,
                extraction_status="scanned_manual_review",
                extraction_error="PDF is password-protected; manual review required.",
                pdf_metadata={"encrypted": True},
                pages_text=[],
                full_text="",
                detected_sections=[],
                hyperlinks=[],
                warnings=["Encrypted PDF cannot be extracted automatically; manual review required."],
            )

    page_count = len(reader.pages)
    raw_meta = reader.metadata or {}
    meta_dict: dict[str, Any] = {
        key.lstrip("/"): str(val)
        for key, val in raw_meta.items()
        if isinstance(key, str) and val is not None
    }
    meta_dict["page_count"] = page_count

    pages_text: list[str] = []
    links: list[str] = []
    for page in reader.pages:
        try:
            txt = page.extract_text() or ""
        except Exception:  # noqa: BLE001
            txt = ""
        pages_text.append(txt.strip())

        annots = page.get("/Annots")
        if annots:
            try:
                for annot_ref in annots:
                    annot = annot_ref.get_object()
                    action = annot.get("/A")
                    if action and "/URI" in action:
                        links.append(str(action["/URI"]))
            except Exception:  # noqa: BLE001
                pass

    full_text = "\n\n".join(p for p in pages_text if p).strip()

    # Fallback to Poppler pdftotext ONLY if pypdf got empty text (helps tricky font encodings without OCR)
    if len(re.sub(r"\W+", "", full_text)) < 25 and saved_pdf_path is not None:
        pop_text = _run_pdftotext_fallback(saved_pdf_path, poppler_bin_dir=poppler_bin_dir)
        if pop_text and len(re.sub(r"\W+", "", pop_text)) > len(re.sub(r"\W+", "", full_text)):
            full_text = pop_text.strip()
            pages_text = [seg.strip() for seg in pop_text.split("\x0c") if seg.strip()] or [full_text]

    links.extend(_URL_RE.findall(full_text))
    hyperlinks = _normalize_url_list(links)

    alnum_count = len(re.sub(r"[^A-Za-z0-9]+", "", full_text))
    is_scanned = alnum_count < 35 or (page_count >= 1 and alnum_count / max(1, page_count) < 25)

    if is_scanned:
        warnings.append(
            "No sufficient extractable text layer detected (likely scanned/image PDF). Flagged for manual review; no OCR fabricated."
        )
        return PdfExtractionResult(
            page_count=page_count,
            is_scanned_suspect=True,
            extraction_status="scanned_manual_review",
            extraction_error=None,
            pdf_metadata=meta_dict,
            pages_text=pages_text,
            full_text=full_text,
            detected_sections=[],
            hyperlinks=hyperlinks,
            warnings=warnings,
        )

    detected_sections = _detect_sections_from_text(full_text)
    return PdfExtractionResult(
        page_count=page_count,
        is_scanned_suspect=False,
        extraction_status="completed",
        extraction_error=None,
        pdf_metadata=meta_dict,
        pages_text=pages_text,
        full_text=full_text,
        detected_sections=detected_sections,
        hyperlinks=hyperlinks,
        warnings=warnings,
    )


def _strip_tex_to_plain(tex_text: str) -> str:
    """Safely convert static LaTeX lines to readable plain text without executing TeX."""
    lines_out: list[str] = []
    in_body = "\\begin{document}" not in tex_text
    for raw_line in tex_text.splitlines():
        if "\\begin{document}" in raw_line:
            in_body = True
            continue
        if "\\end{document}" in raw_line:
            break
        if not in_body:
            continue
        cleaned = _TEX_COMMENT_RE.sub("", raw_line).strip()
        if not cleaned:
            continue
        cleaned = _HREF_RE.sub(lambda m: f"{m.group('label')} ({m.group('url')})".strip(), cleaned)
        cleaned = _URL_CMD_RE.sub(lambda m: m.group("url"), cleaned)
        # Iteratively unwrap formatting commands cleanly
        for _ in range(4):
            updated = _TEX_CMD_WITH_ARG_RE.sub(r"\1", cleaned)
            if updated == cleaned:
                break
            cleaned = updated
        cleaned = _TEX_SIMPLE_CMD_RE.sub(" ", cleaned)
        cleaned = cleaned.replace("{", " ").replace("}", " ").replace("\\\\", " ").replace("&", " ")
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        if cleaned:
            lines_out.append(cleaned)
    return "\n".join(lines_out)


def inspect_tex_bytes(tex_bytes: bytes) -> TexExtractionResult:
    """Validate and statically inspect uploaded .tex source (strictly non-executing)."""
    if not tex_bytes or b"\x00" in tex_bytes:
        raise ValueError("Uploaded .tex file is empty or contains null bytes.")
    try:
        tex_text = tex_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            tex_text = tex_bytes.decode("latin-1")
        except UnicodeDecodeError as exc:
            raise ValueError(f"Uploaded .tex file cannot be decoded as text: {exc}") from exc

    if not any(tok in tex_text for tok in ("\\documentclass", "\\begin{document}", "\\section", "\\item")):
        raise ValueError("Uploaded .tex file does not appear to contain valid LaTeX commands.")

    security_warnings = [
        desc for desc, pat in _TEX_DANGER_PATTERNS if pat.search(tex_text)
    ]

    doc_match = _DOC_CLASS_RE.search(tex_text)
    doc_cls = doc_match.group("cls").strip() if doc_match else None
    doc_opts = doc_match.group("opts").strip() if doc_match and doc_match.group("opts") else None

    packages: list[dict[str, str | None]] = []
    for m in _USE_PKG_RE.finditer(tex_text):
        opts = m.group("opts").strip() if m.group("opts") else None
        for pkg in m.group("pkgs").split(","):
            name = pkg.strip()
            if name:
                packages.append({"name": name, "options": opts})

    layout_configs = [m.group("cfg").strip() for m in _GEOMETRY_RE.finditer(tex_text)]
    if doc_opts:
        layout_configs.insert(0, f"documentclass: {doc_opts}")

    custom_cmds = sorted({f"\\{m.group(1)}" for m in _CUSTOM_CMD_RE.finditer(tex_text)})

    sections: list[dict[str, Any]] = []
    lines = tex_text.splitlines()
    for line_no, ln in enumerate(lines, start=1):
        for m in _SECTION_CMD_RE.finditer(ln):
            title = re.sub(r"\\[A-Za-z]+\*?|[{}\\]", "", m.group("title")).strip()
            if title:
                canonical = _classify_heading_line(title) or "other"
                sections.append({"title": title, "canonical": canonical, "line": line_no})

    raw_urls = [m.group("url") for m in _HREF_RE.finditer(tex_text)]
    raw_urls.extend(m.group("url") for m in _URL_CMD_RE.finditer(tex_text))
    raw_urls.extend(_URL_RE.findall(tex_text))
    hyperlinks = _normalize_url_list(raw_urls)

    plain_text = _strip_tex_to_plain(tex_text)
    return TexExtractionResult(
        document_class=doc_cls,
        document_class_options=doc_opts,
        packages=packages,
        layout_configs=layout_configs,
        custom_commands=custom_cmds,
        sections=sections,
        plain_text=plain_text,
        hyperlinks=hyperlinks,
        line_count=len(lines),
        security_warnings=security_warnings,
    )


def compare_pdf_and_tex(
    pdf_text: str,
    pdf_sections: list[str],
    pdf_links: list[str],
    tex_result: TexExtractionResult,
) -> tuple[str, dict[str, Any]]:
    """Compare extracted PDF text/sections/links against static .tex content honestly."""
    norm = lambda s: set(re.findall(r"[a-z0-9]{3,}", s.lower()))
    pdf_tokens = norm(pdf_text)
    tex_tokens = norm(tex_result.plain_text)

    if not pdf_tokens or not tex_tokens:
        return (
            "discrepancies_found",
            {
                "status": "discrepancies_found",
                "reason": "One side lacks extractable readable text (for example a scanned PDF).",
                "token_jaccard": 0.0,
                "tex_in_pdf_recall": 0.0,
                "pdf_sections": pdf_sections,
                "tex_sections": [s["canonical"] for s in tex_result.sections],
                "visual_comparison_note": "Textual comparison only; visual typography match cannot be claimed automatically.",
            },
        )

    shared = pdf_tokens & tex_tokens
    union = pdf_tokens | tex_tokens
    jaccard = round(len(shared) / max(1, len(union)), 3)
    tex_recall = round(len(shared) / max(1, len(tex_tokens)), 3)

    tex_secs = {s["canonical"] for s in tex_result.sections if s["canonical"] != "other"}
    pdf_secs = set(pdf_sections)
    missing_in_pdf_sections = sorted(tex_secs - pdf_secs)
    missing_in_tex_sections = sorted(pdf_secs - tex_secs)

    pdf_link_set = {u.rstrip("/") for u in pdf_links}
    tex_link_set = {u.rstrip("/") for u in tex_result.hyperlinks}
    missing_links_in_pdf = sorted(tex_link_set - pdf_link_set)[:15]
    missing_links_in_tex = sorted(pdf_link_set - tex_link_set)[:15]

    only_in_pdf_tokens = sorted(pdf_tokens - tex_tokens)[:20]
    only_in_tex_tokens = sorted(tex_tokens - pdf_tokens)[:20]

    if tex_recall >= 0.78 and not missing_in_pdf_sections and not missing_in_tex_sections:
        status = "consistent"
    elif tex_recall >= 0.55:
        status = "minor_differences"
    else:
        status = "discrepancies_found"

    report = {
        "status": status,
        "token_jaccard": jaccard,
        "tex_in_pdf_recall": tex_recall,
        "pdf_token_count": len(pdf_tokens),
        "tex_token_count": len(tex_tokens),
        "pdf_sections": sorted(pdf_secs),
        "tex_sections": sorted(tex_secs),
        "missing_in_pdf_sections": missing_in_pdf_sections,
        "missing_in_tex_sections": missing_in_tex_sections,
        "missing_links_in_pdf": missing_links_in_pdf,
        "missing_links_in_tex": missing_links_in_tex,
        "sample_tokens_only_in_pdf": only_in_pdf_tokens,
        "sample_tokens_only_in_tex": only_in_tex_tokens,
        "visual_comparison_note": (
            "Textual comparison only; formatting differences are expected between LaTeX source and PDF "
            "extraction. Visual equivalence requires inspecting the rendered Preview PNGs."
        ),
    }
    return status, report


def extract_candidate_facts(
    *,
    source_kind: str,
    pages_text: list[str],
    hyperlinks: list[str],
) -> list[ExtractedFactDraft]:
    """Deterministically extract traceable resume facts without inventing dates, metrics, or skills."""
    facts: list[ExtractedFactDraft] = []
    seen_keys: set[tuple[str, str]] = set()

    def _add(
        fact_type: str,
        page_num: int | None,
        section: str | None,
        label: str,
        payload: dict[str, Any],
        excerpt: str | None,
        confidence: str = "medium",
    ) -> None:
        clean_label = re.sub(r"\s+", " ", label).strip()[:200]
        if not clean_label or len(clean_label) < 2:
            return
        dedup_k = (fact_type, clean_label.lower())
        if dedup_k in seen_keys:
            return
        seen_keys.add(dedup_k)
        facts.append(
            ExtractedFactDraft(
                fact_type=fact_type,
                source_kind=source_kind,
                page_number=page_num,
                section_name=section,
                label=clean_label,
                fact_payload=payload,
                source_excerpt=excerpt[:400] if excerpt else None,
                confidence=confidence,
            )
        )

    for url in hyperlinks:
        low = url.lower()
        if "github.com/" in low or "linkedin.com/" in low or "http" in low:
            kind = "github" if "github.com/" in low else "linkedin" if "linkedin.com/" in low else "portfolio"
            _add(
                "portfolio_link",
                1,
                "header",
                url,
                {"url": url, "link_kind": kind},
                url,
                "high",
            )

    for page_idx, page_txt in enumerate(pages_text, start=1):
        current_section = "general"
        for raw_line in page_txt.splitlines():
            line = re.sub(r"\s+", " ", raw_line).strip()
            if not line:
                continue
            heading = _classify_heading_line(line)
            if heading is not None:
                current_section = heading
                continue

            if current_section == "skills":
                content = line.split(":", 1)[-1] if ":" in line else line
                for tok in _SKILL_SPLIT_RE.split(content):
                    skill_clean = re.sub(r"^[\s•\-*]+", "", tok).strip()
                    if 2 <= len(skill_clean) <= 45 and not _YEAR_RE.fullmatch(skill_clean):
                        _add(
                            "skill",
                            page_idx,
                            "skills",
                            skill_clean,
                            {"display_name": skill_clean},
                            line,
                            "high",
                        )
            elif current_section == "education":
                deg_m = _DEGREE_RE.search(line)
                cgpa_m = _CGPA_RE.search(line)
                years = _YEAR_RE.findall(line)
                if deg_m or cgpa_m or len(years) >= 1:
                    payload: dict[str, Any] = {"raw_line": line}
                    if deg_m:
                        payload["degree"] = deg_m.group(1)
                    if cgpa_m:
                        try:
                            payload["score_value"] = float(cgpa_m.group(1))
                            if cgpa_m.group(2):
                                payload["score_scale"] = float(cgpa_m.group(2))
                        except ValueError:
                            pass
                    if years:
                        payload["years_mentioned"] = [int(y) for y in years[:2]]
                    _add("education", page_idx, "education", line, payload, line, "medium")
            elif current_section in {"projects", "internship", "experience", "certification", "award", "achievement"}:
                ftype = "project" if current_section == "projects" else current_section
                cleaned_item = re.sub(r"^[•·\-*]+\s*", "", line).strip()
                if len(cleaned_item) >= 6:
                    _add(
                        ftype,
                        page_idx,
                        current_section,
                        cleaned_item,
                        {"summary_line": cleaned_item},
                        line,
                        "medium",
                    )

    return facts
