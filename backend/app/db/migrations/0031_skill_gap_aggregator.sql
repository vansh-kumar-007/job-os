-- P8.01: Cross-Job Recurring Skill Gap Aggregator, Canonical Aliases & Stale-Aware Snapshots

CREATE TABLE IF NOT EXISTS skill_normalization_aliases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    raw_phrase TEXT NOT NULL,
    normalized_raw_phrase TEXT NOT NULL UNIQUE,
    canonical_key TEXT NOT NULL,
    canonical_display TEXT NOT NULL,
    linked_skill_id INTEGER REFERENCES skills(id) ON DELETE SET NULL,
    category TEXT NOT NULL DEFAULT 'technical',
    review_status TEXT NOT NULL DEFAULT 'confirmed' CHECK(
        review_status IN ('confirmed', 'needs_review', 'rejected')
    ),
    mapping_confidence TEXT NOT NULL DEFAULT 'high' CHECK(
        mapping_confidence IN ('high', 'medium', 'low', 'manual')
    ),
    source TEXT NOT NULL DEFAULT 'system_seed' CHECK(
        source IN ('system_seed', 'rule_match', 'user_confirmed', 'user_corrected', 'ambiguous_flagged')
    ),
    notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_skill_aliases_canonical
    ON skill_normalization_aliases(canonical_key);

CREATE INDEX IF NOT EXISTS idx_skill_aliases_status
    ON skill_normalization_aliases(review_status);

CREATE TABLE IF NOT EXISTS skill_gap_aggregation_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_run_id INTEGER REFERENCES agent_runs(id) ON DELETE SET NULL,
    job_scope TEXT NOT NULL CHECK(
        job_scope IN ('all', 'active', 'shortlisted', 'applied', 'saved', 'custom')
    ),
    selected_job_ids_json TEXT NOT NULL DEFAULT '[]',
    excluded_statuses_json TEXT NOT NULL DEFAULT '["rejected", "withdrawn", "job_closed"]',
    formula_version TEXT NOT NULL DEFAULT 'gap_priority_v1.0',
    total_jobs_considered INTEGER NOT NULL DEFAULT 0,
    eligible_jobs_count INTEGER NOT NULL DEFAULT 0,
    incomplete_jobs_count INTEGER NOT NULL DEFAULT 0,
    incomplete_jobs_json TEXT NOT NULL DEFAULT '[]',
    source_fingerprint TEXT NOT NULL,
    summary_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_skill_gap_runs_created
    ON skill_gap_aggregation_runs(id DESC);

CREATE TABLE IF NOT EXISTS skill_gap_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    gap_run_id INTEGER NOT NULL REFERENCES skill_gap_aggregation_runs(id) ON DELETE CASCADE,
    canonical_key TEXT NOT NULL,
    display_name TEXT NOT NULL,
    category TEXT NOT NULL,
    matched_skill_id INTEGER REFERENCES skills(id) ON DELETE SET NULL,
    candidate_proficiency TEXT CHECK(
        candidate_proficiency IS NULL OR candidate_proficiency IN ('L0', 'L1', 'L2', 'L3', 'L4', 'L5')
    ),
    evidence_status TEXT NOT NULL CHECK(
        evidence_status IN ('none', 'unverified', 'user_declared', 'verified', 'transferable_only')
    ),
    gap_classification TEXT NOT NULL CHECK(
        gap_classification IN (
            'missing_skill',
            'insufficient_proficiency',
            'insufficient_evidence',
            'already_demonstrated',
            'needs_mapping_review',
            'needs_requirement_review'
        )
    ),
    matching_jobs_count INTEGER NOT NULL DEFAULT 0,
    job_share_pct REAL NOT NULL DEFAULT 0.0,
    mandatory_jobs_count INTEGER NOT NULL DEFAULT 0,
    preferred_jobs_count INTEGER NOT NULL DEFAULT 0,
    optional_jobs_count INTEGER NOT NULL DEFAULT 0,
    needs_review_jobs_count INTEGER NOT NULL DEFAULT 0,
    expected_level TEXT,
    priority_score REAL NOT NULL DEFAULT 0.0,
    priority_tier TEXT NOT NULL CHECK(
        priority_tier IN ('critical', 'high', 'medium', 'low', 'none')
    ),
    priority_explanation TEXT NOT NULL,
    factor_breakdown_json TEXT NOT NULL DEFAULT '{}',
    aliases_found_json TEXT NOT NULL DEFAULT '[]',
    contributing_jobs_json TEXT NOT NULL DEFAULT '[]',
    evidence_refs_json TEXT NOT NULL DEFAULT '[]',
    UNIQUE(gap_run_id, canonical_key)
);

CREATE INDEX IF NOT EXISTS idx_skill_gap_items_run_score
    ON skill_gap_items(gap_run_id, priority_score DESC, matching_jobs_count DESC);
