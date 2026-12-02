# Ollama Local Hardware Benchmarking & Model Selection (RTX 3050 6 GB)

## Overview
Phase `P6.02` provides a strictly non-sensitive, locally controlled benchmark harness (`ollama_benchmark.run_model_benchmark`) managed through the Central Agent Orchestrator. It probes host hardware (`nvidia-smi` GPU/VRAM telemetry, Win32/OS RAM, drive free space, and local Ollama daemon reachability) and executes structured synthetic benchmark trials across 5 task categories **only against models already installed locally by the user**.

## Strict Cost & Privacy Guarantees
- **₹0 Always:** Never triggers `ollama pull`, never installs Ollama automatically, and never falls back to paid cloud endpoints.
- **Zero Candidate PII:** All prompts in `BENCHMARK_PROMPTS` (`bench_v1.0`) use purely synthetic engineering text. Saved reports (`D:\JobOS_Data\System\AI_Benchmarks\benchmark_run_<id>.json`) contain hardware snapshots, latency/token speeds, and scores — never resume content or private personal records.
- **No Fabricated Numbers:** When Ollama is unavailable, un-installed, returns zero/missing timing telemetry, or fails schema validation, `prompt_tokens_per_sec` / `gen_tokens_per_sec` remain `None` (`raw_metrics_available=false`) and task recommendations report `no_benchmarked_models`.
- **Resource Headroom & Sequential Unload:** Refuses runs if free system RAM or disk headroom falls below safety thresholds (`INSUFFICIENT_RAM` / `INSUFFICIENT_DISK`), runs models one at a time, and sends `keep_alive: 0` unload requests between models to clear RTX 3050 VRAM cleanly.

## Observed Host Hardware Baseline (Pre-Benchmark State)
- **GPU:** `NVIDIA GeForce RTX 3050 6GB Laptop GPU` (Driver `610.88`, `6144 MiB` total VRAM, `~5803 MiB` free idle).
- **RAM / CPU:** `15.71 GB` total RAM (`12` logical cores); available free RAM tight when browsers/IDEs are open (pre-flight check protects against thrashing).
- **Storage Isolation:** `C:\` has limited space (`~5.06 GB` free); `OLLAMA_MODELS` should be pointed to `E:\JobOS_Models` (`~66.85 GB` free) before pulling any weights manually.
- **Ollama Daemon State at P6.02 Delivery:** Ollama is not yet installed (`shutil.which("ollama") -> None`), so all live probes cleanly show `"Ollama not installed"` with manual setup instructions and zero synthetic model benchmarks.

## Candidate Models Register (RTX 3050 6 GB Reference Only)
| Model Tag | Est. Download | Est. VRAM | License | Intended Role Fit |
| :--- | :--- | :--- | :--- | :--- |
| `qwen2.5:3b` | ~1.9 GB | ~2.4 GB | Apache 2.0 | Structured JSON & JD understanding |
| `gemma3:4b` | ~3.3 GB | ~3.6 GB | Gemma Terms of Use | Concise summarization & technical prose |
| `llama3.2:3b` | ~2.0 GB | ~2.5 GB | Llama 3.2 Community | Lightweight reasoning (attribution notice applies) |
| `deepseek-r1:1.5b` | ~1.1 GB | ~1.6 GB | MIT | Ultra-light reasoning under tight RAM/VRAM |

## Schema, API & UI Surface
- **Migration:** `0022_ollama_benchmarks.sql` (`ollama_hardware_snapshots`, `ollama_benchmark_runs`, `ollama_model_benchmark_results`).
- **API (`/api/v1/agents/benchmarks/*`):**
  - `GET /hardware` — Live hardware, disk, GPU & Ollama runtime probe.
  - `POST /run` — Executes tracked benchmark via `AgentOrchestrator` (`ollama_benchmark.run_model_benchmark`).
  - `GET /runs` / `GET /runs/{run_id}` — Historical benchmark runs preserving all past trials.
  - `POST /runs/{run_id}/cancel` — Cooperative cancellation of an active run.
  - `GET /recommendations` — Measured task-to-model recommendations across `company_research`, `jd_analysis`, `resume_assistance`, `interview_preparation`, `general_reasoning`.
- **UI:** Embedded in `AI & Agents` and `Settings` (`OllamaBenchmarkPanel.tsx`) with direct **Use as Preferred** action updating `preferred_ollama_model`.
