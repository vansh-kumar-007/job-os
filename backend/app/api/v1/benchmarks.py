"""API endpoints for P6.02 Local Ollama Hardware Detection, Benchmarking & Measured Recommendations."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request

from app.schemas.agents import AgentRunCreateRequest
from app.schemas.benchmarks import (
    BenchmarkRunCreateRequest,
    BenchmarkRunResponse,
    HardwareProbeResponse,
    TaskModelRecommendationResponse,
)
from app.services.agents.benchmark_service import (
    get_benchmark_run,
    get_overall_measured_recommendations,
    list_benchmark_runs,
    probe_hardware_and_ollama,
    request_benchmark_cancel,
    run_ollama_benchmark,
)

router = APIRouter(prefix="/agents/benchmarks", tags=["benchmarks"])


@router.get("/hardware", response_model=HardwareProbeResponse)
def get_hardware_and_ollama_probe(request: Request) -> HardwareProbeResponse:
    """Inspect real host CPU/RAM/GPU/disk & local Ollama runtime status (zero installs or downloads)."""
    return probe_hardware_and_ollama(
        request.app.state.db,
        request.app.state.settings,
        ollama_transport=request.app.state.orchestrator.router.ollama_transport,
    )


@router.post("/run", response_model=BenchmarkRunResponse)
def trigger_ollama_benchmark_run(
    payload: BenchmarkRunCreateRequest, request: Request
) -> BenchmarkRunResponse:
    """Execute a tracked local Ollama benchmark run through the Central Agent Orchestrator."""
    orch = request.app.state.orchestrator
    run_detail = orch.submit_run(
        AgentRunCreateRequest(
            task_id="ollama_benchmark.run_model_benchmark",
            payload=payload.model_dump(),
            execution_mode="sync",
        )
    )
    if (
        run_detail.result_payload
        and isinstance(run_detail.result_payload.get("data"), dict)
        and isinstance(run_detail.result_payload["data"].get("id"), int)
    ):
        return get_benchmark_run(request.app.state.db, int(run_detail.result_payload["data"]["id"]))
    # Fallback defensive path if run failed before writing result_payload
    return run_ollama_benchmark(
        request.app.state.db,
        request.app.state.vault,
        request.app.state.settings,
        payload,
        agent_run_id=run_detail.id,
        ollama_transport=orch.router.ollama_transport,
    )


@router.get("/runs", response_model=list[BenchmarkRunResponse])
def get_benchmark_runs(
    request: Request, limit: int = Query(default=20, ge=1, le=100)
) -> list[BenchmarkRunResponse]:
    """List historical benchmark runs preserving all past trial metrics."""
    return list_benchmark_runs(request.app.state.db, limit=limit)


@router.get("/runs/{run_id}", response_model=BenchmarkRunResponse)
def get_benchmark_run_detail(run_id: int, request: Request) -> BenchmarkRunResponse:
    """Fetch complete trial telemetry, median comparison & recommendations for a benchmark run."""
    return get_benchmark_run(request.app.state.db, run_id)


@router.post("/runs/{run_id}/cancel", response_model=BenchmarkRunResponse)
def cancel_benchmark_run(run_id: int, request: Request) -> BenchmarkRunResponse:
    """Cancel an in-progress benchmark run cleanly."""
    return request_benchmark_cancel(request.app.state.db, run_id)


@router.get("/recommendations", response_model=list[TaskModelRecommendationResponse])
def get_measured_task_recommendations(request: Request) -> list[TaskModelRecommendationResponse]:
    """Return strictly measured per-task model recommendations (or clear no-data message)."""
    return get_overall_measured_recommendations(request.app.state.db)
