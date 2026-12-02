-- P5.02: GitHub REST API Repository Discovery, Rate-Limit Telemetry & Shallow Clone Manager

CREATE TABLE IF NOT EXISTS github_accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    profile_url TEXT NOT NULL,
    avatar_url TEXT,
    bio TEXT,
    public_repos_count INTEGER NOT NULL DEFAULT 0,
    followers_count INTEGER NOT NULL DEFAULT 0,
    following_count INTEGER NOT NULL DEFAULT 0,
    connection_status TEXT NOT NULL DEFAULT 'disconnected' CHECK(
        connection_status IN ('connected', 'rate_limited', 'error', 'disconnected')
    ),
    auth_mode TEXT NOT NULL DEFAULT 'public' CHECK(
        auth_mode IN ('public', 'token_configured')
    ),
    last_error TEXT,
    last_rate_limit_limit INTEGER,
    last_rate_limit_remaining INTEGER,
    last_rate_limit_reset_at TEXT,
    last_scan_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS github_repositories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id INTEGER NOT NULL REFERENCES github_accounts(id) ON DELETE CASCADE,
    github_repo_id INTEGER NOT NULL,
    owner TEXT NOT NULL,
    name TEXT NOT NULL,
    full_name TEXT NOT NULL UNIQUE,
    description TEXT,
    html_url TEXT NOT NULL,
    clone_url TEXT NOT NULL,
    default_branch TEXT NOT NULL DEFAULT 'main',
    primary_language TEXT,
    languages_json TEXT NOT NULL DEFAULT '{}',
    topics_json TEXT NOT NULL DEFAULT '[]',
    stars INTEGER NOT NULL DEFAULT 0,
    forks INTEGER NOT NULL DEFAULT 0,
    open_issues INTEGER NOT NULL DEFAULT 0,
    size_kb INTEGER NOT NULL DEFAULT 0,
    is_fork INTEGER NOT NULL DEFAULT 0 CHECK(is_fork IN (0, 1)),
    is_archived INTEGER NOT NULL DEFAULT 0 CHECK(is_archived IN (0, 1)),
    is_private INTEGER NOT NULL DEFAULT 0 CHECK(is_private IN (0, 1)),
    license_spdx TEXT,
    license_name TEXT,
    repo_created_at TEXT,
    repo_updated_at TEXT,
    pushed_at TEXT,
    category TEXT NOT NULL DEFAULT 'other' CHECK(
        category IN (
            'ai_ml',
            'llm_applied_ai',
            'backend',
            'frontend',
            'full_stack',
            'data_science',
            'automation',
            'developer_tools',
            'other'
        )
    ),
    category_manual_override INTEGER NOT NULL DEFAULT 0 CHECK(category_manual_override IN (0, 1)),
    selected_for_clone INTEGER NOT NULL DEFAULT 0 CHECK(selected_for_clone IN (0, 1)),
    excluded INTEGER NOT NULL DEFAULT 0 CHECK(excluded IN (0, 1)),
    important INTEGER NOT NULL DEFAULT 0 CHECK(important IN (0, 1)),
    recent_commits_json TEXT NOT NULL DEFAULT '[]',
    last_discovered_at TEXT NOT NULL,
    last_scanned_at TEXT,
    last_analyzed_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS github_clone_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    repository_id INTEGER NOT NULL UNIQUE REFERENCES github_repositories(id) ON DELETE CASCADE,
    clone_rel_path TEXT NOT NULL UNIQUE,
    clone_status TEXT NOT NULL DEFAULT 'not_cloned' CHECK(
        clone_status IN ('not_cloned', 'cloned', 'updating', 'dirty', 'missing_on_disk', 'error')
    ),
    clone_depth INTEGER NOT NULL DEFAULT 1,
    shallow_branch TEXT,
    head_commit_sha TEXT,
    head_commit_date TEXT,
    head_commit_message TEXT,
    is_dirty_tree INTEGER NOT NULL DEFAULT 0 CHECK(is_dirty_tree IN (0, 1)),
    disk_size_bytes INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    cloned_at TEXT,
    last_updated_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS github_scan_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id INTEGER REFERENCES github_accounts(id) ON DELETE SET NULL,
    repository_id INTEGER REFERENCES github_repositories(id) ON DELETE SET NULL,
    run_kind TEXT NOT NULL CHECK(
        run_kind IN (
            'discover_account',
            'refresh_repo',
            'clone_repo',
            'update_clone',
            'remove_clone',
            'analyze_repo'
        )
    ),
    status TEXT NOT NULL CHECK(
        status IN ('running', 'completed', 'partial_success', 'rate_limited', 'failed')
    ),
    discovered_count INTEGER NOT NULL DEFAULT 0,
    cloned_count INTEGER NOT NULL DEFAULT 0,
    updated_count INTEGER NOT NULL DEFAULT 0,
    failed_count INTEGER NOT NULL DEFAULT 0,
    rate_limit_remaining INTEGER,
    rate_limit_reset_at TEXT,
    error_summary TEXT,
    details_json TEXT NOT NULL DEFAULT '{}',
    started_at TEXT NOT NULL,
    finished_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_gh_repos_account ON github_repositories(account_id, pushed_at DESC);
CREATE INDEX IF NOT EXISTS idx_gh_repos_flags ON github_repositories(selected_for_clone, excluded, important);
CREATE INDEX IF NOT EXISTS idx_gh_scans_started ON github_scan_runs(started_at DESC);
