"""P11.02 Approval-Gated Playwright Autofill Service.

Core Invariants:
- Built strictly on top of P11.01 schema snapshots & mapping suggestions without skipping human review.
- Confirming a P11.01 mapping does NOT approve autofill population for a specific application.
- Generates short-lived, single-use, payload-bound approval tokens invalidated on schema, candidate data,
  document hash, or field value drift.
- Enforces P7.05 approval/release + P7.04 PDF QA hash verification before any file upload approval.
- Never auto-fills sensitive, legal, consent, signature, OTP, CAPTCHA, or checkbox fields.
- Never clicks Submit, Apply, Continue, or Next.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import secrets
import sqlite3
from typing import Any
from urllib.parse import urlparse

from app.core.config import Settings
from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.core.helpers import clean_optional_str, decode_json_list, utc_now_iso
from app.db import DatabaseManager
from app.schemas.autofill import (
    AutofillDocumentApprovalResponse,
    AutofillPrepareRequest,
    AutofillSessionDetailResponse,
    AutofillSessionEventResponse,
    AutofillSessionFieldResponse,
    AutofillWorkspaceResponse,
    BatchFieldApprovalRequest,
    DocumentApprovalRequest,
    EligibleDocumentCandidate,
    SessionApproveRequest,
    SessionApproveResponse,
    SessionCancelRequest,
    SessionExecuteRequest,
    SessionPauseRequest,
    SessionResumeRequest,
    mask_sensitive_value,
)
from app.services.autofill_browser_manager import (
    AutofillBrowserRegistry,
    AutofillDriverFn,
    AutofillExecutionResult,
    AutofillFieldInstruction,
    GLOBAL_AUTOFILL_REGISTRY,
    _sha256_file,
)
from app.services.form_analyzer_browser import validate_form_target_url
from app.services.form_analyzer_service import _browser_availability_resp
from app.services.form_dom_extractor import redact_url_tokens
from app.services.job_parser import DnsResolver
from app.services.vault import WorkspaceVaultManager

# Strictly NEVER auto-populated under any circumstance
ALWAYS_MANUAL_CANONICAL: frozenset[str] = frozenset(
    {
        "work_authorization",
        "sponsorship",
        "legal_declaration",
        "consent_terms",
        "electronic_signature",
        "otp_verification",
        "demographic_eeoc",
    }
)
ALWAYS_MANUAL_CONTROLS: frozenset[str] = frozenset(
    {"checkbox", "unsupported", "custom_accessible"}
)
# Subjective/employer-specific fields: never inferred, require explicit user-typed value to approve
EXPLICIT_USER_TEXT_ONLY_CANONICAL: frozenset[str] = frozenset(
    {
        "salary_expectation",
        "relocation",
        "availability",
        "custom_question",
        "work_experience",
        "current_company",
        "current_title",
    }
)


def compute_candidate_data_fingerprint(conn: sqlite3.Connection) -> str:
    """Deterministic SHA-256 fingerprint across Career Vault data so any mutation invalidates pending approvals."""
    prof = conn.execute(
        "SELECT full_name, email, phone, linkedin_url, github_url, portfolio_url, current_city, "
        "degree, branch, university, graduation_year, cgpa, active_backlogs, work_authorization, updated_at "
        "FROM candidate_profile WHERE id = 1;"
    ).fetchone()
    eds = conn.execute(
        "SELECT id, institution, degree, branch, start_year, end_year, score_type, score_value, score_scale, updated_at "
        "FROM education_records ORDER BY id ASC;"
    ).fetchall()
    skills = conn.execute(
        "SELECT id, display_name, proficiency_level, updated_at FROM skills WHERE proficiency_level != 'L0' ORDER BY id ASC;"
    ).fetchall()
    tailored = conn.execute(
        "SELECT id, job_id, version_number, version_status, compiled_pdf_sha256, approved_pdf_sha256, latest_qa_status "
        "FROM resume_tailored_versions ORDER BY id ASC;"
    ).fetchall()
    docs = conn.execute(
        "SELECT id, file_kind, original_filename, sha256_checksum FROM resume_documents ORDER BY id ASC;"
    ).fetchall()
    cls = conn.execute(
        "SELECT id, job_id, version_number, review_status, generated_sha256, edited_sha256 FROM cover_letters ORDER BY id ASC;"
    ).fetchall()
    payload = {
        "profile": dict(prof) if prof is not None else None,
        "educations": [dict(r) for r in eds],
        "skills": [dict(r) for r in skills],
        "tailored": [dict(r) for r in tailored],
        "docs": [dict(r) for r in docs],
        "cover_letters": [dict(r) for r in cls],
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    ).hexdigest()


def _append_session_event(
    conn: sqlite3.Connection,
    *,
    session_id: int,
    event_type: str,
    from_status: str | None,
    to_status: str | None,
    actor: str = "user",
    reason: str | None = None,
    details: dict[str, Any] | None = None,
    created_at: str | None = None,
) -> None:
    ts = created_at or utc_now_iso()
    conn.execute(
        """
        INSERT INTO autofill_session_events (
            session_id, event_type, from_status, to_status, actor, reason, details_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
        """,
        (
            session_id,
            event_type,
            from_status,
            to_status,
            actor,
            clean_optional_str(reason),
            json.dumps(details or {}, ensure_ascii=False),
            ts,
        ),
    )


def _append_application_note_if_safe(
    conn: sqlite3.Connection,
    *,
    application_id: int,
    note_text: str,
    metadata: dict[str, Any],
    now: str,
) -> None:
    """Append an informational 'note' event cleanly WITHOUT advancing current_status to 'applied'."""
    arow = conn.execute("SELECT current_status FROM applications WHERE id = ?;", (application_id,)).fetchone()
    if arow is None:
        return
    st = str(arow["current_status"])
    conn.execute(
        """
        INSERT INTO application_events (
            application_id, previous_state, new_state, event_type, occurred_at, actor, notes, metadata_json
        ) VALUES (?, ?, ?, 'note', ?, 'system', ?, ?);
        """,
        (application_id, st, st, now, note_text, json.dumps(metadata, ensure_ascii=False)),
    )


def _invalidate_session_approval(
    conn: sqlite3.Connection,
    *,
    session_id: int,
    prev_status: str,
    reason: str,
    now: str,
    actor: str = "system",
) -> None:
    new_status = "ready_for_review" if prev_status == "approved" else prev_status
    conn.execute(
        """
        UPDATE autofill_sessions
        SET approval_token_hash = NULL,
            approval_payload_hash = NULL,
            approved_at = NULL,
            approval_expires_at = NULL,
            token_consumed = 0,
            status = ?,
            updated_at = ?
        WHERE id = ?;
        """,
        (new_status, now, session_id),
    )
    _append_session_event(
        conn,
        session_id=session_id,
        event_type="approval_invalidated",
        from_status=prev_status,
        to_status=new_status,
        actor=actor,
        reason=reason,
        created_at=now,
    )


def _compute_approval_payload_hash(
    *,
    application_id: int,
    job_id: int,
    snapshot_id: int,
    target_origin: str,
    schema_sha256: str,
    candidate_data_fingerprint: str,
    field_rows: list[sqlite3.Row],
    doc_rows: list[sqlite3.Row],
) -> str:
    approved_fields = sorted(
        [
            {
                "field_id": int(r["id"]),
                "stable_field_key": str(r["stable_field_key"]),
                "approved_value": r["approved_value"] or "",
                "approval_status": str(r["approval_status"]),
            }
            for r in field_rows
            if r["approval_status"] in ("approved", "leave_blank")
        ],
        key=lambda x: x["field_id"],
    )
    approved_docs = sorted(
        [
            {
                "session_field_id": int(d["session_field_id"]),
                "document_kind": str(d["document_kind"]),
                "source_record_id": int(d["source_record_id"]),
                "expected_sha256": str(d["expected_sha256"]),
                "p704_qa_run_id": d["p704_qa_run_id"],
            }
            for d in doc_rows
            if d["approval_status"] == "approved"
        ],
        key=lambda x: x["session_field_id"],
    )
    body = {
        "application_id": application_id,
        "job_id": job_id,
        "snapshot_id": snapshot_id,
        "target_origin": target_origin,
        "schema_sha256": schema_sha256,
        "candidate_data_fingerprint": candidate_data_fingerprint,
        "approved_fields": approved_fields,
        "approved_docs": approved_docs,
    }
    return hashlib.sha256(
        json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()


# --- 1. Eligible Document Verification (P7.04 QA + P7.05 Approval/Release + Disk SHA-256) ---


def list_eligible_documents(
    db: DatabaseManager,
    settings: Settings,
    *,
    job_id: int,
    application_id: int | None = None,
) -> list[EligibleDocumentCandidate]:
    """Evaluate all vault resumes, cover letters, and certificates with strict P7.04/P7.05 hash gates."""
    vault = WorkspaceVaultManager(settings.jobos_data_dir)
    candidates: list[EligibleDocumentCandidate] = []

    with db.connection() as conn:
        tailored_rows = conn.execute(
            """
            SELECT * FROM resume_tailored_versions
            WHERE job_id = ?
            ORDER BY CASE WHEN version_status IN ('released', 'approved') THEN 0 ELSE 1 END,
                     version_number DESC, id DESC;
            """,
            (job_id,),
        ).fetchall()

        for tr in tailored_rows:
            rel = str(tr["compiled_pdf_rel_path"] or "")
            p705_st = str(tr["version_status"] or "draft")
            qa_run_id = int(tr["latest_qa_run_id"]) if tr["latest_qa_run_id"] is not None else None
            qa_row = (
                conn.execute("SELECT * FROM pdf_qa_runs WHERE id = ?;", (qa_run_id,)).fetchone()
                if qa_run_id is not None
                else None
            )
            file_exists = False
            live_sha: str | None = None
            size_b: int | None = None
            ext: str | None = None
            if rel:
                try:
                    fp = vault.resolve_safe_path(rel)
                    if fp.is_file():
                        file_exists = True
                        live_sha = _sha256_file(fp)
                        size_b = int(fp.stat().st_size)
                        ext = fp.suffix.lower()
                except Exception:
                    file_exists = False

            expected_sha = str(tr["approved_pdf_sha256"] or tr["compiled_pdf_sha256"] or "") or None
            hash_ok = bool(file_exists and live_sha and expected_sha and live_sha == expected_sha)

            # Look up exact matching QA run for live PDF hash if latest_qa_run_id wasn't linked
            if qa_row is None and live_sha:
                qa_row = conn.execute(
                    """
                    SELECT * FROM pdf_qa_runs
                    WHERE tailored_version_id = ? AND pdf_sha256 = ?
                    ORDER BY id DESC LIMIT 1;
                    """,
                    (int(tr["id"]), live_sha),
                ).fetchone()

            qa_status = str(qa_row["overall_status"]) if qa_row is not None else (tr["latest_qa_status"] or "not_run")
            qa_sha_match = bool(qa_row is not None and live_sha and str(qa_row["pdf_sha256"]) == live_sha)
            qa_ok = bool(qa_sha_match and qa_status in ("passed", "passed_with_warnings"))

            warnings: list[str] = []
            block_reason: str | None = None
            is_stale = False

            if not file_exists:
                block_reason = "Compiled PDF does not exist on disk."
            elif p705_st not in ("approved", "released") and not tr["approved_by_user"]:
                block_reason = f"Tailored version v{tr['version_number']} is '{p705_st}' (must pass P7.05 Approve/Release first)."
            elif not hash_ok:
                is_stale = True
                block_reason = "Compiled PDF SHA-256 on disk does not match approved P7.05 hash (modified or stale)."
            elif not qa_sha_match:
                is_stale = True
                block_reason = "No current P7.04 PDF QA run matches this exact PDF hash."
            elif not qa_ok:
                block_reason = f"P7.04 PDF QA status is '{qa_status}'; blocking failed/incomplete PDF."

            if qa_status == "passed_with_warnings":
                warnings.append("PDF QA passed with warnings; verify layout & acknowledged warnings cleanly.")
            if application_id is not None and tr["linked_application_id"] and int(tr["linked_application_id"]) != application_id:
                warnings.append(f"Released for application #{tr['linked_application_id']}; confirm reuse for application #{application_id}.")

            candidates.append(
                EligibleDocumentCandidate(
                    document_kind="resume_tailored_version",
                    source_record_id=int(tr["id"]),
                    display_label=f"Tailored Resume v{tr['version_number']} ({p705_st})",
                    original_filename=Path(rel).name if rel else f"tailored_v{tr['version_number']}.pdf",
                    version_label=f"v{tr['version_number']}",
                    stored_rel_path=rel,
                    live_sha256=live_sha,
                    expected_sha256=expected_sha,
                    file_exists=file_exists,
                    file_size_bytes=size_b,
                    file_extension=ext,
                    p705_status=p705_st,
                    p704_qa_run_id=int(qa_row["id"]) if qa_row is not None else qa_run_id,
                    p704_qa_status=qa_status,
                    qa_verified=qa_ok,
                    hash_verified=hash_ok,
                    is_stale=is_stale,
                    is_eligible_for_autofill=block_reason is None,
                    preferred_resume=True,
                    block_reason=block_reason,
                    warnings=warnings,
                )
            )

        # Baseline uploaded PDFs from Career Vault (strictly require hash integrity + valid P7.04 QA!)
        doc_rows = conn.execute(
            "SELECT * FROM resume_documents WHERE file_kind = 'pdf' ORDER BY version_number DESC, id DESC;"
        ).fetchall()
        for dr in doc_rows:
            rel = str(dr["stored_rel_path"])
            file_exists = False
            live_sha = None
            size_b = None
            try:
                fp = vault.resolve_safe_path(rel)
                if fp.is_file():
                    file_exists = True
                    live_sha = _sha256_file(fp)
                    size_b = int(fp.stat().st_size)
            except Exception:
                file_exists = False
            expected_sha = str(dr["sha256_checksum"])
            hash_ok = bool(file_exists and live_sha == expected_sha)

            qa_row = (
                conn.execute(
                    """
                    SELECT * FROM pdf_qa_runs
                    WHERE resume_document_id = ? AND pdf_sha256 = ?
                    ORDER BY id DESC LIMIT 1;
                    """,
                    (int(dr["id"]), live_sha or ""),
                ).fetchone()
                if live_sha
                else None
            )
            qa_status = str(qa_row["overall_status"]) if qa_row is not None else "not_run"
            qa_ok = bool(qa_row is not None and qa_status in ("passed", "passed_with_warnings"))

            block_reason = None
            is_stale = False
            warnings = ["Original baseline resume PDF (no P7.05 job-tailored release selected)."]
            if not file_exists:
                block_reason = "Original PDF file missing from Resume Vault."
            elif not hash_ok:
                is_stale = True
                block_reason = "File SHA-256 differs from Resume Vault checksum."
            elif not qa_ok:
                block_reason = f"Baseline PDF requires passing P7.04 QA for exact file hash before autofill upload (current QA: {qa_status})."

            candidates.append(
                EligibleDocumentCandidate(
                    document_kind="resume_document",
                    source_record_id=int(dr["id"]),
                    display_label=f"Baseline Vault PDF: {dr['original_filename']} ({dr['version_label']})",
                    original_filename=str(dr["original_filename"]),
                    version_label=str(dr["version_label"]),
                    stored_rel_path=rel,
                    live_sha256=live_sha,
                    expected_sha256=expected_sha,
                    file_exists=file_exists,
                    file_size_bytes=size_b,
                    file_extension=".pdf",
                    p705_status="baseline_vault",
                    p704_qa_run_id=int(qa_row["id"]) if qa_row is not None else None,
                    p704_qa_status=qa_status,
                    qa_verified=qa_ok,
                    hash_verified=hash_ok,
                    is_stale=is_stale,
                    is_eligible_for_autofill=block_reason is None,
                    preferred_resume=False,
                    block_reason=block_reason,
                    warnings=warnings,
                )
            )

        # Approved cover letters for job
        cl_rows = conn.execute(
            """
            SELECT * FROM cover_letters
            WHERE job_id = ?
            ORDER BY CASE WHEN review_status = 'approved' OR approved_by_user = 1 THEN 0 ELSE 1 END,
                     version_number DESC, id DESC;
            """,
            (job_id,),
        ).fetchall()
        for cl in cl_rows:
            rel = str(cl["text_rel_path"] or cl["markdown_rel_path"] or "")
            file_exists = False
            live_sha = None
            size_b = None
            ext = Path(rel).suffix.lower() if rel else ".txt"
            if rel:
                try:
                    fp = vault.resolve_safe_path(rel)
                    if fp.is_file():
                        file_exists = True
                        live_sha = _sha256_file(fp)
                        size_b = int(fp.stat().st_size)
                except Exception:
                    file_exists = False
            is_app = bool(cl["review_status"] == "approved" or cl["approved_by_user"])
            block_reason = None
            if not is_app:
                block_reason = f"Cover letter v{cl['version_number']} status is '{cl['review_status']}'; approve in P7.05B first."
            elif not file_exists:
                block_reason = "Cover letter file missing on disk."

            candidates.append(
                EligibleDocumentCandidate(
                    document_kind="cover_letter",
                    source_record_id=int(cl["id"]),
                    display_label=f"Cover Letter v{cl['version_number']} ({cl['review_status']})",
                    original_filename=Path(rel).name if rel else f"cover_letter_v{cl['version_number']}.txt",
                    version_label=f"v{cl['version_number']}",
                    stored_rel_path=rel,
                    live_sha256=live_sha,
                    expected_sha256=live_sha,
                    file_exists=file_exists,
                    file_size_bytes=size_b,
                    file_extension=ext,
                    p705_status=str(cl["review_status"]),
                    p704_qa_run_id=None,
                    p704_qa_status="not_applicable",
                    qa_verified=True,
                    hash_verified=file_exists,
                    is_stale=False,
                    is_eligible_for_autofill=block_reason is None,
                    preferred_resume=False,
                    block_reason=block_reason,
                    warnings=[],
                )
            )

        # Verified certificate PDFs for supporting documents
        cert_rows = conn.execute(
            """
            SELECT * FROM certifications
            WHERE certificate_rel_path IS NOT NULL
              AND verification_status IN ('verified', 'user_declared')
            ORDER BY id DESC;
            """
        ).fetchall()
        for ct in cert_rows:
            rel = str(ct["certificate_rel_path"])
            file_exists = False
            live_sha = None
            size_b = None
            try:
                fp = vault.resolve_safe_path(rel)
                if fp.is_file():
                    file_exists = True
                    live_sha = _sha256_file(fp)
                    size_b = int(fp.stat().st_size)
            except Exception:
                file_exists = False
            exp_sha = str(ct["certificate_sha256"] or "") or None
            hash_ok = bool(file_exists and (exp_sha is None or live_sha == exp_sha))
            block_reason = None if hash_ok else "Certificate file missing or hash changed on disk."
            candidates.append(
                EligibleDocumentCandidate(
                    document_kind="certification_attachment",
                    source_record_id=int(ct["id"]),
                    display_label=f"Certificate: {ct['name']}",
                    original_filename=str(ct["certificate_original_filename"] or Path(rel).name),
                    version_label=None,
                    stored_rel_path=rel,
                    live_sha256=live_sha,
                    expected_sha256=exp_sha or live_sha,
                    file_exists=file_exists,
                    file_size_bytes=size_b,
                    file_extension=Path(rel).suffix.lower(),
                    p705_status=str(ct["verification_status"]),
                    p704_qa_run_id=None,
                    p704_qa_status="not_applicable",
                    qa_verified=True,
                    hash_verified=hash_ok,
                    is_stale=not hash_ok,
                    is_eligible_for_autofill=block_reason is None,
                    preferred_resume=False,
                    block_reason=block_reason,
                    warnings=[],
                )
            )

    return candidates


def _resolve_exact_candidate_value(
    conn: sqlite3.Connection,
    vault: WorkspaceVaultManager,
    f_row: sqlite3.Row,
    m_row: sqlite3.Row | None,
    *,
    job_id: int,
) -> tuple[str | None, str | None, str | None, int | None, str | None, list[str], bool]:
    """Resolve current Career Vault value for review WITHOUT inventing/inferring sensitive fields.

    Returns: (value, src_entity, src_field, src_record_id, src_label, warnings, always_manual_only).
    """
    canon = str(f_row["canonical_field_type"])
    ctrl = str(f_row["control_type"])
    warnings: list[str] = list(decode_json_list(f_row["warnings_json"]))

    if canon in ALWAYS_MANUAL_CANONICAL or ctrl in ALWAYS_MANUAL_CONTROLS:
        return (
            None,
            "sensitive_manual_only",
            None,
            None,
            "Strictly Manual Only (Sensitive / Legal / Consent / Control Lock)",
            [
                *warnings,
                "Legally significant, consent, checkbox, OTP, signature, or unsupported controls must be completed manually.",
            ],
            True,
        )

    if ctrl == "file":
        return (
            None,
            m_row["user_source_entity"] if m_row and m_row["user_decision"] == "corrected" else (m_row["suggested_source_entity"] if m_row else None),
            m_row["user_source_field"] if m_row and m_row["user_decision"] == "corrected" else (m_row["suggested_source_field"] if m_row else None),
            (m_row["user_source_record_id"] if m_row and m_row["user_decision"] == "corrected" else (m_row["suggested_source_record_id"] if m_row else None)),
            m_row["suggested_source_label"] if m_row else "File upload field",
            warnings,
            False,
        )

    if canon in EXPLICIT_USER_TEXT_ONLY_CANONICAL:
        return (
            None,
            m_row["suggested_source_entity"] if m_row else "none",
            m_row["suggested_source_field"] if m_row else None,
            m_row["suggested_source_record_id"] if m_row else None,
            "Explicit User Value Required (Not Auto-Inferred)",
            [*warnings, "Subjective/employer-specific prompt: supply exact value manually or leave blank."],
            False,
        )

    # Determine effective mapping entity/field respecting P11.01 user overrides cleanly
    entity = None
    src_field = None
    rec_id = None
    src_label = m_row["suggested_source_label"] if m_row else None
    if m_row is not None:
        if m_row["user_decision"] == "rejected" or m_row["user_decision"] == "manual_fill_required":
            return None, "none", None, None, "Rejected / Manual Only in Form Analyzer", warnings, False
        if m_row["user_decision"] == "corrected":
            entity = m_row["user_source_entity"]
            src_field = m_row["user_source_field"]
            rec_id = m_row["user_source_record_id"]
        else:
            entity = m_row["suggested_source_entity"]
            src_field = m_row["suggested_source_field"]
            rec_id = m_row["suggested_source_record_id"]

    # Cover letter pasted into textarea (if explicitly approved for job)
    if canon == "cover_letter" and ctrl in ("textarea", "text"):
        cl = conn.execute(
            """
            SELECT * FROM cover_letters
            WHERE job_id = ? AND (review_status = 'approved' OR approved_by_user = 1)
            ORDER BY version_number DESC, id DESC LIMIT 1;
            """,
            (job_id,),
        ).fetchone()
        if cl is not None:
            text_val = clean_optional_str(cl["user_edited_content_md"] or cl["generated_content_txt"])
            return (
                text_val,
                "cover_letters",
                "user_edited_content_md" if cl["user_edited_content_md"] else "generated_content_txt",
                int(cl["id"]),
                f"Approved Cover Letter v{cl['version_number']}",
                warnings,
                False,
            )

    prof = conn.execute("SELECT * FROM candidate_profile WHERE id = 1;").fetchone()
    if entity == "candidate_profile" and prof is not None and src_field:
        if src_field == "full_name" and canon in ("first_name", "last_name"):
            parts = str(prof["full_name"] or "").strip().split()
            if len(parts) >= 2:
                val = parts[0] if canon == "first_name" else " ".join(parts[1:])
                return val, entity, src_field, 1, src_label, warnings, False
        elif src_field in prof.keys():
            raw = prof[src_field]
            val = clean_optional_str(str(raw)) if raw is not None else None
            return val, entity, src_field, 1, src_label, warnings, False

    if entity == "education_records" and src_field:
        ed = (
            conn.execute("SELECT * FROM education_records WHERE id = ?;", (rec_id,)).fetchone()
            if rec_id
            else conn.execute(
                "SELECT * FROM education_records ORDER BY COALESCE(end_year, 9999) DESC, id DESC LIMIT 1;"
            ).fetchone()
        )
        if ed is not None:
            if src_field == "degree":
                summary = f"{ed['degree'] or ''} {ed['branch'] or ''}".strip()
                return summary or None, entity, src_field, int(ed["id"]), src_label, warnings, False
            if src_field in ed.keys() and ed[src_field] is not None:
                return str(ed[src_field]), entity, src_field, int(ed["id"]), src_label, warnings, False

    if entity == "skills":
        sk = conn.execute(
            "SELECT display_name FROM skills WHERE proficiency_level != 'L0' ORDER BY proficiency_level DESC, id ASC LIMIT 8;"
        ).fetchall()
        val = ", ".join(str(r["display_name"]) for r in sk) if sk else None
        return val, "skills", "display_name", None, "Verified Skills Matrix (L1+ only)", warnings, False

    return (
        m_row["preview_value_hint"] if m_row else None,
        entity,
        src_field,
        rec_id,
        src_label,
        warnings,
        False,
    )


def _hydrate_session(
    conn: sqlite3.Connection,
    srow: sqlite3.Row,
    registry: AutofillBrowserRegistry,
) -> AutofillSessionDetailResponse:
    sid = int(srow["id"])
    # Check passive expiry neatly when reading approved sessions
    if srow["status"] == "approved" and srow["approval_expires_at"]:
        try:
            exp_dt = datetime.fromisoformat(str(srow["approval_expires_at"]))
            if datetime.now(timezone.utc) > exp_dt:
                now = utc_now_iso()
                conn.execute(
                    "UPDATE autofill_sessions SET status = 'expired', approval_token_hash = NULL, updated_at = ? WHERE id = ?;",
                    (now, sid),
                )
                _append_session_event(
                    conn,
                    session_id=sid,
                    event_type="session_expired",
                    from_status="approved",
                    to_status="expired",
                    actor="system",
                    reason="One-time approval TTL elapsed before execution.",
                    created_at=now,
                )
                srow = conn.execute("SELECT * FROM autofill_sessions WHERE id = ?;", (sid,)).fetchone()
                assert srow is not None
        except ValueError:
            pass

    f_rows = conn.execute(
        """
        SELECT asf.*, fdf.option_labels_json, fdf.accepted_file_types_json
        FROM autofill_session_fields asf
        JOIN form_detected_fields fdf ON fdf.id = asf.snapshot_field_id
        WHERE asf.session_id = ?
        ORDER BY asf.field_order ASC, asf.id ASC;
        """,
        (sid,),
    ).fetchall()
    d_rows = conn.execute(
        "SELECT * FROM autofill_document_approvals WHERE session_id = ?;",
        (sid,),
    ).fetchall()
    doc_by_sfid = {
        int(d["session_field_id"]): AutofillDocumentApprovalResponse(
            id=int(d["id"]),
            session_id=sid,
            session_field_id=int(d["session_field_id"]),
            document_kind=d["document_kind"],  # type: ignore[arg-type]
            source_record_id=int(d["source_record_id"]),
            display_label=str(d["display_label"]),
            original_filename=str(d["original_filename"]),
            version_label=d["version_label"],
            stored_rel_path=str(d["stored_rel_path"]),
            expected_sha256=str(d["expected_sha256"]),
            verified_file_size_bytes=int(d["verified_file_size_bytes"]),
            p705_status=d["p705_status"],
            p704_qa_run_id=int(d["p704_qa_run_id"]) if d["p704_qa_run_id"] is not None else None,
            p704_qa_status=d["p704_qa_status"],
            qa_verified=bool(d["qa_verified"]),
            is_stale=bool(d["is_stale"]),
            validation_warnings=decode_json_list(d["validation_warnings_json"]),
            approval_status=d["approval_status"],  # type: ignore[arg-type]
            approved_at=d["approved_at"],
            upload_status=d["upload_status"],  # type: ignore[arg-type]
            created_at=str(d["created_at"]),
            updated_at=str(d["updated_at"]),
        )
        for d in d_rows
    }

    fields_resp: list[AutofillSessionFieldResponse] = []
    for r in f_rows:
        sfid = int(r["id"])
        canon = str(r["canonical_field_type"])
        ctrl = str(r["control_type"])
        always_manual = canon in ALWAYS_MANUAL_CANONICAL or ctrl in ALWAYS_MANUAL_CONTROLS
        fields_resp.append(
            AutofillSessionFieldResponse(
                id=sfid,
                session_id=sid,
                snapshot_field_id=int(r["snapshot_field_id"]),
                field_order=int(r["field_order"]),
                stable_field_key=str(r["stable_field_key"]),
                label=str(r["label"]),
                canonical_field_type=canon,
                control_type=ctrl,
                required_status=r["required_status"],  # type: ignore[arg-type]
                source_entity=r["source_entity"],
                source_field=r["source_field"],
                source_record_id=int(r["source_record_id"]) if r["source_record_id"] is not None else None,
                source_label=r["source_label"],
                mapping_confidence=str(r["mapping_confidence"]),
                is_sensitive_or_legal=bool(r["is_sensitive_or_legal"]),
                is_upload_field=bool(r["is_upload_field"]),
                always_manual_only=always_manual,
                proposed_value=r["proposed_value"],
                proposed_value_masked=mask_sensitive_value(r["proposed_value"], canon),
                approved_value=r["approved_value"],
                approved_value_masked=mask_sensitive_value(r["approved_value"], canon),
                user_edited=bool(r["user_edited"]),
                approval_status=r["approval_status"],  # type: ignore[arg-type]
                execution_status=r["execution_status"],  # type: ignore[arg-type]
                execution_message=r["execution_message"],
                warnings=decode_json_list(r["warnings_json"]),
                option_labels=decode_json_list(r["option_labels_json"]),
                accepted_file_types=decode_json_list(r["accepted_file_types_json"]),
                document_approval=doc_by_sfid.get(sfid),
                updated_at=str(r["updated_at"]),
            )
        )

    ev_rows = conn.execute(
        "SELECT * FROM autofill_session_events WHERE session_id = ? ORDER BY id DESC LIMIT 40;",
        (sid,),
    ).fetchall()
    events = [
        AutofillSessionEventResponse(
            id=int(e["id"]),
            session_id=sid,
            event_type=str(e["event_type"]),
            from_status=e["from_status"],
            to_status=e["to_status"],
            actor=str(e["actor"]),
            reason=e["reason"],
            details=json.loads(e["details_json"] or "{}"),
            created_at=str(e["created_at"]),
        )
        for e in ev_rows
    ]

    live_now = registry.is_live(sid)
    st = str(srow["status"])
    return AutofillSessionDetailResponse(
        id=sid,
        application_id=int(srow["application_id"]),
        job_id=int(srow["job_id"]),
        snapshot_id=int(srow["snapshot_id"]),
        platform=srow["platform"],  # type: ignore[arg-type]
        target_origin=str(srow["target_origin"]),
        target_url_redacted=str(srow["target_url_redacted"]),
        schema_sha256=str(srow["schema_sha256"]),
        candidate_data_fingerprint=str(srow["candidate_data_fingerprint"]),
        status=st,  # type: ignore[arg-type]
        pause_reason_code=srow["pause_reason_code"],
        pause_reason_detail=srow["pause_reason_detail"],
        visible_browser=bool(srow["visible_browser"]),
        has_active_token=bool(srow["approval_token_hash"] and not srow["token_consumed"] and st == "approved"),
        token_consumed=bool(srow["token_consumed"]),
        approved_at=srow["approved_at"],
        approval_expires_at=srow["approval_expires_at"],
        token_consumed_at=srow["token_consumed_at"],
        populated_fields_count=int(srow["populated_fields_count"]),
        manual_required_count=int(srow["manual_required_count"]),
        skipped_fields_count=int(srow["skipped_fields_count"]),
        failed_fields_count=int(srow["failed_fields_count"]),
        warnings=decode_json_list(srow["warnings_json"]),
        last_step_label=srow["last_step_label"],
        browser_engine=srow["browser_engine"],
        playwright_version=srow["playwright_version"],
        recovery_note=srow["recovery_note"],
        browser_live=live_now,
        can_submit_manually_in_browser=live_now and st in ("filled_pending_review", "paused_for_human"),
        created_at=str(srow["created_at"]),
        updated_at=str(srow["updated_at"]),
        fields=fields_resp,
        events=events,
    )


# --- 2. Prepare Session, Approve Fields, Approve Documents ---


def prepare_autofill_session(
    db: DatabaseManager,
    settings: Settings,
    payload: AutofillPrepareRequest,
    *,
    registry: AutofillBrowserRegistry = GLOBAL_AUTOFILL_REGISTRY,
) -> AutofillSessionDetailResponse:
    """Create a per-application reviewable autofill session from a current non-stale P11.01 snapshot."""
    vault = WorkspaceVaultManager(settings.jobos_data_dir)
    now = utc_now_iso()

    with db.transaction() as conn:
        arow = conn.execute(
            "SELECT * FROM applications WHERE id = ?;", (payload.application_id,)
        ).fetchone()
        if arow is None:
            raise NotFoundError(f"Application {payload.application_id} was not found.")
        job_id = int(arow["job_id"])

        # Block starting autofill if verified submission already exists without duplicate check
        if payload.snapshot_id is not None:
            srow = conn.execute(
                "SELECT * FROM form_analysis_snapshots WHERE id = ?;",
                (payload.snapshot_id,),
            ).fetchone()
        else:
            srow = conn.execute(
                """
                SELECT * FROM form_analysis_snapshots
                WHERE application_id = ? OR job_id = ?
                ORDER BY snapshot_version DESC, id DESC LIMIT 1;
                """,
                (payload.application_id, job_id),
            ).fetchone()

        if srow is None:
            raise BadRequestError(
                "No P11.01 form analysis snapshot found for this application/job. Run Form Analyzer first."
            )
        if bool(srow["is_stale"]) or srow["review_status"] == "superseded":
            raise ConflictError(
                "The selected P11.01 form snapshot is stale or superseded. Re-analyze the current form URL before preparing autofill."
            )
        if not bool(srow["is_supported"]):
            raise BadRequestError(
                "Selected snapshot is marked unsupported; inspect or complete application manually without autofill."
            )
        if srow["job_id"] is not None and int(srow["job_id"]) != job_id:
            raise BadRequestError(
                f"Snapshot #{srow['id']} belongs to job #{srow['job_id']}, not application's job #{job_id}."
            )

        cand_fp = compute_candidate_data_fingerprint(conn)
        warnings: list[str] = []
        if bool(srow["has_uninspected_steps"]):
            warnings.append(
                "Multi-step form: P11.02 will populate only this analyzed step and pause before any Next/Continue navigation."
            )
        warnings.append(
            "Explicit human approval required per field value & document upload. P11.02 never clicks Submit."
        )

        cur = conn.execute(
            """
            INSERT INTO autofill_sessions (
                application_id, job_id, snapshot_id, platform, target_origin, target_url_redacted,
                schema_sha256, candidate_data_fingerprint, status, visible_browser,
                warnings_json, last_step_label, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'ready_for_review', ?, ?, ?, ?, ?);
            """,
            (
                payload.application_id,
                job_id,
                int(srow["id"]),
                str(srow["platform"]),
                str(srow["target_origin"]),
                str(srow["target_url_redacted"]),
                str(srow["schema_sha256"]),
                cand_fp,
                1 if payload.visible_browser else 0,
                json.dumps(warnings, ensure_ascii=False),
                srow["detected_step_label"],
                now,
                now,
            ),
        )
        session_id = int(cur.lastrowid)

        frows = conn.execute(
            "SELECT * FROM form_detected_fields WHERE snapshot_id = ? ORDER BY field_order ASC;",
            (int(srow["id"]),),
        ).fetchall()
        mrows = {
            int(m["field_id"]): m
            for m in conn.execute(
                "SELECT * FROM form_field_mappings WHERE snapshot_id = ?;",
                (int(srow["id"]),),
            ).fetchall()
        }

        for fr in frows:
            fid = int(fr["id"])
            mr = mrows.get(fid)
            val, s_ent, s_fld, s_rid, s_lbl, f_warn, always_man = _resolve_exact_candidate_value(
                conn, vault, fr, mr, job_id=job_id
            )
            canon = str(fr["canonical_field_type"])
            ctrl = str(fr["control_type"])
            is_upload = ctrl == "file"
            is_sens = bool(always_man or canon in EXPLICIT_USER_TEXT_ONLY_CANONICAL or (mr and mr["is_sensitive_field"]))

            # NEVER pre-approve ANY field! Standard identity values start 'pending';
            # sensitive, legal, upload, subjective, or missing fields start 'manual_required'.
            init_decision = (
                "manual_required"
                if (always_man or is_upload or val is None or canon in EXPLICIT_USER_TEXT_ONLY_CANONICAL)
                else "pending"
            )
            map_conf = str(mr["mapping_status"]) if mr is not None else "unmapped"
            conn.execute(
                """
                INSERT INTO autofill_session_fields (
                    session_id, snapshot_field_id, field_order, stable_field_key, label,
                    canonical_field_type, control_type, required_status,
                    source_entity, source_field, source_record_id, source_label,
                    mapping_confidence, is_sensitive_or_legal, is_upload_field,
                    proposed_value, approved_value, user_edited, approval_status,
                    execution_status, warnings_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, 0, ?, 'pending', ?, ?);
                """,
                (
                    session_id,
                    fid,
                    int(fr["field_order"]),
                    str(fr["stable_field_key"]),
                    str(fr["label"]),
                    canon,
                    ctrl,
                    str(fr["required_status"]),
                    s_ent,
                    s_fld,
                    s_rid,
                    s_lbl,
                    map_conf,
                    1 if is_sens else 0,
                    1 if is_upload else 0,
                    val,
                    init_decision,
                    json.dumps(f_warn, ensure_ascii=False),
                    now,
                ),
            )

        _append_session_event(
            conn,
            session_id=session_id,
            event_type="session_prepared",
            from_status=None,
            to_status="ready_for_review",
            actor="user",
            reason=f"Prepared autofill review checklist from P11.01 snapshot v{srow['snapshot_version']} (no permissions carried over).",
            details={"snapshot_id": int(srow["id"]), "total_fields": len(frows)},
            created_at=now,
        )
        new_row = conn.execute("SELECT * FROM autofill_sessions WHERE id = ?;", (session_id,)).fetchone()
        assert new_row is not None
        return _hydrate_session(conn, new_row, registry)


def update_field_approvals(
    db: DatabaseManager,
    session_id: int,
    payload: BatchFieldApprovalRequest,
    *,
    registry: AutofillBrowserRegistry = GLOBAL_AUTOFILL_REGISTRY,
) -> AutofillSessionDetailResponse:
    """Save explicit per-field user approval/edit/reject/manual decisions and invalidate stale tokens."""
    now = utc_now_iso()
    with db.transaction() as conn:
        srow = conn.execute("SELECT * FROM autofill_sessions WHERE id = ?;", (session_id,)).fetchone()
        if srow is None:
            raise NotFoundError(f"Autofill session {session_id} was not found.")
        if srow["status"] in ("cancelled", "expired", "filling"):
            raise ConflictError(f"Cannot modify approvals while session is '{srow['status']}'.")

        for item in payload.decisions:
            frow = conn.execute(
                "SELECT * FROM autofill_session_fields WHERE id = ? AND session_id = ?;",
                (item.session_field_id, session_id),
            ).fetchone()
            if frow is None:
                raise NotFoundError(f"Session field {item.session_field_id} not found in session {session_id}.")

            canon = str(frow["canonical_field_type"])
            ctrl = str(frow["control_type"])
            if item.approval_status == "approved":
                if bool(frow["is_upload_field"]):
                    raise BadRequestError(
                        f"Upload field '{frow['label']}' must be approved through explicit document verification."
                    )
                if canon in ALWAYS_MANUAL_CANONICAL or ctrl in ALWAYS_MANUAL_CONTROLS:
                    raise BadRequestError(
                        f"Field '{frow['label']}' ({canon}/{ctrl}) is strictly manual-only and cannot be approved for automated fill."
                    )
                if canon in EXPLICIT_USER_TEXT_ONLY_CANONICAL and (not item.user_edited or not item.approved_value):
                    raise BadRequestError(
                        f"Field '{frow['label']}' requires explicit user-entered text (never inferred)."
                    )

            eff_val = item.approved_value if item.approved_value is not None else frow["proposed_value"]
            if item.approval_status in ("leave_blank", "rejected", "manual_required"):
                eff_val = None
            elif item.approval_status == "approved" and not eff_val:
                raise BadRequestError(
                    f"Field '{frow['label']}' cannot be approved with an empty value; select 'leave_blank' or 'manual_required'."
                )

            conn.execute(
                """
                UPDATE autofill_session_fields
                SET approval_status = ?,
                    approved_value = ?,
                    user_edited = ?,
                    updated_at = ?
                WHERE id = ?;
                """,
                (
                    item.approval_status,
                    eff_val,
                    1 if item.user_edited else int(frow["user_edited"]),
                    now,
                    int(frow["id"]),
                ),
            )

        if srow["approval_token_hash"] or srow["status"] == "approved":
            _invalidate_session_approval(
                conn,
                session_id=session_id,
                prev_status=str(srow["status"]),
                reason="Field-level approvals or values changed after prior approval.",
                now=now,
                actor="user",
            )
        else:
            conn.execute(
                "UPDATE autofill_sessions SET updated_at = ? WHERE id = ?;",
                (now, session_id),
            )
        _append_session_event(
            conn,
            session_id=session_id,
            event_type="fields_reviewed",
            from_status=str(srow["status"]),
            to_status=None,
            actor="user",
            reason=f"Updated {len(payload.decisions)} field approval decision(s).",
            details={"count": len(payload.decisions)},
            created_at=now,
        )
        updated = conn.execute("SELECT * FROM autofill_sessions WHERE id = ?;", (session_id,)).fetchone()
        assert updated is not None
        return _hydrate_session(conn, updated, registry)


def select_approved_document(
    db: DatabaseManager,
    settings: Settings,
    session_id: int,
    payload: DocumentApprovalRequest,
    *,
    registry: AutofillBrowserRegistry = GLOBAL_AUTOFILL_REGISTRY,
) -> AutofillSessionDetailResponse:
    """Explicitly bind & approve an exact QA-verified Vault document (and hash) for one upload field."""
    now = utc_now_iso()
    with db.transaction() as conn:
        srow = conn.execute("SELECT * FROM autofill_sessions WHERE id = ?;", (session_id,)).fetchone()
        if srow is None:
            raise NotFoundError(f"Autofill session {session_id} was not found.")
        if srow["status"] in ("cancelled", "expired", "filling"):
            raise ConflictError(f"Cannot modify document selection while session is '{srow['status']}'.")

        frow = conn.execute(
            """
            SELECT asf.*, fdf.accepted_file_types_json
            FROM autofill_session_fields asf
            JOIN form_detected_fields fdf ON fdf.id = asf.snapshot_field_id
            WHERE asf.id = ? AND asf.session_id = ?;
            """,
            (payload.session_field_id, session_id),
        ).fetchone()
        if frow is None or not bool(frow["is_upload_field"]):
            raise BadRequestError("Target field is not an upload field in this autofill session.")

        candidates = list_eligible_documents(
            db, settings, job_id=int(srow["job_id"]), application_id=int(srow["application_id"])
        )
        match = next(
            (
                c
                for c in candidates
                if c.document_kind == payload.document_kind and c.source_record_id == payload.source_record_id
            ),
            None,
        )
        if match is None:
            raise NotFoundError("Selected document candidate was not found for this job/vault.")

        if payload.approve:
            if not match.is_eligible_for_autofill or not match.live_sha256:
                raise BadRequestError(
                    match.block_reason or "Selected document failed eligibility, hash, or P7.04 QA checks."
                )
            accepted = [str(x).lower() for x in decode_json_list(frow["accepted_file_types_json"])]
            if accepted and match.file_extension:
                ext_ok = any(
                    match.file_extension == a
                    or (match.file_extension == ".pdf" and "pdf" in a)
                    or (match.file_extension == ".txt" and ("text" in a or ".txt" in a))
                    for a in accepted
                )
                if not ext_ok:
                    raise BadRequestError(
                        f"Selected file extension '{match.file_extension}' does not match field accepted types ({accepted})."
                    )

        conn.execute(
            "DELETE FROM autofill_document_approvals WHERE session_id = ? AND session_field_id = ?;",
            (session_id, int(frow["id"])),
        )
        app_status = "approved" if payload.approve else "rejected"
        if payload.approve:
            conn.execute(
                """
                INSERT INTO autofill_document_approvals (
                    session_id, session_field_id, document_kind, source_record_id,
                    display_label, original_filename, version_label, stored_rel_path,
                    expected_sha256, verified_file_size_bytes,
                    p705_status, p704_qa_run_id, p704_qa_status, qa_verified, is_stale,
                    validation_warnings_json, approval_status, approved_at, upload_status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?);
                """,
                (
                    session_id,
                    int(frow["id"]),
                    match.document_kind,
                    match.source_record_id,
                    match.display_label,
                    match.original_filename,
                    match.version_label,
                    match.stored_rel_path,
                    str(match.live_sha256),
                    int(match.file_size_bytes or 0),
                    match.p705_status,
                    match.p704_qa_run_id,
                    match.p704_qa_status,
                    1 if match.qa_verified else 0,
                    1 if match.is_stale else 0,
                    json.dumps(match.warnings, ensure_ascii=False),
                    app_status,
                    now,
                    now,
                    now,
                ),
            )
            conn.execute(
                """
                UPDATE autofill_session_fields
                SET approval_status = 'approved',
                    approved_value = ?,
                    updated_at = ?
                WHERE id = ?;
                """,
                (f"{match.original_filename} ({match.version_label or match.document_kind})", now, int(frow["id"])),
            )
        else:
            conn.execute(
                """
                UPDATE autofill_session_fields
                SET approval_status = 'manual_required',
                    approved_value = NULL,
                    updated_at = ?
                WHERE id = ?;
                """,
                (now, int(frow["id"])),
            )

        if srow["approval_token_hash"] or srow["status"] == "approved":
            _invalidate_session_approval(
                conn,
                session_id=session_id,
                prev_status=str(srow["status"]),
                reason="Document selection changed after prior session approval.",
                now=now,
                actor="user",
            )
        _append_session_event(
            conn,
            session_id=session_id,
            event_type="document_selection_updated",
            from_status=str(srow["status"]),
            to_status=None,
            actor="user",
            reason=f"{'Approved' if payload.approve else 'Cleared'} document '{match.original_filename}' for '{frow['label']}'.",
            details={"document_kind": match.document_kind, "source_record_id": match.source_record_id, "sha256_prefix": str(match.live_sha256 or "")[:12]},
            created_at=now,
        )
        updated = conn.execute("SELECT * FROM autofill_sessions WHERE id = ?;", (session_id,)).fetchone()
        assert updated is not None
        return _hydrate_session(conn, updated, registry)


# --- 3. Single-Use Bound Approval & Execution ---


def approve_autofill_session(
    db: DatabaseManager,
    settings: Settings,
    session_id: int,
    payload: SessionApproveRequest,
    *,
    registry: AutofillBrowserRegistry = GLOBAL_AUTOFILL_REGISTRY,
) -> SessionApproveResponse:
    """Issue a one-time short-lived application-bound approval token for exact verified fields & files."""
    if not payload.confirm_exact_application or not payload.confirm_values_reviewed:
        raise BadRequestError(
            "Explicit confirmation (`confirm_exact_application=true` and `confirm_values_reviewed=true`) is required."
        )

    now_dt = datetime.now(timezone.utc)
    now = now_dt.isoformat()
    expires_at = (now_dt + timedelta(minutes=payload.ttl_minutes)).isoformat()
    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

    with db.transaction() as conn:
        srow = conn.execute("SELECT * FROM autofill_sessions WHERE id = ?;", (session_id,)).fetchone()
        if srow is None:
            raise NotFoundError(f"Autofill session {session_id} was not found.")
        if srow["status"] in ("cancelled", "expired", "filling"):
            raise ConflictError(f"Cannot approve session in state '{srow['status']}'.")

        snap = conn.execute(
            "SELECT * FROM form_analysis_snapshots WHERE id = ?;", (int(srow["snapshot_id"]),)
        ).fetchone()
        if snap is None or bool(snap["is_stale"]) or str(snap["schema_sha256"]) != str(srow["schema_sha256"]):
            raise ConflictError(
                "Form snapshot has become stale or schema hash changed; re-analyze via P11.01 and prepare a fresh session."
            )

        live_cand_fp = compute_candidate_data_fingerprint(conn)
        if live_cand_fp != str(srow["candidate_data_fingerprint"]):
            raise ConflictError(
                "Candidate Career Vault data changed since session preparation; prepare a fresh session to review updated values."
            )

        frows = conn.execute(
            "SELECT * FROM autofill_session_fields WHERE session_id = ? ORDER BY field_order ASC;",
            (session_id,),
        ).fetchall()
        drows = conn.execute(
            "SELECT * FROM autofill_document_approvals WHERE session_id = ? AND approval_status = 'approved';",
            (session_id,),
        ).fetchall()

        approved_count = sum(1 for r in frows if r["approval_status"] == "approved")
        if approved_count == 0 and len(drows) == 0:
            raise BadRequestError(
                "Approve at least one field or verified document before generating autofill authorization."
            )

        # Re-verify every approved document right before issuing token!
        if drows:
            elig_by_key = {
                (c.document_kind, c.source_record_id): c
                for c in list_eligible_documents(
                    db, settings, job_id=int(srow["job_id"]), application_id=int(srow["application_id"])
                )
            }
            for d in drows:
                cand = elig_by_key.get((str(d["document_kind"]), int(d["source_record_id"])))
                if (
                    cand is None
                    or not cand.is_eligible_for_autofill
                    or cand.live_sha256 != str(d["expected_sha256"])
                ):
                    raise ConflictError(
                        f"Approved document '{d['original_filename']}' failed live SHA-256/QA verification ({cand.block_reason if cand else 'missing'})."
                    )

        payload_hash = _compute_approval_payload_hash(
            application_id=int(srow["application_id"]),
            job_id=int(srow["job_id"]),
            snapshot_id=int(srow["snapshot_id"]),
            target_origin=str(srow["target_origin"]),
            schema_sha256=str(srow["schema_sha256"]),
            candidate_data_fingerprint=live_cand_fp,
            field_rows=frows,
            doc_rows=drows,
        )

        prev_st = str(srow["status"])
        conn.execute(
            """
            UPDATE autofill_sessions
            SET status = 'approved',
                approval_token_hash = ?,
                approval_payload_hash = ?,
                approved_at = ?,
                approval_expires_at = ?,
                token_consumed = 0,
                token_consumed_at = NULL,
                pause_reason_code = NULL,
                pause_reason_detail = NULL,
                updated_at = ?
            WHERE id = ?;
            """,
            (token_hash, payload_hash, now, expires_at, now, session_id),
        )
        _append_session_event(
            conn,
            session_id=session_id,
            event_type="session_approved",
            from_status=prev_st,
            to_status="approved",
            actor="user",
            reason=f"Issued one-time approval token bound to application #{srow['application_id']}, schema {srow['schema_sha256'][:12]}, {approved_count} approved field(s).",
            details={"payload_hash": payload_hash[:16], "expires_at": expires_at, "approved_fields": approved_count},
            created_at=now,
        )
        upd = conn.execute("SELECT * FROM autofill_sessions WHERE id = ?;", (session_id,)).fetchone()
        assert upd is not None
        detail = _hydrate_session(conn, upd, registry)

    return SessionApproveResponse(
        session=detail,
        approval_token=raw_token,
        expires_at=expires_at,
        binding_summary={
            "application_id": detail.application_id,
            "job_id": detail.job_id,
            "snapshot_id": detail.snapshot_id,
            "target_origin": detail.target_origin,
            "schema_sha256": detail.schema_sha256,
            "candidate_data_fingerprint": detail.candidate_data_fingerprint,
            "approved_payload_hash": payload_hash,
            "approved_documents": [
                {
                    "filename": d["original_filename"],
                    "sha256": d["expected_sha256"],
                    "qa_status": d["p704_qa_status"],
                }
                for d in drows
            ],
        },
    )


def _resolve_target_url_for_session(
    conn: sqlite3.Connection, srow: sqlite3.Row, requested_url: str | None
) -> str:
    target_origin = str(srow["target_origin"])
    redacted_expected = str(srow["target_url_redacted"])
    exp_path = urlparse(redacted_expected).path
    if requested_url:
        orig, _ = redact_url_tokens(requested_url)
        if orig != target_origin:
            raise ConflictError(
                f"Target URL origin '{orig}' does not match approved snapshot origin '{target_origin}'."
            )
        return requested_url

    candidates: list[str] = []
    arow = conn.execute(
        "SELECT application_url FROM applications WHERE id = ?;", (int(srow["application_id"]),)
    ).fetchone()
    if arow and arow["application_url"]:
        candidates.append(str(arow["application_url"]))
    for al in conn.execute(
        "SELECT apply_url FROM ats_posting_links WHERE job_id = ? AND apply_url IS NOT NULL;",
        (int(srow["job_id"]),),
    ).fetchall():
        candidates.append(str(al["apply_url"]))
    jrow = conn.execute(
        "SELECT canonical_url FROM jobs WHERE id = ?;", (int(srow["job_id"]),)
    ).fetchone()
    if jrow and jrow["canonical_url"]:
        candidates.append(str(jrow["canonical_url"]))

    for c in candidates:
        _, red = redact_url_tokens(c)
        if red == redacted_expected:
            return c
    for c in candidates:
        orig, _ = redact_url_tokens(c)
        if orig == target_origin and urlparse(c).path == exp_path:
            return c

    # Fall back cleanly when stored snapshot URL has no redacted query tokens
    if "[REDACTED]" not in redacted_expected and redacted_expected.startswith(("https://", "http://127.0.0.1:")):
        return redacted_expected
    raise BadRequestError(
        "Provide target_url matching the approved snapshot origin when the stored redacted URL contains secret query tokens."
    )


def _build_instructions(
    vault: WorkspaceVaultManager,
    conn: sqlite3.Connection,
    session_id: int,
    frows: list[sqlite3.Row],
    drows_by_sfid: dict[int, sqlite3.Row],
    *,
    only_pending: bool = False,
) -> list[AutofillFieldInstruction]:
    instructions: list[AutofillFieldInstruction] = []
    fdf_rows = {
        int(r["id"]): r
        for r in conn.execute(
            "SELECT * FROM form_detected_fields WHERE snapshot_id = (SELECT snapshot_id FROM autofill_sessions WHERE id = ?);",
            (session_id,),
        ).fetchall()
    }
    for r in frows:
        if r["approval_status"] != "approved":
            continue
        if only_pending and r["execution_status"] in ("filled", "uploaded"):
            continue
        sfid = int(r["id"])
        fdf = fdf_rows.get(int(r["snapshot_field_id"]))
        meta = json.loads(fdf["platform_metadata_json"] or "{}") if fdf is not None else {}
        is_emb = bool(fdf["is_embedded_frame"]) if fdf is not None else False
        doc = drows_by_sfid.get(sfid)
        if bool(r["is_upload_field"]):
            if doc is None or doc["approval_status"] != "approved":
                continue
            fpath = vault.resolve_safe_path(str(doc["stored_rel_path"]))
            instructions.append(
                AutofillFieldInstruction(
                    session_field_id=sfid,
                    stable_field_key=str(r["stable_field_key"]),
                    label=str(r["label"]),
                    canonical_field_type=str(r["canonical_field_type"]),
                    control_type=str(r["control_type"]),
                    platform_metadata=meta,
                    is_embedded_frame=is_emb,
                    is_upload_field=True,
                    upload_file_path=fpath,
                    upload_expected_sha256=str(doc["expected_sha256"]),
                )
            )
        else:
            instructions.append(
                AutofillFieldInstruction(
                    session_field_id=sfid,
                    stable_field_key=str(r["stable_field_key"]),
                    label=str(r["label"]),
                    canonical_field_type=str(r["canonical_field_type"]),
                    control_type=str(r["control_type"]),
                    platform_metadata=meta,
                    is_embedded_frame=is_emb,
                    approved_value=r["approved_value"],
                    is_upload_field=False,
                )
            )
    return instructions


def _apply_execution_outcomes(
    conn: sqlite3.Connection,
    *,
    session_id: int,
    res: AutofillExecutionResult,
    now: str,
) -> None:
    for out in res.field_outcomes:
        conn.execute(
            """
            UPDATE autofill_session_fields
            SET execution_status = ?, execution_message = ?, updated_at = ?
            WHERE id = ? AND session_id = ?;
            """,
            (out.execution_status, out.message, now, out.session_field_id, session_id),
        )
        if out.execution_status in ("uploaded", "blocked", "failed"):
            conn.execute(
                """
                UPDATE autofill_document_approvals
                SET upload_status = ?, updated_at = ?
                WHERE session_id = ? AND session_field_id = ?;
                """,
                (out.execution_status, now, session_id, out.session_field_id),
            )

    f_all = conn.execute(
        "SELECT approval_status, execution_status FROM autofill_session_fields WHERE session_id = ?;",
        (session_id,),
    ).fetchall()
    # Mark untouched leave_blank / rejected / manual_required statuses transparently
    conn.execute(
        """
        UPDATE autofill_session_fields
        SET execution_status = CASE
            WHEN approval_status IN ('manual_required') THEN 'manual_required'
            WHEN approval_status IN ('leave_blank', 'rejected') THEN 'skipped'
            ELSE execution_status
        END,
        updated_at = ?
        WHERE session_id = ? AND execution_status = 'pending'
          AND approval_status IN ('manual_required', 'leave_blank', 'rejected');
        """,
        (now, session_id),
    )

    f_final = conn.execute(
        "SELECT approval_status, execution_status FROM autofill_session_fields WHERE session_id = ?;",
        (session_id,),
    ).fetchall()
    pop_cnt = sum(1 for f in f_final if f["execution_status"] in ("filled", "uploaded"))
    man_cnt = sum(1 for f in f_final if f["execution_status"] == "manual_required")
    skp_cnt = sum(1 for f in f_final if f["execution_status"] == "skipped")
    fail_cnt = sum(1 for f in f_final if f["execution_status"] in ("failed", "blocked"))

    conn.execute(
        """
        UPDATE autofill_sessions
        SET status = ?,
            pause_reason_code = ?,
            pause_reason_detail = ?,
            populated_fields_count = ?,
            manual_required_count = ?,
            skipped_fields_count = ?,
            failed_fields_count = ?,
            warnings_json = ?,
            last_step_label = COALESCE(?, last_step_label),
            browser_engine = COALESCE(?, browser_engine),
            playwright_version = COALESCE(?, playwright_version),
            updated_at = ?
        WHERE id = ?;
        """,
        (
            res.status,
            res.pause_reason_code,
            res.pause_reason_detail,
            pop_cnt,
            man_cnt,
            skp_cnt,
            fail_cnt,
            json.dumps(res.warnings, ensure_ascii=False),
            res.last_step_label,
            res.browser_engine,
            res.playwright_version,
            now,
            session_id,
        ),
    )
    _append_session_event(
        conn,
        session_id=session_id,
        event_type=f"execution_{res.status}",
        from_status="filling",
        to_status=res.status,
        actor="system",
        reason=res.pause_reason_detail or "Autofill completed and stopped cleanly before submission for human review.",
        details={
            "pause_reason_code": res.pause_reason_code,
            "populated": pop_cnt,
            "manual_required": man_cnt,
            "skipped": skp_cnt,
            "failed": fail_cnt,
        },
        created_at=now,
    )


def execute_autofill_session(
    db: DatabaseManager,
    settings: Settings,
    session_id: int,
    payload: SessionExecuteRequest,
    *,
    dns_resolver: DnsResolver | None = None,
    allowed_loopback_origin: str | None = None,
    registry: AutofillBrowserRegistry = GLOBAL_AUTOFILL_REGISTRY,
    autofill_driver: AutofillDriverFn | None = None,
) -> AutofillSessionDetailResponse:
    """Validate and consume one-time bound token, revalidate schema/data/files, and populate approved fields only."""
    now_dt = datetime.now(timezone.utc)
    now = now_dt.isoformat()
    vault = WorkspaceVaultManager(settings.jobos_data_dir)

    with db.transaction() as conn:
        srow = conn.execute("SELECT * FROM autofill_sessions WHERE id = ?;", (session_id,)).fetchone()
        if srow is None:
            raise NotFoundError(f"Autofill session {session_id} was not found.")
        if bool(srow["token_consumed"]):
            raise ConflictError("Approval token was already consumed; one-time authorization cannot be replayed.")
        if srow["status"] != "approved":
            raise ConflictError(f"Session is '{srow['status']}'; valid 'approved' status with one-time token is required.")
        if srow["approval_expires_at"]:
            try:
                if now_dt > datetime.fromisoformat(str(srow["approval_expires_at"])):
                    conn.execute(
                        "UPDATE autofill_sessions SET status = 'expired', approval_token_hash = NULL, updated_at = ? WHERE id = ?;",
                        (now, session_id),
                    )
                    _append_session_event(
                        conn,
                        session_id=session_id,
                        event_type="session_expired",
                        from_status="approved",
                        to_status="expired",
                        actor="system",
                        reason="Approval token expired before execution.",
                        created_at=now,
                    )
                    raise ConflictError("Approval token has expired; review fields and issue a new approval token.")
            except ValueError:
                pass

        given_hash = hashlib.sha256(payload.approval_token.encode("utf-8")).hexdigest()
        stored_hash = str(srow["approval_token_hash"] or "")
        if not stored_hash or not secrets.compare_digest(given_hash, stored_hash):
            raise BadRequestError("Invalid or mismatched single-use approval token for this session.")

        # Re-verify snapshot, candidate data fingerprint, and approved payload binding
        snap = conn.execute("SELECT * FROM form_analysis_snapshots WHERE id = ?;", (int(srow["snapshot_id"]),)).fetchone()
        if snap is None or bool(snap["is_stale"]) or str(snap["schema_sha256"]) != str(srow["schema_sha256"]):
            _invalidate_session_approval(
                conn, session_id=session_id, prev_status="approved", reason="Schema drift detected before launch.", now=now
            )
            raise ConflictError("Form schema changed or became stale; re-analyze via P11.01 and approve again.")

        live_fp = compute_candidate_data_fingerprint(conn)
        if live_fp != str(srow["candidate_data_fingerprint"]):
            _invalidate_session_approval(
                conn, session_id=session_id, prev_status="approved", reason="Candidate Vault data modified before execution.", now=now
            )
            raise ConflictError("Candidate data changed after approval; approval invalidated.")

        frows = conn.execute(
            "SELECT * FROM autofill_session_fields WHERE session_id = ? ORDER BY field_order ASC;",
            (session_id,),
        ).fetchall()
        drows = conn.execute(
            "SELECT * FROM autofill_document_approvals WHERE session_id = ? AND approval_status = 'approved';",
            (session_id,),
        ).fetchall()
        live_payload_hash = _compute_approval_payload_hash(
            application_id=int(srow["application_id"]),
            job_id=int(srow["job_id"]),
            snapshot_id=int(srow["snapshot_id"]),
            target_origin=str(srow["target_origin"]),
            schema_sha256=str(srow["schema_sha256"]),
            candidate_data_fingerprint=live_fp,
            field_rows=frows,
            doc_rows=drows,
        )
        if live_payload_hash != str(srow["approval_payload_hash"] or ""):
            _invalidate_session_approval(
                conn, session_id=session_id, prev_status="approved", reason="Approved payload hash mismatch.", now=now
            )
            raise ConflictError("Approved fields or documents no longer match the signed approval hash.")

        # Verify disk hashes & QA for all approved uploads right before execution
        if drows:
            elig_by_key = {
                (c.document_kind, c.source_record_id): c
                for c in list_eligible_documents(
                    db, settings, job_id=int(srow["job_id"]), application_id=int(srow["application_id"])
                )
            }
            for d in drows:
                cand = elig_by_key.get((str(d["document_kind"]), int(d["source_record_id"])))
                if cand is None or not cand.is_eligible_for_autofill or cand.live_sha256 != str(d["expected_sha256"]):
                    _invalidate_session_approval(
                        conn,
                        session_id=session_id,
                        prev_status="approved",
                        reason=f"Upload file '{d['original_filename']}' failed live SHA-256/QA check.",
                        now=now,
                    )
                    raise ConflictError(
                        f"Upload file '{d['original_filename']}' failed SHA-256 or P7.04 QA check; execution blocked."
                    )

        target_url = _resolve_target_url_for_session(conn, srow, payload.target_url)
        ok_url, reason_url = validate_form_target_url(
            target_url, dns_resolver=dns_resolver, allowed_loopback_origin=allowed_loopback_origin
        )
        if not ok_url:
            raise BadRequestError(reason_url or "Target URL failed HTTPS/SSRF validation.")

        # Consume single-use token atomically BEFORE launching Playwright!
        conn.execute(
            """
            UPDATE autofill_sessions
            SET token_consumed = 1,
                token_consumed_at = ?,
                status = 'filling',
                updated_at = ?
            WHERE id = ?;
            """,
            (now, now, session_id),
        )
        _append_session_event(
            conn,
            session_id=session_id,
            event_type="execution_started",
            from_status="approved",
            to_status="filling",
            actor="user",
            reason="Consumed single-use approval token and initiated isolated autofill.",
            created_at=now,
        )

        drows_by_sfid = {int(d["session_field_id"]): d for d in drows}
        instructions = _build_instructions(vault, conn, session_id, frows, drows_by_sfid)
        expected_schema = str(srow["schema_sha256"])
        # Keep headless in test environment unless running real desktop visible flow
        visible = bool(srow["visible_browser"]) and settings.jobos_env != "test"
        app_id = int(srow["application_id"])

    if autofill_driver is not None:
        exec_res = autofill_driver(
            session_id=session_id,
            target_url=target_url,
            expected_schema_sha256=expected_schema,
            instructions=instructions,
            settings=settings,
            visible_browser=visible,
            dns_resolver=dns_resolver,
            allowed_loopback_origin=allowed_loopback_origin,
        )
    else:
        exec_res = registry.start_and_execute(
            session_id=session_id,
            target_url=target_url,
            expected_schema_sha256=expected_schema,
            instructions=instructions,
            settings=settings,
            visible_browser=visible,
            dns_resolver=dns_resolver,
            allowed_loopback_origin=allowed_loopback_origin,
        )

    end_now = utc_now_iso()
    with db.transaction() as conn:
        _apply_execution_outcomes(conn, session_id=session_id, res=exec_res, now=end_now)
        if exec_res.status == "filled_pending_review":
            _append_application_note_if_safe(
                conn,
                application_id=app_id,
                note_text=(
                    f"P11.02 autofill session #{session_id} populated approved fields and paused at "
                    "'filled_pending_review' for manual inspection & user submission."
                ),
                metadata={"autofill_session_id": session_id, "status": exec_res.status},
                now=end_now,
            )
        final_row = conn.execute("SELECT * FROM autofill_sessions WHERE id = ?;", (session_id,)).fetchone()
        assert final_row is not None
        return _hydrate_session(conn, final_row, registry)


# --- 4. Pause, Resume, Cancel & Startup Recovery ---


def pause_autofill_session(
    db: DatabaseManager,
    session_id: int,
    payload: SessionPauseRequest,
    *,
    registry: AutofillBrowserRegistry = GLOBAL_AUTOFILL_REGISTRY,
) -> AutofillSessionDetailResponse:
    now = utc_now_iso()
    with db.transaction() as conn:
        srow = conn.execute("SELECT * FROM autofill_sessions WHERE id = ?;", (session_id,)).fetchone()
        if srow is None:
            raise NotFoundError(f"Autofill session {session_id} was not found.")
        if srow["status"] in ("cancelled", "expired", "blocked"):
            raise ConflictError(f"Cannot pause session in state '{srow['status']}'.")
        prev_st = str(srow["status"])
        detail = clean_optional_str(payload.reason) or "Paused manually for user inspection/takeover."
        conn.execute(
            """
            UPDATE autofill_sessions
            SET status = 'paused_for_human',
                pause_reason_code = 'manual_takeover',
                pause_reason_detail = ?,
                updated_at = ?
            WHERE id = ?;
            """,
            (detail, now, session_id),
        )
        _append_session_event(
            conn,
            session_id=session_id,
            event_type="session_paused",
            from_status=prev_st,
            to_status="paused_for_human",
            actor="user",
            reason=detail,
            created_at=now,
        )
        upd = conn.execute("SELECT * FROM autofill_sessions WHERE id = ?;", (session_id,)).fetchone()
        assert upd is not None
        return _hydrate_session(conn, upd, registry)


def resume_autofill_session(
    db: DatabaseManager,
    settings: Settings,
    session_id: int,
    payload: SessionResumeRequest,
    *,
    registry: AutofillBrowserRegistry = GLOBAL_AUTOFILL_REGISTRY,
) -> AutofillSessionDetailResponse:
    if not payload.confirm_human_step_completed:
        raise BadRequestError(
            "Confirm `confirm_human_step_completed=true` after completing manual review/takeover in the visible browser."
        )
    now = utc_now_iso()
    vault = WorkspaceVaultManager(settings.jobos_data_dir)
    with db.transaction() as conn:
        srow = conn.execute("SELECT * FROM autofill_sessions WHERE id = ?;", (session_id,)).fetchone()
        if srow is None:
            raise NotFoundError(f"Autofill session {session_id} was not found.")
        if srow["status"] != "paused_for_human":
            raise ConflictError(f"Session must be in 'paused_for_human' state to resume (current='{srow['status']}').")
        frows = conn.execute(
            "SELECT * FROM autofill_session_fields WHERE session_id = ? ORDER BY field_order ASC;",
            (session_id,),
        ).fetchall()
        drows = conn.execute(
            "SELECT * FROM autofill_document_approvals WHERE session_id = ? AND approval_status = 'approved';",
            (session_id,),
        ).fetchall()
        drows_by_sfid = {int(d["session_field_id"]): d for d in drows}
        instructions = _build_instructions(vault, conn, session_id, frows, drows_by_sfid, only_pending=True)
        expected_schema = str(srow["schema_sha256"])

        conn.execute(
            "UPDATE autofill_sessions SET status = 'filling', updated_at = ? WHERE id = ?;",
            (now, session_id),
        )
        _append_session_event(
            conn,
            session_id=session_id,
            event_type="session_resumed",
            from_status="paused_for_human",
            to_status="filling",
            actor="user",
            reason=clean_optional_str(payload.note) or "User resumed remaining approved fields after manual takeover.",
            created_at=now,
        )

    res = registry.resume_and_continue(
        session_id=session_id,
        expected_schema_sha256=expected_schema,
        instructions=instructions,
    )
    end_now = utc_now_iso()
    with db.transaction() as conn:
        _apply_execution_outcomes(conn, session_id=session_id, res=res, now=end_now)
        if res.pause_reason_code == "browser_crashed":
            conn.execute(
                "UPDATE autofill_sessions SET recovery_note = ? WHERE id = ?;",
                (
                    "Browser exited or disconnected during pause; state safely preserved without submission. Review and prepare a new session if needed.",
                    session_id,
                ),
            )
        final_row = conn.execute("SELECT * FROM autofill_sessions WHERE id = ?;", (session_id,)).fetchone()
        assert final_row is not None
        return _hydrate_session(conn, final_row, registry)


def cancel_autofill_session(
    db: DatabaseManager,
    session_id: int,
    payload: SessionCancelRequest,
    *,
    registry: AutofillBrowserRegistry = GLOBAL_AUTOFILL_REGISTRY,
) -> AutofillSessionDetailResponse:
    registry.close_session(session_id)
    now = utc_now_iso()
    with db.transaction() as conn:
        srow = conn.execute("SELECT * FROM autofill_sessions WHERE id = ?;", (session_id,)).fetchone()
        if srow is None:
            raise NotFoundError(f"Autofill session {session_id} was not found.")
        prev_st = str(srow["status"])
        if prev_st == "cancelled":
            return _hydrate_session(conn, srow, registry)
        reason = clean_optional_str(payload.reason) or "Cancelled cleanly by user; isolated browser closed."
        conn.execute(
            """
            UPDATE autofill_sessions
            SET status = 'cancelled',
                approval_token_hash = NULL,
                pause_reason_detail = ?,
                updated_at = ?
            WHERE id = ?;
            """,
            (reason, now, session_id),
        )
        _append_session_event(
            conn,
            session_id=session_id,
            event_type="session_cancelled",
            from_status=prev_st,
            to_status="cancelled",
            actor="user",
            reason=reason,
            created_at=now,
        )
        upd = conn.execute("SELECT * FROM autofill_sessions WHERE id = ?;", (session_id,)).fetchone()
        assert upd is not None
        return _hydrate_session(conn, upd, registry)


def recover_interrupted_sessions_on_startup(db: DatabaseManager) -> list[int]:
    """Recover cleanly if JOB OS restarted while a Playwright autofill session was active."""
    now = utc_now_iso()
    recovered: list[int] = []
    with db.transaction() as conn:
        stale_rows = conn.execute(
            "SELECT id, status FROM autofill_sessions WHERE status = 'filling';"
        ).fetchall()
        for r in stale_rows:
            sid = int(r["id"])
            recovered.append(sid)
            conn.execute(
                """
                UPDATE autofill_sessions
                SET status = 'paused_for_human',
                    pause_reason_code = 'browser_crashed',
                    pause_reason_detail = 'Application restarted while autofill was active; halted cleanly for human inspection.',
                    recovery_note = 'Recovered on backend startup with zero duplicate submission.',
                    updated_at = ?
                WHERE id = ?;
                """,
                (now, sid),
            )
            _append_session_event(
                conn,
                session_id=sid,
                event_type="startup_recovery",
                from_status=str(r["status"]),
                to_status="paused_for_human",
                actor="system",
                reason="Server restarted while autofill was running; recovered into paused_for_human state safely.",
                created_at=now,
            )
    return recovered


# --- 5. Read Workspace & Session ---


def get_autofill_session(
    db: DatabaseManager,
    session_id: int,
    *,
    registry: AutofillBrowserRegistry = GLOBAL_AUTOFILL_REGISTRY,
) -> AutofillSessionDetailResponse:
    with db.transaction() as conn:
        srow = conn.execute("SELECT * FROM autofill_sessions WHERE id = ?;", (session_id,)).fetchone()
        if srow is None:
            raise NotFoundError(f"Autofill session {session_id} was not found.")
        return _hydrate_session(conn, srow, registry)


def get_autofill_workspace(
    db: DatabaseManager,
    settings: Settings,
    *,
    application_id: int,
    registry: AutofillBrowserRegistry = GLOBAL_AUTOFILL_REGISTRY,
) -> AutofillWorkspaceResponse:
    with db.transaction() as conn:
        arow = conn.execute("SELECT * FROM applications WHERE id = ?;", (application_id,)).fetchone()
        if arow is None:
            raise NotFoundError(f"Application {application_id} was not found.")
        job_id = int(arow["job_id"])
        srows = conn.execute(
            "SELECT * FROM autofill_sessions WHERE application_id = ? ORDER BY id DESC LIMIT 20;",
            (application_id,),
        ).fetchall()
        sessions = [_hydrate_session(conn, r, registry) for r in srows]

    docs = list_eligible_documents(db, settings, job_id=job_id, application_id=application_id)
    avail = _browser_availability_resp(settings)
    return AutofillWorkspaceResponse(
        application_id=application_id,
        job_id=job_id,
        job_title=str(arow["job_title_snapshot"]),
        company_name=str(arow["company_name_snapshot"]),
        browser_availability=avail,
        eligible_documents=docs,
        sessions=sessions,
        active_session=sessions[0] if sessions else None,
    )
