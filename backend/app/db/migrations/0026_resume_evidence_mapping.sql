-- P7.02: Resume Intelligence JD Extraction Annotations, Candidate Evidence Mapping & Audit Trail

CREATE TABLE IF NOT EXISTS jd_extraction_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    agent_run_id INTEGER REFERENCES agent_runs(id) ON DELETE SET NULL,
    jd_sha256 TEXT NOT NULL,
    extraction_method TEXT NOT NULL DEFAULT 'deterministic',
    status TEXT NOT NULL CHECK(status IN ('succeeded', 'partial', 'empty_jd')),
    requirements_count INTEGER NOT NULL DEFAULT 0,
    injection_signals_detected INTEGER NOT NULL DEFAULT 0,
    injection_warnings_json TEXT NOT NULL DEFAULT '[]',
    warnings_json TEXT NOT NULL DEFAULT '[]',
    summary_text TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_jd_extraction_runs_job
    ON jd_extraction_runs(job_id, created_at DESC);

CREATE TABLE IF NOT EXISTS jd_requirement_annotations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    requirement_id INTEGER NOT NULL UNIQUE REFERENCES job_requirements(id) ON DELETE CASCADE,
    semantic_role TEXT NOT NULL CHECK(
        semantic_role IN (
            'required_skill',
            'preferred_skill',
            'multi_word_concept',
            'responsibility',
            'domain_knowledge',
            'education',
            'experience',
            'certification',
            'soft_skill',
            'logistics'
        )
    ),
    canonical_concept TEXT NOT NULL,
    is_multi_word_phrase INTEGER NOT NULL DEFAULT 0 CHECK(is_multi_word_phrase IN (0, 1)),
    aliases_matched_json TEXT NOT NULL DEFAULT '[]',
    original_jd_phrases_json TEXT NOT NULL DEFAULT '[]',
    prompt_injection_sanitized INTEGER NOT NULL DEFAULT 0 CHECK(prompt_injection_sanitized IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_jd_req_annotations_job
    ON jd_requirement_annotations(job_id, semantic_role);

CREATE TABLE IF NOT EXISTS jd_requirement_evidence_maps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    requirement_id INTEGER REFERENCES job_requirements(id) ON DELETE CASCADE,
    requirement_signature TEXT NOT NULL,
    source_type TEXT NOT NULL CHECK(
        source_type IN (
            'skill',
            'skill_evidence',
            'certification',
            'github_repo',
            'project_snapshot',
            'project_skill_link',
            'project_code_evidence',
            'project_dependency',
            'project_test_evidence',
            'resume_fact',
            'candidate_profile',
            'education_record',
            'application',
            'none'
        )
    ),
    source_ref_id INTEGER,
    source_title TEXT NOT NULL,
    supporting_excerpt TEXT,
    source_url_or_path TEXT,
    match_classification TEXT NOT NULL CHECK(
        match_classification IN (
            'direct_evidence',
            'partial_evidence',
            'transferable_evidence',
            'unsupported',
            'needs_review'
        )
    ),
    confidence REAL NOT NULL CHECK(confidence >= 0.0 AND confidence <= 1.0),
    proficiency_note TEXT,
    reason TEXT NOT NULL,
    is_primary INTEGER NOT NULL DEFAULT 1 CHECK(is_primary IN (0, 1)),
    human_review_status TEXT NOT NULL DEFAULT 'auto' CHECK(
        human_review_status IN ('auto', 'confirmed', 'edited', 'rejected')
    ),
    reviewer_note TEXT,
    agent_run_id INTEGER REFERENCES agent_runs(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_jd_evidence_maps_job
    ON jd_requirement_evidence_maps(job_id, requirement_id, is_primary DESC);

CREATE INDEX IF NOT EXISTS idx_jd_evidence_maps_cls
    ON jd_requirement_evidence_maps(job_id, match_classification);

CREATE TABLE IF NOT EXISTS jd_coverage_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    extraction_run_id INTEGER REFERENCES jd_extraction_runs(id) ON DELETE SET NULL,
    formula_version TEXT NOT NULL DEFAULT 'p7.02_evidence_coverage_v1',
    is_ats_score INTEGER NOT NULL DEFAULT 0 CHECK(is_ats_score = 0),
    disclaimer TEXT NOT NULL,
    coverage_estimate_pct REAL NOT NULL,
    mandatory_coverage_pct REAL NOT NULL,
    direct_count INTEGER NOT NULL DEFAULT 0,
    partial_count INTEGER NOT NULL DEFAULT 0,
    transferable_count INTEGER NOT NULL DEFAULT 0,
    needs_review_count INTEGER NOT NULL DEFAULT 0,
    unsupported_count INTEGER NOT NULL DEFAULT 0,
    total_requirements INTEGER NOT NULL DEFAULT 0,
    breakdown_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_jd_coverage_snapshots_job
    ON jd_coverage_snapshots(job_id, created_at DESC);

CREATE TABLE IF NOT EXISTS jd_mapping_audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    mapping_id INTEGER REFERENCES jd_requirement_evidence_maps(id) ON DELETE SET NULL,
    action TEXT NOT NULL CHECK(
        action IN ('extracted', 'mapped', 'confirmed', 'edited', 'rejected', 'created_manual')
    ),
    previous_classification TEXT,
    new_classification TEXT,
    actor TEXT NOT NULL DEFAULT 'user',
    note TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_jd_mapping_audit_job
    ON jd_mapping_audit_logs(job_id, created_at DESC);
