-- P5.04: Deterministic Project-to-Job Relevance Ranking & Tailoring Traceability

CREATE TABLE IF NOT EXISTS job_project_ranking_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    formula_version TEXT NOT NULL DEFAULT 'proj_rank_v1.0',
    ranking_status TEXT NOT NULL CHECK(
        ranking_status IN ('ranked', 'no_strong_match', 'unavailable_no_analyzed_projects')
    ),
    analyzed_repos_considered INTEGER NOT NULL DEFAULT 0,
    top_recommended_count INTEGER NOT NULL DEFAULT 0,
    portfolio_skill_gaps_json TEXT NOT NULL DEFAULT '[]',
    tailoring_brief_json TEXT NOT NULL DEFAULT '{}',
    evaluated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS job_project_rankings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES job_project_ranking_runs(id) ON DELETE CASCADE,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    repository_id INTEGER NOT NULL REFERENCES github_repositories(id) ON DELETE CASCADE,
    snapshot_id INTEGER NOT NULL REFERENCES project_analysis_snapshots(id) ON DELETE CASCADE,
    rank_position INTEGER NOT NULL,
    relevance_score REAL NOT NULL CHECK(relevance_score >= 0.0 AND relevance_score <= 100.0),
    tier TEXT NOT NULL CHECK(tier IN ('strong_match', 'moderate_match', 'weak_match', 'low_relevance')),
    recommended_for_resume INTEGER NOT NULL DEFAULT 0 CHECK(recommended_for_resume IN (0, 1)),
    matched_requirements_json TEXT NOT NULL DEFAULT '[]',
    partial_matches_json TEXT NOT NULL DEFAULT '[]',
    missing_requirements_json TEXT NOT NULL DEFAULT '[]',
    verified_talking_points_json TEXT NOT NULL DEFAULT '[]',
    caution_notes_json TEXT NOT NULL DEFAULT '[]',
    explanation_summary TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS job_project_ranking_factors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ranking_id INTEGER NOT NULL REFERENCES job_project_rankings(id) ON DELETE CASCADE,
    factor_key TEXT NOT NULL,
    factor_label TEXT NOT NULL,
    max_weight REAL NOT NULL,
    earned_points REAL NOT NULL,
    evidence_items_json TEXT NOT NULL DEFAULT '[]',
    missing_items_json TEXT NOT NULL DEFAULT '[]',
    explanation TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_proj_rank_runs_job ON job_project_ranking_runs(job_id, evaluated_at DESC);
CREATE INDEX IF NOT EXISTS idx_proj_rankings_run ON job_project_rankings(run_id, rank_position ASC);
CREATE INDEX IF NOT EXISTS idx_proj_rank_factors_ranking ON job_project_ranking_factors(ranking_id);
