-- P5.03: Static Project Code, Dependency, Test, Commit & README Claim Analysis + P5.04 Contribution Tracking

CREATE TABLE IF NOT EXISTS project_analysis_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    repository_id INTEGER NOT NULL REFERENCES github_repositories(id) ON DELETE CASCADE,
    snapshot_version INTEGER NOT NULL CHECK(snapshot_version >= 1),
    commit_sha TEXT,
    commit_date TEXT,
    commit_message TEXT,
    analyzer_version TEXT NOT NULL DEFAULT 'analyzer_v1.0',
    total_files INTEGER NOT NULL DEFAULT 0,
    total_loc INTEGER NOT NULL DEFAULT 0,
    primary_architecture TEXT,
    detected_frameworks_json TEXT NOT NULL DEFAULT '[]',
    detected_databases_json TEXT NOT NULL DEFAULT '[]',
    entry_points_json TEXT NOT NULL DEFAULT '[]',
    api_endpoints_count INTEGER NOT NULL DEFAULT 0,
    has_frontend INTEGER NOT NULL DEFAULT 0 CHECK(has_frontend IN (0, 1)),
    has_backend INTEGER NOT NULL DEFAULT 0 CHECK(has_backend IN (0, 1)),
    has_docker INTEGER NOT NULL DEFAULT 0 CHECK(has_docker IN (0, 1)),
    has_ci INTEGER NOT NULL DEFAULT 0 CHECK(has_ci IN (0, 1)),
    test_status_note TEXT NOT NULL,
    file_hashes_json TEXT NOT NULL DEFAULT '{}',
    diff_from_previous_json TEXT NOT NULL DEFAULT '{}',
    readme_present INTEGER NOT NULL DEFAULT 0 CHECK(readme_present IN (0, 1)),
    readme_sha256 TEXT,
    overall_evidence_confidence TEXT NOT NULL DEFAULT 'medium' CHECK(
        overall_evidence_confidence IN ('high', 'medium', 'low')
    ),
    summary_text TEXT NOT NULL DEFAULT '',
    analyzed_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(repository_id, snapshot_version)
);

CREATE TABLE IF NOT EXISTS project_languages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_id INTEGER NOT NULL REFERENCES project_analysis_snapshots(id) ON DELETE CASCADE,
    language TEXT NOT NULL,
    file_count INTEGER NOT NULL DEFAULT 0,
    byte_count INTEGER NOT NULL DEFAULT 0,
    loc_count INTEGER NOT NULL DEFAULT 0,
    pct REAL NOT NULL DEFAULT 0.0
);

CREATE TABLE IF NOT EXISTS project_dependencies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_id INTEGER NOT NULL REFERENCES project_analysis_snapshots(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    canonical_name TEXT NOT NULL,
    version_spec TEXT,
    scope TEXT NOT NULL DEFAULT 'runtime' CHECK(scope IN ('runtime', 'dev', 'optional')),
    package_manager TEXT NOT NULL,
    manifest_rel_path TEXT NOT NULL,
    used_in_code INTEGER NOT NULL DEFAULT 0 CHECK(used_in_code IN (0, 1)),
    import_evidence_json TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS project_test_evidence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_id INTEGER NOT NULL REFERENCES project_analysis_snapshots(id) ON DELETE CASCADE,
    framework TEXT NOT NULL,
    category TEXT NOT NULL CHECK(
        category IN ('unit', 'integration', 'e2e', 'ci_workflow', 'coverage_config', 'test_docs')
    ),
    file_rel_path TEXT NOT NULL,
    execution_status TEXT NOT NULL DEFAULT 'not_executed_static_only' CHECK(
        execution_status = 'not_executed_static_only'
    )
);

CREATE TABLE IF NOT EXISTS project_readme_claims (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_id INTEGER NOT NULL REFERENCES project_analysis_snapshots(id) ON DELETE CASCADE,
    claim_type TEXT NOT NULL CHECK(
        claim_type IN ('technology', 'feature', 'architecture', 'deployment', 'performance', 'testing')
    ),
    section_name TEXT,
    claim_text TEXT NOT NULL,
    extracted_keywords_json TEXT NOT NULL DEFAULT '[]',
    verification_status TEXT NOT NULL CHECK(
        verification_status IN (
            'supported_by_code',
            'partially_supported',
            'no_evidence_found',
            'potentially_inconsistent',
            'requires_manual_review'
        )
    ),
    confidence TEXT NOT NULL DEFAULT 'medium' CHECK(confidence IN ('high', 'medium', 'low')),
    evidence_summary TEXT NOT NULL,
    evidence_refs_json TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS project_code_evidence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_id INTEGER NOT NULL REFERENCES project_analysis_snapshots(id) ON DELETE CASCADE,
    evidence_type TEXT NOT NULL,
    symbol_or_topic TEXT NOT NULL,
    file_rel_path TEXT NOT NULL,
    symbol_name TEXT,
    line_start INTEGER,
    line_end INTEGER,
    explanation TEXT NOT NULL,
    confidence TEXT NOT NULL DEFAULT 'high' CHECK(confidence IN ('high', 'medium', 'low'))
);

CREATE TABLE IF NOT EXISTS project_commits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    repository_id INTEGER NOT NULL REFERENCES github_repositories(id) ON DELETE CASCADE,
    snapshot_id INTEGER REFERENCES project_analysis_snapshots(id) ON DELETE SET NULL,
    commit_sha TEXT NOT NULL,
    commit_date TEXT,
    author_name TEXT,
    author_login TEXT,
    message TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'shallow_clone_head' CHECK(source IN ('github_api', 'shallow_clone_head')),
    is_shallow_history_only INTEGER NOT NULL DEFAULT 1 CHECK(is_shallow_history_only IN (0, 1)),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS project_skill_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    repository_id INTEGER NOT NULL REFERENCES github_repositories(id) ON DELETE CASCADE,
    skill_id INTEGER REFERENCES skills(id) ON DELETE SET NULL,
    skill_name TEXT NOT NULL,
    canonical_name TEXT NOT NULL,
    detected_from TEXT NOT NULL CHECK(detected_from IN ('ast_import', 'dependency_manifest', 'both', 'manual')),
    evidence_excerpt TEXT,
    evidence_file_path TEXT,
    user_confirmed INTEGER NOT NULL DEFAULT 0 CHECK(user_confirmed IN (0, 1)),
    skill_evidence_id INTEGER REFERENCES skill_evidence(id) ON DELETE SET NULL,
    confirmed_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(repository_id, canonical_name)
);

CREATE TABLE IF NOT EXISTS project_contributions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    repository_id INTEGER NOT NULL UNIQUE REFERENCES github_repositories(id) ON DELETE CASCADE,
    ownership_type TEXT NOT NULL DEFAULT 'unconfirmed' CHECK(
        ownership_type IN ('sole_author', 'primary_maintainer', 'contributor', 'team_project', 'unconfirmed')
    ),
    user_role TEXT,
    personal_responsibilities_json TEXT NOT NULL DEFAULT '[]',
    implemented_features_json TEXT NOT NULL DEFAULT '[]',
    completion_status TEXT NOT NULL DEFAULT 'unknown' CHECK(
        completion_status IN ('completed', 'in_progress', 'prototype', 'archived', 'unknown')
    ),
    verified_metrics_notes TEXT,
    confirmed_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_proj_snapshots_repo_ver ON project_analysis_snapshots(repository_id, snapshot_version DESC);
CREATE INDEX IF NOT EXISTS idx_proj_deps_snap ON project_dependencies(snapshot_id, used_in_code);
CREATE INDEX IF NOT EXISTS idx_proj_claims_snap ON project_readme_claims(snapshot_id, verification_status);
CREATE INDEX IF NOT EXISTS idx_proj_ev_snap ON project_code_evidence(snapshot_id, evidence_type);
CREATE INDEX IF NOT EXISTS idx_proj_skills_repo ON project_skill_links(repository_id, user_confirmed);
