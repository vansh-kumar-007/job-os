-- P11.03: Submission Verification, Confirmation ID Capture & Approval-Gated Screenshot Proof
-- Never clicks Submit automatically, never replays submissions, never captures POST bodies/cookies/OTPs.
-- Separates autofill completion, user submission confirmation, technical POST observation,
-- employer confirmation detection, and manual verification.

CREATE TABLE IF NOT EXISTS submission_verifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id INTEGER NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    autofill_session_id INTEGER REFERENCES autofill_sessions(id) ON DELETE SET NULL,
    snapshot_id INTEGER REFERENCES form_analysis_snapshots(id) ON DELETE SET NULL,
    platform TEXT NOT NULL CHECK(platform IN ('greenhouse', 'lever', 'ashby', 'unknown')),
    target_origin TEXT,
    confirmation_url_redacted TEXT,
    verification_state TEXT NOT NULL CHECK(
        verification_state IN (
            'verified_submitted',
            'likely_submitted',
            'submission_status_unknown',
            'submission_failed',
            'not_submitted'
        )
    ),
    user_confirmed_submitted INTEGER NOT NULL DEFAULT 0 CHECK(user_confirmed_submitted IN (0, 1)),
    submission_observed_flag INTEGER NOT NULL DEFAULT 0 CHECK(submission_observed_flag IN (0, 1)),
    submission_http_status INTEGER,
    employer_confirmation_detected INTEGER NOT NULL DEFAULT 0 CHECK(employer_confirmation_detected IN (0, 1)),
    user_manually_verified INTEGER NOT NULL DEFAULT 0 CHECK(user_manually_verified IN (0, 1)),
    pre_submit_review_confirmed INTEGER NOT NULL DEFAULT 0 CHECK(pre_submit_review_confirmed IN (0, 1)),
    pre_submit_summary_json TEXT NOT NULL DEFAULT '{}',
    confirmation_id TEXT,
    confirmation_id_status TEXT NOT NULL DEFAULT 'not_detected' CHECK(
        confirmation_id_status IN ('detected', 'not_detected', 'user_entered')
    ),
    confirmation_id_source TEXT,
    confirmation_id_confidence TEXT CHECK(
        confirmation_id_confidence IS NULL OR confirmation_id_confidence IN ('high', 'medium', 'low', 'none')
    ),
    evidence_signals_json TEXT NOT NULL DEFAULT '[]',
    warnings_json TEXT NOT NULL DEFAULT '[]',
    failure_or_unknown_reason TEXT,
    duplicate_override_confirmed INTEGER NOT NULL DEFAULT 0 CHECK(duplicate_override_confirmed IN (0, 1)),
    duplicate_override_reason TEXT,
    application_updated INTEGER NOT NULL DEFAULT 0 CHECK(application_updated IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_subver_app ON submission_verifications(application_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_subver_job ON submission_verifications(job_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_subver_state ON submission_verifications(verification_state, id DESC);

CREATE TABLE IF NOT EXISTS submission_proof_artifacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id INTEGER NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
    verification_id INTEGER NOT NULL REFERENCES submission_verifications(id) ON DELETE CASCADE,
    platform TEXT NOT NULL CHECK(platform IN ('greenhouse', 'lever', 'ashby', 'unknown')),
    capture_mode TEXT NOT NULL CHECK(
        capture_mode IN ('targeted_region', 'viewport_fallback', 'user_uploaded_manual')
    ),
    preview_rel_path TEXT,
    saved_rel_path TEXT,
    screenshot_sha256 TEXT NOT NULL,
    file_size_bytes INTEGER NOT NULL CHECK(file_size_bytes > 0),
    redaction_status TEXT NOT NULL DEFAULT 'pii_minimized_region' CHECK(
        redaction_status IN (
            'pii_minimized_region',
            'cropped_confirmation_only',
            'masked_fields_applied',
            'user_reviewed_full_region',
            'user_provided'
        )
    ),
    user_approved INTEGER NOT NULL DEFAULT 0 CHECK(user_approved IN (0, 1)),
    user_rejected INTEGER NOT NULL DEFAULT 0 CHECK(user_rejected IN (0, 1)),
    approved_at TEXT,
    capture_notes TEXT,
    captured_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_spa_ver ON submission_proof_artifacts(verification_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_spa_app ON submission_proof_artifacts(application_id, id DESC);

CREATE TABLE IF NOT EXISTS submission_verification_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    verification_id INTEGER NOT NULL REFERENCES submission_verifications(id) ON DELETE CASCADE,
    application_id INTEGER NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
    event_type TEXT NOT NULL,
    verification_state TEXT NOT NULL,
    actor TEXT NOT NULL DEFAULT 'user',
    notes TEXT,
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sve_ver ON submission_verification_events(verification_id, id DESC);

CREATE TRIGGER IF NOT EXISTS trg_sub_ver_events_no_update
BEFORE UPDATE ON submission_verification_events
BEGIN
    SELECT RAISE(ABORT, 'submission_verification_events is append-only and cannot be updated');
END;

CREATE TRIGGER IF NOT EXISTS trg_sub_ver_events_no_delete
BEFORE DELETE ON submission_verification_events
BEGIN
    SELECT RAISE(ABORT, 'submission_verification_events is append-only and cannot be deleted');
END;
