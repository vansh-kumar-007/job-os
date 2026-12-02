-- P6.04: Global Resource Manager, Multi-Entity Linking, File SHA-256 Vault, Research Suggestions & Bidirectional 06_Resources Sync

CREATE TABLE IF NOT EXISTS resources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    resource_type TEXT NOT NULL CHECK(
        resource_type IN ('docs', 'course', 'video', 'article', 'practice', 'interview_exp', 'note', 'file')
    ),
    url TEXT,
    canonical_url TEXT,
    local_rel_path TEXT,
    cost_classification TEXT NOT NULL DEFAULT 'unknown' CHECK(
        cost_classification IN ('free', 'free_course_paid_certificate', 'freemium', 'paid', 'unknown')
    ),
    source_origin TEXT NOT NULL DEFAULT 'manual' CHECK(
        source_origin IN ('manual', 'company_research', 'skill_gap', 'certification', 'workspace_import')
    ),
    summary TEXT,
    notes TEXT,
    tags_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'to_review' CHECK(
        status IN ('to_review', 'active', 'in_progress', 'completed', 'archived')
    ),
    is_archived INTEGER NOT NULL DEFAULT 0,
    content_sha256 TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_resources_canonical_url_unique
    ON resources(canonical_url)
    WHERE canonical_url IS NOT NULL;

CREATE TABLE IF NOT EXISTS resource_company_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    resource_id INTEGER NOT NULL REFERENCES resources(id) ON DELETE CASCADE,
    company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    relevance_note TEXT,
    is_pinned INTEGER NOT NULL DEFAULT 0,
    sync_to_workspace INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    UNIQUE(resource_id, company_id)
);

CREATE TABLE IF NOT EXISTS resource_job_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    resource_id INTEGER NOT NULL REFERENCES resources(id) ON DELETE CASCADE,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    UNIQUE(resource_id, job_id)
);

CREATE TABLE IF NOT EXISTS resource_skill_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    resource_id INTEGER NOT NULL REFERENCES resources(id) ON DELETE CASCADE,
    skill_id INTEGER NOT NULL REFERENCES skills(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    UNIQUE(resource_id, skill_id)
);

CREATE TABLE IF NOT EXISTS resource_certification_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    resource_id INTEGER NOT NULL REFERENCES resources(id) ON DELETE CASCADE,
    certification_id INTEGER NOT NULL REFERENCES certifications(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    UNIQUE(resource_id, certification_id)
);

CREATE TABLE IF NOT EXISTS resource_suggestions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    research_source_id INTEGER REFERENCES company_research_sources(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    canonical_url TEXT NOT NULL,
    suggested_type TEXT NOT NULL DEFAULT 'docs',
    cost_classification TEXT NOT NULL DEFAULT 'unknown',
    reason TEXT,
    status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending', 'approved', 'rejected')),
    approved_resource_id INTEGER REFERENCES resources(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    reviewed_at TEXT,
    UNIQUE(company_id, canonical_url)
);

CREATE TABLE IF NOT EXISTS resource_file_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    resource_id INTEGER NOT NULL REFERENCES resources(id) ON DELETE CASCADE,
    original_filename TEXT NOT NULL,
    safe_filename TEXT NOT NULL,
    relative_path TEXT NOT NULL UNIQUE,
    file_extension TEXT NOT NULL,
    mime_type TEXT,
    size_bytes INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    uploaded_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS workspace_sync_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    agent_run_id INTEGER REFERENCES agent_runs(id) ON DELETE SET NULL,
    sync_mode TEXT NOT NULL CHECK(sync_mode IN ('preview', 'apply')),
    status TEXT NOT NULL CHECK(status IN ('succeeded', 'partial_conflict', 'failed', 'repaired')),
    manifest_sha256 TEXT,
    index_sha256 TEXT,
    files_created INTEGER NOT NULL DEFAULT 0,
    files_updated INTEGER NOT NULL DEFAULT 0,
    conflicts_detected INTEGER NOT NULL DEFAULT 0,
    orphaned_files_detected INTEGER NOT NULL DEFAULT 0,
    errors_count INTEGER NOT NULL DEFAULT 0,
    details_json TEXT NOT NULL DEFAULT '{}',
    started_at TEXT NOT NULL,
    completed_at TEXT
);

CREATE TABLE IF NOT EXISTS workspace_sync_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    resource_id INTEGER REFERENCES resources(id) ON DELETE SET NULL,
    relative_path TEXT NOT NULL,
    origin_kind TEXT NOT NULL CHECK(origin_kind IN ('generated_index', 'generated_manifest', 'generated_card', 'uploaded_file', 'user_local_file')),
    item_status TEXT NOT NULL CHECK(
        item_status IN (
            'synced',
            'conflict_local_modified',
            'discovered_untracked',
            'imported_to_db',
            'missing_on_disk',
            'deleted_db_preserved_disk'
        )
    ),
    written_sha256 TEXT,
    disk_sha256 TEXT,
    last_synced_at TEXT NOT NULL,
    UNIQUE(company_id, relative_path)
);

CREATE INDEX IF NOT EXISTS idx_resources_type_cost ON resources(resource_type, cost_classification, is_archived);
CREATE INDEX IF NOT EXISTS idx_res_comp_links_comp ON resource_company_links(company_id);
CREATE INDEX IF NOT EXISTS idx_res_suggestions_comp ON resource_suggestions(company_id, status);
CREATE INDEX IF NOT EXISTS idx_ws_sync_runs_comp ON workspace_sync_runs(company_id, id DESC);
