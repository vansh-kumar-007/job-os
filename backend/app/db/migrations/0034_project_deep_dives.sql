-- P9.01: Evidence-Backed Project Deep-Dive Builder (30s/2m Pitches, Verified Architecture, Trade-offs & Claim Provenance)

CREATE TABLE IF NOT EXISTS project_deep_dives (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    repository_id INTEGER NOT NULL REFERENCES github_repositories(id) ON DELETE CASCADE,
    job_id INTEGER REFERENCES jobs(id) ON DELETE SET NULL,
    snapshot_id INTEGER REFERENCES project_analysis_snapshots(id) ON DELETE SET NULL,
    version_number INTEGER NOT NULL CHECK(version_number >= 1),
    parent_version_id INTEGER REFERENCES project_deep_dives(id) ON DELETE SET NULL,
    source_fingerprint TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft' CHECK(
        status IN ('draft', 'reviewed', 'approved', 'superseded', 'archived')
    ),
    generation_mode TEXT NOT NULL DEFAULT 'deterministic' CHECK(
        generation_mode IN ('deterministic', 'ollama_assisted')
    ),
    model_name TEXT,
    agent_run_id INTEGER REFERENCES agent_runs(id) ON DELETE SET NULL,
    generated_pitch_30s TEXT NOT NULL,
    edited_pitch_30s TEXT,
    generated_pitch_2m TEXT NOT NULL,
    edited_pitch_2m TEXT,
    generated_architecture_md TEXT NOT NULL,
    edited_architecture_md TEXT,
    architecture_mermaid TEXT,
    generated_sha256 TEXT NOT NULL,
    edited_sha256 TEXT,
    warnings_json TEXT NOT NULL DEFAULT '[]',
    job_emphasis_json TEXT NOT NULL DEFAULT '{}',
    generation_notes TEXT,
    approved_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(repository_id, version_number)
);

CREATE INDEX IF NOT EXISTS idx_proj_deep_dives_repo
    ON project_deep_dives(repository_id, version_number DESC);

CREATE INDEX IF NOT EXISTS idx_proj_deep_dives_job
    ON project_deep_dives(job_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS project_deep_dive_claims (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    deep_dive_id INTEGER NOT NULL REFERENCES project_deep_dives(id) ON DELETE CASCADE,
    section_key TEXT NOT NULL CHECK(
        section_key IN ('pitch_30s', 'pitch_2m', 'architecture', 'tradeoff', 'question_bank', 'metric', 'ownership')
    ),
    claim_text TEXT NOT NULL,
    classification TEXT NOT NULL CHECK(
        classification IN ('verified', 'user_confirmed', 'inferred_needs_confirmation', 'unsupported')
    ),
    evidence_refs_json TEXT NOT NULL DEFAULT '[]',
    user_status TEXT NOT NULL DEFAULT 'pending' CHECK(
        user_status IN ('pending', 'confirmed', 'rejected')
    ),
    user_note TEXT,
    is_metric_claim INTEGER NOT NULL DEFAULT 0 CHECK(is_metric_claim IN (0, 1)),
    is_ownership_claim INTEGER NOT NULL DEFAULT 0 CHECK(is_ownership_claim IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_deep_dive_claims_dd
    ON project_deep_dive_claims(deep_dive_id, classification);

CREATE TABLE IF NOT EXISTS project_deep_dive_questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    deep_dive_id INTEGER NOT NULL REFERENCES project_deep_dives(id) ON DELETE CASCADE,
    question_kind TEXT NOT NULL CHECK(question_kind IN ('tradeoff', 'question_bank')),
    category TEXT NOT NULL,
    question_order INTEGER NOT NULL DEFAULT 1 CHECK(question_order >= 1),
    question_text TEXT NOT NULL,
    evidence_status TEXT NOT NULL CHECK(
        evidence_status IN ('verified', 'user_confirmed', 'inferred_needs_confirmation', 'needs_user_confirmation')
    ),
    generated_concise_answer TEXT,
    edited_concise_answer TEXT,
    technical_reasoning TEXT,
    tradeoff_explanation TEXT,
    evidence_refs_json TEXT NOT NULL DEFAULT '[]',
    caveat_or_limitation TEXT,
    follow_up_questions_json TEXT NOT NULL DEFAULT '[]',
    missing_info_prompt TEXT,
    is_manually_edited INTEGER NOT NULL DEFAULT 0 CHECK(is_manually_edited IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_deep_dive_questions_dd
    ON project_deep_dive_questions(deep_dive_id, question_kind, question_order ASC);

CREATE TABLE IF NOT EXISTS project_deep_dive_audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    deep_dive_id INTEGER NOT NULL REFERENCES project_deep_dives(id) ON DELETE CASCADE,
    repository_id INTEGER NOT NULL REFERENCES github_repositories(id) ON DELETE CASCADE,
    action TEXT NOT NULL,
    actor TEXT NOT NULL DEFAULT 'user',
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TRIGGER IF NOT EXISTS trg_project_deep_dive_audit_immutable_update
BEFORE UPDATE ON project_deep_dive_audit_logs
BEGIN
    SELECT RAISE(ABORT, 'project_deep_dive_audit_logs is append-only and cannot be updated');
END;

CREATE TRIGGER IF NOT EXISTS trg_project_deep_dive_audit_immutable_delete
BEFORE DELETE ON project_deep_dive_audit_logs
BEGIN
    SELECT RAISE(ABORT, 'project_deep_dive_audit_logs is append-only and cannot be deleted');
END;

CREATE INDEX IF NOT EXISTS idx_deep_dive_audit_dd
    ON project_deep_dive_audit_logs(deep_dive_id, id DESC);
