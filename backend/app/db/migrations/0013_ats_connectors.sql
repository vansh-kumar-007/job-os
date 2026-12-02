-- P4.01: Official/Public ATS Job Discovery Connectors (Greenhouse, Lever, Ashby)

CREATE TABLE IF NOT EXISTS ats_board_sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    provider TEXT NOT NULL CHECK(provider IN ('greenhouse', 'lever', 'ashby')),
    board_identifier TEXT NOT NULL,
    normalized_identifier TEXT NOT NULL,
    ats_region TEXT NOT NULL DEFAULT 'global' CHECK(ats_region IN ('global', 'eu')),
    board_url TEXT,
    enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0, 1)),
    validation_status TEXT NOT NULL DEFAULT 'unvalidated' CHECK(
        validation_status IN ('unvalidated', 'valid', 'invalid', 'error')
    ),
    last_error TEXT,
    last_validated_at TEXT,
    last_sync_attempt_at TEXT,
    last_successful_sync_at TEXT,
    last_posting_count INTEGER,
    notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(provider, normalized_identifier, ats_region)
);

CREATE TABLE IF NOT EXISTS ats_sync_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id INTEGER NOT NULL REFERENCES ats_board_sources(id) ON DELETE CASCADE,
    provider TEXT NOT NULL CHECK(provider IN ('greenhouse', 'lever', 'ashby')),
    mode TEXT NOT NULL CHECK(mode IN ('test', 'preview', 'import')),
    status TEXT NOT NULL CHECK(status IN ('running', 'completed', 'partial_success', 'failed')),
    started_at TEXT NOT NULL,
    finished_at TEXT,
    total_retrieved INTEGER NOT NULL DEFAULT 0,
    new_count INTEGER NOT NULL DEFAULT 0,
    updated_count INTEGER NOT NULL DEFAULT 0,
    unchanged_count INTEGER NOT NULL DEFAULT 0,
    duplicate_count INTEGER NOT NULL DEFAULT 0,
    failed_count INTEGER NOT NULL DEFAULT 0,
    delisted_count INTEGER NOT NULL DEFAULT 0,
    error_summary TEXT,
    details_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS ats_posting_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id INTEGER NOT NULL REFERENCES ats_board_sources(id) ON DELETE CASCADE,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    provider TEXT NOT NULL CHECK(provider IN ('greenhouse', 'lever', 'ashby')),
    external_posting_id TEXT NOT NULL,
    internal_job_id TEXT,
    apply_url TEXT,
    departments_json TEXT NOT NULL DEFAULT '[]',
    offices_json TEXT NOT NULL DEFAULT '[]',
    content_checksum TEXT NOT NULL,
    provider_updated_at TEXT,
    user_edited_fields_json TEXT NOT NULL DEFAULT '[]',
    is_present_on_board INTEGER NOT NULL DEFAULT 1 CHECK(is_present_on_board IN (0, 1)),
    last_sync_run_id INTEGER REFERENCES ats_sync_runs(id) ON DELETE SET NULL,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    UNIQUE(source_id, external_posting_id)
);

CREATE INDEX IF NOT EXISTS idx_ats_sources_company_enabled
    ON ats_board_sources(company_id, enabled);
CREATE INDEX IF NOT EXISTS idx_ats_sources_provider
    ON ats_board_sources(provider, validation_status);
CREATE INDEX IF NOT EXISTS idx_ats_sync_runs_source_started
    ON ats_sync_runs(source_id, started_at DESC);
CREATE INDEX IF NOT EXISTS idx_ats_posting_links_job_id
    ON ats_posting_links(job_id);
CREATE INDEX IF NOT EXISTS idx_ats_posting_links_source_present
    ON ats_posting_links(source_id, is_present_on_board);
