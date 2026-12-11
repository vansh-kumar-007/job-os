-- P11.02: Approval-Gated Playwright Autofill Runner
-- Adds single-use application-bound approval tokens, field-level value approvals,
-- verified P7.04/P7.05 document upload approvals, pause/recovery state tracking,
-- and trigger-enforced append-only autofill_session_events.
-- Strictly NEVER clicks Submit, Apply, or Next/Continue buttons, and never logs field values or secrets.

CREATE TABLE IF NOT EXISTS autofill_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id INTEGER NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    snapshot_id INTEGER NOT NULL REFERENCES form_analysis_snapshots(id) ON DELETE CASCADE,
    platform TEXT NOT NULL CHECK(platform IN ('greenhouse', 'lever', 'ashby', 'unknown')),
    target_origin TEXT NOT NULL,
    target_url_redacted TEXT NOT NULL,
    schema_sha256 TEXT NOT NULL,
    candidate_data_fingerprint TEXT NOT NULL,
    status TEXT NOT NULL CHECK(
        status IN (
            'ready_for_review',
            'awaiting_approval',
            'approved',
            'filling',
            'paused_for_human',
            'filled_pending_review',
            'blocked',
            'cancelled',
            'expired'
        )
    ),
    pause_reason_code TEXT,
    pause_reason_detail TEXT,
    visible_browser INTEGER NOT NULL DEFAULT 1 CHECK(visible_browser IN (0, 1)),
    approval_token_hash TEXT,
    approval_payload_hash TEXT,
    approved_at TEXT,
    approval_expires_at TEXT,
    token_consumed INTEGER NOT NULL DEFAULT 0 CHECK(token_consumed IN (0, 1)),
    token_consumed_at TEXT,
    populated_fields_count INTEGER NOT NULL DEFAULT 0,
    manual_required_count INTEGER NOT NULL DEFAULT 0,
    skipped_fields_count INTEGER NOT NULL DEFAULT 0,
    failed_fields_count INTEGER NOT NULL DEFAULT 0,
    warnings_json TEXT NOT NULL DEFAULT '[]',
    last_step_label TEXT,
    browser_engine TEXT,
    playwright_version TEXT,
    recovery_note TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_autofill_sessions_app ON autofill_sessions(application_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_autofill_sessions_job ON autofill_sessions(job_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_autofill_sessions_snap ON autofill_sessions(snapshot_id, id DESC);

CREATE TABLE IF NOT EXISTS autofill_session_fields (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES autofill_sessions(id) ON DELETE CASCADE,
    snapshot_field_id INTEGER NOT NULL REFERENCES form_detected_fields(id) ON DELETE CASCADE,
    field_order INTEGER NOT NULL,
    stable_field_key TEXT NOT NULL,
    label TEXT NOT NULL,
    canonical_field_type TEXT NOT NULL,
    control_type TEXT NOT NULL,
    required_status TEXT NOT NULL CHECK(required_status IN ('required', 'optional', 'uncertain')),
    source_entity TEXT,
    source_field TEXT,
    source_record_id INTEGER,
    source_label TEXT,
    mapping_confidence TEXT NOT NULL,
    is_sensitive_or_legal INTEGER NOT NULL DEFAULT 0 CHECK(is_sensitive_or_legal IN (0, 1)),
    is_upload_field INTEGER NOT NULL DEFAULT 0 CHECK(is_upload_field IN (0, 1)),
    proposed_value TEXT,
    approved_value TEXT,
    user_edited INTEGER NOT NULL DEFAULT 0 CHECK(user_edited IN (0, 1)),
    approval_status TEXT NOT NULL DEFAULT 'pending' CHECK(
        approval_status IN ('pending', 'approved', 'rejected', 'manual_required', 'leave_blank')
    ),
    execution_status TEXT NOT NULL DEFAULT 'pending' CHECK(
        execution_status IN ('pending', 'filled', 'uploaded', 'skipped', 'manual_required', 'blocked', 'failed')
    ),
    execution_message TEXT,
    warnings_json TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL,
    UNIQUE(session_id, snapshot_field_id)
);

CREATE INDEX IF NOT EXISTS idx_asf_session ON autofill_session_fields(session_id, field_order ASC);

CREATE TABLE IF NOT EXISTS autofill_document_approvals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES autofill_sessions(id) ON DELETE CASCADE,
    session_field_id INTEGER NOT NULL REFERENCES autofill_session_fields(id) ON DELETE CASCADE,
    document_kind TEXT NOT NULL CHECK(
        document_kind IN (
            'resume_tailored_version',
            'resume_document',
            'cover_letter',
            'certification_attachment'
        )
    ),
    source_record_id INTEGER NOT NULL,
    display_label TEXT NOT NULL,
    original_filename TEXT NOT NULL,
    version_label TEXT,
    stored_rel_path TEXT NOT NULL,
    expected_sha256 TEXT NOT NULL,
    verified_file_size_bytes INTEGER NOT NULL,
    p705_status TEXT,
    p704_qa_run_id INTEGER REFERENCES pdf_qa_runs(id) ON DELETE SET NULL,
    p704_qa_status TEXT,
    qa_verified INTEGER NOT NULL DEFAULT 0 CHECK(qa_verified IN (0, 1)),
    is_stale INTEGER NOT NULL DEFAULT 0 CHECK(is_stale IN (0, 1)),
    validation_warnings_json TEXT NOT NULL DEFAULT '[]',
    approval_status TEXT NOT NULL DEFAULT 'pending' CHECK(
        approval_status IN ('pending', 'approved', 'rejected')
    ),
    approved_at TEXT,
    upload_status TEXT NOT NULL DEFAULT 'pending' CHECK(
        upload_status IN ('pending', 'uploaded', 'blocked', 'skipped', 'failed')
    ),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(session_id, session_field_id)
);

CREATE INDEX IF NOT EXISTS idx_ada_session ON autofill_document_approvals(session_id, id DESC);

CREATE TABLE IF NOT EXISTS autofill_session_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES autofill_sessions(id) ON DELETE CASCADE,
    event_type TEXT NOT NULL,
    from_status TEXT,
    to_status TEXT,
    actor TEXT NOT NULL DEFAULT 'user',
    reason TEXT,
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ase_session ON autofill_session_events(session_id, id DESC);

CREATE TRIGGER IF NOT EXISTS trg_autofill_events_no_update
BEFORE UPDATE ON autofill_session_events
BEGIN
    SELECT RAISE(ABORT, 'autofill_session_events is append-only and cannot be updated');
END;

CREATE TRIGGER IF NOT EXISTS trg_autofill_events_no_delete
BEFORE DELETE ON autofill_session_events
BEGIN
    SELECT RAISE(ABORT, 'autofill_session_events is append-only and cannot be deleted');
END;
