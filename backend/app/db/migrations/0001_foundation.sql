-- Migration 0001: Phase 1 Foundation Settings Store
-- Note: schema_migrations is bootstrapped by app.db.migrator before applying SQL files.

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
