"""P7.03 Format-Preserving, Evidence-Backed LaTeX Tailoring Engine & Version Manager."""

from __future__ import annotations

from dataclasses import dataclass
import difflib
import hashlib
import json
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
from typing import Any, Callable, Literal
import uuid

import httpx

from app.core.config import Settings
from app.core.exceptions import BadRequestError, NotFoundError
from app.core.helpers import clean_optional_str, decode_json_list, utc_now_iso
from app.db import DatabaseManager
from app.schemas.latex_compiler import LatexCompilerRunResponse
from app.schemas.resume_tailoring import (
    CompileTailoredVersionRequest,
    GenerateTailorDraftRequest,
    ParsedLatexSpanResponse,
    ResumeTailorChangeResponse,
    ResumeTailorRunResponse,
    ResumeTailoredVersionResponse,
    ResumeTailoringWorkspaceResponse,
    ReviewTailorChangeRequest,
    SpanKind,
)
from app.services import latex_compiler_service, resume_intelligence_service, resume_version_service
from app.services.agents.execution_context import wrap_untrusted_content
from app.services.agents.providers.base import AIGenerationRequest, ProviderExecutionError
from app.services.agents.providers.ollama import OllamaProvider
from app.services.vault import WorkspaceVaultManager, slugify_company_name

_FORBIDDEN_TAILOR_TEX_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (r"\write18", re.compile(r"\\(?:immediate\s*)?\\?write18\b", re.I)),
    ("shell-escape", re.compile(r"--?shell-escape\b", re.I)),
    (r"\openout", re.compile(r"\\openout\b", re.I)),
    (r"\openin", re.compile(r"\\openin\b", re.I)),
    ("unsafe include", re.compile(r"\\(?:input|include)\s*\{[^}]*(?:\.\.|^[A-Za-z]:|^/)", re.I)),
    (r"\catcode", re.compile(r"\\catcode\b", re.I)),
)

_BEGIN_DOC_RE = re.compile(r"\\begin\{document\}")
_END_DOC_RE = re.compile(r"\\end\{document\}")
_SECTION_CMD_RE = re.compile(r"\\(?:section|subsection)\*?\s*\{")
_RESUME_ITEM_CMD_RE = re.compile(r"\\resumeItem\s*\{")
_SKILL_BOLD_COLON_RE = re.compile(r"\\textbf\s*\{([^{}]{2,40})\}\s*\{?\s*:\s*")
_PLAIN_ITEM_RE = re.compile(r"(?m)^[ \t]*\\item(?!\[)[ \t]+")
_UNSAFE_LAYOUT_STRUCT_RE = re.compile(
    r"\\(?:cventry|resumeSubheading|begin\{tabular|begin\{minipage|fontsize|geometry|vspace|hspace|usepackage|documentclass|newcommand|renewcommand)"
)
_COMPANION_COPY_EXTENSIONS = frozenset({".cls", ".sty", ".bib", ".bst", ".png", ".jpg", ".jpeg"})


@dataclass(frozen=True)
class ParsedSpan:
    span_id: str
    section_name: str
    span_kind: SpanKind
    start_offset: int
    end_offset: int
    original_text: str


@dataclass(frozen=True)
class ParsedLatexStructure:
    begin_doc_end: int
    end_doc_start: int
    preamble: str
    preamble_sha256: str
    footer: str
    sections: list[str]
    spans: list[ParsedSpan]
    unparseable_blocks_count: int
    warnings: list[str]


def _is_commented_out(text: str, pos: int) -> bool:
    """Return True if offset pos falls after an unescaped % comment on its line."""
    line_start = text.rfind("\n", 0, pos) + 1
    segment = text[line_start:pos]
    idx = 0
    while idx < len(segment):
        ch = segment[idx]
        if ch == "\\":
            idx += 2
            continue
        if ch == "%":
            return True
        idx += 1
    return False


def _find_matching_brace(text: str, open_idx: int) -> int | None:
    """Find matching closing '}' for brace at open_idx handling nested braces, escapes & % comments."""
    if open_idx < 0 or open_idx >= len(text) or text[open_idx] != "{":
        return None
    depth = 1
    i = open_idx + 1
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "%":
            nl = text.find("\n", i)
            i = nl + 1 if nl != -1 else n
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return None


def _check_balanced_braces(text: str) -> bool:
    depth = 0
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "%":
            nl = text.find("\n", i)
            i = nl + 1 if nl != -1 else n
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return False
        i += 1
    return depth == 0


def validate_safe_latex_snippet(snippet: str) -> None:
    """Reject unsafe TeX primitives, path traversal, or unbalanced braces in tailored edits."""
    if "\x00" in snippet:
        raise BadRequestError("LaTeX edit cannot contain null bytes.")
    for label, pat in _FORBIDDEN_TAILOR_TEX_PATTERNS:
        if pat.search(snippet):
            raise BadRequestError(f"Blocked forbidden LaTeX primitive '{label}' in edit.")
    if not _check_balanced_braces(snippet):
        raise BadRequestError(
            "LaTeX edit has unbalanced curly braces '{' / '}' and cannot be safely compiled."
        )


def _escape_latex_plain(text: str) -> str:
    """Escape special LaTeX characters cleanly when inserting plain skill or project text."""
    repl = text
    repl = repl.replace("\\", "\\textbackslash ")
    for ch, esc in (("&", r"\&"), ("%", r"\%"), ("$", r"\$"), ("#", r"\#"), ("_", r"\_")):
        repl = repl.replace(ch, esc)
    return repl


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parse_latex_template_spans(tex_text: str) -> ParsedLatexStructure:
    """Safely isolate LaTeX preamble and extract editable content spans preserving template commands."""
    begin_match = None
    for m in _BEGIN_DOC_RE.finditer(tex_text):
        if not _is_commented_out(tex_text, m.start()):
            begin_match = m
            break
    if begin_match is None:
        raise BadRequestError("Baseline .tex file is missing \\begin{document}; cannot tailor safely.")

    end_match = None
    for m in _END_DOC_RE.finditer(tex_text, begin_match.end()):
        if not _is_commented_out(tex_text, m.start()):
            end_match = m
            break
    if end_match is None:
        raise BadRequestError("Baseline .tex file is missing \\end{document}; cannot tailor safely.")

    begin_end = begin_match.end()
    end_start = end_match.start()
    preamble = tex_text[:begin_end]
    footer = tex_text[end_start:]
    preamble_sha = _sha256_text(preamble)
    body = tex_text[begin_end:end_start]
    warnings: list[str] = []

    if not _check_balanced_braces(body):
        warnings.append(
            "Baseline document body contains unbalanced braces; structural edits restricted for safety."
        )

    # Identify all top-level/nested section markers inside body
    section_markers: list[tuple[int, int, str]] = []
    for sm in _SECTION_CMD_RE.finditer(body):
        if _is_commented_out(body, sm.start()):
            continue
        close_idx = _find_matching_brace(body, sm.end() - 1)
        if close_idx is not None:
            sec_title = re.sub(r"\\[a-zA-Z]+\s*", "", body[sm.end() : close_idx]).strip()
            section_markers.append((sm.start(), close_idx + 1, sec_title or "Section"))

    def _section_at(offset: int) -> str:
        current = "Header / Summary"
        for s_start, _, s_title in section_markers:
            if s_start <= offset:
                current = s_title
            else:
                break
        return current

    spans: list[ParsedSpan] = []
    occupied_ranges: list[tuple[int, int]] = []
    unparseable_count = 0

    def _overlaps(a: int, b: int) -> bool:
        return any(not (b <= oa or a >= ob) for oa, ob in occupied_ranges)

    # 1. Extract skill lines of form \textbf{Category}{: item1, item2, ...}
    for km in _SKILL_BOLD_COLON_RE.finditer(body):
        if _is_commented_out(body, km.start()):
            continue
        sec_name = _section_at(km.start())
        sec_low = sec_name.lower()
        if not any(tok in sec_low for tok in ("skill", "tech", "competenc", "stack")):
            continue
        # Scan backward slightly to see if wrapped in a single brace `{: ...}`
        prefix_brace = km.string.rfind("{", max(0, km.start() - 2), km.end())
        val_start = begin_end + km.end()
        # Locate enclosing brace of `\textbf{Category}{: ...}` or end of line / `\\`
        line_nl = body.find("\n", km.end())
        brace_before = body.rfind("{", km.start(), km.end())
        if brace_before != -1 and body[brace_before] == "{":
            close_idx = _find_matching_brace(body, brace_before)
            if close_idx is not None and close_idx >= km.end():
                raw_inner = body[km.end() : close_idx]
                if not _UNSAFE_LAYOUT_STRUCT_RE.search(raw_inner) and raw_inner.strip():
                    a = val_start
                    b = begin_end + close_idx
                    if not _overlaps(a, b):
                        occupied_ranges.append((a, b))
                        spans.append(
                            ParsedSpan(
                                span_id=f"skills:cat_{len(spans)}",
                                section_name=sec_name,
                                span_kind="skill_list",
                                start_offset=a,
                                end_offset=b,
                                original_text=tex_text[a:b],
                            )
                        )
                        continue
        # Fallback to end-of-line or `\\`
        line_end = line_nl if line_nl != -1 else len(body)
        line_slice = body[km.end() : line_end]
        stop_idx = line_slice.find("\\\\")
        rel_end = km.end() + (stop_idx if stop_idx != -1 else len(line_slice))
        # Trim trailing single `}` belonging to outer `\resumeItem{...}` or `\item`
        chunk = body[km.end() : rel_end]
        if chunk.count("}") > chunk.count("{"):
            rel_end = km.end() + chunk.rfind("}")
        a = begin_end + km.end()
        b = begin_end + rel_end
        if b > a and tex_text[a:b].strip() and not _overlaps(a, b):
            if not _UNSAFE_LAYOUT_STRUCT_RE.search(tex_text[a:b]):
                occupied_ranges.append((a, b))
                spans.append(
                    ParsedSpan(
                        span_id=f"skills:cat_{len(spans)}",
                        section_name=sec_name,
                        span_kind="skill_list",
                        start_offset=a,
                        end_offset=b,
                        original_text=tex_text[a:b],
                    )
                )

    # 2. Extract \resumeItem{...} balanced interior spans cleanly
    for rm in _RESUME_ITEM_CMD_RE.finditer(body):
        if _is_commented_out(body, rm.start()):
            continue
        open_idx = rm.end() - 1
        close_idx = _find_matching_brace(body, open_idx)
        if close_idx is None:
            unparseable_count += 1
            continue
        a = begin_end + open_idx + 1
        b = begin_end + close_idx
        inner = tex_text[a:b]
        if _overlaps(a, b):
            continue
        if _UNSAFE_LAYOUT_STRUCT_RE.search(inner):
            unparseable_count += 1
            continue
        if inner.strip():
            sec_name = _section_at(rm.start())
            kind: SpanKind = (
                "project_highlight" if "project" in sec_name.lower() else "bullet_text"
            )
            occupied_ranges.append((a, b))
            spans.append(
                ParsedSpan(
                    span_id=f"item_{len(spans)}",
                    section_name=sec_name,
                    span_kind=kind,
                    start_offset=a,
                    end_offset=b,
                    original_text=inner,
                )
            )

    # 3. Extract standard \item ... lines outside \resumeItem
    item_matches = [
        m for m in _PLAIN_ITEM_RE.finditer(body) if not _is_commented_out(body, m.start())
    ]
    for idx, im in enumerate(item_matches):
        a_body = im.end()
        # Look ahead until next \item, \end{itemize}, \end{enumerate}, or section header
        next_stops = [len(body)]
        if idx + 1 < len(item_matches):
            next_stops.append(item_matches[idx + 1].start())
        for stop_re in (r"\\end\{(?:itemize|enumerate|list)\}", r"\\section", r"\\resumeSubHeadingListEnd"):
            sm = re.search(stop_re, body[a_body:])
            if sm is not None:
                next_stops.append(a_body + sm.start())
        b_body = min(next_stops)
        # Trim trailing whitespace/newline cleanly outside editable range
        raw_chunk = body[a_body:b_body].rstrip()
        if not raw_chunk:
            continue
        a = begin_end + a_body
        b = begin_end + a_body + len(raw_chunk)
        if _overlaps(a, b):
            continue
        if _UNSAFE_LAYOUT_STRUCT_RE.search(raw_chunk) or not _check_balanced_braces(raw_chunk):
            unparseable_count += 1
            continue
        sec_name = _section_at(im.start())
        if any(tok in sec_name.lower() for tok in ("skill", "tech")):
            continue
        kind = "project_highlight" if "project" in sec_name.lower() else "bullet_text"
        occupied_ranges.append((a, b))
        spans.append(
            ParsedSpan(
                span_id=f"bullet_{len(spans)}",
                section_name=sec_name,
                span_kind=kind,
                start_offset=a,
                end_offset=b,
                original_text=tex_text[a:b],
            )
        )

    # 4. Count any complex structural blocks in body so user sees transparent coverage warnings
    unparseable_count += len(
        re.findall(r"\\begin\{(?:tabular\*?|minipage|multicols)\}", body)
    )
    if unparseable_count > 0:
        warnings.append(
            f"{unparseable_count} complex/layout LaTeX block(s) left completely untouched to protect formatting."
        )

    spans.sort(key=lambda s: s.start_offset)
    return ParsedLatexStructure(
        begin_doc_end=begin_end,
        end_doc_start=end_start,
        preamble=preamble,
        preamble_sha256=preamble_sha,
        footer=footer,
        sections=[s_title for _, _, s_title in section_markers],
        spans=spans,
        unparseable_blocks_count=unparseable_count,
        warnings=warnings,
    )


def _strip_tex_for_matching(tex_snippet: str) -> str:
    """Produce a plain lowercase view of a LaTeX span strictly for keyword matching (never overwriting span)."""
    cleaned = re.sub(r"\\textbf\{([^{}]*)\}", r"\1", tex_snippet)
    cleaned = re.sub(r"\\textit\{([^{}]*)\}", r"\1", cleaned)
    cleaned = re.sub(r"\\[a-zA-Z]+\s*", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _extract_numeric_tokens(text: str) -> set[str]:
    """Capture explicit numeric metrics/dates so AI proposals cannot hallucinate ungrounded numbers."""
    return set(re.findall(r"\b\d+(?:\.\d+)?%?\b", text))


def _apply_changes_safely(
    original_tex: str,
    structure: ParsedLatexStructure,
    changes: list[tuple[int, int, str]],
) -> str:
    """Apply non-overlapping (start, end, replacement) tuples preserving exact preamble & footer."""
    sorted_changes = sorted(changes, key=lambda c: c[0])
    last_end = structure.begin_doc_end
    for start, end, repl in sorted_changes:
        if start < structure.begin_doc_end or end > structure.end_doc_start:
            raise BadRequestError("Tailored span escapes document body boundary; preamble is locked.")
        if start < last_end:
            raise BadRequestError("Overlapping LaTeX edits detected.")
        validate_safe_latex_snippet(repl)
        last_end = end

    result = original_tex
    for start, end, repl in reversed(sorted_changes):
        result = result[:start] + repl + result[end:]

    if result[: structure.begin_doc_end] != structure.preamble:
        raise BadRequestError("Template invariant violation: LaTeX preamble modified unexpectedly.")
    if not result.endswith(structure.footer):
        raise BadRequestError("Template invariant violation: \\end{document} footer modified unexpectedly.")
    return result


def _compute_unified_diff(original_tex: str, modified_tex: str, filename: str = "resume.tex") -> str:
    return "".join(
        difflib.unified_diff(
            original_tex.splitlines(keepends=True),
            modified_tex.splitlines(keepends=True),
            fromfile=f"a/{filename} (baseline)",
            tofile=f"b/{filename} (tailored)",
            n=3,
        )
    )


def _locate_active_baseline(
    conn: sqlite3.Connection, vault: WorkspaceVaultManager
) -> tuple[sqlite3.Row | None, sqlite3.Row | None, sqlite3.Row | None, Path | None]:
    """Locate active/latest baseline .tex document, .pdf document, and pair without mutating files."""
    pair = conn.execute(
        "SELECT * FROM resume_document_pairs ORDER BY is_active DESC, version_number DESC, id DESC LIMIT 1;"
    ).fetchone()
    tex_doc = None
    pdf_doc = None
    if pair is not None:
        if pair["tex_doc_id"] is not None:
            tex_doc = conn.execute(
                "SELECT * FROM resume_documents WHERE id = ?;", (pair["tex_doc_id"],)
            ).fetchone()
        if pair["pdf_doc_id"] is not None:
            pdf_doc = conn.execute(
                "SELECT * FROM resume_documents WHERE id = ?;", (pair["pdf_doc_id"],)
            ).fetchone()
    if tex_doc is None:
        tex_doc = conn.execute(
            "SELECT * FROM resume_documents WHERE file_kind = 'tex' ORDER BY version_number DESC, id DESC LIMIT 1;"
        ).fetchone()
    if pdf_doc is None:
        pdf_doc = conn.execute(
            "SELECT * FROM resume_documents WHERE file_kind = 'pdf' ORDER BY version_number DESC, id DESC LIMIT 1;"
        ).fetchone()

    tex_path = None
    if tex_doc is not None:
        cand = vault.resolve_safe_path(tex_doc["stored_rel_path"])
        if cand.is_file():
            tex_path = cand
    return pair, tex_doc, pdf_doc, tex_path


def _generate_deterministic_proposals(
    conn: sqlite3.Connection,
    job_id: int,
    structure: ParsedLatexStructure,
    max_changes: int,
) -> list[dict[str, Any]]:
    """Build strictly verified, evidence-backed change proposals inside editable LaTeX spans."""
    # Query requirements & mappings directly inside active connection cleanly!
    req_rows = conn.execute(
        """
        SELECT
            jr.id AS req_id,
            jr.category_group,
            jr.subcategory,
            jr.classification AS req_priority,
            jr.normalized_key,
            jr.display_label,
            m.id AS map_id,
            m.source_type,
            m.source_ref_id,
            m.source_title,
            m.supporting_excerpt,
            m.match_classification,
            m.human_review_status,
            m.proficiency_note,
            m.reason
        FROM job_requirements jr
        JOIN jd_requirement_evidence_maps m
            ON m.requirement_id = jr.id AND m.is_primary = 1
        WHERE jr.job_id = ?
          AND m.human_review_status != 'rejected'
          AND m.match_classification IN ('direct_evidence', 'partial_evidence')
          AND m.source_type != 'none'
        ORDER BY
            CASE jr.classification WHEN 'mandatory' THEN 0 WHEN 'needs_review' THEN 1 ELSE 2 END,
            CASE m.match_classification WHEN 'direct_evidence' THEN 0 ELSE 1 END,
            m.confidence DESC,
            jr.id ASC;
        """,
        (job_id,),
    ).fetchall()

    # Load verified Skills >= L1 (strictly excluding L0!)
    verified_skills = conn.execute(
        "SELECT id, canonical_name, display_name, category, proficiency_level FROM skills WHERE proficiency_level != 'L0';"
    ).fetchall()
    skills_by_norm = {
        resume_intelligence_service._norm_token(str(s["canonical_name"])): s for s in verified_skills
    }

    proposals: list[dict[str, Any]] = []
    used_spans: set[str] = set()

    # Strategy 1: Tailor Skills Matrix lines cleanly (reorder/emphasize verified JD skills already earned!)
    skill_spans = [sp for sp in structure.spans if sp.span_kind == "skill_list"]
    tech_direct_reqs = [
        r for r in req_rows
        if str(r["category_group"]) == "technical"
        and (
            str(r["match_classification"]) == "direct_evidence"
            or str(r["human_review_status"]) in {"confirmed", "edited"}
        )
    ]

    for sp in skill_spans:
        if len(proposals) >= max_changes:
            break
        plain = _strip_tex_for_matching(sp.original_text)
        # Only manipulate simple comma-separated lists
        raw_items = [part.strip() for part in sp.original_text.split(",") if part.strip()]
        if len(raw_items) < 2:
            continue

        # Identify which items in this line align with JD direct requirements, or verified missing JD tech that fits this line's category
        matched_reqs_on_line = [
            r for r in tech_direct_reqs
            if re.search(rf"\b{re.escape(str(r['display_label']).lower())}\b", plain.lower())
        ]
        line_lower = plain.lower()
        reordered = list(raw_items)
        added_notes: list[str] = []
        primary_req = None

        # Partition existing items cleanly so JD-aligned verified skills come first, preserving exact macro formatting on each token
        if matched_reqs_on_line:
            primary_req = matched_reqs_on_line[0]
            jd_tokens = [str(r["display_label"]).lower() for r in matched_reqs_on_line]
            front = [
                item for item in raw_items
                if any(tok in _strip_tex_for_matching(item).lower() for tok in jd_tokens)
            ]
            rest = [item for item in raw_items if item not in front]
            reordered = front + rest

        # Append up to 1 missing verified direct skill ONLY when its category matches line hints (e.g. Framework/Tool/Language/Database)
        for r in tech_direct_reqs:
            norm = resume_intelligence_service._norm_token(str(r["normalized_key"]))
            disp = str(r["display_label"])
            # Skip composite concept phrases on raw tech-token skill lists
            if len(disp.split()) > 2:
                continue
            if re.search(rf"\b{re.escape(disp.lower())}\b", line_lower):
                continue
            sk_row = skills_by_norm.get(norm)
            if sk_row is None and str(r["match_classification"]) != "direct_evidence":
                continue
            cat = str(sk_row["category"]) if sk_row else str(r["subcategory"])
            sec_context = sp.original_text.lower()
            fits_category = (
                (cat == "language" and any(k in line_lower for k in ("python", "java", "c++", "javascript", "typescript", "sql")))
                or (cat in {"framework", "library"} and any(k in line_lower for k in ("django", "flask", "fastapi", "react", "pytorch", "scikit", "pandas", "numpy")))
                or (cat in {"database", "cloud", "tool"} and any(k in line_lower for k in ("docker", "git", "linux", "sqlite", "postgres", "aws", "mysql", "redis")))
                or ("and" in sec_context and len(skill_spans) == 1)
            )
            if fits_category and disp not in reordered:
                reordered.append(_escape_latex_plain(disp))
                added_notes.append(f"added verified {disp} ({r['source_title']})")
                if primary_req is None:
                    primary_req = r
                break

        candidate_text = ", ".join(reordered)
        if candidate_text != sp.original_text and primary_req is not None:
            used_spans.add(sp.span_id)
            rationale_parts = []
            if matched_reqs_on_line:
                rationale_parts.append(
                    "prioritized JD-matched verified skills ("
                    + ", ".join(str(r["display_label"]) for r in matched_reqs_on_line[:3])
                    + ")"
                )
            if added_notes:
                rationale_parts.extend(added_notes)
            proposals.append(
                {
                    "span": sp,
                    "proposed_text": candidate_text,
                    "jd_requirement_id": int(primary_req["req_id"]),
                    "evidence_map_id": int(primary_req["map_id"]),
                    "evidence_source_type": str(primary_req["source_type"]),
                    "evidence_source_ref_id": primary_req["source_ref_id"],
                    "evidence_summary": f"{primary_req['source_title']} — {primary_req['supporting_excerpt'] or primary_req['reason']}",
                    "rationale": "; ".join(rationale_parts).capitalize()
                    + " without changing LaTeX macros or template layout.",
                }
            )

    # Strategy 2: Align bullet_text / project_highlight spans using verified project/code evidence!
    bullet_spans = [
        sp for sp in structure.spans
        if sp.span_kind in {"bullet_text", "project_highlight"} and sp.span_id not in used_spans
    ]
    for sp in bullet_spans:
        if len(proposals) >= max_changes:
            break
        plain = _strip_tex_for_matching(sp.original_text)
        plain_low = plain.lower()
        # Look for an evidence-backed JD concept/requirement whose verified supporting excerpt matches entities ALREADY in this bullet
        matching_r = None
        for r in req_rows:
            if str(r["match_classification"]) != "direct_evidence":
                continue
            disp = str(r["display_label"])
            excerpt = str(r["supporting_excerpt"] or "")
            # If the requirement phrase itself is missing from bullet text, check if the evidence proof explicitly talks about words in this bullet!
            if re.search(rf"\b{re.escape(disp.lower())}\b", plain_low):
                continue
            proof_tokens = [
                w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9.+-]{2,}", excerpt)
                if w.lower() in plain_low and len(w) >= 4
            ]
            # Or if bullet mentions an API/testing/ML keyword backed directly by an analyzed repo
            if len(set(proof_tokens)) >= 1 or (
                str(r["normalized_key"]) == "automated_testing_and_qa"
                and any(k in plain_low for k in ("api", "backend", "service", "pipeline", "classifier"))
                and str(r["source_type"]) == "project_test_evidence"
            ) or (
                str(r["normalized_key"]) == "restful_api_design"
                and any(k in plain_low for k in ("fastapi", "django", "flask", "endpoints", "backend"))
            ):
                matching_r = r
                break

        if matching_r is None:
            continue

        disp = str(matching_r["display_label"])
        # Build a clean, conservative wording clarification ending cleanly before final period
        orig_clean = sp.original_text.rstrip()
        has_period = orig_clean.endswith(".")
        base_body = orig_clean[:-1].rstrip() if has_period else orig_clean

        if str(matching_r["normalized_key"]) == "automated_testing_and_qa":
            addition = f", backed by verified {_escape_latex_plain(str(matching_r['source_title']).split(':')[-1].strip())} tests"
        elif str(matching_r["normalized_key"]) == "restful_api_design":
            addition = " following RESTful API design patterns"
        else:
            addition = f" aligned with {_escape_latex_plain(disp)}"

        # Skip if resulting sentence becomes overly long (>320 chars) so 1-page spacing stays clean
        new_text = f"{base_body}{addition}{'.' if has_period else ''}"
        if len(new_text) > max(320, len(sp.original_text) + 75):
            continue
        if not _check_balanced_braces(new_text):
            continue

        used_spans.add(sp.span_id)
        proposals.append(
            {
                "span": sp,
                "proposed_text": new_text,
                "jd_requirement_id": int(matching_r["req_id"]),
                "evidence_map_id": int(matching_r["map_id"]),
                "evidence_source_type": str(matching_r["source_type"]),
                "evidence_source_ref_id": matching_r["source_ref_id"],
                "evidence_summary": f"{matching_r['source_title']} — {matching_r['supporting_excerpt'] or matching_r['reason']}",
                "rationale": (
                    f"Clarified existing project/experience bullet with verified '{disp}' terminology "
                    f"grounded in {matching_r['source_type']} without inventing metrics or dates."
                ),
            }
        )

    return proposals


def _refine_with_local_ollama_optional(
    *,
    settings: Settings,
    job_row: sqlite3.Row,
    proposals: list[dict[str, Any]],
    ollama_transport: httpx.BaseTransport | None = None,
) -> tuple[list[dict[str, Any]], str, str | None, list[str]]:
    """Optionally refine proposed phrasings strictly using local Ollama, rejecting any hallucinated metrics."""
    if not proposals:
        return proposals, "deterministic", None, []
    try:
        provider = OllamaProvider(settings, transport=ollama_transport)
        prompt_items = [
            {
                "span_id": p["span"].span_id,
                "original_text": p["span"].original_text,
                "deterministic_proposal": p["proposed_text"],
                "evidence_summary": p["evidence_summary"],
            }
            for p in proposals
        ]
        req = AIGenerationRequest(
            task_id="resume_intelligence.tailor_latex_resume",
            system_instruction=(
                "You refine LaTeX resume bullet snippets strictly using facts in evidence_summary and original_text. "
                "NEVER invent metrics, percentages, dates, titles, or unverified skills. "
                "Keep LaTeX braces balanced and avoid unsafe commands. Output JSON {\"rewrites\": [{\"span_id\": ..., \"proposed_text\": ...}]}."
            ),
            prompt=(
                f"Target Role: {job_row['title']} at {job_row['company_name']}\n"
                + wrap_untrusted_content("tailoring_items", json.dumps(prompt_items, ensure_ascii=False))
            ),
            max_output_tokens=700,
        )
        res = provider.generate(req)
        parsed = res.parsed_json or {}
        rewrites = {
            str(r["span_id"]): str(r["proposed_text"])
            for r in (parsed.get("rewrites") or [])
            if isinstance(r, dict) and "span_id" in r and "proposed_text" in r
        }
        updated: list[dict[str, Any]] = []
        notes: list[str] = []
        for p in proposals:
            cand = rewrites.get(p["span"].span_id)
            if not cand:
                updated.append(p)
                continue
            try:
                validate_safe_latex_snippet(cand)
            except BadRequestError as exc:
                notes.append(f"Rejected unsafe Ollama rewrite on {p['span'].span_id}: {exc}")
                updated.append(p)
                continue
            allowed_nums = _extract_numeric_tokens(p["span"].original_text) | _extract_numeric_tokens(p["evidence_summary"])
            new_nums = _extract_numeric_tokens(cand) - allowed_nums
            if new_nums:
                notes.append(
                    f"Rejected Ollama rewrite on {p['span'].span_id} introducing unverified numbers {sorted(new_nums)}."
                )
                updated.append(p)
                continue
            np = dict(p)
            np["proposed_text"] = cand
            np["rationale"] = f"[Ollama local refinement] {p['rationale']}"
            updated.append(np)
        return updated, "ollama", res.model_name, notes
    except (ProviderExecutionError, Exception) as exc:
        return (
            proposals,
            "deterministic",
            None,
            [f"Local Ollama unavailable or returned invalid output; kept deterministic proposals cleanly ({exc})."],
        )


def _row_to_change(row: sqlite3.Row) -> ResumeTailorChangeResponse:
    eff = row["user_edited_text"] if (row["change_status"] == "edited_approved" and row["user_edited_text"]) else row["proposed_text"]
    return ResumeTailorChangeResponse(
        id=int(row["id"]),
        tailor_run_id=int(row["tailor_run_id"]),
        job_id=int(row["job_id"]),
        change_order=int(row["change_order"]),
        span_id=row["span_id"],
        section_name=row["section_name"],
        span_kind=row["span_kind"],
        start_offset=int(row["start_offset"]),
        end_offset=int(row["end_offset"]),
        original_text=row["original_text"],
        proposed_text=row["proposed_text"],
        user_edited_text=row["user_edited_text"],
        effective_text=eff,
        jd_requirement_id=row["jd_requirement_id"],
        evidence_map_id=row["evidence_map_id"],
        evidence_source_type=row["evidence_source_type"],
        evidence_source_ref_id=row["evidence_source_ref_id"],
        evidence_summary=row["evidence_summary"],
        rationale=row["rationale"],
        change_status=row["change_status"],
        reviewer_note=row["reviewer_note"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _row_to_version(
    row: sqlite3.Row,
    conn: sqlite3.Connection | None = None,
    vault: WorkspaceVaultManager | None = None,
) -> ResumeTailoredVersionResponse:
    if conn is not None:
        return resume_version_service.enrich_version_row(conn, row, vault=vault)
    return ResumeTailoredVersionResponse(
        id=int(row["id"]),
        job_id=int(row["job_id"]),
        tailor_run_id=int(row["tailor_run_id"]),
        company_id=row["company_id"],
        version_number=int(row["version_number"]),
        version_folder_rel_path=row["version_folder_rel_path"],
        tailored_tex_rel_path=row["tailored_tex_rel_path"],
        tailored_tex_sha256=row["tailored_tex_sha256"],
        baseline_tex_sha256=row["baseline_tex_sha256"],
        baseline_tex_unmodified=bool(row["baseline_tex_unmodified"]),
        preamble_preserved=bool(row["preamble_preserved"]),
        compiled_pdf_rel_path=row["compiled_pdf_rel_path"],
        compiled_pdf_sha256=row["compiled_pdf_sha256"],
        compiler_run_id=row["compiler_run_id"],
        compile_status=row["compile_status"],
        baseline_page_count=row["baseline_page_count"],
        tailored_page_count=row["tailored_page_count"],
        page_overflow_warning=bool(row["page_overflow_warning"]),
        paper_size=row["paper_size"],
        page_dimensions=row["page_dimensions"],
        preview_rel_paths=decode_json_list(row["preview_rel_paths_json"]),
        diff_patch_rel_path=row["diff_patch_rel_path"],
        change_plan_rel_path=row["change_plan_rel_path"],
        evidence_manifest_rel_path=row["evidence_manifest_rel_path"],
        build_metadata_rel_path=row["build_metadata_rel_path"],
        qa_warnings=decode_json_list(row["qa_warnings_json"]),
        approved_by_user=bool(row["approved_by_user"]),
        created_at=row["created_at"],
    )


def _load_tailor_run_detail_in_conn(
    conn: sqlite3.Connection, run_id: int, vault: WorkspaceVaultManager | None = None
) -> ResumeTailorRunResponse:
    run = conn.execute("SELECT * FROM resume_tailor_runs WHERE id = ?;", (run_id,)).fetchone()
    if run is None:
        raise NotFoundError(f"Resume tailor run {run_id} was not found.")
    change_rows = conn.execute(
        "SELECT * FROM resume_tailor_changes WHERE tailor_run_id = ? ORDER BY change_order ASC, id ASC;",
        (run_id,),
    ).fetchall()
    changes = [_row_to_change(r) for r in change_rows]

    diff_preview = ""
    if run["baseline_tex_doc_id"] is not None and run["tailored_tex_preview"] is not None and vault is not None:
        tex_doc = conn.execute(
            "SELECT * FROM resume_documents WHERE id = ?;", (run["baseline_tex_doc_id"],)
        ).fetchone()
        if tex_doc is not None:
            orig_p = vault.resolve_safe_path(tex_doc["stored_rel_path"])
            if orig_p.is_file():
                diff_preview = _compute_unified_diff(
                    orig_p.read_text(encoding="utf-8", errors="replace"),
                    str(run["tailored_tex_preview"]),
                    tex_doc["original_filename"],
                )

    parsed_struct = {}
    try:
        parsed_struct = json.loads(run["parsed_structure_json"] or "{}")
    except json.JSONDecodeError:
        parsed_struct = {}

    return ResumeTailorRunResponse(
        id=int(run["id"]),
        job_id=int(run["job_id"]),
        company_id=run["company_id"],
        baseline_pair_id=run["baseline_pair_id"],
        baseline_tex_doc_id=run["baseline_tex_doc_id"],
        baseline_pdf_doc_id=run["baseline_pdf_doc_id"],
        baseline_tex_sha256=run["baseline_tex_sha256"],
        agent_run_id=run["agent_run_id"],
        provider=run["provider"],
        model_name=run["model_name"],
        status=run["status"],
        preamble_sha256=run["preamble_sha256"],
        unparseable_blocks_count=int(run["unparseable_blocks_count"]),
        warnings=decode_json_list(run["warnings_json"]),
        parsed_structure=parsed_struct,
        changes=changes,
        unified_diff_preview=diff_preview,
        created_at=run["created_at"],
        updated_at=run["updated_at"],
    )


def generate_tailor_draft(
    db: DatabaseManager,
    vault: WorkspaceVaultManager | None,
    settings: Settings,
    job_id: int,
    payload: GenerateTailorDraftRequest | None = None,
    *,
    agent_run_id: int | None = None,
    ollama_transport: httpx.BaseTransport | None = None,
) -> ResumeTailorRunResponse:
    """Create a structured, evidence-backed LaTeX tailoring Change Plan preserving template formatting."""
    if vault is None:
        raise BadRequestError("WorkspaceVaultManager is required for LaTeX tailoring.")
    req = payload or GenerateTailorDraftRequest()
    now = utc_now_iso()

    # Ensure P7.02 requirements & evidence mappings exist first if missing
    dossier = resume_intelligence_service.get_job_resume_intelligence_dossier(db, job_id)
    if not dossier.latest_extraction:
        resume_intelligence_service.analyze_job_resume_intelligence(
            db, job_id, replace_unconfirmed=True, agent_run_id=agent_run_id
        )

    with db.transaction() as conn:
        job_row = conn.execute("SELECT * FROM jobs WHERE id = ?;", (job_id,)).fetchone()
        if job_row is None:
            raise NotFoundError(f"Job {job_id} was not found.")

        pair, tex_doc, pdf_doc, tex_path = _locate_active_baseline(conn, vault)
        if tex_doc is None or tex_path is None:
            cur = conn.execute(
                """
                INSERT INTO resume_tailor_runs (
                    job_id, company_id, baseline_pair_id, baseline_tex_doc_id, baseline_pdf_doc_id,
                    baseline_tex_sha256, agent_run_id, provider, model_name, status,
                    preamble_sha256, unparseable_blocks_count, warnings_json,
                    parsed_structure_json, tailored_tex_preview, created_at, updated_at
                ) VALUES (?, ?, ?, NULL, ?, NULL, ?, 'deterministic', NULL, 'awaiting_original_resume',
                          NULL, 0, ?, '{}', NULL, ?, ?);
                """,
                (
                    job_id,
                    job_row["company_id"],
                    int(pair["id"]) if pair else None,
                    int(pdf_doc["id"]) if pdf_doc else None,
                    agent_run_id,
                    json.dumps(["No baseline .tex resume uploaded in Career Vault yet. Upload your original .tex (and .pdf) under Resume Vault first."]),
                    now,
                    now,
                ),
            )
            return _load_tailor_run_detail_in_conn(conn, int(cur.lastrowid), vault)

        baseline_tex_text = tex_path.read_text(encoding="utf-8", errors="replace")
        baseline_sha = _sha256_file(tex_path)
        sec_violations = latex_compiler_service.scan_tex_security(tex_path.parent)
        if sec_violations:
            raise BadRequestError(
                "Original .tex directory contains blocked unsafe LaTeX construct(s): "
                + "; ".join(sec_violations[:3])
            )

        structure = parse_latex_template_spans(baseline_tex_text)
        proposals = _generate_deterministic_proposals(conn, job_id, structure, req.max_changes)
        used_provider = "deterministic"
        model_name: str | None = None
        extra_warnings = list(structure.warnings)
        if req.use_local_ollama and proposals:
            proposals, used_provider, model_name, ol_notes = _refine_with_local_ollama_optional(
                settings=settings,
                job_row=job_row,
                proposals=proposals,
                ollama_transport=ollama_transport,
            )
            extra_warnings.extend(ol_notes)

        if not proposals:
            extra_warnings.append(
                "No direct evidence-backed safe span modifications needed or all skills are already optimal; you may still compile baseline or manually adjust spans."
            )

        # Build draft preview applying proposed texts cleanly
        preview_edits = [
            (p["span"].start_offset, p["span"].end_offset, p["proposed_text"])
            for p in proposals
        ]
        draft_preview_tex = (
            _apply_changes_safely(baseline_tex_text, structure, preview_edits)
            if preview_edits
            else baseline_tex_text
        )

        parsed_summary = {
            "sections": structure.sections,
            "editable_spans": [
                ParsedLatexSpanResponse(
                    span_id=s.span_id,
                    section_name=s.section_name,
                    span_kind=s.span_kind,
                    start_offset=s.start_offset,
                    end_offset=s.end_offset,
                    preview_text=s.original_text[:120],
                ).model_dump()
                for s in structure.spans
            ],
        }

        cur = conn.execute(
            """
            INSERT INTO resume_tailor_runs (
                job_id, company_id, baseline_pair_id, baseline_tex_doc_id, baseline_pdf_doc_id,
                baseline_tex_sha256, agent_run_id, provider, model_name, status,
                preamble_sha256, unparseable_blocks_count, warnings_json,
                parsed_structure_json, tailored_tex_preview, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft_review', ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                job_id,
                job_row["company_id"],
                int(pair["id"]) if pair else None,
                int(tex_doc["id"]),
                int(pdf_doc["id"]) if pdf_doc else None,
                baseline_sha,
                agent_run_id,
                used_provider,
                model_name,
                structure.preamble_sha256,
                structure.unparseable_blocks_count,
                json.dumps(extra_warnings),
                json.dumps(parsed_summary),
                draft_preview_tex,
                now,
                now,
            ),
        )
        run_id = int(cur.lastrowid)

        for idx, p in enumerate(proposals, start=1):
            sp: ParsedSpan = p["span"]
            conn.execute(
                """
                INSERT INTO resume_tailor_changes (
                    tailor_run_id, job_id, change_order, span_id, section_name, span_kind,
                    start_offset, end_offset, original_text, proposed_text, user_edited_text,
                    jd_requirement_id, evidence_map_id, evidence_source_type,
                    evidence_source_ref_id, evidence_summary, rationale,
                    change_status, reviewer_note, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, ?, ?, 'pending', NULL, ?, ?);
                """,
                (
                    run_id,
                    job_id,
                    idx,
                    sp.span_id,
                    sp.section_name,
                    sp.span_kind,
                    sp.start_offset,
                    sp.end_offset,
                    sp.original_text,
                    p["proposed_text"],
                    p["jd_requirement_id"],
                    p["evidence_map_id"],
                    p["evidence_source_type"],
                    p["evidence_source_ref_id"],
                    p["evidence_summary"][:1000],
                    p["rationale"][:1000],
                    now,
                    now,
                ),
            )

        conn.execute(
            """
            INSERT INTO resume_tailor_audit_logs (
                job_id, tailor_run_id, version_id, action, actor, details_json, created_at
            ) VALUES (?, ?, NULL, 'draft_generated', ?, ?, ?);
            """,
            (
                job_id,
                run_id,
                used_provider,
                json.dumps({"changes_count": len(proposals), "preamble_sha256": structure.preamble_sha256}),
                now,
            ),
        )
        return _load_tailor_run_detail_in_conn(conn, run_id, vault)


def review_tailor_change(
    db: DatabaseManager,
    vault: WorkspaceVaultManager | None,
    job_id: int,
    tailor_run_id: int,
    change_id: int,
    payload: ReviewTailorChangeRequest,
) -> ResumeTailorRunResponse:
    """Approve, edit-and-approve, or reject a proposed LaTeX edit while preserving original AI proposal."""
    if vault is None:
        raise BadRequestError("WorkspaceVaultManager is required.")
    now = utc_now_iso()

    with db.transaction() as conn:
        run = conn.execute(
            "SELECT * FROM resume_tailor_runs WHERE id = ? AND job_id = ?;",
            (tailor_run_id, job_id),
        ).fetchone()
        if run is None:
            raise NotFoundError(f"Tailor run {tailor_run_id} was not found for job {job_id}.")

        change = conn.execute(
            "SELECT * FROM resume_tailor_changes WHERE id = ? AND tailor_run_id = ?;",
            (change_id, tailor_run_id),
        ).fetchone()
        if change is None:
            raise NotFoundError(f"Tailor change {change_id} was not found.")

        edited_text = change["user_edited_text"]
        if payload.decision == "edited_approved":
            cleaned_edit = (payload.user_edited_text or "").strip()
            if not cleaned_edit:
                raise BadRequestError("user_edited_text is required for 'edited_approved' decision.")
            validate_safe_latex_snippet(cleaned_edit)
            edited_text = cleaned_edit
        elif payload.decision == "approved":
            validate_safe_latex_snippet(change["proposed_text"])

        conn.execute(
            """
            UPDATE resume_tailor_changes
            SET change_status = ?, user_edited_text = ?, reviewer_note = ?, updated_at = ?
            WHERE id = ?;
            """,
            (payload.decision, edited_text, clean_optional_str(payload.reviewer_note), now, change_id),
        )

        # Refresh preview using ONLY non-rejected (approved/edited_approved, falling back to pending preview)
        all_changes = conn.execute(
            "SELECT * FROM resume_tailor_changes WHERE tailor_run_id = ? ORDER BY start_offset ASC;",
            (tailor_run_id,),
        ).fetchall()
        has_approved = any(c["change_status"] in {"approved", "edited_approved"} for c in all_changes)
        next_status = "approved_ready" if has_approved else "draft_review"

        tex_doc = conn.execute(
            "SELECT * FROM resume_documents WHERE id = ?;", (run["baseline_tex_doc_id"],)
        ).fetchone()
        if tex_doc is not None:
            orig_p = vault.resolve_safe_path(tex_doc["stored_rel_path"])
            if orig_p.is_file():
                orig_text = orig_p.read_text(encoding="utf-8", errors="replace")
                struct = parse_latex_template_spans(orig_text)
                active_tuples = [
                    (
                        int(c["start_offset"]),
                        int(c["end_offset"]),
                        str(c["user_edited_text"]) if (c["change_status"] == "edited_approved" and c["user_edited_text"]) else str(c["proposed_text"]),
                    )
                    for c in all_changes
                    if c["change_status"] in {"approved", "edited_approved", "pending"}
                ]
                new_preview = _apply_changes_safely(orig_text, struct, active_tuples)
                conn.execute(
                    "UPDATE resume_tailor_runs SET status = ?, tailored_tex_preview = ?, updated_at = ? WHERE id = ?;",
                    (next_status, new_preview, now, tailor_run_id),
                )

        conn.execute(
            """
            INSERT INTO resume_tailor_audit_logs (
                job_id, tailor_run_id, version_id, action, actor, details_json, created_at
            ) VALUES (?, ?, NULL, 'change_reviewed', 'user', ?, ?);
            """,
            (
                job_id,
                tailor_run_id,
                json.dumps({"change_id": change_id, "decision": payload.decision}),
                now,
            ),
        )
        return _load_tailor_run_detail_in_conn(conn, tailor_run_id, vault)


def compile_approved_tailored_version(
    db: DatabaseManager,
    vault: WorkspaceVaultManager | None,
    settings: Settings,
    job_id: int,
    tailor_run_id: int,
    payload: CompileTailoredVersionRequest | None = None,
    *,
    command_runner: Callable[..., Any] = subprocess.run,
    executable_finder: Callable[[str], str | None] = shutil.which,
) -> ResumeTailoredVersionResponse:
    """Write immutable versioned tailored artifacts + compile via portable E: Tectonic compiler."""
    if vault is None:
        raise BadRequestError("WorkspaceVaultManager is required.")
    req = payload or CompileTailoredVersionRequest()
    now = utc_now_iso()

    with db.connection() as conn:
        job_row = conn.execute("SELECT * FROM jobs WHERE id = ?;", (job_id,)).fetchone()
        if job_row is None:
            raise NotFoundError(f"Job {job_id} was not found.")
        run = conn.execute(
            "SELECT * FROM resume_tailor_runs WHERE id = ? AND job_id = ?;",
            (tailor_run_id, job_id),
        ).fetchone()
        if run is None:
            raise NotFoundError(f"Tailor run {tailor_run_id} was not found for job {job_id}.")
        if run["baseline_tex_doc_id"] is None:
            raise BadRequestError(
                "Original .tex resume is required before compiling tailored versions."
            )
        tex_doc = conn.execute(
            "SELECT * FROM resume_documents WHERE id = ?;", (run["baseline_tex_doc_id"],)
        ).fetchone()
        pdf_doc = (
            conn.execute(
                "SELECT * FROM resume_documents WHERE id = ?;", (run["baseline_pdf_doc_id"],)
            ).fetchone()
            if run["baseline_pdf_doc_id"] is not None
            else None
        )
        change_rows = conn.execute(
            "SELECT * FROM resume_tailor_changes WHERE tailor_run_id = ? ORDER BY change_order ASC, id ASC;",
            (tailor_run_id,),
        ).fetchall()
        max_ver_row = conn.execute(
            "SELECT COALESCE(MAX(version_number), 0) FROM resume_tailored_versions WHERE job_id = ?;",
            (job_id,),
        ).fetchone()
        next_ver = int(max_ver_row[0]) + 1
        prev_ver_row = conn.execute(
            "SELECT id FROM resume_tailored_versions WHERE job_id = ? ORDER BY version_number DESC, id DESC LIMIT 1;",
            (job_id,),
        ).fetchone()
        parent_version_id = req.parent_version_id
        if parent_version_id is not None:
            valid_parent = conn.execute(
                "SELECT id FROM resume_tailored_versions WHERE id = ? AND job_id = ?;",
                (parent_version_id, job_id),
            ).fetchone()
            if valid_parent is None:
                raise BadRequestError(
                    f"Parent version {parent_version_id} was not found for job {job_id}."
                )
        elif prev_ver_row is not None:
            parent_version_id = int(prev_ver_row["id"])

        jd_run_row = conn.execute(
            "SELECT id FROM jd_extraction_runs WHERE job_id = ? ORDER BY id DESC LIMIT 1;",
            (job_id,),
        ).fetchone()
        jd_extraction_run_id = int(jd_run_row["id"]) if jd_run_row is not None else None

    approved_changes = [
        c for c in change_rows if c["change_status"] in {"approved", "edited_approved"}
    ]
    if not approved_changes and not req.compile_even_with_zero_approved_changes:
        raise BadRequestError(
            "Explicit candidate approval is required: approve or edit-approve at least 1 change before compiling."
        )

    orig_tex_path = vault.resolve_safe_path(tex_doc["stored_rel_path"])
    if not orig_tex_path.is_file():
        raise BadRequestError(f"Baseline .tex missing at {tex_doc['stored_rel_path']}.")
    baseline_sha_before = _sha256_file(orig_tex_path)
    original_tex_text = orig_tex_path.read_text(encoding="utf-8", errors="replace")

    structure = parse_latex_template_spans(original_tex_text)
    apply_tuples = [
        (
            int(c["start_offset"]),
            int(c["end_offset"]),
            str(c["user_edited_text"]) if (c["change_status"] == "edited_approved" and c["user_edited_text"]) else str(c["proposed_text"]),
        )
        for c in approved_changes
    ]
    tailored_tex_text = _apply_changes_safely(original_tex_text, structure, apply_tuples)

    # Assert strict format preservation: preamble & footer byte-for-byte immutable!
    tailored_struct = parse_latex_template_spans(tailored_tex_text)
    if tailored_struct.preamble != structure.preamble or tailored_struct.footer != structure.footer:
        raise BadRequestError("Template invariant check failed: preamble or footer altered.")

    # Ensure Company Workspace 02_Resume/v<N>_job_<job_id>
    company_slug = slugify_company_name(str(job_row["company_name"]))
    vault.ensure_company_workspace(str(job_row["company_name"]))
    ver_folder_rel = f"Companies/{company_slug}/02_Resume/v{next_ver}_job_{job_id}"
    vault.ensure_dir(ver_folder_rel)

    tailored_tex_bytes = tailored_tex_text.encode("utf-8")
    tailored_tex_path = vault.write_file_bytes(
        ver_folder_rel,
        "tailored_resume.tex",
        tailored_tex_bytes,
        allowed_extensions=frozenset({".tex"}),
    )
    tailored_tex_sha = _sha256_text(tailored_tex_text)

    # Write unified diff, structured change plan, and traceable evidence manifest cleanly
    diff_text = _compute_unified_diff(original_tex_text, tailored_tex_text, tex_doc["original_filename"])
    vault.write_file_bytes(
        ver_folder_rel,
        "diff.patch",
        diff_text.encode("utf-8"),
        allowed_extensions=frozenset({".patch"}),
    )

    change_plan_payload = [
        {
            "change_id": int(c["id"]),
            "span_id": c["span_id"],
            "section_name": c["section_name"],
            "status": c["change_status"],
            "before": c["original_text"],
            "proposed": c["proposed_text"],
            "user_edited": c["user_edited_text"],
            "applied": str(c["user_edited_text"]) if (c["change_status"] == "edited_approved" and c["user_edited_text"]) else str(c["proposed_text"]),
            "rationale": c["rationale"],
            "reviewer_note": c["reviewer_note"],
        }
        for c in change_rows
    ]
    vault.write_file_bytes(
        ver_folder_rel,
        "change_plan.json",
        (json.dumps(change_plan_payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
        allowed_extensions=frozenset({".json"}),
    )

    evidence_manifest = {
        "job_id": job_id,
        "job_title": job_row["title"],
        "company_name": job_row["company_name"],
        "version_number": next_ver,
        "baseline_tex_doc_id": int(tex_doc["id"]),
        "baseline_tex_sha256": baseline_sha_before,
        "preamble_sha256": structure.preamble_sha256,
        "preamble_preserved_verbatim": True,
        "approved_evidence_links": [
            {
                "change_id": int(c["id"]),
                "jd_requirement_id": c["jd_requirement_id"],
                "evidence_map_id": c["evidence_map_id"],
                "source_type": c["evidence_source_type"],
                "source_ref_id": c["evidence_source_ref_id"],
                "evidence_summary": c["evidence_summary"],
            }
            for c in approved_changes
        ],
    }
    vault.write_file_bytes(
        ver_folder_rel,
        "evidence_manifest.json",
        (json.dumps(evidence_manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
        allowed_extensions=frozenset({".json"}),
    )

    # Prepare clean temporary source dir with tailored_resume.tex + safe companion assets (without mutating original dir!)
    tmp_root = Path(settings.latex_temp_dir).expanduser().resolve(strict=False)
    staging_dir = tmp_root / f"tailor_src_{uuid.uuid4().hex[:8]}"
    staging_dir.mkdir(parents=True, exist_ok=True)
    comp_run: LatexCompilerRunResponse
    try:
        orig_parent = orig_tex_path.parent.resolve(strict=False)
        for item in orig_parent.iterdir():
            if not item.is_file():
                continue
            resolved_item = item.resolve(strict=False)
            try:
                resolved_item.relative_to(orig_parent)
            except ValueError:
                continue
            if item.suffix.lower() in _COMPANION_COPY_EXTENSIONS:
                shutil.copy2(resolved_item, staging_dir / item.name)
        (staging_dir / "tailored_resume.tex").write_bytes(tailored_tex_bytes)

        comp_run = latex_compiler_service.compile_latex_isolated(
            db,
            vault,
            settings,
            source_dir=staging_dir,
            entry_tex_filename="tailored_resume.tex",
            run_kind="tailored_compile",
            source_resume_doc_id=int(tex_doc["id"]),
            save_output_rel_dir=ver_folder_rel,
            save_pdf_filename="tailored_resume.pdf",
            save_preview_rel_dir=f"{ver_folder_rel}/previews",
            only_cached=req.only_cached_latex,
            timeout_seconds=req.timeout_seconds,
            command_runner=command_runner,
            executable_finder=executable_finder,
        )
    finally:
        shutil.rmtree(staging_dir, ignore_errors=True)

    # Assert baseline source remained completely unmodified byte-for-byte!
    baseline_sha_after = _sha256_file(orig_tex_path)
    if baseline_sha_after != baseline_sha_before:
        raise BadRequestError("Critical invariant failure: baseline .tex SHA-256 changed!")

    # Map compiler status + page-count overflow comparison cleanly
    status_map = {
        "succeeded": "succeeded",
        "bundle_unavailable": "bundle_not_cached",
        "bundle_not_cached": "bundle_not_cached",
        "compiler_unavailable": "compiler_unavailable",
        "security_blocked": "security_blocked",
    }
    compile_status = status_map.get(comp_run.status, "failed")
    baseline_pages = int(pdf_doc["page_count"]) if (pdf_doc is not None and pdf_doc["page_count"]) else None
    tailored_pages = comp_run.page_count
    qa_warnings = list(comp_run.warnings)
    if comp_run.error_summary:
        qa_warnings.append(comp_run.error_summary)
    overflow_flag = False
    if baseline_pages is not None and tailored_pages is not None and tailored_pages > baseline_pages:
        overflow_flag = True
        qa_warnings.append(
            f"Page overflow warning: tailored PDF has {tailored_pages} page(s) vs baseline {baseline_pages} page(s). Shorten approved text rather than shrinking template fonts or margins."
        )

    build_meta = {
        "version_number": next_ver,
        "compile_status": compile_status,
        "compiler_run_id": comp_run.id,
        "compiler_kind": comp_run.compiler_kind,
        "compiler_version": comp_run.compiler_version,
        "baseline_tex_sha256": baseline_sha_after,
        "baseline_tex_unmodified": True,
        "tailored_tex_sha256": tailored_tex_sha,
        "preamble_sha256": structure.preamble_sha256,
        "preamble_preserved": True,
        "baseline_page_count": baseline_pages,
        "tailored_page_count": tailored_pages,
        "page_overflow_warning": overflow_flag,
        "qa_warnings": qa_warnings,
        "created_at": now,
    }
    vault.write_file_bytes(
        ver_folder_rel,
        "build_metadata.json",
        (json.dumps(build_meta, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
        allowed_extensions=frozenset({".json"}),
    )

    unresolved_changes = [
        c for c in change_rows if c["change_status"] in {"pending", "manual_review_required"}
    ]
    if not unresolved_changes and compile_status == "succeeded":
        initial_version_status = "ready_for_qa"
    elif not unresolved_changes:
        initial_version_status = "changes_reviewed"
    else:
        initial_version_status = "draft"

    with db.transaction() as conn:
        cur = conn.execute(
            """
            INSERT INTO resume_tailored_versions (
                job_id, tailor_run_id, company_id, version_number, version_folder_rel_path,
                tailored_tex_rel_path, tailored_tex_sha256, baseline_tex_sha256,
                baseline_tex_unmodified, preamble_preserved, compiled_pdf_rel_path,
                compiled_pdf_sha256, compiler_run_id, compile_status,
                baseline_page_count, tailored_page_count, page_overflow_warning,
                paper_size, page_dimensions, preview_rel_paths_json,
                diff_patch_rel_path, change_plan_rel_path, evidence_manifest_rel_path,
                build_metadata_rel_path, qa_warnings_json, approved_by_user,
                parent_version_id, jd_extraction_run_id, version_status, updated_at, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?);
            """,
            (
                job_id,
                tailor_run_id,
                job_row["company_id"],
                next_ver,
                ver_folder_rel,
                f"{ver_folder_rel}/tailored_resume.tex",
                tailored_tex_sha,
                baseline_sha_after,
                comp_run.output_pdf_rel_path,
                comp_run.output_pdf_sha256,
                comp_run.id,
                compile_status,
                baseline_pages,
                tailored_pages,
                1 if overflow_flag else 0,
                comp_run.paper_size,
                comp_run.page_dimensions,
                json.dumps(comp_run.preview_rel_paths),
                f"{ver_folder_rel}/diff.patch",
                f"{ver_folder_rel}/change_plan.json",
                f"{ver_folder_rel}/evidence_manifest.json",
                f"{ver_folder_rel}/build_metadata.json",
                json.dumps(qa_warnings),
                parent_version_id,
                jd_extraction_run_id,
                initial_version_status,
                now,
                now,
            ),
        )
        ver_id = int(cur.lastrowid)
        conn.execute(
            "UPDATE resume_tailor_runs SET status = ?, updated_at = ? WHERE id = ?;",
            ("compiled" if compile_status == "succeeded" else "compile_failed", now, tailor_run_id),
        )
        resume_version_service.append_approval_event_in_conn(
            conn,
            version_id=ver_id,
            job_id=job_id,
            event_type="version_created",
            from_status=None,
            to_status="draft",
            actor="user",
            pdf_sha256=comp_run.output_pdf_sha256,
            details={
                "version_number": next_ver,
                "parent_version_id": parent_version_id,
                "compile_status": compile_status,
                "unresolved_changes": len(unresolved_changes),
            },
            created_at=now,
        )
        if initial_version_status == "changes_reviewed":
            resume_version_service.append_approval_event_in_conn(
                conn,
                version_id=ver_id,
                job_id=job_id,
                event_type="changes_reviewed",
                from_status="draft",
                to_status="changes_reviewed",
                actor="system",
                pdf_sha256=comp_run.output_pdf_sha256,
                created_at=now,
            )
        elif initial_version_status == "ready_for_qa":
            resume_version_service.append_approval_event_in_conn(
                conn,
                version_id=ver_id,
                job_id=job_id,
                event_type="marked_ready_for_qa",
                from_status="draft",
                to_status="ready_for_qa",
                actor="system",
                pdf_sha256=comp_run.output_pdf_sha256,
                created_at=now,
            )
        conn.execute(
            """
            INSERT INTO resume_tailor_audit_logs (
                job_id, tailor_run_id, version_id, action, actor, details_json, created_at
            ) VALUES (?, ?, ?, 'version_built', 'user', ?, ?);
            """,
            (
                job_id,
                tailor_run_id,
                ver_id,
                json.dumps({"version_number": next_ver, "compile_status": compile_status, "approved_changes": len(approved_changes), "version_status": initial_version_status}),
                now,
            ),
        )
        summary = resume_version_service.build_diff_summary_in_conn(conn, ver_id)
        conn.execute(
            "UPDATE resume_tailored_versions SET diff_summary_json = ? WHERE id = ?;",
            (json.dumps(summary.model_dump()), ver_id),
        )
        resume_version_service.write_diff_summary_files(vault, ver_folder_rel, summary)
        row = conn.execute(
            "SELECT * FROM resume_tailored_versions WHERE id = ?;", (ver_id,)
        ).fetchone()
        return _row_to_version(row, conn=conn, vault=vault)


def get_job_tailoring_workspace(
    db: DatabaseManager, vault: WorkspaceVaultManager | None, job_id: int
) -> ResumeTailoringWorkspaceResponse:
    """Return baseline status, latest tailor run & change plan, and all historical tailored versions for a job."""
    if vault is None:
        raise BadRequestError("WorkspaceVaultManager is required.")
    resume_version_service.enforce_hash_integrity_for_job(db, vault, job_id)
    with db.connection() as conn:
        job_row = conn.execute("SELECT * FROM jobs WHERE id = ?;", (job_id,)).fetchone()
        if job_row is None:
            raise NotFoundError(f"Job {job_id} was not found.")
        _, tex_doc, pdf_doc, tex_path = _locate_active_baseline(conn, vault)
        latest_run_row = conn.execute(
            "SELECT * FROM resume_tailor_runs WHERE job_id = ? ORDER BY id DESC LIMIT 1;",
            (job_id,),
        ).fetchone()
        latest_run = (
            _load_tailor_run_detail_in_conn(conn, int(latest_run_row["id"]), vault)
            if latest_run_row is not None
            else None
        )
        version_rows = conn.execute(
            "SELECT * FROM resume_tailored_versions WHERE job_id = ? ORDER BY version_number DESC, id DESC;",
            (job_id,),
        ).fetchall()
        baseline_preview_count = (
            len(decode_json_list(pdf_doc["preview_rel_paths_json"]))
            if pdf_doc is not None
            else 0
        )
        return ResumeTailoringWorkspaceResponse(
            job_id=job_id,
            job_title=job_row["title"],
            company_name=job_row["company_name"],
            baseline_found=(tex_doc is not None and tex_path is not None),
            baseline_tex_doc_id=int(tex_doc["id"]) if tex_doc is not None else None,
            baseline_pdf_doc_id=int(pdf_doc["id"]) if pdf_doc is not None else None,
            baseline_tex_sha256=tex_doc["sha256_checksum"] if tex_doc is not None else None,
            baseline_pdf_page_count=int(pdf_doc["page_count"]) if (pdf_doc is not None and pdf_doc["page_count"]) else None,
            baseline_preview_count=baseline_preview_count,
            latest_run=latest_run,
            versions=[_row_to_version(r, conn=conn, vault=vault) for r in version_rows],
        )


def get_tailored_version_artifact(
    db: DatabaseManager,
    vault: WorkspaceVaultManager | None,
    version_id: int,
    kind: Literal["tex", "pdf", "diff", "preview", "summary"],
    *,
    page_number: int = 1,
) -> tuple[Path, str, str]:
    """Resolve and validate a tailored version artifact safely inside JOBOS_DATA_DIR."""
    if vault is None:
        raise BadRequestError("WorkspaceVaultManager is required.")
    with db.connection() as conn:
        row = conn.execute(
            "SELECT * FROM resume_tailored_versions WHERE id = ?;", (version_id,)
        ).fetchone()
    if row is None:
        raise NotFoundError(f"Tailored resume version {version_id} was not found.")

    if kind == "tex":
        p = vault.resolve_safe_path(row["tailored_tex_rel_path"])
        if not p.is_file():
            raise NotFoundError("Tailored .tex artifact missing on disk.")
        return p, f"tailored_v{row['version_number']}_job_{row['job_id']}.tex", "application/x-tex"
    if kind == "diff":
        p = vault.resolve_safe_path(row["diff_patch_rel_path"])
        if not p.is_file():
            raise NotFoundError("Unified diff patch missing on disk.")
        return p, f"diff_v{row['version_number']}_job_{row['job_id']}.patch", "text/plain"
    if kind == "summary":
        summary_rel = f"{row['version_folder_rel_path']}/diff_summary.md"
        p = vault.resolve_safe_path(summary_rel)
        if not p.is_file():
            resume_version_service.regenerate_version_diff_summary(
                db, vault, int(row["job_id"]), version_id
            )
        if not p.is_file():
            raise NotFoundError("Version diff_summary.md missing on disk.")
        return p, f"diff_summary_v{row['version_number']}_job_{row['job_id']}.md", "text/markdown"
    if kind == "pdf":
        if not row["compiled_pdf_rel_path"]:
            raise NotFoundError("No compiled PDF exists for this version.")
        p = vault.resolve_safe_path(row["compiled_pdf_rel_path"])
        if not p.is_file():
            raise NotFoundError("Compiled PDF missing on disk.")
        return p, f"tailored_v{row['version_number']}_job_{row['job_id']}.pdf", "application/pdf"

    previews = decode_json_list(row["preview_rel_paths_json"])
    if page_number < 1 or page_number > len(previews):
        raise NotFoundError(f"Preview page {page_number} is not available for tailored version {version_id}.")
    p = vault.resolve_safe_path(previews[page_number - 1])
    if not p.is_file():
        raise NotFoundError("Tailored PDF preview PNG missing on disk.")
    return p, p.name, "image/png"
