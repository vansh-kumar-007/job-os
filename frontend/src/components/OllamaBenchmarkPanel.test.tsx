import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { OllamaBenchmarkPanel } from "./OllamaBenchmarkPanel";

afterEach(() => {
  vi.restoreAllMocks();
});

const MOCK_UNAVAILABLE_HW = {
  os_version: "Windows-11",
  cpu_model: "Intel",
  logical_cores: 12,
  ram_total_gb: 15.71,
  ram_available_gb: 6.2,
  gpu_available: true,
  gpu_name: "NVIDIA GeForce RTX 3050 6GB Laptop GPU",
  gpu_driver_version: "610.88",
  vram_total_mb: 6144,
  vram_free_mb: 5800,
  vram_used_mb: 200,
  gpu_utilization_pct: 5,
  ollama_executable_found: false,
  ollama_service_running: false,
  ollama_status_label: "Ollama not installed",
  ollama_endpoint: "http://127.0.0.1:11434",
  models_dir: "E:\\JobOS_Models",
  disk_free_gb: { "C:\\": 5.06, "D:\\": 75.85, "E:\\": 66.85 },
  installed_models: [],
  candidate_recommendations: [
    {
      model_id: "qwen2.5:3b",
      display_name: "Qwen 2.5 3B Instruct",
      official_url: "https://ollama.com/library/qwen2.5:3b",
      license_name: "Apache 2.0",
      approx_download_size_gb: 1.9,
      estimated_vram_gb: 2.4,
      estimated_ram_gb: 3.5,
      known_limitations: "Small model tradeoffs",
      hardware_suitability: "Strong fit for RTX 3050 6 GB VRAM.",
      installed: false,
      benchmarked: false,
    },
  ],
  prerequisite_notice: "Manual prerequisite required: Install Ollama locally.",
  captured_at: "2026-12-03T00:00:00Z",
};

describe("OllamaBenchmarkPanel", () => {
  it("renders manual prerequisite notice & zero fake numbers when Ollama is unavailable", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url === "/api/v1/agents/benchmarks/hardware") {
        return new Response(JSON.stringify(MOCK_UNAVAILABLE_HW), { status: 200 });
      }
      if (url.startsWith("/api/v1/agents/benchmarks/runs")) {
        return new Response(JSON.stringify([]), { status: 200 });
      }
      if (url === "/api/v1/agents/benchmarks/recommendations") {
        return new Response(
          JSON.stringify([
            {
              task_role: "jd_analysis",
              recommended_model: null,
              recommendation_basis: "no_benchmarked_models",
              model_license: null,
              composite_score: null,
              reason: "No measured benchmark trials exist yet for this task category.",
            },
          ]),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({}), { status: 404 });
    });

    render(<OllamaBenchmarkPanel />);
    await screen.findByText(/Ollama not installed/i);
    expect(screen.getByText(/Manual Local AI Prerequisite/i)).toBeTruthy();
    expect(screen.getByText(/NVIDIA GeForce RTX 3050 6GB Laptop GPU/i)).toBeTruthy();
    expect(screen.getByText("qwen2.5:3b")).toBeTruthy();
    expect(screen.getByText("Not Benchmarked")).toBeTruthy();
    const runBtn = screen.getByRole("button", { name: /Run Local Benchmark/i }) as HTMLButtonElement;
    expect(runBtn.disabled).toBe(true);
  });

  it("runs local benchmark when ready, shows measured comparison, and updates preferred model", async () => {
    let hasRun = false;
    let savedModel: string | null = null;

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method ?? "GET";
      if (url === "/api/v1/agents/benchmarks/hardware") {
        return new Response(
          JSON.stringify({
            ...MOCK_UNAVAILABLE_HW,
            ollama_executable_found: true,
            ollama_service_running: true,
            ollama_status_label: "Ollama ready (1 installed model(s))",
            installed_models: [{ model_id: "qwen2.5:3b" }],
            prerequisite_notice: null,
          }),
          { status: 200 },
        );
      }
      if (url === "/api/v1/agents/benchmarks/run" && method === "POST") {
        hasRun = true;
        return new Response(
          JSON.stringify({
            id: 4,
            agent_run_id: 9,
            hardware_snapshot_id: 1,
            prompt_version: "bench_v1.0",
            repetitions: 2,
            warmup_enabled: true,
            categories: ["structured_json"],
            models_requested: ["qwen2.5:3b"],
            status: "succeeded",
            error_code: null,
            safe_error_summary: null,
            report_rel_path: "System/AI_Benchmarks/benchmark_run_4.json",
            started_at: "2026-12-03T00:00:00Z",
            completed_at: "2026-12-03T00:00:04Z",
            duration_ms: 4000,
            comparison: [
              {
                model_name: "qwen2.5:3b",
                model_family: "qwen2",
                parameter_size: "3B",
                quantization: "Q4_K_M",
                model_size_bytes: null,
                model_license: "Apache 2.0",
                context_length: 32768,
                measured_runs_count: 4,
                passed_count: 4,
                failed_count: 0,
                timeout_count: 0,
                failure_rate_pct: 0,
                median_load_ms: 150,
                median_first_response_ms: 275,
                median_prompt_tok_s: 200,
                median_gen_tok_s: 82.5,
                median_total_ms: 680,
                peak_vram_mb: 2450,
                max_ram_delta_mb: 120,
                json_validity_pct: 100,
                avg_quality_score: 96,
              },
            ],
            recommendations: [],
            results: [],
            hardware: null,
          }),
          { status: 200 },
        );
      }
      if (url.startsWith("/api/v1/agents/benchmarks/runs")) {
        return new Response(
          JSON.stringify(
            hasRun
              ? [
                  {
                    id: 4,
                    status: "succeeded",
                    report_rel_path: "System/AI_Benchmarks/benchmark_run_4.json",
                    comparison: [
                      {
                        model_name: "qwen2.5:3b",
                        measured_runs_count: 4,
                        passed_count: 4,
                        median_gen_tok_s: 82.5,
                        median_first_response_ms: 275,
                        peak_vram_mb: 2450,
                        json_validity_pct: 100,
                      },
                    ],
                    recommendations: [],
                    results: [],
                    hardware: null,
                  },
                ]
              : [],
          ),
          { status: 200 },
        );
      }
      if (url === "/api/v1/agents/benchmarks/recommendations") {
        return new Response(
          JSON.stringify([
            {
              task_role: "jd_analysis",
              recommended_model: hasRun ? "qwen2.5:3b" : null,
              recommendation_basis: hasRun ? "measured_benchmark" : "no_benchmarked_models",
              model_license: "Apache 2.0",
              composite_score: hasRun ? 95 : null,
              reason: hasRun ? "Measured 82.5 tok/s." : "No trials yet.",
            },
          ]),
          { status: 200 },
        );
      }
      if (url === "/api/v1/agents/providers/preferences" && method === "PATCH") {
        const body = JSON.parse(String(init?.body ?? "{}"));
        savedModel = body.preferred_ollama_model;
        return new Response(JSON.stringify({ preferred_ollama_model: savedModel }), { status: 200 });
      }
      return new Response(JSON.stringify({}), { status: 404 });
    });

    const onPreferred = vi.fn();
    render(<OllamaBenchmarkPanel onPreferredModelSelected={onPreferred} />);
    await screen.findByText(/Ollama ready/i);

    fireEvent.click(screen.getByRole("button", { name: /Run Local Benchmark/i }));
    await screen.findByText(/Measured Model Comparison \(Run #4/i);
    expect((await screen.findAllByText(/82\.5 tok\/s/i)).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/2450 MB/)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /Use as Preferred/i }));
    await waitFor(() => expect(savedModel).toBe("qwen2.5:3b"));
    expect(onPreferred).toHaveBeenCalledTimes(1);
  });
});
