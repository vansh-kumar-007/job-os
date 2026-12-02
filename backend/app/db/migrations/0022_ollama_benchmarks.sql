-- P6.02: Ollama Hardware Snapshots, Benchmark Runs & Model Performance History

CREATE TABLE IF NOT EXISTS ollama_hardware_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    os_version TEXT NOT NULL,
    cpu_model TEXT NOT NULL,
    logical_cores INTEGER NOT NULL,
    ram_total_gb REAL NOT NULL,
    ram_available_gb REAL NOT NULL,
    gpu_available INTEGER NOT NULL CHECK(gpu_available IN (0, 1)),
    gpu_name TEXT,
    gpu_driver_version TEXT,
    vram_total_mb REAL,
    vram_free_mb REAL,
    ollama_executable_found INTEGER NOT NULL CHECK(ollama_executable_found IN (0, 1)),
    ollama_service_running INTEGER NOT NULL CHECK(ollama_service_running IN (0, 1)),
    ollama_endpoint TEXT NOT NULL,
    models_dir TEXT,
    disk_free_json TEXT NOT NULL DEFAULT '{}',
    captured_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ollama_benchmark_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_run_id INTEGER REFERENCES agent_runs(id) ON DELETE SET NULL,
    hardware_snapshot_id INTEGER NOT NULL REFERENCES ollama_hardware_snapshots(id) ON DELETE RESTRICT,
    prompt_version TEXT NOT NULL,
    repetitions INTEGER NOT NULL DEFAULT 2,
    warmup_enabled INTEGER NOT NULL DEFAULT 1 CHECK(warmup_enabled IN (0, 1)),
    categories_json TEXT NOT NULL DEFAULT '[]',
    models_requested_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL CHECK(
        status IN (
            'running',
            'succeeded',
            'failed',
            'cancelled',
            'refused_insufficient_resources',
            'ollama_unavailable'
        )
    ),
    error_code TEXT,
    safe_error_summary TEXT,
    recommendation_summary_json TEXT NOT NULL DEFAULT '{}',
    report_rel_path TEXT,
    started_at TEXT NOT NULL,
    completed_at TEXT,
    duration_ms INTEGER
);

CREATE TABLE IF NOT EXISTS ollama_model_benchmark_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    benchmark_run_id INTEGER NOT NULL REFERENCES ollama_benchmark_runs(id) ON DELETE CASCADE,
    model_name TEXT NOT NULL,
    model_family TEXT,
    parameter_size TEXT,
    quantization TEXT,
    model_size_bytes INTEGER,
    model_license TEXT,
    context_length INTEGER,
    category TEXT NOT NULL,
    repetition_index INTEGER NOT NULL,
    is_warmup INTEGER NOT NULL DEFAULT 0 CHECK(is_warmup IN (0, 1)),
    status TEXT NOT NULL CHECK(
        status IN ('passed', 'failed', 'timeout', 'malformed_output', 'cancelled')
    ),
    load_duration_ms REAL,
    first_response_ms REAL,
    prompt_eval_count INTEGER,
    prompt_eval_duration_ms REAL,
    prompt_tokens_per_sec REAL,
    eval_count INTEGER,
    eval_duration_ms REAL,
    gen_tokens_per_sec REAL,
    total_duration_ms REAL,
    vram_before_mb REAL,
    vram_peak_mb REAL,
    vram_after_mb REAL,
    gpu_util_pct REAL,
    ram_before_mb REAL,
    ram_after_mb REAL,
    json_valid INTEGER NOT NULL DEFAULT 0 CHECK(json_valid IN (0, 1)),
    schema_valid INTEGER NOT NULL DEFAULT 0 CHECK(schema_valid IN (0, 1)),
    output_quality_score REAL,
    error_message TEXT,
    raw_metrics_available INTEGER NOT NULL DEFAULT 0 CHECK(raw_metrics_available IN (0, 1)),
    recorded_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ollama_bench_runs_started ON ollama_benchmark_runs(started_at DESC);
CREATE INDEX IF NOT EXISTS idx_ollama_bench_results_run ON ollama_model_benchmark_results(benchmark_run_id, model_name);
CREATE INDEX IF NOT EXISTS idx_ollama_bench_results_model ON ollama_model_benchmark_results(model_name, category);
