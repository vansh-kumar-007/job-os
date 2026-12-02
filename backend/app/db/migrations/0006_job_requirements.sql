-- P2.05: Structured Job Requirements Storage & Provenance

CREATE TABLE IF NOT EXISTS job_requirements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    category_group TEXT NOT NULL CHECK(
        category_group IN ('technical', 'educational', 'experience', 'other')
    ),
    subcategory TEXT NOT NULL CHECK(
        subcategory IN (
            'language',
            'framework',
            'library',
            'database',
            'ai_ml',
            'llm',
            'tool',
            'cloud',
            'backend',
            'frontend',
            'cs_fundamental',
            'other_technical',
            'degree',
            'branch',
            'university',
            'graduation_year',
            'min_cgpa',
            'cgpa_scale',
            'backlog_policy',
            'other_academic',
            'min_yoe',
            'max_yoe',
            'internship',
            'work_experience',
            'fresher_eligibility',
            'project_experience',
            'location',
            'relocation',
            'work_authorization',
            'employment_type',
            'communication',
            'availability',
            'other_condition'
        )
    ),
    classification TEXT NOT NULL CHECK(
        classification IN ('mandatory', 'preferred', 'optional', 'needs_review')
    ),
    normalized_key TEXT NOT NULL,
    display_label TEXT NOT NULL,
    value_text TEXT,
    value_numeric REAL,
    value_unit_or_scale TEXT,
    source_excerpt TEXT,
    source_section TEXT NOT NULL DEFAULT 'unknown',
    extraction_confidence TEXT NOT NULL DEFAULT 'medium' CHECK(
        extraction_confidence IN ('high', 'medium', 'low', 'manual')
    ),
    user_confirmed INTEGER NOT NULL DEFAULT 0 CHECK(user_confirmed IN (0, 1)),
    matched_skill_id INTEGER REFERENCES skills(id) ON DELETE SET NULL,
    notes TEXT,
    extracted_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_job_requirements_job_id ON job_requirements(job_id);
CREATE INDEX IF NOT EXISTS idx_job_requirements_class ON job_requirements(job_id, classification);
CREATE INDEX IF NOT EXISTS idx_job_requirements_group ON job_requirements(job_id, category_group);
CREATE INDEX IF NOT EXISTS idx_job_requirements_skill ON job_requirements(matched_skill_id);
