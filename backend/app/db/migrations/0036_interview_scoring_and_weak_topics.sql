-- P9.03: Category-Specific Scoring Rubrics, Post-Submission Ideal Answer Reveal & Multi-Sample Weak-Topic Tracking

CREATE TABLE IF NOT EXISTS mock_interview_evaluations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES mock_interview_sessions(id) ON DELETE CASCADE,
    session_question_id INTEGER NOT NULL UNIQUE REFERENCES mock_interview_session_questions(id) ON DELETE CASCADE,
    answer_id INTEGER NOT NULL REFERENCES mock_interview_answers(id) ON DELETE CASCADE,
    rubric_version TEXT NOT NULL DEFAULT 'rubric_v1.0',
    category TEXT NOT NULL CHECK(
        category IN ('technical', 'dsa', 'python', 'sql', 'ml', 'hr', 'project_deep_dive')
    ),
    evaluation_source TEXT NOT NULL CHECK(
        evaluation_source IN (
            'deterministic',
            'local_llm',
            'cloud_llm_with_consent',
            'self_review',
            'not_evaluated'
        )
    ),
    is_estimate_disclaimer TEXT NOT NULL,
    model_name TEXT,
    agent_run_id INTEGER REFERENCES agent_runs(id) ON DELETE SET NULL,
    overall_score_pct REAL CHECK(
        overall_score_pct IS NULL OR (overall_score_pct >= 0.0 AND overall_score_pct <= 100.0)
    ),
    weighted_score_0_to_5 REAL CHECK(
        weighted_score_0_to_5 IS NULL OR (weighted_score_0_to_5 >= 0.0 AND weighted_score_0_to_5 <= 5.0)
    ),
    dimension_scores_json TEXT NOT NULL DEFAULT '[]',
    strengths_json TEXT NOT NULL DEFAULT '[]',
    missing_concepts_json TEXT NOT NULL DEFAULT '[]',
    misconceptions_json TEXT NOT NULL DEFAULT '[]',
    improvements_json TEXT NOT NULL DEFAULT '[]',
    better_structure_hint TEXT,
    follow_up_questions_json TEXT NOT NULL DEFAULT '[]',
    ideal_answer_revealed INTEGER NOT NULL DEFAULT 0 CHECK(ideal_answer_revealed IN (0, 1)),
    ideal_answer_revealed_at TEXT,
    ideal_answer_useful INTEGER CHECK(
        ideal_answer_useful IS NULL OR ideal_answer_useful IN (0, 1)
    ),
    evaluator_confidence TEXT NOT NULL DEFAULT 'medium' CHECK(
        evaluator_confidence IN ('high', 'medium', 'low')
    ),
    limitation_note TEXT,
    evaluated_revision_number INTEGER NOT NULL DEFAULT 1 CHECK(evaluated_revision_number >= 1),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_mie_session_source
    ON mock_interview_evaluations(session_id, evaluation_source);

CREATE INDEX IF NOT EXISTS idx_mie_category_updated
    ON mock_interview_evaluations(category, updated_at DESC);

CREATE TABLE IF NOT EXISTS interview_weak_topic_status (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    topic_key TEXT NOT NULL UNIQUE,
    category TEXT NOT NULL CHECK(
        category IN ('technical', 'dsa', 'python', 'sql', 'ml', 'hr', 'project_deep_dive')
    ),
    display_topic TEXT NOT NULL,
    canonical_skill_key TEXT,
    user_status TEXT NOT NULL DEFAULT 'active' CHECK(
        user_status IN ('active', 'priority_flagged', 'dismissed', 'resolved')
    ),
    linked_track_id INTEGER REFERENCES learning_tracks(id) ON DELETE SET NULL,
    notes TEXT,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_iwt_status
    ON interview_weak_topic_status(user_status, category);
