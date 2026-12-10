-- P8.03: Skill Assessments, Quizzes, Weak-Subtopic Revision & Adaptive Daily/Weekly Study Planner

CREATE TABLE IF NOT EXISTS skill_assessments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    track_id INTEGER REFERENCES learning_tracks(id) ON DELETE SET NULL,
    skill_id INTEGER REFERENCES skills(id) ON DELETE SET NULL,
    canonical_key TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT,
    target_level TEXT NOT NULL DEFAULT 'L3' CHECK(
        target_level IN ('L1', 'L2', 'L3', 'L4', 'L5')
    ),
    question_source TEXT NOT NULL DEFAULT 'curated_offline' CHECK(
        question_source IN ('curated_offline', 'user_authored', 'ai_draft')
    ),
    user_reviewed INTEGER NOT NULL DEFAULT 1 CHECK(user_reviewed IN (0, 1)),
    passing_score_pct REAL NOT NULL DEFAULT 70.0 CHECK(
        passing_score_pct >= 0.0 AND passing_score_pct <= 100.0
    ),
    notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_skill_assessments_key
    ON skill_assessments(canonical_key, track_id);

CREATE TABLE IF NOT EXISTS skill_assessment_questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    assessment_id INTEGER NOT NULL REFERENCES skill_assessments(id) ON DELETE CASCADE,
    question_order INTEGER NOT NULL DEFAULT 1 CHECK(question_order >= 1),
    question_type TEXT NOT NULL CHECK(
        question_type IN ('mcq', 'multi_select', 'true_false', 'self_eval_short')
    ),
    subtopic TEXT NOT NULL,
    difficulty_level TEXT NOT NULL DEFAULT 'L2' CHECK(
        difficulty_level IN ('L1', 'L2', 'L3', 'L4', 'L5')
    ),
    prompt TEXT NOT NULL,
    options_json TEXT NOT NULL DEFAULT '[]',
    correct_answers_json TEXT NOT NULL DEFAULT '[]',
    rubric_text TEXT,
    explanation TEXT,
    question_source TEXT NOT NULL DEFAULT 'curated_offline' CHECK(
        question_source IN ('curated_offline', 'user_authored', 'ai_draft')
    ),
    user_reviewed INTEGER NOT NULL DEFAULT 1 CHECK(user_reviewed IN (0, 1)),
    version_tag INTEGER NOT NULL DEFAULT 1 CHECK(version_tag >= 1),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_assessment_questions_order
    ON skill_assessment_questions(assessment_id, question_order ASC, id ASC);

CREATE TABLE IF NOT EXISTS skill_assessment_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    assessment_id INTEGER NOT NULL REFERENCES skill_assessments(id) ON DELETE CASCADE,
    track_id INTEGER REFERENCES learning_tracks(id) ON DELETE SET NULL,
    skill_id INTEGER REFERENCES skills(id) ON DELETE SET NULL,
    canonical_key TEXT NOT NULL,
    target_level TEXT NOT NULL CHECK(
        target_level IN ('L1', 'L2', 'L3', 'L4', 'L5')
    ),
    status TEXT NOT NULL DEFAULT 'completed' CHECK(
        status IN ('completed', 'cancelled')
    ),
    objective_score_pct REAL,
    objective_correct_count INTEGER NOT NULL DEFAULT 0,
    objective_total_count INTEGER NOT NULL DEFAULT 0,
    self_eval_count INTEGER NOT NULL DEFAULT 0,
    self_eval_passed_count INTEGER NOT NULL DEFAULT 0,
    passed_threshold INTEGER NOT NULL DEFAULT 0 CHECK(passed_threshold IN (0, 1)),
    question_snapshots_json TEXT NOT NULL DEFAULT '[]',
    submitted_answers_json TEXT NOT NULL DEFAULT '{}',
    grading_breakdown_json TEXT NOT NULL DEFAULT '[]',
    weak_subtopics_json TEXT NOT NULL DEFAULT '[]',
    recommended_level TEXT CHECK(
        recommended_level IS NULL OR recommended_level IN ('L0', 'L1', 'L2', 'L3', 'L4', 'L5')
    ),
    recommendation_rationale TEXT,
    candidate_level_at_attempt TEXT CHECK(
        candidate_level_at_attempt IS NULL OR candidate_level_at_attempt IN ('L0', 'L1', 'L2', 'L3', 'L4', 'L5')
    ),
    skill_level_auto_promoted INTEGER NOT NULL DEFAULT 0 CHECK(skill_level_auto_promoted = 0),
    user_confirmed_level TEXT CHECK(
        user_confirmed_level IS NULL OR user_confirmed_level IN ('L0', 'L1', 'L2', 'L3', 'L4', 'L5')
    ),
    user_confirmed_at TEXT,
    agent_run_id INTEGER REFERENCES agent_runs(id) ON DELETE SET NULL,
    started_at TEXT NOT NULL,
    completed_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_assessment_attempts_key
    ON skill_assessment_attempts(canonical_key, id DESC);

CREATE TABLE IF NOT EXISTS study_planner_preferences (
    id INTEGER PRIMARY KEY CHECK(id = 1),
    timezone_name TEXT NOT NULL DEFAULT 'Asia/Kolkata',
    daily_target_minutes INTEGER NOT NULL DEFAULT 60 CHECK(daily_target_minutes >= 15 AND daily_target_minutes <= 480),
    max_daily_minutes INTEGER NOT NULL DEFAULT 120 CHECK(max_daily_minutes >= 15 AND max_daily_minutes <= 720),
    weekly_target_minutes INTEGER NOT NULL DEFAULT 360 CHECK(weekly_target_minutes >= 30 AND weekly_target_minutes <= 3360),
    session_length_minutes INTEGER NOT NULL DEFAULT 45 CHECK(session_length_minutes >= 15 AND session_length_minutes <= 180),
    preferred_days_json TEXT NOT NULL DEFAULT '["mon","tue","wed","thu","fri","sat"]',
    unavailable_dates_json TEXT NOT NULL DEFAULT '[]',
    prioritize_overdue_first INTEGER NOT NULL DEFAULT 1 CHECK(prioritize_overdue_first IN (0, 1)),
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS study_plan_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    track_id INTEGER NOT NULL REFERENCES learning_tracks(id) ON DELETE CASCADE,
    module_id INTEGER REFERENCES learning_track_modules(id) ON DELETE SET NULL,
    assessment_id INTEGER REFERENCES skill_assessments(id) ON DELETE SET NULL,
    scheduled_date TEXT NOT NULL,
    session_order INTEGER NOT NULL DEFAULT 1 CHECK(session_order >= 1),
    session_type TEXT NOT NULL CHECK(
        session_type IN ('concept', 'practice', 'mini_project', 'assessment', 'revision')
    ),
    title TEXT NOT NULL,
    planned_minutes INTEGER NOT NULL CHECK(planned_minutes >= 5 AND planned_minutes <= 480),
    actual_minutes INTEGER CHECK(actual_minutes IS NULL OR actual_minutes >= 0),
    status TEXT NOT NULL DEFAULT 'planned' CHECK(
        status IN ('planned', 'in_progress', 'completed', 'skipped', 'rescheduled', 'cancelled')
    ),
    is_manually_edited INTEGER NOT NULL DEFAULT 0 CHECK(is_manually_edited IN (0, 1)),
    priority_score REAL NOT NULL DEFAULT 0.0,
    selection_reason TEXT NOT NULL,
    completion_notes TEXT,
    completed_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_study_plan_sessions_date
    ON study_plan_sessions(scheduled_date ASC, session_order ASC, id ASC);

CREATE INDEX IF NOT EXISTS idx_study_plan_sessions_track
    ON study_plan_sessions(track_id, status);

CREATE TABLE IF NOT EXISTS study_planner_audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entity_type TEXT NOT NULL,
    entity_id INTEGER,
    action TEXT NOT NULL,
    actor TEXT NOT NULL DEFAULT 'user',
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TRIGGER IF NOT EXISTS trg_study_planner_audit_immutable_update
BEFORE UPDATE ON study_planner_audit_logs
BEGIN
    SELECT RAISE(ABORT, 'study_planner_audit_logs is append-only and cannot be updated');
END;

CREATE TRIGGER IF NOT EXISTS trg_study_planner_audit_immutable_delete
BEFORE DELETE ON study_planner_audit_logs
BEGIN
    SELECT RAISE(ABORT, 'study_planner_audit_logs is append-only and cannot be deleted');
END;
