-- P2.08: 16-State Application Lifecycle Tracker & Append-Only Event History

CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE RESTRICT,
    company_id INTEGER REFERENCES companies(id) ON DELETE SET NULL,
    attempt_number INTEGER NOT NULL DEFAULT 1 CHECK(attempt_number >= 1),
    job_title_snapshot TEXT NOT NULL,
    company_name_snapshot TEXT NOT NULL,
    application_date TEXT,
    applied_at TEXT,
    application_url TEXT,
    current_status TEXT NOT NULL CHECK(
        current_status IN (
            'discovered',
            'shortlisted',
            'preparing',
            'ready_to_apply',
            'applied',
            'assessment',
            'recruiter_screening',
            'technical_interview',
            'hr_interview',
            'final_round',
            'offer',
            'rejected',
            'ghosted',
            'withdrawn',
            'job_closed',
            'on_hold'
        )
    ),
    outcome_disposition TEXT NOT NULL DEFAULT 'none' CHECK(
        outcome_disposition IN ('none', 'offer_pending', 'offer_accepted', 'offer_declined')
    ),
    attention_flag TEXT NOT NULL DEFAULT 'none' CHECK(
        attention_flag IN ('none', 'no_response', 'deadline_approaching')
    ),
    resume_version_ref TEXT,
    cover_letter_ref TEXT,
    application_source TEXT,
    referral_details TEXT,
    recruiter_contact TEXT,
    assessment_deadline_at TEXT,
    interview_date_at TEXT,
    last_activity_at TEXT NOT NULL,
    next_action TEXT,
    notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(job_id, attempt_number)
);

CREATE TABLE IF NOT EXISTS application_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id INTEGER NOT NULL REFERENCES applications(id) ON DELETE RESTRICT,
    previous_state TEXT CHECK(
        previous_state IS NULL OR previous_state IN (
            'discovered',
            'shortlisted',
            'preparing',
            'ready_to_apply',
            'applied',
            'assessment',
            'recruiter_screening',
            'technical_interview',
            'hr_interview',
            'final_round',
            'offer',
            'rejected',
            'ghosted',
            'withdrawn',
            'job_closed',
            'on_hold'
        )
    ),
    new_state TEXT NOT NULL CHECK(
        new_state IN (
            'discovered',
            'shortlisted',
            'preparing',
            'ready_to_apply',
            'applied',
            'assessment',
            'recruiter_screening',
            'technical_interview',
            'hr_interview',
            'final_round',
            'offer',
            'rejected',
            'ghosted',
            'withdrawn',
            'job_closed',
            'on_hold'
        )
    ),
    event_type TEXT NOT NULL CHECK(
        event_type IN (
            'created',
            'state_transition',
            'note',
            'correction',
            'outcome_decision',
            'assessment',
            'interview',
            'outreach',
            'metadata_update'
        )
    ),
    occurred_at TEXT NOT NULL,
    actor TEXT NOT NULL DEFAULT 'user' CHECK(actor IN ('user', 'system')),
    notes TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}'
);

-- Enforce strict SQLite append-only immutability on application_events
CREATE TRIGGER IF NOT EXISTS trg_application_events_immutable_update
BEFORE UPDATE ON application_events
BEGIN
    SELECT RAISE(ABORT, 'application_events is append-only and cannot be updated');
END;

CREATE TRIGGER IF NOT EXISTS trg_application_events_immutable_delete
BEFORE DELETE ON application_events
BEGIN
    SELECT RAISE(ABORT, 'application_events is append-only and cannot be deleted');
END;

CREATE INDEX IF NOT EXISTS idx_applications_job ON applications(job_id);
CREATE INDEX IF NOT EXISTS idx_applications_company ON applications(company_id);
CREATE INDEX IF NOT EXISTS idx_applications_status ON applications(current_status);
CREATE INDEX IF NOT EXISTS idx_application_events_app ON application_events(application_id, id DESC);
