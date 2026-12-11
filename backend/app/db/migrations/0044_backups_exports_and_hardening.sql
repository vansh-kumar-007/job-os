-- P12.03: Hot Backups, Restore Drills, CSV/JSON Export History, Security Audit & Release Verification

CREATE TABLE IF NOT EXISTS backup_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    backup_id TEXT NOT NULL UNIQUE,
    trigger_mode TEXT NOT NULL CHECK(
        trigger_mode IN ('manual', 'cli_scheduled', 'pre_restore')
    ),
    status TEXT NOT NULL CHECK(
        status IN ('in_progress', 'verified', 'failed', 'incomplete')
    ),
    backup_rel_path TEXT NOT NULL,
    schema_version TEXT NOT NULL,
    migration_version TEXT NOT NULL,
    db_sha256 TEXT,
    db_integrity_result TEXT,
    included_artifact_count INTEGER NOT NULL DEFAULT 0 CHECK(included_artifact_count >= 0),
    total_size_bytes INTEGER NOT NULL DEFAULT 0 CHECK(total_size_bytes >= 0),
    manifest_rel_path TEXT,
    manifest_sha256 TEXT,
    missing_files_json TEXT NOT NULL DEFAULT '[]',
    excluded_categories_json TEXT NOT NULL DEFAULT '[]',
    disk_free_bytes INTEGER NOT NULL DEFAULT 0 CHECK(disk_free_bytes >= 0),
    error_message TEXT,
    created_at TEXT NOT NULL,
    completed_at TEXT
);

CREATE TABLE IF NOT EXISTS restore_drills (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    backup_run_id INTEGER REFERENCES backup_runs(id) ON DELETE SET NULL,
    backup_id_ref TEXT NOT NULL,
    restore_mode TEXT NOT NULL CHECK(
        restore_mode IN ('staging_drill', 'new_directory', 'active_replacement')
    ),
    target_dir_label TEXT NOT NULL,
    status TEXT NOT NULL CHECK(
        status IN ('staged_verified', 'failed', 'activated', 'rolled_back')
    ),
    manifest_verified INTEGER NOT NULL DEFAULT 0 CHECK(manifest_verified IN (0, 1)),
    db_integrity_ok INTEGER NOT NULL DEFAULT 0 CHECK(db_integrity_ok IN (0, 1)),
    fk_check_ok INTEGER NOT NULL DEFAULT 0 CHECK(fk_check_ok IN (0, 1)),
    artifact_hashes_matched INTEGER NOT NULL DEFAULT 0 CHECK(artifact_hashes_matched >= 0),
    total_artifacts_checked INTEGER NOT NULL DEFAULT 0 CHECK(total_artifacts_checked >= 0),
    missing_or_mismatched_json TEXT NOT NULL DEFAULT '[]',
    report_json TEXT NOT NULL DEFAULT '{}',
    user_confirmed INTEGER NOT NULL DEFAULT 0 CHECK(user_confirmed IN (0, 1)),
    pre_restore_backup_id TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS export_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    export_format TEXT NOT NULL CHECK(export_format IN ('csv_bundle', 'json')),
    selected_entities_json TEXT NOT NULL DEFAULT '[]',
    date_from TEXT,
    date_to TEXT,
    include_private_notes INTEGER NOT NULL DEFAULT 0 CHECK(include_private_notes IN (0, 1)),
    pii_confirmed INTEGER NOT NULL DEFAULT 0 CHECK(pii_confirmed IN (0, 1)),
    output_rel_path TEXT NOT NULL,
    bundle_sha256 TEXT NOT NULL,
    record_counts_json TEXT NOT NULL DEFAULT '{}',
    warnings_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS security_audit_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    audit_version TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('completed', 'completed_with_findings')),
    critical_count INTEGER NOT NULL DEFAULT 0,
    high_count INTEGER NOT NULL DEFAULT 0,
    medium_count INTEGER NOT NULL DEFAULT 0,
    low_count INTEGER NOT NULL DEFAULT 0,
    info_count INTEGER NOT NULL DEFAULT 0,
    disclaimer TEXT NOT NULL,
    summary_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS security_audit_findings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES security_audit_runs(id) ON DELETE CASCADE,
    finding_key TEXT NOT NULL,
    title TEXT NOT NULL,
    severity TEXT NOT NULL CHECK(
        severity IN ('critical', 'high', 'medium', 'low', 'informational')
    ),
    affected_component TEXT NOT NULL,
    evidence_ref TEXT NOT NULL,
    impact TEXT NOT NULL,
    validation_method TEXT NOT NULL,
    remediation TEXT NOT NULL,
    status TEXT NOT NULL CHECK(
        status IN ('pass_verified', 'finding_open', 'manual_review_needed', 'out_of_scope')
    )
);

CREATE TABLE IF NOT EXISTS release_verification_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    app_version TEXT NOT NULL,
    migration_version TEXT NOT NULL,
    overall_status TEXT NOT NULL CHECK(
        overall_status IN ('passed', 'passed_with_manual_notes', 'failed', 'blocked')
    ),
    passed_count INTEGER NOT NULL DEFAULT 0,
    failed_count INTEGER NOT NULL DEFAULT 0,
    blocked_count INTEGER NOT NULL DEFAULT 0,
    not_run_count INTEGER NOT NULL DEFAULT 0,
    manual_required_count INTEGER NOT NULL DEFAULT 0,
    checks_json TEXT NOT NULL DEFAULT '[]',
    known_limitations_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL
);
