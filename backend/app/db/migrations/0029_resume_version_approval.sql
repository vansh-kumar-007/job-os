-- P7.05A: Formal Resume Version Approval Workflow, Traceability Lineage, Diff Summary & Append-Only Audit Events

ALTER TABLE resume_tailored_versions
    ADD COLUMN parent_version_id INTEGER REFERENCES resume_tailored_versions(id) ON DELETE SET NULL;

ALTER TABLE resume_tailored_versions
    ADD COLUMN jd_extraction_run_id INTEGER REFERENCES jd_extraction_runs(id) ON DELETE SET NULL;

ALTER TABLE resume_tailored_versions
    ADD COLUMN latest_qa_run_id INTEGER REFERENCES pdf_qa_runs(id) ON DELETE SET NULL;

ALTER TABLE resume_tailored_versions
    ADD COLUMN latest_qa_status TEXT CHECK(
        latest_qa_status IS NULL OR latest_qa_status IN (
            'passed',
            'passed_with_warnings',
            'failed',
            'blocked',
            'not_run'
        )
    );

ALTER TABLE resume_tailored_versions
    ADD COLUMN version_status TEXT NOT NULL DEFAULT 'draft' CHECK(
        version_status IN (
            'draft',
            'changes_reviewed',
            'ready_for_qa',
            'qa_passed',
            'qa_warning',
            'approved',
            'released',
            'rejected',
            'needs_revision',
            'superseded'
        )
    );

ALTER TABLE resume_tailored_versions
    ADD COLUMN approved_pdf_sha256 TEXT;

ALTER TABLE resume_tailored_versions
    ADD COLUMN approved_by TEXT;

ALTER TABLE resume_tailored_versions
    ADD COLUMN approved_at TEXT;

ALTER TABLE resume_tailored_versions
    ADD COLUMN released_at TEXT;

ALTER TABLE resume_tailored_versions
    ADD COLUMN linked_application_id INTEGER REFERENCES applications(id) ON DELETE SET NULL;

ALTER TABLE resume_tailored_versions
    ADD COLUMN acknowledged_warnings_json TEXT NOT NULL DEFAULT '[]';

ALTER TABLE resume_tailored_versions
    ADD COLUMN diff_summary_json TEXT;

ALTER TABLE resume_tailored_versions
    ADD COLUMN decision_reason TEXT;

ALTER TABLE resume_tailored_versions
    ADD COLUMN superseded_by_version_id INTEGER REFERENCES resume_tailored_versions(id) ON DELETE SET NULL;

ALTER TABLE resume_tailored_versions
    ADD COLUMN updated_at TEXT;

CREATE INDEX IF NOT EXISTS idx_resume_tailored_versions_status
    ON resume_tailored_versions(job_id, version_status, version_number DESC);

CREATE TABLE IF NOT EXISTS resume_version_approval_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    version_id INTEGER NOT NULL REFERENCES resume_tailored_versions(id) ON DELETE CASCADE,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    event_type TEXT NOT NULL CHECK(
        event_type IN (
            'version_created',
            'changes_reviewed',
            'marked_ready_for_qa',
            'qa_recorded',
            'approved',
            'released',
            'rejected',
            'needs_revision',
            'superseded',
            'approval_invalidated_hash_mismatch'
        )
    ),
    from_status TEXT,
    to_status TEXT NOT NULL,
    actor TEXT NOT NULL DEFAULT 'user',
    qa_run_id INTEGER REFERENCES pdf_qa_runs(id) ON DELETE SET NULL,
    pdf_sha256 TEXT,
    acknowledged_warnings_json TEXT NOT NULL DEFAULT '[]',
    reason TEXT,
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TRIGGER IF NOT EXISTS trg_resume_version_approval_events_immutable_update
BEFORE UPDATE ON resume_version_approval_events
BEGIN
    SELECT RAISE(ABORT, 'resume_version_approval_events is append-only and cannot be updated');
END;

CREATE TRIGGER IF NOT EXISTS trg_resume_version_approval_events_immutable_delete
BEFORE DELETE ON resume_version_approval_events
BEGIN
    SELECT RAISE(ABORT, 'resume_version_approval_events is append-only and cannot be deleted');
END;

CREATE INDEX IF NOT EXISTS idx_resume_version_approval_events_ver
    ON resume_version_approval_events(version_id, id DESC);
