-- P4.04: Multi-Signal Job Deduplication Queue & Audit Decision Log

CREATE TABLE IF NOT EXISTS dedup_candidates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_a_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    job_b_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    recommended_survivor_job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    confidence_tier TEXT NOT NULL CHECK(
        confidence_tier IN (
            'exact_match',
            'high_confidence_duplicate',
            'possible_duplicate',
            'similar_opportunity',
            'distinct_job'
        )
    ),
    confidence_score REAL NOT NULL CHECK(confidence_score >= 0 AND confidence_score <= 100),
    matched_signals_json TEXT NOT NULL DEFAULT '[]',
    mismatch_blockers_json TEXT NOT NULL DEFAULT '[]',
    differences_json TEXT NOT NULL DEFAULT '{}',
    signal_breakdown_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'pending_review' CHECK(
        status IN ('pending_review', 'merged', 'kept_separate', 'similar_distinct', 'dismissed')
    ),
    decision_note TEXT,
    detected_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    resolved_at TEXT,
    CHECK(job_a_id < job_b_id),
    CHECK(recommended_survivor_job_id = job_a_id OR recommended_survivor_job_id = job_b_id),
    UNIQUE(job_a_id, job_b_id)
);

CREATE TABLE IF NOT EXISTS dedup_decision_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    candidate_id INTEGER REFERENCES dedup_candidates(id) ON DELETE SET NULL,
    survivor_job_id INTEGER REFERENCES jobs(id) ON DELETE SET NULL,
    merged_job_id INTEGER,
    action TEXT NOT NULL CHECK(
        action IN ('auto_linked', 'merged', 'kept_separate', 'similar_distinct', 'dismissed')
    ),
    confidence_tier TEXT NOT NULL,
    confidence_score REAL NOT NULL,
    matched_signals_json TEXT NOT NULL DEFAULT '[]',
    mismatch_blockers_json TEXT NOT NULL DEFAULT '[]',
    moved_records_json TEXT NOT NULL DEFAULT '{}',
    merged_job_snapshot_json TEXT NOT NULL DEFAULT '{}',
    note TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_dedup_candidates_status_score
    ON dedup_candidates(status, confidence_score DESC);
CREATE INDEX IF NOT EXISTS idx_dedup_candidates_jobs
    ON dedup_candidates(job_a_id, job_b_id);
CREATE INDEX IF NOT EXISTS idx_dedup_logs_created
    ON dedup_decision_logs(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_dedup_logs_survivor
    ON dedup_decision_logs(survivor_job_id);
