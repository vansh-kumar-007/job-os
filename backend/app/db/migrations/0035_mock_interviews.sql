-- P9.02: Interactive 1-Question-at-a-Time Mock Interviewer, Versioned Question Bank & Auditable Session Lifecycle

CREATE TABLE IF NOT EXISTS interview_question_bank (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    question_key TEXT NOT NULL,
    version_number INTEGER NOT NULL DEFAULT 1 CHECK(version_number >= 1),
    category TEXT NOT NULL CHECK(
        category IN ('technical', 'dsa', 'python', 'sql', 'ml', 'hr', 'project_deep_dive')
    ),
    topic TEXT NOT NULL,
    canonical_skill_key TEXT,
    difficulty TEXT NOT NULL CHECK(difficulty IN ('beginner', 'intermediate', 'advanced')),
    question_type TEXT NOT NULL CHECK(
        question_type IN (
            'conceptual',
            'coding',
            'query_reasoning',
            'debugging',
            'system_design',
            'case_scenario',
            'behavioral_star',
            'project_defense'
        )
    ),
    expected_answer_format TEXT NOT NULL CHECK(
        expected_answer_format IN (
            'text',
            'code_dsa',
            'code_python',
            'code_sql',
            'structured_ml',
            'star_hr',
            'structured_technical'
        )
    ),
    question_text TEXT NOT NULL,
    constraints_text TEXT,
    key_concepts_json TEXT NOT NULL DEFAULT '[]',
    common_mistakes_json TEXT NOT NULL DEFAULT '[]',
    ideal_answer_payload_json TEXT NOT NULL DEFAULT '{}',
    provenance TEXT NOT NULL DEFAULT 'curated_seed' CHECK(
        provenance IN ('curated_seed', 'user_custom', 'deep_dive_derived')
    ),
    skill_tags_json TEXT NOT NULL DEFAULT '[]',
    is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(question_key, version_number)
);

CREATE INDEX IF NOT EXISTS idx_iqb_cat_diff_active
    ON interview_question_bank(category, difficulty, is_active);

CREATE INDEX IF NOT EXISTS idx_iqb_canonical_skill
    ON interview_question_bank(canonical_skill_key, is_active);

CREATE TABLE IF NOT EXISTS mock_interview_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mode TEXT NOT NULL CHECK(
        mode IN (
            'technical_fundamentals',
            'dsa',
            'python',
            'sql',
            'ml',
            'hr_behavioral',
            'mixed_technical',
            'project_deep_dive'
        )
    ),
    difficulty TEXT NOT NULL CHECK(difficulty IN ('beginner', 'intermediate', 'advanced')),
    requested_question_count INTEGER NOT NULL CHECK(
        requested_question_count >= 1 AND requested_question_count <= 20
    ),
    actual_question_count INTEGER NOT NULL CHECK(actual_question_count >= 1),
    style TEXT NOT NULL DEFAULT 'professional' CHECK(
        style IN ('supportive', 'professional', 'challenging')
    ),
    job_id INTEGER REFERENCES jobs(id) ON DELETE SET NULL,
    repository_id INTEGER REFERENCES github_repositories(id) ON DELETE SET NULL,
    deep_dive_id INTEGER REFERENCES project_deep_dives(id) ON DELETE SET NULL,
    focus_topics_json TEXT NOT NULL DEFAULT '[]',
    mixed_categories_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'in_progress' CHECK(
        status IN ('in_progress', 'paused', 'completed', 'abandoned')
    ),
    current_question_order INTEGER NOT NULL DEFAULT 1 CHECK(current_question_order >= 1),
    selection_summary_json TEXT NOT NULL DEFAULT '{}',
    notes TEXT,
    started_at TEXT NOT NULL,
    paused_at TEXT,
    completed_at TEXT,
    abandoned_at TEXT,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_mis_status_updated
    ON mock_interview_sessions(status, updated_at DESC, id DESC);

CREATE TABLE IF NOT EXISTS mock_interview_session_questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES mock_interview_sessions(id) ON DELETE CASCADE,
    question_order INTEGER NOT NULL CHECK(question_order >= 1),
    bank_question_id INTEGER REFERENCES interview_question_bank(id) ON DELETE SET NULL,
    deep_dive_question_id INTEGER REFERENCES project_deep_dive_questions(id) ON DELETE SET NULL,
    question_version INTEGER NOT NULL DEFAULT 1,
    category TEXT NOT NULL CHECK(
        category IN ('technical', 'dsa', 'python', 'sql', 'ml', 'hr', 'project_deep_dive')
    ),
    topic TEXT NOT NULL,
    canonical_skill_key TEXT,
    difficulty TEXT NOT NULL CHECK(difficulty IN ('beginner', 'intermediate', 'advanced')),
    question_type TEXT NOT NULL,
    expected_answer_format TEXT NOT NULL,
    question_text TEXT NOT NULL,
    constraints_text TEXT,
    selection_reason TEXT,
    key_concepts_json TEXT NOT NULL DEFAULT '[]',
    common_mistakes_json TEXT NOT NULL DEFAULT '[]',
    ideal_answer_snapshot_json TEXT NOT NULL DEFAULT '{}',
    state TEXT NOT NULL DEFAULT 'pending' CHECK(
        state IN ('pending', 'active', 'answered', 'skipped')
    ),
    presented_at TEXT,
    answered_at TEXT,
    skipped_at TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(session_id, question_order)
);

CREATE INDEX IF NOT EXISTS idx_misq_session_state
    ON mock_interview_session_questions(session_id, state, question_order ASC);

CREATE TABLE IF NOT EXISTS mock_interview_answers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES mock_interview_sessions(id) ON DELETE CASCADE,
    session_question_id INTEGER NOT NULL UNIQUE REFERENCES mock_interview_session_questions(id) ON DELETE CASCADE,
    original_answer_text TEXT NOT NULL,
    current_answer_text TEXT NOT NULL,
    answer_format TEXT NOT NULL,
    user_notes TEXT,
    revision_count INTEGER NOT NULL DEFAULT 0 CHECK(revision_count >= 0),
    submitted_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_mia_session
    ON mock_interview_answers(session_id, id ASC);

CREATE TABLE IF NOT EXISTS mock_interview_answer_revisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    answer_id INTEGER NOT NULL REFERENCES mock_interview_answers(id) ON DELETE CASCADE,
    revision_number INTEGER NOT NULL CHECK(revision_number >= 1),
    answer_text TEXT NOT NULL,
    revision_reason TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(answer_id, revision_number)
);

CREATE TABLE IF NOT EXISTS mock_interview_audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES mock_interview_sessions(id) ON DELETE CASCADE,
    session_question_id INTEGER REFERENCES mock_interview_session_questions(id) ON DELETE SET NULL,
    action TEXT NOT NULL,
    actor TEXT NOT NULL DEFAULT 'user',
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_mi_audit_session
    ON mock_interview_audit_logs(session_id, id DESC);

CREATE TRIGGER IF NOT EXISTS trg_mock_int_answer_orig_immutable
BEFORE UPDATE OF original_answer_text ON mock_interview_answers
BEGIN
    SELECT RAISE(ABORT, 'original_answer_text in mock_interview_answers is immutable once submitted');
END;

CREATE TRIGGER IF NOT EXISTS trg_mock_int_audit_no_update
BEFORE UPDATE ON mock_interview_audit_logs
BEGIN
    SELECT RAISE(ABORT, 'mock_interview_audit_logs is append-only; updates are prohibited');
END;

CREATE TRIGGER IF NOT EXISTS trg_mock_int_audit_no_delete
BEFORE DELETE ON mock_interview_audit_logs
BEGIN
    SELECT RAISE(ABORT, 'mock_interview_audit_logs is append-only; deletions are prohibited');
END;
