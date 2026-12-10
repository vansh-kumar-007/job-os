-- P10.02: Truthful Personalized Outreach & Follow-Up Message Drafter
-- Preserves original generated drafts alongside editable working copies, full version history,
-- evidence/missing-context traceability, and strict manual send confirmation links.

CREATE TABLE IF NOT EXISTS outreach_drafts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    contact_id INTEGER NOT NULL REFERENCES contacts(id) ON DELETE RESTRICT,
    company_id INTEGER REFERENCES companies(id) ON DELETE SET NULL,
    job_id INTEGER REFERENCES jobs(id) ON DELETE SET NULL,
    application_id INTEGER REFERENCES applications(id) ON DELETE SET NULL,
    purpose TEXT NOT NULL CHECK(
        purpose IN (
            'cold_recruiter_intro',
            'cold_hiring_manager_intro',
            'alumni_networking',
            'connection_request',
            'referral_request',
            'job_opportunity_enquiry',
            'application_follow_up',
            'post_application_follow_up',
            'interview_follow_up',
            'thank_you',
            'post_conversation_follow_up',
            'reconnect'
        )
    ),
    channel TEXT NOT NULL CHECK(
        channel IN (
            'email',
            'linkedin_connection',
            'linkedin_message',
            'follow_up'
        )
    ),
    tone TEXT NOT NULL DEFAULT 'professional_direct' CHECK(
        tone IN (
            'professional_direct',
            'warm_conversational',
            'concise',
            'formal'
        )
    ),
    length_preference TEXT NOT NULL DEFAULT 'medium' CHECK(
        length_preference IN ('short', 'medium', 'standard')
    ),
    user_talking_points TEXT,
    generated_subject TEXT,
    generated_body TEXT NOT NULL,
    edited_subject TEXT,
    edited_body TEXT,
    provider TEXT NOT NULL DEFAULT 'deterministic' CHECK(
        provider IN ('deterministic', 'local_llm', 'cloud_llm_with_consent')
    ),
    model_name TEXT,
    agent_run_id INTEGER REFERENCES agent_runs(id) ON DELETE SET NULL,
    evidence_refs_json TEXT NOT NULL DEFAULT '[]',
    missing_context_warnings_json TEXT NOT NULL DEFAULT '[]',
    ungrounded_warnings_json TEXT NOT NULL DEFAULT '[]',
    excluded_claims_json TEXT NOT NULL DEFAULT '[]',
    safety_notices_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'draft' CHECK(
        status IN ('draft', 'edited', 'ready_to_send', 'confirmed_sent', 'archived')
    ),
    confirmed_sent_at TEXT,
    confirmed_interaction_id INTEGER REFERENCES contact_interactions(id) ON DELETE SET NULL,
    generated_sha256 TEXT NOT NULL,
    edited_sha256 TEXT,
    current_version_number INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_outreach_drafts_contact
    ON outreach_drafts(contact_id, updated_at DESC, id DESC);

CREATE INDEX IF NOT EXISTS idx_outreach_drafts_status
    ON outreach_drafts(status, updated_at DESC);

CREATE INDEX IF NOT EXISTS idx_outreach_drafts_job
    ON outreach_drafts(job_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS outreach_draft_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    draft_id INTEGER NOT NULL REFERENCES outreach_drafts(id) ON DELETE CASCADE,
    version_number INTEGER NOT NULL,
    subject_snapshot TEXT,
    body_snapshot TEXT NOT NULL,
    provider TEXT NOT NULL,
    edit_kind TEXT NOT NULL DEFAULT 'generated' CHECK(
        edit_kind IN ('generated', 'manual_edit', 'status_change', 'confirmed_sent')
    ),
    change_note TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(draft_id, version_number)
);

CREATE INDEX IF NOT EXISTS idx_odv_draft_ver
    ON outreach_draft_versions(draft_id, version_number DESC);

CREATE TABLE IF NOT EXISTS outreach_draft_audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    draft_id INTEGER NOT NULL REFERENCES outreach_drafts(id) ON DELETE CASCADE,
    action TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_odal_draft
    ON outreach_draft_audit_logs(draft_id, id DESC);

CREATE TRIGGER IF NOT EXISTS trg_outreach_audit_no_update
BEFORE UPDATE ON outreach_draft_audit_logs
BEGIN
    SELECT RAISE(ABORT, 'outreach_draft_audit_logs is append-only; updates are prohibited');
END;

CREATE TRIGGER IF NOT EXISTS trg_outreach_audit_no_delete
BEFORE DELETE ON outreach_draft_audit_logs
BEGIN
    SELECT RAISE(ABORT, 'outreach_draft_audit_logs is append-only; deletions are prohibited');
END;
