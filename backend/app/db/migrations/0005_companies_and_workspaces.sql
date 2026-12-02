-- P2.04: Company Records, Normalized Deduplication, and Workspace Status Tracking

CREATE TABLE IF NOT EXISTS companies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    normalized_name TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    website_url TEXT,
    careers_url TEXT,
    industry TEXT,
    company_size TEXT,
    hq_location TEXT,
    india_locations_json TEXT NOT NULL DEFAULT '[]',
    priority TEXT NOT NULL DEFAULT 'medium' CHECK(priority IN ('high', 'medium', 'low')),
    workspace_rel_path TEXT NOT NULL,
    workspace_status TEXT NOT NULL DEFAULT 'pending' CHECK(
        workspace_status IN ('pending', 'initialized', 'failed')
    ),
    workspace_error TEXT,
    notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

ALTER TABLE jobs ADD COLUMN company_id INTEGER REFERENCES companies(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_companies_norm_name ON companies(normalized_name);
CREATE INDEX IF NOT EXISTS idx_companies_priority ON companies(priority);
CREATE INDEX IF NOT EXISTS idx_jobs_company_id ON jobs(company_id);
