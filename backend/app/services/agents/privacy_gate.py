"""Real Data Classification, Candidate-Aware PII Redaction & Single-Use Approval Gate (Part 8)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import re
import secrets
import sqlite3
from typing import Any

from app.core.config import Settings
from app.core.exceptions import ConflictError, JobOSError, NotFoundError
from app.core.helpers import decode_json_list, utc_now_iso
from app.db import DatabaseManager
from app.schemas.agents import (
    ApprovalRequestSummary,
    DataClassification,
    PrivacyDetectionItem,
    PrivacyGateStatus,
    PrivacyPolicyRuleResponse,
    PrivacyPreviewResponse,
    ProviderId,
)

# --- 1. Strict Pattern Libraries ---

_SECRET_DETECTORS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("gemini_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b")),
    ("github_token", re.compile(r"\b(?:ghp|github_pat|gho|ghu|ghs)_[A-Za-z0-9_]{10,}\b")),
    ("api_secret_prefix", re.compile(r"\b(?:sk|rk|pk)_(?:live|test)?_[0-9A-Za-z]{12,}\b|\bsk-[0-9A-Za-z]{16,}\b")),
    ("bearer_token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{12,}\b")),
    ("pem_private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("env_credential_assignment", re.compile(r"(?im)\b[A-Z][A-Z0-9_]*(?:API_KEY|SECRET|TOKEN|PASSWORD|PASS|COOKIE)\s*=\s*[^\s]{6,}")),
    ("url_with_credentials", re.compile(r"https?://[^/\s:@]+:[^/\s@]+@[^\s]+")),
)

_SECRET_KEYS = frozenset(
    {
        "api_key",
        "apikey",
        "gemini_api_key",
        "github_token",
        "token",
        "access_token",
        "refresh_token",
        "secret",
        "client_secret",
        "password",
        "private_key",
        "cookie",
        "session_cookie",
        "authorization",
    }
)

_CONFIDENTIAL_KEYS = frozenset(
    {
        "resume",
        "resume_text",
        "tex_content",
        "cover_letter",
        "private_code",
        "source_code",
        "recruiter_notes",
        "recruiter_messages",
        "interview_notes",
        "contact_private_notes",
        "outreach_private_notes",
        "application_history",
        "salary_expectation",
    }
)

_PERSONAL_REDACT_KEYS = frozenset(
    {
        "email",
        "contact_email",
        "recipient_email",
        "phone",
        "mobile",
        "contact_number",
        "cgpa",
        "gpa",
        "score_value",
        "address",
        "street",
        "pincode",
        "postal_code",
        "roll_number",
        "student_id",
    }
)

_PERSONAL_GENERALIZE_KEYS: dict[str, str] = {
    "full_name": "Candidate A",
    "candidate_name": "Candidate A",
    "name": "Candidate A",
    "contact_name": "Recipient A",
    "recipient_name": "Recipient A",
    "university": "[GENERALIZED]",
    "college": "[GENERALIZED]",
    "institution": "[GENERALIZED]",
    "degree": "[GENERALIZED]",
    "branch": "[GENERALIZED]",
    "location": "[GENERALIZED_REGION]",
    "current_city": "[GENERALIZED_REGION]",
}

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?:\+91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}|\+\d{1,3}[\s.-]?\d{3,4}[\s.-]?\d{4,8}")
_CGPA_RE = re.compile(r"(?i)\b(?:cgpa|gpa|grade\s+point)\s*[:=\-]?\s*\d(?:\.\d{1,2})?(?:\s*/\s*(?:10(?:\.0)?|4(?:\.0)?))?\b")
_ADDRESS_RE = re.compile(
    r"(?i)\b(?:\d{1,4}\s+[A-Za-z0-9 .,-]{2,40}\s+(?:street|st|road|rd|avenue|ave|lane|sector|nagar|colony)\b[^,\n]*|\bpin(?:\s*code)?\s*[:\-]?\s*\d{6}\b)"
)
_PRIVATE_URL_RE = re.compile(
    r"(?i)https?://(?:127\.0\.0\.1|localhost|10\.\d+\.\d+\.\d+|192\.168\.\d+\.\d+|172\.(?:1[6-9]|2\d|3[01])\.\d+\.\d+|[^\s/]+\.(?:local|internal|corp))\b[^\s]*"
)

GEMINI_FREE_TERMS_WARNING = (
    "Google AI Studio Free Tier Notice: Inputs and outputs sent to Gemini API without Paid Cloud Billing "
    "may be human-reviewed and used to improve Google products and AI models. Do NOT transmit secrets or "
    "unapproved personal/confidential data."
)

REDACTION_HONESTY_NOTE = (
    "Automated redaction strips known structured fields, emails, phones, addresses, CGPAs, and academic IDs, "
    "but cannot guarantee complete anonymization of arbitrary unstructured prose. Inspect the sanitized payload before approving."
)


class PrivacyBlockedError(JobOSError):
    """Raised when a request cannot proceed due to SECRET leakage, policy block, or missing approval."""

    def __init__(
        self,
        message: str,
        *,
        privacy_gate_status: PrivacyGateStatus = "blocked_policy",
        preview: PrivacyPreviewResponse | None = None,
    ) -> None:
        super().__init__(
            message,
            code="PRIVACY_GATE_BLOCKED",
            status_code=403,
            details={
                "privacy_gate_status": privacy_gate_status,
                "preview": preview.model_dump() if preview else None,
            },
        )
        self.privacy_gate_status = privacy_gate_status
        self.preview = preview


def compute_payload_sha256(payload: dict[str, Any]) -> str:
    """Stable cryptographic digest binding an approval token tightly to its exact payload."""
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def list_privacy_policies() -> list[PrivacyPolicyRuleResponse]:
    """Return canonical data classification rules enforced across all providers."""
    return [
        PrivacyPolicyRuleResponse(
            data_classification="PUBLIC",
            description="Publicly available data with zero private candidate identifiers.",
            examples=["Public job descriptions", "Public company blogs", "Public repo metadata"],
            deterministic_allowed=True,
            ollama_allowed=True,
            gemini_free_policy="Permitted when Gemini Free Tier is explicitly enabled by user.",
        ),
        PrivacyPolicyRuleResponse(
            data_classification="PERSONAL",
            description="Candidate identity, contact info, location, CGPA, degree, and profile details.",
            examples=["Full name", "Email & phone", "University, DTU branch, CGPA", "City / address"],
            deterministic_allowed=True,
            ollama_allowed=True,
            gemini_free_policy="Blocked by default; requires PII redaction preview + single-use explicit approval.",
        ),
        PrivacyPolicyRuleResponse(
            data_classification="CONFIDENTIAL",
            description="Sensitive private career documents and unpublished repository code.",
            examples=["Original .pdf/.tex resume", "Cover letters", "Recruiter threads", "Private source code"],
            deterministic_allowed=True,
            ollama_allowed=True,
            gemini_free_policy="Strictly excluded or blocked unless manually stripped/approved per request.",
        ),
        PrivacyPolicyRuleResponse(
            data_classification="SECRET",
            description="Credentials, API keys, OAuth/PAT tokens, private keys, and passwords.",
            examples=["GEMINI_API_KEY", "GITHUB_TOKEN", "Authorization Bearer headers", "Private PEM keys"],
            deterministic_allowed=False,
            ollama_allowed=False,
            gemini_free_policy="NEVER transmitted to ANY provider, log, or ledger entry.",
        ),
    ]


def _load_candidate_identity_terms(db: DatabaseManager | None) -> tuple[list[str], list[str]]:
    """Load exact candidate name / university terms cleanly from SQLite when present."""
    if db is None:
        return [], []
    names: list[str] = []
    institutions: list[str] = []
    try:
        with db.connection() as conn:
            row = conn.execute("SELECT full_name, university FROM candidate_profile WHERE id = 1;").fetchone()
            if row:
                if row["full_name"] and len(row["full_name"].strip()) >= 3:
                    names.append(row["full_name"].strip())
                if row["university"] and len(row["university"].strip()) >= 3:
                    institutions.append(row["university"].strip())
    except Exception:
        pass
    return names, institutions


def _max_classification(a: DataClassification, b: DataClassification) -> DataClassification:
    order = {"PUBLIC": 0, "PERSONAL": 1, "CONFIDENTIAL": 2, "SECRET": 3}
    return a if order[a] >= order[b] else b


def inspect_and_sanitize_payload(
    *,
    task_id: str,
    task_default_classification: DataClassification,
    provider: ProviderId,
    model_name: str | None,
    payload: dict[str, Any],
    settings: Settings,
    db: DatabaseManager | None = None,
    force_sanitize: bool = False,
) -> tuple[PrivacyPreviewResponse, bool]:
    """Classify, redact (if external/requested), detect secrets/uncertainty, and build gate result.

    Returns `(preview_response, has_secret)`.
    """
    known_secrets = settings.known_secrets()
    cand_names, cand_unis = _load_candidate_identity_terms(db)

    detections: list[PrivacyDetectionItem] = []
    redacted_fields: list[str] = []
    excluded_fields: list[str] = []
    overall_class: DataClassification = task_default_classification
    has_secret = False
    uncertain = False

    should_sanitize_pii = force_sanitize or (provider == "gemini_free")

    def _inspect_value(path: str, key_name: str, val: Any) -> Any:
        nonlocal overall_class, has_secret, uncertain
        klow = key_name.lower().strip()

        # Always detect & block SECRET keys everywhere
        if klow in _SECRET_KEYS or "password" in klow or "api_key" in klow or "secret" in klow:
            if val not in (None, "", []):
                has_secret = True
                overall_class = "SECRET"
                detections.append(
                    PrivacyDetectionItem(
                        field_path=path,
                        category="SECRET",
                        detector="structured_secret_key",
                        action_taken="blocked",
                        reason=f"Field '{key_name}' is classified SECRET and strictly blocked.",
                    )
                )
                return "[BLOCKED_SECRET]"
            return val

        # Confidential blocks excluded for external cloud!
        if klow in _CONFIDENTIAL_KEYS and val not in (None, "", [], {}):
            overall_class = _max_classification(overall_class, "CONFIDENTIAL")
            if should_sanitize_pii:
                excluded_fields.append(path)
                detections.append(
                    PrivacyDetectionItem(
                        field_path=path,
                        category="CONFIDENTIAL",
                        detector="structured_confidential_key",
                        action_taken="excluded",
                        reason=f"Confidential field '{key_name}' excluded before external cloud preview.",
                    )
                )
                return "[EXCLUDED_CONFIDENTIAL]"

        # Structured personal identifiers -> generalize or redact for external!
        if klow in _PERSONAL_GENERALIZE_KEYS and isinstance(val, str) and val.strip():
            overall_class = _max_classification(overall_class, "PERSONAL")
            if should_sanitize_pii:
                repl = _PERSONAL_GENERALIZE_KEYS[klow]
                redacted_fields.append(path)
                detections.append(
                    PrivacyDetectionItem(
                        field_path=path,
                        category="PERSONAL",
                        detector="structured_personal_key",
                        action_taken="generalized",
                        reason=f"Generalized '{key_name}' -> '{repl}'.",
                    )
                )
                return repl

        if klow in _PERSONAL_REDACT_KEYS and val not in (None, "", []):
            overall_class = _max_classification(overall_class, "PERSONAL")
            if should_sanitize_pii:
                redacted_fields.append(path)
                detections.append(
                    PrivacyDetectionItem(
                        field_path=path,
                        category="PERSONAL",
                        detector="structured_personal_key",
                        action_taken="redacted",
                        reason=f"Redacted structured personal field '{key_name}'.",
                    )
                )
                return "[REDACTED]"

        if isinstance(val, dict):
            return {
                sub_k: _inspect_value(f"{path}.{sub_k}" if path else sub_k, str(sub_k), sub_v)
                for sub_k, sub_v in val.items()
            }
        if isinstance(val, list):
            return [_inspect_value(f"{path}[{idx}]", key_name, item) for idx, item in enumerate(val)]
        if not isinstance(val, str):
            return val

        text = val
        # Check configured known runtime secrets verbatim
        for sec in known_secrets:
            if sec and sec in text:
                has_secret = True
                overall_class = "SECRET"
                detections.append(
                    PrivacyDetectionItem(
                        field_path=path,
                        category="SECRET",
                        detector="configured_secret_value",
                        action_taken="blocked",
                        reason="Configured runtime secret value detected inside payload.",
                    )
                )
                text = text.replace(sec, "[BLOCKED_SECRET]")

        # Check regex secret patterns verbatim
        for s_name, s_pat in _SECRET_DETECTORS:
            if s_pat.search(text):
                has_secret = True
                overall_class = "SECRET"
                detections.append(
                    PrivacyDetectionItem(
                        field_path=path,
                        category="SECRET",
                        detector=s_name,
                        action_taken="blocked",
                        reason=f"Secret credential pattern ({s_name}) detected in payload.",
                    )
                )
                text = s_pat.sub("[BLOCKED_SECRET]", text)

        # Free-text PII patterns & known DB candidate identity tokens
        mutated = False
        for nm in cand_names:
            if re.search(rf"\b{re.escape(nm)}\b", text, re.I):
                overall_class = _max_classification(overall_class, "PERSONAL")
                if should_sanitize_pii:
                    text = re.sub(rf"\b{re.escape(nm)}\b", "Candidate A", text, flags=re.I)
                    mutated = True
        for uni in cand_unis:
            if re.search(rf"\b{re.escape(uni)}\b", text, re.I):
                overall_class = _max_classification(overall_class, "PERSONAL")
                if should_sanitize_pii:
                    text = re.sub(rf"\b{re.escape(uni)}\b", "[GENERALIZED]", text, flags=re.I)
                    mutated = True

        for d_name, d_pat, repl, cat in (
            ("email_regex", _EMAIL_RE, "[REDACTED]", "PERSONAL"),
            ("phone_regex", _PHONE_RE, "[REDACTED]", "PERSONAL"),
            ("cgpa_regex", _CGPA_RE, "CGPA: [REDACTED]", "PERSONAL"),
            ("address_regex", _ADDRESS_RE, "[REDACTED_ADDRESS]", "PERSONAL"),
            ("private_url", _PRIVATE_URL_RE, "[REDACTED_PRIVATE_URL]", "CONFIDENTIAL"),
        ):
            if d_pat.search(text):
                overall_class = _max_classification(overall_class, cat)  # type: ignore[arg-type]
                if should_sanitize_pii:
                    text = d_pat.sub(repl, text)
                    mutated = True
                    detections.append(
                        PrivacyDetectionItem(
                            field_path=path,
                            category=cat,  # type: ignore[arg-type]
                            detector=d_name,
                            action_taken="redacted",
                            reason=f"Pattern '{d_name}' detected and redacted.",
                        )
                    )

        # Check explicit uncertainty signals ("cannot verify", ambiguous long confidential narrative, etc.)
        if re.search(r"(?i)\b(?:uncertain_pii|unclassified_confidential|passport|aadhaar|pan\s+card|ssn)\b", text):
            uncertain = True
            overall_class = _max_classification(overall_class, "CONFIDENTIAL")
            detections.append(
                PrivacyDetectionItem(
                    field_path=path,
                    category="CONFIDENTIAL",
                    detector="uncertainty_guard",
                    action_taken="blocked",
                    reason="Ambiguous sensitive identifier (government ID / uncertain classification) requires manual removal.",
                )
            )

        if mutated and path not in redacted_fields:
            redacted_fields.append(path)

        return text

    sanitized_payload = _inspect_value("", "", payload)
    payload_hash = compute_payload_sha256(sanitized_payload)

    # Determine gate decision & block reasons honestly!
    allowed = True
    requires_approval = False
    gate_status: PrivacyGateStatus = "passed"
    block_reason: str | None = None

    if has_secret:
        allowed = False
        gate_status = "blocked_secret"
        block_reason = "Request contains SECRET material (API key, token, credential, or private key) and is strictly blocked on all providers."
    elif provider == "gemini_free":
        if uncertain:
            allowed = False
            gate_status = "blocked_uncertain"
            block_reason = "Data classification is uncertain or contains unverified sensitive identifiers; automated cloud send is blocked."
        elif overall_class in {"PERSONAL", "CONFIDENTIAL"}:
            if not settings.gemini_allow_sensitive_data and settings.gemini_require_approval_for_pii:
                requires_approval = True
                allowed = False
                gate_status = "redacted_awaiting_approval"
                block_reason = "External Gemini Free transmission containing redacted PERSONAL/CONFIDENTIAL context requires explicit per-request approval."
            elif settings.gemini_require_approval_for_pii:
                requires_approval = True
                allowed = False
                gate_status = "redacted_awaiting_approval"
                block_reason = "Explicit single-request user approval required before external Gemini Free transmission."
            elif not settings.gemini_allow_sensitive_data:
                allowed = False
                gate_status = "blocked_policy"
                block_reason = "GEMINI_ALLOW_SENSITIVE_DATA is false."
            else:
                # Even if allow flag were true in settings, require explicit per-request consent if any PII/confidential was flagged!
                requires_approval = True
                allowed = False
                gate_status = "redacted_awaiting_approval"
                block_reason = "Gemini Free requires per-request approval whenever personal or confidential context is involved."

    free_note = (
        f"Free Tier ({model_name or settings.gemini_default_model}), Billing disabled, Grounding disabled."
        if provider == "gemini_free"
        else f"Local-only execution on {provider} (₹0, zero external network transmission)."
    )

    preview = PrivacyPreviewResponse(
        allowed=allowed,
        requires_user_approval=requires_approval,
        classification=overall_class,
        classification_uncertain=uncertain,
        privacy_gate_status=gate_status,
        block_reason=block_reason,
        provider=provider,
        model_name=model_name,
        payload_sha256=payload_hash,
        detections=detections,
        redacted_fields=redacted_fields,
        excluded_fields=excluded_fields,
        sanitized_payload=sanitized_payload,
        provider_terms_notice=(
            GEMINI_FREE_TERMS_WARNING
            if provider == "gemini_free"
            else "Local execution: zero data leaves this workstation."
        ),
        free_tier_status_note=free_note,
        redaction_honesty_note=REDACTION_HONESTY_NOTE,
    )
    return preview, has_secret


def create_approval_request(
    db: DatabaseManager,
    *,
    preview: PrivacyPreviewResponse,
    run_id: int | None = None,
    task_id: str,
    ttl_minutes: int = 15,
) -> ApprovalRequestSummary:
    """Create a short-lived single-use approval token tightly bound to sanitized payload SHA-256."""
    token = f"apr_{secrets.token_urlsafe(24)}"
    now_dt = datetime.now(timezone.utc)
    now = now_dt.isoformat()
    exp = (now_dt + timedelta(minutes=ttl_minutes)).isoformat()

    with db.transaction() as conn:
        cur = conn.execute(
            """
            INSERT INTO agent_approval_requests (
                run_id, approval_token, task_id, provider, model_name,
                payload_sha256, original_data_classification,
                redacted_fields_json, excluded_fields_json, sanitized_payload_json,
                provider_terms_notice, status, created_at, expires_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?);
            """,
            (
                run_id,
                token,
                task_id,
                preview.provider,
                preview.model_name,
                preview.payload_sha256,
                preview.classification,
                json.dumps(preview.redacted_fields, ensure_ascii=False),
                json.dumps(preview.excluded_fields, ensure_ascii=False),
                json.dumps(preview.sanitized_payload, ensure_ascii=False),
                preview.provider_terms_notice,
                now,
                exp,
            ),
        )
        aid = int(cur.lastrowid)
        row = conn.execute("SELECT * FROM agent_approval_requests WHERE id = ?;", (aid,)).fetchone()
        assert row is not None
        return _row_to_summary(row)


def _row_to_summary(row: sqlite3.Row) -> ApprovalRequestSummary:
    return ApprovalRequestSummary(
        id=row["id"],
        run_id=row["run_id"],
        approval_token=row["approval_token"],
        task_id=row["task_id"],
        provider=row["provider"],
        model_name=row["model_name"],
        payload_sha256=row["payload_sha256"],
        original_data_classification=row["original_data_classification"],
        redacted_fields=decode_json_list(row["redacted_fields_json"]),
        excluded_fields=decode_json_list(row["excluded_fields_json"]),
        sanitized_payload=json.loads(row["sanitized_payload_json"] or "{}"),
        provider_terms_notice=row["provider_terms_notice"],
        status=row["status"],
        created_at=row["created_at"],
        expires_at=row["expires_at"],
        decided_at=row["decided_at"],
        consumed_at=row["consumed_at"],
        decision_note=row["decision_note"],
    )


def mark_approval_decision(
    db: DatabaseManager,
    *,
    approval_token: str,
    approve: bool,
    sanitized_payload_override: dict[str, Any] | None = None,
    note: str | None = None,
    settings: Settings | None = None,
) -> ApprovalRequestSummary:
    """Record explicit approval/rejection on a single pending request."""
    now = utc_now_iso()
    with db.transaction() as conn:
        row = conn.execute(
            "SELECT * FROM agent_approval_requests WHERE approval_token = ?;",
            (approval_token,),
        ).fetchone()
        if row is None:
            raise NotFoundError("Approval request token was not found.")
        if row["status"] != "pending":
            raise ConflictError(
                f"Approval token cannot be decided because status is '{row['status']}'."
            )
        if row["expires_at"] < now:
            conn.execute(
                "UPDATE agent_approval_requests SET status = 'expired' WHERE id = ?;", (row["id"],)
            )
            raise ConflictError("Approval request token has expired; generate a fresh preview.")

        new_sanitized_json = row["sanitized_payload_json"]
        new_hash = row["payload_sha256"]
        if approve and sanitized_payload_override is not None:
            if settings is not None:
                recheck, has_secret = inspect_and_sanitize_payload(
                    task_id=row["task_id"],
                    task_default_classification=row["original_data_classification"],
                    provider=row["provider"],
                    model_name=row["model_name"],
                    payload=sanitized_payload_override,
                    settings=settings,
                    db=db,
                    force_sanitize=True,
                )
                if has_secret or recheck.classification_uncertain:
                    raise PrivacyBlockedError(
                        recheck.block_reason or "Edited payload contains SECRET or uncertain PII fields.",
                        privacy_gate_status=recheck.privacy_gate_status,
                        preview=recheck,
                    )
                final_payload = recheck.sanitized_payload
            else:
                final_payload = sanitized_payload_override
            new_sanitized_json = json.dumps(final_payload, ensure_ascii=False)
            new_hash = compute_payload_sha256(final_payload)

        new_status = "approved" if approve else "rejected"
        conn.execute(
            """
            UPDATE agent_approval_requests
            SET status = ?, decided_at = ?, decision_note = ?,
                sanitized_payload_json = ?, payload_sha256 = ?
            WHERE id = ?;
            """,
            (new_status, now, note, new_sanitized_json, new_hash, row["id"]),
        )
        updated = conn.execute(
            "SELECT * FROM agent_approval_requests WHERE id = ?;", (row["id"],)
        ).fetchone()
        assert updated is not None
        return _row_to_summary(updated)


def verify_and_consume_approval(
    db: DatabaseManager,
    *,
    approval_token: str,
    task_id: str,
    provider: ProviderId,
    expected_payload_sha256: str,
) -> ApprovalRequestSummary:
    """Validate single-use token, exact task/provider/payload hash match, and consume atomically."""
    now = utc_now_iso()
    with db.transaction() as conn:
        row = conn.execute(
            "SELECT * FROM agent_approval_requests WHERE approval_token = ?;",
            (approval_token,),
        ).fetchone()
        if row is None:
            raise PrivacyBlockedError(
                "Invalid outbound approval token.",
                privacy_gate_status="blocked_policy",
            )
        if row["status"] == "consumed":
            raise PrivacyBlockedError(
                "Approval token has already been consumed; one-time consent cannot be reused across requests.",
                privacy_gate_status="blocked_policy",
            )
        if row["status"] != "approved":
            raise PrivacyBlockedError(
                f"Approval token status is '{row['status']}', expected 'approved'.",
                privacy_gate_status="redacted_awaiting_approval",
            )
        if row["expires_at"] < now:
            conn.execute(
                "UPDATE agent_approval_requests SET status = 'expired' WHERE id = ?;", (row["id"],)
            )
            raise PrivacyBlockedError(
                "Approval token expired; generate a new privacy preview.",
                privacy_gate_status="blocked_policy",
            )
        if row["task_id"] != task_id or row["provider"] != provider:
            raise PrivacyBlockedError(
                "Approval token is bound to a different task or provider.",
                privacy_gate_status="blocked_policy",
            )
        if row["payload_sha256"] != expected_payload_sha256:
            conn.execute(
                "UPDATE agent_approval_requests SET status = 'invalidated' WHERE id = ?;",
                (row["id"],),
            )
            raise PrivacyBlockedError(
                "Payload changed after approval preview; previous consent invalidated cleanly.",
                privacy_gate_status="redacted_awaiting_approval",
            )

        conn.execute(
            "UPDATE agent_approval_requests SET status = 'consumed', consumed_at = ? WHERE id = ?;",
            (now, row["id"]),
        )
        updated = conn.execute(
            "SELECT * FROM agent_approval_requests WHERE id = ?;", (row["id"],)
        ).fetchone()
        assert updated is not None
        return _row_to_summary(updated)
