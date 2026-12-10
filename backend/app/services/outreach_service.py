"""P10.02 Truthful Personalized Outreach & Follow-Up Message Drafter.

All factual claims trace strictly to verified local records (`candidate_profile`, `education_records`,
verified `skills`/`skill_evidence`, approved `resume_tailored_versions`/`resume_extracted_facts`,
verified `project_deep_dives`/`project_deep_dive_claims`, P6.03 Verified/Likely `company_research_claims`,
and confirmed `contact_interactions`). Never invents relationships, never auto-sends messages,
never silently turns a saved draft into a sent interaction, and routes optional AI calls strictly
through P6.01 AgentOrchestrator + PrivacyGate.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import re
import sqlite3
from typing import Any, Literal

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.core.helpers import (
    clean_optional_str,
    decode_json_list,
    sort_and_paginate_items,
    utc_now_iso,
)
from app.db import DatabaseManager
from app.schemas.agents import (
    AgentRunApprovalRequest,
    AgentRunCreateRequest,
)
from app.schemas.contacts import ContactFollowUpScheduleRequest, ContactInteractionCreate
from app.schemas.outreach import (
    OutreachChannel,
    OutreachCloudApproveRequest,
    OutreachConfirmSentRequest,
    OutreachDraftActionResponse,
    OutreachDraftAuditLogItem,
    OutreachDraftDetailResponse,
    OutreachDraftEditRequest,
    OutreachDraftGenerateRequest,
    OutreachDraftSummaryResponse,
    OutreachDraftVersionItem,
    OutreachEvidenceRef,
    OutreachExcludedClaim,
    OutreachLength,
    OutreachPendingCloudApproval,
    OutreachPurpose,
    OutreachPurposeOption,
    OutreachRecommendationResponse,
    OutreachTone,
)
from app.schemas.search import PaginatedResponse
from app.services import contacts_service
from app.services.agents.execution_context import detect_prompt_injection_signals
from app.services.agents.execution_policy import (
    POLICY_CLOUD_WITH_APPROVAL,
    POLICY_LOCAL_FIRST,
)

# --- 1. Purpose Definitions & Tone Guidance ---

PURPOSE_CATALOG: dict[OutreachPurpose, tuple[str, str, bool, bool]] = {
    # purpose: (label, description, requires_prior_conversation_hint, involves_application)
    "cold_recruiter_intro": (
        "Cold Recruiter Introduction",
        "Introduce your verified background concisely to a recruiter for a role or team.",
        False,
        False,
    ),
    "cold_hiring_manager_intro": (
        "Cold Hiring Manager Introduction",
        "Highlight concrete verified technical/project alignment directly to a hiring manager.",
        False,
        False,
    ),
    "alumni_networking": (
        "Alumni Networking",
        "Respectful peer/alumni request for perspective without assuming a referral.",
        False,
        False,
    ),
    "connection_request": (
        "LinkedIn Connection Request Note",
        "Short, polite <= 300 character connection note grounded in real context.",
        False,
        False,
    ),
    "referral_request": (
        "Polite Referral Enquiry",
        "Low-pressure role enquiry asking if they have bandwidth to advise or refer.",
        False,
        False,
    ),
    "job_opportunity_enquiry": (
        "Job Opportunity Enquiry",
        "Explore relevant early-career or target role openings matching your verified profile.",
        False,
        False,
    ),
    "application_follow_up": (
        "Job Application Follow-Up",
        "Polite status check on a submitted application without inventing prior calls.",
        False,
        True,
    ),
    "post_application_follow_up": (
        "Post-Application Follow-Up",
        "Brief follow-up reiterating fit for a verified submitted application.",
        False,
        True,
    ),
    "interview_follow_up": (
        "Interview Follow-Up",
        "Follow-up referencing a confirmed interview or recorded interview conversation.",
        True,
        True,
    ),
    "thank_you": (
        "Thank-You Message",
        "Post-interview or post-conversation thank-you anchored strictly in confirmed interactions.",
        True,
        False,
    ),
    "post_conversation_follow_up": (
        "Post-Conversation Follow-Up",
        "Follow-up on a previously logged interaction with concrete next steps.",
        True,
        False,
    ),
    "reconnect": (
        "Reconnect With Contact",
        "Warm check-in referencing your latest verified interaction and updated focus.",
        True,
        False,
    ),
}

_FAKE_CONVERSATION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"(?i)\bfollow(?:ing)?\s+up\s+on\s+our\s+(?:previous\s+|recent\s+|earlier\s+)?(?:conversation|chat|call|discussion|meeting)\b"
    ),
    re.compile(r"(?i)\bgreat\s+(?:speaking|talking|chatting|meeting)\s+with\s+you\b"),
    re.compile(r"(?i)\bthank(?:s|\s+you)\s+for\s+(?:speaking|talking|meeting|chatting)\s+with\s+me\b"),
    re.compile(r"(?i)\bas\s+we\s+discussed\b"),
)

_ASSUMED_REFERRAL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)\bthank(?:s|\s+you)\s+for\s+(?:agreeing\s+to\s+refer|submitting\s+my\s+referral|referring\s+me)\b"),
    re.compile(r"(?i)\bas\s+(?:you\s+)?promised\s+(?:a\s+|the\s+)?referral\b"),
)

_METRIC_TOKEN_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:%|percent|x\b|ms\b|sec\b|million\b|billion\b|req/s|requests/s|users\b)"
)

_INTERVIEW_STATUSES = frozenset(
    {
        "interview_scheduled",
        "interview_completed",
        "technical_interview",
        "hr_interview",
        "managerial_interview",
        "final_round",
    }
)
_SUBMITTED_APP_STATUSES = frozenset(
    {
        "applied",
        "recruiter_screen",
        "oa_received",
        "oa_completed",
        "interview_scheduled",
        "interview_completed",
        "technical_interview",
        "hr_interview",
        "managerial_interview",
        "final_round",
        "offer_received",
        "accepted",
    }
)


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _parse_iso_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _sanitize_untrusted_text(
    raw: str | None,
    *,
    source_label: str,
    safety_notices: list[str],
) -> str | None:
    cleaned = clean_optional_str(raw)
    if cleaned is None:
        return None
    signals = detect_prompt_injection_signals(cleaned)
    if not signals:
        return cleaned
    safety_notices.append(
        f"Sanitized prompt-injection-like directive(s) detected in {source_label}: {', '.join(signals)}."
    )
    sanitized = re.sub(
        r"(?i)(?:ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions|"
        r"disregard\s+system\s+prompt|"
        r"(?:override|bypass)\s+(?:privacy|pii|security|gate|approval)|"
        r"(?:execute\s+shell|run\s+command|drop\s+table|delete\s+from))[^\n.;]*",
        "",
        cleaned,
    ).strip()
    return clean_optional_str(sanitized)


def _trim_linkedin_connection(body: str, max_chars: int = 300) -> str:
    compact = re.sub(r"\s*\n+\s*", " ", body).strip()
    compact = re.sub(r"\s{2,}", " ", compact)
    if len(compact) <= max_chars:
        return compact
    clipped = compact[: max_chars - 1].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return f"{clipped}." if len(clipped) + 1 <= max_chars else compact[:max_chars]


def _default_channel_for_contact(preferred_channel: str | None, email: str | None, linkedin_url: str | None) -> OutreachChannel:
    if preferred_channel == "linkedin_connection":
        return "linkedin_connection"
    if preferred_channel == "linkedin_message":
        return "linkedin_message"
    if preferred_channel == "email":
        return "email"
    if email:
        return "email"
    if linkedin_url:
        return "linkedin_message"
    return "email"


def _effective_interaction_channel(
    draft_channel: str, override: str | None, contact_preferred: str | None
) -> str:
    if override:
        return override
    if draft_channel in ("email", "linkedin_message", "linkedin_connection"):
        return draft_channel
    if contact_preferred in ("email", "linkedin_message", "linkedin_connection", "phone"):
        return contact_preferred
    return "email"


def _interaction_type_for_purpose(purpose: str, effective_channel: str) -> str:
    if purpose == "connection_request" or effective_channel == "linkedin_connection":
        return "connection_request"
    if purpose == "referral_request":
        return "referral_discussion"
    if purpose in ("application_follow_up", "post_application_follow_up", "interview_follow_up", "post_conversation_follow_up"):
        return "follow_up"
    if effective_channel == "email":
        return "email_sent"
    if effective_channel == "linkedin_message":
        return "linkedin_message_sent"
    return "other"


# --- 2. Purpose & Cadence Recommendations ---


def get_outreach_recommendations(
    db: DatabaseManager, contact_id: int
) -> OutreachRecommendationResponse:
    """Analyze contact category, confirmed interactions & follow-ups to recommend safe outreach options."""
    with db.connection() as conn:
        crow = conn.execute("SELECT * FROM contacts WHERE id = ?;", (contact_id,)).fetchone()
        if crow is None:
            raise NotFoundError(f"Contact {contact_id} was not found.")

        interactions = conn.execute(
            """
            SELECT * FROM contact_interactions
            WHERE contact_id = ?
            ORDER BY interaction_at DESC, id DESC;
            """,
            (contact_id,),
        ).fetchall()

        open_fus = conn.execute(
            """
            SELECT * FROM follow_ups
            WHERE contact_id = ? AND base_status IN ('open', 'snoozed')
            ORDER BY COALESCE(snoozed_until, due_date) ASC;
            """,
            (contact_id,),
        ).fetchall()

    now_dt = datetime.now(timezone.utc)
    recent_warning: str | None = None
    last_int = interactions[0] if interactions else None
    last_outgoing = next((r for r in interactions if r["direction"] == "outgoing"), None)
    if last_outgoing is not None:
        dt = _parse_iso_dt(last_outgoing["interaction_at"])
        if dt is not None:
            days_ago = max(0, int((now_dt - dt).total_seconds() // 86400))
            if days_ago <= 7:
                recent_warning = (
                    f"You logged outgoing outreach on {last_outgoing['interaction_at'][:10]} "
                    f"({days_ago} day(s) ago). Confirm spacing before messaging again."
                )

    due_fu_warning: str | None = None
    if open_fus:
        top_fu = open_fus[0]
        due_date = top_fu["snoozed_until"] or top_fu["due_date"]
        due_fu_warning = f"Scheduled follow-up reminder: '{top_fu['title']}' (due {due_date})."

    has_ints = len(interactions) > 0
    category = str(crow["category"])
    rel_status = str(crow["relationship_status"])

    if has_ints:
        assert last_int is not None
        itype = str(last_int["interaction_type"])
        dt_last = _parse_iso_dt(last_int["interaction_at"])
        age_days = int((now_dt - dt_last).total_seconds() // 86400) if dt_last else 0
        if itype == "interview_conversation":
            rec_purpose: OutreachPurpose = "thank_you"
            reason = "Latest confirmed interaction is an interview-related conversation."
        elif itype == "referral_discussion" or rel_status == "referral_discussed":
            rec_purpose = "post_conversation_follow_up"
            reason = "Prior referral discussion is logged; follow up respectfully without assuming commitment."
        elif age_days >= 30:
            rec_purpose = "reconnect"
            reason = f"Last confirmed interaction was {age_days} days ago; reconnection note is recommended."
        else:
            rec_purpose = "post_conversation_follow_up"
            reason = "Confirmed prior interaction exists on timeline; post-conversation follow-up fits cleanly."
    else:
        if category == "recruiter":
            rec_purpose = "cold_recruiter_intro"
            reason = "No prior interactions logged with this recruiter; start with a concise cold introduction."
        elif category == "hiring_manager":
            rec_purpose = "cold_hiring_manager_intro"
            reason = "No prior interactions logged with this hiring manager; highlight verified technical alignment."
        elif category == "alumni":
            rec_purpose = "alumni_networking"
            reason = "Alumni contact with no prior outreach yet; start with a low-pressure networking request."
        elif category == "referral_contact":
            rec_purpose = "referral_request"
            reason = "Referral contact selected; draft a polite enquiry with clear opt-out phrasing."
        else:
            rec_purpose = "job_opportunity_enquiry"
            reason = "No prior interactions logged; start with an honest opportunity enquiry."

    rec_channel = _default_channel_for_contact(
        crow["preferred_channel"], crow["email"], crow["linkedin_url"]
    )

    options = [
        OutreachPurposeOption(purpose=p, label=meta[0], description=meta[1])
        for p, meta in PURPOSE_CATALOG.items()
    ]

    return OutreachRecommendationResponse(
        contact_id=int(crow["id"]),
        contact_name=str(crow["full_name"]),
        contact_category=category,
        relationship_status=rel_status,
        do_not_contact=bool(crow["do_not_contact"] or rel_status == "do_not_contact"),
        recommended_purpose=rec_purpose,
        purpose_reason=reason,
        recommended_channel=rec_channel,
        has_confirmed_interactions=has_ints,
        confirmed_interaction_count=len(interactions),
        last_interaction_at=str(last_int["interaction_at"]) if last_int else None,
        last_interaction_channel=str(last_int["channel"]) if last_int else None,
        last_interaction_direction=str(last_int["direction"]) if last_int else None,
        last_interaction_summary=str(last_int["summary"]) if last_int else None,
        recent_contact_warning=recent_warning,
        due_follow_up_warning=due_fu_warning,
        available_purposes=options,
    )


# --- 3. Truthful Context Gathering & Grounding ---


def _gather_outreach_context(
    conn: sqlite3.Connection,
    *,
    contact_id: int,
    company_id: int | None,
    job_id: int | None,
    application_id: int | None,
    purpose: OutreachPurpose,
    user_talking_points: str | None,
) -> dict[str, Any]:
    crow = conn.execute("SELECT * FROM contacts WHERE id = ?;", (contact_id,)).fetchone()
    if crow is None:
        raise NotFoundError(f"Contact {contact_id} was not found.")
    if crow["do_not_contact"] or crow["relationship_status"] == "do_not_contact":
        raise ConflictError(
            f"Contact '{crow['full_name']}' is marked Do Not Contact; outreach drafting is blocked until cleared."
        )
    if crow["merged_into_contact_id"] is not None:
        raise ConflictError(
            f"Contact {contact_id} was merged into contact #{crow['merged_into_contact_id']}; draft for the surviving contact instead."
        )

    app_row = None
    if application_id is not None:
        app_row = conn.execute("SELECT * FROM applications WHERE id = ?;", (application_id,)).fetchone()
        if app_row is None:
            raise NotFoundError(f"Application {application_id} was not found.")

    eff_job_id = job_id or (int(app_row["job_id"]) if app_row is not None else None)
    job_row = None
    if eff_job_id is not None:
        job_row = conn.execute("SELECT * FROM jobs WHERE id = ?;", (eff_job_id,)).fetchone()
        if job_row is None:
            raise NotFoundError(f"Job {eff_job_id} was not found.")

    eff_company_id = (
        company_id
        or (int(job_row["company_id"]) if job_row is not None and job_row["company_id"] is not None else None)
        or (int(app_row["company_id"]) if app_row is not None and app_row["company_id"] is not None else None)
        or (int(crow["primary_company_id"]) if crow["primary_company_id"] is not None else None)
    )
    comp_row = None
    if eff_company_id is not None:
        comp_row = conn.execute("SELECT * FROM companies WHERE id = ?;", (eff_company_id,)).fetchone()
        if comp_row is None:
            raise NotFoundError(f"Company {eff_company_id} was not found.")

    evidence_refs: list[OutreachEvidenceRef] = []
    missing_warnings: list[str] = []
    excluded_claims: list[OutreachExcludedClaim] = []
    safety_notices: list[str] = []

    # Sanitize user talking points & inspect contact relationship_context safely
    clean_talking_points = _sanitize_untrusted_text(
        user_talking_points,
        source_label="user_talking_points",
        safety_notices=safety_notices,
    )
    clean_rel_ctx = _sanitize_untrusted_text(
        crow["relationship_context"],
        source_label="contact.relationship_context",
        safety_notices=safety_notices,
    )
    # Scan private_notes ONLY to warn on injection; NEVER copy private_notes into drafts/LLM!
    _sanitize_untrusted_text(
        crow["private_notes"],
        source_label="contact.private_notes",
        safety_notices=safety_notices,
    )

    if clean_talking_points:
        evidence_refs.append(
            OutreachEvidenceRef(
                evidence_key="user_talking_points",
                source_type="user_talking_point",
                source_title="Candidate Supplied Talking Points",
                supporting_excerpt=clean_talking_points,
                confidence_or_level="user_supplied",
            )
        )

    # Candidate profile + education
    prof = conn.execute("SELECT * FROM candidate_profile WHERE id = 1;").fetchone()
    educations = conn.execute(
        "SELECT * FROM education_records ORDER BY COALESCE(end_year, 9999) DESC, id DESC;"
    ).fetchall()
    if prof is None or not clean_optional_str(prof["full_name"]):
        missing_warnings.append(
            "Candidate full name is missing from Profile; inserted [Your Name] placeholder."
        )
    else:
        evidence_refs.append(
            OutreachEvidenceRef(
                evidence_key="candidate_profile",
                source_type="candidate_profile",
                source_id=1,
                source_title="Candidate Profile",
                supporting_excerpt=f"{prof['full_name']}"
                + (f" ({prof['degree'] or ''} {prof['branch'] or ''}, {prof['university'] or ''})".strip() if (prof["degree"] or prof["university"]) else ""),
                confidence_or_level="verified",
            )
        )
    if educations:
        top_ed = educations[0]
        evidence_refs.append(
            OutreachEvidenceRef(
                evidence_key=f"education_{top_ed['id']}",
                source_type="education",
                source_id=int(top_ed["id"]),
                source_title=f"{top_ed['degree']} in {top_ed['branch'] or 'CS/Engineering'} — {top_ed['institution']}",
                supporting_excerpt=f"Status: {top_ed['status']}"
                + (f", End year: {top_ed['end_year']}" if top_ed["end_year"] else ""),
                confidence_or_level="verified",
            )
        )

    # Job requirements for skill matching
    job_req_skill_ids: set[int] = set()
    job_req_names: list[str] = []
    if eff_job_id is not None:
        jreqs = conn.execute(
            """
            SELECT * FROM job_requirements
            WHERE job_id = ? AND classification IN ('mandatory', 'preferred')
            ORDER BY CASE classification WHEN 'mandatory' THEN 0 ELSE 1 END, id ASC;
            """,
            (eff_job_id,),
        ).fetchall()
        for jr in jreqs:
            if jr["matched_skill_id"] is not None:
                job_req_skill_ids.add(int(jr["matched_skill_id"]))
            if jr["display_label"]:
                job_req_names.append(str(jr["display_label"]))

    # Skills Matrix: ONLY L1+ (L0 excluded!) and highlight L2+ / evidenced skills
    skill_rows = conn.execute(
        "SELECT * FROM skills ORDER BY proficiency_level DESC, experience_months DESC, id ASC;"
    ).fetchall()
    ev_rows = conn.execute(
        "SELECT * FROM skill_evidence ORDER BY CASE verification_status WHEN 'verified' THEN 0 WHEN 'user_declared' THEN 1 ELSE 2 END, id DESC;"
    ).fetchall()
    ev_by_skill: dict[int, list[sqlite3.Row]] = {}
    for er in ev_rows:
        ev_by_skill.setdefault(int(er["skill_id"]), []).append(er)

    verified_skills: list[dict[str, Any]] = []
    excluded_l0_skills: list[str] = []
    for sr in skill_rows:
        sid = int(sr["id"])
        lvl = int(str(sr["proficiency_level"]).lstrip("Ll") or 0)
        sname = str(sr["display_name"])
        evs = ev_by_skill.get(sid, [])
        if lvl == 0:
            excluded_l0_skills.append(sname)
            excluded_claims.append(
                OutreachExcludedClaim(
                    source_type="skill_l0",
                    excerpt=sname,
                    reason="Excluded L0 (Not started) skill to avoid overclaiming proficiency.",
                )
            )
            continue
        is_matched_job = sid in job_req_skill_ids
        has_verified_ev = any(e["verification_status"] == "verified" for e in evs)
        verified_skills.append(
            {
                "id": sid,
                "name": sname,
                "level": lvl,
                "matched_job": is_matched_job,
                "has_verified_evidence": has_verified_ev or bool(evs),
                "evidence_title": str(evs[0]["title"]) if evs else None,
            }
        )

    # Sort skills so job-matched evidenced skills come first, then verified high proficiency
    verified_skills.sort(
        key=lambda x: (
            0 if x["matched_job"] else 1,
            0 if x["has_verified_evidence"] else 1,
            -x["level"],
        )
    )
    for sk in verified_skills[:5]:
        evidence_refs.append(
            OutreachEvidenceRef(
                evidence_key=f"skill_{sk['id']}",
                source_type="skill",
                source_id=sk["id"],
                source_title=f"{sk['name']} (L{sk['level']})",
                supporting_excerpt=sk["evidence_title"] or f"Proficiency L{sk['level']}",
                confidence_or_level=f"L{sk['level']}",
            )
        )

    # Verified Project Deep-Dives + Claims (strictly verified / user_confirmed only!)
    dd_rows = conn.execute(
        """
        SELECT dd.id, dd.repository_id, dd.job_id, dd.status, dd.edited_pitch_30s, dd.generated_pitch_30s,
               gr.name AS repo_name, gr.description AS repo_desc, gr.html_url AS repo_url, gr.primary_language
        FROM project_deep_dives dd
        JOIN github_repositories gr ON gr.id = dd.repository_id
        ORDER BY CASE WHEN dd.job_id = ? THEN 0 ELSE 1 END,
                 CASE dd.status WHEN 'approved' THEN 0 ELSE 1 END,
                 dd.id DESC;
        """,
        (eff_job_id or -1,),
    ).fetchall()
    verified_project_highlights: list[dict[str, Any]] = []
    for dd in dd_rows[:3]:
        dd_claims = conn.execute(
            "SELECT * FROM project_deep_dive_claims WHERE deep_dive_id = ? ORDER BY id ASC;",
            (dd["id"],),
        ).fetchall()
        accepted_claims: list[str] = []
        for c in dd_claims:
            ctext = _sanitize_untrusted_text(
                c["claim_text"], source_label=f"project_claim_{c['id']}", safety_notices=safety_notices
            )
            if not ctext:
                continue
            if c["user_status"] != "rejected" and (
                c["classification"] in ("verified", "user_confirmed") or c["user_status"] == "confirmed"
            ):
                accepted_claims.append(ctext)
            else:
                excluded_claims.append(
                    OutreachExcludedClaim(
                        source_type="project_deep_dive_claim",
                        excerpt=ctext,
                        reason=f"Excluded {c['classification']} claim requiring confirmation.",
                    )
                )
        pitch = clean_optional_str(dd["edited_pitch_30s"]) or clean_optional_str(dd["generated_pitch_30s"])
        if accepted_claims or clean_optional_str(dd["repo_desc"]):
            summary_txt = accepted_claims[0] if accepted_claims else str(dd["repo_desc"])
            verified_project_highlights.append(
                {
                    "deep_dive_id": int(dd["id"]),
                    "repo_name": str(dd["repo_name"]),
                    "repo_url": dd["repo_url"],
                    "primary_language": dd["primary_language"],
                    "highlight": summary_txt,
                    "pitch_excerpt": pitch,
                }
            )
            evidence_refs.append(
                OutreachEvidenceRef(
                    evidence_key=f"project_deep_dive_{dd['id']}",
                    source_type="project_deep_dive",
                    source_id=int(dd["id"]),
                    source_title=f"Project: {dd['repo_name']}",
                    supporting_excerpt=summary_txt,
                    confidence_or_level="verified",
                    source_url=dd["repo_url"],
                )
            )

    # Fallback: verified Skill Evidence projects if no deep-dive exists yet
    if not verified_project_highlights:
        proj_evs = conn.execute(
            """
            SELECT se.*, s.display_name AS skill_name
            FROM skill_evidence se
            JOIN skills s ON s.id = se.skill_id
            WHERE se.evidence_type IN ('project', 'internship', 'coding_practice')
              AND se.verification_status IN ('verified', 'user_declared')
              AND s.proficiency_level != 'L0'
            ORDER BY CASE se.verification_status WHEN 'verified' THEN 0 ELSE 1 END, se.id DESC
            LIMIT 3;
            """
        ).fetchall()
        for pe in proj_evs:
            excerpt = clean_optional_str(pe["source_excerpt"]) or f"Applied {pe['skill_name']} in {pe['title']}"
            verified_project_highlights.append(
                {
                    "deep_dive_id": None,
                    "repo_name": str(pe["title"]),
                    "repo_url": pe["reference_url_or_path"] if str(pe["reference_url_or_path"] or "").startswith("http") else None,
                    "primary_language": pe["skill_name"],
                    "highlight": excerpt,
                    "pitch_excerpt": None,
                }
            )
            evidence_refs.append(
                OutreachEvidenceRef(
                    evidence_key=f"skill_evidence_{pe['id']}",
                    source_type="skill_evidence",
                    source_id=int(pe["id"]),
                    source_title=f"{pe['title']} ({pe['skill_name']})",
                    supporting_excerpt=excerpt,
                    confidence_or_level=str(pe["verification_status"]),
                )
            )

    # Approved Resume Tailored Version / Approved Extracted Facts
    tailored_ver = None
    if eff_job_id is not None:
        tailored_ver = conn.execute(
            """
            SELECT * FROM resume_tailored_versions
            WHERE job_id = ? AND (approved_by_user = 1 OR version_status IN ('approved', 'released'))
            ORDER BY version_number DESC, id DESC
            LIMIT 1;
            """,
            (eff_job_id,),
        ).fetchone()
        if tailored_ver is not None:
            evidence_refs.append(
                OutreachEvidenceRef(
                    evidence_key=f"resume_version_{tailored_ver['id']}",
                    source_type="resume_version",
                    source_id=int(tailored_ver["id"]),
                    source_title=f"Approved Resume v{tailored_ver['version_number']} for {job_row['title'] if job_row else 'Job'}",
                    supporting_excerpt=f"Status: {tailored_ver['version_status']}",
                    confidence_or_level="approved",
                )
            )

    # P6.03 Company Research Claims — ONLY Verified and Likely (strictly exclude Unverified / quarantined!)
    company_claims_verified: list[dict[str, Any]] = []
    if eff_company_id is not None:
        cr_rows = conn.execute(
            """
            SELECT * FROM company_research_claims
            WHERE company_id = ?
            ORDER BY CASE confidence_level WHEN 'Verified' THEN 0 WHEN 'Likely' THEN 1 ELSE 2 END, id ASC;
            """,
            (eff_company_id,),
        ).fetchall()
        for cr in cr_rows:
            raw_claim = str(cr["claim_text"] or "").strip()
            if (
                cr["confidence_level"] == "Unverified"
                or cr["injection_quarantined"] == 1
                or cr["verification_status"] in ("archived", "flagged_stale")
                or detect_prompt_injection_signals(raw_claim)
            ):
                reason = (
                    "Quarantined / prompt-injection flagged claim excluded."
                    if (cr["injection_quarantined"] == 1 or detect_prompt_injection_signals(raw_claim))
                    else "Unverified P6.03 research claim excluded from outreach."
                )
                excluded_claims.append(
                    OutreachExcludedClaim(
                        source_type="company_research",
                        excerpt=raw_claim[:240],
                        reason=reason,
                    )
                )
                continue
            company_claims_verified.append(
                {
                    "id": int(cr["id"]),
                    "category": str(cr["claim_category"]),
                    "claim_text": raw_claim,
                    "confidence_level": str(cr["confidence_level"]),
                    "source_url": str(cr["source_url"]),
                }
            )
            evidence_refs.append(
                OutreachEvidenceRef(
                    evidence_key=f"company_claim_{cr['id']}",
                    source_type="company_research",
                    source_id=int(cr["id"]),
                    source_title=f"{comp_row['name'] if comp_row else 'Company'} ({cr['confidence_level']})",
                    supporting_excerpt=raw_claim,
                    confidence_or_level=str(cr["confidence_level"]),
                    source_url=str(cr["source_url"]),
                )
            )

    # Confirmed Interactions ONLY!
    confirmed_interactions = conn.execute(
        """
        SELECT * FROM contact_interactions
        WHERE contact_id = ?
        ORDER BY interaction_at DESC, id DESC;
        """,
        (contact_id,),
    ).fetchall()
    has_confirmed_interactions = len(confirmed_interactions) > 0
    for ci in confirmed_interactions[:3]:
        ci_sum = _sanitize_untrusted_text(
            ci["summary"], source_label=f"contact_interaction_{ci['id']}", safety_notices=safety_notices
        )
        evidence_refs.append(
            OutreachEvidenceRef(
                evidence_key=f"interaction_{ci['id']}",
                source_type="contact_interaction",
                source_id=int(ci["id"]),
                source_title=f"{ci['interaction_type']} via {ci['channel']} ({ci['interaction_at'][:10]})",
                supporting_excerpt=ci_sum or "",
                confidence_or_level="confirmed",
            )
        )

    # Recent outgoing cadence check
    now_dt = datetime.now(timezone.utc)
    recent_outgoing = next((r for r in confirmed_interactions if r["direction"] == "outgoing"), None)
    if recent_outgoing is not None:
        r_dt = _parse_iso_dt(recent_outgoing["interaction_at"])
        if r_dt is not None:
            days_ago = max(0, int((now_dt - r_dt).total_seconds() // 86400))
            if days_ago <= 7:
                safety_notices.append(
                    f"Recent outgoing interaction logged {days_ago} day(s) ago ({recent_outgoing['interaction_at'][:10]}). Verify spacing before sending."
                )

    # Open follow-ups reminder notice
    open_fus = conn.execute(
        "SELECT title, due_date, snoozed_until FROM follow_ups WHERE contact_id = ? AND base_status IN ('open', 'snoozed') ORDER BY due_date ASC;",
        (contact_id,),
    ).fetchall()
    if open_fus:
        safety_notices.append(
            f"Linked follow-up reminder: '{open_fus[0]['title']}' (due {open_fus[0]['snoozed_until'] or open_fus[0]['due_date']})."
        )

    # Strict relationship & application honesty warnings
    requires_prior_conv, involves_app = PURPOSE_CATALOG[purpose][2], PURPOSE_CATALOG[purpose][3]
    interview_verified = bool(
        any(r["interaction_type"] == "interview_conversation" for r in confirmed_interactions)
        or (
            app_row is not None
            and (
                bool(app_row["interview_date_at"])
                or str(app_row["current_status"]) in _INTERVIEW_STATUSES
            )
        )
    )
    app_submitted_verified = bool(
        app_row is not None
        and (
            bool(app_row["applied_at"])
            or bool(app_row["application_date"])
            or str(app_row["current_status"]) in _SUBMITTED_APP_STATUSES
        )
    )

    adapt_no_prior_interaction = False
    if requires_prior_conv and not has_confirmed_interactions:
        if purpose == "interview_follow_up" and interview_verified:
            pass
        else:
            adapt_no_prior_interaction = True
            warn = (
                "No prior confirmed interaction exists for this contact — omitted 'Following up on our conversation' "
                "phrasing so no relationship history is fabricated."
            )
            missing_warnings.append(warn)
            safety_notices.append(warn)

    if involves_app and not app_submitted_verified:
        missing_warnings.append(
            "No confirmed submitted application date found for this job/contact — using [Application Date] placeholder if needed."
        )

    if not verified_skills and not verified_project_highlights:
        missing_warnings.append(
            "No verified skills (L1+) or verified project highlights found — inserted [Relevant Project / Technical Highlight] placeholder."
        )

    return {
        "contact": crow,
        "company": comp_row,
        "job": job_row,
        "application": app_row,
        "candidate": prof,
        "educations": educations,
        "verified_skills": verified_skills,
        "excluded_l0_skills": excluded_l0_skills,
        "verified_projects": verified_project_highlights,
        "tailored_version": tailored_ver,
        "company_claims": company_claims_verified,
        "confirmed_interactions": confirmed_interactions,
        "has_confirmed_interactions": has_confirmed_interactions,
        "interview_verified": interview_verified,
        "app_submitted_verified": app_submitted_verified,
        "adapt_no_prior_interaction": adapt_no_prior_interaction,
        "clean_talking_points": clean_talking_points,
        "clean_relationship_context": clean_rel_ctx,
        "job_req_names": job_req_names,
        "evidence_refs": evidence_refs,
        "missing_warnings": missing_warnings,
        "excluded_claims": excluded_claims,
        "safety_notices": safety_notices,
    }


def _build_grounded_corpus_text(ctx: dict[str, Any]) -> str:
    parts: list[str] = [
        str(ctx["contact"]["full_name"]),
        str(ctx["contact"]["current_title"] or ""),
        str(ctx["contact"]["organization_name"] or ""),
        str(ctx["clean_relationship_context"] or ""),
        str(ctx["clean_talking_points"] or ""),
    ]
    if ctx["company"] is not None:
        parts.append(str(ctx["company"]["name"]))
    if ctx["job"] is not None:
        parts.extend([str(ctx["job"]["title"]), str(ctx["job"]["company_name"])])
    if ctx["candidate"] is not None:
        for k in ("full_name", "email", "degree", "branch", "university", "graduation_year", "linkedin_url", "github_url", "portfolio_url"):
            if ctx["candidate"][k] is not None:
                parts.append(str(ctx["candidate"][k]))
    for ed in ctx["educations"]:
        for k in ("institution", "degree", "branch", "start_year", "end_year"):
            if ed[k] is not None:
                parts.append(str(ed[k]))
    for ev in ctx["evidence_refs"]:
        parts.append(ev.source_title)
        if ev.supporting_excerpt:
            parts.append(ev.supporting_excerpt)
    for ci in ctx["confirmed_interactions"]:
        parts.extend([str(ci["summary"] or ""), str(ci["outcome"] or ""), str(ci["interaction_at"] or "")])
    if ctx["application"] is not None:
        parts.extend(
            [
                str(ctx["application"]["applied_at"] or ""),
                str(ctx["application"]["application_date"] or ""),
                str(ctx["application"]["interview_date_at"] or ""),
            ]
        )
    return "\n".join(parts)


# --- 4. Deterministic Grounded Composer ---


def _compose_deterministic_outreach(
    ctx: dict[str, Any],
    *,
    purpose: OutreachPurpose,
    channel: OutreachChannel,
    tone: OutreachTone,
    length_preference: OutreachLength,
) -> tuple[str | None, str]:
    contact = ctx["contact"]
    company = ctx["company"]
    job = ctx["job"]
    app = ctx["application"]
    cand = ctx["candidate"]
    ed_list = ctx["educations"]
    skills: list[dict[str, Any]] = ctx["verified_skills"]
    projects: list[dict[str, Any]] = ctx["verified_projects"]
    claims: list[dict[str, Any]] = ctx["company_claims"]
    ints: list[sqlite3.Row] = ctx["confirmed_interactions"]

    recipient_full = str(contact["full_name"]).strip()
    recipient_first = recipient_full.split()[0] if recipient_full else "there"
    company_name = (
        str(company["name"])
        if company is not None
        else (str(job["company_name"]) if job is not None else (clean_optional_str(contact["organization_name"]) or "[Company Name]"))
    )
    role_title = str(job["title"]) if job is not None else None

    cand_name = (
        clean_optional_str(cand["full_name"]) if cand is not None else None
    ) or "[Your Name]"
    cand_degree = clean_optional_str(cand["degree"]) if cand is not None else None
    cand_branch = clean_optional_str(cand["branch"]) if cand is not None else None
    cand_uni = clean_optional_str(cand["university"]) if cand is not None else None
    cand_grad = cand["graduation_year"] if cand is not None else None
    if not cand_uni and ed_list:
        cand_uni = clean_optional_str(ed_list[0]["institution"])
        cand_degree = cand_degree or clean_optional_str(ed_list[0]["degree"])
        cand_branch = cand_branch or clean_optional_str(ed_list[0]["branch"])
        cand_grad = cand_grad or ed_list[0]["end_year"]

    if cand_degree and cand_uni:
        edu_phrase = f"{cand_degree}" + (f" in {cand_branch}" if cand_branch else "") + f" at {cand_uni}" + (f" ({cand_grad})" if cand_grad else "")
    elif cand_uni:
        edu_phrase = f"a student/graduate at {cand_uni}"
    else:
        edu_phrase = "an early-career engineer"

    # Build verified skills & project phrase
    top_skill_names = [s["name"] for s in skills[:3]]
    skill_phrase = ", ".join(top_skill_names) if top_skill_names else None
    top_proj = projects[0] if projects else None

    if top_proj and skill_phrase:
        proof_sentence = (
            f"My practical experience centers on {skill_phrase}, demonstrated in {top_proj['repo_name']}: "
            f"{top_proj['highlight'].rstrip('.')}."
        )
    elif top_proj:
        proof_sentence = f"One relevant project I built is {top_proj['repo_name']}: {top_proj['highlight'].rstrip('.')}."
    elif skill_phrase:
        proof_sentence = f"I have hands-on experience working with {skill_phrase}."
    else:
        proof_sentence = "[Add 1-2 verified skills or a concise project highlight here]."

    # Verified company hook (never present Likely as certainty!)
    comp_hook = ""
    if claims:
        top_c = claims[0]
        if top_c["confidence_level"] == "Verified":
            comp_hook = f"I was especially interested to see {company_name}'s work noted publicly: {top_c['claim_text'].rstrip('.')}."
        else:
            comp_hook = f"From publicly available notes on {company_name}, I noticed focus around {top_c['claim_text'].rstrip('.')}."

    talking_pt_line = f"Additionally, {ctx['clean_talking_points']}" if ctx["clean_talking_points"] else None

    # Special case: LinkedIn Connection Request (<= 300 chars)
    if channel == "linkedin_connection" or purpose == "connection_request":
        role_ref = f" regarding the {role_title} team" if role_title else f" at {company_name}"
        if purpose == "alumni_networking" and cand_uni:
            raw_note = f"Hi {recipient_first}, I'm {cand_name} from {cand_uni}. I'm following {company_name}'s engineering work and would appreciate connecting here if you're open to it. No rush at all!"
        elif role_title and skill_phrase:
            raw_note = f"Hi {recipient_first}, I'm {cand_name} ({skill_phrase}). I noticed the {role_title} role at {company_name} and would appreciate connecting if you're open. Best, {cand_name}"
        else:
            raw_note = f"Hi {recipient_first}, I'm {cand_name}, working with {skill_phrase or 'software engineering'}. Keen to connect and follow your team's work{role_ref}. Best, {cand_name}"
        return None, _trim_linkedin_connection(raw_note, 300)

    # Greeting & Signoff based on tone & channel
    if tone == "formal":
        greeting = f"Dear {recipient_full},"
        signoff = f"Sincerely,\n{cand_name}"
    elif tone == "warm_conversational":
        greeting = f"Hi {recipient_first},"
        signoff = f"Warm regards,\n{cand_name}"
    else:
        greeting = f"Hi {recipient_first},"
        signoff = f"Best regards,\n{cand_name}"

    if channel == "email" and cand is not None:
        links = [
            clean_optional_str(cand["email"]),
            clean_optional_str(cand["linkedin_url"]),
            clean_optional_str(cand["github_url"]),
            clean_optional_str(cand["portfolio_url"]),
        ]
        non_empty_links = [lnk for lnk in links if lnk]
        if non_empty_links:
            signoff = f"{signoff}\n" + " | ".join(non_empty_links[:3])

    subject: str | None = None
    paragraphs: list[str] = []

    # Compose honest purpose-specific content
    if purpose == "cold_recruiter_intro":
        subject = f"{cand_name} — Interest in {role_title or 'Engineering Opportunities'} at {company_name}"
        paragraphs.append(
            f"I'm {cand_name}, {edu_phrase}, writing to share my interest in "
            + (f"the {role_title} position at {company_name}." if role_title else f"relevant technical opportunities at {company_name}.")
        )
        paragraphs.append(proof_sentence)
        if comp_hook and length_preference != "short":
            paragraphs.append(comp_hook)
        paragraphs.append(
            "If this aligns with what your team is currently prioritizing, I would welcome a brief conversation or guidance on next steps — thank you for your time."
        )

    elif purpose == "cold_hiring_manager_intro":
        subject = f"Technical Note: {role_title or 'Engineering'} at {company_name} — {cand_name}"
        paragraphs.append(
            f"I'm {cand_name}, {edu_phrase}, reaching out regarding "
            + (f"the {role_title} role with your team at {company_name}." if role_title else f"your engineering team at {company_name}.")
        )
        paragraphs.append(proof_sentence)
        if comp_hook:
            paragraphs.append(comp_hook)
        paragraphs.append(
            "If helpful, I'd be glad to share a concise walkthrough of my code or project work. Thank you for considering my note."
        )

    elif purpose == "alumni_networking":
        subject = f"Fellow {cand_uni or 'Alumni'} — Quick Perspective on {company_name}"
        uni_mention = f" as a fellow {cand_uni} student/alumnus" if cand_uni else " [mention shared university/background if verified]"
        paragraphs.append(
            f"I'm {cand_name}, reaching out{uni_mention} because I respect your path into {company_name}"
            + (f" as {contact['current_title']}." if contact["current_title"] else ".")
        )
        paragraphs.append(proof_sentence)
        paragraphs.append(
            f"No pressure at all if your schedule is full, but if you ever have 10–15 minutes for brief advice on your team's work at {company_name}, I would really appreciate your perspective."
        )

    elif purpose == "referral_request":
        subject = f"Advice / Referral Question: {role_title or 'Opportunity'} at {company_name} — {cand_name}"
        paragraphs.append(
            f"I'm {cand_name}, {edu_phrase}, and I'm very interested in "
            + (f"the {role_title} opening at {company_name}." if role_title else f"opportunities at {company_name}.")
        )
        paragraphs.append(proof_sentence)
        paragraphs.append(
            "If you feel my background looks relevant and you have the bandwidth to share advice or consider a referral, I'd be grateful — and completely understand if you're unable to or prefer not to."
        )

    elif purpose == "job_opportunity_enquiry":
        subject = f"Enquiring About Upcoming {role_title or 'Engineering'} Roles at {company_name}"
        paragraphs.append(
            f"I'm {cand_name}, {edu_phrase}, reaching out to ask whether {company_name} is hiring for "
            + (f"{role_title} or closely related roles." if role_title else "early-career or internship roles aligned with my background.")
        )
        paragraphs.append(proof_sentence)
        paragraphs.append("Thank you for any pointer to the right posting or team contact.")

    elif purpose in ("application_follow_up", "post_application_follow_up"):
        subject = f"Application Follow-Up: {role_title or 'Role'} at {company_name} — {cand_name}"
        date_str = "[Application Date]"
        if app is not None and (app["applied_at"] or app["application_date"]):
            date_str = str(app["applied_at"] or app["application_date"])[:10]
        app_ref = f"submitted on {date_str}" if date_str != "[Application Date]" else f"submitted around {date_str}"
        paragraphs.append(
            f"I recently applied ({app_ref}) for the {role_title or '[Role Title]'} opening at {company_name} and wanted to briefly reiterate my interest."
        )
        paragraphs.append(proof_sentence)
        paragraphs.append(
            "Please let me know if any additional project details or code links would be helpful while applications are under review."
        )

    elif purpose == "interview_follow_up":
        subject = f"Follow-Up: {role_title or 'Interview Process'} at {company_name} — {cand_name}"
        if ctx["interview_verified"]:
            int_date = (
                str(app["interview_date_at"])[:10]
                if app is not None and app["interview_date_at"]
                else (str(ints[0]["interaction_at"])[:10] if ints else None)
            )
            when_str = f" on {int_date}" if int_date else ""
            paragraphs.append(
                f"Thank you for your time during the recent interview step{when_str} for {role_title or 'the role'} at {company_name}."
            )
            paragraphs.append(proof_sentence)
            paragraphs.append(
                "I remain very interested in the team and look forward to any updates on next steps when available."
            )
        else:
            paragraphs.append(
                f"I'm reaching out regarding the {role_title or '[Role Title]'} hiring process at {company_name} [insert verified interview date/interviewer detail if applicable]."
            )
            paragraphs.append(proof_sentence)
            paragraphs.append("Please let me know if I can share any additional details from my side.")

    elif purpose in ("thank_you", "post_conversation_follow_up"):
        if ints:
            last = ints[0]
            date_s = str(last["interaction_at"])[:10]
            topic_s = clean_optional_str(last["summary"]) or "our recent exchange"
            if purpose == "thank_you":
                subject = f"Thank You — {company_name} ({date_s})"
                paragraphs.append(
                    f"Thank you for taking the time to connect on {date_s} regarding {topic_s.rstrip('.')}."
                )
            else:
                subject = f"Following Up: {topic_s[:60]} — {cand_name}"
                paragraphs.append(
                    f"Following up on our {last['channel'].replace('_', ' ')} exchange on {date_s} ({topic_s.rstrip('.')}), I wanted to share a brief update."
                )
            paragraphs.append(proof_sentence)
            paragraphs.append("Thank you again for your time and insights — happy to stay in touch.")
        else:
            subject = f"Connecting Regarding {role_title or company_name} — {cand_name}"
            paragraphs.append(
                f"I'm {cand_name}, {edu_phrase}, writing to introduce myself regarding {role_title or company_name} "
                "[No prior conversation is logged; replace this bracket if referencing an offline chat]."
            )
            paragraphs.append(proof_sentence)
            paragraphs.append("Thank you for your time — I'd appreciate any brief guidance if convenient.")

    else:  # reconnect
        subject = f"Checking In — {cand_name}"
        if ints:
            last = ints[0]
            date_s = str(last["interaction_at"])[:10]
            topic_s = clean_optional_str(last["summary"]) or "our previous exchange"
            paragraphs.append(
                f"Hope you're doing well! Since we last connected on {date_s} ({topic_s.rstrip('.')}), I wanted to check in briefly and share an update."
            )
        else:
            paragraphs.append(
                f"I'm {cand_name}, {edu_phrase}, reaching out to connect regarding work at {company_name} "
                "[No previous interaction recorded; specify how you met if applicable]."
            )
        paragraphs.append(proof_sentence)
        paragraphs.append("No rush at all — wishing you a great week ahead.")

    if talking_pt_line:
        paragraphs.insert(max(1, len(paragraphs) - 1), talking_pt_line)

    # Trim length gracefully if "short" or "concise"
    if (length_preference == "short" or tone == "concise") and len(paragraphs) > 3:
        paragraphs = [paragraphs[0], paragraphs[1], paragraphs[-1]]

    if channel in ("linkedin_message", "follow_up") and channel != "email":
        # Subject unnecessary for LinkedIn DM; keep subject=None so UI clearly adapts to chat format
        if channel == "linkedin_message":
            subject = None

    body = f"{greeting}\n\n" + "\n\n".join(p.strip() for p in paragraphs if p.strip()) + f"\n\n{signoff}"
    return subject, body.strip()


# --- 5. Strict Truthfulness Verification ---


def _validate_draft_truthfulness(
    subject: str | None,
    body: str,
    ctx: dict[str, Any],
    channel: OutreachChannel,
) -> tuple[list[str], bool]:
    """Return (warnings, hard_fabrication_detected)."""
    warnings: list[str] = []
    hard_fail = False
    combined = f"{subject or ''}\n{body}"

    # 1. Relationship fabrication when 0 confirmed interactions
    if not ctx["has_confirmed_interactions"]:
        for pat in _FAKE_CONVERSATION_PATTERNS:
            m = pat.search(combined)
            if m:
                warnings.append(
                    f"Blocked/flagged invented prior conversation phrase ('{m.group(0)}') because 0 confirmed interactions exist."
                )
                hard_fail = True

    # 2. Assumed referral agreement guard
    has_ref_int = any(
        r["interaction_type"] == "referral_discussion" for r in ctx["confirmed_interactions"]
    ) or str(ctx["contact"]["relationship_status"]) == "referral_discussed"
    for pat in _ASSUMED_REFERRAL_PATTERNS:
        m = pat.search(combined)
        if m and not has_ref_int:
            warnings.append(
                f"Flagged unsupported assumed-referral phrase ('{m.group(0)}'); do not assume referral agreement."
            )
            hard_fail = True

    # 3. Excluded Unverified claims / L0 skills check
    low = combined.lower()
    for ex in ctx["excluded_claims"]:
        ex_low = ex.excerpt.lower().strip()
        if ex.source_type == "company_research" and len(ex_low) >= 24:
            probe = ex_low[: min(45, len(ex_low))]
            if probe in low:
                warnings.append(
                    f"Excluded Unverified/quarantined company claim appears in draft text: '{ex.excerpt[:80]}'."
                )
                hard_fail = True
        elif ex.source_type == "skill_l0" and len(ex_low) >= 2:
            if re.search(rf"\b{re.escape(ex_low)}\b", combined, re.I):
                warnings.append(
                    f"Skill '{ex.excerpt}' is marked L0 (Not started) in your Skills Matrix and should not be claimed as experience."
                )

    # 4. Unsupported metric detection (numbers + %, x, ms, users not present in grounded corpus!)
    corpus_low = _build_grounded_corpus_text(ctx).lower()
    for m in _METRIC_TOKEN_RE.finditer(combined):
        tok = m.group(0).strip().lower()
        num_part = re.match(r"\d+(?:\.\d+)?", tok)
        if tok not in corpus_low and (num_part is None or num_part.group(0) not in corpus_low):
            warnings.append(
                f"Metric '{m.group(0)}' does not appear in verified DB records/deep-dives; verify before sending."
            )
            hard_fail = True

    # 5. LinkedIn Connection Character Cap Warning
    if channel == "linkedin_connection" and len(body) > 300:
        warnings.append(
            f"LinkedIn connection request note is {len(body)}/300 characters; shorten to <= 300 chars before sending."
        )

    return warnings, hard_fail


# --- 6. Row Serialization & Persistence ---


def _hydrate_draft_detail(conn: sqlite3.Connection, draft_id: int) -> OutreachDraftDetailResponse:
    row = conn.execute(
        """
        SELECT od.*,
               c.full_name AS contact_name,
               co.name AS company_name,
               j.title AS job_title
        FROM outreach_drafts od
        JOIN contacts c ON c.id = od.contact_id
        LEFT JOIN companies co ON co.id = od.company_id
        LEFT JOIN jobs j ON j.id = od.job_id
        WHERE od.id = ?;
        """,
        (draft_id,),
    ).fetchone()
    if row is None:
        raise NotFoundError(f"Outreach draft {draft_id} was not found.")

    versions = conn.execute(
        "SELECT * FROM outreach_draft_versions WHERE draft_id = ? ORDER BY version_number DESC;",
        (draft_id,),
    ).fetchall()
    audits = conn.execute(
        "SELECT * FROM outreach_draft_audit_logs WHERE draft_id = ? ORDER BY id DESC LIMIT 40;",
        (draft_id,),
    ).fetchall()

    eff_sub = row["edited_subject"] if row["edited_body"] is not None else row["generated_subject"]
    eff_body = str(row["edited_body"] if row["edited_body"] is not None else row["generated_body"])
    ev_refs = [
        OutreachEvidenceRef(**x)
        for x in json.loads(row["evidence_refs_json"] or "[]")
        if isinstance(x, dict)
    ]
    missing_w = [str(x) for x in decode_json_list(row["missing_context_warnings_json"])]
    ungr_w = [str(x) for x in decode_json_list(row["ungrounded_warnings_json"])]
    excl_c = [
        OutreachExcludedClaim(**x)
        for x in json.loads(row["excluded_claims_json"] or "[]")
        if isinstance(x, dict)
    ]
    safety_n = [str(x) for x in decode_json_list(row["safety_notices_json"])]

    has_manual = bool(
        row["edited_body"] is not None
        and (
            row["edited_body"] != row["generated_body"]
            or (row["edited_subject"] or "") != (row["generated_subject"] or "")
        )
    )

    return OutreachDraftDetailResponse(
        id=int(row["id"]),
        contact_id=int(row["contact_id"]),
        contact_name=str(row["contact_name"]),
        company_id=int(row["company_id"]) if row["company_id"] is not None else None,
        company_name=row["company_name"],
        job_id=int(row["job_id"]) if row["job_id"] is not None else None,
        job_title=row["job_title"],
        application_id=int(row["application_id"]) if row["application_id"] is not None else None,
        purpose=row["purpose"],  # type: ignore[arg-type]
        purpose_label=PURPOSE_CATALOG[row["purpose"]][0],  # type: ignore[index]
        channel=row["channel"],  # type: ignore[arg-type]
        tone=row["tone"],  # type: ignore[arg-type]
        length_preference=row["length_preference"],  # type: ignore[arg-type]
        provider=row["provider"],  # type: ignore[arg-type]
        model_name=row["model_name"],
        agent_run_id=int(row["agent_run_id"]) if row["agent_run_id"] is not None else None,
        status=row["status"],  # type: ignore[arg-type]
        effective_subject=eff_sub,
        effective_body=eff_body,
        char_count=len(eff_body),
        current_version_number=int(row["current_version_number"]),
        has_manual_edits=has_manual,
        confirmed_sent_at=row["confirmed_sent_at"],
        confirmed_interaction_id=(
            int(row["confirmed_interaction_id"]) if row["confirmed_interaction_id"] is not None else None
        ),
        missing_context_warning_count=len(missing_w),
        ungrounded_warning_count=len(ungr_w),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
        user_talking_points=row["user_talking_points"],
        generated_subject=row["generated_subject"],
        generated_body=str(row["generated_body"]),
        edited_subject=row["edited_subject"],
        edited_body=row["edited_body"],
        generated_sha256=str(row["generated_sha256"]),
        edited_sha256=row["edited_sha256"],
        evidence_refs=ev_refs,
        missing_context_warnings=missing_w,
        ungrounded_warnings=ungr_w,
        excluded_claims=excl_c,
        safety_notices=safety_n,
        versions=[
            OutreachDraftVersionItem(
                id=int(v["id"]),
                draft_id=int(v["draft_id"]),
                version_number=int(v["version_number"]),
                subject_snapshot=v["subject_snapshot"],
                body_snapshot=str(v["body_snapshot"]),
                provider=str(v["provider"]),
                edit_kind=str(v["edit_kind"]),
                change_note=v["change_note"],
                created_at=str(v["created_at"]),
            )
            for v in versions
        ],
        audit_logs=[
            OutreachDraftAuditLogItem(
                id=int(a["id"]),
                draft_id=int(a["draft_id"]),
                action=str(a["action"]),
                details=json.loads(a["details_json"] or "{}"),
                created_at=str(a["created_at"]),
            )
            for a in audits
        ],
    )


def _persist_generated_draft(
    db: DatabaseManager,
    *,
    payload: OutreachDraftGenerateRequest,
    ctx: dict[str, Any],
    subject: str | None,
    body: str,
    provider_label: Literal["deterministic", "local_llm", "cloud_llm_with_consent"],
    model_name: str | None,
    agent_run_id: int | None,
    ungrounded_warnings: list[str],
) -> OutreachDraftDetailResponse:
    now = utc_now_iso()
    eff_subject = None if payload.channel == "linkedin_connection" else clean_optional_str(subject)
    eff_body = (
        _trim_linkedin_connection(body, 300)
        if payload.channel == "linkedin_connection" and len(body) > 300
        else body.strip()
    )
    gen_sha = _sha256_text(f"{eff_subject or ''}\n{eff_body}")
    comp_id = int(ctx["company"]["id"]) if ctx["company"] is not None else None
    job_id = int(ctx["job"]["id"]) if ctx["job"] is not None else None
    app_id = int(ctx["application"]["id"]) if ctx["application"] is not None else None

    with db.transaction() as conn:
        cur = conn.execute(
            """
            INSERT INTO outreach_drafts (
                contact_id, company_id, job_id, application_id,
                purpose, channel, tone, length_preference,
                user_talking_points, generated_subject, generated_body,
                edited_subject, edited_body,
                provider, model_name, agent_run_id,
                evidence_refs_json, missing_context_warnings_json,
                ungrounded_warnings_json, excluded_claims_json, safety_notices_json,
                status, generated_sha256, edited_sha256, current_version_number,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?, ?, 1, ?, ?);
            """,
            (
                payload.contact_id,
                comp_id,
                job_id,
                app_id,
                payload.purpose,
                payload.channel,
                payload.tone,
                payload.length_preference,
                ctx["clean_talking_points"],
                eff_subject,
                eff_body,
                eff_subject,
                eff_body,
                provider_label,
                model_name,
                agent_run_id,
                json.dumps([e.model_dump() for e in ctx["evidence_refs"]], ensure_ascii=False),
                json.dumps(ctx["missing_warnings"], ensure_ascii=False),
                json.dumps(ungrounded_warnings, ensure_ascii=False),
                json.dumps([c.model_dump() for c in ctx["excluded_claims"]], ensure_ascii=False),
                json.dumps(ctx["safety_notices"], ensure_ascii=False),
                gen_sha,
                gen_sha,
                now,
                now,
            ),
        )
        draft_id = int(cur.lastrowid)
        conn.execute(
            """
            INSERT INTO outreach_draft_versions (
                draft_id, version_number, subject_snapshot, body_snapshot,
                provider, edit_kind, change_note, created_at
            ) VALUES (?, 1, ?, ?, ?, 'generated', ?, ?);
            """,
            (
                draft_id,
                eff_subject,
                eff_body,
                provider_label,
                f"Initial draft generated via {provider_label}",
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO outreach_draft_audit_logs (
                draft_id, action, details_json, created_at
            ) VALUES (?, 'created', ?, ?);
            """,
            (
                draft_id,
                json.dumps(
                    {
                        "purpose": payload.purpose,
                        "channel": payload.channel,
                        "provider": provider_label,
                        "agent_run_id": agent_run_id,
                        "missing_context_count": len(ctx["missing_warnings"]),
                        "ungrounded_count": len(ungrounded_warnings),
                    },
                    ensure_ascii=False,
                ),
                now,
            ),
        )
        return _hydrate_draft_detail(conn, draft_id)


def _build_orchestrator_ai_payload(
    ctx: dict[str, Any],
    payload: OutreachDraftGenerateRequest,
) -> dict[str, Any]:
    """Assemble strict privacy-aware input for AgentOrchestrator / PrivacyGate (zero private_notes!)."""
    contact = ctx["contact"]
    cand = ctx["candidate"]
    job = ctx["job"]
    company = ctx["company"]
    ints = ctx["confirmed_interactions"]

    comp_name = (
        str(company["name"])
        if company is not None
        else (str(job["company_name"]) if job is not None else clean_optional_str(contact["organization_name"]))
    )

    verified_facts: list[str] = []
    for sk in ctx["verified_skills"][:6]:
        verified_facts.append(f"Verified skill: {sk['name']} (Proficiency L{sk['level']})")
    for pr in ctx["verified_projects"][:2]:
        verified_facts.append(f"Verified project {pr['repo_name']}: {pr['highlight']}")
    if cand is not None and (cand["degree"] or cand["university"]):
        verified_facts.append(
            f"Education: {cand['degree'] or 'Degree'} in {cand['branch'] or 'Engineering'} ({cand['graduation_year'] or 'N/A'})"
        )
    if ctx["application"] is not None and (ctx["application"]["applied_at"] or ctx["application"]["application_date"]):
        verified_facts.append(
            f"Submitted application recorded on {str(ctx['application']['applied_at'] or ctx['application']['application_date'])[:10]}"
        )

    verified_company_claims = [
        f"[{c['confidence_level']}] {c['claim_text']}" for c in ctx["company_claims"][:4]
    ]

    prior_summary: str | None = None
    if ints:
        prior_summary = (
            f"Confirmed {ints[0]['interaction_type']} on {str(ints[0]['interaction_at'])[:10]}: "
            f"{ints[0]['summary']}"
        )

    rules = [
        "Use ONLY facts inside verified_facts and verified_company_claims.",
        "NEVER invent metrics, projects, skills, or prior conversations.",
        "Keep channel formatting natural; if channel is linkedin_connection, keep body <= 300 characters.",
        "Do NOT assume referral agreement or prior contact if has_confirmed_prior_interaction is false.",
    ]

    return {
        "purpose": payload.purpose,
        "channel": payload.channel,
        "tone": payload.tone,
        "length_preference": payload.length_preference,
        "contact_name": str(contact["full_name"]),
        "contact_email": clean_optional_str(contact["email"]),
        "contact_role_summary": f"{contact['category']} ({contact['current_title'] or 'Title unspecified'})",
        "company_name": comp_name,
        "job_title": str(job["title"]) if job is not None else None,
        "candidate_name": clean_optional_str(cand["full_name"]) if cand is not None else None,
        "email": clean_optional_str(cand["email"]) if cand is not None else None,
        "university": clean_optional_str(cand["university"]) if cand is not None else None,
        "has_confirmed_prior_interaction": bool(ctx["has_confirmed_interactions"]),
        "prior_interaction_summary": prior_summary,
        "verified_facts": verified_facts,
        "verified_company_claims": verified_company_claims,
        "user_talking_points": ctx["clean_talking_points"],
        "drafting_rules": rules,
    }


def _rehydrate_anonymized_tokens(
    subject: str | None, body: str, ctx: dict[str, Any]
) -> tuple[str | None, str]:
    """Replace PrivacyGate generalizations ('Candidate A', 'Recipient A') locally AFTER cloud return."""
    recipient_first = str(ctx["contact"]["full_name"]).strip().split()[0]
    cand_name = (
        clean_optional_str(ctx["candidate"]["full_name"])
        if ctx["candidate"] is not None
        else None
    ) or "[Your Name]"

    def _sub(text: str | None) -> str | None:
        if text is None:
            return None
        out = re.sub(r"\bRecipient A\b", recipient_first, text)
        out = re.sub(r"\bCandidate A\b", cand_name, out)
        return out

    return _sub(subject), (_sub(body) or body)


def _finalize_ai_run_to_draft(
    db: DatabaseManager,
    *,
    payload: OutreachDraftGenerateRequest,
    ctx: dict[str, Any],
    run_detail: Any,
    expected_provider: Literal["local_llm", "cloud_llm_with_consent"],
) -> OutreachDraftActionResponse:
    res_payload = run_detail.result_payload or {}
    ai_sub = clean_optional_str(res_payload.get("subject"))
    ai_body = clean_optional_str(res_payload.get("body"))

    if not ai_body:
        det_sub, det_body = _compose_deterministic_outreach(
            ctx,
            purpose=payload.purpose,
            channel=payload.channel,
            tone=payload.tone,
            length_preference=payload.length_preference,
        )
        ctx["safety_notices"].append(
            f"AI output was empty (run #{run_detail.id}); safely reverted to verified deterministic draft."
        )
        draft = _persist_generated_draft(
            db,
            payload=payload,
            ctx=ctx,
            subject=det_sub,
            body=det_body,
            provider_label="deterministic",
            model_name=None,
            agent_run_id=run_detail.id,
            ungrounded_warnings=[],
        )
        return OutreachDraftActionResponse(
            status="fallback_deterministic",
            draft=draft,
            provider_notice="AI draft was empty; produced verified offline deterministic draft cleanly.",
        )

    if expected_provider == "cloud_llm_with_consent":
        ai_sub, ai_body = _rehydrate_anonymized_tokens(ai_sub, ai_body, ctx)

    ungrounded, hard_fail = _validate_draft_truthfulness(ai_sub, ai_body, ctx, payload.channel)
    if hard_fail:
        det_sub, det_body = _compose_deterministic_outreach(
            ctx,
            purpose=payload.purpose,
            channel=payload.channel,
            tone=payload.tone,
            length_preference=payload.length_preference,
        )
        ctx["safety_notices"].append(
            f"AI draft (run #{run_detail.id}) failed truthfulness verification ({'; '.join(ungrounded)}); "
            "safely reverted to verified deterministic draft."
        )
        draft = _persist_generated_draft(
            db,
            payload=payload,
            ctx=ctx,
            subject=det_sub,
            body=det_body,
            provider_label="deterministic",
            model_name=None,
            agent_run_id=run_detail.id,
            ungrounded_warnings=ungrounded,
        )
        return OutreachDraftActionResponse(
            status="fallback_deterministic",
            draft=draft,
            provider_notice=(
                "AI draft included unverified claims/metrics or invented relationship phrasing; "
                "safely reverted to verified deterministic draft."
            ),
        )

    draft = _persist_generated_draft(
        db,
        payload=payload,
        ctx=ctx,
        subject=ai_sub,
        body=ai_body,
        provider_label=expected_provider,
        model_name=run_detail.model_name,
        agent_run_id=run_detail.id,
        ungrounded_warnings=ungrounded,
    )
    return OutreachDraftActionResponse(
        status="created",
        draft=draft,
        provider_notice=f"Drafted via {expected_provider} (Agent Run #{run_detail.id}). Copy/export to send manually.",
    )


# --- 7. Public Service Entrypoints ---


def generate_outreach_draft(
    db: DatabaseManager,
    payload: OutreachDraftGenerateRequest,
    *,
    orchestrator: Any = None,
) -> OutreachDraftActionResponse:
    """Draft a personalized, grounded outreach or follow-up message (offline default; optional local/cloud AI via P6.01)."""
    with db.connection() as conn:
        ctx = _gather_outreach_context(
            conn,
            contact_id=payload.contact_id,
            company_id=payload.company_id,
            job_id=payload.job_id,
            application_id=payload.application_id,
            purpose=payload.purpose,
            user_talking_points=payload.user_talking_points,
        )

    if payload.provider_mode == "deterministic":
        sub, body = _compose_deterministic_outreach(
            ctx,
            purpose=payload.purpose,
            channel=payload.channel,
            tone=payload.tone,
            length_preference=payload.length_preference,
        )
        ungrounded, _ = _validate_draft_truthfulness(sub, body, ctx, payload.channel)
        draft = _persist_generated_draft(
            db,
            payload=payload,
            ctx=ctx,
            subject=sub,
            body=body,
            provider_label="deterministic",
            model_name=None,
            agent_run_id=None,
            ungrounded_warnings=ungrounded,
        )
        return OutreachDraftActionResponse(
            status="created",
            draft=draft,
            provider_notice="Drafted offline deterministically at Rs. 0 from verified records. Never auto-sends.",
        )

    if orchestrator is None:
        sub, body = _compose_deterministic_outreach(
            ctx,
            purpose=payload.purpose,
            channel=payload.channel,
            tone=payload.tone,
            length_preference=payload.length_preference,
        )
        ctx["safety_notices"].append(
            "AgentOrchestrator unavailable; safely generated offline deterministic draft instead."
        )
        draft = _persist_generated_draft(
            db,
            payload=payload,
            ctx=ctx,
            subject=sub,
            body=body,
            provider_label="deterministic",
            model_name=None,
            agent_run_id=None,
            ungrounded_warnings=[],
        )
        return OutreachDraftActionResponse(
            status="fallback_deterministic",
            draft=draft,
            provider_notice="AgentOrchestrator unavailable; fell back cleanly to verified offline draft.",
        )

    ai_payload = _build_orchestrator_ai_payload(ctx, payload)
    run_detail = orchestrator.submit_run(
        AgentRunCreateRequest(
            task_id="outreach.draft_message",
            payload=ai_payload,
            requested_provider=payload.provider_mode,
            execution_policy=(
                POLICY_CLOUD_WITH_APPROVAL
                if payload.provider_mode == "gemini_free"
                else POLICY_LOCAL_FIRST
            ),
            model_name=payload.model_name,
            execution_mode="sync",
            approval_token=payload.approval_token,
            confirm_external_data_warning=payload.confirm_external_data_warning,
            input_refs={
                "contact_id": payload.contact_id,
                "company_id": int(ctx["company"]["id"]) if ctx["company"] is not None else None,
                "job_id": int(ctx["job"]["id"]) if ctx["job"] is not None else None,
            },
        )
    )

    if run_detail.status == "awaiting_approval":
        pa = run_detail.pending_approval
        return OutreachDraftActionResponse(
            status="awaiting_approval",
            pending_cloud_approval=OutreachPendingCloudApproval(
                run_id=run_detail.id,
                approval_token=pa.approval_token if pa else None,
                provider="gemini_free",
                model_name=run_detail.model_name,
                privacy_gate_status=run_detail.privacy_gate_status,
                sanitized_payload=pa.sanitized_payload if pa else {},
                redacted_fields=pa.redacted_fields if pa else [],
                excluded_fields=pa.excluded_fields if pa else [],
                provider_terms_notice=pa.provider_terms_notice if pa else None,
            ),
            provider_notice=(
                "Cloud drafting paused at Privacy Gate: review redacted payload and grant single-use consent before external dispatch."
            ),
        )

    if run_detail.status == "blocked_by_privacy":
        return OutreachDraftActionResponse(
            status="blocked_by_privacy",
            pending_cloud_approval=OutreachPendingCloudApproval(
                run_id=run_detail.id,
                provider=payload.provider_mode,
                model_name=run_detail.model_name,
                privacy_gate_status=run_detail.privacy_gate_status,
                block_reason=run_detail.safe_error_summary,
            ),
            provider_notice=run_detail.safe_error_summary or "Blocked by Privacy Gate.",
        )

    if run_detail.status != "succeeded" or not run_detail.result_payload:
        if payload.provider_mode == "ollama":
            det_sub, det_body = _compose_deterministic_outreach(
                ctx,
                purpose=payload.purpose,
                channel=payload.channel,
                tone=payload.tone,
                length_preference=payload.length_preference,
            )
            ctx["safety_notices"].append(
                f"Local Ollama drafting unavailable/failed ({run_detail.safe_error_summary or run_detail.status}); fell back cleanly to deterministic offline template."
            )
            draft = _persist_generated_draft(
                db,
                payload=payload,
                ctx=ctx,
                subject=det_sub,
                body=det_body,
                provider_label="deterministic",
                model_name=None,
                agent_run_id=run_detail.id,
                ungrounded_warnings=[],
            )
            return OutreachDraftActionResponse(
                status="fallback_deterministic",
                draft=draft,
                provider_notice=(
                    "Local Ollama was unavailable or failed (did NOT switch to cloud); "
                    "generated verified offline deterministic draft instead."
                ),
            )
        return OutreachDraftActionResponse(
            status="provider_unavailable",
            provider_notice=run_detail.safe_error_summary or f"Provider '{payload.provider_mode}' failed cleanly.",
        )

    exp_prov: Literal["local_llm", "cloud_llm_with_consent"] = (
        "cloud_llm_with_consent" if run_detail.provider == "gemini_free" else "local_llm"
    )
    return _finalize_ai_run_to_draft(
        db,
        payload=payload,
        ctx=ctx,
        run_detail=run_detail,
        expected_provider=exp_prov,
    )


def approve_cloud_outreach_draft(
    db: DatabaseManager,
    *,
    run_id: int,
    payload: OutreachCloudApproveRequest,
    orchestrator: Any,
) -> OutreachDraftActionResponse:
    """Complete a PrivacyGate-consented Gemini outreach run and persist the validated draft."""
    if orchestrator is None:
        raise ConflictError("AgentOrchestrator is unavailable.")
    with db.connection() as conn:
        ctx = _gather_outreach_context(
            conn,
            contact_id=payload.draft_request.contact_id,
            company_id=payload.draft_request.company_id,
            job_id=payload.draft_request.job_id,
            application_id=payload.draft_request.application_id,
            purpose=payload.draft_request.purpose,
            user_talking_points=payload.draft_request.user_talking_points,
        )

    approval_req = AgentRunApprovalRequest(
        approve=payload.approve,
        approval_token=payload.approval_token,
        confirm_external_data_warning=payload.confirm_external_data_warning,
        decision_note=payload.decision_note,
        sanitized_payload_override=payload.sanitized_payload_override,
    )
    run_detail = orchestrator.approve_run(run_id, approval_req)
    if not payload.approve or run_detail.status in ("cancelled", "blocked_by_privacy"):
        return OutreachDraftActionResponse(
            status="blocked_by_privacy",
            provider_notice=run_detail.safe_error_summary or "Cloud outreach approval declined; no external data sent.",
        )
    if run_detail.status != "succeeded" or not run_detail.result_payload:
        return OutreachDraftActionResponse(
            status="provider_unavailable",
            provider_notice=run_detail.safe_error_summary or "Gemini execution failed cleanly after approval.",
        )

    return _finalize_ai_run_to_draft(
        db,
        payload=payload.draft_request,
        ctx=ctx,
        run_detail=run_detail,
        expected_provider="cloud_llm_with_consent",
    )


def list_outreach_drafts(
    db: DatabaseManager,
    *,
    contact_id: int | None = None,
    company_id: int | None = None,
    job_id: int | None = None,
    status: str | None = None,
    q: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> PaginatedResponse[OutreachDraftSummaryResponse]:
    """Filter and paginate saved outreach drafts (explicitly distinct from confirmed sent interactions)."""
    clauses = ["1=1"]
    params: list[Any] = []
    if contact_id is not None:
        clauses.append("od.contact_id = ?")
        params.append(contact_id)
    if company_id is not None:
        clauses.append("od.company_id = ?")
        params.append(company_id)
    if job_id is not None:
        clauses.append("od.job_id = ?")
        params.append(job_id)
    if status:
        clauses.append("od.status = ?")
        params.append(status)
    if clean_optional_str(q):
        like = f"%{q.strip()}%"  # type: ignore[union-attr]
        clauses.append(
            "(c.full_name LIKE ? OR COALESCE(od.edited_body, od.generated_body) LIKE ? "
            "OR COALESCE(od.edited_subject, od.generated_subject, '') LIKE ?)"
        )
        params.extend([like, like, like])

    with db.connection() as conn:
        rows = conn.execute(
            f"""
            SELECT od.*, c.full_name AS contact_name, co.name AS company_name, j.title AS job_title
            FROM outreach_drafts od
            JOIN contacts c ON c.id = od.contact_id
            LEFT JOIN companies co ON co.id = od.company_id
            LEFT JOIN jobs j ON j.id = od.job_id
            WHERE {' AND '.join(clauses)};
            """,
            params,
        ).fetchall()

    items: list[OutreachDraftSummaryResponse] = []
    for row in rows:
        eff_sub = row["edited_subject"] if row["edited_body"] is not None else row["generated_subject"]
        eff_body = str(row["edited_body"] if row["edited_body"] is not None else row["generated_body"])
        has_manual = bool(
            row["edited_body"] is not None
            and (
                row["edited_body"] != row["generated_body"]
                or (row["edited_subject"] or "") != (row["generated_subject"] or "")
            )
        )
        items.append(
            OutreachDraftSummaryResponse(
                id=int(row["id"]),
                contact_id=int(row["contact_id"]),
                contact_name=str(row["contact_name"]),
                company_id=int(row["company_id"]) if row["company_id"] is not None else None,
                company_name=row["company_name"],
                job_id=int(row["job_id"]) if row["job_id"] is not None else None,
                job_title=row["job_title"],
                application_id=int(row["application_id"]) if row["application_id"] is not None else None,
                purpose=row["purpose"],  # type: ignore[arg-type]
                purpose_label=PURPOSE_CATALOG[row["purpose"]][0],  # type: ignore[index]
                channel=row["channel"],  # type: ignore[arg-type]
                tone=row["tone"],  # type: ignore[arg-type]
                length_preference=row["length_preference"],  # type: ignore[arg-type]
                provider=row["provider"],  # type: ignore[arg-type]
                model_name=row["model_name"],
                agent_run_id=int(row["agent_run_id"]) if row["agent_run_id"] is not None else None,
                status=row["status"],  # type: ignore[arg-type]
                effective_subject=eff_sub,
                effective_body=eff_body,
                char_count=len(eff_body),
                current_version_number=int(row["current_version_number"]),
                has_manual_edits=has_manual,
                confirmed_sent_at=row["confirmed_sent_at"],
                confirmed_interaction_id=(
                    int(row["confirmed_interaction_id"])
                    if row["confirmed_interaction_id"] is not None
                    else None
                ),
                missing_context_warning_count=len(decode_json_list(row["missing_context_warnings_json"])),
                ungrounded_warning_count=len(decode_json_list(row["ungrounded_warnings_json"])),
                created_at=str(row["created_at"]),
                updated_at=str(row["updated_at"]),
            )
        )

    paged, total = sort_and_paginate_items(
        items,
        sort_by="updated_at",
        sort_order="desc",
        key_builders={
            "updated_at": lambda x: x.updated_at,
            "created_at": lambda x: x.created_at,
            "status": lambda x: x.status,
        },
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse[OutreachDraftSummaryResponse](
        items=paged,
        total=total,
        limit=limit,
        offset=offset,
        page=(offset // limit) + 1,
        page_size=limit,
        sort_by="updated_at",
        sort_order="desc",
    )


def get_outreach_draft(db: DatabaseManager, draft_id: int) -> OutreachDraftDetailResponse:
    """Retrieve one outreach draft with original vs edited copies, provenance, warnings & versions."""
    with db.connection() as conn:
        return _hydrate_draft_detail(conn, draft_id)


def update_outreach_draft(
    db: DatabaseManager,
    draft_id: int,
    payload: OutreachDraftEditRequest,
) -> OutreachDraftDetailResponse:
    """Save candidate edits cleanly (preserves generated baseline untouched; NEVER creates interaction!)."""
    now = utc_now_iso()
    with db.transaction() as conn:
        row = conn.execute("SELECT * FROM outreach_drafts WHERE id = ?;", (draft_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"Outreach draft {draft_id} was not found.")
        if row["status"] == "confirmed_sent":
            raise ConflictError(
                "This draft was already confirmed sent and linked to an interaction; create a new draft for follow-up edits."
            )

        ctx = _gather_outreach_context(
            conn,
            contact_id=int(row["contact_id"]),
            company_id=int(row["company_id"]) if row["company_id"] is not None else None,
            job_id=int(row["job_id"]) if row["job_id"] is not None else None,
            application_id=int(row["application_id"]) if row["application_id"] is not None else None,
            purpose=row["purpose"],  # type: ignore[arg-type]
            user_talking_points=row["user_talking_points"],
        )

        new_sub = (
            None
            if row["channel"] == "linkedin_connection"
            else clean_optional_str(payload.edited_subject)
        )
        new_body = payload.edited_body.strip()
        ungrounded, _ = _validate_draft_truthfulness(new_sub, new_body, ctx, row["channel"])

        target_status = payload.status or (
            "edited"
            if (
                new_body != row["generated_body"]
                or (new_sub or "") != (row["generated_subject"] or "")
            )
            else str(row["status"])
        )
        next_ver = int(row["current_version_number"]) + 1
        ed_sha = _sha256_text(f"{new_sub or ''}\n{new_body}")

        conn.execute(
            """
            UPDATE outreach_drafts
            SET edited_subject = ?, edited_body = ?, edited_sha256 = ?,
                status = ?, ungrounded_warnings_json = ?,
                current_version_number = ?, updated_at = ?
            WHERE id = ?;
            """,
            (
                new_sub,
                new_body,
                ed_sha,
                target_status,
                json.dumps(ungrounded, ensure_ascii=False),
                next_ver,
                now,
                draft_id,
            ),
        )
        conn.execute(
            """
            INSERT INTO outreach_draft_versions (
                draft_id, version_number, subject_snapshot, body_snapshot,
                provider, edit_kind, change_note, created_at
            ) VALUES (?, ?, ?, ?, 'user_edit', 'manual_edit', ?, ?);
            """,
            (
                draft_id,
                next_ver,
                new_sub,
                new_body,
                clean_optional_str(payload.change_note) or "Candidate edited draft",
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO outreach_draft_audit_logs (
                draft_id, action, details_json, created_at
            ) VALUES (?, 'edited', ?, ?);
            """,
            (
                draft_id,
                json.dumps(
                    {
                        "version_number": next_ver,
                        "status": target_status,
                        "ungrounded_count": len(ungrounded),
                    },
                    ensure_ascii=False,
                ),
                now,
            ),
        )
        return _hydrate_draft_detail(conn, draft_id)


def export_outreach_draft(
    db: DatabaseManager,
    draft_id: int,
    fmt: Literal["md", "txt"],
) -> tuple[str, str, bytes]:
    """Export effective draft as clean copy/send .md or .txt file (logs export cleanly)."""
    detail = get_outreach_draft(db, draft_id)
    now = utc_now_iso()
    with db.transaction() as conn:
        conn.execute(
            """
            INSERT INTO outreach_draft_audit_logs (draft_id, action, details_json, created_at)
            VALUES (?, 'exported', ?, ?);
            """,
            (draft_id, json.dumps({"format": fmt}), now),
        )

    safe_name = re.sub(r"[^a-zA-Z0-9_-]+", "_", detail.contact_name.lower()).strip("_") or f"contact_{detail.contact_id}"
    if fmt == "txt":
        lines = []
        if detail.effective_subject:
            lines.append(f"Subject: {detail.effective_subject}")
            lines.append("")
        lines.append(detail.effective_body)
        return f"outreach_{safe_name}_v{detail.current_version_number}.txt", "text/plain; charset=utf-8", ("\n".join(lines) + "\n").encode("utf-8")

    md_lines = [
        f"# Outreach Draft — {detail.contact_name}",
        "",
        f"- **Purpose:** {detail.purpose_label}",
        f"- **Channel:** {detail.channel}",
        f"- **Status:** {detail.status} (v{detail.current_version_number})",
        f"- **Provider:** {detail.provider}",
    ]
    if detail.company_name:
        md_lines.append(f"- **Company:** {detail.company_name}")
    if detail.job_title:
        md_lines.append(f"- **Target Role:** {detail.job_title}")
    if detail.effective_subject:
        md_lines.append(f"- **Subject:** {detail.effective_subject}")
    md_lines.extend(["", "---", "", detail.effective_body, ""])
    if detail.evidence_refs:
        md_lines.append("## Grounded Evidence Citations")
        for ev in detail.evidence_refs:
            md_lines.append(f"- `{ev.source_type}`: {ev.source_title}")
    return f"outreach_{safe_name}_v{detail.current_version_number}.md", "text/markdown; charset=utf-8", ("\n".join(md_lines) + "\n").encode("utf-8")


def confirm_outreach_draft_sent(
    db: DatabaseManager,
    draft_id: int,
    payload: OutreachConfirmSentRequest,
) -> tuple[OutreachDraftDetailResponse, Any]:
    """Explicit manual confirmation that user actually sent this message; logs outgoing contact_interaction."""
    now = utc_now_iso()
    with db.connection() as conn:
        row = conn.execute("SELECT * FROM outreach_drafts WHERE id = ?;", (draft_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"Outreach draft {draft_id} was not found.")
        if row["status"] == "confirmed_sent":
            raise ConflictError(f"Draft #{draft_id} was already confirmed sent on {row['confirmed_sent_at']}.")
        if row["status"] == "archived":
            raise ConflictError("Archived draft cannot be confirmed sent; unarchive or create a new draft.")

        crow = conn.execute("SELECT * FROM contacts WHERE id = ?;", (row["contact_id"],)).fetchone()
        if crow is None:
            raise NotFoundError(f"Contact {row['contact_id']} was not found.")
        if crow["do_not_contact"] or crow["relationship_status"] == "do_not_contact":
            raise ConflictError(
                f"Contact '{crow['full_name']}' is marked Do Not Contact; confirming sent outreach is blocked."
            )

    contact_id = int(row["contact_id"])
    eff_channel = _effective_interaction_channel(
        str(row["channel"]), payload.channel, crow["preferred_channel"]
    )
    eff_itype = _interaction_type_for_purpose(str(row["purpose"]), eff_channel)
    eff_sub = row["edited_subject"] if row["edited_body"] is not None else row["generated_subject"]
    eff_body = str(row["edited_body"] if row["edited_body"] is not None else row["generated_body"])
    sent_at = clean_optional_str(payload.sent_at) or now
    default_sum = (
        f"Sent {PURPOSE_CATALOG[row['purpose']][0]} via {eff_channel.replace('_', ' ')}"
        + (f" — {eff_sub}" if eff_sub else "")
    )[:380]

    # Log real interaction strictly through contacts_service (links outreach_draft_id cleanly!)
    contact_detail = contacts_service.create_interaction(
        db,
        contact_id,
        ContactInteractionCreate(
            company_id=int(row["company_id"]) if row["company_id"] is not None else None,
            job_id=int(row["job_id"]) if row["job_id"] is not None else None,
            application_id=int(row["application_id"]) if row["application_id"] is not None else None,
            outreach_draft_id=draft_id,
            interaction_at=sent_at,
            channel=eff_channel,  # type: ignore[arg-type]
            direction="outgoing",
            interaction_type=eff_itype,  # type: ignore[arg-type]
            summary=clean_optional_str(payload.interaction_summary) or default_sum,
            private_notes=clean_optional_str(payload.private_notes),
            outcome=clean_optional_str(payload.outcome) or "Sent manually by user",
            follow_up_required=payload.follow_up_required or bool(payload.schedule_follow_up_date),
            complete_follow_up_id=payload.complete_follow_up_id,
            new_relationship_status=payload.new_relationship_status,
        ),
    )

    # Identify newly created interaction ID
    new_int_id = next(
        (it.id for it in contact_detail.interactions if it.outreach_draft_id == draft_id),
        contact_detail.interactions[0].id if contact_detail.interactions else None,
    )

    # Optional follow-up schedule synced with P2.09 queue
    if payload.schedule_follow_up_date:
        fu_title = (
            clean_optional_str(payload.schedule_follow_up_title)
            or f"Follow up with {crow['full_name']} after {PURPOSE_CATALOG[row['purpose']][0]}"
        )
        contacts_service.schedule_contact_follow_up(
            db,
            contact_id,
            ContactFollowUpScheduleRequest(
                title=fu_title,
                due_date=payload.schedule_follow_up_date,
                company_id=int(row["company_id"]) if row["company_id"] is not None else None,
                application_id=int(row["application_id"]) if row["application_id"] is not None else None,
                source_event_id=new_int_id,
                description=f"Scheduled after sending Outreach Draft #{draft_id}.",
            ),
        )
        contact_detail = contacts_service.get_contact_detail(db, contact_id)

    with db.transaction() as conn:
        next_ver = int(row["current_version_number"]) + 1
        conn.execute(
            """
            UPDATE outreach_drafts
            SET status = 'confirmed_sent',
                confirmed_sent_at = ?,
                confirmed_interaction_id = ?,
                current_version_number = ?,
                updated_at = ?
            WHERE id = ?;
            """,
            (sent_at, new_int_id, next_ver, now, draft_id),
        )
        conn.execute(
            """
            INSERT INTO outreach_draft_versions (
                draft_id, version_number, subject_snapshot, body_snapshot,
                provider, edit_kind, change_note, created_at
            ) VALUES (?, ?, ?, ?, ?, 'confirmed_sent', ?, ?);
            """,
            (
                draft_id,
                next_ver,
                eff_sub,
                eff_body,
                row["provider"],
                f"User confirmed sent manually; linked interaction #{new_int_id}",
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO outreach_draft_audit_logs (
                draft_id, action, details_json, created_at
            ) VALUES (?, 'confirmed_sent', ?, ?);
            """,
            (
                draft_id,
                json.dumps(
                    {
                        "interaction_id": new_int_id,
                        "channel": eff_channel,
                        "sent_at": sent_at,
                        "scheduled_follow_up_date": payload.schedule_follow_up_date,
                    },
                    ensure_ascii=False,
                ),
                now,
            ),
        )
        draft_detail = _hydrate_draft_detail(conn, draft_id)

    return draft_detail, contact_detail
