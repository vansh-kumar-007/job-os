-- P3.03: SQLite FTS5 synchronized full-text search for jobs and normalized search indexes

CREATE VIRTUAL TABLE IF NOT EXISTS jobs_fts USING fts5(
    job_id UNINDEXED,
    title,
    company_name,
    location,
    extracted_skills,
    jd_raw_text,
    tokenize = 'unicode61'
);

-- Initial backfill for existing saved jobs
INSERT INTO jobs_fts (job_id, title, company_name, location, extracted_skills, jd_raw_text)
SELECT
    id,
    title,
    company_name,
    COALESCE(location, ''),
    COALESCE(extracted_skills_json, ''),
    jd_raw_text
FROM jobs
WHERE NOT EXISTS (SELECT 1 FROM jobs_fts WHERE jobs_fts.job_id = jobs.id);

-- Keep FTS5 strictly synchronized with jobs mutations
CREATE TRIGGER IF NOT EXISTS trg_jobs_fts_insert
AFTER INSERT ON jobs
BEGIN
    INSERT INTO jobs_fts (job_id, title, company_name, location, extracted_skills, jd_raw_text)
    VALUES (
        NEW.id,
        NEW.title,
        NEW.company_name,
        COALESCE(NEW.location, ''),
        COALESCE(NEW.extracted_skills_json, ''),
        NEW.jd_raw_text
    );
END;

CREATE TRIGGER IF NOT EXISTS trg_jobs_fts_update
AFTER UPDATE ON jobs
BEGIN
    DELETE FROM jobs_fts WHERE job_id = OLD.id;
    INSERT INTO jobs_fts (job_id, title, company_name, location, extracted_skills, jd_raw_text)
    VALUES (
        NEW.id,
        NEW.title,
        NEW.company_name,
        COALESCE(NEW.location, ''),
        COALESCE(NEW.extracted_skills_json, ''),
        NEW.jd_raw_text
    );
END;

CREATE TRIGGER IF NOT EXISTS trg_jobs_fts_delete
AFTER DELETE ON jobs
BEGIN
    DELETE FROM jobs_fts WHERE job_id = OLD.id;
END;

-- Helpful normalized/filter indexes for companies & follow_ups sorting
CREATE INDEX IF NOT EXISTS idx_companies_industry_loc
    ON companies(industry, hq_location);

CREATE INDEX IF NOT EXISTS idx_jobs_deadline_active
    ON jobs(is_active, deadline_at);
