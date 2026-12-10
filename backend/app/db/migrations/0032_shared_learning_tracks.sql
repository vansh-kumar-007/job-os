-- P8.02: Deduplicated Shared Skill Learning Tracks Engine (One Canonical Skill -> One Track -> Many Jobs)

CREATE TABLE IF NOT EXISTS learning_tracks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    canonical_key TEXT NOT NULL,
    skill_id INTEGER REFERENCES skills(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    description TEXT,
    track_scope TEXT NOT NULL DEFAULT 'core',
    target_level TEXT NOT NULL DEFAULT 'L3' CHECK(
        target_level IN ('L1', 'L2', 'L3', 'L4', 'L5')
    ),
    status TEXT NOT NULL DEFAULT 'not_started' CHECK(
        status IN ('not_started', 'in_progress', 'paused', 'completed', 'archived')
    ),
    estimated_hours REAL NOT NULL DEFAULT 0.0 CHECK(estimated_hours >= 0),
    is_starter_authored INTEGER NOT NULL DEFAULT 0 CHECK(is_starter_authored IN (0, 1)),
    notes TEXT,
    started_at TEXT,
    completed_at TEXT,
    archived_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(canonical_key, track_scope)
);

CREATE INDEX IF NOT EXISTS idx_learning_tracks_status
    ON learning_tracks(status, canonical_key);

CREATE TABLE IF NOT EXISTS learning_track_job_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    track_id INTEGER NOT NULL REFERENCES learning_tracks(id) ON DELETE CASCADE,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    requirement_id INTEGER REFERENCES job_requirements(id) ON DELETE SET NULL,
    relevance_classification TEXT NOT NULL DEFAULT 'mandatory' CHECK(
        relevance_classification IN ('mandatory', 'preferred', 'optional', 'needs_review')
    ),
    relevance_reason TEXT,
    is_active_link INTEGER NOT NULL DEFAULT 1 CHECK(is_active_link IN (0, 1)),
    created_at TEXT NOT NULL,
    UNIQUE(track_id, job_id)
);

CREATE INDEX IF NOT EXISTS idx_track_job_links_job
    ON learning_track_job_links(job_id, track_id);

CREATE TABLE IF NOT EXISTS learning_track_modules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    track_id INTEGER NOT NULL REFERENCES learning_tracks(id) ON DELETE CASCADE,
    module_order INTEGER NOT NULL DEFAULT 1 CHECK(module_order >= 1),
    title TEXT NOT NULL,
    learning_objective TEXT NOT NULL,
    description TEXT,
    prerequisite_module_id INTEGER REFERENCES learning_track_modules(id) ON DELETE SET NULL,
    prerequisite_note TEXT,
    estimated_minutes INTEGER NOT NULL DEFAULT 45 CHECK(estimated_minutes >= 5),
    practice_activity TEXT,
    completion_criteria TEXT,
    assessment_slot_label TEXT,
    status TEXT NOT NULL DEFAULT 'not_started' CHECK(
        status IN ('not_started', 'in_progress', 'completed', 'skipped')
    ),
    is_starter_authored INTEGER NOT NULL DEFAULT 0 CHECK(is_starter_authored IN (0, 1)),
    user_notes TEXT,
    completed_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_track_modules_order
    ON learning_track_modules(track_id, module_order ASC, id ASC);

CREATE TABLE IF NOT EXISTS learning_track_resources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    track_id INTEGER NOT NULL REFERENCES learning_tracks(id) ON DELETE CASCADE,
    module_id INTEGER REFERENCES learning_track_modules(id) ON DELETE SET NULL,
    resource_id INTEGER NOT NULL REFERENCES resources(id) ON DELETE CASCADE,
    access_verified_free INTEGER NOT NULL DEFAULT 1 CHECK(access_verified_free = 1),
    user_reviewed INTEGER NOT NULL DEFAULT 0 CHECK(user_reviewed IN (0, 1)),
    usefulness_rating INTEGER CHECK(usefulness_rating IS NULL OR (usefulness_rating >= 1 AND usefulness_rating <= 5)),
    notes TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(track_id, resource_id)
);

CREATE INDEX IF NOT EXISTS idx_track_resources_track
    ON learning_track_resources(track_id, module_id);

CREATE TABLE IF NOT EXISTS learning_track_audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    track_id INTEGER NOT NULL REFERENCES learning_tracks(id) ON DELETE CASCADE,
    action TEXT NOT NULL,
    actor TEXT NOT NULL DEFAULT 'user',
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TRIGGER IF NOT EXISTS trg_learning_track_audit_logs_immutable_update
BEFORE UPDATE ON learning_track_audit_logs
BEGIN
    SELECT RAISE(ABORT, 'learning_track_audit_logs is append-only and cannot be updated');
END;

CREATE TRIGGER IF NOT EXISTS trg_learning_track_audit_logs_immutable_delete
BEFORE DELETE ON learning_track_audit_logs
BEGIN
    SELECT RAISE(ABORT, 'learning_track_audit_logs is append-only and cannot be deleted');
END;

CREATE INDEX IF NOT EXISTS idx_track_audit_track
    ON learning_track_audit_logs(track_id, id DESC);
