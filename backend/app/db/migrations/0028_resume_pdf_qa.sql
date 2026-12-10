-- P7.04: PDF Quality Assurance Suite, Custom Spelling Dictionary & JD Keyword Coverage Reports

CREATE TABLE IF NOT EXISTS pdf_qa_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    target_kind TEXT NOT NULL CHECK(target_kind IN ('tailored_version', 'resume_document')),
    tailored_version_id INTEGER REFERENCES resume_tailored_versions(id) ON DELETE CASCADE,
    resume_document_id INTEGER REFERENCES resume_documents(id) ON DELETE CASCADE,
    job_id INTEGER REFERENCES jobs(id) ON DELETE SET NULL,
    agent_run_id INTEGER REFERENCES agent_runs(id) ON DELETE SET NULL,
    pdf_rel_path TEXT NOT NULL,
    pdf_sha256 TEXT NOT NULL,
    qa_policy_version TEXT NOT NULL DEFAULT 'pdf_qa_v1.0',
    page_limit_policy TEXT NOT NULL DEFAULT 'max_one_page' CHECK(
        page_limit_policy IN (
            'exact_one_page',
            'max_one_page',
            'max_two_pages',
            'no_strict_limit'
        )
    ),
    strict_page_limit INTEGER NOT NULL DEFAULT 0 CHECK(strict_page_limit IN (0, 1)),
    check_external_links INTEGER NOT NULL DEFAULT 0 CHECK(check_external_links IN (0, 1)),
    overall_status TEXT NOT NULL CHECK(
        overall_status IN ('passed', 'passed_with_warnings', 'failed', 'blocked', 'not_run')
    ),
    page_count INTEGER,
    text_char_count INTEGER NOT NULL DEFAULT 0,
    extracted_text_rel_path TEXT,
    json_report_rel_path TEXT,
    markdown_report_rel_path TEXT,
    checks_json TEXT NOT NULL DEFAULT '[]',
    hyperlinks_json TEXT NOT NULL DEFAULT '[]',
    spelling_findings_json TEXT NOT NULL DEFAULT '[]',
    coverage_report_json TEXT,
    warnings_json TEXT NOT NULL DEFAULT '[]',
    blocking_errors_json TEXT NOT NULL DEFAULT '[]',
    summary_text TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_pdf_qa_runs_tailored_version
    ON pdf_qa_runs(tailored_version_id, id DESC);

CREATE INDEX IF NOT EXISTS idx_pdf_qa_runs_resume_doc
    ON pdf_qa_runs(resume_document_id, id DESC);

CREATE INDEX IF NOT EXISTS idx_pdf_qa_runs_job
    ON pdf_qa_runs(job_id, id DESC);

CREATE TABLE IF NOT EXISTS pdf_qa_custom_dictionary (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    term TEXT NOT NULL,
    normalized_term TEXT NOT NULL UNIQUE,
    category TEXT NOT NULL DEFAULT 'user_custom' CHECK(
        category IN ('user_custom', 'technical', 'company', 'name')
    ),
    notes TEXT,
    created_at TEXT NOT NULL
);
