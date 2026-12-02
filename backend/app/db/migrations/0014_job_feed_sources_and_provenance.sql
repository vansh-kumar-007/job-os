-- P4.02: Permitted Free Job Feed Connectors & Unified Multi-Source Provenance

CREATE TABLE IF NOT EXISTS job_feed_sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    provider TEXT NOT NULL UNIQUE CHECK(
        provider IN ('remotive', 'himalayas', 'jobicy', 'the_muse', 'adzuna_in')
    ),
    display_name TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 0 CHECK(enabled IN (0, 1)),
    availability_status TEXT NOT NULL DEFAULT 'available' CHECK(
        availability_status IN ('available', 'optional_credentials_required', 'blocked', 'disabled')
    ),
    availability_reason TEXT,
    base_url TEXT NOT NULL,
    docs_url TEXT NOT NULL,
    attribution_text TEXT NOT NULL,
    attribution_url TEXT NOT NULL,
    requires_key INTEGER NOT NULL DEFAULT 0 CHECK(requires_key IN (0, 1)),
    optional_key_supported INTEGER NOT NULL DEFAULT 0 CHECK(optional_key_supported IN (0, 1)),
    rate_limit_rule_json TEXT NOT NULL DEFAULT '{}',
    default_query_json TEXT NOT NULL DEFAULT '{}',
    last_sync_attempt_at TEXT,
    last_successful_sync_at TEXT,
    last_error TEXT,
    last_rate_limit_reset_at TEXT,
    last_available_count INTEGER,
    syncs_today_count INTEGER NOT NULL DEFAULT 0,
    syncs_today_date TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS feed_sync_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id INTEGER NOT NULL REFERENCES job_feed_sources(id) ON DELETE CASCADE,
    provider TEXT NOT NULL CHECK(
        provider IN ('remotive', 'himalayas', 'jobicy', 'the_muse', 'adzuna_in')
    ),
    mode TEXT NOT NULL CHECK(mode IN ('test', 'search_preview', 'sync')),
    status TEXT NOT NULL CHECK(
        status IN ('running', 'completed', 'partial_success', 'failed', 'rate_limited', 'blocked')
    ),
    query_params_json TEXT NOT NULL DEFAULT '{}',
    started_at TEXT NOT NULL,
    finished_at TEXT,
    total_retrieved INTEGER NOT NULL DEFAULT 0,
    after_local_filter_count INTEGER NOT NULL DEFAULT 0,
    new_count INTEGER NOT NULL DEFAULT 0,
    updated_count INTEGER NOT NULL DEFAULT 0,
    unchanged_count INTEGER NOT NULL DEFAULT 0,
    duplicate_count INTEGER NOT NULL DEFAULT 0,
    expired_count INTEGER NOT NULL DEFAULT 0,
    failed_count INTEGER NOT NULL DEFAULT 0,
    error_summary TEXT,
    details_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS job_source_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    job_source_id INTEGER REFERENCES job_sources(id) ON DELETE SET NULL,
    sync_run_id INTEGER REFERENCES feed_sync_runs(id) ON DELETE SET NULL,
    source_provider TEXT NOT NULL,
    external_job_id TEXT NOT NULL,
    requisition_id TEXT,
    source_job_url TEXT,
    apply_url TEXT,
    source_company_name TEXT,
    source_company_id TEXT,
    attribution_text TEXT,
    attribution_url TEXT,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    last_synced_at TEXT NOT NULL,
    source_publication_date TEXT,
    source_expiry_date TEXT,
    source_payload_hash TEXT NOT NULL,
    source_metadata_json TEXT NOT NULL DEFAULT '{}',
    is_active_on_source INTEGER NOT NULL DEFAULT 1 CHECK(is_active_on_source IN (0, 1)),
    user_edited_fields_json TEXT NOT NULL DEFAULT '[]',
    UNIQUE(source_provider, external_job_id)
);

CREATE INDEX IF NOT EXISTS idx_feed_runs_source_started
    ON feed_sync_runs(source_id, started_at DESC);
CREATE INDEX IF NOT EXISTS idx_job_source_links_job
    ON job_source_links(job_id);
CREATE INDEX IF NOT EXISTS idx_job_source_links_provider_ext
    ON job_source_links(source_provider, external_job_id);
CREATE INDEX IF NOT EXISTS idx_job_source_links_req
    ON job_source_links(requisition_id) WHERE requisition_id IS NOT NULL;
