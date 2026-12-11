"""P11.03 Human-Controlled Submission Verification, Confirmation ID Capture & Screenshot Proof Service.

Strictly Non-Submit Architecture:
- Never clicks Employer Submit, Apply, Continue, or Next.
- Never replays or retries HTTP submissions.
- Rejects URL-change-only false positives (`submission_status_unknown`).
- Never fabricates Confirmation IDs from URLs or timestamps.
- Requires explicit user preview approval before permanently saving proof screenshots into Vault.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import sqlite3
from typing import Any
from urllib.parse import urlparse

from app.core.config import Settings
from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.core.helpers import clean_optional_str, decode_json_list, utc_now_iso
from app.db import DatabaseManager
from app.schemas.applications import ApplicationEventCreateRequest, ApplicationTransitionRequest
from app.schemas.submission import (
    BrowserVerifyRequest,
    ConfirmationIdUpdateRequest,
    ManualVerificationRequest,
    PreSubmitReviewRequest,
    PreSubmitReviewSummary,
    ProofApprovalRequest,
    SubmissionHandoffRequest,
    SubmissionProofArtifactResponse,
    SubmissionVerificationEventResponse,
    SubmissionVerificationResponse,
    SubmissionWorkspaceResponse,
    VerificationStateChoice,
)
from app.services import applications_service
from app.services.autofill_browser_manager import (
    AutofillBrowserRegistry,
    GLOBAL_AUTOFILL_REGISTRY,
    PostSubmitInspectionResult,
)
from app.services.form_dom_extractor import redact_url_tokens
from app.services.vault import WorkspaceVaultManager, slugify_company_name

_CONF_ID_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:Confirmation|Reference|Application|Receipt|Tracking)\s+(?:ID|Number|No\.?|Code|Ref)\s*[:#\-]?\s*([A-Z0-9][A-Z0-9\-_]{3,31})\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:Confirmation|Reference)\s*#\s*([A-Z0-9][A-Z0-9\-_]{3,31})\b",
        re.IGNORECASE,
    ),
)

_IGNORED_ID_WORDS = frozenset(
    {"submitted", "received", "confirmed", "application", "thank", "status", "unknown", "page", "none"}
)

_CONFIRMATION_PHRASES: tuple[str, ...] = (
    "application received",
    "we have received your application",
    "we've received your application",
    "thank you for applying",
    "thanks for applying",
    "your application has been submitted",
    "application successfully submitted",
    "application submitted successfully",
)

_FAILURE_PHRASES: tuple[str, ...] = (
    "error submitting",
    "submission failed",
    "could not submit",
    "unable to submit",
    "failed to submit application",
)

PROOF_ALLOWED_EXTS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp", ".pdf"})


def extract_confirmation_id(
    text: str,
    *,
    confirmation_selector: str | None = None,
) -> tuple[str | None, str, str | None]:
    """Extract a genuine confirmation ID strictly from visible confirmation text (never URLs/timestamps)."""
    if not text:
        return None, "none", None
    for pat in _CONF_ID_PATTERNS:
        for m in pat.finditer(text):
            cand = m.group(1).strip()
            low = cand.lower()
            if low in _IGNORED_ID_WORDS:
                continue
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", cand):
                continue
            conf = "high" if confirmation_selector else "medium"
            src = f"{confirmation_selector} text" if confirmation_selector else "visible_confirmation_text"
            return cand, conf, src
    return None, "none", None


def classify_submission_outcome(
    insp: PostSubmitInspectionResult,
    *,
    initial_url_redacted: str | None,
) -> tuple[VerificationStateChoice, str | None, str | None, str | None, bool, list[str], list[str], str | None]:
    """Deterministic anti-false-positive verification state classification.

    Never claims 'verified_submitted' from a URL change alone!
    Returns:
      (state, conf_id, conf_confidence, conf_source, employer_detected, signals, warnings, reason)
    """
    signals: list[str] = []
    warnings: list[str] = []

    if insp.browser_lost:
        warnings.append(
            "Do NOT submit again until you manually check the employer portal or confirmation email."
        )
        return (
            "submission_status_unknown",
            None,
            "none",
            None,
            False,
            ["browser_connection_lost"],
            warnings,
            insp.capture_warning or "Browser disconnected or closed after handoff.",
        )

    low_text = (insp.confirmation_text or "").lower()
    if insp.has_error_banner or any(fp in low_text for fp in _FAILURE_PHRASES) or (
        insp.observed_post_status is not None and insp.observed_post_status >= 400
    ):
        signals.append("submission_error_signal")
        if insp.observed_post_status and insp.observed_post_status >= 400:
            signals.append(f"http_post_status_{insp.observed_post_status}")
        return (
            "submission_failed",
            None,
            "none",
            None,
            False,
            signals,
            warnings,
            insp.error_text or f"Submission returned error indicator / HTTP {insp.observed_post_status}.",
        )

    has_phrase = any(p in low_text for p in _CONFIRMATION_PHRASES)
    url_changed = bool(
        initial_url_redacted
        and insp.final_url_redacted
        and insp.final_url_redacted != initial_url_redacted
    )
    if url_changed:
        signals.append("post_submit_url_changed")
    if insp.observed_post_count > 0 and insp.observed_post_status is not None:
        signals.append(f"same_origin_post_http_{insp.observed_post_status}")
    if insp.confirmation_selector:
        signals.append(f"ats_confirmation_dom:{insp.confirmation_selector}")
    if has_phrase:
        signals.append("explicit_confirmation_message")

    conf_id, cid_conf, cid_src = extract_confirmation_id(
        insp.confirmation_text,
        confirmation_selector=insp.confirmation_selector,
    )
    if conf_id:
        signals.append("confirmation_id_extracted")

    if has_phrase and not insp.form_still_active:
        if conf_id or insp.confirmation_selector or (
            insp.observed_post_status is not None and 200 <= insp.observed_post_status < 400
        ):
            return (
                "verified_submitted",
                conf_id,
                cid_conf,
                cid_src,
                True,
                signals,
                warnings,
                None,
            )
        return (
            "likely_submitted",
            conf_id,
            cid_conf,
            cid_src,
            True,
            signals,
            ["Confirmation text appeared without a confirmation ID or ATS selector; inspect receipt screenshot."],
            None,
        )

    if url_changed or (insp.observed_post_count > 0 and insp.observed_post_status and 200 <= insp.observed_post_status < 400):
        warnings.append(
            "URL navigation or server HTTP response occurred WITHOUT an explicit employer confirmation message; do NOT resubmit until verified in portal/email."
        )
        return (
            "submission_status_unknown",
            None,
            "none",
            None,
            False,
            signals,
            warnings,
            "Ambiguous post-submit state: URL/POST signal alone is insufficient proof of acceptance.",
        )

    if insp.form_still_active:
        signals.append("application_form_still_active")
        return (
            "not_submitted",
            None,
            "none",
            None,
            False,
            signals,
            warnings,
            "Original application form is still visible and active with no submission confirmation.",
        )

    warnings.append(
        "No confirmation message or error banner detected; inspect employer portal/email before attempting another submission."
    )
    return (
        "submission_status_unknown",
        None,
        "none",
        None,
        False,
        signals,
        warnings,
        "Page state unclear after user handoff.",
    )


def _append_verification_event(
    conn: sqlite3.Connection,
    *,
    verification_id: int,
    application_id: int,
    event_type: str,
    verification_state: str,
    actor: str = "user",
    notes: str | None = None,
    details: dict[str, Any] | None = None,
    created_at: str | None = None,
) -> None:
    conn.execute(
        """
        INSERT INTO submission_verification_events (
            verification_id, application_id, event_type, verification_state, actor, notes, details_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
        """,
        (
            verification_id,
            application_id,
            event_type,
            verification_state,
            actor,
            clean_optional_str(notes),
            json.dumps(details or {}, ensure_ascii=False),
            created_at or utc_now_iso(),
        ),
    )


def _hydrate_verification(
    conn: sqlite3.Connection, vrow: sqlite3.Row
) -> SubmissionVerificationResponse:
    vid = int(vrow["id"])
    p_rows = conn.execute(
        "SELECT * FROM submission_proof_artifacts WHERE verification_id = ? ORDER BY id DESC;",
        (vid,),
    ).fetchall()
    e_rows = conn.execute(
        "SELECT * FROM submission_verification_events WHERE verification_id = ? ORDER BY id DESC LIMIT 40;",
        (vid,),
    ).fetchall()
    return SubmissionVerificationResponse(
        id=vid,
        application_id=int(vrow["application_id"]),
        job_id=int(vrow["job_id"]),
        autofill_session_id=int(vrow["autofill_session_id"]) if vrow["autofill_session_id"] is not None else None,
        snapshot_id=int(vrow["snapshot_id"]) if vrow["snapshot_id"] is not None else None,
        platform=vrow["platform"],  # type: ignore[arg-type]
        target_origin=vrow["target_origin"],
        confirmation_url_redacted=vrow["confirmation_url_redacted"],
        verification_state=vrow["verification_state"],  # type: ignore[arg-type]
        user_confirmed_submitted=bool(vrow["user_confirmed_submitted"]),
        submission_observed_flag=bool(vrow["submission_observed_flag"]),
        submission_http_status=int(vrow["submission_http_status"]) if vrow["submission_http_status"] is not None else None,
        employer_confirmation_detected=bool(vrow["employer_confirmation_detected"]),
        user_manually_verified=bool(vrow["user_manually_verified"]),
        pre_submit_review_confirmed=bool(vrow["pre_submit_review_confirmed"]),
        pre_submit_summary=json.loads(vrow["pre_submit_summary_json"] or "{}"),
        confirmation_id=vrow["confirmation_id"],
        confirmation_id_status=vrow["confirmation_id_status"],  # type: ignore[arg-type]
        confirmation_id_source=vrow["confirmation_id_source"],
        confirmation_id_confidence=vrow["confirmation_id_confidence"],
        evidence_signals=decode_json_list(vrow["evidence_signals_json"]),
        warnings=decode_json_list(vrow["warnings_json"]),
        failure_or_unknown_reason=vrow["failure_or_unknown_reason"],
        duplicate_override_confirmed=bool(vrow["duplicate_override_confirmed"]),
        duplicate_override_reason=vrow["duplicate_override_reason"],
        application_updated=bool(vrow["application_updated"]),
        created_at=str(vrow["created_at"]),
        updated_at=str(vrow["updated_at"]),
        proofs=[
            SubmissionProofArtifactResponse(
                id=int(p["id"]),
                application_id=int(p["application_id"]),
                verification_id=vid,
                platform=p["platform"],  # type: ignore[arg-type]
                capture_mode=p["capture_mode"],  # type: ignore[arg-type]
                preview_rel_path=p["preview_rel_path"],
                saved_rel_path=p["saved_rel_path"],
                image_url=f"/api/v1/automation/submissions/proofs/{p['id']}/image",
                screenshot_sha256=str(p["screenshot_sha256"]),
                file_size_bytes=int(p["file_size_bytes"]),
                redaction_status=str(p["redaction_status"]),
                user_approved=bool(p["user_approved"]),
                user_rejected=bool(p["user_rejected"]),
                approved_at=p["approved_at"],
                capture_notes=p["capture_notes"],
                captured_at=str(p["captured_at"]),
                created_at=str(p["created_at"]),
            )
            for p in p_rows
        ],
        events=[
            SubmissionVerificationEventResponse(
                id=int(e["id"]),
                verification_id=vid,
                application_id=int(e["application_id"]),
                event_type=str(e["event_type"]),
                verification_state=e["verification_state"],  # type: ignore[arg-type]
                actor=str(e["actor"]),
                notes=e["notes"],
                details=json.loads(e["details_json"] or "{}"),
                created_at=str(e["created_at"]),
            )
            for e in e_rows
        ],
    )


def _check_duplicate_submission(
    conn: sqlite3.Connection,
    *,
    application_id: int,
    job_id: int,
    current_status: str,
    allow_override: bool,
    override_reason: str | None,
) -> tuple[bool, VerificationStateChoice | None, str | None]:
    existing = conn.execute(
        """
        SELECT id, verification_state, application_id, created_at
        FROM submission_verifications
        WHERE (application_id = ? OR job_id = ?)
          AND verification_state IN ('verified_submitted', 'likely_submitted')
        ORDER BY id DESC LIMIT 1;
        """,
        (application_id, job_id),
    ).fetchone()
    unknown_prev = conn.execute(
        """
        SELECT id, verification_state
        FROM submission_verifications
        WHERE (application_id = ? OR job_id = ?)
          AND verification_state = 'submission_status_unknown'
        ORDER BY id DESC LIMIT 1;
        """,
        (application_id, job_id),
    ).fetchone()

    post_apply_states = {
        "applied",
        "assessment",
        "recruiter_screening",
        "technical_interview",
        "hr_interview",
        "final_round",
        "offer",
    }
    dup_detected = bool(existing is not None or current_status in post_apply_states)
    dup_state: VerificationStateChoice | None = (
        existing["verification_state"] if existing is not None else None
    )
    warn_msg: str | None = None
    if dup_detected:
        warn_msg = (
            f"Duplicate submission guard: verification #{existing['id'] if existing else 'N/A'} "
            f"(state={dup_state or current_status}) already exists for this job/application."
        )
        if not allow_override or not override_reason or len(override_reason.strip()) < 5:
            raise ConflictError(
                warn_msg + " Pass allow_duplicate_override=true with a clear reason (>= 5 chars) to proceed.",
                details={"existing_verification_state": dup_state, "current_status": current_status},
            )
    elif unknown_prev is not None:
        warn_msg = (
            f"Prior verification #{unknown_prev['id']} ended in 'submission_status_unknown'. "
            "Check employer portal/confirmation email before submitting again."
        )
    return dup_detected, dup_state, warn_msg


def _build_pre_submit_summary(
    conn: sqlite3.Connection,
    *,
    arow: sqlite3.Row,
    srow: sqlite3.Row | None,
    dup_detected: bool,
    dup_state: VerificationStateChoice | None,
    dup_warning: str | None,
) -> PreSubmitReviewSummary:
    app_id = int(arow["id"])
    job_id = int(arow["job_id"])
    plat = str(srow["platform"]) if srow is not None else "unknown"
    t_url_red = str(srow["target_url_redacted"]) if srow is not None else (
        redact_url_tokens(str(arow["application_url"]))[1] if arow["application_url"] else None
    )

    approved_docs: list[dict[str, Any]] = []
    populated_fields: list[dict[str, Any]] = []
    manual_fields: list[dict[str, Any]] = []
    legal_fields: list[dict[str, Any]] = []
    warnings: list[str] = list(decode_json_list(srow["warnings_json"])) if srow is not None else []
    if dup_warning:
        warnings.insert(0, dup_warning)

    if srow is not None:
        sid = int(srow["id"])
        for d in conn.execute(
            "SELECT * FROM autofill_document_approvals WHERE session_id = ? AND approval_status = 'approved';",
            (sid,),
        ).fetchall():
            approved_docs.append(
                {
                    "filename": str(d["original_filename"]),
                    "version": d["version_label"] or d["document_kind"],
                    "sha256_prefix": str(d["expected_sha256"])[:12],
                    "p704_qa_status": d["p704_qa_status"],
                    "upload_status": d["upload_status"],
                }
            )
        for f in conn.execute(
            "SELECT * FROM autofill_session_fields WHERE session_id = ? ORDER BY field_order ASC;",
            (sid,),
        ).fetchall():
            entry = {
                "label": str(f["label"]),
                "required_status": str(f["required_status"]),
                "execution_status": str(f["execution_status"]),
                "source_label": f["source_label"],
            }
            if f["execution_status"] in ("filled", "uploaded"):
                populated_fields.append(entry)
            elif bool(f["is_sensitive_or_legal"]) or f["canonical_field_type"] in (
                "legal_declaration",
                "consent_terms",
                "electronic_signature",
                "work_authorization",
                "sponsorship",
                "demographic_eeoc",
            ):
                legal_fields.append(entry)
            else:
                manual_fields.append(entry)

    return PreSubmitReviewSummary(
        application_id=app_id,
        job_id=job_id,
        job_title=str(arow["job_title_snapshot"]),
        company_name=str(arow["company_name_snapshot"]),
        platform=plat,  # type: ignore[arg-type]
        target_url_redacted=t_url_red,
        autofill_session_id=int(srow["id"]) if srow is not None else None,
        approved_documents=approved_docs,
        populated_fields=populated_fields,
        manual_or_left_fields=manual_fields,
        legal_or_sensitive_fields=legal_fields,
        warnings=warnings,
        duplicate_detected=dup_detected,
        existing_verification_state=dup_state,
        existing_application_status=str(arow["current_status"]),
        duplicate_warning=dup_warning,
    )


def _sync_application_applied_safely(
    db: DatabaseManager,
    *,
    application_id: int,
    verification_id: int,
    verification_state: VerificationStateChoice,
    confirmation_id: str | None,
    resume_ref: str | None,
    now: str,
) -> bool:
    """Update applications ONLY when submission is confirmed/verified and state graph allows 'applied'."""
    if verification_state not in ("verified_submitted", "likely_submitted"):
        return False

    detail = applications_service.get_application_detail(db, application_id)
    meta = {
        "verification_id": verification_id,
        "verification_state": verification_state,
        "confirmation_id": confirmation_id,
        "resume_version_ref": resume_ref,
    }
    if detail.current_status == "applied":
        applications_service.append_application_event(
            db,
            application_id,
            ApplicationEventCreateRequest(
                event_type="metadata_update",
                notes=f"P11.03 submission verified (#{verification_id}, state={verification_state}).",
                actor="user",
                metadata=meta,
            ),
        )
        return True

    if "applied" in detail.allowed_transitions:
        applications_service.transition_application_state(
            db,
            application_id,
            ApplicationTransitionRequest(
                to_status="applied",
                application_date=now[:10],
                notes=f"Human submission verified via P11.03 (#{verification_id}, state={verification_state}).",
                actor="user",
                metadata=meta,
            ),
        )
        return True
    return False


# --- Public Service Endpoints ---


def preview_pre_submit_review(
    db: DatabaseManager,
    payload: PreSubmitReviewRequest,
) -> PreSubmitReviewSummary:
    with db.connection() as conn:
        arow = conn.execute("SELECT * FROM applications WHERE id = ?;", (payload.application_id,)).fetchone()
        if arow is None:
            raise NotFoundError(f"Application {payload.application_id} was not found.")
        srow = (
            conn.execute("SELECT * FROM autofill_sessions WHERE id = ?;", (payload.autofill_session_id,)).fetchone()
            if payload.autofill_session_id is not None
            else conn.execute(
                "SELECT * FROM autofill_sessions WHERE application_id = ? ORDER BY id DESC LIMIT 1;",
                (payload.application_id,),
            ).fetchone()
        )
        dup, dup_st, dup_w = _check_duplicate_submission(
            conn,
            application_id=payload.application_id,
            job_id=int(arow["job_id"]),
            current_status=str(arow["current_status"]),
            allow_override=payload.allow_duplicate_override,
            override_reason=payload.duplicate_override_reason,
        )
        return _build_pre_submit_summary(
            conn, arow=arow, srow=srow, dup_detected=dup, dup_state=dup_st, dup_warning=dup_w
        )


def authorize_manual_submission_handoff(
    db: DatabaseManager,
    payload: SubmissionHandoffRequest,
    *,
    registry: AutofillBrowserRegistry = GLOBAL_AUTOFILL_REGISTRY,
) -> SubmissionVerificationResponse:
    """Confirm pre-submission review, hand off to visible browser, and optionally arm ONE ATS-origin POST observer."""
    if not payload.confirm_application_reviewed:
        raise BadRequestError(
            "Explicit pre-submission review confirmation (`confirm_application_reviewed=true`) is required."
        )
    now = utc_now_iso()
    with db.transaction() as conn:
        arow = conn.execute("SELECT * FROM applications WHERE id = ?;", (payload.application_id,)).fetchone()
        if arow is None:
            raise NotFoundError(f"Application {payload.application_id} was not found.")
        job_id = int(arow["job_id"])
        srow = (
            conn.execute("SELECT * FROM autofill_sessions WHERE id = ?;", (payload.autofill_session_id,)).fetchone()
            if payload.autofill_session_id is not None
            else conn.execute(
                "SELECT * FROM autofill_sessions WHERE application_id = ? ORDER BY id DESC LIMIT 1;",
                (payload.application_id,),
            ).fetchone()
        )
        dup, dup_st, dup_w = _check_duplicate_submission(
            conn,
            application_id=payload.application_id,
            job_id=job_id,
            current_status=str(arow["current_status"]),
            allow_override=payload.allow_duplicate_override,
            override_reason=payload.duplicate_override_reason,
        )
        summary = _build_pre_submit_summary(
            conn, arow=arow, srow=srow, dup_detected=dup, dup_state=dup_st, dup_warning=dup_w
        )
        plat = summary.platform
        target_orig = str(srow["target_origin"]) if srow is not None else None
        snap_id = int(srow["snapshot_id"]) if srow is not None else None
        sid = int(srow["id"]) if srow is not None else None

        obs_armed = False
        if payload.authorize_post_observation and sid is not None and target_orig:
            obs_armed = registry.arm_single_submission_observation(
                session_id=sid,
                allowed_origin=target_orig,
                allowed_path=payload.allowed_form_action_path,
            )

        cur = conn.execute(
            """
            INSERT INTO submission_verifications (
                application_id, job_id, autofill_session_id, snapshot_id, platform, target_origin,
                verification_state, pre_submit_review_confirmed, pre_submit_summary_json,
                warnings_json, duplicate_override_confirmed, duplicate_override_reason,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'not_submitted', 1, ?, ?, ?, ?, ?, ?);
            """,
            (
                payload.application_id,
                job_id,
                sid,
                snap_id,
                plat,
                target_orig,
                json.dumps(summary.model_dump(), ensure_ascii=False),
                json.dumps(summary.warnings, ensure_ascii=False),
                1 if payload.allow_duplicate_override else 0,
                payload.duplicate_override_reason,
                now,
                now,
            ),
        )
        vid = int(cur.lastrowid)
        _append_verification_event(
            conn,
            verification_id=vid,
            application_id=payload.application_id,
            event_type="pre_submit_handoff_authorized",
            verification_state="not_submitted",
            actor="user",
            notes=(
                "Candidate confirmed pre-submission review and handed off to manual submission in visible browser"
                + (" (single-POST observation armed cleanly without body logging)." if obs_armed else " (manual verification mode).")
            ),
            details={"observation_armed": obs_armed, "autofill_session_id": sid},
            created_at=now,
        )
        vrow = conn.execute("SELECT * FROM submission_verifications WHERE id = ?;", (vid,)).fetchone()
        assert vrow is not None
        return _hydrate_verification(conn, vrow)


def verify_browser_submission(
    db: DatabaseManager,
    settings: Settings,
    verification_id: int,
    payload: BrowserVerifyRequest,
    *,
    registry: AutofillBrowserRegistry = GLOBAL_AUTOFILL_REGISTRY,
    browser_inspector: Any = None,
) -> SubmissionVerificationResponse:
    """Inspect current Playwright page post-Submit, extract ID cleanly, stage preview PNG, and classify state."""
    vault = WorkspaceVaultManager(settings.jobos_data_dir)
    now = utc_now_iso()

    with db.connection() as conn:
        vrow = conn.execute("SELECT * FROM submission_verifications WHERE id = ?;", (verification_id,)).fetchone()
        if vrow is None:
            raise NotFoundError(f"Submission verification #{verification_id} was not found.")
        sid = int(vrow["autofill_session_id"]) if vrow["autofill_session_id"] is not None else None
        app_id = int(vrow["application_id"])
        srow = (
            conn.execute("SELECT * FROM autofill_sessions WHERE id = ?;", (sid,)).fetchone()
            if sid is not None
            else None
        )
        init_red = str(srow["target_url_redacted"]) if srow is not None else None

    preview_rel: str | None = None
    preview_abs: Path | None = None
    if payload.capture_screenshot_preview:
        staging_dir = f"Applications/Application_History/app_{app_id}_proofs"
        vault.ensure_dir(staging_dir)
        fname = f"preview_v{verification_id}_{now[:19].replace(':', '').replace('-', '')}.png"
        preview_rel = f"{staging_dir}/{fname}"
        preview_abs = vault.resolve_safe_path(preview_rel)

    if browser_inspector is not None:
        insp: PostSubmitInspectionResult = browser_inspector(
            session_id=sid, preview_abs_path=preview_abs
        )
    elif sid is not None:
        insp = registry.inspect_post_submit_and_capture_proof(
            session_id=sid, preview_abs_path=preview_abs
        )
    else:
        insp = PostSubmitInspectionResult(
            browser_live=False,
            browser_lost=True,
            capture_warning="No active Playwright session attached; use manual confirmation fallback cleanly.",
        )

    (
        new_state,
        conf_id,
        cid_conf,
        cid_src,
        emp_detected,
        signals,
        warnings,
        reason,
    ) = classify_submission_outcome(insp, initial_url_redacted=init_red)

    if insp.capture_warning and insp.capture_warning not in warnings:
        warnings.append(insp.capture_warning)

    cid_status = "detected" if conf_id else "not_detected"
    obs_flag = bool(insp.observed_post_count > 0)

    with db.transaction() as conn:
        conn.execute(
            """
            UPDATE submission_verifications
            SET verification_state = ?,
                user_confirmed_submitted = ?,
                submission_observed_flag = ?,
                submission_http_status = ?,
                employer_confirmation_detected = ?,
                confirmation_url_redacted = ?,
                confirmation_id = ?,
                confirmation_id_status = ?,
                confirmation_id_source = ?,
                confirmation_id_confidence = ?,
                evidence_signals_json = ?,
                warnings_json = ?,
                failure_or_unknown_reason = ?,
                updated_at = ?
            WHERE id = ?;
            """,
            (
                new_state,
                1 if payload.user_confirmed_submitted else int(vrow["user_confirmed_submitted"]),
                1 if obs_flag else 0,
                insp.observed_post_status,
                1 if emp_detected else 0,
                insp.final_url_redacted,
                conf_id,
                cid_status,
                cid_src,
                cid_conf,
                json.dumps(signals, ensure_ascii=False),
                json.dumps(warnings, ensure_ascii=False),
                reason,
                now,
                verification_id,
            ),
        )

        # Stage screenshot preview if captured & non-empty (NEVER permanently saved without user approval!)
        if (
            preview_abs is not None
            and preview_rel is not None
            and preview_abs.is_file()
            and insp.screenshot_sha256
            and (insp.screenshot_size_bytes or 0) > 0
            and new_state in ("verified_submitted", "likely_submitted", "submission_status_unknown")
        ):
            conn.execute(
                """
                INSERT INTO submission_proof_artifacts (
                    application_id, verification_id, platform, capture_mode,
                    preview_rel_path, saved_rel_path, screenshot_sha256, file_size_bytes,
                    redaction_status, user_approved, user_rejected, capture_notes, captured_at, created_at
                ) VALUES (?, ?, ?, ?, ?, NULL, ?, ?, ?, 0, 0, ?, ?, ?);
                """,
                (
                    app_id,
                    verification_id,
                    str(vrow["platform"]),
                    insp.capture_mode or "targeted_region",
                    preview_rel,
                    insp.screenshot_sha256,
                    int(insp.screenshot_size_bytes or 0),
                    insp.redaction_status or "pii_minimized_region",
                    "Pending explicit user preview approval before permanent Vault archival.",
                    now,
                    now,
                ),
            )
        elif preview_abs is not None and preview_rel is not None and preview_abs.is_file():
            # Clean up uncaptured/not_submitted staging image immediately
            vault.delete_file(preview_rel)

        _append_verification_event(
            conn,
            verification_id=verification_id,
            application_id=app_id,
            event_type="browser_verification_completed",
            verification_state=new_state,
            actor="user",
            notes=reason or f"Browser inspection classified submission as '{new_state}'.",
            details={
                "observed_post": obs_flag,
                "http_status": insp.observed_post_status,
                "employer_confirmation": emp_detected,
                "confirmation_id_status": cid_status,
                "signals": signals,
            },
            created_at=now,
        )

    app_updated = False
    if payload.update_application_lifecycle and payload.user_confirmed_submitted:
        app_updated = _sync_application_applied_safely(
            db,
            application_id=app_id,
            verification_id=verification_id,
            verification_state=new_state,
            confirmation_id=conf_id,
            resume_ref=None,
            now=now,
        )
        if app_updated:
            with db.transaction() as conn:
                conn.execute(
                    "UPDATE submission_verifications SET application_updated = 1, updated_at = ? WHERE id = ?;",
                    (now, verification_id),
                )

    with db.connection() as conn:
        upd = conn.execute("SELECT * FROM submission_verifications WHERE id = ?;", (verification_id,)).fetchone()
        assert upd is not None
        return _hydrate_verification(conn, upd)


def record_manual_submission_outcome(
    db: DatabaseManager,
    verification_id: int,
    payload: ManualVerificationRequest,
) -> SubmissionVerificationResponse:
    """Explicit manual verification fallback (separate 'user_manually_verified' provenance)."""
    now = utc_now_iso()
    conf_url_red = redact_url_tokens(payload.confirmation_url)[1] if payload.confirmation_url else None
    with db.transaction() as conn:
        vrow = conn.execute("SELECT * FROM submission_verifications WHERE id = ?;", (verification_id,)).fetchone()
        if vrow is None:
            raise NotFoundError(f"Submission verification #{verification_id} was not found.")
        app_id = int(vrow["application_id"])

        signals = list(decode_json_list(vrow["evidence_signals_json"]))
        if "user_manually_verified" not in signals:
            signals.append("user_manually_verified")

        cid = payload.confirmation_id or vrow["confirmation_id"]
        cid_status = "user_entered" if payload.confirmation_id else str(vrow["confirmation_id_status"])
        cid_src = "user_entered" if payload.confirmation_id else vrow["confirmation_id_source"]
        cid_conf = "medium" if payload.confirmation_id else vrow["confirmation_id_confidence"]

        conn.execute(
            """
            UPDATE submission_verifications
            SET verification_state = ?,
                user_confirmed_submitted = ?,
                user_manually_verified = 1,
                confirmation_url_redacted = COALESCE(?, confirmation_url_redacted),
                confirmation_id = ?,
                confirmation_id_status = ?,
                confirmation_id_source = ?,
                confirmation_id_confidence = ?,
                evidence_signals_json = ?,
                failure_or_unknown_reason = CASE WHEN ? IN ('submission_failed', 'submission_status_unknown', 'not_submitted') THEN ? ELSE NULL END,
                updated_at = ?
            WHERE id = ?;
            """,
            (
                payload.verification_state,
                1 if payload.user_confirmed_submitted else int(vrow["user_confirmed_submitted"]),
                conf_url_red,
                cid,
                cid_status,
                cid_src,
                cid_conf,
                json.dumps(signals, ensure_ascii=False),
                payload.verification_state,
                payload.notes,
                now,
                verification_id,
            ),
        )
        _append_verification_event(
            conn,
            verification_id=verification_id,
            application_id=app_id,
            event_type="manual_outcome_recorded",
            verification_state=payload.verification_state,
            actor="user",
            notes=payload.notes or f"User manually recorded outcome '{payload.verification_state}'.",
            details={"confirmation_id_status": cid_status},
            created_at=now,
        )

    if payload.update_application_lifecycle and payload.user_confirmed_submitted:
        updated_app = _sync_application_applied_safely(
            db,
            application_id=app_id,
            verification_id=verification_id,
            verification_state=payload.verification_state,
            confirmation_id=cid,
            resume_ref=None,
            now=now,
        )
        if updated_app:
            with db.transaction() as conn:
                conn.execute(
                    "UPDATE submission_verifications SET application_updated = 1, updated_at = ? WHERE id = ?;",
                    (now, verification_id),
                )

    with db.connection() as conn:
        upd = conn.execute("SELECT * FROM submission_verifications WHERE id = ?;", (verification_id,)).fetchone()
        assert upd is not None
        return _hydrate_verification(conn, upd)


def update_confirmation_id_manually(
    db: DatabaseManager,
    verification_id: int,
    payload: ConfirmationIdUpdateRequest,
) -> SubmissionVerificationResponse:
    now = utc_now_iso()
    with db.transaction() as conn:
        vrow = conn.execute("SELECT * FROM submission_verifications WHERE id = ?;", (verification_id,)).fetchone()
        if vrow is None:
            raise NotFoundError(f"Submission verification #{verification_id} was not found.")
        conn.execute(
            """
            UPDATE submission_verifications
            SET confirmation_id = ?,
                confirmation_id_status = 'user_entered',
                confirmation_id_source = 'user_entered',
                confirmation_id_confidence = 'medium',
                updated_at = ?
            WHERE id = ?;
            """,
            (payload.confirmation_id, now, verification_id),
        )
        _append_verification_event(
            conn,
            verification_id=verification_id,
            application_id=int(vrow["application_id"]),
            event_type="confirmation_id_entered",
            verification_state=str(vrow["verification_state"]),
            actor="user",
            notes=payload.note or "Candidate entered confirmation ID manually from portal/email.",
            details={"confirmation_id_status": "user_entered"},
            created_at=now,
        )
        upd = conn.execute("SELECT * FROM submission_verifications WHERE id = ?;", (verification_id,)).fetchone()
        assert upd is not None
        return _hydrate_verification(conn, upd)


def review_screenshot_proof(
    db: DatabaseManager,
    settings: Settings,
    proof_id: int,
    payload: ProofApprovalRequest,
) -> SubmissionVerificationResponse:
    """Explicit user approval saves preview cleanly into final Vault path; rejection deletes preview cleanly."""
    vault = WorkspaceVaultManager(settings.jobos_data_dir)
    now = utc_now_iso()

    with db.transaction() as conn:
        prow = conn.execute("SELECT * FROM submission_proof_artifacts WHERE id = ?;", (proof_id,)).fetchone()
        if prow is None:
            raise NotFoundError(f"Screenshot proof #{proof_id} was not found.")
        vid = int(prow["verification_id"])
        app_id = int(prow["application_id"])
        vrow = conn.execute("SELECT * FROM submission_verifications WHERE id = ?;", (vid,)).fetchone()
        assert vrow is not None

        if not payload.approve:
            if prow["preview_rel_path"]:
                try:
                    vault.delete_file(str(prow["preview_rel_path"]))
                except NotFoundError:
                    pass
            conn.execute(
                """
                UPDATE submission_proof_artifacts
                SET user_rejected = 1,
                    user_approved = 0,
                    preview_rel_path = NULL,
                    capture_notes = ?
                WHERE id = ?;
                """,
                (payload.note or "Rejected by user during screenshot preview; staging file removed.", proof_id),
            )
            _append_verification_event(
                conn,
                verification_id=vid,
                application_id=app_id,
                event_type="proof_rejected",
                verification_state=str(vrow["verification_state"]),
                actor="user",
                notes=payload.note or "Rejected screenshot preview and deleted temporary image.",
                details={"proof_id": proof_id},
                created_at=now,
            )
        else:
            prev_rel = str(prow["preview_rel_path"] or prow["saved_rel_path"] or "")
            src_path = vault.resolve_safe_path(prev_rel)
            if not src_path.is_file():
                raise NotFoundError("Staging proof screenshot no longer exists on disk.")
            data = src_path.read_bytes()
            live_sha = hashlib.sha256(data).hexdigest()
            if live_sha != str(prow["screenshot_sha256"]):
                raise ConflictError("Screenshot proof SHA-256 mismatch detected; approval aborted.")

            # Archive cleanly in Company 07_Application workspace if linked, else Applications/Application_History/
            arow = conn.execute(
                "SELECT company_name_snapshot FROM applications WHERE id = ?;", (app_id,)
            ).fetchone()
            comp_name = str(arow["company_name_snapshot"]) if arow else ""
            dest_dir = f"Applications/Application_History/app_{app_id}_proofs"
            if comp_name:
                try:
                    slug = slugify_company_name(comp_name)
                    vault.ensure_dir(f"Companies/{slug}/07_Application")
                    dest_dir = f"Companies/{slug}/07_Application"
                except Exception:
                    pass
            ext = src_path.suffix.lower() or ".png"
            final_name = f"proof_app{app_id}_v{vid}_p{proof_id}{ext}"
            final_path = vault.write_file_bytes(
                dest_dir, final_name, data, allowed_extensions=PROOF_ALLOWED_EXTS
            )
            saved_rel = final_path.relative_to(vault.root_dir).as_posix()
            if prow["preview_rel_path"] and prow["preview_rel_path"] != saved_rel:
                try:
                    vault.delete_file(str(prow["preview_rel_path"]))
                except NotFoundError:
                    pass

            conn.execute(
                """
                UPDATE submission_proof_artifacts
                SET user_approved = 1,
                    user_rejected = 0,
                    preview_rel_path = NULL,
                    saved_rel_path = ?,
                    approved_at = ?,
                    capture_notes = ?
                WHERE id = ?;
                """,
                (saved_rel, now, payload.note or "Approved & archived cleanly in Vault.", proof_id),
            )
            _append_verification_event(
                conn,
                verification_id=vid,
                application_id=app_id,
                event_type="proof_approved_saved",
                verification_state=str(vrow["verification_state"]),
                actor="user",
                notes=payload.note or f"Approved screenshot proof archived at {saved_rel}.",
                details={"proof_id": proof_id, "sha256": live_sha},
                created_at=now,
            )

        upd = conn.execute("SELECT * FROM submission_verifications WHERE id = ?;", (vid,)).fetchone()
        assert upd is not None
        return _hydrate_verification(conn, upd)


def save_manual_uploaded_proof(
    db: DatabaseManager,
    settings: Settings,
    verification_id: int,
    *,
    filename: str,
    content: bytes,
    note: str | None = None,
) -> SubmissionVerificationResponse:
    """Allow manual upload of a reviewed receipt image/PDF when targeted capture is unavailable."""
    if not content:
        raise BadRequestError("Uploaded proof file is empty.")
    vault = WorkspaceVaultManager(settings.jobos_data_dir)
    now = utc_now_iso()
    sha = hashlib.sha256(content).hexdigest()

    with db.transaction() as conn:
        vrow = conn.execute("SELECT * FROM submission_verifications WHERE id = ?;", (verification_id,)).fetchone()
        if vrow is None:
            raise NotFoundError(f"Submission verification #{verification_id} was not found.")
        app_id = int(vrow["application_id"])
        staging_dir = f"Applications/Application_History/app_{app_id}_proofs"
        arow = conn.execute("SELECT company_name_snapshot FROM applications WHERE id = ?;", (app_id,)).fetchone()
        if arow and arow["company_name_snapshot"]:
            try:
                slug = slugify_company_name(str(arow["company_name_snapshot"]))
                vault.ensure_dir(f"Companies/{slug}/07_Application")
                staging_dir = f"Companies/{slug}/07_Application"
            except Exception:
                pass
        written = vault.write_file_bytes(
            staging_dir,
            filename,
            content,
            allowed_extensions=PROOF_ALLOWED_EXTS,
        )
        saved_rel = written.relative_to(vault.root_dir).as_posix()
        conn.execute(
            """
            INSERT INTO submission_proof_artifacts (
                application_id, verification_id, platform, capture_mode,
                preview_rel_path, saved_rel_path, screenshot_sha256, file_size_bytes,
                redaction_status, user_approved, user_rejected, approved_at, capture_notes, captured_at, created_at
            ) VALUES (?, ?, ?, 'user_uploaded_manual', NULL, ?, ?, ?, 'user_provided', 1, 0, ?, ?, ?, ?);
            """,
            (
                app_id,
                verification_id,
                str(vrow["platform"]),
                saved_rel,
                sha,
                len(content),
                now,
                clean_optional_str(note) or "Manually uploaded & reviewed proof.",
                now,
                now,
            ),
        )
        _append_verification_event(
            conn,
            verification_id=verification_id,
            application_id=app_id,
            event_type="manual_proof_uploaded",
            verification_state=str(vrow["verification_state"]),
            actor="user",
            notes=clean_optional_str(note) or f"Saved manual proof {saved_rel}.",
            details={"sha256": sha},
            created_at=now,
        )
        upd = conn.execute("SELECT * FROM submission_verifications WHERE id = ?;", (verification_id,)).fetchone()
        assert upd is not None
        return _hydrate_verification(conn, upd)


def get_proof_image_bytes(
    db: DatabaseManager, settings: Settings, proof_id: int
) -> tuple[bytes, str]:
    vault = WorkspaceVaultManager(settings.jobos_data_dir)
    with db.connection() as conn:
        prow = conn.execute("SELECT * FROM submission_proof_artifacts WHERE id = ?;", (proof_id,)).fetchone()
        if prow is None:
            raise NotFoundError(f"Proof artifact #{proof_id} not found.")
        rel = str(prow["saved_rel_path"] or prow["preview_rel_path"] or "")
        if not rel:
            raise NotFoundError("Proof image has been removed or was not saved.")
    fp = vault.resolve_safe_path(rel)
    if not fp.is_file():
        raise NotFoundError("Proof image file not found on disk.")
    ext = fp.suffix.lower()
    mime = (
        "image/png"
        if ext == ".png"
        else "image/jpeg"
        if ext in (".jpg", ".jpeg")
        else "image/webp"
        if ext == ".webp"
        else "application/pdf"
    )
    return fp.read_bytes(), mime


def get_submission_workspace(
    db: DatabaseManager,
    *,
    application_id: int,
    registry: AutofillBrowserRegistry = GLOBAL_AUTOFILL_REGISTRY,
) -> SubmissionWorkspaceResponse:
    with db.connection() as conn:
        arow = conn.execute("SELECT * FROM applications WHERE id = ?;", (application_id,)).fetchone()
        if arow is None:
            raise NotFoundError(f"Application {application_id} was not found.")
        job_id = int(arow["job_id"])
        vrows = conn.execute(
            "SELECT * FROM submission_verifications WHERE application_id = ? ORDER BY id DESC LIMIT 20;",
            (application_id,),
        ).fetchall()
        verifications = [_hydrate_verification(conn, r) for r in vrows]

        latest_sess = conn.execute(
            "SELECT id FROM autofill_sessions WHERE application_id = ? ORDER BY id DESC LIMIT 1;",
            (application_id,),
        ).fetchone()
        live_sess = bool(latest_sess is not None and registry.is_live(int(latest_sess["id"])))

        dup_sub = conn.execute(
            """
            SELECT 1 FROM submission_verifications
            WHERE (application_id = ? OR job_id = ?) AND verification_state IN ('verified_submitted', 'likely_submitted')
            LIMIT 1;
            """,
            (application_id, job_id),
        ).fetchone() is not None
        unk_sub = conn.execute(
            """
            SELECT 1 FROM submission_verifications
            WHERE (application_id = ? OR job_id = ?) AND verification_state = 'submission_status_unknown'
            LIMIT 1;
            """,
            (application_id, job_id),
        ).fetchone() is not None

        retry_warn = None
        if dup_sub:
            retry_warn = "Verified or likely submission already recorded for this job/application; duplicate attempts are blocked without explicit override."
        elif unk_sub:
            retry_warn = "Unknown submission state recorded: do NOT submit again until you verify the employer portal or confirmation email."

    return SubmissionWorkspaceResponse(
        application_id=application_id,
        job_id=job_id,
        current_application_status=str(arow["current_status"]),
        browser_live_for_active_session=live_sess,
        duplicate_submitted_exists=dup_sub,
        unknown_submission_exists=unk_sub,
        retry_block_warning=retry_warn,
        verifications=verifications,
        latest_verification=verifications[0] if verifications else None,
    )
