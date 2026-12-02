"""API endpoints for P7.01 Portable LaTeX Compiler Diagnostics, Smoke Test & Baseline Resume Check."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request

from app.schemas.latex_compiler import (
    BaselineResumeCompareResponse,
    LatexCompilerRunResponse,
    LatexCompilerStatusResponse,
)
from app.services import latex_compiler_service

router = APIRouter(prefix="/resumes/compiler", tags=["latex_compiler"])


@router.get("/status", response_model=LatexCompilerStatusResponse)
def get_compiler_status_endpoint(request: Request) -> LatexCompilerStatusResponse:
    """Return verified portable LaTeX compiler status, E: paths, bundle cache state & Poppler diagnostics."""
    return latex_compiler_service.probe_latex_compiler(
        request.app.state.settings,
        vault=request.app.state.vault,
    )


@router.post("/smoke-test", response_model=LatexCompilerRunResponse)
def run_compiler_smoke_test_endpoint(request: Request) -> LatexCompilerRunResponse:
    """Compile a minimal clean test LaTeX document inside isolated E: temp storage."""
    return latex_compiler_service.run_minimal_smoke_compile(
        request.app.state.db,
        request.app.state.vault,
        request.app.state.settings,
    )


@router.post("/baseline-original", response_model=BaselineResumeCompareResponse)
def compile_original_baseline_endpoint(request: Request) -> BaselineResumeCompareResponse:
    """Compile an isolated copy of the active original .tex resume (if uploaded) without modifying it."""
    return latex_compiler_service.compile_original_resume_baseline(
        request.app.state.db,
        request.app.state.vault,
        request.app.state.settings,
    )


@router.get("/runs", response_model=list[LatexCompilerRunResponse])
def list_compiler_runs_endpoint(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
) -> list[LatexCompilerRunResponse]:
    """List recorded portable LaTeX compilation runs cleanly."""
    return latex_compiler_service.list_compiler_runs(request.app.state.db, limit=limit)
