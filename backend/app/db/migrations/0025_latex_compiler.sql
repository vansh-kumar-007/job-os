-- P7.01: Portable LaTeX Compiler Diagnostics, Smoke Verification & Baseline Compilation Runs

CREATE TABLE IF NOT EXISTS latex_compiler_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    compiler_kind TEXT NOT NULL CHECK(compiler_kind IN ('tectonic', 'miktex_portable', 'unavailable')),
    compiler_version TEXT,
    executable_path TEXT,
    executable_sha256 TEXT,
    run_kind TEXT NOT NULL CHECK(
        run_kind IN ('minimal_smoke', 'original_resume_baseline', 'tailored_compile', 'manual_check')
    ),
    source_resume_doc_id INTEGER REFERENCES resume_documents(id) ON DELETE SET NULL,
    source_tex_sha256 TEXT,
    status TEXT NOT NULL CHECK(
        status IN (
            'succeeded',
            'failed',
            'timeout',
            'security_blocked',
            'bundle_unavailable',
            'compiler_unavailable',
            'awaiting_original_resume'
        )
    ),
    output_pdf_rel_path TEXT,
    output_pdf_sha256 TEXT,
    output_pdf_bytes INTEGER,
    page_count INTEGER,
    paper_size TEXT,
    page_dimensions TEXT,
    extracted_text_sample TEXT,
    preview_rel_paths_json TEXT NOT NULL DEFAULT '[]',
    log_rel_path TEXT,
    warnings_json TEXT NOT NULL DEFAULT '[]',
    error_code TEXT,
    error_summary TEXT,
    duration_ms INTEGER,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_latex_runs_kind_created ON latex_compiler_runs(run_kind, id DESC);
