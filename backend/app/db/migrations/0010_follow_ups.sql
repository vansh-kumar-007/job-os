-- Migration 0010: Follow-up dates, reminders, and timezone-aware action queue (P2.09)

CREATE TABLE IF NOT EXISTS follow_ups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id INTEGER REFERENCES applications(id) ON DELETE CASCADE,
    company_id INTEGER REFERENCES companies(id) ON DELETE SET NULL,
    contact_name TEXT,
    title TEXT NOT NULL,
    description TEXT,
    due_date TEXT NOT NULL,
    due_time TEXT,
    reminder_type TEXT NOT NULL CHECK (
        reminder_type IN (
            'application_follow_up',
            'assessment_deadline',
            'interview_prep',
            'recruiter_ping',
            'general'
        )
    ),
    priority TEXT NOT NULL DEFAULT 'medium' CHECK (priority IN ('high', 'medium', 'low')),
    base_status TEXT NOT NULL DEFAULT 'open' CHECK (
        base_status IN ('open', 'completed', 'dismissed', 'snoozed')
    ),
    snoozed_until TEXT,
    source_event_id INTEGER REFERENCES application_events(id) ON DELETE SET NULL,
    dedup_key TEXT,
    stale_flag INTEGER NOT NULL DEFAULT 0,
    stale_reason TEXT,
    completed_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_follow_ups_due_date
    ON follow_ups(due_date, base_status);

CREATE INDEX IF NOT EXISTS idx_follow_ups_app
    ON follow_ups(application_id, base_status);

CREATE INDEX IF NOT EXISTS idx_follow_ups_company
    ON follow_ups(company_id, base_status);

CREATE UNIQUE INDEX IF NOT EXISTS idx_follow_ups_active_dedup
    ON follow_ups(dedup_key)
    WHERE dedup_key IS NOT NULL AND base_status IN ('open', 'snoozed');
