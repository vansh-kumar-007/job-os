-- P7.05B: Evidence-Backed Job-Specific Cover Letter Generator & Immutable Audit History

CREATE TABLE IF NOT EXISTS cover_letters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    company_id INTEGER REFERENCES companies(id) ON DELETE SET NULL,
    tailored_version_id INTEGER REFERENCES resume_tailored_versions(id) ON DELETE SET NULL,
    agent_run_id INTEGER REFERENCES agent_runs(id) ON DELETE SET NULL,
    version_number INTEGER NOT NULL CHECK(version_number >= 1),
    tone TEXT NOT NULL DEFAULT 'professional_direct' CHECK(
        tone IN ('professional_direct', 'confident_natural', 'concise')
    ),
    provider TEXT NOT NULL DEFAULT 'deterministic',
    model_name TEXT,
    candidate_name TEXT,
    user_motivation TEXT,
    generated_content_md TEXT NOT NULL,
    generated_content_txt TEXT NOT NULL,
    user_edited_content_md TEXT,
    generated_sha256 TEXT NOT NULL,
    edited_sha256 TEXT,
    evidence_manifest_json TEXT NOT NULL DEFAULT '[]',
    company_claims_json TEXT NOT NULL DEFAULT '[]',
    ungrounded_sentences_json TEXT NOT NULL DEFAULT '[]',
    warnings_json TEXT NOT NULL DEFAULT '[]',
    review_status TEXT NOT NULL DEFAULT 'draft' CHECK(
        review_status IN ('draft', 'reviewed', 'approved', 'rejected')
    ),
    approved_by_user INTEGER NOT NULL DEFAULT 0 CHECK(approved_by_user IN (0, 1)),
    approved_at TEXT,
    linked_application_id INTEGER REFERENCES applications(id) ON DELETE SET NULL,
    artifact_folder_rel_path TEXT NOT NULL,
    markdown_rel_path TEXT NOT NULL,
    text_rel_path TEXT NOT NULL,
    evidence_manifest_rel_path TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(job_id, version_number)
);

CREATE INDEX IF NOT EXISTS idx_cover_letters_job
    ON cover_letters(job_id, version_number DESC);

CREATE TABLE IF NOT EXISTS cover_letter_audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cover_letter_id INTEGER NOT NULL REFERENCES cover_letters(id) ON DELETE CASCADE,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    action TEXT NOT NULL CHECK(
        action IN (
            'generated',
            'user_edited',
            'evidence_checked',
            'approved',
            'rejected',
            'exported'
        )
    ),
    actor TEXT NOT NULL DEFAULT 'user',
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TRIGGER IF NOT EXISTS trg_cover_letter_audit_logs_immutable_update
BEFORE UPDATE ON cover_letter_audit_logs
BEGIN
    SELECT RAISE(ABORT, 'cover_letter_audit_logs is append-only and cannot be updated');
END;

CREATE TRIGGER IF NOT EXISTS trg_cover_letter_audit_logs_immutable_delete
BEFORE DELETE ON cover_letter_audit_logs
BEGIN
    SELECT RAISE(ABORT, 'cover_letter_audit_logs is append-only and cannot be deleted');
END;

CREATE INDEX IF NOT EXISTS idx_cover_letter_audit_letter
    ON cover_letter_audit_logs(cover_letter_id, id DESC);
