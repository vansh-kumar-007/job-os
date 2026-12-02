-- P3.01: Covering indexes for deterministic KPI, funnel event-history, and weekly activity queries

CREATE INDEX IF NOT EXISTS idx_jobs_active_created
    ON jobs(is_active, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_apps_status_activity
    ON applications(current_status, last_activity_at DESC);

CREATE INDEX IF NOT EXISTS idx_app_events_app_state
    ON application_events(application_id, new_state);

CREATE INDEX IF NOT EXISTS idx_app_events_occurred
    ON application_events(occurred_at DESC);

CREATE INDEX IF NOT EXISTS idx_follow_ups_completed_at
    ON follow_ups(completed_at DESC)
    WHERE completed_at IS NOT NULL;
