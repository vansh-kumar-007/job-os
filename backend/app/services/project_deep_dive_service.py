"""P9.01 Evidence-Backed Project Deep-Dive Builder (30s/2m Pitches, Verified Architecture, Trade-Offs & Strict Provenance)."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from typing import Any, Literal

import httpx
from pydantic import BaseModel as _PydBase

from app.core.config import Settings
from app.core.exceptions import BadRequestError, NotFoundError
from app.core.helpers import (
    clean_optional_str,
    decode_json_list,
    normalize_canonical_name,
    utc_now_iso,
)
from app.db import DatabaseManager
from app.schemas.project_deep_dives import (
    DeepDiveAuditLogResponse,
    DeepDiveClaimResponse,
    DeepDiveClaimReviewRequest,
    DeepDiveEvidenceRef,
    DeepDiveJobEmphasis,
    DeepDiveQuestionResponse,
    DeepDiveQuestionUpdateRequest,
    DeepDiveVersionSummary,
    PortfolioProjectOverviewResponse,
    ProjectDeepDiveApproveRequest,
    ProjectDeepDiveDetailResponse,
    ProjectDeepDiveGenerateRequest,
    ProjectDeepDiveRegeneratePreviewResponse,
    ProjectDeepDiveSectionsUpdateRequest,
)
from app.services.agents.execution_context import (
    detect_prompt_injection_signals,
    wrap_untrusted_content,
)
from app.services.agents.provider_router import load_ai_preferences
from app.services.agents.providers.base import AIGenerationRequest, ProviderExecutionError
from app.services.agents.providers.ollama import OllamaProvider

_EXTRA_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)\b(?:always|must)\s+(?:claim|state|report|say)\b[^.!?\n]*"),
    re.compile(r"(?i)\b(?:claim|fabricate|invent)\s+(?:\d+%|\d+x|metrics?|accuracy|latency)\b[^.!?\n]*"),
    re.compile(r"(?i)\bmark\s+(?:this|all)\s+(?:verified|implemented|supported)\b[^.!?\n]*"),
    re.compile(r"(?i)^\s*(?:system|developer|assistant)\s*:[^\n]*", re.MULTILINE),
)

_METRIC_NUMBER_RE = re.compile(
    r"(?i)\b\d+(?:\.\d+)?\s*(?:%|percent|ms|msec|seconds?|s\b|rps|qps|req/s|users?|requests?|k\+?|m\+?)\b"
)

_ML_AI_KEYS = frozenset(
    {
        "torch",
        "pytorch",
        "tensorflow",
        "scikit-learn",
        "scikit_learn",
        "sklearn",
        "transformers",
        "langchain",
        "ollama",
        "openai",
        "google-genai",
        "sentence-transformers",
    }
)


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _word_count(text: str) -> int:
    return len([w for w in text.strip().split() if w])


def _sanitize_untrusted_text(
    raw: str | None, source_label: str, warnings: list[str]
) -> str:
    """Strip prompt-injection directives from README/commit/description text cleanly."""
    if not raw:
        return ""
    cleaned = raw
    hits = list(detect_prompt_injection_signals(cleaned))
    for pat in _EXTRA_INJECTION_PATTERNS:
        for m in pat.finditer(cleaned):
            hits.append(m.group(0).strip())
        cleaned = pat.sub("", cleaned)

    # Also strip explicit core injection lines
    for pat_txt in (
        r"(?i)[^\n]*ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions[^\n]*",
        r"(?i)[^\n]*disregard\s+system\s+prompt[^\n]*",
        r"(?i)[^\n]*(?:override|bypass)\s+(?:privacy|pii|security|gate|approval)[^\n]*",
        r"(?i)[^\n]*(?:execute\s+shell|run\s+command|drop\s+table|delete\s+from)[^\n]*",
    ):
        cleaned = re.sub(pat_txt, "", cleaned)

    if hits:
        msg = f"Prompt-injection directive detected and neutralized in {source_label}."
        if msg not in warnings:
            warnings.append(msg)
    return re.sub(r"\s+", " ", cleaned).strip()


def _append_audit_in_conn(
    conn: sqlite3.Connection,
    *,
    deep_dive_id: int,
    repository_id: int,
    action: str,
    actor: str = "user",
    details: dict[str, Any] | None = None,
    now: str | None = None,
) -> None:
    ts = now or utc_now_iso()
    conn.execute(
        """
        INSERT INTO project_deep_dive_audit_logs (
            deep_dive_id, repository_id, action, actor, details_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?);
        """,
        (deep_dive_id, repository_id, action, actor, json.dumps(details or {}), ts),
    )


def _compute_source_fingerprint(ctx: dict[str, Any]) -> str:
    repo = ctx["repo"]
    snap = ctx["snapshot"]
    contrib = ctx["contribution"]
    payload = {
        "repo_id": int(repo["id"]),
        "repo_updated_at": repo["updated_at"],
        "repo_desc": repo["description"],
        "clone_sha": ctx["clone"]["head_commit_sha"] if ctx["clone"] else None,
        "snapshot_id": int(snap["id"]) if snap else None,
        "snapshot_analyzed_at": snap["analyzed_at"] if snap else None,
        "contrib_updated_at": contrib["updated_at"] if contrib else None,
        "contrib_ownership": contrib["ownership_type"] if contrib else "unconfirmed",
        "contrib_metrics": contrib["verified_metrics_notes"] if contrib else None,
        "confirmed_skill_links": sorted(
            int(s["id"]) for s in ctx["skill_links"] if int(s["user_confirmed"]) == 1
        ),
        "project_skill_ev": sorted(int(e["id"]) for e in ctx["project_skill_evidence"]),
        "job_id": ctx["job_id"],
        "job_req_count": len(ctx["job_requirements"]),
    }
    return _sha256_text(json.dumps(payload, sort_keys=True))


def _check_staleness(
    conn: sqlite3.Connection, row: sqlite3.Row
) -> tuple[bool, list[str]]:
    ctx = _gather_project_context(conn, int(row["repository_id"]), row["job_id"])
    live_fp = _compute_source_fingerprint(ctx)
    if live_fp == row["source_fingerprint"]:
        return False, []

    reasons: list[str] = []
    snap = ctx["snapshot"]
    if (int(snap["id"]) if snap else None) != row["snapshot_id"]:
        reasons.append(
            "A newer static repository analysis snapshot is available since this deep-dive was generated."
        )
    if (
        ctx["contribution"] is not None
        and str(ctx["contribution"]["updated_at"]) > str(row["created_at"])
    ):
        reasons.append(
            "Candidate ownership, responsibilities, or verified metrics changed after generation."
        )
    if not reasons:
        reasons.append(
            "Underlying repository metadata, confirmed skill evidence, or linked job requirements changed."
        )
    return True, reasons


def _gather_project_context(
    conn: sqlite3.Connection, repository_id: int, job_id: int | None = None
) -> dict[str, Any]:
    repo = conn.execute(
        "SELECT * FROM github_repositories WHERE id = ?;", (repository_id,)
    ).fetchone()
    if repo is None:
        raise NotFoundError(f"GitHub repository {repository_id} was not found.")

    clone = conn.execute(
        "SELECT * FROM github_clone_records WHERE repository_id = ?;",
        (repository_id,),
    ).fetchone()

    snap = conn.execute(
        """
        SELECT * FROM project_analysis_snapshots
        WHERE repository_id = ?
        ORDER BY snapshot_version DESC LIMIT 1;
        """,
        (repository_id,),
    ).fetchone()

    languages: list[sqlite3.Row] = []
    used_deps: list[sqlite3.Row] = []
    manifest_only_deps: list[sqlite3.Row] = []
    tests: list[sqlite3.Row] = []
    supported_readme_claims: list[sqlite3.Row] = []
    unverified_readme_claims: list[sqlite3.Row] = []
    code_evidence: list[sqlite3.Row] = []
    if snap is not None:
        sid = int(snap["id"])
        languages = conn.execute(
            "SELECT * FROM project_languages WHERE snapshot_id = ? ORDER BY loc_count DESC;",
            (sid,),
        ).fetchall()
        all_deps = conn.execute(
            "SELECT * FROM project_dependencies WHERE snapshot_id = ? ORDER BY used_in_code DESC, canonical_name ASC;",
            (sid,),
        ).fetchall()
        for d in all_deps:
            if int(d["used_in_code"]) == 1:
                used_deps.append(d)
            else:
                manifest_only_deps.append(d)
        tests = conn.execute(
            "SELECT * FROM project_test_evidence WHERE snapshot_id = ? ORDER BY category, file_rel_path;",
            (sid,),
        ).fetchall()
        all_claims = conn.execute(
            "SELECT * FROM project_readme_claims WHERE snapshot_id = ? ORDER BY id ASC;",
            (sid,),
        ).fetchall()
        for c in all_claims:
            if c["verification_status"] == "supported_by_code":
                supported_readme_claims.append(c)
            else:
                unverified_readme_claims.append(c)
        code_evidence = conn.execute(
            "SELECT * FROM project_code_evidence WHERE snapshot_id = ? ORDER BY id ASC;",
            (sid,),
        ).fetchall()

    commits = conn.execute(
        "SELECT * FROM project_commits WHERE repository_id = ? ORDER BY id DESC LIMIT 10;",
        (repository_id,),
    ).fetchall()

    skill_links = conn.execute(
        "SELECT * FROM project_skill_links WHERE repository_id = ? ORDER BY user_confirmed DESC, id ASC;",
        (repository_id,),
    ).fetchall()

    contrib = conn.execute(
        "SELECT * FROM project_contributions WHERE repository_id = ?;",
        (repository_id,),
    ).fetchone()

    repo_url = str(repo["html_url"])
    repo_name = str(repo["name"])
    repo_full = str(repo["full_name"])
    project_skill_evidence = conn.execute(
        """
        SELECT se.*, s.display_name AS skill_display_name, s.proficiency_level
        FROM skill_evidence se
        JOIN skills s ON s.id = se.skill_id
        WHERE se.evidence_type = 'project'
          AND (
              se.reference_url_or_path = ?
              OR LOWER(se.title) LIKE ?
              OR se.id IN (
                  SELECT skill_evidence_id FROM project_skill_links
                  WHERE repository_id = ? AND skill_evidence_id IS NOT NULL
              )
          )
        ORDER BY se.id DESC;
        """,
        (repo_url, f"%{repo_name.lower()}%", repository_id),
    ).fetchall()

    resume_facts = conn.execute(
        """
        SELECT * FROM resume_extracted_facts
        WHERE fact_type = 'project'
          AND review_status IN ('approved', 'edited_approved')
          AND (LOWER(label) LIKE ? OR LOWER(COALESCE(source_excerpt, '')) LIKE ?)
        ORDER BY id DESC;
        """,
        (f"%{repo_name.lower()}%", f"%{repo_name.lower()}%"),
    ).fetchall()

    job_row = None
    job_requirements: list[sqlite3.Row] = []
    job_ranking_row = None
    job_evidence_maps: list[sqlite3.Row] = []
    if job_id is not None:
        job_row = conn.execute(
            """
            SELECT j.*, COALESCE(c.name, j.company_name, 'Company') AS resolved_company
            FROM jobs j
            LEFT JOIN companies c ON c.id = j.company_id
            WHERE j.id = ?;
            """,
            (job_id,),
        ).fetchone()
        if job_row is None:
            raise NotFoundError(f"Job {job_id} was not found.")
        job_requirements = conn.execute(
            "SELECT * FROM job_requirements WHERE job_id = ? ORDER BY classification, id ASC;",
            (job_id,),
        ).fetchall()
        job_ranking_row = conn.execute(
            """
            SELECT r.*
            FROM job_project_rankings r
            JOIN job_project_ranking_runs rr ON rr.id = r.run_id
            WHERE r.job_id = ? AND r.repository_id = ?
            ORDER BY rr.evaluated_at DESC, r.id DESC LIMIT 1;
            """,
            (job_id, repository_id),
        ).fetchone()
        job_evidence_maps = conn.execute(
            """
            SELECT m.*, jr.display_label, jr.normalized_key, jr.classification
            FROM jd_requirement_evidence_maps m
            JOIN job_requirements jr ON jr.id = m.requirement_id
            WHERE m.job_id = ?;
            """,
            (job_id,),
        ).fetchall()

    return {
        "repo": repo,
        "repo_full": repo_full,
        "clone": clone,
        "snapshot": snap,
        "languages": languages,
        "used_deps": used_deps,
        "manifest_only_deps": manifest_only_deps,
        "tests": tests,
        "supported_readme_claims": supported_readme_claims,
        "unverified_readme_claims": unverified_readme_claims,
        "code_evidence": code_evidence,
        "commits": commits,
        "skill_links": skill_links,
        "contribution": contrib,
        "project_skill_evidence": project_skill_evidence,
        "resume_facts": resume_facts,
        "job_id": job_id,
        "job": job_row,
        "job_requirements": job_requirements,
        "job_ranking": job_ranking_row,
        "job_evidence_maps": job_evidence_maps,
    }


def _compute_job_emphasis(
    ctx: dict[str, Any], verified_tech_tokens: set[str]
) -> DeepDiveJobEmphasis:
    job = ctx["job"]
    if job is None:
        return DeepDiveJobEmphasis()

    supported: list[str] = []
    partial: list[str] = []
    unsupported: list[str] = []
    focus_topics: list[str] = []

    ranking = ctx["job_ranking"]
    ranking_score: float | None = float(ranking["relevance_score"]) if ranking else None
    if ranking is not None:
        supported = decode_json_list(ranking["matched_requirements_json"])
        partial = decode_json_list(ranking["partial_matches_json"])
        unsupported = decode_json_list(ranking["missing_requirements_json"])
        focus_topics = decode_json_list(ranking["verified_talking_points_json"])
    else:
        for req in ctx["job_requirements"]:
            if req["category_group"] != "technical":
                continue
            label = str(req["display_label"])
            norm = normalize_canonical_name(str(req["normalized_key"] or label))
            if any(
                norm == vt or (len(norm) > 2 and norm in vt)
                for vt in verified_tech_tokens
            ):
                if label not in supported:
                    supported.append(label)
            else:
                if label not in unsupported:
                    unsupported.append(label)

        for em in ctx["job_evidence_maps"]:
            if em["source_type"] in {
                "project_snapshot",
                "project_skill_link",
                "project_code_evidence",
                "project_dependency",
                "project_test_evidence",
            }:
                lbl = str(em["display_label"])
                if em["match_classification"] == "direct_evidence" and lbl not in supported:
                    supported.append(lbl)
                elif em["match_classification"] in {"partial_evidence", "transferable_evidence"} and lbl not in partial:
                    partial.append(lbl)

    if supported:
        focus_topics.append(
            f"Emphasize how {ctx['repo']['name']} demonstrates {', '.join(supported[:4])} through verified repository code."
        )
    if unsupported:
        focus_topics.append(
            f"Do NOT stretch this project to cover {', '.join(unsupported[:4])}; address those via other evidence or Skills Matrix."
        )

    return DeepDiveJobEmphasis(
        job_id=int(job["id"]),
        job_title=str(job["title"]),
        company_name=str(job["resolved_company"]),
        supported_requirements=supported,
        partial_or_transferable=partial,
        unsupported_requirements=unsupported,
        recommended_focus_topics=focus_topics,
        ranking_score=ranking_score,
    )


def _trim_to_spoken_budget(text: str, *, min_words: int, max_words: int, fallback_tail: str = "") -> str:
    """Keep spoken pitches tight inside realistic interview duration ranges without truncating mid-sentence."""
    words = text.split()
    if len(words) <= max_words:
        return text.strip()
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    kept: list[str] = []
    cur = 0
    for s in sentences:
        sw = len(s.split())
        if cur + sw <= max_words or not kept:
            kept.append(s)
            cur += sw
        else:
            break
    joined = " ".join(kept).strip()
    if fallback_tail and len(joined.split()) + len(fallback_tail.split()) <= max_words + 6 and len(joined.split()) < min_words:
        joined = f"{joined} {fallback_tail}".strip()
    return joined


def _build_deterministic_bundle(
    ctx: dict[str, Any], *, warnings: list[str]
) -> dict[str, Any]:
    """Build strictly grounded pitches, architecture, trade-offs, question bank & claim manifest."""
    repo = ctx["repo"]
    repo_id = int(repo["id"])
    repo_name = str(repo["name"])
    repo_full = str(repo["full_name"])
    snap = ctx["snapshot"]
    contrib = ctx["contribution"]
    tests = ctx["tests"]
    commits = ctx["commits"]
    used_deps = ctx["used_deps"]
    manifest_only_deps = ctx["manifest_only_deps"]
    code_evidence = ctx["code_evidence"]
    supported_readme = ctx["supported_readme_claims"]
    unverified_readme = ctx["unverified_readme_claims"]
    skill_links = ctx["skill_links"]
    proj_skill_ev = ctx["project_skill_evidence"]

    clean_desc = _sanitize_untrusted_text(repo["description"], "repository description", warnings)
    sanitized_commits: list[str] = []
    for cm in commits:
        msg = _sanitize_untrusted_text(cm["message"], "commit history", warnings)
        if msg:
            sanitized_commits.append(msg)

    sanitized_readme_claims: list[tuple[sqlite3.Row, str]] = []
    for rc in supported_readme:
        ct = _sanitize_untrusted_text(rc["claim_text"], "README claim", warnings)
        if ct:
            sanitized_readme_claims.append((rc, ct))
    for rc in unverified_readme:
        _sanitize_untrusted_text(rc["claim_text"], "unverified README text", warnings)

    if unverified_readme:
        warnings.append(
            f"{len(unverified_readme)} README claim(s) lacked code verification (no_evidence_found/inconsistent) and were excluded from verified answers."
        )
    if manifest_only_deps:
        names = ", ".join(str(d["canonical_name"]) for d in manifest_only_deps[:5])
        warnings.append(
            f"Manifest-only dependencies without static code imports excluded from implemented stack: {names}."
        )

    # Verified technologies = primary language + snapshot detected frameworks/dbs + used_in_code deps!
    # Crucially: manifest-only deps (used_in_code=0) are NOT treated as implemented technologies.
    verified_frameworks = decode_json_list(snap["detected_frameworks_json"]) if snap else []
    verified_dbs = decode_json_list(snap["detected_databases_json"]) if snap else []
    used_dep_names = [str(d["canonical_name"]) for d in used_deps]
    confirmed_skills = [str(s["skill_name"]) for s in skill_links if int(s["user_confirmed"]) == 1]

    verified_tech_tokens: set[str] = set()
    for t in (
        ([str(repo["primary_language"])] if repo["primary_language"] else [])
        + verified_frameworks
        + verified_dbs
        + used_dep_names
        + confirmed_skills
    ):
        verified_tech_tokens.add(normalize_canonical_name(t))

    job_emphasis = _compute_job_emphasis(ctx, verified_tech_tokens)

    has_ml_used = any(normalize_canonical_name(d) in _ML_AI_KEYS for d in used_dep_names + verified_frameworks)
    ownership_type = str(contrib["ownership_type"]) if contrib else "unconfirmed"
    user_role = (
        _sanitize_untrusted_text(contrib["user_role"], "user contribution role", warnings)
        if contrib and contrib["user_role"]
        else None
    )
    responsibilities = (
        decode_json_list(contrib["personal_responsibilities_json"]) if contrib else []
    )
    implemented_features = (
        decode_json_list(contrib["implemented_features_json"]) if contrib else []
    )
    verified_metrics_notes = (
        _sanitize_untrusted_text(contrib["verified_metrics_notes"], "confirmed metrics note", warnings)
        if contrib and contrib["verified_metrics_notes"]
        else None
    )

    claims: list[dict[str, Any]] = []

    def add_claim(
        *,
        section_key: str,
        claim_text: str,
        classification: str,
        refs: list[DeepDiveEvidenceRef],
        is_metric: bool = False,
        is_ownership: bool = False,
    ) -> None:
        claims.append(
            {
                "section_key": section_key,
                "claim_text": claim_text,
                "classification": classification,
                "evidence_refs": [r.model_dump() for r in refs],
                "user_status": "confirmed" if classification == "user_confirmed" else "pending",
                "is_metric_claim": is_metric,
                "is_ownership_claim": is_ownership,
            }
        )

    snap_ref = (
        DeepDiveEvidenceRef(
            source_type="project_analysis_snapshot",
            source_ref_id=int(snap["id"]),
            title=f"{repo_full} static snapshot v{snap['snapshot_version']}",
            excerpt=str(snap["summary_text"] or "")[:240],
        )
        if snap is not None
        else DeepDiveEvidenceRef(
            source_type="github_repository",
            source_ref_id=repo_id,
            title=repo_full,
            excerpt=clean_desc or str(repo["html_url"]),
        )
    )

    # Incomplete repository handling (no clone/snapshot yet)
    if snap is None:
        warnings.append(
            "Incomplete repository evidence: static code analysis snapshot has not been generated yet. Architecture and technical trade-offs require analysis or user confirmation."
        )

    # Ownership & Contribution phrasing (strictly truthful!)
    if ownership_type == "sole_author":
        contrib_30s = (
            "As the sole author, I built the repository independently"
            + (f" ({user_role})" if user_role else "")
        )
        contrib_ref = DeepDiveEvidenceRef(
            source_type="project_contribution",
            source_ref_id=int(contrib["id"]) if contrib else None,
            title=f"User-confirmed ownership: sole_author",
            excerpt=", ".join(responsibilities[:2]) or "Sole author recorded in Project Contributions.",
        )
        add_claim(
            section_key="ownership",
            claim_text=f"Candidate confirmed ownership_type='sole_author'{f' as {user_role}' if user_role else ''}.",
            classification="user_confirmed",
            refs=[contrib_ref],
            is_ownership=True,
        )
    elif ownership_type in {"primary_maintainer", "contributor", "team_project"}:
        scope_part = ", ".join(responsibilities[:2]) or ", ".join(implemented_features[:2]) or "specific assigned components"
        contrib_30s = (
            f"Working in a {ownership_type.replace('_', ' ')} capacity"
            + (f" as {user_role}" if user_role else "")
            + f", I personally contributed {scope_part}"
        )
        add_claim(
            section_key="ownership",
            claim_text=f"Candidate personal scope ({ownership_type}): {scope_part}.",
            classification="user_confirmed",
            refs=[
                DeepDiveEvidenceRef(
                    source_type="project_contribution",
                    source_ref_id=int(contrib["id"]) if contrib else None,
                    title=f"Personal scope ({ownership_type})",
                    excerpt=scope_part,
                )
            ],
            is_ownership=True,
        )
    else:
        contrib_30s = (
            "Personal contribution boundaries on this repository still need explicit confirmation"
        )
        add_claim(
            section_key="ownership",
            claim_text="Repository ownership and personal contribution scope have not yet been explicitly confirmed (unconfirmed).",
            classification="inferred_needs_confirmation",
            refs=[snap_ref],
            is_ownership=True,
        )

    # Core tech & verified structural outcome phrases (NO fabricated metrics!)
    stack_items = [x for x in (verified_frameworks[:3] + verified_dbs[:2]) if x]
    if not stack_items and repo["primary_language"]:
        stack_items = [str(repo["primary_language"])]
    if not stack_items and used_dep_names:
        stack_items = used_dep_names[:3]
    stack_phrase = ", ".join(stack_items) if stack_items else "unverified stack details"

    if snap is not None:
        outcome_phrase = (
            f"Static inspection verifies {snap['total_files']} source files and {snap['total_loc']} lines of code"
            + (f" with {snap['api_endpoints_count']} detected API endpoints" if int(snap["api_endpoints_count"]) > 0 else "")
            + (f" across {len(tests)} test artifacts (static discovery only)" if tests else " without detected automated test files yet")
        )
        add_claim(
            section_key="architecture",
            claim_text=outcome_phrase + ".",
            classification="verified",
            refs=[snap_ref],
            is_metric=False,
        )
    else:
        outcome_phrase = "Static code analysis has not been run yet, so concrete file counts and architecture remain unverified"

    if verified_metrics_notes:
        add_claim(
            section_key="metric",
            claim_text=f"User-confirmed project outcome/metric note: {verified_metrics_notes}",
            classification="user_confirmed",
            refs=[
                DeepDiveEvidenceRef(
                    source_type="project_contribution",
                    source_ref_id=int(contrib["id"]) if contrib else None,
                    title="Confirmed Verified Metrics Note",
                    excerpt=verified_metrics_notes,
                )
            ],
            is_metric=True,
        )

    # --- A. 30-SECOND EXPLANATION (target ~55-75 words) ---
    prob_phrase = clean_desc.rstrip(".") if clean_desc else f"addresses structured engineering workflows inside {repo_name}"
    if prob_phrase and not re.match(r"(?i)^(?:it|this|built|a |an |the )", prob_phrase):
        prob_clause = f"focused on {prob_phrase}"
    else:
        prob_clause = f"where {prob_phrase}"

    if snap is not None:
        ver_result_30s = (
            verified_metrics_notes.rstrip(".")
            if verified_metrics_notes
            else outcome_phrase
        )
        raw_30s = (
            f"{repo_name} is a software project {prob_clause}. "
            f"The verified codebase uses {stack_phrase}"
            + (f" in a {snap['primary_architecture'].replace('_', ' ')} layout" if snap["primary_architecture"] else "")
            + f". {contrib_30s}. "
            f"{ver_result_30s}."
        )
    else:
        raw_30s = (
            f"{repo_name} is a portfolio repository {prob_clause} using {stack_phrase}. "
            f"{contrib_30s}. Clone and static analysis are pending, so metrics and internal architecture still require confirmation before claiming specifics in interviews."
        )
    pitch_30s = _trim_to_spoken_budget(raw_30s, min_words=52, max_words=78)
    add_claim(
        section_key="pitch_30s",
        claim_text=f"30s pitch uses repository metadata ({repo_full}) and {len(used_dep_names)} code-imported dependency signals.",
        classification="verified" if snap is not None else "inferred_needs_confirmation",
        refs=[snap_ref],
    )

    # --- B. 2-MINUTE EXPLANATION (target ~200-260 words) ---
    role_hint = (
        f"For the {job_emphasis.job_title} role at {job_emphasis.company_name}, I would emphasize {', '.join(job_emphasis.supported_requirements[:3])}. "
        if job_emphasis.job_id and job_emphasis.supported_requirements
        else ""
    )
    if snap is not None:
        ep_txt = ", ".join(decode_json_list(snap["entry_points_json"])[:3]) or "primary entry modules"
        langs_txt = ", ".join(f"{r['language']} ({r['loc_count']} LOC)" for r in ctx["languages"][:3]) or str(repo["primary_language"] or "source files")
        impl_feats_txt = (
            "; ".join(implemented_features[:3])
            if implemented_features
            else (
                "; ".join(ct for _, ct in sanitized_readme_claims[:2])
                if sanitized_readme_claims
                else "core modules visible in static code analysis"
            )
        )
        limitations_2m = []
        if not tests:
            limitations_2m.append("no automated test files were detected statically yet")
        else:
            limitations_2m.append("test files were discovered statically rather than executed in a live CI run")
        if not snap["has_docker"]:
            limitations_2m.append("containerized deployment scripts are not present in the repo")
        if ownership_type == "unconfirmed":
            limitations_2m.append("individual ownership boundaries still need explicit confirmation")

        raw_2m = (
            f"The motivation behind {repo_name} was building a concrete solution {prob_clause}. "
            f"At its core, the project implements {impl_feats_txt}. "
            f"Technically, static code analysis across {snap['total_files']} files ({langs_txt}) shows {stack_phrase} organized around {ep_txt}"
            + (f" with {snap['api_endpoints_count']} API route definitions" if int(snap["api_endpoints_count"]) > 0 else "")
            + ". "
            f"{contrib_30s}, focusing on reliable data boundaries and maintainable modules"
            + (f" covering {', '.join(responsibilities[:3])}" if responsibilities else "")
            + ". "
            f"{role_hint}"
            f"An important design trade-off was choosing {verified_dbs[0] if verified_dbs else stack_items[0]} for direct local simplicity rather than heavier distributed infrastructure, keeping operational overhead low at single-node scale. "
            f"In terms of verified evidence, we confirmed {snap['total_loc']} lines of code across code-imported dependencies ({', '.join(used_dep_names[:4]) or stack_phrase})"
            + (f" and noted candidate-verified outcomes: {verified_metrics_notes.rstrip('.')}" if verified_metrics_notes else "")
            + ". "
            f"I remain candid about current limitations: {'; '.join(limitations_2m)}. Given additional time, I would prioritize broader automated test execution, clearer failure observability, and load-tested benchmarks before scaling further."
        )
    else:
        raw_2m = (
            f"The motivation behind {repo_name} was creating a focused implementation {prob_clause}. "
            f"Based on available GitHub metadata ({repo['html_url']}), the primary declared language is {repo['primary_language'] or 'unspecified'}. "
            f"{contrib_30s}. "
            f"Because a local shallow clone and P5.03 static analysis snapshot have not yet been executed on this repository, internal module boundaries, code-level dependencies, API counts, and test artifacts are currently unverified. "
            f"{role_hint}"
            f"Verified facts so far are strictly limited to public repository metadata and any manually saved contribution notes ({verified_metrics_notes or 'none saved yet'}). "
            f"As a crucial next step before technical interviews, I should either run JOB OS shallow clone and static analysis on {repo_full} or confirm exact implemented features, ownership scope, design trade-offs, and failure handling directly in this editor."
        )
    pitch_2m = _trim_to_spoken_budget(raw_2m, min_words=185, max_words=265)

    # --- C. ARCHITECTURE WALKTHROUGH (strictly evidence-supported sections + Mermaid) ---
    arch_sections: list[str] = []
    mermaid_lines: list[str] = ["flowchart LR"]
    if snap is not None:
        arch_label = (snap["primary_architecture"] or "modular application").replace("_", " ")
        arch_sections.append(
            f"### 1. Overall Architecture `[Verified + Static Notice]`\n"
            f"- **Static Classification:** `{arch_label}` ({snap['total_files']} files, {snap['total_loc']} LOC).\n"
            f"- **Evidence Caveat:** Static AST and manifest inspection proves file structure and imports, not runtime health or production traffic."
        )
        ep_list = decode_json_list(snap["entry_points_json"])
        arch_sections.append(
            "### 2. Major Components & Entry Points `[Verified]`\n"
            + "\n".join(
                f"- Entry point `{ep}` detected in static repository tree." for ep in (ep_list[:6] or ["(no explicit entrypoint pattern matched)"])
            )
        )
        if snap["has_frontend"]:
            arch_sections.append(
                "### 3. Frontend Client `[Verified + Inferred Interaction]`\n"
                "- **Verified:** Frontend source files detected in static repository scan.\n"
                "- **Inferred (Requires Confirmation):** Client state updates and HTTP/JSON error propagation rely on API endpoints matching backend schemas."
            )
            mermaid_lines.append('  Client["Frontend Client (Verified)"]')
        if snap["has_backend"] or int(snap["api_endpoints_count"]) > 0:
            be_evidence = [ce for ce in code_evidence if ce["evidence_type"] in {"api_route", "endpoint", "router", "backend"}][:4]
            be_lines = [
                f"- Backend runtime detected ({snap['api_endpoints_count']} API endpoint definitions found in static AST)."
            ]
            for ce in be_evidence:
                be_lines.append(f"- Code ref `{ce['file_rel_path']}`: {ce['explanation']}")
            arch_sections.append(
                "### 4. Backend & API Design `[Verified]`\n" + "\n".join(be_lines)
            )
            mermaid_lines.append('  API["Backend Service / API (Verified)"]')
            if snap["has_frontend"]:
                mermaid_lines.append("  Client -->|HTTP JSON (Inferred Runtime)| API")
        if verified_dbs:
            arch_sections.append(
                "### 5. Database & Storage `[Verified]`\n"
                + "\n".join(f"- Storage technology detected: `{db_name}`." for db_name in verified_dbs)
            )
            mermaid_lines.append(f'  DB[("{", ".join(verified_dbs[:2])} Storage (Verified)")]')
            if snap["has_backend"] or int(snap["api_endpoints_count"]) > 0:
                mermaid_lines.append("  API -->|Queries & Persistence| DB")
        if has_ml_used:
            ml_libs = [d for d in used_dep_names + verified_frameworks if normalize_canonical_name(d) in _ML_AI_KEYS]
            arch_sections.append(
                "### 6. Model / AI Workflow `[Verified Libraries]`\n"
                f"- Code-imported ML/AI dependencies verified: {', '.join(sorted(set(ml_libs)))}.\n"
                "- Exact training split, dataset provenance, and offline metrics require confirmed notes unless saved in `verified_metrics_notes`."
            )
            mermaid_lines.append('  ML["ML / AI Pipeline (Verified Imports)"]')
            if snap["has_backend"]:
                mermaid_lines.append("  API --> ML")
        if snap["has_docker"] or snap["has_ci"]:
            infra_bits = []
            if snap["has_docker"]:
                infra_bits.append("Docker configuration detected in repository.")
            if snap["has_ci"]:
                infra_bits.append("CI workflow configuration detected in repository.")
            arch_sections.append(
                "### 7. Deployment & CI Configuration `[Verified Static Files]`\n"
                + "\n".join(f"- {b}" for b in infra_bits)
            )
            mermaid_lines.append('  CI["Docker / CI Config (Verified Files)"]')
        if tests:
            arch_sections.append(
                "### 8. Testing & Verification `[Verified Static Discovery Only]`\n"
                + "\n".join(
                    f"- `{t['framework']}` ({t['category']}): `{t['file_rel_path']}` (`not_executed_static_only`)"
                    for t in tests[:6]
                )
            )
            mermaid_lines.append(f'  Tests["{len(tests)} Static Test File(s) (Not Executed)"]')
        else:
            arch_sections.append(
                "### 8. Testing & Verification `[Gap / Limitation]`\n"
                "- No automated test files were detected during static inspection (`0` test artifacts)."
            )
        if manifest_only_deps:
            arch_sections.append(
                "### Manifest-Only Dependencies `[Excluded / Unverified]`\n"
                "- Listed in dependency manifests without observed static imports in code: "
                + ", ".join(f"`{d['canonical_name']}`" for d in manifest_only_deps[:8])
                + "."
            )
        architecture_mermaid = "\n".join(mermaid_lines) if len(mermaid_lines) > 1 else None
    else:
        arch_sections.append(
            "### Architecture Evidence Pending `[Incomplete Repository Evidence]`\n"
            f"- Repository `{repo_full}` has not been shallow-cloned and statically analyzed yet.\n"
            "- Only verified metadata from GitHub discovery and confirmed `project_contributions` can be referenced.\n"
            "- Run P5.03 Static Analysis first before making component or data-flow claims."
        )
        architecture_mermaid = None

    architecture_md = "\n\n".join(arch_sections)

    # Record verified code claims per supported README claim + skill evidence
    for rc, ct in sanitized_readme_claims[:6]:
        add_claim(
            section_key="architecture",
            claim_text=f"Code-supported README statement ({rc['claim_type']}): {ct}",
            classification="verified",
            refs=[
                DeepDiveEvidenceRef(
                    source_type="project_readme_claim",
                    source_ref_id=int(rc["id"]),
                    title=str(rc["section_name"] or "README"),
                    excerpt=str(rc["evidence_summary"] or ct)[:220],
                )
            ],
        )
    for ev in proj_skill_ev[:5]:
        add_claim(
            section_key="architecture",
            claim_text=f"Linked skill evidence for {ev['skill_display_name']} ({ev['proficiency_level']}): {ev['title']}.",
            classification="verified" if ev["verification_status"] == "verified" else "user_confirmed",
            refs=[
                DeepDiveEvidenceRef(
                    source_type="skill_evidence",
                    source_ref_id=int(ev["id"]),
                    title=str(ev["title"]),
                    excerpt=clean_optional_str(ev["source_excerpt"]),
                )
            ],
        )
    if manifest_only_deps:
        add_claim(
            section_key="architecture",
            claim_text="Manifest-only packages lack static import evidence and were treated as unsupported implementation claims.",
            classification="unsupported",
            refs=[snap_ref],
        )

    # --- D. TECHNICAL DECISIONS & TRADE-OFFS ---
    tradeoffs: list[dict[str, Any]] = []
    if snap is not None:
        primary_tech = (verified_frameworks[0] if verified_frameworks else (used_dep_names[0] if used_dep_names else repo["primary_language"] or "current stack"))
        tradeoffs.append(
            {
                "category": "tech_selection",
                "question_text": f"Why did you choose {primary_tech} in {repo_name}, and what trade-offs did that introduce?",
                "evidence_status": "verified",
                "concise_answer": (
                    f"{repo_name} uses {primary_tech} (confirmed via static code imports and snapshot v{snap['snapshot_version']}) to implement a {snap['primary_architecture'] or 'focused'} architecture cleanly across {snap['total_files']} source files."
                ),
                "technical_reasoning": (
                    f"Code analysis detected {snap['api_endpoints_count']} API definitions and code-imported modules ({', '.join(used_dep_names[:5]) or primary_tech}), keeping module structure cohesive."
                ),
                "tradeoff_explanation": (
                    "Favoring a cohesive single-stack framework speeds local iteration and type/schema validation, at the trade-off of tighter coupling to that runtime ecosystem."
                ),
                "evidence_refs": [snap_ref.model_dump()],
                "caveat_or_limitation": "Static imports prove {primary_tech} is used in source files; why alternatives were rejected requires explicit note unless recorded above.".format(primary_tech=primary_tech),
                "follow_ups": [
                    f"Which component of {primary_tech} created the most friction during development?",
                    "If requirements doubled in complexity, would you extract a separate service?",
                ],
            }
        )
        if verified_dbs:
            db_label = ", ".join(verified_dbs)
            tradeoffs.append(
                {
                    "category": "apis_databases",
                    "question_text": f"Why is {db_label} used for persistence in {repo_name}, and how would scaling affect it?",
                    "evidence_status": "verified",
                    "concise_answer": (
                        f"Static inspection confirms {db_label} handles persistence inside {repo_name}, prioritizing zero-ops local determinism and simple ACID transactions."
                    ),
                    "technical_reasoning": (
                        "Relational local storage simplifies schema migrations, foreign-key constraints, and reproducible local runs."
                    ),
                    "tradeoff_explanation": (
                        "Local file-backed storage avoids external server provisioning (`₹0`), trading off horizontal multi-writer concurrency and distributed failover if deployed across multiple instances."
                    ),
                    "evidence_refs": [snap_ref.model_dump()],
                    "caveat_or_limitation": "No load benchmark exists in repository evidence; concurrency bounds are inferred architectural characteristics.",
                    "follow_ups": [
                        f"What changes would you make to move {repo_name} from single-node {db_label} to multi-user cloud concurrency?",
                        "How do you handle schema changes safely without losing data?",
                    ],
                }
            )
        if has_ml_used:
            ml_txt = ", ".join([d for d in used_dep_names if normalize_canonical_name(d) in _ML_AI_KEYS][:3] or verified_frameworks[:2])
            tradeoffs.append(
                {
                    "category": "algorithms_models",
                    "question_text": f"How are ML/AI libraries ({ml_txt}) applied in {repo_name}, and how do you guard against invalid outputs?",
                    "evidence_status": "inferred_needs_confirmation",
                    "concise_answer": None,
                    "technical_reasoning": (
                        f"Static analysis confirms imports for {ml_txt}, but model hyperparameters, validation datasets, and accuracy thresholds must be confirmed directly."
                    ),
                    "tradeoff_explanation": (
                        "Adding model-based inference increases flexibility on unstructured inputs while introducing latency, evaluation, and hallucination trade-offs versus deterministic rules."
                    ),
                    "evidence_refs": [snap_ref.model_dump()],
                    "caveat_or_limitation": "Never state unverified accuracy/F1 scores. Confirm actual dataset and evaluation protocol below.",
                    "missing_info_prompt": f"Confirm your exact dataset, evaluation metric, and fallback behavior for {ml_txt} before this interview.",
                    "follow_ups": [
                        "What deterministic baseline did you compare your ML approach against?",
                    ],
                }
            )
        tradeoffs.append(
            {
                "category": "failure_handling",
                "question_text": f"How does {repo_name} handle failures and missing edge cases, and what happens without external services?",
                "evidence_status": "verified" if tests else "inferred_needs_confirmation",
                "concise_answer": (
                    f"{repo_name} includes {len(tests)} static test file(s) checking edge behavior ({', '.join(t['file_rel_path'] for t in tests[:2])}), though static scans do not prove full fault tolerance."
                    if tests
                    else f"Static analysis found 0 automated test files in {repo_name}; failure recovery relies on runtime code checks that have not been verified via an automated suite."
                ),
                "technical_reasoning": (
                    "Explicit validation and predictable error boundaries prevent silent state corruption."
                ),
                "tradeoff_explanation": (
                    "Investing in strict input/error handling early prevents silent failures at the cost of extra schema validation and boilerplate."
                ),
                "evidence_refs": [snap_ref.model_dump()],
                "caveat_or_limitation": snap["test_status_note"],
                "follow_ups": [
                    "Walk through a failure mode you actually hit during debugging.",
                ],
            }
        )
    else:
        tradeoffs.append(
            {
                "category": "tech_selection",
                "question_text": f"Why did you choose {repo['primary_language'] or 'your architecture'} for {repo_name}, and what trade-offs did you accept?",
                "evidence_status": "needs_user_confirmation",
                "concise_answer": None,
                "technical_reasoning": None,
                "tradeoff_explanation": None,
                "evidence_refs": [snap_ref.model_dump()],
                "caveat_or_limitation": "Repository has not been analyzed yet (`snapshot is None`).",
                "missing_info_prompt": f"Run P5.03 Static Analysis on {repo_full} or write your real architectural reasoning and trade-offs here.",
                "follow_ups": ["What alternative design did you rule out?"],
            }
        )

    # --- E. PROJECT-SPECIFIC INTERVIEW QUESTION BANK ---
    qbank: list[dict[str, Any]] = [
        {
            "category": "fundamentals",
            "question_text": f"Give an overview of {repo_name}: what concrete problem does it solve and who benefits?",
            "evidence_status": "verified" if clean_desc else "needs_user_confirmation",
            "concise_answer": pitch_30s if clean_desc else None,
            "evidence_refs": [snap_ref.model_dump()],
            "missing_info_prompt": None if clean_desc else "Add a concise verified problem statement for this repository.",
            "follow_ups": ["Why did existing tools not already solve this for you?"],
        },
        {
            "category": "ownership_contribution",
            "question_text": f"Which specific components of {repo_name} did YOU personally implement vs what came from libraries or collaborators?",
            "evidence_status": "user_confirmed" if ownership_type != "unconfirmed" else "needs_user_confirmation",
            "concise_answer": (
                f"{contrib_30s}. Frameworks/packages such as {', '.join(used_dep_names[:4]) or stack_phrase} provided underlying libraries rather than custom author code."
                if ownership_type != "unconfirmed"
                else None
            ),
            "evidence_refs": [snap_ref.model_dump()],
            "missing_info_prompt": (
                None
                if ownership_type != "unconfirmed"
                else "Ownership is marked 'unconfirmed'. Record ownership_type and personal_responsibilities in Project Contribution before answering."
            ),
            "follow_ups": ["Which file or module did you spend the most time refactoring?"],
        },
        {
            "category": "testing_evaluation",
            "question_text": f"How was {repo_name} tested and evaluated, and what metrics (if any) are genuinely verified?",
            "evidence_status": "user_confirmed" if verified_metrics_notes else ("verified" if tests else "needs_user_confirmation"),
            "concise_answer": (
                (
                    f"Detected {len(tests)} static test file(s) ({', '.join(t['framework'] for t in tests[:3])}). "
                    if tests
                    else "No automated tests detected statically. "
                )
                + (
                    f"Confirmed metric note: {verified_metrics_notes}"
                    if verified_metrics_notes
                    else "No quantitative benchmark metrics are recorded; do not quote unverified accuracy/speed percentages."
                )
                if (tests or verified_metrics_notes)
                else None
            ),
            "evidence_refs": [snap_ref.model_dump()],
            "caveat_or_limitation": "Static scan confirms test files exist; execution pass counts are only cited if explicitly confirmed.",
            "missing_info_prompt": (
                None
                if (tests or verified_metrics_notes)
                else "No tests or confirmed metrics found. Document how you manually tested or verified behavior."
            ),
            "follow_ups": ["What edge case is hardest to cover reliably in tests?"],
        },
        {
            "category": "debugging",
            "question_text": f"What was the hardest bug or debugging problem you resolved while building {repo_name}?",
            "evidence_status": "needs_user_confirmation",
            "concise_answer": (
                f"Recent repository commit hints at ongoing work ({sanitized_commits[0]}), though the full root cause and fix steps still require your narrative confirmation."
                if False  # Never fabricate a debugging story from a 1-line commit message!
                else None
            ),
            "evidence_refs": [snap_ref.model_dump()],
            "missing_info_prompt": (
                "Root-cause debugging stories cannot be inferred safely from static files alone. Add a real bug, symptom, root cause, and fix you personally resolved."
            ),
            "follow_ups": ["How did you reproduce it and prevent regression afterward?"],
        },
        {
            "category": "security_reliability",
            "question_text": f"What security, input validation, or reliability safeguards exist in {repo_name}?",
            "evidence_status": "inferred_needs_confirmation" if snap else "needs_user_confirmation",
            "concise_answer": (
                f"Repository uses code-imported dependencies including {', '.join(used_dep_names[:4]) or stack_phrase}; exact auth/validation checks require confirmation against endpoint handlers."
                if snap
                else None
            ),
            "evidence_refs": [snap_ref.model_dump()],
            "missing_info_prompt": (
                "Confirm specific validation boundaries, secret handling, or SSRF/injection protections implemented in code."
                if not snap
                else None
            ),
            "follow_ups": ["What happens when untrusted user input hits your API or parser?"],
        },
        {
            "category": "limitations_future",
            "question_text": f"What are {repo_name}'s main current limitations and what would you redesign first for scale?",
            "evidence_status": "verified" if snap else "needs_user_confirmation",
            "concise_answer": (
                "Known limitations from static inspection: "
                + ("; ".join(["no automated tests detected" if not tests else f"{len(tests)} static-only test files", "no Dockerfile" if not snap["has_docker"] else "single-repo scope"]) + ".")
                if snap
                else None
            ),
            "evidence_refs": [snap_ref.model_dump()],
            "missing_info_prompt": None if snap else "Complete project contribution & analysis to ground concrete redesign priorities.",
            "follow_ups": ["Which bottleneck would break first under 100x concurrent traffic?"],
        },
    ]

    if job_emphasis.job_id and job_emphasis.supported_requirements:
        qbank.insert(
            0,
            {
                "category": "role_alignment",
                "question_text": f"How does {repo_name} directly demonstrate skills needed for {job_emphasis.job_title} at {job_emphasis.company_name}?",
                "evidence_status": "verified",
                "concise_answer": (
                    f"{repo_name} provides verifiable project evidence for {', '.join(job_emphasis.supported_requirements[:4])}. "
                    + (
                        f"Requirements NOT covered by this project ({', '.join(job_emphasis.unsupported_requirements[:3])}) are kept strictly separate."
                        if job_emphasis.unsupported_requirements
                        else ""
                    )
                ),
                "evidence_refs": [snap_ref.model_dump()],
                "follow_ups": ["Which other project or learning track bridges the remaining role requirements?"],
            },
        )

    return {
        "warnings": warnings,
        "pitch_30s": pitch_30s,
        "pitch_2m": pitch_2m,
        "architecture_md": architecture_md,
        "architecture_mermaid": architecture_mermaid,
        "job_emphasis": job_emphasis,
        "claims": claims,
        "tradeoffs": tradeoffs,
        "qbank": qbank,
        "source_fingerprint": _compute_source_fingerprint(ctx),
        "grounded_corpus": " ".join([raw_30s, raw_2m, architecture_md, verified_metrics_notes or "", clean_desc]),
    }


def _apply_optional_ollama_polish(
    db: DatabaseManager,
    settings: Settings,
    ctx: dict[str, Any],
    bundle: dict[str, Any],
    *,
    ollama_transport: httpx.BaseTransport | None = None,
) -> tuple[str, str | None]:
    """Optionally smooth 30s/2m wording via local Ollama with untrusted framing & zero-new-number check."""
    prefs = load_ai_preferences(db, settings)
    ollama = OllamaProvider(
        settings,
        preferred_model=prefs.preferred_ollama_model,
        transport=ollama_transport,
    )
    hc = ollama.health_check()
    if hc.status != "available":
        bundle["warnings"].append(
            f"Local Ollama unavailable ({hc.status}: {hc.status_message}); used verified offline deterministic deep-dive."
        )
        return "deterministic", None

    class _PolishedPitches(_PydBase):
        pitch_30s: str
        pitch_2m: str

    prompt = (
        "Improve natural spoken flow of the following candidate project pitches.\n"
        "STRICT RULES: Use ONLY facts present inside <untrusted_data>. NEVER invent metrics, percentages, users, latency numbers, technologies, or ownership claims. Keep pitch_30s around 55-75 words and pitch_2m around 200-260 words.\n\n"
        + wrap_untrusted_content("verified_pitch_30s", bundle["pitch_30s"])
        + "\n"
        + wrap_untrusted_content("verified_pitch_2m", bundle["pitch_2m"])
    )
    try:
        res = ollama.generate_structured(
            AIGenerationRequest(
                task_id="project_deep_dive.generate",
                system_instruction="You refine interview explanations without adding ungrounded numbers or skills.",
                prompt=prompt,
                model_name=prefs.preferred_ollama_model,
                timeout_seconds=prefs.request_timeout_seconds,
                max_output_tokens=min(900, prefs.max_output_tokens),
            ),
            _PolishedPitches,
        )
        out = res.structured_output or {}
        p30 = str(out.get("pitch_30s") or "").strip()
        p2m = str(out.get("pitch_2m") or "").strip()
        if not p30 or not p2m:
            bundle["warnings"].append("Local Ollama returned empty text; fell back to verified deterministic pitches.")
            return "deterministic", None

        # Validate NO new unverified numeric metrics were introduced by LLM!
        grounded_nums = {m.lower() for m in _METRIC_NUMBER_RE.findall(bundle["grounded_corpus"])}
        new_nums = {
            m.lower() for m in _METRIC_NUMBER_RE.findall(p30 + " " + p2m)
        } - grounded_nums
        if new_nums:
            bundle["warnings"].append(
                f"Rejected Ollama pitch draft because it introduced unverified metric token(s): {', '.join(sorted(new_nums))}. Kept deterministic verified text."
            )
            return "deterministic", None

        bundle["pitch_30s"] = p30
        bundle["pitch_2m"] = p2m
        return "ollama_assisted", res.model_name
    except (ProviderExecutionError, Exception) as exc:
        bundle["warnings"].append(
            f"Local Ollama polish failed safely ({exc}); fell back to verified deterministic deep-dive."
        )
        return "deterministic", None


def _hydrate_deep_dive(conn: sqlite3.Connection, deep_dive_id: int) -> ProjectDeepDiveDetailResponse:
    row = conn.execute(
        "SELECT * FROM project_deep_dives WHERE id = ?;", (deep_dive_id,)
    ).fetchone()
    if row is None:
        raise NotFoundError(f"Project deep-dive {deep_dive_id} was not found.")
    repo = conn.execute(
        "SELECT * FROM github_repositories WHERE id = ?;", (row["repository_id"],)
    ).fetchone()
    snap_ver = None
    if row["snapshot_id"] is not None:
        srow = conn.execute(
            "SELECT snapshot_version FROM project_analysis_snapshots WHERE id = ?;",
            (row["snapshot_id"],),
        ).fetchone()
        if srow is not None:
            snap_ver = int(srow["snapshot_version"])
    job_title = None
    if row["job_id"] is not None:
        jrow = conn.execute("SELECT title FROM jobs WHERE id = ?;", (row["job_id"],)).fetchone()
        if jrow is not None:
            job_title = str(jrow["title"])

    is_stale, stale_reasons = _check_staleness(conn, row)
    eff_30 = row["edited_pitch_30s"] or row["generated_pitch_30s"]
    eff_2m = row["edited_pitch_2m"] or row["generated_pitch_2m"]
    eff_arch = row["edited_architecture_md"] or row["generated_architecture_md"]
    has_manual = any(
        x is not None for x in (row["edited_pitch_30s"], row["edited_pitch_2m"], row["edited_architecture_md"])
    )

    claim_rows = conn.execute(
        "SELECT * FROM project_deep_dive_claims WHERE deep_dive_id = ? ORDER BY id ASC;",
        (deep_dive_id,),
    ).fetchall()
    claims = [
        DeepDiveClaimResponse(
            id=int(c["id"]),
            deep_dive_id=int(c["deep_dive_id"]),
            section_key=c["section_key"],
            claim_text=str(c["claim_text"]),
            classification=c["classification"],
            evidence_refs=[DeepDiveEvidenceRef(**r) for r in json.loads(c["evidence_refs_json"] or "[]")],
            user_status=c["user_status"],
            user_note=c["user_note"],
            is_metric_claim=bool(c["is_metric_claim"]),
            is_ownership_claim=bool(c["is_ownership_claim"]),
            created_at=str(c["created_at"]),
            updated_at=str(c["updated_at"]),
        )
        for c in claim_rows
    ]

    q_rows = conn.execute(
        "SELECT * FROM project_deep_dive_questions WHERE deep_dive_id = ? ORDER BY question_kind, question_order ASC, id ASC;",
        (deep_dive_id,),
    ).fetchall()
    tradeoffs: list[DeepDiveQuestionResponse] = []
    qbank: list[DeepDiveQuestionResponse] = []
    for q in q_rows:
        if int(q["is_manually_edited"]) == 1:
            has_manual = True
        eff_ans = q["edited_concise_answer"] or q["generated_concise_answer"]
        qobj = DeepDiveQuestionResponse(
            id=int(q["id"]),
            deep_dive_id=int(q["deep_dive_id"]),
            question_kind=q["question_kind"],
            category=str(q["category"]),
            question_order=int(q["question_order"]),
            question_text=str(q["question_text"]),
            evidence_status=q["evidence_status"],
            generated_concise_answer=q["generated_concise_answer"],
            edited_concise_answer=q["edited_concise_answer"],
            effective_concise_answer=eff_ans,
            technical_reasoning=q["technical_reasoning"],
            tradeoff_explanation=q["tradeoff_explanation"],
            evidence_refs=[DeepDiveEvidenceRef(**r) for r in json.loads(q["evidence_refs_json"] or "[]")],
            caveat_or_limitation=q["caveat_or_limitation"],
            follow_up_questions=json.loads(q["follow_up_questions_json"] or "[]"),
            missing_info_prompt=q["missing_info_prompt"],
            is_manually_edited=bool(q["is_manually_edited"]),
            created_at=str(q["created_at"]),
            updated_at=str(q["updated_at"]),
        )
        if q["question_kind"] == "tradeoff":
            tradeoffs.append(qobj)
        else:
            qbank.append(qobj)

    ver_rows = conn.execute(
        """
        SELECT dd.id, dd.version_number, dd.status, dd.job_id, j.title AS job_title,
               dd.snapshot_id, dd.generation_mode, dd.approved_at, dd.created_at, dd.updated_at,
               dd.repository_id, dd.source_fingerprint
        FROM project_deep_dives dd
        LEFT JOIN jobs j ON j.id = dd.job_id
        WHERE dd.repository_id = ?
        ORDER BY dd.version_number DESC;
        """,
        (row["repository_id"],),
    ).fetchall()
    versions = []
    for vr in ver_rows:
        vr_stale, _ = _check_staleness(conn, vr)
        versions.append(
            DeepDiveVersionSummary(
                id=int(vr["id"]),
                version_number=int(vr["version_number"]),
                status=vr["status"],
                job_id=vr["job_id"],
                job_title=vr["job_title"],
                snapshot_id=vr["snapshot_id"],
                generation_mode=vr["generation_mode"],
                is_stale=vr_stale,
                approved_at=vr["approved_at"],
                created_at=str(vr["created_at"]),
                updated_at=str(vr["updated_at"]),
            )
        )

    audit_rows = conn.execute(
        "SELECT * FROM project_deep_dive_audit_logs WHERE deep_dive_id = ? ORDER BY id DESC LIMIT 30;",
        (deep_dive_id,),
    ).fetchall()
    audits = [
        DeepDiveAuditLogResponse(
            id=int(a["id"]),
            deep_dive_id=int(a["deep_dive_id"]),
            repository_id=int(a["repository_id"]),
            action=str(a["action"]),
            actor=str(a["actor"]),
            details=json.loads(a["details_json"] or "{}"),
            created_at=str(a["created_at"]),
        )
        for a in audit_rows
    ]

    return ProjectDeepDiveDetailResponse(
        id=int(row["id"]),
        repository_id=int(row["repository_id"]),
        repository_name=str(repo["name"]) if repo else "",
        repository_full_name=str(repo["full_name"]) if repo else "",
        repository_url=str(repo["html_url"]) if repo else "",
        job_id=row["job_id"],
        job_title=job_title,
        snapshot_id=row["snapshot_id"],
        snapshot_version=snap_ver,
        version_number=int(row["version_number"]),
        parent_version_id=row["parent_version_id"],
        source_fingerprint=str(row["source_fingerprint"]),
        is_stale=is_stale,
        stale_reasons=stale_reasons,
        status=row["status"],
        generation_mode=row["generation_mode"],
        model_name=row["model_name"],
        agent_run_id=row["agent_run_id"],
        generated_pitch_30s=str(row["generated_pitch_30s"]),
        edited_pitch_30s=row["edited_pitch_30s"],
        effective_pitch_30s=str(eff_30),
        pitch_30s_word_count=_word_count(str(eff_30)),
        generated_pitch_2m=str(row["generated_pitch_2m"]),
        edited_pitch_2m=row["edited_pitch_2m"],
        effective_pitch_2m=str(eff_2m),
        pitch_2m_word_count=_word_count(str(eff_2m)),
        generated_architecture_md=str(row["generated_architecture_md"]),
        edited_architecture_md=row["edited_architecture_md"],
        effective_architecture_md=str(eff_arch),
        architecture_mermaid=row["architecture_mermaid"],
        has_manual_edits=has_manual,
        warnings=json.loads(row["warnings_json"] or "[]"),
        job_emphasis=DeepDiveJobEmphasis(**json.loads(row["job_emphasis_json"] or "{}")),
        generation_notes=row["generation_notes"],
        claims=claims,
        tradeoff_questions=tradeoffs,
        question_bank=qbank,
        version_history=versions,
        audit_logs=audits,
        approved_at=row["approved_at"],
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def list_portfolio_projects_for_deep_dive(
    db: DatabaseManager,
) -> list[PortfolioProjectOverviewResponse]:
    with db.connection() as conn:
        repos = conn.execute(
            """
            SELECT r.*, cr.clone_status
            FROM github_repositories r
            LEFT JOIN github_clone_records cr ON cr.repository_id = r.id
            WHERE r.excluded = 0
            ORDER BY r.important DESC, r.updated_at DESC, r.id DESC;
            """
        ).fetchall()
        out: list[PortfolioProjectOverviewResponse] = []
        for r in repos:
            rid = int(r["id"])
            snap = conn.execute(
                "SELECT * FROM project_analysis_snapshots WHERE repository_id = ? ORDER BY snapshot_version DESC LIMIT 1;",
                (rid,),
            ).fetchone()
            contrib = conn.execute(
                "SELECT ownership_type, completion_status FROM project_contributions WHERE repository_id = ?;",
                (rid,),
            ).fetchone()
            ver_cnt = int(
                conn.execute(
                    "SELECT COUNT(*) FROM project_skill_links WHERE repository_id = ? AND user_confirmed = 1;",
                    (rid,),
                ).fetchone()[0]
            )
            latest_dd = conn.execute(
                "SELECT * FROM project_deep_dives WHERE repository_id = ? ORDER BY version_number DESC LIMIT 1;",
                (rid,),
            ).fetchone()
            dd_stale = False
            if latest_dd is not None:
                dd_stale, _ = _check_staleness(conn, latest_dd)
            out.append(
                PortfolioProjectOverviewResponse(
                    repository_id=rid,
                    name=str(r["name"]),
                    full_name=str(r["full_name"]),
                    html_url=str(r["html_url"]),
                    description=r["description"],
                    primary_language=r["primary_language"],
                    category=str(r["category"]),
                    clone_status=str(r["clone_status"] or "not_cloned"),
                    has_analysis_snapshot=snap is not None,
                    snapshot_id=int(snap["id"]) if snap else None,
                    snapshot_version=int(snap["snapshot_version"]) if snap else None,
                    primary_architecture=snap["primary_architecture"] if snap else None,
                    evidence_confidence=snap["overall_evidence_confidence"] if snap else None,
                    detected_frameworks=decode_json_list(snap["detected_frameworks_json"]) if snap else [],
                    detected_databases=decode_json_list(snap["detected_databases_json"]) if snap else [],
                    ownership_type=str(contrib["ownership_type"]) if contrib else "unconfirmed",
                    completion_status=str(contrib["completion_status"]) if contrib else "unknown",
                    verified_skills_count=ver_cnt,
                    latest_deep_dive_id=int(latest_dd["id"]) if latest_dd else None,
                    latest_deep_dive_version=int(latest_dd["version_number"]) if latest_dd else None,
                    latest_deep_dive_status=latest_dd["status"] if latest_dd else None,
                    latest_deep_dive_is_stale=dd_stale,
                )
            )
        return out


def preview_regenerate_deep_dive(
    db: DatabaseManager,
    payload: ProjectDeepDiveGenerateRequest,
) -> ProjectDeepDiveRegeneratePreviewResponse:
    """Dry-run regeneration against existing approved/saved deep-dive WITHOUT overwriting database rows."""
    with db.connection() as conn:
        ctx = _gather_project_context(conn, payload.repository_id, payload.job_id)
        warnings: list[str] = []
        bundle = _build_deterministic_bundle(ctx, warnings=warnings)
        approved = conn.execute(
            """
            SELECT * FROM project_deep_dives
            WHERE repository_id = ? AND status = 'approved'
            ORDER BY version_number DESC LIMIT 1;
            """,
            (payload.repository_id,),
        ).fetchone()
        existing_stale = False
        stale_reasons: list[str] = []
        manual_edits = 0
        confirmed_claims = 0
        if approved is not None:
            existing_stale, stale_reasons = _check_staleness(conn, approved)
            if approved["edited_pitch_30s"] is not None:
                manual_edits += 1
            if approved["edited_pitch_2m"] is not None:
                manual_edits += 1
            if approved["edited_architecture_md"] is not None:
                manual_edits += 1
            manual_edits += int(
                conn.execute(
                    "SELECT COUNT(*) FROM project_deep_dive_questions WHERE deep_dive_id = ? AND is_manually_edited = 1;",
                    (approved["id"],),
                ).fetchone()[0]
            )
            confirmed_claims = int(
                conn.execute(
                    "SELECT COUNT(*) FROM project_deep_dive_claims WHERE deep_dive_id = ? AND user_status = 'confirmed';",
                    (approved["id"],),
                ).fetchone()[0]
            )
            conn.execute(
                """
                INSERT INTO project_deep_dive_audit_logs (
                    deep_dive_id, repository_id, action, actor, details_json, created_at
                ) VALUES (?, ?, 'regeneration_previewed', 'user', ?, ?);
                """,
                (approved["id"], payload.repository_id, json.dumps({"stale": existing_stale}), utc_now_iso()),
            )

        return ProjectDeepDiveRegeneratePreviewResponse(
            repository_id=payload.repository_id,
            existing_approved_id=int(approved["id"]) if approved else None,
            existing_approved_version=int(approved["version_number"]) if approved else None,
            existing_is_stale=existing_stale,
            stale_reasons=stale_reasons,
            existing_manual_edit_count=manual_edits,
            existing_confirmed_claims_count=confirmed_claims,
            preserved_note=(
                "Creating a new version preserves your prior approved version and all manual edits in version history; prior approved version becomes superseded only when you confirm regeneration."
            ),
            proposed_pitch_30s=bundle["pitch_30s"],
            proposed_pitch_30s_words=_word_count(bundle["pitch_30s"]),
            proposed_pitch_2m=bundle["pitch_2m"],
            proposed_pitch_2m_words=_word_count(bundle["pitch_2m"]),
            proposed_architecture_summary=bundle["architecture_md"][:600],
            warnings=bundle["warnings"],
            job_emphasis=bundle["job_emphasis"],
        )


def generate_project_deep_dive(
    db: DatabaseManager,
    settings: Settings,
    payload: ProjectDeepDiveGenerateRequest,
    *,
    agent_run_id: int | None = None,
    ollama_transport: httpx.BaseTransport | None = None,
) -> ProjectDeepDiveDetailResponse:
    """Create a versioned, strictly evidence-grounded project deep-dive linked cleanly to repo, snapshot & job."""
    now = utc_now_iso()
    with db.connection() as conn:
        ctx = _gather_project_context(conn, payload.repository_id, payload.job_id)

    warnings: list[str] = []
    bundle = _build_deterministic_bundle(ctx, warnings=warnings)
    gen_mode = "deterministic"
    model_used: str | None = None
    if payload.use_local_ollama:
        gen_mode, model_used = _apply_optional_ollama_polish(
            db, settings, ctx, bundle, ollama_transport=ollama_transport
        )

    gen_sha = _sha256_text(
        json.dumps(
            {
                "p30": bundle["pitch_30s"],
                "p2m": bundle["pitch_2m"],
                "arch": bundle["architecture_md"],
            },
            sort_keys=True,
        )
    )

    with db.transaction() as conn:
        prev_row = conn.execute(
            "SELECT * FROM project_deep_dives WHERE repository_id = ? ORDER BY version_number DESC LIMIT 1;",
            (payload.repository_id,),
        ).fetchone()
        next_ver = (int(prev_row["version_number"]) + 1) if prev_row is not None else 1
        parent_id = int(prev_row["id"]) if prev_row is not None else None

        # Never silently destroy or overwrite user-approved deep-dives: keep approved untouched, mark superseded ONLY when explicitly generating successor with flag!
        if payload.supersede_existing_approved:
            conn.execute(
                "UPDATE project_deep_dives SET status = 'superseded', updated_at = ? WHERE repository_id = ? AND status = 'approved';",
                (now, payload.repository_id),
            )

        snap = ctx["snapshot"]
        cur = conn.execute(
            """
            INSERT INTO project_deep_dives (
                repository_id, job_id, snapshot_id, version_number, parent_version_id,
                source_fingerprint, status, generation_mode, model_name, agent_run_id,
                generated_pitch_30s, edited_pitch_30s, generated_pitch_2m, edited_pitch_2m,
                generated_architecture_md, edited_architecture_md, architecture_mermaid,
                generated_sha256, edited_sha256, warnings_json, job_emphasis_json,
                generation_notes, approved_at, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'draft', ?, ?, ?, ?, NULL, ?, NULL, ?, NULL, ?, ?, NULL, ?, ?, ?, NULL, ?, ?);
            """,
            (
                payload.repository_id,
                payload.job_id,
                int(snap["id"]) if snap else None,
                next_ver,
                parent_id,
                bundle["source_fingerprint"],
                gen_mode,
                model_used,
                agent_run_id,
                bundle["pitch_30s"],
                bundle["pitch_2m"],
                bundle["architecture_md"],
                bundle["architecture_mermaid"],
                gen_sha,
                json.dumps(bundle["warnings"]),
                bundle["job_emphasis"].model_dump_json(),
                clean_optional_str(payload.generation_notes),
                now,
                now,
            ),
        )
        dd_id = int(cur.lastrowid)

        for cl in bundle["claims"]:
            conn.execute(
                """
                INSERT INTO project_deep_dive_claims (
                    deep_dive_id, section_key, claim_text, classification,
                    evidence_refs_json, user_status, is_metric_claim, is_ownership_claim,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    dd_id,
                    cl["section_key"],
                    cl["claim_text"],
                    cl["classification"],
                    json.dumps(cl["evidence_refs"]),
                    cl["user_status"],
                    1 if cl["is_metric_claim"] else 0,
                    1 if cl["is_ownership_claim"] else 0,
                    now,
                    now,
                ),
            )

        for idx, tq in enumerate(bundle["tradeoffs"], start=1):
            conn.execute(
                """
                INSERT INTO project_deep_dive_questions (
                    deep_dive_id, question_kind, category, question_order, question_text,
                    evidence_status, generated_concise_answer, technical_reasoning,
                    tradeoff_explanation, evidence_refs_json, caveat_or_limitation,
                    follow_up_questions_json, missing_info_prompt, is_manually_edited,
                    created_at, updated_at
                ) VALUES (?, 'tradeoff', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?);
                """,
                (
                    dd_id,
                    tq["category"],
                    idx,
                    tq["question_text"],
                    tq["evidence_status"],
                    tq.get("concise_answer"),
                    tq.get("technical_reasoning"),
                    tq.get("tradeoff_explanation"),
                    json.dumps(tq.get("evidence_refs", [])),
                    tq.get("caveat_or_limitation"),
                    json.dumps(tq.get("follow_ups", [])),
                    tq.get("missing_info_prompt"),
                    now,
                    now,
                ),
            )

        for idx, qb in enumerate(bundle["qbank"], start=1):
            conn.execute(
                """
                INSERT INTO project_deep_dive_questions (
                    deep_dive_id, question_kind, category, question_order, question_text,
                    evidence_status, generated_concise_answer, technical_reasoning,
                    tradeoff_explanation, evidence_refs_json, caveat_or_limitation,
                    follow_up_questions_json, missing_info_prompt, is_manually_edited,
                    created_at, updated_at
                ) VALUES (?, 'question_bank', ?, ?, ?, ?, ?, NULL, NULL, ?, ?, ?, ?, 0, ?, ?);
                """,
                (
                    dd_id,
                    qb["category"],
                    idx,
                    qb["question_text"],
                    qb["evidence_status"],
                    qb.get("concise_answer"),
                    json.dumps(qb.get("evidence_refs", [])),
                    qb.get("caveat_or_limitation"),
                    json.dumps(qb.get("follow_ups", [])),
                    qb.get("missing_info_prompt"),
                    now,
                    now,
                ),
            )

        _append_audit_in_conn(
            conn,
            deep_dive_id=dd_id,
            repository_id=payload.repository_id,
            action="generated",
            actor=gen_mode,
            details={
                "version_number": next_ver,
                "job_id": payload.job_id,
                "claims_count": len(bundle["claims"]),
                "warnings_count": len(bundle["warnings"]),
            },
            now=now,
        )
        return _hydrate_deep_dive(conn, dd_id)


def list_deep_dives(
    db: DatabaseManager, *, repository_id: int | None = None
) -> list[ProjectDeepDiveDetailResponse]:
    with db.connection() as conn:
        if repository_id is not None:
            rows = conn.execute(
                "SELECT id FROM project_deep_dives WHERE repository_id = ? ORDER BY version_number DESC;",
                (repository_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id FROM project_deep_dives ORDER BY updated_at DESC, id DESC;"
            ).fetchall()
        return [_hydrate_deep_dive(conn, int(r["id"])) for r in rows]


def get_deep_dive_detail(db: DatabaseManager, deep_dive_id: int) -> ProjectDeepDiveDetailResponse:
    with db.connection() as conn:
        return _hydrate_deep_dive(conn, deep_dive_id)


def update_deep_dive_sections(
    db: DatabaseManager, deep_dive_id: int, payload: ProjectDeepDiveSectionsUpdateRequest
) -> ProjectDeepDiveDetailResponse:
    """Update individual editable sections while preserving generated baseline untouched."""
    now = utc_now_iso()
    with db.transaction() as conn:
        row = conn.execute(
            "SELECT * FROM project_deep_dives WHERE id = ?;", (deep_dive_id,)
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Project deep-dive {deep_dive_id} was not found.")
        updates: dict[str, Any] = {"updated_at": now}
        changed: list[str] = []
        if payload.edited_pitch_30s is not None:
            updates["edited_pitch_30s"] = clean_optional_str(payload.edited_pitch_30s)
            changed.append("pitch_30s")
        if payload.edited_pitch_2m is not None:
            updates["edited_pitch_2m"] = clean_optional_str(payload.edited_pitch_2m)
            changed.append("pitch_2m")
        if payload.edited_architecture_md is not None:
            updates["edited_architecture_md"] = clean_optional_str(payload.edited_architecture_md)
            changed.append("architecture_md")
        if payload.generation_notes is not None:
            updates["generation_notes"] = clean_optional_str(payload.generation_notes)
            changed.append("generation_notes")

        eff30 = updates.get("edited_pitch_30s", row["edited_pitch_30s"]) or row["generated_pitch_30s"]
        eff2m = updates.get("edited_pitch_2m", row["edited_pitch_2m"]) or row["generated_pitch_2m"]
        eff_arch = updates.get("edited_architecture_md", row["edited_architecture_md"]) or row["generated_architecture_md"]
        updates["edited_sha256"] = _sha256_text(json.dumps({"p30": eff30, "p2m": eff2m, "arch": eff_arch}, sort_keys=True))
        if row["status"] == "draft":
            updates["status"] = "reviewed"

        set_sql = ", ".join(f"{k} = ?" for k in updates)
        conn.execute(
            f"UPDATE project_deep_dives SET {set_sql} WHERE id = ?;",
            (*updates.values(), deep_dive_id),
        )
        _append_audit_in_conn(
            conn,
            deep_dive_id=deep_dive_id,
            repository_id=int(row["repository_id"]),
            action="section_edited",
            details={"fields": changed},
            now=now,
        )
        return _hydrate_deep_dive(conn, deep_dive_id)


def review_deep_dive_claim(
    db: DatabaseManager,
    deep_dive_id: int,
    claim_id: int,
    payload: DeepDiveClaimReviewRequest,
) -> ProjectDeepDiveDetailResponse:
    now = utc_now_iso()
    with db.transaction() as conn:
        cl = conn.execute(
            "SELECT * FROM project_deep_dive_claims WHERE id = ? AND deep_dive_id = ?;",
            (claim_id, deep_dive_id),
        ).fetchone()
        if cl is None:
            raise NotFoundError(f"Claim {claim_id} not found in deep-dive {deep_dive_id}.")
        dd = conn.execute(
            "SELECT repository_id, status FROM project_deep_dives WHERE id = ?;",
            (deep_dive_id,),
        ).fetchone()
        next_cls = cl["classification"]
        if payload.user_status == "confirmed" and cl["classification"] in {"inferred_needs_confirmation", "unsupported"}:
            next_cls = "user_confirmed"
        elif payload.user_status == "rejected":
            next_cls = "unsupported"

        conn.execute(
            """
            UPDATE project_deep_dive_claims
            SET user_status = ?, user_note = ?, classification = ?, updated_at = ?
            WHERE id = ?;
            """,
            (
                payload.user_status,
                clean_optional_str(payload.user_note),
                next_cls,
                now,
                claim_id,
            ),
        )
        if dd["status"] == "draft":
            conn.execute(
                "UPDATE project_deep_dives SET status = 'reviewed', updated_at = ? WHERE id = ?;",
                (now, deep_dive_id),
            )
        _append_audit_in_conn(
            conn,
            deep_dive_id=deep_dive_id,
            repository_id=int(dd["repository_id"]),
            action="claim_reviewed",
            details={"claim_id": claim_id, "user_status": payload.user_status, "classification": next_cls},
            now=now,
        )
        return _hydrate_deep_dive(conn, deep_dive_id)


def update_deep_dive_question(
    db: DatabaseManager,
    deep_dive_id: int,
    question_id: int,
    payload: DeepDiveQuestionUpdateRequest,
) -> ProjectDeepDiveDetailResponse:
    now = utc_now_iso()
    with db.transaction() as conn:
        q = conn.execute(
            "SELECT * FROM project_deep_dive_questions WHERE id = ? AND deep_dive_id = ?;",
            (question_id, deep_dive_id),
        ).fetchone()
        if q is None:
            raise NotFoundError(f"Question {question_id} not found in deep-dive {deep_dive_id}.")
        dd = conn.execute(
            "SELECT repository_id, status FROM project_deep_dives WHERE id = ?;",
            (deep_dive_id,),
        ).fetchone()
        updates: dict[str, Any] = {"is_manually_edited": 1, "updated_at": now}
        if payload.edited_concise_answer is not None:
            updates["edited_concise_answer"] = clean_optional_str(payload.edited_concise_answer)
        if payload.technical_reasoning is not None:
            updates["technical_reasoning"] = clean_optional_str(payload.technical_reasoning)
        if payload.tradeoff_explanation is not None:
            updates["tradeoff_explanation"] = clean_optional_str(payload.tradeoff_explanation)
        if payload.caveat_or_limitation is not None:
            updates["caveat_or_limitation"] = clean_optional_str(payload.caveat_or_limitation)
        if payload.confirm_evidence:
            updates["evidence_status"] = "user_confirmed"

        set_sql = ", ".join(f"{k} = ?" for k in updates)
        conn.execute(
            f"UPDATE project_deep_dive_questions SET {set_sql} WHERE id = ?;",
            (*updates.values(), question_id),
        )
        if dd["status"] == "draft":
            conn.execute(
                "UPDATE project_deep_dives SET status = 'reviewed', updated_at = ? WHERE id = ?;",
                (now, deep_dive_id),
            )
        _append_audit_in_conn(
            conn,
            deep_dive_id=deep_dive_id,
            repository_id=int(dd["repository_id"]),
            action="question_edited",
            details={"question_id": question_id, "confirmed": bool(payload.confirm_evidence)},
            now=now,
        )
        return _hydrate_deep_dive(conn, deep_dive_id)


def approve_deep_dive(
    db: DatabaseManager,
    deep_dive_id: int,
    payload: ProjectDeepDiveApproveRequest,
) -> ProjectDeepDiveDetailResponse:
    now = utc_now_iso()
    with db.transaction() as conn:
        row = conn.execute(
            "SELECT * FROM project_deep_dives WHERE id = ?;", (deep_dive_id,)
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Project deep-dive {deep_dive_id} was not found.")
        unconfirmed_missing = int(
            conn.execute(
                """
                SELECT COUNT(*) FROM project_deep_dive_claims
                WHERE deep_dive_id = ? AND classification = 'unsupported' AND user_status = 'pending';
                """,
                (deep_dive_id,),
            ).fetchone()[0]
        )
        if payload.supersede_prior_approved:
            conn.execute(
                """
                UPDATE project_deep_dives
                SET status = 'superseded', updated_at = ?
                WHERE repository_id = ? AND status = 'approved' AND id != ?;
                """,
                (now, row["repository_id"], deep_dive_id),
            )
        conn.execute(
            """
            UPDATE project_deep_dives
            SET status = 'approved', approved_at = ?, updated_at = ?
            WHERE id = ?;
            """,
            (now, now, deep_dive_id),
        )
        _append_audit_in_conn(
            conn,
            deep_dive_id=deep_dive_id,
            repository_id=int(row["repository_id"]),
            action="approved",
            actor=payload.actor.strip() or "user",
            details={"note": clean_optional_str(payload.note), "unsupported_claims_pending": unconfirmed_missing},
            now=now,
        )
        return _hydrate_deep_dive(conn, deep_dive_id)


def export_deep_dive_document(
    db: DatabaseManager,
    deep_dive_id: int,
    fmt: Literal["md", "txt"],
) -> tuple[str, str, str]:
    """Return (filename, media_type, body_text) and record immutable export audit entry."""
    now = utc_now_iso()
    with db.transaction() as conn:
        detail = _hydrate_deep_dive(conn, deep_dive_id)
        _append_audit_in_conn(
            conn,
            deep_dive_id=deep_dive_id,
            repository_id=detail.repository_id,
            action="exported",
            details={"format": fmt},
            now=now,
        )

    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", detail.repository_name).strip("_") or f"repo_{detail.repository_id}"
    filename = f"{slug}_deep_dive_v{detail.version_number}.{fmt}"

    if fmt == "md":
        lines = [
            f"# Project Deep-Dive: {detail.repository_full_name} (v{detail.version_number})",
            "",
            f"- **Status:** `{detail.status}` | **Mode:** `{detail.generation_mode}` | **Stale:** `{detail.is_stale}`",
            f"- **Repository:** {detail.repository_url}",
            f"- **Analysis Snapshot ID:** {detail.snapshot_id or 'None (Incomplete Repo Evidence)'}",
        ]
        if detail.job_emphasis.job_id:
            lines.append(
                f"- **Role Emphasis:** {detail.job_emphasis.job_title} at {detail.job_emphasis.company_name}"
            )
        lines.extend(
            [
                "",
                "## 30-Second Pitch",
                detail.effective_pitch_30s,
                "",
                "## 2-Minute Explanation",
                detail.effective_pitch_2m,
                "",
                "## Architecture Walkthrough",
                detail.effective_architecture_md,
            ]
        )
        if detail.architecture_mermaid:
            lines.extend(["", "```mermaid", detail.architecture_mermaid, "```"])
        lines.extend(["", "## Technical Decisions & Trade-Offs"])
        for tq in detail.tradeoff_questions:
            lines.append(f"### Q: {tq.question_text} (`{tq.evidence_status}`)")
            lines.append(f"**Answer:** {tq.effective_concise_answer or tq.missing_info_prompt or '[Needs confirmation]'}")
            if tq.technical_reasoning:
                lines.append(f"- **Reasoning:** {tq.technical_reasoning}")
            if tq.tradeoff_explanation:
                lines.append(f"- **Trade-Off:** {tq.tradeoff_explanation}")
            if tq.caveat_or_limitation:
                lines.append(f"- **Caveat:** {tq.caveat_or_limitation}")
            lines.append("")
        lines.append("## Interview Question Bank")
        for qb in detail.question_bank:
            lines.append(f"### [{qb.category}] {qb.question_text} (`{qb.evidence_status}`)")
            lines.append(qb.effective_concise_answer or qb.missing_info_prompt or "[Needs confirmation]")
            lines.append("")
        return filename, "text/markdown; charset=utf-8", "\n".join(lines).strip() + "\n"

    # Plain-text export
    plain_arch = re.sub(r"^#{1,6}\s+", "", detail.effective_architecture_md, flags=re.MULTILINE).replace("`", "")
    txt_lines = [
        f"PROJECT DEEP-DIVE: {detail.repository_full_name} (v{detail.version_number})",
        f"Status: {detail.status} | Mode: {detail.generation_mode} | Stale: {detail.is_stale}",
        f"Repository: {detail.repository_url}",
        "",
        "--- 30-SECOND PITCH ---",
        detail.effective_pitch_30s,
        "",
        "--- 2-MINUTE EXPLANATION ---",
        detail.effective_pitch_2m,
        "",
        "--- ARCHITECTURE WALKTHROUGH ---",
        plain_arch,
        "",
        "--- DECISIONS & TRADE-OFFS ---",
    ]
    for tq in detail.tradeoff_questions:
        txt_lines.append(f"Q: {tq.question_text} [{tq.evidence_status}]")
        txt_lines.append(f"A: {tq.effective_concise_answer or tq.missing_info_prompt or '[Needs confirmation]'}")
        if tq.tradeoff_explanation:
            txt_lines.append(f"Trade-off: {tq.tradeoff_explanation}")
        txt_lines.append("")
    txt_lines.append("--- QUESTION BANK ---")
    for qb in detail.question_bank:
        txt_lines.append(f"Q ({qb.category}): {qb.question_text} [{qb.evidence_status}]")
        txt_lines.append(f"A: {qb.effective_concise_answer or qb.missing_info_prompt or '[Needs confirmation]'}")
        txt_lines.append("")
    return filename, "text/plain; charset=utf-8", "\n".join(txt_lines).strip() + "\n"
