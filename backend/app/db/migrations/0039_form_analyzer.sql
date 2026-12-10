-- P11.01: Strictly Read-Only Playwright ATS Form Analyzer (Greenhouse, Lever, Ashby)
-- Stores normalized schema inspection runs, redacted target origins, grouped fields,
-- candidate-vault mapping suggestions, user review decisions, snapshot diffs, and
-- trigger-protected append-only audit logs. Never stores raw HTML, cookies, tokens,
-- CSRF hidden values, or applicant-entered form values.

CREATE TABLE IF NOT EXISTS form_analysis_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER REFERENCES jobs(id) ON DELETE SET NULL,
    application_id INTEGER REFERENCES applications(id) ON DELETE SET NULL,
    requested_url_redacted TEXT NOT NULL,
    requested_origin TEXT,
    resolved_url_redacted TEXT,
    resolved_origin TEXT,
    status TEXT NOT NULL CHECK(
        status IN (
            'running',
            'succeeded',
            'partial',
            'unsupported',
            'login_required',
            'blocked_ssrf',
            'blocked_captcha',
            'browser_unavailable',
            'failed',
            'cancelled'
        )
    ),
    detected_platform TEXT NOT NULL CHECK(
        detected_platform IN ('greenhouse', 'lever', 'ashby', 'unknown')
    ),
    platform_confidence TEXT NOT NULL CHECK(
        platform_confidence IN ('high', 'medium', 'low', 'none')
    ),
    is_supported INTEGER NOT NULL DEFAULT 0 CHECK(is_supported IN (0, 1)),
    requires_manual_inspection INTEGER NOT NULL DEFAULT 0 CHECK(requires_manual_inspection IN (0, 1)),
    detection_evidence_json TEXT NOT NULL DEFAULT '[]',
    browser_engine TEXT,
    playwright_version TEXT,
    blocked_reason TEXT,
    warnings_json TEXT NOT NULL DEFAULT '[]',
    started_at TEXT NOT NULL,
    completed_at TEXT,
    duration_ms INTEGER
);

CREATE INDEX IF NOT EXISTS idx_far_job ON form_analysis_runs(job_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_far_app ON form_analysis_runs(application_id, id DESC);

CREATE TABLE IF NOT EXISTS form_analysis_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES form_analysis_runs(id) ON DELETE CASCADE,
    job_id INTEGER REFERENCES jobs(id) ON DELETE SET NULL,
    application_id INTEGER REFERENCES applications(id) ON DELETE SET NULL,
    parent_snapshot_id INTEGER REFERENCES form_analysis_snapshots(id) ON DELETE SET NULL,
    snapshot_version INTEGER NOT NULL DEFAULT 1 CHECK(snapshot_version >= 1),
    platform TEXT NOT NULL CHECK(platform IN ('greenhouse', 'lever', 'ashby', 'unknown')),
    platform_confidence TEXT NOT NULL CHECK(platform_confidence IN ('high', 'medium', 'low', 'none')),
    is_supported INTEGER NOT NULL DEFAULT 0 CHECK(is_supported IN (0, 1)),
    requires_manual_inspection INTEGER NOT NULL DEFAULT 0 CHECK(requires_manual_inspection IN (0, 1)),
    target_origin TEXT NOT NULL,
    target_url_redacted TEXT NOT NULL,
    detected_step_label TEXT,
    detected_step_index INTEGER,
    estimated_total_steps INTEGER,
    has_uninspected_steps INTEGER NOT NULL DEFAULT 0 CHECK(has_uninspected_steps IN (0, 1)),
    uninspected_step_notes_json TEXT NOT NULL DEFAULT '[]',
    schema_sha256 TEXT NOT NULL,
    analyzer_version TEXT NOT NULL DEFAULT 'p11_01_v1.0',
    review_status TEXT NOT NULL DEFAULT 'unreviewed' CHECK(
        review_status IN ('unreviewed', 'reviewed', 'superseded')
    ),
    is_stale INTEGER NOT NULL DEFAULT 0 CHECK(is_stale IN (0, 1)),
    stale_reason TEXT,
    total_fields INTEGER NOT NULL DEFAULT 0,
    required_fields_count INTEGER NOT NULL DEFAULT 0,
    optional_fields_count INTEGER NOT NULL DEFAULT 0,
    uncertain_required_count INTEGER NOT NULL DEFAULT 0,
    unmapped_fields_count INTEGER NOT NULL DEFAULT 0,
    requires_confirmation_count INTEGER NOT NULL DEFAULT 0,
    required_file_uploads_count INTEGER NOT NULL DEFAULT 0,
    unsupported_controls_count INTEGER NOT NULL DEFAULT 0,
    warnings_json TEXT NOT NULL DEFAULT '[]',
    detection_evidence_json TEXT NOT NULL DEFAULT '[]',
    summary_groups_json TEXT NOT NULL DEFAULT '{}',
    diff_from_parent_json TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_fas_job ON form_analysis_snapshots(job_id, snapshot_version DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_fas_app ON form_analysis_snapshots(application_id, snapshot_version DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_fas_url ON form_analysis_snapshots(target_origin, target_url_redacted);

CREATE TABLE IF NOT EXISTS form_detected_fields (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_id INTEGER NOT NULL REFERENCES form_analysis_snapshots(id) ON DELETE CASCADE,
    field_order INTEGER NOT NULL,
    stable_field_key TEXT NOT NULL,
    canonical_field_type TEXT NOT NULL,
    field_group TEXT NOT NULL CHECK(
        field_group IN (
            'applicant_info',
            'contact_info',
            'education',
            'employment',
            'skills_qualifications',
            'document_uploads',
            'screening_questions',
            'work_authorization',
            'additional_questions',
            'voluntary_demographic',
            'unknown_custom'
        )
    ),
    label TEXT NOT NULL,
    section_heading TEXT,
    control_type TEXT NOT NULL CHECK(
        control_type IN (
            'text',
            'email',
            'tel',
            'url',
            'number',
            'date',
            'textarea',
            'select',
            'multi_select',
            'checkbox',
            'radio_group',
            'file',
            'custom_accessible',
            'unsupported'
        )
    ),
    required_status TEXT NOT NULL CHECK(required_status IN ('required', 'optional', 'uncertain')),
    is_visible INTEGER NOT NULL DEFAULT 1 CHECK(is_visible IN (0, 1)),
    is_multi_select INTEGER NOT NULL DEFAULT 0 CHECK(is_multi_select IN (0, 1)),
    is_embedded_frame INTEGER NOT NULL DEFAULT 0 CHECK(is_embedded_frame IN (0, 1)),
    conditional_visibility_hint TEXT,
    placeholder TEXT,
    aria_label TEXT,
    aria_description TEXT,
    min_length INTEGER,
    max_length INTEGER,
    numeric_min REAL,
    numeric_max REAL,
    validation_pattern TEXT,
    accepted_file_types_json TEXT NOT NULL DEFAULT '[]',
    file_max_size_hint TEXT,
    option_labels_json TEXT NOT NULL DEFAULT '[]',
    platform_metadata_json TEXT NOT NULL DEFAULT '{}',
    extraction_confidence TEXT NOT NULL CHECK(extraction_confidence IN ('high', 'medium', 'low')),
    warnings_json TEXT NOT NULL DEFAULT '[]',
    requires_manual_review INTEGER NOT NULL DEFAULT 0 CHECK(requires_manual_review IN (0, 1)),
    UNIQUE(snapshot_id, stable_field_key)
);

CREATE INDEX IF NOT EXISTS idx_fdf_snapshot ON form_detected_fields(snapshot_id, field_order ASC);

CREATE TABLE IF NOT EXISTS form_field_mappings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_id INTEGER NOT NULL REFERENCES form_analysis_snapshots(id) ON DELETE CASCADE,
    field_id INTEGER NOT NULL REFERENCES form_detected_fields(id) ON DELETE CASCADE,
    suggested_source_entity TEXT,
    suggested_source_field TEXT,
    suggested_source_record_id INTEGER,
    suggested_source_label TEXT,
    preview_value_hint TEXT,
    mapping_status TEXT NOT NULL CHECK(
        mapping_status IN (
            'high_confidence',
            'medium_confidence',
            'low_confidence',
            'unmapped',
            'requires_user_confirmation'
        )
    ),
    mapping_reason TEXT NOT NULL,
    requires_manual_confirmation INTEGER NOT NULL DEFAULT 1 CHECK(requires_manual_confirmation IN (0, 1)),
    is_sensitive_field INTEGER NOT NULL DEFAULT 0 CHECK(is_sensitive_field IN (0, 1)),
    user_decision TEXT NOT NULL DEFAULT 'pending' CHECK(
        user_decision IN ('pending', 'confirmed', 'corrected', 'rejected', 'manual_fill_required')
    ),
    user_source_entity TEXT,
    user_source_field TEXT,
    user_source_record_id INTEGER,
    user_override_note TEXT,
    reviewed_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(field_id)
);

CREATE INDEX IF NOT EXISTS idx_ffm_snapshot ON form_field_mappings(snapshot_id, mapping_status);

CREATE TABLE IF NOT EXISTS form_analysis_audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER REFERENCES form_analysis_runs(id) ON DELETE CASCADE,
    snapshot_id INTEGER REFERENCES form_analysis_snapshots(id) ON DELETE CASCADE,
    action TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_faal_snapshot ON form_analysis_audit_logs(snapshot_id, id DESC);

CREATE TRIGGER IF NOT EXISTS trg_form_audit_no_update
BEFORE UPDATE ON form_analysis_audit_logs
BEGIN
    SELECT RAISE(ABORT, 'form_analysis_audit_logs is append-only; updates are prohibited');
END;

CREATE TRIGGER IF NOT EXISTS trg_form_audit_no_delete
BEFORE DELETE ON form_analysis_audit_logs
BEGIN
    SELECT RAISE(ABORT, 'form_analysis_audit_logs is append-only; deletions are prohibited');
END;
