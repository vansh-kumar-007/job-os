-- P7.03: Evidence-Backed Format-Preserving LaTeX Tailoring, Change Plan Review & Immutable Version History

CREATE TABLE IF NOT EXISTS resume_tailor_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    company_id INTEGER REFERENCES companies(id) ON DELETE SET NULL,
    baseline_pair_id INTEGER REFERENCES resume_document_pairs(id) ON DELETE SET NULL,
    baseline_tex_doc_id INTEGER REFERENCES resume_documents(id) ON DELETE SET NULL,
    baseline_pdf_doc_id INTEGER REFERENCES resume_documents(id) ON DELETE SET NULL,
    baseline_tex_sha256 TEXT,
    agent_run_id INTEGER REFERENCES agent_runs(id) ON DELETE SET NULL,
    provider TEXT NOT NULL DEFAULT 'deterministic',
    model_name TEXT,
    status TEXT NOT NULL CHECK(
        status IN (
            'draft_review',
            'approved_ready',
            'compiled',
            'compile_failed',
            'awaiting_original_resume'
        )
    ),
    preamble_sha256 TEXT,
    unparseable_blocks_count INTEGER NOT NULL DEFAULT 0,
    warnings_json TEXT NOT NULL DEFAULT '[]',
    parsed_structure_json TEXT NOT NULL DEFAULT '{}',
    tailored_tex_preview TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_resume_tailor_runs_job
    ON resume_tailor_runs(job_id, id DESC);

CREATE TABLE IF NOT EXISTS resume_tailor_changes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tailor_run_id INTEGER NOT NULL REFERENCES resume_tailor_runs(id) ON DELETE CASCADE,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    change_order INTEGER NOT NULL DEFAULT 1,
    span_id TEXT NOT NULL,
    section_name TEXT NOT NULL,
    span_kind TEXT NOT NULL CHECK(
        span_kind IN (
            'summary_text',
            'skill_list',
            'bullet_text',
            'project_highlight',
            'manual_review_only'
        )
    ),
    start_offset INTEGER NOT NULL,
    end_offset INTEGER NOT NULL,
    original_text TEXT NOT NULL,
    proposed_text TEXT NOT NULL,
    user_edited_text TEXT,
    jd_requirement_id INTEGER REFERENCES job_requirements(id) ON DELETE SET NULL,
    evidence_map_id INTEGER REFERENCES jd_requirement_evidence_maps(id) ON DELETE SET NULL,
    evidence_source_type TEXT NOT NULL,
    evidence_source_ref_id INTEGER,
    evidence_summary TEXT NOT NULL,
    rationale TEXT NOT NULL,
    change_status TEXT NOT NULL DEFAULT 'pending' CHECK(
        change_status IN (
            'pending',
            'approved',
            'edited_approved',
            'rejected',
            'manual_review_required'
        )
    ),
    reviewer_note TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_resume_tailor_changes_run
    ON resume_tailor_changes(tailor_run_id, change_order ASC, id ASC);

CREATE TABLE IF NOT EXISTS resume_tailored_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    tailor_run_id INTEGER NOT NULL REFERENCES resume_tailor_runs(id) ON DELETE CASCADE,
    company_id INTEGER REFERENCES companies(id) ON DELETE SET NULL,
    version_number INTEGER NOT NULL CHECK(version_number >= 1),
    version_folder_rel_path TEXT NOT NULL,
    tailored_tex_rel_path TEXT NOT NULL,
    tailored_tex_sha256 TEXT NOT NULL,
    baseline_tex_sha256 TEXT NOT NULL,
    baseline_tex_unmodified INTEGER NOT NULL DEFAULT 1 CHECK(baseline_tex_unmodified = 1),
    preamble_preserved INTEGER NOT NULL DEFAULT 1 CHECK(preamble_preserved = 1),
    compiled_pdf_rel_path TEXT,
    compiled_pdf_sha256 TEXT,
    compiler_run_id INTEGER REFERENCES latex_compiler_runs(id) ON DELETE SET NULL,
    compile_status TEXT NOT NULL CHECK(
        compile_status IN (
            'succeeded',
            'failed',
            'bundle_not_cached',
            'compiler_unavailable',
            'security_blocked'
        )
    ),
    baseline_page_count INTEGER,
    tailored_page_count INTEGER,
    page_overflow_warning INTEGER NOT NULL DEFAULT 0 CHECK(page_overflow_warning IN (0, 1)),
    paper_size TEXT,
    page_dimensions TEXT,
    preview_rel_paths_json TEXT NOT NULL DEFAULT '[]',
    diff_patch_rel_path TEXT NOT NULL,
    change_plan_rel_path TEXT NOT NULL,
    evidence_manifest_rel_path TEXT NOT NULL,
    build_metadata_rel_path TEXT NOT NULL,
    qa_warnings_json TEXT NOT NULL DEFAULT '[]',
    approved_by_user INTEGER NOT NULL DEFAULT 1 CHECK(approved_by_user IN (0, 1)),
    created_at TEXT NOT NULL,
    UNIQUE(job_id, version_number)
);

CREATE INDEX IF NOT EXISTS idx_resume_tailored_versions_job
    ON resume_tailored_versions(job_id, version_number DESC);

CREATE TABLE IF NOT EXISTS resume_tailor_audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    tailor_run_id INTEGER REFERENCES resume_tailor_runs(id) ON DELETE SET NULL,
    version_id INTEGER REFERENCES resume_tailored_versions(id) ON DELETE SET NULL,
    action TEXT NOT NULL,
    actor TEXT NOT NULL DEFAULT 'user',
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_resume_tailor_audit_job
    ON resume_tailor_audit_logs(job_id, id DESC);
