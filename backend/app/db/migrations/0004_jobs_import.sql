-- P2.03: Manual Job Import, Safe URL Fetching Metadata, and Structured Parsing

CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dedup_fingerprint TEXT NOT NULL,
    title TEXT NOT NULL,
    normalized_title TEXT NOT NULL,
    company_name TEXT NOT NULL,
    normalized_company_name TEXT NOT NULL,
    canonical_url TEXT,
    location TEXT,
    work_mode TEXT NOT NULL DEFAULT 'unknown' CHECK(work_mode IN ('remote', 'hybrid', 'onsite', 'unknown')),
    employment_type TEXT NOT NULL DEFAULT 'unknown' CHECK(
        employment_type IN ('full_time', 'internship', 'intern_to_fte', 'contract', 'unknown')
    ),
    yoe_min REAL CHECK(yoe_min IS NULL OR yoe_min >= 0),
    yoe_max REAL CHECK(yoe_max IS NULL OR yoe_max >= 0),
    salary_disclosed INTEGER NOT NULL DEFAULT 0 CHECK(salary_disclosed IN (0, 1)),
    salary_min REAL CHECK(salary_min IS NULL OR salary_min >= 0),
    salary_max REAL CHECK(salary_max IS NULL OR salary_max >= 0),
    salary_currency TEXT,
    salary_period TEXT CHECK(salary_period IS NULL OR salary_period IN ('annual', 'monthly', 'hourly', 'unspecified')),
    min_cgpa REAL CHECK(min_cgpa IS NULL OR min_cgpa >= 0),
    eligible_grad_years_json TEXT NOT NULL DEFAULT '[]',
    allowed_degrees_json TEXT NOT NULL DEFAULT '[]',
    extracted_skills_json TEXT NOT NULL DEFAULT '[]',
    jd_raw_text TEXT NOT NULL,
    jd_parsed_json TEXT NOT NULL DEFAULT '{}',
    import_method TEXT NOT NULL CHECK(import_method IN ('url_fetch', 'manual_paste', 'manual_entry')),
    posted_at TEXT,
    deadline_at TEXT,
    workspace_jd_path TEXT,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS job_sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    source_name TEXT NOT NULL,
    source_url TEXT,
    fetch_status TEXT NOT NULL,
    raw_snapshot_text TEXT,
    fetched_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_jobs_dedup_fingerprint ON jobs(dedup_fingerprint);
CREATE INDEX IF NOT EXISTS idx_jobs_canonical_url ON jobs(canonical_url);
CREATE INDEX IF NOT EXISTS idx_jobs_company_norm ON jobs(normalized_company_name);
CREATE INDEX IF NOT EXISTS idx_job_sources_job_id ON job_sources(job_id);
