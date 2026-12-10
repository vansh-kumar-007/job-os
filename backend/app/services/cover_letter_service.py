"""P7.05B Evidence-Backed Job-Specific Cover Letter Generator & Groundedness Validator."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from typing import Any, Literal

import httpx

from app.core.config import Settings
from app.core.exceptions import BadRequestError, NotFoundError
from app.core.helpers import clean_optional_str, decode_json_list, utc_now_iso
from app.db import DatabaseManager
from app.schemas.cover_letters import (
    CoverLetterApproveRequest,
    CoverLetterAuditLogResponse,
    CoverLetterCompanyClaimCitation,
    CoverLetterEditRequest,
    CoverLetterEvidenceItem,
    CoverLetterGenerateRequest,
    CoverLetterResponse,
    CoverLetterWorkspaceResponse,
)
from app.services.agents.execution_context import (
    detect_prompt_injection_signals,
    wrap_untrusted_content,
)
from app.services.agents.providers.base import AIGenerationRequest, ProviderExecutionError
from app.services.agents.providers.ollama import OllamaProvider
from app.services.agents.provider_router import load_ai_preferences
from app.services.vault import WorkspaceVaultManager, slugify_company_name


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _md_to_plain_text(md_text: str) -> str:
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", md_text)
    text = re.sub(r"\*([^*]+)\*", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1 (\2)", text)
    text = re.sub(r"^#{1,6}\s+", "", text, flags=re.MULTILINE)
    return text.strip() + "\n"


def _append_audit_in_conn(
    conn: sqlite3.Connection,
    *,
    cover_letter_id: int,
    job_id: int,
    action: str,
    actor: str = "user",
    details: dict[str, Any] | None = None,
    now: str | None = None,
) -> int:
    ts = now or utc_now_iso()
    cur = conn.execute(
        """
        INSERT INTO cover_letter_audit_logs (
            cover_letter_id, job_id, action, actor, details_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?);
        """,
        (cover_letter_id, job_id, action, actor, json.dumps(details or {}), ts),
    )
    return int(cur.lastrowid)


def _row_to_audit(row: sqlite3.Row) -> CoverLetterAuditLogResponse:
    try:
        details = json.loads(row["details_json"] or "{}")
    except json.JSONDecodeError:
        details = {}
    return CoverLetterAuditLogResponse(
        id=int(row["id"]),
        cover_letter_id=int(row["cover_letter_id"]),
        job_id=int(row["job_id"]),
        action=row["action"],
        actor=row["actor"],
        details=details if isinstance(details, dict) else {},
        created_at=row["created_at"],
    )


def _row_to_cover_letter(row: sqlite3.Row) -> CoverLetterResponse:
    ev_raw = json.loads(row["evidence_manifest_json"] or "[]")
    cl_raw = json.loads(row["company_claims_json"] or "[]")
    active_md = str(row["user_edited_content_md"] or row["generated_content_md"])
    active_txt = _md_to_plain_text(active_md)
    return CoverLetterResponse(
        id=int(row["id"]),
        job_id=int(row["job_id"]),
        company_id=row["company_id"],
        tailored_version_id=row["tailored_version_id"],
        agent_run_id=row["agent_run_id"],
        version_number=int(row["version_number"]),
        tone=row["tone"],
        provider=row["provider"],
        model_name=row["model_name"],
        candidate_name=row["candidate_name"],
        user_motivation=row["user_motivation"],
        generated_content_md=row["generated_content_md"],
        generated_content_txt=row["generated_content_txt"],
        user_edited_content_md=row["user_edited_content_md"],
        active_content_md=active_md,
        active_content_txt=active_txt,
        generated_sha256=row["generated_sha256"],
        edited_sha256=row["edited_sha256"],
        evidence_manifest=[CoverLetterEvidenceItem(**item) for item in ev_raw],
        company_claims=[CoverLetterCompanyClaimCitation(**c) for c in cl_raw],
        ungrounded_sentences=decode_json_list(row["ungrounded_sentences_json"]),
        warnings=decode_json_list(row["warnings_json"]),
        review_status=row["review_status"],
        approved_by_user=bool(row["approved_by_user"]),
        approved_at=row["approved_at"],
        linked_application_id=row["linked_application_id"],
        artifact_folder_rel_path=row["artifact_folder_rel_path"],
        markdown_rel_path=row["markdown_rel_path"],
        text_rel_path=row["text_rel_path"],
        evidence_manifest_rel_path=row["evidence_manifest_rel_path"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _split_sentences(body_text: str) -> list[str]:
    clean = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", body_text)
    raw_lines = [ln.strip() for ln in clean.splitlines() if ln.strip()]
    sentences: list[str] = []
    for ln in raw_lines:
        if ln.startswith(("Dear ", "Sincerely", "Best regards", "Subject:", "#")):
            continue
        if "@" in ln and "|" in ln:
            continue
        for part in re.split(r"(?<=[.!?])\s+", ln):
            p = part.strip()
            if len(p) >= 10:
                sentences.append(p)
    return sentences


def detect_ungrounded_sentences(
    content_md: str,
    *,
    grounded_corpus: str,
    excluded_unverified_claims: list[str],
    forbidden_skills: list[str],
) -> list[str]:
    """Flag sentences containing unverified metrics, excluded claims, or disallowed skills cleanly."""
    corpus_low = grounded_corpus.lower()
    corpus_nums = set(re.findall(r"\b\d+(?:\.\d+)?%?|\$\d+(?:\.\d+)?[kKmMbB]?\b", grounded_corpus))

    ungrounded: list[str] = []
    for sent in _split_sentences(content_md):
        sent_low = sent.lower()
        reasons: list[str] = []

        # 1. Numeric / metric tokens absent from verified corpus
        sent_nums = re.findall(r"\b\d+(?:\.\d+)?%?|\$\d+(?:\.\d+)?[kKmMbB]?\b", sent)
        bad_nums = [n for n in sent_nums if n not in corpus_nums]
        if bad_nums:
            reasons.append(f"ungrounded metric/number {', '.join(bad_nums)}")

        # 2. References explicitly excluded Unverified company research claims
        for excl in excluded_unverified_claims:
            tokens = [t for t in re.findall(r"[a-zA-Z0-9]{4,}", excl.lower()) if t not in {"company", "their", "about", "using", "build", "team"}]
            if len(tokens) >= 3:
                hits = sum(1 for tok in tokens if tok in sent_low)
                if hits >= max(3, int(len(tokens) * 0.6)):
                    reasons.append("echoes excluded Unverified company claim")
                    break

        # 3. Explicitly mentions L0 / rejected unsupported skills
        for sk in forbidden_skills:
            if sk and re.search(rf"\b{re.escape(sk.lower())}\b", sent_low) and not re.search(rf"\b{re.escape(sk.lower())}\b", corpus_low):
                reasons.append(f"mentions unverified/L0 skill '{sk}'")

        # 4. Unsupported marketing hype words absent from corpus
        for hype in ("world-leading", "industry-leading", "100% guarantee", "dream company since"):
            if hype in sent_low and hype not in corpus_low:
                reasons.append(f"unsupported phrase '{hype}'")

        if reasons:
            ungrounded.append(f"{sent} [Flagged: {'; '.join(reasons)}]")
    return ungrounded


def _gather_grounding_context(
    conn: sqlite3.Connection,
    job_id: int,
    payload: CoverLetterGenerateRequest,
) -> dict[str, Any]:
    job_row = conn.execute("SELECT * FROM jobs WHERE id = ?;", (job_id,)).fetchone()
    if job_row is None:
        raise NotFoundError(f"Job {job_id} was not found.")

    profile = conn.execute("SELECT * FROM candidate_profile LIMIT 1;").fetchone()
    educations = conn.execute(
        "SELECT * FROM education_records ORDER BY end_year DESC, start_year DESC;"
    ).fetchall()

    # Resolve tailored resume version (prefer requested -> latest approved/released -> latest built)
    tailored_ver = None
    warnings: list[str] = []
    if payload.tailored_version_id is not None:
        tailored_ver = conn.execute(
            "SELECT * FROM resume_tailored_versions WHERE id = ? AND job_id = ?;",
            (payload.tailored_version_id, job_id),
        ).fetchone()
        if tailored_ver is None:
            raise BadRequestError(
                f"Tailored resume version {payload.tailored_version_id} was not found for job {job_id}."
            )
    else:
        tailored_ver = conn.execute(
            """
            SELECT * FROM resume_tailored_versions
            WHERE job_id = ? AND version_status IN ('released', 'approved')
            ORDER BY version_number DESC, id DESC LIMIT 1;
            """,
            (job_id,),
        ).fetchone()
        if tailored_ver is None:
            warnings.append(
                "No formally approved tailored resume version exists for this job yet; draft grounded directly in verified Career Vault records."
            )

    # Evidence items from P7.02 verified maps + approved tailored changes
    evidence_items: list[CoverLetterEvidenceItem] = []
    seen_keys: set[str] = set()

    if tailored_ver is not None:
        tc_rows = conn.execute(
            """
            SELECT * FROM resume_tailor_changes
            WHERE tailor_run_id = ? AND change_status IN ('approved', 'edited_approved')
            ORDER BY change_order ASC;
            """,
            (tailored_ver["tailor_run_id"],),
        ).fetchall()
        for tc in tc_rows:
            k = f"tailor_{tc['evidence_source_type']}_{tc['evidence_source_ref_id']}_{tc['id']}"
            if k not in seen_keys:
                seen_keys.add(k)
                evidence_items.append(
                    CoverLetterEvidenceItem(
                        evidence_key=k,
                        source_type=str(tc["evidence_source_type"]),
                        source_ref_id=tc["evidence_source_ref_id"],
                        source_title=str(tc["section_name"]),
                        supporting_excerpt=str(tc["evidence_summary"]),
                        jd_requirement_id=tc["jd_requirement_id"],
                        verification_level="user_confirmed",
                    )
                )

    map_rows = conn.execute(
        """
        SELECT m.*, jr.display_label AS req_label
        FROM jd_requirement_evidence_maps m
        LEFT JOIN job_requirements jr ON jr.id = m.requirement_id
        WHERE m.job_id = ?
          AND m.human_review_status != 'rejected'
          AND m.match_classification IN ('direct_evidence', 'partial_evidence')
          AND m.source_type != 'none'
        ORDER BY
            CASE m.match_classification WHEN 'direct_evidence' THEN 0 ELSE 1 END,
            CASE m.human_review_status WHEN 'confirmed' THEN 0 WHEN 'edited' THEN 1 ELSE 2 END,
            m.confidence DESC;
        """,
        (job_id,),
    ).fetchall()
    for m in map_rows:
        k = f"{m['source_type']}_{m['source_ref_id'] or m['id']}"
        if k in seen_keys:
            continue
        seen_keys.add(k)
        evidence_items.append(
            CoverLetterEvidenceItem(
                evidence_key=k,
                source_type=str(m["source_type"]),
                source_ref_id=m["source_ref_id"],
                source_title=str(m["source_title"]),
                supporting_excerpt=str(m["supporting_excerpt"] or m["reason"]),
                jd_requirement_id=m["requirement_id"],
                verification_level=(
                    "user_confirmed"
                    if m["human_review_status"] in {"confirmed", "edited"}
                    else "verified"
                ),
            )
        )

    # Also collect verified Skills >= L2 & analyzed GitHub snapshots & verified Certifications cleanly
    verified_skills = conn.execute(
        "SELECT id, display_name, proficiency_level, category FROM skills WHERE proficiency_level NOT IN ('L0', 'L1') ORDER BY proficiency_level DESC, id ASC;"
    ).fetchall()
    for s in verified_skills[:5]:
        k = f"skill_{s['id']}"
        if k not in seen_keys:
            seen_keys.add(k)
            evidence_items.append(
                CoverLetterEvidenceItem(
                    evidence_key=k,
                    source_type="skill",
                    source_ref_id=int(s["id"]),
                    source_title=f"{s['display_name']} ({s['proficiency_level']})",
                    supporting_excerpt=f"Skill '{s['display_name']}' recorded at {s['proficiency_level']} in {s['category']}.",
                    verification_level="verified",
                )
            )

    analyzed_repos = conn.execute(
        """
        SELECT r.id, r.name, r.html_url, s.summary_text
        FROM github_repositories r
        JOIN project_analysis_snapshots s ON s.repository_id = r.id
        WHERE r.excluded = 0
        ORDER BY s.id DESC;
        """
    ).fetchall()
    for repo in analyzed_repos[:3]:
        k = f"github_{repo['id']}"
        if k not in seen_keys:
            seen_keys.add(k)
            evidence_items.append(
                CoverLetterEvidenceItem(
                    evidence_key=k,
                    source_type="project_snapshot",
                    source_ref_id=int(repo["id"]),
                    source_title=str(repo["name"]),
                    supporting_excerpt=str(repo["summary_text"] or repo["html_url"]),
                    verification_level="verified",
                )
            )

    certs = conn.execute(
        """
        SELECT id, name, issuing_organization, credential_id
        FROM certifications
        WHERE status = 'verified' OR verification_status = 'verified'
        ORDER BY id DESC;
        """
    ).fetchall()
    for c in certs[:3]:
        k = f"cert_{c['id']}"
        if k not in seen_keys:
            seen_keys.add(k)
            evidence_items.append(
                CoverLetterEvidenceItem(
                    evidence_key=k,
                    source_type="certification",
                    source_ref_id=int(c["id"]),
                    source_title=f"{c['name']} ({c['issuing_organization']})",
                    supporting_excerpt=f"Verified certification {c['name']} issued by {c['issuing_organization']}.",
                    verification_level="verified",
                )
            )

    # Rejected / L0 skills forbidden from appearing without evidence
    l0_skills = conn.execute(
        "SELECT display_name FROM skills WHERE proficiency_level = 'L0';"
    ).fetchall()
    rejected_maps = conn.execute(
        """
        SELECT jr.display_label
        FROM jd_requirement_evidence_maps m
        JOIN job_requirements jr ON jr.id = m.requirement_id
        WHERE m.job_id = ? AND (m.human_review_status = 'rejected' OR m.match_classification = 'unsupported');
        """,
        (job_id,),
    ).fetchall()
    forbidden_skills = [str(r["display_name"]) for r in l0_skills] + [
        str(r["display_label"]) for r in rejected_maps
    ]

    # Company research claims (P6.03) respecting Verified / Likely / Unverified!
    claim_citations: list[CoverLetterCompanyClaimCitation] = []
    excluded_unverified_texts: list[str] = []
    if job_row["company_id"] is not None:
        raw_claims = conn.execute(
            """
            SELECT * FROM company_research_claims
            WHERE company_id = ?
              AND verification_status NOT IN ('archived', 'flagged_stale')
            ORDER BY
                CASE confidence_level WHEN 'Verified' THEN 0 WHEN 'Likely' THEN 1 ELSE 2 END,
                id DESC;
            """,
            (job_row["company_id"],),
        ).fetchall()
        for cl in raw_claims:
            conf = str(cl["confidence_level"])
            included = False
            excl_reason: str | None = None
            if conf == "Verified":
                included = True
            elif conf == "Likely":
                if payload.include_likely_company_claims:
                    included = True
                else:
                    excl_reason = "Excluded by candidate setting (include_likely_company_claims=false)."
            else:
                if payload.exclude_unverified_company_claims:
                    included = False
                    excl_reason = "Excluded automatically: confidence_level='Unverified'."
                    excluded_unverified_texts.append(str(cl["claim_text"]))
                else:
                    included = True

            claim_citations.append(
                CoverLetterCompanyClaimCitation(
                    claim_id=int(cl["id"]),
                    claim_category=str(cl["claim_category"]),
                    claim_text=str(cl["claim_text"]),
                    confidence_level=conf,  # type: ignore[arg-type]
                    verification_status=str(cl["verification_status"]),
                    source_url=str(cl["source_url"]),
                    included_in_draft=included,
                    exclusion_reason=excl_reason,
                )
            )
    else:
        warnings.append("Job has no linked company workspace record; company research unavailable.")

    if not any(c.included_in_draft for c in claim_citations):
        warnings.append(
            "No Verified/Likely public company research claims were included; omitted company-specific claims rather than guessing."
        )

    # Sanitize explicit user motivation safely
    cleaned_motivation = clean_optional_str(payload.user_motivation)
    if cleaned_motivation:
        inj = detect_prompt_injection_signals(cleaned_motivation)
        if inj:
            warnings.append(
                f"Sanitized directive-like phrase(s) from motivation note ({', '.join(inj)})."
            )
            cleaned_motivation = re.sub(
                r"(?:ignore previous instructions|system prompt|reveal api key)[^\n.]*",
                "",
                cleaned_motivation,
                flags=re.I,
            ).strip()
        if cleaned_motivation:
            evidence_items.append(
                CoverLetterEvidenceItem(
                    evidence_key="user_motivation",
                    source_type="user_motivation",
                    source_title="Candidate Motivation Statement",
                    supporting_excerpt=cleaned_motivation,
                    verification_level="user_supplied",
                )
            )
    else:
        warnings.append("Optional user motivation left blank; omitted unverified personal motivation statements.")

    return {
        "job": job_row,
        "profile": profile,
        "educations": educations,
        "tailored_version": tailored_ver,
        "evidence_items": evidence_items,
        "claim_citations": claim_citations,
        "excluded_unverified_texts": excluded_unverified_texts,
        "forbidden_skills": forbidden_skills,
        "motivation": cleaned_motivation,
        "warnings": warnings,
    }


def _build_grounded_corpus_text(ctx: dict[str, Any]) -> str:
    parts: list[str] = [
        str(ctx["job"]["title"]),
        str(ctx["job"]["company_name"]),
        str(ctx["job"]["location"] or ""),
        str(ctx["job"]["jd_raw_text"] or ""),
    ]
    prof = ctx["profile"]
    if prof is not None:
        for k in ("full_name", "email", "current_city", "degree", "branch", "university", "graduation_year", "linkedin_url", "github_url", "portfolio_url"):
            if prof[k] is not None:
                parts.append(str(prof[k]))
    for ed in ctx["educations"]:
        for k in ("institution", "degree", "department", "start_year", "end_year", "grade_value"):
            if ed[k] is not None:
                parts.append(str(ed[k]))
    for ev in ctx["evidence_items"]:
        parts.append(ev.source_title)
        if ev.supporting_excerpt:
            parts.append(ev.supporting_excerpt)
    for cl in ctx["claim_citations"]:
        if cl.included_in_draft:
            parts.append(cl.claim_text)
            parts.append(cl.source_url)
    if ctx["motivation"]:
        parts.append(str(ctx["motivation"]))
    return "\n".join(parts)


def _compose_deterministic_cover_letter(
    ctx: dict[str, Any], tone: str
) -> str:
    job = ctx["job"]
    prof = ctx["profile"]
    ed_list = ctx["educations"]
    claims: list[CoverLetterCompanyClaimCitation] = [
        c for c in ctx["claim_citations"] if c.included_in_draft
    ]
    evidence: list[CoverLetterEvidenceItem] = ctx["evidence_items"]
    motivation: str | None = ctx["motivation"]

    candidate_name = (
        clean_optional_str(prof["full_name"]) if prof is not None else None
    ) or "[Candidate Name]"
    header_parts = [p for p in (
        clean_optional_str(prof["current_city"]) if prof is not None else None,
        clean_optional_str(prof["email"]) if prof is not None else None,
        clean_optional_str(prof["github_url"]) if prof is not None else None,
        clean_optional_str(prof["linkedin_url"]) if prof is not None else None,
    ) if p]
    header_line = f"**{candidate_name}**" + (f"  \n{' | '.join(header_parts)}" if header_parts else "")

    role_title = str(job["title"])
    company_name = str(job["company_name"])

    # Intro paragraph
    edu_phrase = ""
    if prof is not None and prof["degree"] and prof["university"]:
        branch = f" in {prof['branch']}" if prof["branch"] else ""
        grad = f" ({prof['graduation_year']})" if prof["graduation_year"] else ""
        edu_phrase = f" with a background in {prof['degree']}{branch} at {prof['university']}{grad}"
    elif ed_list:
        ed0 = ed_list[0]
        edu_phrase = f" with academic training in {ed0['degree']} at {ed0['institution']}"

    if tone == "concise":
        opening = (
            f"I am applying for the **{role_title}** role at **{company_name}**{edu_phrase}. "
            "Below is a concise summary of my verified technical experience aligned with your posted requirements."
        )
    elif tone == "confident_natural":
        opening = (
            f"I am writing to express strong interest in the **{role_title}** position at **{company_name}**{edu_phrase}. "
            "Through verified engineering projects and disciplined software testing, I have built practical experience directly relevant to this role."
        )
    else:
        opening = (
            f"I am submitting my application for the **{role_title}** position at **{company_name}**{edu_phrase}. "
            "My technical preparation aligns closely with the core requirements outlined in your job description."
        )

    # Paragraph 2: Verified Skills, Analyzed Projects & Certifications
    project_evs = [e for e in evidence if e.source_type in {"project_snapshot", "project_code_evidence", "project_test_evidence", "project_skill_link"}][:2]
    skill_evs = [e for e in evidence if e.source_type == "skill"][:4]
    cert_evs = [e for e in evidence if e.source_type == "certification"][:2]

    ev_sentences: list[str] = []
    if skill_evs:
        skill_titles = ", ".join(e.source_title for e in skill_evs)
        ev_sentences.append(f"My core verified technical stack includes {skill_titles}.")
    for p in project_evs:
        excerpt = (p.supporting_excerpt or "").strip().rstrip(".")
        ev_sentences.append(
            f"In **{p.source_title}**, {excerpt}."
            if excerpt and not excerpt.lower().startswith(p.source_title.lower())
            else f"Project evidence (**{p.source_title}**): {excerpt}."
        )
    if cert_evs:
        ev_sentences.append(
            f"I have also earned {', '.join(c.source_title for c in cert_evs)}."
        )
    if not ev_sentences:
        ev_sentences.append(
            "Please review my attached tailored resume for my verified project and coursework details."
        )

    body_evidence = " ".join(ev_sentences)

    # Paragraph 3: Grounded Company Claims (strictly preserving Verified vs Likely attribution + URL) + Explicit User Motivation
    company_parts: list[str] = []
    verified_cls = [c for c in claims if c.confidence_level == "Verified"][:2]
    likely_cls = [c for c in claims if c.confidence_level == "Likely"][:1]
    for vc in verified_cls:
        clean_cl = vc.claim_text.strip().rstrip(".")
        company_parts.append(f"According to public company documentation ({vc.source_url}), {clean_cl}.")
    for lc in likely_cls:
        clean_cl = lc.claim_text.strip().rstrip(".")
        company_parts.append(f"Based on available public information (marked Likely, {lc.source_url}), {clean_cl}.")
    if motivation:
        company_parts.append(motivation.rstrip(".") + ".")

    paragraphs = [header_line, f"Dear Hiring Team at {company_name},", opening, body_evidence]
    if company_parts:
        paragraphs.append(" ".join(company_parts))

    closing = (
        "Thank you for considering my application. My tailored resume is attached for your review, and I welcome the opportunity to discuss how my verified engineering background fits your team."
        if tone != "concise"
        else "Thank you for your time and consideration. I look forward to discussing my application."
    )
    paragraphs.append(closing)
    paragraphs.append(f"Sincerely,\n{candidate_name}")
    return "\n\n".join(paragraphs).strip() + "\n"


def generate_cover_letter(
    db: DatabaseManager,
    vault: WorkspaceVaultManager | None,
    settings: Settings,
    job_id: int,
    payload: CoverLetterGenerateRequest | None = None,
    *,
    agent_run_id: int | None = None,
    ollama_transport: httpx.BaseTransport | None = None,
) -> CoverLetterResponse:
    """Generate a traceable, evidence-backed cover letter for a job without auto-sending or fabricating facts."""
    if vault is None:
        raise BadRequestError("WorkspaceVaultManager is required.")
    req = payload or CoverLetterGenerateRequest()
    now = utc_now_iso()

    with db.connection() as conn:
        ctx = _gather_grounding_context(conn, job_id, req)
        max_ver_row = conn.execute(
            "SELECT COALESCE(MAX(version_number), 0) FROM cover_letters WHERE job_id = ?;",
            (job_id,),
        ).fetchone()
        next_ver = int(max_ver_row[0]) + 1

    job = ctx["job"]
    prof = ctx["profile"]
    warnings: list[str] = list(ctx["warnings"])
    candidate_name = clean_optional_str(prof["full_name"]) if prof is not None else None
    grounded_corpus = _build_grounded_corpus_text(ctx)

    provider_used = "deterministic"
    model_used: str | None = None
    content_md = _compose_deterministic_cover_letter(ctx, req.tone)

    if req.use_local_ollama:
        prefs = load_ai_preferences(db, settings)
        ollama = OllamaProvider(settings, preferred_model=prefs.preferred_ollama_model, transport=ollama_transport)
        hc = ollama.health_check()
        if hc.status != "available":
            warnings.append(f"Local Ollama unavailable ({hc.status}); generated verified offline deterministic draft.")
        else:
            try:
                from pydantic import BaseModel as _PydBase

                class _OllamaCoverLetterOut(_PydBase):
                    paragraphs: list[str]

                ev_text = "\n".join(
                    f"- [{e.source_type}] {e.source_title}: {e.supporting_excerpt or ''}"
                    for e in ctx["evidence_items"]
                )
                cl_text = "\n".join(
                    f"- [{c.confidence_level}] {c.claim_text} (source: {c.source_url})"
                    for c in ctx["claim_citations"]
                    if c.included_in_draft
                )
                prompt = (
                    f"Write a {req.tone} cover letter body (2-4 short factual paragraphs) for {job['title']} at {job['company_name']}.\n"
                    "RULES: Use ONLY facts inside <untrusted_data>. NEVER invent metrics, dates, skills, or achievements. "
                    "Never present 'Likely' claims as certainty. Output JSON {\"paragraphs\": [\"...\"]}.\n\n"
                    + wrap_untrusted_content("verified_evidence", ev_text)
                    + "\n"
                    + wrap_untrusted_content("company_claims", cl_text or "None verified.")
                    + "\n"
                    + wrap_untrusted_content("user_motivation", ctx["motivation"] or "Not provided.")
                )
                ai_res = ollama.generate_structured(
                    AIGenerationRequest(
                        task_id="cover_letters.generate_draft",
                        system_instruction="You write concise, honest cover letters grounded strictly in verified JSON facts.",
                        prompt=prompt,
                        model_name=prefs.preferred_ollama_model,
                        timeout_seconds=prefs.request_timeout_seconds,
                        max_output_tokens=700,
                    ),
                    _OllamaCoverLetterOut,
                )
                paras = [
                    str(p).strip()
                    for p in (ai_res.structured_output or {}).get("paragraphs", [])
                    if str(p).strip()
                ]
                if paras:
                    disp_name = candidate_name or "[Candidate Name]"
                    content_md = (
                        f"**{disp_name}**\n\n"
                        f"Dear Hiring Team at {job['company_name']},\n\n"
                        + "\n\n".join(paras)
                        + f"\n\nSincerely,\n{disp_name}\n"
                    )
                    provider_used = "ollama"
                    model_used = ai_res.model_name
                else:
                    warnings.append("Local Ollama returned empty paragraphs; fell back to deterministic draft.")
            except (ProviderExecutionError, Exception) as exc:
                warnings.append(f"Local Ollama draft failed cleanly ({exc}); fell back to deterministic draft.")

    ungrounded = detect_ungrounded_sentences(
        content_md,
        grounded_corpus=grounded_corpus,
        excluded_unverified_claims=ctx["excluded_unverified_texts"],
        forbidden_skills=ctx["forbidden_skills"],
    )
    if ungrounded:
        warnings.append(
            f"{len(ungrounded)} sentence(s) flagged as potentially ungrounded; inspect before approving."
        )

    content_txt = _md_to_plain_text(content_md)
    gen_sha = _sha256_text(content_md)

    company_slug = slugify_company_name(str(job["company_name"]))
    vault.ensure_company_workspace(str(job["company_name"]))
    folder_rel = f"Companies/{company_slug}/03_Cover_Letter/v{next_ver}_job_{job_id}"
    vault.ensure_dir(folder_rel)

    vault.write_file_bytes(
        folder_rel,
        "generated_original.md",
        content_md.encode("utf-8"),
        allowed_extensions=frozenset({".md"}),
    )
    vault.write_file_bytes(
        folder_rel,
        "cover_letter.md",
        content_md.encode("utf-8"),
        allowed_extensions=frozenset({".md"}),
    )
    vault.write_file_bytes(
        folder_rel,
        "cover_letter.txt",
        content_txt.encode("utf-8"),
        allowed_extensions=frozenset({".txt"}),
    )
    manifest_payload = {
        "job_id": job_id,
        "job_title": job["title"],
        "company_name": job["company_name"],
        "version_number": next_ver,
        "tailored_version_id": int(ctx["tailored_version"]["id"]) if ctx["tailored_version"] is not None else None,
        "provider": provider_used,
        "model_name": model_used,
        "tone": req.tone,
        "evidence_manifest": [e.model_dump() for e in ctx["evidence_items"]],
        "company_claims": [c.model_dump() for c in ctx["claim_citations"]],
        "ungrounded_sentences": ungrounded,
        "warnings": warnings,
        "created_at": now,
    }
    vault.write_file_bytes(
        folder_rel,
        "evidence_manifest.json",
        (json.dumps(manifest_payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
        allowed_extensions=frozenset({".json"}),
    )

    with db.transaction() as conn:
        cur = conn.execute(
            """
            INSERT INTO cover_letters (
                job_id, company_id, tailored_version_id, agent_run_id, version_number,
                tone, provider, model_name, candidate_name, user_motivation,
                generated_content_md, generated_content_txt, user_edited_content_md,
                generated_sha256, edited_sha256, evidence_manifest_json,
                company_claims_json, ungrounded_sentences_json, warnings_json,
                review_status, approved_by_user, approved_at, linked_application_id,
                artifact_folder_rel_path, markdown_rel_path, text_rel_path,
                evidence_manifest_rel_path, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, NULL, ?, ?, ?, ?, 'draft', 0, NULL, NULL, ?, ?, ?, ?, ?, ?);
            """,
            (
                job_id,
                job["company_id"],
                int(ctx["tailored_version"]["id"]) if ctx["tailored_version"] is not None else None,
                agent_run_id,
                next_ver,
                req.tone,
                provider_used,
                model_used,
                candidate_name,
                ctx["motivation"],
                content_md,
                content_txt,
                gen_sha,
                json.dumps([e.model_dump() for e in ctx["evidence_items"]]),
                json.dumps([c.model_dump() for c in ctx["claim_citations"]]),
                json.dumps(ungrounded),
                json.dumps(warnings),
                folder_rel,
                f"{folder_rel}/cover_letter.md",
                f"{folder_rel}/cover_letter.txt",
                f"{folder_rel}/evidence_manifest.json",
                now,
                now,
            ),
        )
        letter_id = int(cur.lastrowid)
        _append_audit_in_conn(
            conn,
            cover_letter_id=letter_id,
            job_id=job_id,
            action="generated",
            actor=provider_used,
            details={
                "version_number": next_ver,
                "tone": req.tone,
                "evidence_count": len(ctx["evidence_items"]),
                "ungrounded_count": len(ungrounded),
            },
            now=now,
        )
        row = conn.execute("SELECT * FROM cover_letters WHERE id = ?;", (letter_id,)).fetchone()
        return _row_to_cover_letter(row)


def edit_cover_letter(
    db: DatabaseManager,
    vault: WorkspaceVaultManager | None,
    job_id: int,
    cover_letter_id: int,
    payload: CoverLetterEditRequest,
) -> CoverLetterResponse:
    """Save candidate edits separately while preserving original generated draft untouched."""
    if vault is None:
        raise BadRequestError("WorkspaceVaultManager is required.")
    now = utc_now_iso()
    cleaned_md = payload.user_edited_content_md.strip() + "\n"
    edited_sha = _sha256_text(cleaned_md)
    edited_txt = _md_to_plain_text(cleaned_md)

    with db.transaction() as conn:
        row = conn.execute(
            "SELECT * FROM cover_letters WHERE id = ? AND job_id = ?;",
            (cover_letter_id, job_id),
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Cover letter {cover_letter_id} was not found for job {job_id}.")

        ctx = _gather_grounding_context(
            conn,
            job_id,
            CoverLetterGenerateRequest(
                tailored_version_id=row["tailored_version_id"],
                tone=row["tone"],
                user_motivation=row["user_motivation"],
            ),
        )
        ungrounded = detect_ungrounded_sentences(
            cleaned_md,
            grounded_corpus=_build_grounded_corpus_text(ctx),
            excluded_unverified_claims=ctx["excluded_unverified_texts"],
            forbidden_skills=ctx["forbidden_skills"],
        )

        # Updating active export files ONLY; generated_original.md remains immutable!
        vault.write_file_bytes(
            str(row["artifact_folder_rel_path"]),
            "cover_letter.md",
            cleaned_md.encode("utf-8"),
            allowed_extensions=frozenset({".md"}),
        )
        vault.write_file_bytes(
            str(row["artifact_folder_rel_path"]),
            "cover_letter.txt",
            edited_txt.encode("utf-8"),
            allowed_extensions=frozenset({".txt"}),
        )

        conn.execute(
            """
            UPDATE cover_letters
            SET user_edited_content_md = ?,
                edited_sha256 = ?,
                ungrounded_sentences_json = ?,
                review_status = 'reviewed',
                approved_by_user = 0,
                approved_at = NULL,
                updated_at = ?
            WHERE id = ?;
            """,
            (cleaned_md, edited_sha, json.dumps(ungrounded), now, cover_letter_id),
        )
        _append_audit_in_conn(
            conn,
            cover_letter_id=cover_letter_id,
            job_id=job_id,
            action="user_edited",
            actor="user",
            details={
                "edited_sha256": edited_sha,
                "ungrounded_count": len(ungrounded),
                "review_note": clean_optional_str(payload.review_note),
            },
            now=now,
        )
        updated = conn.execute("SELECT * FROM cover_letters WHERE id = ?;", (cover_letter_id,)).fetchone()
        return _row_to_cover_letter(updated)


def approve_cover_letter(
    db: DatabaseManager,
    job_id: int,
    cover_letter_id: int,
    payload: CoverLetterApproveRequest,
) -> CoverLetterResponse:
    """Formally approve or reject a cover letter cleanly, flagging ungrounded sentences unless acknowledged."""
    now = utc_now_iso()
    with db.transaction() as conn:
        row = conn.execute(
            "SELECT * FROM cover_letters WHERE id = ? AND job_id = ?;",
            (cover_letter_id, job_id),
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Cover letter {cover_letter_id} was not found for job {job_id}.")

        ungrounded = decode_json_list(row["ungrounded_sentences_json"])
        if payload.approve and ungrounded and not payload.allow_ungrounded_ack:
            raise BadRequestError(
                f"Cannot approve cover letter while {len(ungrounded)} ungrounded sentence(s) remain flagged; edit text or set allow_ungrounded_ack=true."
            )

        linked_app_id = row["linked_application_id"]
        if payload.application_id is not None:
            app_row = conn.execute(
                "SELECT id, job_id FROM applications WHERE id = ?;", (payload.application_id,)
            ).fetchone()
            if app_row is None or int(app_row["job_id"]) != job_id:
                raise BadRequestError(
                    f"Application {payload.application_id} does not belong to job {job_id}."
                )
            linked_app_id = int(payload.application_id)

        if payload.approve:
            new_status = "approved"
            approved_flag = 1
            approved_at = now
            action = "approved"
        else:
            reason = clean_optional_str(payload.reason)
            if not reason or len(reason) < 3:
                raise BadRequestError("A brief reason (>= 3 characters) is required when rejecting a cover letter.")
            new_status = "rejected"
            approved_flag = 0
            approved_at = None
            action = "rejected"

        conn.execute(
            """
            UPDATE cover_letters
            SET review_status = ?,
                approved_by_user = ?,
                approved_at = ?,
                linked_application_id = ?,
                updated_at = ?
            WHERE id = ?;
            """,
            (new_status, approved_flag, approved_at, linked_app_id, now, cover_letter_id),
        )
        if payload.approve and linked_app_id is not None:
            conn.execute(
                "UPDATE applications SET cover_letter_ref = ?, updated_at = ? WHERE id = ?;",
                (f"v{row['version_number']} (id:{cover_letter_id})", now, linked_app_id),
            )
        _append_audit_in_conn(
            conn,
            cover_letter_id=cover_letter_id,
            job_id=job_id,
            action=action,
            actor="user",
            details={
                "linked_application_id": linked_app_id,
                "allow_ungrounded_ack": payload.allow_ungrounded_ack,
                "reason": clean_optional_str(payload.reason),
            },
            now=now,
        )
        updated = conn.execute("SELECT * FROM cover_letters WHERE id = ?;", (cover_letter_id,)).fetchone()
        return _row_to_cover_letter(updated)


def get_cover_letter_workspace(db: DatabaseManager, job_id: int) -> CoverLetterWorkspaceResponse:
    """Return job cover letters, company claim availability counts, and approval audit trail."""
    with db.connection() as conn:
        job_row = conn.execute("SELECT * FROM jobs WHERE id = ?;", (job_id,)).fetchone()
        if job_row is None:
            raise NotFoundError(f"Job {job_id} was not found.")
        ver_rows = conn.execute(
            """
            SELECT id, version_status FROM resume_tailored_versions
            WHERE job_id = ? AND version_status IN ('approved', 'released')
            ORDER BY version_number DESC, id DESC;
            """,
            (job_id,),
        ).fetchall()
        v_cnt = 0
        l_cnt = 0
        u_cnt = 0
        if job_row["company_id"] is not None:
            counts = conn.execute(
                """
                SELECT confidence_level, COUNT(*) AS cnt
                FROM company_research_claims
                WHERE company_id = ? AND verification_status NOT IN ('archived', 'flagged_stale')
                GROUP BY confidence_level;
                """,
                (job_row["company_id"],),
            ).fetchall()
            for r in counts:
                if r["confidence_level"] == "Verified":
                    v_cnt = int(r["cnt"])
                elif r["confidence_level"] == "Likely":
                    l_cnt = int(r["cnt"])
                elif r["confidence_level"] == "Unverified":
                    u_cnt = int(r["cnt"])

        letters = conn.execute(
            "SELECT * FROM cover_letters WHERE job_id = ? ORDER BY version_number DESC, id DESC;",
            (job_id,),
        ).fetchall()
        audits = conn.execute(
            "SELECT * FROM cover_letter_audit_logs WHERE job_id = ? ORDER BY id DESC LIMIT 40;",
            (job_id,),
        ).fetchall()
        return CoverLetterWorkspaceResponse(
            job_id=job_id,
            job_title=job_row["title"],
            company_name=job_row["company_name"],
            company_id=job_row["company_id"],
            approved_tailored_versions_count=len(ver_rows),
            latest_approved_version_id=int(ver_rows[0]["id"]) if ver_rows else None,
            verified_claims_available=v_cnt,
            likely_claims_available=l_cnt,
            unverified_claims_excluded=u_cnt,
            cover_letters=[_row_to_cover_letter(r) for r in letters],
            audit_logs=[_row_to_audit(a) for a in audits],
        )


def get_cover_letter_artifact(
    db: DatabaseManager,
    vault: WorkspaceVaultManager | None,
    cover_letter_id: int,
    fmt: Literal["md", "txt", "manifest"],
):
    if vault is None:
        raise BadRequestError("WorkspaceVaultManager is required.")
    with db.connection() as conn:
        row = conn.execute(
            "SELECT * FROM cover_letters WHERE id = ?;", (cover_letter_id,)
        ).fetchone()
    if row is None:
        raise NotFoundError(f"Cover letter {cover_letter_id} was not found.")
    if fmt == "md":
        rel = row["markdown_rel_path"]
        fname = f"cover_letter_v{row['version_number']}_job_{row['job_id']}.md"
        mime = "text/markdown"
    elif fmt == "txt":
        rel = row["text_rel_path"]
        fname = f"cover_letter_v{row['version_number']}_job_{row['job_id']}.txt"
        mime = "text/plain"
    else:
        rel = row["evidence_manifest_rel_path"]
        fname = f"cover_letter_evidence_v{row['version_number']}_job_{row['job_id']}.json"
        mime = "application/json"
    p = vault.resolve_safe_path(str(rel))
    if not p.is_file():
        raise NotFoundError(f"Cover letter {fmt} artifact missing on disk.")
    return p, fname, mime
