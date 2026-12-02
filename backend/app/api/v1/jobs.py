"""Manual Job Import (URL preview + raw JD parse) and Job CRUD endpoints under /api/v1/jobs."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request, Response, status

from app.db import DatabaseManager
from app.schemas.jobs import (
    EmploymentTypeChoice,
    JobCreatePayload,
    JobDetailResponse,
    JobImportPreviewResponse,
    JobResponse,
    JobTextParseRequest,
    JobUpdatePayload,
    JobUrlPreviewRequest,
    WorkModeChoice,
)
from app.schemas.search import PaginatedResponse
from app.services.jobs_service import (
    browse_jobs,
    create_job,
    delete_job,
    get_job_detail,
    list_jobs,
    parse_job_text,
    preview_job_url,
    update_job,
)

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.post("/import/preview-url", response_model=JobImportPreviewResponse)
def preview_import_from_url(
    payload: JobUrlPreviewRequest, request: Request
) -> JobImportPreviewResponse:
    """Safely fetch a public job URL (if permitted) and return parsed preview for review."""
    db: DatabaseManager = request.app.state.db
    return preview_job_url(db, payload)


@router.post("/import/parse", response_model=JobImportPreviewResponse)
def parse_manual_jd_text(
    payload: JobTextParseRequest, request: Request
) -> JobImportPreviewResponse:
    """Deterministically parse pasted raw JD text into an editable draft."""
    db: DatabaseManager = request.app.state.db
    return parse_job_text(db, payload)


@router.post("", response_model=JobDetailResponse, status_code=status.HTTP_201_CREATED)
def save_imported_job(payload: JobCreatePayload, request: Request) -> JobDetailResponse:
    """Persist a user-reviewed job posting and sync linked company workspace."""
    from app.services.dedup_service import queue_candidates_for_job_in_conn

    db: DatabaseManager = request.app.state.db
    vault = getattr(request.app.state, "vault", None)
    created = create_job(db, payload, vault=vault)
    with db.transaction() as conn:
        queue_candidates_for_job_in_conn(conn, created.id)
    return created


@router.get("/browse", response_model=PaginatedResponse[JobResponse])
def browse_jobs_endpoint(
    request: Request,
    q: str | None = Query(default=None),
    company: str | None = Query(default=None),
    location: str | None = Query(default=None),
    work_mode: WorkModeChoice | None = Query(default=None),
    employment_type: EmploymentTypeChoice | None = Query(default=None),
    eligibility: str | None = Query(default=None),
    fit_tier: str | None = Query(default=None),
    skill: str | None = Query(default=None),
    source_provider: str | None = Query(default=None),
    job_status: str | None = Query(default=None),
    imported_from: str | None = Query(default=None),
    imported_to: str | None = Query(default=None),
    include_inactive: bool = Query(default=False),
    sort_by: str = Query(default="created_at"),
    sort_order: str = Query(default="desc"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> PaginatedResponse[JobResponse]:
    """Paginated, filtered, and allowlist-sorted job listing."""
    db: DatabaseManager = request.app.state.db
    return browse_jobs(
        db,
        query=q,
        company=company,
        location=location,
        work_mode=work_mode,
        employment_type=employment_type,
        eligibility=eligibility,
        fit_tier=fit_tier,
        skill=skill,
        source_provider=source_provider,
        job_status=job_status,
        imported_from=imported_from,
        imported_to=imported_to,
        include_inactive=include_inactive,
        sort_by=sort_by,
        sort_order=sort_order,
        limit=limit,
        offset=offset,
    )


@router.get("", response_model=list[JobResponse])
def read_jobs(
    request: Request,
    q: str | None = Query(default=None),
    company: str | None = Query(default=None),
    location: str | None = Query(default=None),
    work_mode: WorkModeChoice | None = Query(default=None),
    employment_type: EmploymentTypeChoice | None = Query(default=None),
    eligibility: str | None = Query(default=None),
    fit_tier: str | None = Query(default=None),
    skill: str | None = Query(default=None),
    source_provider: str | None = Query(default=None),
    job_status: str | None = Query(default=None),
    imported_from: str | None = Query(default=None),
    imported_to: str | None = Query(default=None),
    include_inactive: bool = Query(default=False),
    sort_by: str = Query(default="created_at"),
    sort_order: str = Query(default="desc"),
) -> list[JobResponse]:
    """List saved jobs with optional filters and allowlisted sorting."""
    db: DatabaseManager = request.app.state.db
    return list_jobs(
        db,
        query=q,
        company=company,
        location=location,
        work_mode=work_mode,
        employment_type=employment_type,
        eligibility=eligibility,
        fit_tier=fit_tier,
        skill=skill,
        source_provider=source_provider,
        job_status=job_status,
        imported_from=imported_from,
        imported_to=imported_to,
        include_inactive=include_inactive,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.get("/{job_id}", response_model=JobDetailResponse)
def read_job_detail(job_id: int, request: Request) -> JobDetailResponse:
    """Return full saved job details including preserved raw JD text."""
    db: DatabaseManager = request.app.state.db
    return get_job_detail(db, job_id)


@router.patch("/{job_id}", response_model=JobDetailResponse)
def edit_saved_job(
    job_id: int, payload: JobUpdatePayload, request: Request
) -> JobDetailResponse:
    """Update saved job fields cleanly."""
    db: DatabaseManager = request.app.state.db
    return update_job(db, job_id, payload)


@router.delete("/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_saved_job(job_id: int, request: Request) -> Response:
    """Delete a saved job record."""
    db: DatabaseManager = request.app.state.db
    delete_job(db, job_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
