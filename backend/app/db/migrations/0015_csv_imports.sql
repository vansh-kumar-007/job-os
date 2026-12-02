-- P4.03: Bulk CSV Job Importer Staging, Validation & Batch Audit

CREATE TABLE IF NOT EXISTS csv_import_batches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    filename TEXT NOT NULL,
    encoding TEXT NOT NULL DEFAULT 'utf-8',
    total_rows INTEGER NOT NULL DEFAULT 0,
    valid_rows INTEGER NOT NULL DEFAULT 0,
    invalid_rows INTEGER NOT NULL DEFAULT 0,
    duplicate_rows INTEGER NOT NULL DEFAULT 0,
    imported_count INTEGER NOT NULL DEFAULT 0,
    updated_count INTEGER NOT NULL DEFAULT 0,
    skipped_count INTEGER NOT NULL DEFAULT 0,
    failed_count INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL CHECK(
        status IN ('previewed', 'completed', 'partial_success', 'failed', 'cancelled')
    ),
    headers_json TEXT NOT NULL DEFAULT '[]',
    column_mapping_json TEXT NOT NULL DEFAULT '{}',
    unknown_headers_json TEXT NOT NULL DEFAULT '[]',
    warnings_json TEXT NOT NULL DEFAULT '[]',
    summary_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    completed_at TEXT
);

CREATE TABLE IF NOT EXISTS csv_import_rows (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id INTEGER NOT NULL REFERENCES csv_import_batches(id) ON DELETE CASCADE,
    row_number INTEGER NOT NULL,
    raw_row_json TEXT NOT NULL,
    normalized_preview_json TEXT NOT NULL DEFAULT '{}',
    validation_status TEXT NOT NULL CHECK(
        validation_status IN ('valid', 'invalid', 'potential_duplicate')
    ),
    errors_json TEXT NOT NULL DEFAULT '[]',
    warnings_json TEXT NOT NULL DEFAULT '[]',
    duplicate_candidates_json TEXT NOT NULL DEFAULT '[]',
    imported_job_id INTEGER REFERENCES jobs(id) ON DELETE SET NULL,
    outcome TEXT NOT NULL DEFAULT 'pending' CHECK(
        outcome IN ('pending', 'imported', 'updated', 'unchanged', 'skipped_invalid', 'skipped_duplicate', 'failed', 'cancelled')
    ),
    outcome_reason TEXT,
    UNIQUE(batch_id, row_number)
);

CREATE INDEX IF NOT EXISTS idx_csv_rows_batch_status
    ON csv_import_rows(batch_id, validation_status);
