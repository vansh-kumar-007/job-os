-- P12.01: Career & Conversion Analytics Role Classification Overrides & Query Indexes (Forward-Only)

CREATE TABLE IF NOT EXISTS job_role_classifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL UNIQUE REFERENCES jobs(id) ON DELETE CASCADE,
    role_category TEXT NOT NULL CHECK(
        role_category IN (
            'Software Engineering',
            'Backend Development',
            'Python Development',
            'AI/ML',
            'Data/Analytics',
            'Full-Stack / Web',
            'Other',
            'Unclassified'
        )
    ),
    classification_source TEXT NOT NULL DEFAULT 'user_override' CHECK(
        classification_source IN ('auto_keyword', 'user_override')
    ),
    confidence TEXT NOT NULL DEFAULT 'medium' CHECK(
        confidence IN ('high', 'medium', 'low')
    ),
    original_title_snapshot TEXT NOT NULL,
    reason TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_job_role_classifications_cat
    ON job_role_classifications(role_category);

CREATE INDEX IF NOT EXISTS idx_app_events_app_occurred
    ON application_events(application_id, occurred_at);

CREATE INDEX IF NOT EXISTS idx_contact_interactions_app_dir_ts
    ON contact_interactions(application_id, direction, interaction_at);

CREATE INDEX IF NOT EXISTS idx_sub_verifications_app_state
    ON submission_verifications(application_id, verification_state, updated_at);
