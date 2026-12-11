"""P11.01 Application Form Analyzer Orchestration, Career Vault Mapping & Snapshot Diffing.

Strictly READ-ONLY against external ATS URLs:
- Inspects existing jobs/applications/ats_posting_links to preview target URLs first.
- Requires explicit confirm_target_navigation=True before launching Playwright.
- Maps detected form schema to verified Career Vault entities ONLY as reviewable suggestions.
- Never enters values, selects options, uploads files, or submits forms.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any
from urllib.parse import urlparse

from app.core.config import Settings
from app.core.exceptions import BadRequestError, NotFoundError
from app.core.helpers import clean_optional_str, decode_json_list, utc_now_iso
from app.db import DatabaseManager
from app.schemas.form_analyzer import (
    ATSPlatformChoice,
    BrowserAvailabilityResponse,
    FormAnalysisRunResponse,
    FormAnalysisSnapshotDetailResponse,
    FormAnalysisSnapshotSummaryResponse,
    FormAnalyzeActionResponse,
    FormAnalyzeRequest,
    FormAnalyzeTargetPreviewResponse,
    FormAnalyzerWorkspaceResponse,
    FormFieldMappingResponse,
    FormFieldMappingUpdateRequest,
    FormFieldResponse,
    FormSnapshotDiffResponse,
    FormSnapshotReviewRequest,
    MappingStatusChoice,
)
from app.services.form_analyzer_browser import (
    BrowserDriverFn,
    BrowserInspectionResult,
    probe_browser_availability,
    run_readonly_playwright_inspection,
)
from app.services.form_dom_extractor import redact_url_tokens
from app.services.job_parser import DnsResolver

_SENSITIVE_CANONICAL_TYPES = frozenset(
    {
        "work_authorization",
        "sponsorship",
        "demographic_eeoc",
        "salary_expectation",
        "relocation",
        "availability",
        "legal_declaration",
        "consent_terms",
        "electronic_signature",
        "otp_verification",
    }
)


def _browser_availability_resp(settings: Settings) -> BrowserAvailabilityResponse:
    info = probe_browser_availability(settings)
    return BrowserAvailabilityResponse(
        playwright_installed=info.playwright_installed,
        playwright_version=info.playwright_version,
        playwright_browsers_path=info.playwright_browsers_path,
        cached_chromium_available=info.cached_chromium_available,
        chrome_path=info.chrome_path,
        edge_path=info.edge_path,
        preferred_engine=info.preferred_engine,
        is_ready=info.is_ready,
        missing_prerequisite=info.missing_prerequisite,
        manual_setup_hint=info.manual_setup_hint,
    )


def _hint_platform_from_url(url: str | None) -> ATSPlatformChoice:
    if not url:
        return "unknown"
    low = url.lower()
    if "greenhouse.io" in low or "gh_jid=" in low:
        return "greenhouse"
    if "lever.co" in low:
        return "lever"
    if "ashbyhq.com" in low:
        return "ashby"
    return "unknown"


# --- 1. Target Preview Before Any Browser Navigation ---


def preview_target_urls(
    db: DatabaseManager,
    settings: Settings,
    *,
    job_id: int | None = None,
    application_id: int | None = None,
) -> FormAnalyzeTargetPreviewResponse:
    """Gather existing ATS apply URLs / job canonical URLs so the user inspects targets before launch."""
    avail = _browser_availability_resp(settings)
    if job_id is None and application_id is None:
        return FormAnalyzeTargetPreviewResponse(browser_availability=avail)

    candidate_urls: list[dict[str, str]] = []
    seen_urls: set[str] = set()
    eff_job_id = job_id
    job_title: str | None = None
    company_name: str | None = None

    def _add(url: str | None, source: str, provider: str | None = None) -> None:
        cleaned = clean_optional_str(url)
        if not cleaned or cleaned in seen_urls:
            return
        seen_urls.add(cleaned)
        _, redacted = redact_url_tokens(cleaned)
        candidate_urls.append(
            {
                "url": cleaned,
                "url_redacted": redacted,
                "source": source,
                "provider_hint": provider or _hint_platform_from_url(cleaned),
            }
        )

    with db.connection() as conn:
        if application_id is not None:
            arow = conn.execute("SELECT * FROM applications WHERE id = ?;", (application_id,)).fetchone()
            if arow is None:
                raise NotFoundError(f"Application {application_id} was not found.")
            eff_job_id = eff_job_id or int(arow["job_id"])
            job_title = str(arow["job_title_snapshot"])
            company_name = str(arow["company_name_snapshot"])
            _add(arow["application_url"], "application.application_url")

        if eff_job_id is not None:
            jrow = conn.execute("SELECT * FROM jobs WHERE id = ?;", (eff_job_id,)).fetchone()
            if jrow is None:
                raise NotFoundError(f"Job {eff_job_id} was not found.")
            job_title = job_title or str(jrow["title"])
            company_name = company_name or str(jrow["company_name"])

            ats_links = conn.execute(
                "SELECT apply_url, provider FROM ats_posting_links WHERE job_id = ? AND apply_url IS NOT NULL ORDER BY last_seen_at DESC;",
                (eff_job_id,),
            ).fetchall()
            for al in ats_links:
                _add(al["apply_url"], f"ats_posting_links ({al['provider']})", str(al["provider"]))

            src_links = conn.execute(
                "SELECT apply_url, source_job_url, source_provider FROM job_source_links WHERE job_id = ? ORDER BY last_seen_at DESC;",
                (eff_job_id,),
            ).fetchall()
            for sl in src_links:
                _add(sl["apply_url"], f"job_source_links ({sl['source_provider']})", str(sl["source_provider"]))
                _add(sl["source_job_url"], f"job_source_links ({sl['source_provider']})", str(sl["source_provider"]))

            _add(jrow["canonical_url"], "jobs.canonical_url")

    rec_url = candidate_urls[0]["url"] if candidate_urls else None
    rec_redacted = candidate_urls[0]["url_redacted"] if candidate_urls else None
    hinted: ATSPlatformChoice = (
        candidate_urls[0]["provider_hint"]  # type: ignore[assignment]
        if candidate_urls and candidate_urls[0]["provider_hint"] in ("greenhouse", "lever", "ashby")
        else "unknown"
    )

    return FormAnalyzeTargetPreviewResponse(
        job_id=eff_job_id,
        application_id=application_id,
        job_title=job_title,
        company_name=company_name,
        candidate_urls=candidate_urls,
        recommended_url=rec_url,
        recommended_url_redacted=rec_redacted,
        hinted_platform=hinted,
        browser_availability=avail,
    )


# --- 2. Verified Career Vault Loader & Read-Only Field Mapper ---


def _load_candidate_vault_context(
    conn: sqlite3.Connection,
    *,
    job_id: int | None,
    application_id: int | None,
) -> dict[str, Any]:
    prof = conn.execute("SELECT * FROM candidate_profile WHERE id = 1;").fetchone()
    educations = conn.execute(
        "SELECT * FROM education_records ORDER BY COALESCE(end_year, 9999) DESC, id DESC;"
    ).fetchall()
    # Strictly exclude L0 skills from evidenced skill suggestions!
    skills = conn.execute(
        """
        SELECT s.*, COUNT(se.id) AS ev_count
        FROM skills s
        LEFT JOIN skill_evidence se ON se.skill_id = s.id AND se.verification_status IN ('verified', 'user_declared')
        WHERE s.proficiency_level != 'L0'
        GROUP BY s.id
        ORDER BY ev_count DESC, s.proficiency_level DESC, s.id ASC;
        """
    ).fetchall()
    certs = conn.execute(
        """
        SELECT * FROM certifications
        WHERE verification_status IN ('verified', 'user_declared')
        ORDER BY id DESC;
        """
    ).fetchall()

    # Approved/released tailored resume for this job first, then active baseline resume pair PDF
    tailored_resume = None
    if job_id is not None:
        tailored_resume = conn.execute(
            """
            SELECT * FROM resume_tailored_versions
            WHERE job_id = ? AND (approved_by_user = 1 OR version_status IN ('approved', 'released'))
            ORDER BY version_number DESC, id DESC LIMIT 1;
            """,
            (job_id,),
        ).fetchone()
    baseline_pdf = conn.execute(
        """
        SELECT rd.*, rdp.title AS pair_title
        FROM resume_document_pairs rdp
        JOIN resume_documents rd ON rd.id = rdp.pdf_doc_id
        WHERE rdp.is_active = 1 AND rd.file_kind = 'pdf'
        ORDER BY rdp.version_number DESC, rdp.id DESC LIMIT 1;
        """
    ).fetchone()
    if baseline_pdf is None:
        baseline_pdf = conn.execute(
            "SELECT *, original_filename AS pair_title FROM resume_documents WHERE file_kind = 'pdf' ORDER BY id DESC LIMIT 1;"
        ).fetchone()

    cover_letter = None
    if job_id is not None:
        cover_letter = conn.execute(
            """
            SELECT * FROM cover_letters
            WHERE job_id = ? AND (review_status = 'approved' OR approved_by_user = 1)
            ORDER BY version_number DESC, id DESC LIMIT 1;
            """,
            (job_id,),
        ).fetchone()

    approved_deep_dives = conn.execute(
        """
        SELECT dd.id, gr.name, gr.html_url
        FROM project_deep_dives dd
        JOIN github_repositories gr ON gr.id = dd.repository_id
        WHERE dd.status = 'approved'
        ORDER BY dd.id DESC LIMIT 5;
        """
    ).fetchall()
    github_repos = conn.execute(
        "SELECT id, name, html_url FROM github_repositories WHERE excluded = 0 ORDER BY important DESC, id DESC LIMIT 5;"
    ).fetchall()
    approved_facts = conn.execute(
        "SELECT id, fact_type, label, source_excerpt FROM resume_extracted_facts WHERE review_status = 'approved' ORDER BY id DESC LIMIT 20;"
    ).fetchall()

    return {
        "profile": prof,
        "educations": educations,
        "skills": skills,
        "certifications": certs,
        "tailored_resume": tailored_resume,
        "baseline_pdf": baseline_pdf,
        "cover_letter": cover_letter,
        "approved_deep_dives": approved_deep_dives,
        "github_repos": github_repos,
        "approved_facts": approved_facts,
        "available_sources": [
            {"entity": "candidate_profile", "label": "Candidate Profile (Personal/Career/Eligibility)"},
            {"entity": "education_records", "label": "Education Records"},
            {"entity": "skills", "label": "Verified Skills Matrix (L1–L5)"},
            {"entity": "certifications", "label": "Verified Certifications"},
            {"entity": "resume_tailored_versions", "label": "Approved Tailored Resume PDF"},
            {"entity": "resume_documents", "label": "Original Resume Vault PDF"},
            {"entity": "cover_letters", "label": "Approved Cover Letter"},
            {"entity": "project_deep_dives", "label": "Approved Project Deep-Dives / GitHub"},
            {"entity": "resume_extracted_facts", "label": "Approved Extracted Facts"},
            {"entity": "sensitive_manual_only", "label": "Sensitive / Employer-Specific (Manual Entry Only)"},
            {"entity": "none", "label": "Unmapped / Custom Employer Answer"},
        ],
    }


def _suggest_mapping_for_field(
    field: dict[str, Any], vault_ctx: dict[str, Any]
) -> dict[str, Any]:
    """Generate a non-authoritative read-only suggestion mapping a form field to Career Vault data."""
    canon = str(field["canonical_field_type"])
    ctrl_type = str(field["control_type"])
    prof = vault_ctx["profile"]
    ed = vault_ctx["educations"][0] if vault_ctx["educations"] else None

    def _result(
        *,
        entity: str | None,
        src_field: str | None,
        rec_id: int | None,
        label: str | None,
        hint: str | None,
        status: MappingStatusChoice,
        reason: str,
        req_confirm: bool,
        sensitive: bool = False,
    ) -> dict[str, Any]:
        return {
            "suggested_source_entity": entity,
            "suggested_source_field": src_field,
            "suggested_source_record_id": rec_id,
            "suggested_source_label": label,
            "preview_value_hint": hint,
            "mapping_status": status,
            "mapping_reason": reason,
            "requires_manual_confirmation": req_confirm or bool(field.get("requires_manual_review")),
            "is_sensitive_field": sensitive,
        }

    # 1. Strict guard on sensitive / demographic / sponsorship / compensation fields!
    if canon in _SENSITIVE_CANONICAL_TYPES or field["field_group"] == "voluntary_demographic":
        if canon == "work_authorization" and prof is not None and clean_optional_str(prof["work_authorization"]):
            return _result(
                entity="candidate_profile",
                src_field="work_authorization",
                rec_id=1,
                label="Candidate Profile -> work_authorization",
                hint=str(prof["work_authorization"]),
                status="requires_user_confirmation",
                reason="Work authorization answers depend on exact country/visa wording; never auto-selected without explicit confirmation.",
                req_confirm=True,
                sensitive=True,
            )
        if canon == "relocation" and prof is not None and clean_optional_str(prof["relocation_preference"]):
            return _result(
                entity="candidate_profile",
                src_field="relocation_preference",
                rec_id=1,
                label="Candidate Profile -> relocation_preference",
                hint=str(prof["relocation_preference"]),
                status="requires_user_confirmation",
                reason="Relocation preference matches profile record, requiring confirmation against job location/options.",
                req_confirm=True,
                sensitive=True,
            )
        return _result(
            entity="sensitive_manual_only",
            src_field=None,
            rec_id=None,
            label="Sensitive / Employer-Specific Manual Answer Required",
            hint=None,
            status="requires_user_confirmation",
            reason=(
                "Sponsorship, demographic/EEOC, salary, or availability answers are legally/contextually sensitive "
                "and are never inferred from unrelated records."
            ),
            req_confirm=True,
            sensitive=True,
        )

    # 2. Unsupported or unrecognized controls
    if ctrl_type == "unsupported" or canon == "unknown":
        return _result(
            entity="none",
            src_field=None,
            rec_id=None,
            label="Unmapped / Requires Manual Inspection",
            hint=None,
            status="unmapped" if canon == "unknown" else "requires_user_confirmation",
            reason="Field is an unknown or custom control without a verified direct match in Career Vault.",
            req_confirm=True,
        )

    # 3. Document uploads (never uploaded in P11.01!)
    if canon == "resume_upload":
        tr = vault_ctx["tailored_resume"]
        if tr is not None:
            return _result(
                entity="resume_tailored_versions",
                src_field="compiled_pdf_rel_path",
                rec_id=int(tr["id"]),
                label=f"Approved Tailored Resume v{tr['version_number']}",
                hint=str(tr["compiled_pdf_rel_path"] or tr["tailored_tex_rel_path"]),
                status="requires_user_confirmation",
                reason="Approved tailored resume found for this job; confirm exact file & accepted extensions before any future upload.",
                req_confirm=True,
            )
        bp = vault_ctx["baseline_pdf"]
        if bp is not None:
            return _result(
                entity="resume_documents",
                src_field="stored_rel_path",
                rec_id=int(bp["id"]),
                label=f"Original Resume Vault PDF ({bp['original_filename']})",
                hint=str(bp["original_filename"]),
                status="requires_user_confirmation",
                reason="Baseline uploaded PDF exists in Resume Vault; no tailored version approved yet for this role.",
                req_confirm=True,
            )
        return _result(
            entity="none",
            src_field=None,
            rec_id=None,
            label="No uploaded Resume PDF found in Career Vault",
            hint=None,
            status="unmapped",
            reason="Upload an original resume PDF in Career Vault before attempting submission.",
            req_confirm=True,
        )

    if canon == "cover_letter":
        cl = vault_ctx["cover_letter"]
        if cl is not None:
            return _result(
                entity="cover_letters",
                src_field="markdown_rel_path",
                rec_id=int(cl["id"]),
                label=f"Approved Cover Letter v{cl['version_number']}",
                hint=f"Cover letter v{cl['version_number']} (approved)",
                status="requires_user_confirmation",
                reason="Approved cover letter exists for this job; confirm format (text vs upload) manually.",
                req_confirm=True,
            )
        return _result(
            entity="none",
            src_field=None,
            rec_id=None,
            label="No approved Cover Letter for this job",
            hint=None,
            status="unmapped",
            reason="Generate and approve a job cover letter if needed.",
            req_confirm=True,
        )

    if canon == "additional_documents":
        return _result(
            entity="none",
            src_field=None,
            rec_id=None,
            label="Supporting Document (Manual Selection Required)",
            hint=None,
            status="requires_user_confirmation",
            reason="Confirm which transcript or portfolio file is requested.",
            req_confirm=True,
        )

    # 4. Direct Profile identity & contact fields
    profile_direct_map: dict[str, tuple[str, str]] = {
        "full_name": ("full_name", "Candidate Profile -> full_name"),
        "email": ("email", "Candidate Profile -> email"),
        "phone": ("phone", "Candidate Profile -> phone"),
        "location": ("current_city", "Candidate Profile -> current_city"),
        "linkedin_url": ("linkedin_url", "Candidate Profile -> linkedin_url"),
        "github_url": ("github_url", "Candidate Profile -> github_url"),
        "portfolio_url": ("portfolio_url", "Candidate Profile -> portfolio_url"),
    }
    if canon in profile_direct_map:
        col, lbl = profile_direct_map[canon]
        val = clean_optional_str(prof[col]) if prof is not None else None
        if val:
            return _result(
                entity="candidate_profile",
                src_field=col,
                rec_id=1,
                label=lbl,
                hint=val,
                status="high_confidence",
                reason=f"Direct match to populated '{col}' in Candidate Profile.",
                req_confirm=False,
            )
        return _result(
            entity="candidate_profile",
            src_field=col,
            rec_id=1,
            label=f"{lbl} (Empty in Profile)",
            hint=None,
            status="unmapped",
            reason=f"Candidate Profile field '{col}' is empty; will not fabricate a value.",
            req_confirm=True,
        )

    # Split full_name cleanly into first / last ONLY if >= 2 whitespace tokens exist!
    if canon in ("first_name", "last_name"):
        full = clean_optional_str(prof["full_name"]) if prof is not None else None
        tokens = full.split() if full else []
        if len(tokens) >= 2:
            part_hint = tokens[0] if canon == "first_name" else " ".join(tokens[1:])
            return _result(
                entity="candidate_profile",
                src_field="full_name",
                rec_id=1,
                label=f"Candidate Profile -> full_name ({canon})",
                hint=part_hint,
                status="medium_confidence",
                reason="Split from verified single full_name field; confirm multi-word name boundary.",
                req_confirm=True,
            )
        return _result(
            entity="candidate_profile",
            src_field="full_name",
            rec_id=1,
            label="Candidate Profile -> full_name (Incomplete split)",
            hint=full,
            status="low_confidence" if full else "unmapped",
            reason="Full name missing or single-token; cannot split reliably without user confirmation.",
            req_confirm=True,
        )

    # 5. Education fields
    if canon == "university":
        uni = clean_optional_str(prof["university"]) if prof is not None else None
        if not uni and ed is not None:
            uni = clean_optional_str(ed["institution"])
        if uni:
            return _result(
                entity="education_records" if ed is not None else "candidate_profile",
                src_field="institution" if ed is not None else "university",
                rec_id=int(ed["id"]) if ed is not None else 1,
                label="Verified Institution / University",
                hint=uni,
                status="high_confidence",
                reason="Matched verified institution in Candidate Education records.",
                req_confirm=False,
            )
        return _result(
            entity="none", src_field=None, rec_id=None, label="University missing", hint=None,
            status="unmapped", reason="No university recorded in Profile or Education.", req_confirm=True,
        )

    if canon == "graduation_year":
        gy = prof["graduation_year"] if prof is not None and prof["graduation_year"] is not None else (ed["end_year"] if ed is not None else None)
        if gy is not None:
            return _result(
                entity="candidate_profile",
                src_field="graduation_year",
                rec_id=1,
                label="Candidate Profile -> graduation_year",
                hint=str(gy),
                status="high_confidence",
                reason="Matched verified graduation year without fabricating dates.",
                req_confirm=False,
            )
        return _result(
            entity="none", src_field=None, rec_id=None, label="Graduation year missing", hint=None,
            status="unmapped", reason="Graduation year is not stored in Profile or Education.", req_confirm=True,
        )

    if canon == "education":
        if ed is not None or (prof is not None and (prof["degree"] or prof["branch"])):
            summary = f"{(ed['degree'] if ed else prof['degree']) or ''} {(ed['branch'] if ed else prof['branch']) or ''}".strip()
            return _result(
                entity="education_records" if ed is not None else "candidate_profile",
                src_field="degree",
                rec_id=int(ed["id"]) if ed is not None else 1,
                label="Education Record (Degree / Branch)",
                hint=summary or None,
                status="medium_confidence",
                reason="Education field label may ask for degree, branch, or CGPA specifically; verify option match.",
                req_confirm=True,
            )
        return _result(
            entity="none", src_field=None, rec_id=None, label="No education records", hint=None,
            status="unmapped", reason="Add education details in Career Profile first.", req_confirm=True,
        )

    # 6. Skills / Experience / Custom
    if canon == "skills":
        sk_list = [str(s["display_name"]) for s in vault_ctx["skills"][:8]]
        if sk_list:
            return _result(
                entity="skills",
                src_field="display_name",
                rec_id=int(vault_ctx["skills"][0]["id"]),
                label="Verified Skills Matrix (L1+ only)",
                hint=", ".join(sk_list),
                status="medium_confidence",
                reason="Includes only L1+ skills (L0 unstarted skills are strictly excluded).",
                req_confirm=True,
            )
        return _result(
            entity="none", src_field=None, rec_id=None, label="No evidenced L1+ skills", hint=None,
            status="unmapped", reason="Zero verified/L1+ skills present.", req_confirm=True,
        )

    if canon in ("current_company", "current_title", "work_experience"):
        exp_facts = [f for f in vault_ctx["approved_facts"] if f["fact_type"] in ("experience", "internship")]
        if exp_facts:
            return _result(
                entity="resume_extracted_facts",
                src_field="source_excerpt",
                rec_id=int(exp_facts[0]["id"]),
                label=f"Approved Resume Experience Fact ({exp_facts[0]['label']})",
                hint=str(exp_facts[0]["label"]),
                status="medium_confidence",
                reason="Matched an explicitly user-approved experience fact; confirm phrasing.",
                req_confirm=True,
            )
        return _result(
            entity="none", src_field=None, rec_id=None, label="No approved employment/internship record", hint=None,
            status="unmapped", reason="Never fabricate prior employment or titles.", req_confirm=True,
        )

    # Custom employer open-ended question
    dd_list = vault_ctx["approved_deep_dives"]
    if dd_list:
        return _result(
            entity="project_deep_dives",
            src_field="edited_pitch_30s",
            rec_id=int(dd_list[0]["id"]),
            label=f"Candidate Custom Answer (Optional Ref: {dd_list[0]['name']})",
            hint=None,
            status="requires_user_confirmation",
            reason="Open-ended employer prompt requires candidate-authored or explicitly approved text.",
            req_confirm=True,
        )
    return _result(
        entity="none",
        src_field=None,
        rec_id=None,
        label="Custom Employer Question (Manual Entry)",
        hint=None,
        status="requires_user_confirmation",
        reason="Employer-specific question cannot be inferred automatically.",
        req_confirm=True,
    )


# --- 3. Snapshot Change Detection / Diff Engine ---


def _compute_snapshot_diff(
    parent_row: sqlite3.Row,
    parent_fields: list[sqlite3.Row],
    new_fields: list[dict[str, Any]],
) -> FormSnapshotDiffResponse:
    prev_map = {str(r["stable_field_key"]): r for r in parent_fields}
    curr_map = {str(f["stable_field_key"]): f for f in new_fields}

    added = [
        {"stable_field_key": k, "label": str(curr_map[k]["label"])}
        for k in curr_map
        if k not in prev_map
    ]
    removed = [
        {"stable_field_key": k, "label": str(prev_map[k]["label"])}
        for k in prev_map
        if k not in curr_map
    ]

    label_changes: list[dict[str, Any]] = []
    required_changes: list[dict[str, Any]] = []
    option_changes: list[dict[str, Any]] = []
    validation_changes: list[dict[str, Any]] = []

    for k, curr in curr_map.items():
        prev = prev_map.get(k)
        if prev is None:
            continue
        if str(prev["label"]) != str(curr["label"]):
            label_changes.append(
                {"stable_field_key": k, "old_label": str(prev["label"]), "new_label": str(curr["label"])}
            )
        if str(prev["required_status"]) != str(curr["required_status"]):
            required_changes.append(
                {
                    "stable_field_key": k,
                    "label": str(curr["label"]),
                    "old_required": str(prev["required_status"]),
                    "new_required": str(curr["required_status"]),
                }
            )
        old_opts = decode_json_list(prev["option_labels_json"])
        new_opts = [str(o) for o in (curr.get("option_labels") or [])]
        if old_opts != new_opts:
            option_changes.append(
                {
                    "stable_field_key": k,
                    "label": str(curr["label"]),
                    "added_options": [o for o in new_opts if o not in old_opts],
                    "removed_options": [o for o in old_opts if o not in new_opts],
                }
            )
        old_val = {
            "min_length": prev["min_length"],
            "max_length": prev["max_length"],
            "validation_pattern": prev["validation_pattern"],
            "accepted_file_types": decode_json_list(prev["accepted_file_types_json"]),
        }
        new_val = {
            "min_length": curr.get("min_length"),
            "max_length": curr.get("max_length"),
            "validation_pattern": curr.get("validation_pattern"),
            "accepted_file_types": curr.get("accepted_file_types") or [],
        }
        if old_val != new_val:
            validation_changes.append(
                {"stable_field_key": k, "label": str(curr["label"]), "old": old_val, "new": new_val}
            )

    changed = bool(added or removed or label_changes or required_changes or option_changes or validation_changes)
    return FormSnapshotDiffResponse(
        parent_snapshot_id=int(parent_row["id"]),
        parent_version=int(parent_row["snapshot_version"]),
        schema_changed=changed,
        added_fields=added,
        removed_fields=removed,
        label_changes=label_changes,
        required_changes=required_changes,
        option_changes=option_changes,
        validation_changes=validation_changes,
    )


# --- 4. Hydration Helpers ---


def _row_to_run(row: sqlite3.Row) -> FormAnalysisRunResponse:
    return FormAnalysisRunResponse(
        id=int(row["id"]),
        job_id=int(row["job_id"]) if row["job_id"] is not None else None,
        application_id=int(row["application_id"]) if row["application_id"] is not None else None,
        requested_url_redacted=str(row["requested_url_redacted"]),
        requested_origin=row["requested_origin"],
        resolved_url_redacted=row["resolved_url_redacted"],
        resolved_origin=row["resolved_origin"],
        status=row["status"],  # type: ignore[arg-type]
        detected_platform=row["detected_platform"],  # type: ignore[arg-type]
        platform_confidence=row["platform_confidence"],  # type: ignore[arg-type]
        is_supported=bool(row["is_supported"]),
        requires_manual_inspection=bool(row["requires_manual_inspection"]),
        detection_evidence=decode_json_list(row["detection_evidence_json"]),
        browser_engine=row["browser_engine"],
        playwright_version=row["playwright_version"],
        blocked_reason=row["blocked_reason"],
        warnings=decode_json_list(row["warnings_json"]),
        started_at=str(row["started_at"]),
        completed_at=row["completed_at"],
        duration_ms=int(row["duration_ms"]) if row["duration_ms"] is not None else None,
    )


def _row_to_snapshot_summary(row: sqlite3.Row) -> FormAnalysisSnapshotSummaryResponse:
    return FormAnalysisSnapshotSummaryResponse(
        id=int(row["id"]),
        run_id=int(row["run_id"]),
        job_id=int(row["job_id"]) if row["job_id"] is not None else None,
        application_id=int(row["application_id"]) if row["application_id"] is not None else None,
        parent_snapshot_id=int(row["parent_snapshot_id"]) if row["parent_snapshot_id"] is not None else None,
        snapshot_version=int(row["snapshot_version"]),
        platform=row["platform"],  # type: ignore[arg-type]
        platform_confidence=row["platform_confidence"],  # type: ignore[arg-type]
        is_supported=bool(row["is_supported"]),
        requires_manual_inspection=bool(row["requires_manual_inspection"]),
        target_origin=str(row["target_origin"]),
        target_url_redacted=str(row["target_url_redacted"]),
        detected_step_label=row["detected_step_label"],
        has_uninspected_steps=bool(row["has_uninspected_steps"]),
        schema_sha256=str(row["schema_sha256"]),
        analyzer_version=str(row["analyzer_version"]),
        review_status=row["review_status"],  # type: ignore[arg-type]
        is_stale=bool(row["is_stale"]),
        stale_reason=row["stale_reason"],
        total_fields=int(row["total_fields"]),
        required_fields_count=int(row["required_fields_count"]),
        optional_fields_count=int(row["optional_fields_count"]),
        uncertain_required_count=int(row["uncertain_required_count"]),
        unmapped_fields_count=int(row["unmapped_fields_count"]),
        requires_confirmation_count=int(row["requires_confirmation_count"]),
        required_file_uploads_count=int(row["required_file_uploads_count"]),
        unsupported_controls_count=int(row["unsupported_controls_count"]),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def _hydrate_snapshot_detail(
    conn: sqlite3.Connection, snapshot_id: int
) -> FormAnalysisSnapshotDetailResponse:
    srow = conn.execute(
        "SELECT * FROM form_analysis_snapshots WHERE id = ?;", (snapshot_id,)
    ).fetchone()
    if srow is None:
        raise NotFoundError(f"Form analysis snapshot {snapshot_id} was not found.")

    frows = conn.execute(
        "SELECT * FROM form_detected_fields WHERE snapshot_id = ? ORDER BY field_order ASC;",
        (snapshot_id,),
    ).fetchall()
    mrows = conn.execute(
        "SELECT * FROM form_field_mappings WHERE snapshot_id = ?;", (snapshot_id,)
    ).fetchall()
    map_by_fid = {int(m["field_id"]): m for m in mrows}

    audits = conn.execute(
        "SELECT * FROM form_analysis_audit_logs WHERE snapshot_id = ? ORDER BY id DESC LIMIT 40;",
        (snapshot_id,),
    ).fetchall()

    fields_resp: list[FormFieldResponse] = []
    for fr in frows:
        fid = int(fr["id"])
        m = map_by_fid.get(fid)
        m_resp = (
            FormFieldMappingResponse(
                id=int(m["id"]),
                snapshot_id=int(m["snapshot_id"]),
                field_id=fid,
                suggested_source_entity=m["suggested_source_entity"],
                suggested_source_field=m["suggested_source_field"],
                suggested_source_record_id=(
                    int(m["suggested_source_record_id"]) if m["suggested_source_record_id"] is not None else None
                ),
                suggested_source_label=m["suggested_source_label"],
                preview_value_hint=m["preview_value_hint"],
                mapping_status=m["mapping_status"],  # type: ignore[arg-type]
                mapping_reason=str(m["mapping_reason"]),
                requires_manual_confirmation=bool(m["requires_manual_confirmation"]),
                is_sensitive_field=bool(m["is_sensitive_field"]),
                user_decision=m["user_decision"],  # type: ignore[arg-type]
                user_source_entity=m["user_source_entity"],
                user_source_field=m["user_source_field"],
                user_source_record_id=(
                    int(m["user_source_record_id"]) if m["user_source_record_id"] is not None else None
                ),
                user_override_note=m["user_override_note"],
                reviewed_at=m["reviewed_at"],
                created_at=str(m["created_at"]),
                updated_at=str(m["updated_at"]),
            )
            if m is not None
            else None
        )
        fields_resp.append(
            FormFieldResponse(
                id=fid,
                snapshot_id=snapshot_id,
                field_order=int(fr["field_order"]),
                stable_field_key=str(fr["stable_field_key"]),
                canonical_field_type=str(fr["canonical_field_type"]),
                field_group=str(fr["field_group"]),
                label=str(fr["label"]),
                section_heading=fr["section_heading"],
                control_type=str(fr["control_type"]),
                required_status=fr["required_status"],  # type: ignore[arg-type]
                is_visible=bool(fr["is_visible"]),
                is_multi_select=bool(fr["is_multi_select"]),
                is_embedded_frame=bool(fr["is_embedded_frame"]),
                conditional_visibility_hint=fr["conditional_visibility_hint"],
                placeholder=fr["placeholder"],
                aria_label=fr["aria_label"],
                aria_description=fr["aria_description"],
                min_length=int(fr["min_length"]) if fr["min_length"] is not None else None,
                max_length=int(fr["max_length"]) if fr["max_length"] is not None else None,
                numeric_min=float(fr["numeric_min"]) if fr["numeric_min"] is not None else None,
                numeric_max=float(fr["numeric_max"]) if fr["numeric_max"] is not None else None,
                validation_pattern=fr["validation_pattern"],
                accepted_file_types=decode_json_list(fr["accepted_file_types_json"]),
                file_max_size_hint=fr["file_max_size_hint"],
                option_labels=decode_json_list(fr["option_labels_json"]),
                platform_metadata=json.loads(fr["platform_metadata_json"] or "{}"),
                extraction_confidence=fr["extraction_confidence"],  # type: ignore[arg-type]
                warnings=decode_json_list(fr["warnings_json"]),
                requires_manual_review=bool(fr["requires_manual_review"]),
                mapping=m_resp,
            )
        )

    diff_raw = srow["diff_from_parent_json"]
    diff_obj = (
        FormSnapshotDiffResponse(**json.loads(diff_raw))
        if diff_raw
        else None
    )

    summary = _row_to_snapshot_summary(srow)
    return FormAnalysisSnapshotDetailResponse(
        **summary.model_dump(),
        detected_step_index=int(srow["detected_step_index"]) if srow["detected_step_index"] is not None else None,
        estimated_total_steps=(
            int(srow["estimated_total_steps"]) if srow["estimated_total_steps"] is not None else None
        ),
        uninspected_step_notes=decode_json_list(srow["uninspected_step_notes_json"]),
        warnings=decode_json_list(srow["warnings_json"]),
        detection_evidence=decode_json_list(srow["detection_evidence_json"]),
        summary_groups=json.loads(srow["summary_groups_json"] or "{}"),
        diff_from_parent=diff_obj,
        fields=fields_resp,
        audit_logs=[
            {
                "id": int(a["id"]),
                "action": str(a["action"]),
                "details": json.loads(a["details_json"] or "{}"),
                "created_at": str(a["created_at"]),
            }
            for a in audits
        ],
    )


# --- 5. Public Service Operations ---


def analyze_application_form(
    db: DatabaseManager,
    settings: Settings,
    payload: FormAnalyzeRequest,
    *,
    dns_resolver: DnsResolver | None = None,
    allowed_loopback_origin: str | None = None,
    browser_driver: BrowserDriverFn | None = None,
) -> FormAnalyzeActionResponse:
    """Inspect user-confirmed ATS application URL cleanly in read-only browser context."""
    if not payload.confirm_target_navigation:
        raise BadRequestError(
            "Explicit user confirmation (`confirm_target_navigation: true`) is required before navigating to an external application URL."
        )

    preview = preview_target_urls(
        db, settings, job_id=payload.job_id, application_id=payload.application_id
    )
    resolved_target = payload.target_url or preview.recommended_url
    if not resolved_target:
        raise BadRequestError(
            "No target application URL provided or found on the selected job/application."
        )

    eff_job_id = preview.job_id
    eff_app_id = payload.application_id
    now_start = utc_now_iso()
    req_origin, req_redacted = redact_url_tokens(resolved_target)

    # Create initial run ledger row BEFORE browser execution
    with db.transaction() as conn:
        cur = conn.execute(
            """
            INSERT INTO form_analysis_runs (
                job_id, application_id, requested_url_redacted, requested_origin,
                status, detected_platform, platform_confidence, is_supported, requires_manual_inspection,
                started_at
            ) VALUES (?, ?, ?, ?, 'running', 'unknown', 'none', 0, 1, ?);
            """,
            (eff_job_id, eff_app_id, req_redacted, req_origin, now_start),
        )
        run_id = int(cur.lastrowid)

    driver = browser_driver or run_readonly_playwright_inspection
    insp: BrowserInspectionResult = driver(
        resolved_target,
        settings=settings,
        dns_resolver=dns_resolver,
        allowed_loopback_origin=allowed_loopback_origin,
    )
    now_end = utc_now_iso()

    with db.transaction() as conn:
        conn.execute(
            """
            UPDATE form_analysis_runs
            SET resolved_url_redacted = ?,
                resolved_origin = ?,
                status = ?,
                detected_platform = ?,
                platform_confidence = ?,
                is_supported = ?,
                requires_manual_inspection = ?,
                detection_evidence_json = ?,
                browser_engine = ?,
                playwright_version = ?,
                blocked_reason = ?,
                warnings_json = ?,
                completed_at = ?,
                duration_ms = ?
            WHERE id = ?;
            """,
            (
                insp.resolved_url_redacted,
                insp.resolved_origin,
                insp.status,
                insp.detected_platform,
                insp.platform_confidence,
                1 if insp.is_supported else 0,
                1 if insp.requires_manual_inspection else 0,
                json.dumps(insp.detection_evidence, ensure_ascii=False),
                insp.browser_engine,
                insp.playwright_version,
                insp.blocked_reason,
                json.dumps(insp.warnings, ensure_ascii=False),
                now_end,
                insp.duration_ms,
                run_id,
            ),
        )
        run_row = conn.execute("SELECT * FROM form_analysis_runs WHERE id = ?;", (run_id,)).fetchone()
        assert run_row is not None
        run_resp = _row_to_run(run_row)

        if insp.status in ("blocked_ssrf", "blocked_captcha", "login_required", "browser_unavailable", "failed") or (
            len(insp.fields) == 0 and not insp.is_supported
        ):
            conn.execute(
                """
                INSERT INTO form_analysis_audit_logs (run_id, snapshot_id, action, details_json, created_at)
                VALUES (?, NULL, ?, ?, ?);
                """,
                (
                    run_id,
                    f"analysis_{insp.status}",
                    json.dumps(
                        {"target_url_redacted": req_redacted, "reason": insp.blocked_reason},
                        ensure_ascii=False,
                    ),
                    now_end,
                ),
            )
            return FormAnalyzeActionResponse(
                run=run_resp,
                snapshot=None,
                notice=insp.blocked_reason or f"Form analysis ended with status '{insp.status}'.",
            )

        # Persist versioned snapshot + compute mappings + diff against parent!
        vault_ctx = _load_candidate_vault_context(conn, job_id=eff_job_id, application_id=eff_app_id)
        target_orig = insp.resolved_origin or req_origin
        target_red = insp.resolved_url_redacted or req_redacted

        parent_row = conn.execute(
            """
            SELECT * FROM form_analysis_snapshots
            WHERE (
                (? IS NOT NULL AND job_id = ?)
                OR (? IS NULL AND target_url_redacted = ?)
            )
            ORDER BY snapshot_version DESC, id DESC LIMIT 1;
            """,
            (eff_job_id, eff_job_id, eff_job_id, target_red),
        ).fetchone()

        next_ver = 1
        parent_id: int | None = None
        diff_json: str | None = None
        schema_sha = str(insp.summary_meta.get("schema_sha256") or "")

        if parent_row is not None:
            parent_id = int(parent_row["id"])
            next_ver = int(parent_row["snapshot_version"]) + 1
            p_fields = conn.execute(
                "SELECT * FROM form_detected_fields WHERE snapshot_id = ? ORDER BY field_order ASC;",
                (parent_id,),
            ).fetchall()
            diff_obj = _compute_snapshot_diff(parent_row, p_fields, insp.fields)
            diff_json = json.dumps(diff_obj.model_dump(), ensure_ascii=False)
            # Never overwrite an existing 'reviewed' snapshot; only mark stale if changed cleanly!
            if parent_row["review_status"] == "unreviewed":
                conn.execute(
                    """
                    UPDATE form_analysis_snapshots
                    SET review_status = 'superseded',
                        is_stale = CASE WHEN schema_sha256 != ? THEN 1 ELSE is_stale END,
                        stale_reason = CASE WHEN schema_sha256 != ? THEN ? ELSE stale_reason END,
                        updated_at = ?
                    WHERE id = ?;
                    """,
                    (
                        schema_sha,
                        schema_sha,
                        f"Superseded by schema change in snapshot v{next_ver}.",
                        now_end,
                        parent_id,
                    ),
                )
            elif diff_obj.schema_changed:
                conn.execute(
                    """
                    UPDATE form_analysis_snapshots
                    SET is_stale = 1, stale_reason = ?, updated_at = ?
                    WHERE id = ?;
                    """,
                    (f"Form structure changed in snapshot v{next_ver} (reviewed baseline kept intact).", now_end, parent_id),
                )

        # Compute summary counts & groupings cleanly
        group_counts: dict[str, int] = {}
        req_cnt = opt_cnt = unc_cnt = req_files = unsup_cnt = 0
        mapped_rows: list[tuple[dict[str, Any], dict[str, Any]]] = []
        unmapped_cnt = req_conf_cnt = 0

        for f in insp.fields:
            grp = str(f["field_group"])
            group_counts[grp] = group_counts.get(grp, 0) + 1
            if f["required_status"] == "required":
                req_cnt += 1
                if f["control_type"] == "file":
                    req_files += 1
            elif f["required_status"] == "optional":
                opt_cnt += 1
            else:
                unc_cnt += 1
            if f["control_type"] == "unsupported":
                unsup_cnt += 1

            mapping = _suggest_mapping_for_field(f, vault_ctx)
            if mapping["mapping_status"] == "unmapped":
                unmapped_cnt += 1
            if mapping["requires_manual_confirmation"]:
                req_conf_cnt += 1
            mapped_rows.append((f, mapping))

        s_cur = conn.execute(
            """
            INSERT INTO form_analysis_snapshots (
                run_id, job_id, application_id, parent_snapshot_id, snapshot_version,
                platform, platform_confidence, is_supported, requires_manual_inspection,
                target_origin, target_url_redacted,
                detected_step_label, detected_step_index, estimated_total_steps,
                has_uninspected_steps, uninspected_step_notes_json,
                schema_sha256, analyzer_version, review_status, is_stale,
                total_fields, required_fields_count, optional_fields_count,
                uncertain_required_count, unmapped_fields_count, requires_confirmation_count,
                required_file_uploads_count, unsupported_controls_count,
                warnings_json, detection_evidence_json, summary_groups_json,
                diff_from_parent_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'p11_01_v1.0', 'unreviewed', 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                run_id,
                eff_job_id,
                eff_app_id,
                parent_id,
                next_ver,
                insp.detected_platform,
                insp.platform_confidence,
                1 if insp.is_supported else 0,
                1 if insp.requires_manual_inspection else 0,
                target_orig,
                target_red,
                insp.summary_meta.get("detected_step_label"),
                insp.summary_meta.get("detected_step_index"),
                insp.summary_meta.get("estimated_total_steps"),
                1 if insp.summary_meta.get("has_uninspected_steps") else 0,
                json.dumps(insp.summary_meta.get("uninspected_step_notes") or [], ensure_ascii=False),
                schema_sha,
                len(insp.fields),
                req_cnt,
                opt_cnt,
                unc_cnt,
                unmapped_cnt,
                req_conf_cnt,
                req_files,
                unsup_cnt,
                json.dumps(insp.warnings, ensure_ascii=False),
                json.dumps(insp.detection_evidence, ensure_ascii=False),
                json.dumps(group_counts, ensure_ascii=False),
                diff_json,
                now_end,
                now_end,
            ),
        )
        snapshot_id = int(s_cur.lastrowid)

        for f, m in mapped_rows:
            f_cur = conn.execute(
                """
                INSERT INTO form_detected_fields (
                    snapshot_id, field_order, stable_field_key, canonical_field_type,
                    field_group, label, section_heading, control_type, required_status,
                    is_visible, is_multi_select, is_embedded_frame, conditional_visibility_hint,
                    placeholder, aria_label, aria_description,
                    min_length, max_length, numeric_min, numeric_max, validation_pattern,
                    accepted_file_types_json, file_max_size_hint, option_labels_json,
                    platform_metadata_json, extraction_confidence, warnings_json, requires_manual_review
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    snapshot_id,
                    int(f["field_order"]),
                    str(f["stable_field_key"]),
                    str(f["canonical_field_type"]),
                    str(f["field_group"]),
                    str(f["label"]),
                    f.get("section_heading"),
                    str(f["control_type"]),
                    str(f["required_status"]),
                    1 if f.get("is_visible", True) else 0,
                    1 if f.get("is_multi_select", False) else 0,
                    1 if f.get("is_embedded_frame", False) else 0,
                    f.get("conditional_visibility_hint"),
                    f.get("placeholder"),
                    f.get("aria_label"),
                    f.get("aria_description"),
                    f.get("min_length"),
                    f.get("max_length"),
                    f.get("numeric_min"),
                    f.get("numeric_max"),
                    f.get("validation_pattern"),
                    json.dumps(f.get("accepted_file_types") or [], ensure_ascii=False),
                    f.get("file_max_size_hint"),
                    json.dumps(f.get("option_labels") or [], ensure_ascii=False),
                    json.dumps(f.get("platform_metadata") or {}, ensure_ascii=False),
                    str(f.get("extraction_confidence") or "medium"),
                    json.dumps(f.get("warnings") or [], ensure_ascii=False),
                    1 if f.get("requires_manual_review") else 0,
                ),
            )
            field_id = int(f_cur.lastrowid)
            conn.execute(
                """
                INSERT INTO form_field_mappings (
                    snapshot_id, field_id,
                    suggested_source_entity, suggested_source_field, suggested_source_record_id,
                    suggested_source_label, preview_value_hint,
                    mapping_status, mapping_reason,
                    requires_manual_confirmation, is_sensitive_field,
                    user_decision, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?);
                """,
                (
                    snapshot_id,
                    field_id,
                    m["suggested_source_entity"],
                    m["suggested_source_field"],
                    m["suggested_source_record_id"],
                    m["suggested_source_label"],
                    m["preview_value_hint"],
                    m["mapping_status"],
                    m["mapping_reason"],
                    1 if m["requires_manual_confirmation"] else 0,
                    1 if m["is_sensitive_field"] else 0,
                    now_end,
                    now_end,
                ),
            )

        conn.execute(
            """
            INSERT INTO form_analysis_audit_logs (run_id, snapshot_id, action, details_json, created_at)
            VALUES (?, ?, 'snapshot_created', ?, ?);
            """,
            (
                run_id,
                snapshot_id,
                json.dumps(
                    {
                        "platform": insp.detected_platform,
                        "snapshot_version": next_ver,
                        "total_fields": len(insp.fields),
                        "schema_sha256": schema_sha[:16],
                    },
                    ensure_ascii=False,
                ),
                now_end,
            ),
        )
        snap_detail = _hydrate_snapshot_detail(conn, snapshot_id)

    return FormAnalyzeActionResponse(
        run=run_resp,
        snapshot=snap_detail,
        notice=(
            f"Read-only snapshot v{snap_detail.snapshot_version} captured ({snap_detail.total_fields} field(s), "
            f"platform={snap_detail.platform}). Zero values were filled or submitted."
        ),
    )


def get_analyzer_workspace(
    db: DatabaseManager,
    settings: Settings,
    *,
    job_id: int | None = None,
    application_id: int | None = None,
) -> FormAnalyzerWorkspaceResponse:
    """Return browser status, target URL preview, runs, versioned snapshots & candidate mapping options."""
    avail = _browser_availability_resp(settings)
    preview = (
        preview_target_urls(db, settings, job_id=job_id, application_id=application_id)
        if (job_id is not None or application_id is not None)
        else None
    )
    eff_job_id = preview.job_id if preview else job_id

    clauses = ["1=1"]
    params: list[Any] = []
    if eff_job_id is not None:
        clauses.append("job_id = ?")
        params.append(eff_job_id)
    elif application_id is not None:
        clauses.append("application_id = ?")
        params.append(application_id)

    with db.connection() as conn:
        run_rows = conn.execute(
            f"SELECT * FROM form_analysis_runs WHERE {' AND '.join(clauses)} ORDER BY id DESC LIMIT 25;",
            params,
        ).fetchall()
        snap_rows = conn.execute(
            f"SELECT * FROM form_analysis_snapshots WHERE {' AND '.join(clauses)} ORDER BY snapshot_version DESC, id DESC LIMIT 25;",
            params,
        ).fetchall()
        latest_detail = (
            _hydrate_snapshot_detail(conn, int(snap_rows[0]["id"]))
            if snap_rows
            else None
        )
        v_ctx = _load_candidate_vault_context(
            conn, job_id=eff_job_id, application_id=application_id
        )

    return FormAnalyzerWorkspaceResponse(
        browser_availability=avail,
        target_preview=preview,
        runs=[_row_to_run(r) for r in run_rows],
        snapshots=[_row_to_snapshot_summary(s) for s in snap_rows],
        latest_snapshot=latest_detail,
        candidate_mapping_sources=v_ctx["available_sources"],
    )


def get_snapshot_detail(
    db: DatabaseManager, snapshot_id: int
) -> FormAnalysisSnapshotDetailResponse:
    with db.connection() as conn:
        return _hydrate_snapshot_detail(conn, snapshot_id)


def update_field_mapping(
    db: DatabaseManager,
    snapshot_id: int,
    field_id: int,
    payload: FormFieldMappingUpdateRequest,
) -> FormAnalysisSnapshotDetailResponse:
    """Record explicit user confirmation, correction, or rejection for one field mapping (suggestion stays intact)."""
    now = utc_now_iso()
    with db.transaction() as conn:
        mrow = conn.execute(
            "SELECT * FROM form_field_mappings WHERE snapshot_id = ? AND field_id = ?;",
            (snapshot_id, field_id),
        ).fetchone()
        if mrow is None:
            raise NotFoundError(
                f"Mapping for field {field_id} in snapshot {snapshot_id} was not found."
            )
        conn.execute(
            """
            UPDATE form_field_mappings
            SET user_decision = ?,
                user_source_entity = ?,
                user_source_field = ?,
                user_source_record_id = ?,
                user_override_note = ?,
                reviewed_at = ?,
                updated_at = ?
            WHERE id = ?;
            """,
            (
                payload.user_decision,
                clean_optional_str(payload.user_source_entity),
                clean_optional_str(payload.user_source_field),
                payload.user_source_record_id,
                clean_optional_str(payload.user_override_note),
                now,
                now,
                int(mrow["id"]),
            ),
        )
        conn.execute(
            """
            INSERT INTO form_analysis_audit_logs (run_id, snapshot_id, action, details_json, created_at)
            VALUES (
                (SELECT run_id FROM form_analysis_snapshots WHERE id = ?),
                ?, 'mapping_reviewed', ?, ?
            );
            """,
            (
                snapshot_id,
                snapshot_id,
                json.dumps(
                    {
                        "field_id": field_id,
                        "user_decision": payload.user_decision,
                        "user_source_entity": clean_optional_str(payload.user_source_entity),
                        "user_source_field": clean_optional_str(payload.user_source_field),
                    },
                    ensure_ascii=False,
                ),
                now,
            ),
        )
        return _hydrate_snapshot_detail(conn, snapshot_id)


def mark_snapshot_reviewed(
    db: DatabaseManager,
    snapshot_id: int,
    payload: FormSnapshotReviewRequest,
) -> FormAnalysisSnapshotDetailResponse:
    """Mark a form schema + candidate-mapping snapshot cleanly reviewed by the candidate."""
    now = utc_now_iso()
    with db.transaction() as conn:
        srow = conn.execute(
            "SELECT * FROM form_analysis_snapshots WHERE id = ?;", (snapshot_id,)
        ).fetchone()
        if srow is None:
            raise NotFoundError(f"Form analysis snapshot {snapshot_id} was not found.")
        conn.execute(
            "UPDATE form_analysis_snapshots SET review_status = ?, updated_at = ? WHERE id = ?;",
            (payload.review_status, now, snapshot_id),
        )
        conn.execute(
            """
            INSERT INTO form_analysis_audit_logs (run_id, snapshot_id, action, details_json, created_at)
            VALUES (?, ?, 'snapshot_reviewed', ?, ?);
            """,
            (
                int(srow["run_id"]),
                snapshot_id,
                json.dumps({"note": clean_optional_str(payload.note)}, ensure_ascii=False),
                now,
            ),
        )
        return _hydrate_snapshot_detail(conn, snapshot_id)
