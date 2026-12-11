-- P12.02: Transparent Readiness, Competitiveness & Pipeline Health Indicator Snapshots & Recommendation States

CREATE TABLE IF NOT EXISTS readiness_indicator_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    indicator_kind TEXT NOT NULL CHECK(
        indicator_kind IN ('readiness', 'competitiveness', 'pipeline_health')
    ),
    formula_version TEXT NOT NULL,
    target_scope_json TEXT NOT NULL DEFAULT '{}',
    status_label TEXT NOT NULL,
    score_pct REAL,
    numerator REAL,
    denominator REAL,
    data_freshness TEXT,
    missing_components_count INTEGER NOT NULL DEFAULT 0 CHECK(missing_components_count >= 0),
    payload_json TEXT NOT NULL,
    calculated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_readiness_snapshots_kind_calc
    ON readiness_indicator_snapshots(indicator_kind, calculated_at DESC);

CREATE TABLE IF NOT EXISTS readiness_recommendation_states (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    recommendation_key TEXT NOT NULL UNIQUE,
    indicator_kind TEXT NOT NULL CHECK(
        indicator_kind IN ('readiness', 'competitiveness', 'pipeline_health')
    ),
    title TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open', 'completed', 'dismissed')),
    note TEXT,
    updated_at TEXT NOT NULL
);
