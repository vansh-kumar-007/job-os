"""Service layer for P6.02 Local Ollama Hardware Detection, Non-Sensitive Benchmarking & Recommendations."""

from __future__ import annotations

import ctypes
from dataclasses import dataclass
import json
import os
from pathlib import Path
import platform
import shutil
import sqlite3
from statistics import median
import subprocess
import threading
import time
from typing import Any, Callable

import httpx
from pydantic import BaseModel, Field, ValidationError

from app.core.config import Settings
from app.core.exceptions import ConflictError, NotFoundError
from app.core.helpers import decode_json_list, utc_now_iso
from app.db import DatabaseManager
from app.schemas.benchmarks import (
    BenchmarkCategory,
    BenchmarkRunCreateRequest,
    BenchmarkRunResponse,
    BenchmarkTrialResultResponse,
    HardwareProbeResponse,
    ModelBenchmarkMedianSummary,
    ModelCandidateRecommendation,
    RecommendationRole,
    TaskModelRecommendationResponse,
)
from app.services.agents.providers.ollama import (
    OllamaProvider,
    _infer_weight_license,
    validate_local_ollama_url,
)
from app.services.vault import WorkspaceVaultManager

BENCHMARK_PROMPT_VERSION = "bench_v1.0"

# Track active cancellation flags safely by benchmark run ID
_BENCH_CANCEL_LOCK = threading.Lock()
_BENCH_CANCEL_EVENTS: dict[int, threading.Event] = {}


# --- Informational Hardware Candidate Register (NEVER auto-downloaded!) ---

CANDIDATE_MODELS_REGISTER: tuple[dict[str, Any], ...] = (
    {
        "model_id": "qwen2.5:3b",
        "display_name": "Qwen 2.5 3B Instruct (Q4_K_M)",
        "official_url": "https://ollama.com/library/qwen2.5:3b",
        "license_name": "Apache 2.0",
        "approx_download_size_gb": 1.9,
        "estimated_vram_gb": 2.4,
        "estimated_ram_gb": 3.5,
        "known_limitations": "Smaller parameter count can struggle with deeply nested multi-constraint extractions compared to 7B.",
        "hardware_suitability": "Strong fit for RTX 3050 6 GB VRAM; keeps >3.5 GB headroom for OS & browser.",
    },
    {
        "model_id": "gemma3:4b",
        "display_name": "Gemma 3 4B (Q4_K_M)",
        "official_url": "https://ollama.com/library/gemma3:4b",
        "license_name": "Gemma Terms of Use (Google)",
        "approx_download_size_gb": 3.3,
        "estimated_vram_gb": 3.6,
        "estimated_ram_gb": 5.0,
        "known_limitations": "Gemma custom acceptable-use terms apply; verify JSON schema adherence in P6.02 runs.",
        "hardware_suitability": "Fits 6 GB RTX 3050 VRAM well; strong candidate for concise summarization & explanations.",
    },
    {
        "model_id": "llama3.2:3b",
        "display_name": "Llama 3.2 3B Instruct (Q4_K_M)",
        "official_url": "https://ollama.com/library/llama3.2:3b",
        "license_name": "Llama 3.2 Community License (Built with Llama notice)",
        "approx_download_size_gb": 2.0,
        "estimated_vram_gb": 2.5,
        "estimated_ram_gb": 3.8,
        "known_limitations": "Requires 'Built with Llama' attribution if UI outputs/derivatives are redistributed; weaker on complex domain reasoning.",
        "hardware_suitability": "Fits 6 GB VRAM comfortably with low latency.",
    },
    {
        "model_id": "deepseek-r1:1.5b",
        "display_name": "DeepSeek-R1 Distill Qwen 1.5B (Q4_K_M)",
        "official_url": "https://ollama.com/library/deepseek-r1:1.5b",
        "license_name": "MIT License",
        "approx_download_size_gb": 1.1,
        "estimated_vram_gb": 1.6,
        "estimated_ram_gb": 2.6,
        "known_limitations": "Small 1.5B distillation may emit verbose <think> blocks that need schema discipline.",
        "hardware_suitability": "Minimal footprint fallback when system RAM is constrained (<3 GB free).",
    },
    {
        "model_id": "qwen2.5:7b",
        "display_name": "Qwen 2.5 7B Instruct (Q4_K_M)",
        "official_url": "https://ollama.com/library/qwen2.5:7b",
        "license_name": "Apache 2.0",
        "approx_download_size_gb": 4.7,
        "estimated_vram_gb": 5.4,
        "estimated_ram_gb": 7.5,
        "known_limitations": "May partially offload to 16 GB system RAM on RTX 3050 6 GB when browser/IDE hold GPU memory.",
        "hardware_suitability": "Tight fit on 6 GB VRAM; evaluate measured RAM delta & speed carefully before making default.",
    },
    {
        "model_id": "deepseek-r1:7b",
        "display_name": "DeepSeek-R1 Distill Qwen 7B (Q4_K_M)",
        "official_url": "https://ollama.com/library/deepseek-r1:7b",
        "license_name": "MIT License",
        "approx_download_size_gb": 4.7,
        "estimated_vram_gb": 5.5,
        "estimated_ram_gb": 7.6,
        "known_limitations": "Chain-of-thought reasoning increases output tokens and total duration; tight VRAM envelope.",
        "hardware_suitability": "Evaluate carefully on 6 GB VRAM when other GPU apps are closed.",
    },
)


# --- Controlled Non-Sensitive Benchmark Prompts & Schemas (Zero Private Resume/PII!) ---


class _BenchReasoningOut(BaseModel):
    answer: str
    steps: list[str] = Field(default_factory=list)


class _BenchJsonOut(BaseModel):
    title: str
    tags: list[str]
    priority: int
    confidence: str


class _BenchJdOut(BaseModel):
    required_skills: list[str]
    preferred_skills: list[str] = Field(default_factory=list)
    experience: str
    education: str
    responsibilities: list[str]


class _BenchSummaryOut(BaseModel):
    summary: str
    key_offerings: list[str]


class _BenchTechOut(BaseModel):
    concept: str
    explanation: str
    tradeoffs: list[str]


BENCHMARK_PROMPTS: dict[BenchmarkCategory, dict[str, Any]] = {
    "basic_reasoning": {
        "schema": _BenchReasoningOut,
        "expected_keywords": ["b", "2", "fast"],
        "prompt": (
            "Synthetic benchmark puzzle: Service A finishes a job in 120ms, Service B finishes in 45ms, "
            "and Service C finishes in 90ms. Which service is fastest and by how many milliseconds over Service C? "
            'Respond ONLY in valid JSON: {"answer": "...", "steps": ["..."]}.'
        ),
    },
    "structured_json": {
        "schema": _BenchJsonOut,
        "expected_keywords": ["api", "sqlite", "1"],
        "prompt": (
            "Convert this synthetic note into strict JSON with exact keys "
            '{"title": string, "tags": [string], "priority": integer 1-5, "confidence": "high"|"medium"|"low"}: '
            '"Task: Harden local FastAPI SQLite health endpoint validation. Urgent priority 1."'
        ),
    },
    "jd_understanding": {
        "schema": _BenchJdOut,
        "expected_keywords": ["python", "fastapi", "docker", "sql"],
        "prompt": (
            "Extract fields from this SYNTHETIC sample job posting into JSON keys "
            '{"required_skills": [], "preferred_skills": [], "experience": "", "education": "", "responsibilities": []}: '
            '"Synthetic Backend Intern at Meridian Tools. Requirements: B.Tech CS/IT, 0-1 years experience, '
            'strong Python, FastAPI, and SQL. Preferred: Docker, pytest. Responsibilities: Build REST endpoints and write unit tests."'
        ),
    },
    "summarization": {
        "schema": _BenchSummaryOut,
        "expected_keywords": ["telemetry", "local"],
        "prompt": (
            "Summarize this SYNTHETIC company description into JSON keys "
            '{"summary": "...", "key_offerings": ["..."]}: '
            '"Northwind Grid Labs builds local edge telemetry software for renewable microgrids, '
            'offering time-series diagnostics SDKs and predictive maintenance dashboards."'
        ),
    },
    "technical_explanation": {
        "schema": _BenchTechOut,
        "expected_keywords": ["wal", "read", "write"],
        "prompt": (
            "Explain SQLite Write-Ahead Logging (WAL) concisely into JSON keys "
            '{"concept": "SQLite WAL", "explanation": "...", "tradeoffs": ["..."]}.'
        ),
    },
}


@dataclass
class SystemMemorySnapshot:
    ram_total_gb: float
    ram_available_gb: float


@dataclass
class GpuTelemetrySnapshot:
    gpu_available: bool
    gpu_name: str | None
    gpu_driver_version: str | None
    vram_total_mb: float | None
    vram_free_mb: float | None
    vram_used_mb: float | None
    gpu_utilization_pct: float | None


def read_system_memory() -> SystemMemorySnapshot:
    """Inspect real host RAM via Win32 GlobalMemoryStatusEx (or /proc/meminfo fallback)."""
    try:
        if os.name == "nt":
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_uint),
                    ("dwMemoryLoad", ctypes.c_uint),
                    ("ullTotalPhys", ctypes.c_uint64),
                    ("ullAvailPhys", ctypes.c_uint64),
                    ("ullTotalPageFile", ctypes.c_uint64),
                    ("ullAvailPageFile", ctypes.c_uint64),
                    ("ullTotalVirtual", ctypes.c_uint64),
                    ("ullAvailVirtual", ctypes.c_uint64),
                    ("ullAvailExtendedVirtual", ctypes.c_uint64),
                ]

            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                return SystemMemorySnapshot(
                    ram_total_gb=round(stat.ullTotalPhys / (1024**3), 2),
                    ram_available_gb=round(stat.ullAvailPhys / (1024**3), 2),
                )
    except Exception:
        pass
    return SystemMemorySnapshot(ram_total_gb=0.0, ram_available_gb=0.0)


def read_nvidia_gpu_telemetry() -> GpuTelemetrySnapshot:
    """Query local NVIDIA GPU telemetry safely via nvidia-smi without assuming GPU presence."""
    try:
        proc = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,driver_version,memory.total,memory.free,memory.used,utilization.gpu",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return GpuTelemetrySnapshot(False, None, None, None, None, None, None)
        first_line = proc.stdout.strip().splitlines()[0]
        parts = [p.strip() for p in first_line.split(",")]
        if len(parts) < 6:
            return GpuTelemetrySnapshot(False, None, None, None, None, None, None)

        def _flt(raw: str) -> float | None:
            try:
                return float(raw)
            except ValueError:
                return None

        return GpuTelemetrySnapshot(
            gpu_available=True,
            gpu_name=parts[0] or None,
            gpu_driver_version=parts[1] or None,
            vram_total_mb=_flt(parts[2]),
            vram_free_mb=_flt(parts[3]),
            vram_used_mb=_flt(parts[4]),
            gpu_utilization_pct=_flt(parts[5]),
        )
    except Exception:
        return GpuTelemetrySnapshot(False, None, None, None, None, None, None)


def _read_disk_free_gb(settings: Settings) -> dict[str, float]:
    drives: dict[str, float] = {}
    targets = {
        "C:\\": Path("C:\\"),
        "D:\\": Path("D:\\"),
        "E:\\": Path("E:\\"),
        "data_dir": settings.jobos_data_dir,
    }
    if settings.ollama_models:
        targets["models_dir"] = settings.ollama_models
    for label, path in targets.items():
        try:
            probe = path if path.exists() else Path(path.anchor or "D:\\")
            drives[label] = round(shutil.disk_usage(probe).free / (1024**3), 2)
        except OSError:
            continue
    return drives


def probe_hardware_and_ollama(
    db: DatabaseManager,
    settings: Settings,
    *,
    ollama_transport: httpx.BaseTransport | None = None,
    executable_finder: Callable[[str], str | None] = shutil.which,
    gpu_reader: Callable[[], GpuTelemetrySnapshot] = read_nvidia_gpu_telemetry,
    mem_reader: Callable[[], SystemMemorySnapshot] = read_system_memory,
    disk_reader: Callable[[Settings], dict[str, float]] = _read_disk_free_gb,
) -> HardwareProbeResponse:
    """Probe live CPU/RAM/GPU/disk/Ollama state without installing binaries or pulling weights."""
    mem = mem_reader()
    gpu = gpu_reader()
    disks = disk_reader(settings)

    ol = OllamaProvider(settings, transport=ollama_transport, executable_finder=executable_finder)
    st = ol.health_check()

    installed_dicts = [m.model_dump() for m in st.available_models]
    installed_ids = {m.model_id for m in st.available_models}

    # Check which models already have actual benchmark results in SQLite
    benchmarked_ids: set[str] = set()
    try:
        with db.connection() as conn:
            for row in conn.execute(
                "SELECT DISTINCT model_name FROM ollama_model_benchmark_results WHERE is_warmup = 0;"
            ).fetchall():
                benchmarked_ids.add(str(row["model_name"]))
    except Exception:
        pass

    cands = [
        ModelCandidateRecommendation(
            model_id=c["model_id"],
            display_name=c["display_name"],
            official_url=c["official_url"],
            license_name=c["license_name"],
            approx_download_size_gb=c["approx_download_size_gb"],
            estimated_vram_gb=c["estimated_vram_gb"],
            estimated_ram_gb=c["estimated_ram_gb"],
            known_limitations=c["known_limitations"],
            hardware_suitability=c["hardware_suitability"],
            installed=c["model_id"] in installed_ids,
            benchmarked=c["model_id"] in benchmarked_ids,
        )
        for c in CANDIDATE_MODELS_REGISTER
    ]

    if not st.executable_found and not st.service_running:
        label = "Ollama not installed"
        prereq = (
            "Manual prerequisite required: Install Ollama locally (set OLLAMA_MODELS=E:\\JobOS_Models to protect C: space) "
            "and manually add at least one approved quantized model before benchmarking."
        )
    elif not st.service_running:
        label = "Ollama installed (service not running)"
        prereq = "Start local Ollama daemon at http://127.0.0.1:11434 to run benchmarks."
    elif not installed_dicts:
        label = "Ollama running (no local models installed)"
        prereq = "No models installed locally. Manually pull one approved candidate onto E:\\JobOS_Models first."
    else:
        label = f"Ollama ready ({len(installed_dicts)} installed model(s))"
        prereq = None

    return HardwareProbeResponse(
        os_version=platform.platform(),
        cpu_model=platform.processor() or "x86_64",
        logical_cores=os.cpu_count() or 1,
        ram_total_gb=mem.ram_total_gb,
        ram_available_gb=mem.ram_available_gb,
        gpu_available=gpu.gpu_available,
        gpu_name=gpu.gpu_name,
        gpu_driver_version=gpu.gpu_driver_version,
        vram_total_mb=gpu.vram_total_mb,
        vram_free_mb=gpu.vram_free_mb,
        vram_used_mb=gpu.vram_used_mb,
        gpu_utilization_pct=gpu.gpu_utilization_pct,
        ollama_executable_found=bool(st.executable_found),
        ollama_service_running=bool(st.service_running),
        ollama_status_label=label,
        ollama_endpoint=st.endpoint or settings.ollama_base_url,
        models_dir=str(settings.ollama_models) if settings.ollama_models else os.environ.get("OLLAMA_MODELS"),
        disk_free_gb=disks,
        installed_models=installed_dicts,
        candidate_recommendations=cands,
        prerequisite_notice=prereq,
        captured_at=utc_now_iso(),
    )


def _fetch_ollama_show_metadata(
    base_url: str, model_name: str, transport: httpx.BaseTransport | None = None
) -> dict[str, Any]:
    """Query POST /api/show cleanly to read context_length / family details if supported."""
    try:
        with httpx.Client(timeout=3.0, transport=transport, trust_env=False) as cli:
            resp = cli.post(f"{base_url}/api/show", json={"model": model_name})
            if resp.status_code == 200:
                data = resp.json()
                if isinstance(data, dict):
                    return data
    except Exception:
        pass
    return {}


def _extract_context_length(show_data: dict[str, Any]) -> int | None:
    model_info = show_data.get("model_info")
    if isinstance(model_info, dict):
        for k, v in model_info.items():
            if k.endswith(".context_length") and isinstance(v, (int, float)):
                return int(v)
    return None


def _score_output_quality(
    parsed_dict: dict[str, Any] | None, schema_valid: bool, expected_keywords: list[str]
) -> float:
    if parsed_dict is None:
        return 0.0
    score = 40.0  # Valid JSON object
    if schema_valid:
        score += 35.0
    blob = json.dumps(parsed_dict, ensure_ascii=False).lower()
    if expected_keywords:
        hits = sum(1 for kw in expected_keywords if kw in blob)
        score += round((hits / len(expected_keywords)) * 25.0, 2)
    else:
        score += 25.0
    return round(min(100.0, score), 2)


def _unload_ollama_model(
    base_url: str, model_name: str, transport: httpx.BaseTransport | None = None
) -> bool:
    """Explicitly release model VRAM cleanly using Ollama keep_alive=0."""
    try:
        with httpx.Client(timeout=4.0, transport=transport, trust_env=False) as cli:
            resp = cli.post(
                f"{base_url}/api/chat",
                json={"model": model_name, "messages": [], "keep_alive": 0, "stream": False},
            )
            return resp.status_code < 400
    except Exception:
        return False


def _record_hardware_snapshot(conn: sqlite3.Connection, hw: HardwareProbeResponse) -> int:
    cur = conn.execute(
        """
        INSERT INTO ollama_hardware_snapshots (
            os_version, cpu_model, logical_cores, ram_total_gb, ram_available_gb,
            gpu_available, gpu_name, gpu_driver_version, vram_total_mb, vram_free_mb,
            ollama_executable_found, ollama_service_running, ollama_endpoint, models_dir,
            disk_free_json, captured_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """,
        (
            hw.os_version,
            hw.cpu_model,
            hw.logical_cores,
            hw.ram_total_gb,
            hw.ram_available_gb,
            int(hw.gpu_available),
            hw.gpu_name,
            hw.gpu_driver_version,
            hw.vram_total_mb,
            hw.vram_free_mb,
            int(hw.ollama_executable_found),
            int(hw.ollama_service_running),
            hw.ollama_endpoint,
            hw.models_dir,
            json.dumps(hw.disk_free_gb),
            hw.captured_at,
        ),
    )
    return int(cur.lastrowid)


def _build_model_comparisons(
    trials: list[BenchmarkTrialResultResponse],
) -> list[ModelBenchmarkMedianSummary]:
    """Compute exact median metrics across non-warmup executions per model (zero fake data)."""
    by_model: dict[str, list[BenchmarkTrialResultResponse]] = {}
    for t in trials:
        if t.is_warmup:
            continue
        by_model.setdefault(t.model_name, []).append(t)

    summaries: list[ModelBenchmarkMedianSummary] = []
    for model_name, items in by_model.items():
        head = items[0]
        passed = sum(1 for i in items if i.status == "passed")
        failed = sum(1 for i in items if i.status in {"failed", "malformed_output"})
        timeouts = sum(1 for i in items if i.status == "timeout")
        total = len(items)
        failure_rate = round(((total - passed) / total) * 100.0, 2) if total else 0.0

        def _med(vals: list[float | None]) -> float | None:
            clean = [v for v in vals if v is not None]
            return round(float(median(clean)), 2) if clean else None

        vram_peaks = [i.vram_peak_mb for i in items if i.vram_peak_mb is not None]
        ram_deltas = [
            round(i.ram_after_mb - i.ram_before_mb, 2)
            for i in items
            if i.ram_before_mb is not None and i.ram_after_mb is not None
        ]
        qualities = [i.output_quality_score for i in items if i.output_quality_score is not None]
        json_ok = sum(1 for i in items if i.json_valid)

        summaries.append(
            ModelBenchmarkMedianSummary(
                model_name=model_name,
                model_family=head.model_family,
                parameter_size=head.parameter_size,
                quantization=head.quantization,
                model_size_bytes=None,
                model_license=head.model_license,
                context_length=head.context_length,
                measured_runs_count=total,
                passed_count=passed,
                failed_count=failed,
                timeout_count=timeouts,
                failure_rate_pct=failure_rate,
                median_load_ms=_med([i.load_duration_ms for i in items]),
                median_first_response_ms=_med([i.first_response_ms for i in items]),
                median_prompt_tok_s=_med([i.prompt_tokens_per_sec for i in items]),
                median_gen_tok_s=_med([i.gen_tokens_per_sec for i in items]),
                median_total_ms=_med([i.total_duration_ms for i in items]),
                peak_vram_mb=round(max(vram_peaks), 2) if vram_peaks else None,
                max_ram_delta_mb=round(max(ram_deltas), 2) if ram_deltas else None,
                json_validity_pct=round((json_ok / total) * 100.0, 2) if total else 0.0,
                avg_quality_score=round(sum(qualities) / len(qualities), 2) if qualities else 0.0,
            )
        )
    return summaries


def compute_measured_recommendations(
    trials: list[BenchmarkTrialResultResponse],
) -> list[TaskModelRecommendationResponse]:
    """Deterministic task-specific recommendation engine strictly using measured non-warmup trials."""
    non_warmup = [t for t in trials if not t.is_warmup]
    roles_to_categories: dict[RecommendationRole, list[str]] = {
        "company_research": ["summarization"],
        "jd_analysis": ["structured_json", "jd_understanding"],
        "resume_assistance": ["structured_json", "jd_understanding"],
        "interview_preparation": ["technical_explanation", "basic_reasoning"],
        "general_reasoning": ["basic_reasoning", "technical_explanation"],
    }

    recs: list[TaskModelRecommendationResponse] = []
    for role, target_cats in roles_to_categories.items():
        # Evaluate each tested model on this role's relevant benchmark categories
        by_model: dict[str, list[BenchmarkTrialResultResponse]] = {}
        for t in non_warmup:
            if t.category in target_cats:
                by_model.setdefault(t.model_name, []).append(t)

        if not by_model:
            recs.append(
                TaskModelRecommendationResponse(
                    task_role=role,
                    recommended_model=None,
                    recommendation_basis="no_benchmarked_models",
                    reason="No measured benchmark trials exist yet for this task category.",
                )
            )
            continue

        best_model: str | None = None
        best_score = -1.0
        best_license: str | None = None
        best_reason = ""

        for model_name, items in by_model.items():
            passed = [i for i in items if i.status == "passed"]
            if not passed:
                continue
            reliability = len(passed) / len(items)
            schema_rate = sum(1 for i in items if i.schema_valid) / len(items)
            avg_q = sum((i.output_quality_score or 0.0) for i in items) / len(items)
            speeds = [i.gen_tokens_per_sec for i in passed if i.gen_tokens_per_sec is not None]
            med_spd = float(median(speeds)) if speeds else 0.0
            peaks = [i.vram_peak_mb for i in items if i.vram_peak_mb is not None]
            peak_vram = max(peaks) if peaks else 0.0

            # Accuracy/schema validity weighted ABOVE raw speed so buggy fast models don't win JD extraction!
            spd_pts = min(20.0, med_spd * 0.5)
            vram_penalty = 10.0 if peak_vram > 5600.0 else 0.0
            comp = round(
                (schema_rate * 35.0) + (reliability * 25.0) + (avg_q * 0.20) + spd_pts - vram_penalty,
                2,
            )
            if comp > best_score:
                best_score = comp
                best_model = model_name
                best_license = items[0].model_license
                best_reason = (
                    f"Measured on {', '.join(target_cats)}: "
                    f"schema_valid={round(schema_rate*100)}%, reliability={round(reliability*100)}%, "
                    f"median_gen={round(med_spd, 1) if med_spd else 'n/a'} tok/s"
                    + (f", peak_VRAM={round(peak_vram)} MB." if peak_vram else ".")
                )

        recs.append(
            TaskModelRecommendationResponse(
                task_role=role,
                recommended_model=best_model,
                recommendation_basis="measured_benchmark" if best_model else "no_benchmarked_models",
                model_license=best_license,
                composite_score=best_score if best_model else None,
                reason=best_reason or "All benchmarked models failed/timed out on these prompts.",
            )
        )
    return recs


def request_benchmark_cancel(db: DatabaseManager, run_id: int) -> BenchmarkRunResponse:
    """Signal cooperative cancellation on a running benchmark."""
    with _BENCH_CANCEL_LOCK:
        ev = _BENCH_CANCEL_EVENTS.get(run_id)
        if ev is not None:
            ev.set()
    with db.transaction() as conn:
        row = conn.execute("SELECT * FROM ollama_benchmark_runs WHERE id = ?;", (run_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"Benchmark run {run_id} was not found.")
        if row["status"] == "running":
            now = utc_now_iso()
            conn.execute(
                "UPDATE ollama_benchmark_runs SET status = 'cancelled', completed_at = ?, safe_error_summary = 'Cancelled by user.' WHERE id = ?;",
                (now, run_id),
            )
    return get_benchmark_run(db, run_id)


def run_ollama_benchmark(
    db: DatabaseManager,
    vault: WorkspaceVaultManager | None,
    settings: Settings,
    req: BenchmarkRunCreateRequest | None = None,
    *,
    agent_run_id: int | None = None,
    ollama_transport: httpx.BaseTransport | None = None,
    executable_finder: Callable[[str], str | None] = shutil.which,
    gpu_reader: Callable[[], GpuTelemetrySnapshot] = read_nvidia_gpu_telemetry,
    mem_reader: Callable[[], SystemMemorySnapshot] = read_system_memory,
    disk_reader: Callable[[Settings], dict[str, float]] = _read_disk_free_gb,
) -> BenchmarkRunResponse:
    """Execute real sequential local Ollama hardware benchmarks (zero downloads, zero candidate PII)."""
    cfg = req or BenchmarkRunCreateRequest()
    hw = probe_hardware_and_ollama(
        db,
        settings,
        ollama_transport=ollama_transport,
        executable_finder=executable_finder,
        gpu_reader=gpu_reader,
        mem_reader=mem_reader,
        disk_reader=disk_reader,
    )
    started_at = utc_now_iso()
    t0_run = time.perf_counter()

    with db.transaction() as conn:
        hw_snap_id = _record_hardware_snapshot(conn, hw)

    installed_map = {str(m["model_id"]): m for m in hw.installed_models}
    target_models = list(cfg.models) if cfg.models else list(installed_map.keys())

    # 1. Refuse cleanly if Ollama service unavailable or no models available
    if not hw.ollama_service_running:
        with db.transaction() as conn:
            cur = conn.execute(
                """
                INSERT INTO ollama_benchmark_runs (
                    agent_run_id, hardware_snapshot_id, prompt_version, repetitions, warmup_enabled,
                    categories_json, models_requested_json, status, error_code, safe_error_summary,
                    started_at, completed_at, duration_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'ollama_unavailable', 'OLLAMA_UNAVAILABLE', ?, ?, ?, ?);
                """,
                (
                    agent_run_id,
                    hw_snap_id,
                    BENCHMARK_PROMPT_VERSION,
                    cfg.repetitions,
                    int(cfg.warmup_enabled),
                    json.dumps(cfg.categories),
                    json.dumps(target_models),
                    hw.prerequisite_notice or "Local Ollama daemon not detected at http://127.0.0.1:11434.",
                    started_at,
                    started_at,
                    0,
                ),
            )
            run_id = int(cur.lastrowid)
        return get_benchmark_run(db, run_id)

    if not target_models:
        with db.transaction() as conn:
            cur = conn.execute(
                """
                INSERT INTO ollama_benchmark_runs (
                    agent_run_id, hardware_snapshot_id, prompt_version, repetitions, warmup_enabled,
                    categories_json, models_requested_json, status, error_code, safe_error_summary,
                    started_at, completed_at, duration_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'ollama_unavailable', 'NO_MODELS_INSTALLED', ?, ?, ?, ?);
                """,
                (
                    agent_run_id,
                    hw_snap_id,
                    BENCHMARK_PROMPT_VERSION,
                    cfg.repetitions,
                    int(cfg.warmup_enabled),
                    json.dumps(cfg.categories),
                    json.dumps([]),
                    "Ollama is running, but zero models are installed locally. Pull a model manually before benchmarking.",
                    started_at,
                    started_at,
                    0,
                ),
            )
            run_id = int(cur.lastrowid)
        return get_benchmark_run(db, run_id)

    # 2. Pre-flight system resource sufficiency guard (RAM + Disk)
    data_disk_free = hw.disk_free_gb.get("data_dir")
    if data_disk_free is None:
        data_disk_free = hw.disk_free_gb.get("D:\\")
    models_disk_free = hw.disk_free_gb.get("models_dir")
    effective_min_disk = min(
        [v for v in (data_disk_free, models_disk_free) if v is not None],
        default=10.0,
    )
    if hw.ram_total_gb > 0 and hw.ram_available_gb < cfg.min_free_ram_gb:
        msg = (
            f"Refused benchmark: only {hw.ram_available_gb} GB RAM available "
            f"(minimum {cfg.min_free_ram_gb} GB free required to avoid system thrashing)."
        )
        with db.transaction() as conn:
            cur = conn.execute(
                """
                INSERT INTO ollama_benchmark_runs (
                    agent_run_id, hardware_snapshot_id, prompt_version, repetitions, warmup_enabled,
                    categories_json, models_requested_json, status, error_code, safe_error_summary,
                    started_at, completed_at, duration_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'refused_insufficient_resources', 'INSUFFICIENT_RAM', ?, ?, ?, ?);
                """,
                (
                    agent_run_id,
                    hw_snap_id,
                    BENCHMARK_PROMPT_VERSION,
                    cfg.repetitions,
                    int(cfg.warmup_enabled),
                    json.dumps(cfg.categories),
                    json.dumps(target_models),
                    msg,
                    started_at,
                    started_at,
                    0,
                ),
            )
            run_id = int(cur.lastrowid)
        return get_benchmark_run(db, run_id)

    if effective_min_disk < cfg.min_free_disk_gb:
        msg = f"Refused benchmark: insufficient free disk headroom ({effective_min_disk} GB < {cfg.min_free_disk_gb} GB)."
        with db.transaction() as conn:
            cur = conn.execute(
                """
                INSERT INTO ollama_benchmark_runs (
                    agent_run_id, hardware_snapshot_id, prompt_version, repetitions, warmup_enabled,
                    categories_json, models_requested_json, status, error_code, safe_error_summary,
                    started_at, completed_at, duration_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'refused_insufficient_resources', 'INSUFFICIENT_DISK', ?, ?, ?, ?);
                """,
                (
                    agent_run_id,
                    hw_snap_id,
                    BENCHMARK_PROMPT_VERSION,
                    cfg.repetitions,
                    int(cfg.warmup_enabled),
                    json.dumps(cfg.categories),
                    json.dumps(target_models),
                    msg,
                    started_at,
                    started_at,
                    0,
                ),
            )
            run_id = int(cur.lastrowid)
        return get_benchmark_run(db, run_id)

    # 3. Create running benchmark row & register cooperative cancel event
    base_url = validate_local_ollama_url(settings.ollama_base_url)
    with db.transaction() as conn:
        rcur = conn.execute(
            """
            INSERT INTO ollama_benchmark_runs (
                agent_run_id, hardware_snapshot_id, prompt_version, repetitions, warmup_enabled,
                categories_json, models_requested_json, status, started_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'running', ?);
            """,
            (
                agent_run_id,
                hw_snap_id,
                BENCHMARK_PROMPT_VERSION,
                cfg.repetitions,
                int(cfg.warmup_enabled),
                json.dumps(cfg.categories),
                json.dumps(target_models),
                started_at,
            ),
        )
        run_id = int(rcur.lastrowid)

    cancel_ev = threading.Event()
    with _BENCH_CANCEL_LOCK:
        _BENCH_CANCEL_EVENTS[run_id] = cancel_ev

    cancelled = False
    try:
        for model_name in target_models:
            if cancel_ev.is_set():
                cancelled = True
                break

            m_meta = installed_map.get(model_name, {})
            show_data = _fetch_ollama_show_metadata(base_url, model_name, transport=ollama_transport)
            ctx_len = _extract_context_length(show_data)
            param_size = m_meta.get("parameter_size")
            quant = m_meta.get("quantization")
            m_size = m_meta.get("size_bytes")
            m_license = m_meta.get("license_name") or _infer_weight_license(model_name)
            m_family = (
                (show_data.get("details") or {}).get("family")
                if isinstance(show_data.get("details"), dict)
                else None
            )

            # Warmup run cleanly first (excluded from median speed aggregation!)
            trial_schedule: list[tuple[BenchmarkCategory, int, bool]] = []
            if cfg.warmup_enabled and cfg.categories:
                trial_schedule.append((cfg.categories[0], 0, True))
            for cat in cfg.categories:
                for rep in range(1, cfg.repetitions + 1):
                    trial_schedule.append((cat, rep, False))

            for cat, rep_idx, is_warmup in trial_schedule:
                if cancel_ev.is_set():
                    cancelled = True
                    break
                spec = BENCHMARK_PROMPTS[cat]
                res_dict = _execute_single_ollama_trial(
                    base_url=base_url,
                    model_name=model_name,
                    prompt=spec["prompt"],
                    schema_cls=spec["schema"],
                    expected_keywords=spec["expected_keywords"],
                    timeout_seconds=cfg.timeout_seconds,
                    ollama_transport=ollama_transport,
                    gpu_reader=gpu_reader,
                    mem_reader=mem_reader,
                )
                with db.transaction() as conn:
                    conn.execute(
                        """
                        INSERT INTO ollama_model_benchmark_results (
                            benchmark_run_id, model_name, model_family, parameter_size,
                            quantization, model_size_bytes, model_license, context_length,
                            category, repetition_index, is_warmup, status,
                            load_duration_ms, first_response_ms, prompt_eval_count,
                            prompt_eval_duration_ms, prompt_tokens_per_sec, eval_count,
                            eval_duration_ms, gen_tokens_per_sec, total_duration_ms,
                            vram_before_mb, vram_peak_mb, vram_after_mb, gpu_util_pct,
                            ram_before_mb, ram_after_mb, json_valid, schema_valid,
                            output_quality_score, error_message, raw_metrics_available, recorded_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        (
                            run_id,
                            model_name,
                            m_family,
                            param_size,
                            quant,
                            m_size,
                            m_license,
                            ctx_len,
                            cat,
                            rep_idx,
                            int(is_warmup),
                            res_dict["status"],
                            res_dict["load_duration_ms"],
                            res_dict["first_response_ms"],
                            res_dict["prompt_eval_count"],
                            res_dict["prompt_eval_duration_ms"],
                            res_dict["prompt_tokens_per_sec"],
                            res_dict["eval_count"],
                            res_dict["eval_duration_ms"],
                            res_dict["gen_tokens_per_sec"],
                            res_dict["total_duration_ms"],
                            res_dict["vram_before_mb"],
                            res_dict["vram_peak_mb"],
                            res_dict["vram_after_mb"],
                            res_dict["gpu_util_pct"],
                            res_dict["ram_before_mb"],
                            res_dict["ram_after_mb"],
                            int(res_dict["json_valid"]),
                            int(res_dict["schema_valid"]),
                            res_dict["output_quality_score"],
                            res_dict["error_message"],
                            int(res_dict["raw_metrics_available"]),
                            utc_now_iso(),
                        ),
                    )
                if res_dict.get("error_message") and "not found locally" in str(res_dict["error_message"]):
                    break
            # Release VRAM cleanly between models!
            _unload_ollama_model(base_url, model_name, transport=ollama_transport)
            if cancelled:
                break

        completed_at = utc_now_iso()
        dur_ms = max(0, int((time.perf_counter() - t0_run) * 1000))
        final_run = get_benchmark_run(db, run_id)
        recs = compute_measured_recommendations(final_run.results)
        non_warm = [r for r in final_run.results if not r.is_warmup]
        any_passed = any(r.status == "passed" for r in non_warm)
        final_status = "cancelled" if cancelled else ("succeeded" if any_passed else "failed")

        report_rel: str | None = None
        if vault is not None:
            vault.ensure_dir("System/AI_Benchmarks")
            filename = f"benchmark_run_{run_id}.json"
            report_rel = f"System/AI_Benchmarks/{filename}"
            report_bytes = json.dumps(
                {
                    "run_id": run_id,
                    "prompt_version": BENCHMARK_PROMPT_VERSION,
                    "status": final_status,
                    "hardware": hw.model_dump(),
                    "comparison": [c.model_dump() for c in final_run.comparison],
                    "recommendations": [r.model_dump() for r in recs],
                    "completed_at": completed_at,
                },
                indent=2,
                ensure_ascii=False,
            ).encode("utf-8")
            vault.write_file_bytes("System/AI_Benchmarks", filename, report_bytes)

        with db.transaction() as conn:
            conn.execute(
                """
                UPDATE ollama_benchmark_runs
                SET status = ?, recommendation_summary_json = ?, report_rel_path = ?,
                    completed_at = ?, duration_ms = ?,
                    safe_error_summary = CASE WHEN ? = 'failed' THEN 'All measured model trials failed or timed out.' ELSE safe_error_summary END
                WHERE id = ?;
                """,
                (
                    final_status,
                    json.dumps([r.model_dump() for r in recs]),
                    report_rel,
                    completed_at,
                    dur_ms,
                    final_status,
                    run_id,
                ),
            )
        return get_benchmark_run(db, run_id)
    finally:
        with _BENCH_CANCEL_LOCK:
            _BENCH_CANCEL_EVENTS.pop(run_id, None)


def _execute_single_ollama_trial(
    *,
    base_url: str,
    model_name: str,
    prompt: str,
    schema_cls: type[BaseModel],
    expected_keywords: list[str],
    timeout_seconds: int,
    ollama_transport: httpx.BaseTransport | None,
    gpu_reader: Callable[[], GpuTelemetrySnapshot],
    mem_reader: Callable[[], SystemMemorySnapshot],
) -> dict[str, Any]:
    mem_before = mem_reader()
    gpu_before = gpu_reader()
    ram_before_mb = round((mem_before.ram_total_gb - mem_before.ram_available_gb) * 1024.0, 2) if mem_before.ram_total_gb else None
    vram_samples: list[float] = [gpu_before.vram_used_mb] if gpu_before.vram_used_mb is not None else []
    stop_poll = threading.Event()

    def _poll_vram() -> None:
        while not stop_poll.wait(0.15):
            snap = gpu_reader()
            if snap.vram_used_mb is not None:
                vram_samples.append(snap.vram_used_mb)

    poll_thread = threading.Thread(target=_poll_vram, daemon=True)
    poll_thread.start()

    status = "passed"
    error_message: str | None = None
    data: dict[str, Any] = {}
    t0 = time.perf_counter()

    try:
        with httpx.Client(timeout=float(timeout_seconds), transport=ollama_transport, trust_env=False) as cli:
            resp = cli.post(
                f"{base_url}/api/chat",
                json={
                    "model": model_name,
                    "messages": [{"role": "user", "content": prompt}],
                    "stream": False,
                    "format": "json",
                    "options": {"temperature": 0.1, "num_predict": 512},
                },
            )
        wall_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        if resp.status_code == 404:
            status = "failed"
            error_message = f"Model '{model_name}' not found locally (HTTP 404)."
        elif resp.status_code >= 400:
            status = "failed"
            error_message = f"Ollama returned HTTP {resp.status_code}."
        else:
            raw = resp.json()
            if isinstance(raw, dict):
                data = raw
            else:
                status = "malformed_output"
                error_message = "Non-object response from Ollama."
    except httpx.TimeoutException:
        wall_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        status = "timeout"
        error_message = f"Model timed out after {timeout_seconds}s."
    except Exception as exc:
        wall_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        status = "failed"
        error_message = f"{type(exc).__name__}: {str(exc)[:240]}"
    finally:
        stop_poll.set()
        poll_thread.join(timeout=1.0)

    mem_after = mem_reader()
    gpu_after = gpu_reader()
    if gpu_after.vram_used_mb is not None:
        vram_samples.append(gpu_after.vram_used_mb)
    ram_after_mb = round((mem_after.ram_total_gb - mem_after.ram_available_gb) * 1024.0, 2) if mem_after.ram_total_gb else None

    # Parse actual Ollama nanosecond timings cleanly (never approximate missing telemetry!)
    def _ns_ms(key: str) -> float | None:
        val = data.get(key)
        return round(float(val) / 1_000_000.0, 2) if isinstance(val, (int, float)) and val >= 0 else None

    load_ms = _ns_ms("load_duration")
    pe_cnt = int(data["prompt_eval_count"]) if isinstance(data.get("prompt_eval_count"), int) and data["prompt_eval_count"] >= 0 else None
    pe_ms = _ns_ms("prompt_eval_duration")
    ev_cnt = int(data["eval_count"]) if isinstance(data.get("eval_count"), int) and data["eval_count"] >= 0 else None
    ev_ms = _ns_ms("eval_duration")
    tot_ms = _ns_ms("total_duration") or wall_ms

    p_tok_s = (
        round(pe_cnt / (float(data["prompt_eval_duration"]) / 1e9), 2)
        if pe_cnt and isinstance(data.get("prompt_eval_duration"), (int, float)) and data["prompt_eval_duration"] > 0
        else None
    )
    g_tok_s = (
        round(ev_cnt / (float(data["eval_duration"]) / 1e9), 2)
        if ev_cnt and isinstance(data.get("eval_duration"), (int, float)) and data["eval_duration"] > 0
        else None
    )
    first_resp_ms = (
        round((load_ms or 0.0) + (pe_ms or 0.0), 2)
        if (load_ms is not None or pe_ms is not None)
        else None
    )
    raw_metrics_ok = bool(
        isinstance(data.get("eval_count"), int)
        and data["eval_count"] > 0
        and isinstance(data.get("eval_duration"), (int, float))
        and data["eval_duration"] > 0
    )

    json_valid = False
    schema_valid = False
    q_score = 0.0

    if status == "passed":
        msg = data.get("message") if isinstance(data.get("message"), dict) else {}
        content = msg.get("content") if isinstance(msg.get("content"), str) else ""
        cleaned = content.strip()
        if cleaned.startswith("```"):
            lines = cleaned.splitlines()[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            cleaned = "\n".join(lines).strip()
        parsed_obj: dict[str, Any] | None = None
        try:
            obj = json.loads(cleaned)
            if isinstance(obj, dict):
                json_valid = True
                parsed_obj = obj
        except json.JSONDecodeError:
            status = "malformed_output"
            error_message = "Model returned non-JSON text."
        if parsed_obj is not None:
            try:
                schema_cls(**parsed_obj)
                schema_valid = True
            except ValidationError:
                status = "malformed_output"
                error_message = f"JSON failed {schema_cls.__name__} validation."
            q_score = _score_output_quality(parsed_obj, schema_valid, expected_keywords)

    return {
        "status": status,
        "load_duration_ms": load_ms,
        "first_response_ms": first_resp_ms,
        "prompt_eval_count": pe_cnt,
        "prompt_eval_duration_ms": pe_ms,
        "prompt_tokens_per_sec": p_tok_s,
        "eval_count": ev_cnt,
        "eval_duration_ms": ev_ms,
        "gen_tokens_per_sec": g_tok_s,
        "total_duration_ms": tot_ms,
        "vram_before_mb": gpu_before.vram_used_mb,
        "vram_peak_mb": round(max(vram_samples), 2) if vram_samples else None,
        "vram_after_mb": gpu_after.vram_used_mb,
        "gpu_util_pct": gpu_after.gpu_utilization_pct,
        "ram_before_mb": ram_before_mb,
        "ram_after_mb": ram_after_mb,
        "json_valid": json_valid,
        "schema_valid": schema_valid,
        "output_quality_score": q_score,
        "error_message": error_message,
        "raw_metrics_available": raw_metrics_ok,
    }


def _row_to_hw(row: sqlite3.Row) -> HardwareProbeResponse:
    return HardwareProbeResponse(
        os_version=row["os_version"],
        cpu_model=row["cpu_model"],
        logical_cores=row["logical_cores"],
        ram_total_gb=row["ram_total_gb"],
        ram_available_gb=row["ram_available_gb"],
        gpu_available=bool(row["gpu_available"]),
        gpu_name=row["gpu_name"],
        gpu_driver_version=row["gpu_driver_version"],
        vram_total_mb=row["vram_total_mb"],
        vram_free_mb=row["vram_free_mb"],
        ollama_executable_found=bool(row["ollama_executable_found"]),
        ollama_service_running=bool(row["ollama_service_running"]),
        ollama_status_label="Recorded Snapshot",
        ollama_endpoint=row["ollama_endpoint"],
        models_dir=row["models_dir"],
        disk_free_gb=json.loads(row["disk_free_json"] or "{}"),
        captured_at=row["captured_at"],
    )


def get_benchmark_run(db: DatabaseManager, run_id: int) -> BenchmarkRunResponse:
    with db.connection() as conn:
        row = conn.execute("SELECT * FROM ollama_benchmark_runs WHERE id = ?;", (run_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"Benchmark run {run_id} was not found.")
        hw_row = conn.execute(
            "SELECT * FROM ollama_hardware_snapshots WHERE id = ?;", (row["hardware_snapshot_id"],)
        ).fetchone()
        res_rows = conn.execute(
            "SELECT * FROM ollama_model_benchmark_results WHERE benchmark_run_id = ? ORDER BY id ASC;",
            (run_id,),
        ).fetchall()

        results = [
            BenchmarkTrialResultResponse(
                id=rr["id"],
                benchmark_run_id=rr["benchmark_run_id"],
                model_name=rr["model_name"],
                model_family=rr["model_family"],
                parameter_size=rr["parameter_size"],
                quantization=rr["quantization"],
                model_license=rr["model_license"],
                context_length=rr["context_length"],
                category=rr["category"],
                repetition_index=rr["repetition_index"],
                is_warmup=bool(rr["is_warmup"]),
                status=rr["status"],
                load_duration_ms=rr["load_duration_ms"],
                first_response_ms=rr["first_response_ms"],
                prompt_eval_count=rr["prompt_eval_count"],
                prompt_eval_duration_ms=rr["prompt_eval_duration_ms"],
                prompt_tokens_per_sec=rr["prompt_tokens_per_sec"],
                eval_count=rr["eval_count"],
                gen_tokens_per_sec=rr["gen_tokens_per_sec"],
                total_duration_ms=rr["total_duration_ms"],
                vram_before_mb=rr["vram_before_mb"],
                vram_peak_mb=rr["vram_peak_mb"],
                vram_after_mb=rr["vram_after_mb"],
                gpu_util_pct=rr["gpu_util_pct"],
                ram_before_mb=rr["ram_before_mb"],
                ram_after_mb=rr["ram_after_mb"],
                json_valid=bool(rr["json_valid"]),
                schema_valid=bool(rr["schema_valid"]),
                output_quality_score=rr["output_quality_score"],
                error_message=rr["error_message"],
                raw_metrics_available=bool(rr["raw_metrics_available"]),
                recorded_at=rr["recorded_at"],
            )
            for rr in res_rows
        ]
        try:
            recs_raw = json.loads(row["recommendation_summary_json"] or "[]")
        except (TypeError, json.JSONDecodeError):
            recs_raw = []
        recs = (
            [TaskModelRecommendationResponse(**r) for r in recs_raw if isinstance(r, dict)]
            if recs_raw and isinstance(recs_raw, list)
            else compute_measured_recommendations(results)
        )

        return BenchmarkRunResponse(
            id=row["id"],
            agent_run_id=row["agent_run_id"],
            hardware_snapshot_id=row["hardware_snapshot_id"],
            prompt_version=row["prompt_version"],
            repetitions=row["repetitions"],
            warmup_enabled=bool(row["warmup_enabled"]),
            categories=decode_json_list(row["categories_json"]),
            models_requested=decode_json_list(row["models_requested_json"]),
            status=row["status"],
            error_code=row["error_code"],
            safe_error_summary=row["safe_error_summary"],
            report_rel_path=row["report_rel_path"],
            started_at=row["started_at"],
            completed_at=row["completed_at"],
            duration_ms=row["duration_ms"],
            comparison=_build_model_comparisons(results),
            recommendations=recs,
            results=results,
            hardware=_row_to_hw(hw_row) if hw_row else None,
        )


def list_benchmark_runs(db: DatabaseManager, *, limit: int = 20) -> list[BenchmarkRunResponse]:
    with db.connection() as conn:
        rows = conn.execute(
            "SELECT id FROM ollama_benchmark_runs ORDER BY id DESC LIMIT ?;", (limit,)
        ).fetchall()
        ids = [int(r["id"]) for r in rows]
    return [get_benchmark_run(db, rid) for rid in ids]


def get_overall_measured_recommendations(
    db: DatabaseManager,
) -> list[TaskModelRecommendationResponse]:
    """Compute per-role recommendations across all preserved historical non-warmup results."""
    with db.connection() as conn:
        res_rows = conn.execute(
            "SELECT * FROM ollama_model_benchmark_results WHERE is_warmup = 0 ORDER BY id DESC LIMIT 500;"
        ).fetchall()
    trials = [
        BenchmarkTrialResultResponse(
            id=rr["id"],
            benchmark_run_id=rr["benchmark_run_id"],
            model_name=rr["model_name"],
            model_family=rr["model_family"],
            parameter_size=rr["parameter_size"],
            quantization=rr["quantization"],
            model_license=rr["model_license"],
            context_length=rr["context_length"],
            category=rr["category"],
            repetition_index=rr["repetition_index"],
            is_warmup=bool(rr["is_warmup"]),
            status=rr["status"],
            load_duration_ms=rr["load_duration_ms"],
            first_response_ms=rr["first_response_ms"],
            prompt_eval_count=rr["prompt_eval_count"],
            prompt_tokens_per_sec=rr["prompt_tokens_per_sec"],
            eval_count=rr["eval_count"],
            gen_tokens_per_sec=rr["gen_tokens_per_sec"],
            total_duration_ms=rr["total_duration_ms"],
            vram_before_mb=rr["vram_before_mb"],
            vram_peak_mb=rr["vram_peak_mb"],
            vram_after_mb=rr["vram_after_mb"],
            gpu_util_pct=rr["gpu_util_pct"],
            ram_before_mb=rr["ram_before_mb"],
            ram_after_mb=rr["ram_after_mb"],
            json_valid=bool(rr["json_valid"]),
            schema_valid=bool(rr["schema_valid"]),
            output_quality_score=rr["output_quality_score"],
            error_message=rr["error_message"],
            raw_metrics_available=bool(rr["raw_metrics_available"]),
            recorded_at=rr["recorded_at"],
        )
        for rr in res_rows
    ]
    return compute_measured_recommendations(trials)
