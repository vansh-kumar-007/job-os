-- P10.01: Professional Contact Manager, Multi-Opportunity Links, Deduplication, Chronological Interaction History & Follow-Up Integration

CREATE TABLE IF NOT EXISTS contacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    current_title TEXT,
    organization_name TEXT,
    primary_company_id INTEGER REFERENCES companies(id) ON DELETE SET NULL,
    category TEXT NOT NULL CHECK(
        category IN (
            'recruiter',
            'hiring_manager',
            'alumni',
            'employee',
            'referral_contact',
            'mentor',
            'other'
        )
    ),
    email TEXT,
    normalized_email TEXT,
    linkedin_url TEXT,
    normalized_linkedin_slug TEXT,
    other_url TEXT,
    phone TEXT,
    location_or_timezone TEXT,
    discovery_source TEXT,
    relationship_context TEXT,
    private_notes TEXT,
    preferred_channel TEXT NOT NULL DEFAULT 'email' CHECK(
        preferred_channel IN (
            'email',
            'linkedin_message',
            'linkedin_connection',
            'phone',
            'in_person',
            'other'
        )
    ),
    relationship_status TEXT NOT NULL DEFAULT 'new' CHECK(
        relationship_status IN (
            'new',
            'not_contacted',
            'contacted',
            'connected',
            'responded',
            'in_conversation',
            'referral_discussed',
            'not_interested',
            'do_not_contact',
            'archived'
        )
    ),
    do_not_contact INTEGER NOT NULL DEFAULT 0 CHECK(do_not_contact IN (0, 1)),
    do_not_contact_reason TEXT,
    last_interaction_at TEXT,
    last_interaction_channel TEXT,
    next_follow_up_date TEXT,
    merged_into_contact_id INTEGER REFERENCES contacts(id) ON DELETE SET NULL,
    is_archived INTEGER NOT NULL DEFAULT 0 CHECK(is_archived IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_contacts_norm_email
    ON contacts(normalized_email) WHERE normalized_email IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_contacts_norm_linkedin
    ON contacts(normalized_linkedin_slug) WHERE normalized_linkedin_slug IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_contacts_status_dnc
    ON contacts(relationship_status, do_not_contact, is_archived, updated_at DESC);

CREATE INDEX IF NOT EXISTS idx_contacts_company
    ON contacts(primary_company_id);

CREATE TABLE IF NOT EXISTS contact_opportunity_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    contact_id INTEGER NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
    company_id INTEGER REFERENCES companies(id) ON DELETE SET NULL,
    job_id INTEGER REFERENCES jobs(id) ON DELETE SET NULL,
    application_id INTEGER REFERENCES applications(id) ON DELETE SET NULL,
    relationship_role TEXT,
    context_note TEXT,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_col_contact
    ON contact_opportunity_links(contact_id, is_active);

CREATE INDEX IF NOT EXISTS idx_col_job_company
    ON contact_opportunity_links(job_id, company_id);

CREATE TABLE IF NOT EXISTS contact_status_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    contact_id INTEGER NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
    from_status TEXT,
    to_status TEXT NOT NULL,
    reason TEXT,
    actor TEXT NOT NULL DEFAULT 'user',
    changed_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_csh_contact
    ON contact_status_history(contact_id, id DESC);

CREATE TABLE IF NOT EXISTS contact_interactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    contact_id INTEGER NOT NULL REFERENCES contacts(id) ON DELETE RESTRICT,
    company_id INTEGER REFERENCES companies(id) ON DELETE SET NULL,
    job_id INTEGER REFERENCES jobs(id) ON DELETE SET NULL,
    application_id INTEGER REFERENCES applications(id) ON DELETE SET NULL,
    outreach_draft_id INTEGER,
    interaction_at TEXT NOT NULL,
    channel TEXT NOT NULL CHECK(
        channel IN (
            'email',
            'linkedin_message',
            'linkedin_connection',
            'phone',
            'meeting',
            'other'
        )
    ),
    direction TEXT NOT NULL CHECK(direction IN ('outgoing', 'incoming', 'bidirectional')),
    interaction_type TEXT NOT NULL CHECK(
        interaction_type IN (
            'email_sent',
            'email_received',
            'linkedin_message_sent',
            'linkedin_response_received',
            'connection_request',
            'phone_call',
            'meeting',
            'referral_discussion',
            'interview_conversation',
            'follow_up',
            'other'
        )
    ),
    summary TEXT NOT NULL,
    private_notes TEXT,
    outcome TEXT,
    follow_up_required INTEGER NOT NULL DEFAULT 0 CHECK(follow_up_required IN (0, 1)),
    follow_up_id INTEGER REFERENCES follow_ups(id) ON DELETE SET NULL,
    is_edited INTEGER NOT NULL DEFAULT 0 CHECK(is_edited IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ci_contact_time
    ON contact_interactions(contact_id, interaction_at DESC, id DESC);

CREATE TABLE IF NOT EXISTS contact_interaction_audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    interaction_id INTEGER NOT NULL REFERENCES contact_interactions(id) ON DELETE CASCADE,
    contact_id INTEGER NOT NULL REFERENCES contacts(id) ON DELETE RESTRICT,
    action TEXT NOT NULL,
    previous_snapshot_json TEXT NOT NULL DEFAULT '{}',
    new_snapshot_json TEXT NOT NULL DEFAULT '{}',
    reason TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_cial_interaction
    ON contact_interaction_audit_logs(interaction_id, id DESC);

CREATE TABLE IF NOT EXISTS contact_dedup_decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    survivor_contact_id INTEGER NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
    merged_contact_id INTEGER NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
    decision TEXT NOT NULL CHECK(decision IN ('merged', 'marked_distinct')),
    match_reasons_json TEXT NOT NULL DEFAULT '[]',
    merged_snapshot_json TEXT NOT NULL DEFAULT '{}',
    notes TEXT,
    decided_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_cdd_pair
    ON contact_dedup_decisions(survivor_contact_id, merged_contact_id);

-- Extend existing P2.09 follow_ups cleanly without duplicating follow-up infrastructure
ALTER TABLE follow_ups ADD COLUMN contact_id INTEGER REFERENCES contacts(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_follow_ups_contact
    ON follow_ups(contact_id, base_status);

-- Append-only guards for interaction corrections & contact status history
CREATE TRIGGER IF NOT EXISTS trg_contact_status_hist_no_update
BEFORE UPDATE ON contact_status_history
BEGIN
    SELECT RAISE(ABORT, 'contact_status_history is append-only; updates are prohibited');
END;

CREATE TRIGGER IF NOT EXISTS trg_contact_status_hist_no_delete
BEFORE DELETE ON contact_status_history
BEGIN
    SELECT RAISE(ABORT, 'contact_status_history is append-only; deletions are prohibited');
END;

CREATE TRIGGER IF NOT EXISTS trg_contact_int_audit_no_update
BEFORE UPDATE ON contact_interaction_audit_logs
BEGIN
    SELECT RAISE(ABORT, 'contact_interaction_audit_logs is append-only; updates are prohibited');
END;

CREATE TRIGGER IF NOT EXISTS trg_contact_int_audit_no_delete
BEFORE DELETE ON contact_interaction_audit_logs
BEGIN
    SELECT RAISE(ABORT, 'contact_interaction_audit_logs is append-only; deletions are prohibited');
END;
