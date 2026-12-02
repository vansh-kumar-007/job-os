-- P2.07: Explainable, Reproducible, Formula-Versioned Job-Fit Scoring

CREATE TABLE IF NOT EXISTS job_fit_assessments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    eligibility_assessment_id INTEGER REFERENCES eligibility_assessments(id) ON DELETE SET NULL,
    formula_version TEXT NOT NULL,
    fit_score REAL NOT NULL CHECK(fit_score >= 0.0 AND fit_score <= 100.0),
    raw_earned_points REAL NOT NULL,
    evaluated_max_points REAL NOT NULL,
    data_confidence_pct REAL NOT NULL CHECK(data_confidence_pct >= 0.0 AND data_confidence_pct <= 100.0),
    eligibility_status_snapshot TEXT NOT NULL CHECK(
        eligibility_status_snapshot IN ('eligible', 'ineligible', 'needs_review', 'unknown')
    ),
    priority_recommendation TEXT NOT NULL CHECK(
        priority_recommendation IN ('high_priority', 'medium_priority', 'low_priority', 'review_required')
    ),
    priority_reason TEXT NOT NULL,
    disclaimer_note TEXT NOT NULL,
    evaluated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS job_fit_factors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fit_assessment_id INTEGER NOT NULL REFERENCES job_fit_assessments(id) ON DELETE CASCADE,
    factor_key TEXT NOT NULL,
    factor_label TEXT NOT NULL,
    max_weight REAL NOT NULL,
    actual_match_ratio REAL,
    earned_points REAL NOT NULL,
    normalized_contribution REAL NOT NULL,
    missed_points REAL NOT NULL,
    polarity TEXT NOT NULL CHECK(polarity IN ('positive', 'negative', 'unknown')),
    explanation TEXT NOT NULL,
    supporting_evidence_json TEXT NOT NULL DEFAULT '[]',
    is_unknown INTEGER NOT NULL DEFAULT 0 CHECK(is_unknown IN (0, 1))
);

CREATE INDEX IF NOT EXISTS idx_fit_assessments_job ON job_fit_assessments(job_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_fit_factors_assessment ON job_fit_factors(fit_assessment_id);
