-- Migration 0002: P2.01 Candidate Profile & Education Records

CREATE TABLE IF NOT EXISTS candidate_profile (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    is_initialized INTEGER NOT NULL DEFAULT 0,
    full_name TEXT NOT NULL DEFAULT '',
    email TEXT,
    phone TEXT,
    linkedin_url TEXT,
    github_url TEXT,
    portfolio_url TEXT,
    current_city TEXT,
    preferred_locations_json TEXT NOT NULL DEFAULT '[]',
    relocation_preference TEXT NOT NULL DEFAULT 'unspecified'
        CHECK (relocation_preference IN ('open', 'flexible', 'no', 'unspecified')),
    target_roles_json TEXT NOT NULL DEFAULT '[]',
    career_interests_json TEXT NOT NULL DEFAULT '[]',
    preferred_employment_types_json TEXT NOT NULL DEFAULT '[]',
    availability TEXT,
    career_summary TEXT,
    preferred_industries_json TEXT NOT NULL DEFAULT '[]',
    graduation_year INTEGER,
    degree TEXT,
    branch TEXT,
    university TEXT,
    cgpa REAL,
    cgpa_scale REAL NOT NULL DEFAULT 10.0,
    active_backlogs INTEGER,
    work_authorization TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS education_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id INTEGER NOT NULL DEFAULT 1 REFERENCES candidate_profile(id) ON DELETE CASCADE,
    institution TEXT NOT NULL,
    degree TEXT NOT NULL,
    branch TEXT,
    start_year INTEGER NOT NULL,
    end_year INTEGER,
    status TEXT NOT NULL DEFAULT 'current'
        CHECK (status IN ('current', 'completed', 'dropped')),
    score_type TEXT NOT NULL DEFAULT 'cgpa'
        CHECK (score_type IN ('cgpa', 'percentage', 'none')),
    score_value REAL,
    score_scale REAL,
    notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_education_records_profile_id
    ON education_records(profile_id);
