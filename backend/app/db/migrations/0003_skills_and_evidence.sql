-- P2.02: Skills Matrix (L0-L5), Evidence Linking, and Proficiency History

CREATE TABLE IF NOT EXISTS skills (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    canonical_name TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    category TEXT NOT NULL,
    proficiency_level TEXT NOT NULL CHECK(proficiency_level IN ('L0', 'L1', 'L2', 'L3', 'L4', 'L5')),
    experience_months INTEGER CHECK(experience_months IS NULL OR experience_months >= 0),
    last_practiced_at TEXT,
    is_core_target_skill INTEGER NOT NULL DEFAULT 0 CHECK(is_core_target_skill IN (0, 1)),
    notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS skill_evidence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    skill_id INTEGER NOT NULL REFERENCES skills(id) ON DELETE CASCADE,
    evidence_type TEXT NOT NULL CHECK(
        evidence_type IN (
            'project',
            'certification',
            'coursework',
            'internship',
            'assessment',
            'coding_practice',
            'resume_claim',
            'other'
        )
    ),
    title TEXT NOT NULL,
    reference_url_or_path TEXT,
    source_excerpt TEXT,
    verification_status TEXT NOT NULL DEFAULT 'user_declared' CHECK(
        verification_status IN ('verified', 'user_declared', 'unverified')
    ),
    evidence_date TEXT,
    verified_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS skill_proficiency_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    skill_id INTEGER NOT NULL REFERENCES skills(id) ON DELETE CASCADE,
    previous_level TEXT CHECK(previous_level IS NULL OR previous_level IN ('L0', 'L1', 'L2', 'L3', 'L4', 'L5')),
    new_level TEXT NOT NULL CHECK(new_level IN ('L0', 'L1', 'L2', 'L3', 'L4', 'L5')),
    change_reason TEXT,
    changed_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_skills_category ON skills(category);
CREATE INDEX IF NOT EXISTS idx_skills_proficiency ON skills(proficiency_level);
CREATE INDEX IF NOT EXISTS idx_skill_evidence_skill ON skill_evidence(skill_id);
CREATE INDEX IF NOT EXISTS idx_skill_history_skill ON skill_proficiency_history(skill_id);
