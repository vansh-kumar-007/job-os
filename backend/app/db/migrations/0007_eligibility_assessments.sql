-- P2.06: Deterministic Candidate Eligibility Assessments & Audit History

CREATE TABLE IF NOT EXISTS eligibility_assessments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    rule_version TEXT NOT NULL,
    overall_status TEXT NOT NULL CHECK(
        overall_status IN ('eligible', 'ineligible', 'needs_review', 'unknown')
    ),
    passed_count INTEGER NOT NULL DEFAULT 0,
    failed_count INTEGER NOT NULL DEFAULT 0,
    unknown_count INTEGER NOT NULL DEFAULT 0,
    not_applicable_count INTEGER NOT NULL DEFAULT 0,
    reasons_json TEXT NOT NULL DEFAULT '[]',
    missing_profile_fields_json TEXT NOT NULL DEFAULT '[]',
    suggested_actions_json TEXT NOT NULL DEFAULT '[]',
    profile_updated_at TEXT,
    requirements_count INTEGER NOT NULL DEFAULT 0,
    evaluated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS eligibility_assessment_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    assessment_id INTEGER NOT NULL REFERENCES eligibility_assessments(id) ON DELETE CASCADE,
    requirement_id INTEGER REFERENCES job_requirements(id) ON DELETE SET NULL,
    category TEXT NOT NULL CHECK(
        category IN ('education', 'graduation', 'academic', 'experience', 'other', 'technical')
    ),
    criterion_label TEXT NOT NULL,
    classification TEXT NOT NULL CHECK(
        classification IN ('mandatory', 'preferred', 'optional', 'needs_review')
    ),
    item_status TEXT NOT NULL CHECK(
        item_status IN ('pass', 'fail', 'unknown', 'not_applicable')
    ),
    expected_value TEXT,
    candidate_value TEXT,
    reason TEXT NOT NULL,
    action_required TEXT
);

CREATE INDEX IF NOT EXISTS idx_elig_assessments_job ON eligibility_assessments(job_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_elig_items_assessment ON eligibility_assessment_items(assessment_id);
