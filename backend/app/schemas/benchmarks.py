"""Pydantic schemas for P6.02 Local Ollama Hardware Detection, Benchmarking & Model Recommendations."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

BenchmarkCategory = Literal[
    "basic_reasoning",
    "structured_json",
    "jd_understanding",
    "summarization",
    "technical_explanation",
]

RecommendationRole = Literal[
    "company_research",
    "jd_analysis",
    "resume_assistance",
    "interview_preparation",
    "general_reasoning",
]


class HardwareProbeResponse(BaseModel):
    os_version: str
    cpu_model: str
    logical_cores: int
    ram_total_gb: float
    ram_available_gb: float
    gpu_available: bool
    gpu_name: str | None = None
    gpu_driver_version: str | None = None
    vram_total_mb: float | None = None
    vram_free_mb: float | None = None
    vram_used_mb: float | None = None
    gpu_utilization_pct: float | None = None
    ollama_executable_found: bool
    ollama_service_running: bool
    ollama_status_label: str
    ollama_endpoint: str
    models_dir: str | None = None
    disk_free_gb: dict[str, float] = Field(default_factory=dict)
    installed_models: list[dict[str, Any]] = Field(default_factory=list)
    candidate_recommendations: list["ModelCandidateRecommendation"] = Field(default_factory=list)
    prerequisite_notice: str | None = None
    captured_at: str


class ModelCandidateRecommendation(BaseModel):
    model_id: str
    display_name: str
    official_url: str
    license_name: str
    approx_download_size_gb: float
    estimated_vram_gb: float
    estimated_ram_gb: float
    known_limitations: str
    hardware_suitability: str
    installed: bool = False
    benchmarked: bool = False


class BenchmarkRunCreateRequest(BaseModel):
    models: list[str] = Field(default_factory=list, description="Empty means all installed Ollama models.")
    categories: list[BenchmarkCategory] = Field(
        default_factory=lambda: [
            "basic_reasoning",
            "structured_json",
            "jd_understanding",
            "summarization",
            "technical_explanation",
        ]
    )
    repetitions: int = Field(default=2, ge=1, le=5)
    warmup_enabled: bool = True
    timeout_seconds: int = Field(default=60, ge=5, le=300)
    min_free_ram_gb: float = Field(default=0.75, ge=0.1, le=16.0)
    min_free_disk_gb: float = Field(default=0.25, ge=0.05, le=50.0)


class ModelBenchmarkMedianSummary(BaseModel):
    model_name: str
    model_family: str | None = None
    parameter_size: str | None = None
    quantization: str | None = None
    model_size_bytes: int | None = None
    model_license: str | None = None
    context_length: int | None = None
    measured_runs_count: int
    passed_count: int
    failed_count: int
    timeout_count: int
    failure_rate_pct: float
    median_load_ms: float | None = None
    median_first_response_ms: float | None = None
    median_prompt_tok_s: float | None = None
    median_gen_tok_s: float | None = None
    median_total_ms: float | None = None
    peak_vram_mb: float | None = None
    max_ram_delta_mb: float | None = None
    json_validity_pct: float
    avg_quality_score: float


class BenchmarkTrialResultResponse(BaseModel):
    id: int
    benchmark_run_id: int
    model_name: str
    model_family: str | None = None
    parameter_size: str | None = None
    quantization: str | None = None
    model_license: str | None = None
    context_length: int | None = None
    category: str
    repetition_index: int
    is_warmup: bool
    status: str
    load_duration_ms: float | None = None
    first_response_ms: float | None = None
    prompt_eval_count: int | None = None
    prompt_tokens_per_sec: float | None = None
    eval_count: int | None = None
    gen_tokens_per_sec: float | None = None
    total_duration_ms: float | None = None
    vram_before_mb: float | None = None
    vram_peak_mb: float | None = None
    vram_after_mb: float | None = None
    gpu_util_pct: float | None = None
    ram_before_mb: float | None = None
    ram_after_mb: float | None = None
    json_valid: bool
    schema_valid: bool
    output_quality_score: float | None = None
    error_message: str | None = None
    raw_metrics_available: bool
    recorded_at: str


class TaskModelRecommendationResponse(BaseModel):
    task_role: RecommendationRole
    recommended_model: str | None = None
    recommendation_basis: Literal["measured_benchmark", "no_benchmarked_models"]
    model_license: str | None = None
    composite_score: float | None = None
    reason: str


class BenchmarkRunResponse(BaseModel):
    id: int
    agent_run_id: int | None = None
    hardware_snapshot_id: int
    prompt_version: str
    repetitions: int
    warmup_enabled: bool
    categories: list[str]
    models_requested: list[str]
    status: str
    error_code: str | None = None
    safe_error_summary: str | None = None
    report_rel_path: str | None = None
    started_at: str
    completed_at: str | None = None
    duration_ms: int | None = None
    comparison: list[ModelBenchmarkMedianSummary] = Field(default_factory=list)
    recommendations: list[TaskModelRecommendationResponse] = Field(default_factory=list)
    results: list[BenchmarkTrialResultResponse] = Field(default_factory=list)
    hardware: HardwareProbeResponse | None = None


HardwareProbeResponse.model_rebuild()
