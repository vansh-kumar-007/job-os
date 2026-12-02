import { apiFetch } from "./client";

export interface ModelCandidateRecommendation {
  model_id: string;
  display_name: string;
  official_url: string;
  license_name: string;
  approx_download_size_gb: number;
  estimated_vram_gb: number;
  estimated_ram_gb: number;
  known_limitations: string;
  hardware_suitability: string;
  installed: boolean;
  benchmarked: boolean;
}

export interface HardwareProbeResponse {
  os_version: string;
  cpu_model: string;
  logical_cores: number;
  ram_total_gb: number;
  ram_available_gb: number;
  gpu_available: boolean;
  gpu_name: string | null;
  gpu_driver_version: string | null;
  vram_total_mb: number | null;
  vram_free_mb: number | null;
  vram_used_mb: number | null;
  gpu_utilization_pct: number | null;
  ollama_executable_found: boolean;
  ollama_service_running: boolean;
  ollama_status_label: string;
  ollama_endpoint: string;
  models_dir: string | null;
  disk_free_gb: Record<string, number>;
  installed_models: Array<Record<string, unknown>>;
  candidate_recommendations: ModelCandidateRecommendation[];
  prerequisite_notice: string | null;
  captured_at: string;
}

export interface ModelBenchmarkMedianSummary {
  model_name: string;
  model_family: string | null;
  parameter_size: string | null;
  quantization: string | null;
  model_size_bytes: number | null;
  model_license: string | null;
  context_length: number | null;
  measured_runs_count: number;
  passed_count: number;
  failed_count: number;
  timeout_count: number;
  failure_rate_pct: number;
  median_load_ms: number | null;
  median_first_response_ms: number | null;
  median_prompt_tok_s: number | null;
  median_gen_tok_s: number | null;
  median_total_ms: number | null;
  peak_vram_mb: number | null;
  max_ram_delta_mb: number | null;
  json_validity_pct: number;
  avg_quality_score: number;
}

export interface TaskModelRecommendation {
  task_role:
    | "company_research"
    | "jd_analysis"
    | "resume_assistance"
    | "interview_preparation"
    | "general_reasoning";
  recommended_model: string | null;
  recommendation_basis: "measured_benchmark" | "no_benchmarked_models";
  model_license: string | null;
  composite_score: number | null;
  reason: string;
}

export interface BenchmarkRunResponse {
  id: number;
  agent_run_id: number | null;
  hardware_snapshot_id: number;
  prompt_version: string;
  repetitions: number;
  warmup_enabled: boolean;
  categories: string[];
  models_requested: string[];
  status: string;
  error_code: string | null;
  safe_error_summary: string | null;
  report_rel_path: string | null;
  started_at: string;
  completed_at: string | null;
  duration_ms: number | null;
  comparison: ModelBenchmarkMedianSummary[];
  recommendations: TaskModelRecommendation[];
  results: Array<Record<string, unknown>>;
  hardware: HardwareProbeResponse | null;
}

export interface BenchmarkRunCreatePayload {
  models?: string[];
  categories?: string[];
  repetitions?: number;
  warmup_enabled?: boolean;
  timeout_seconds?: number;
}

export function fetchBenchmarkHardware(): Promise<HardwareProbeResponse> {
  return apiFetch<HardwareProbeResponse>("/agents/benchmarks/hardware");
}

export function runOllamaBenchmark(
  payload: BenchmarkRunCreatePayload = {},
): Promise<BenchmarkRunResponse> {
  return apiFetch<BenchmarkRunResponse>("/agents/benchmarks/run", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchBenchmarkRuns(limit = 10): Promise<BenchmarkRunResponse[]> {
  return apiFetch<BenchmarkRunResponse[]>(`/agents/benchmarks/runs?limit=${limit}`);
}

export function fetchBenchmarkRecommendations(): Promise<TaskModelRecommendation[]> {
  return apiFetch<TaskModelRecommendation[]>("/agents/benchmarks/recommendations");
}
