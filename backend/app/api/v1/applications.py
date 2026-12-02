"""16-State Application Lifecycle Tracker & Immutable Event History API."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request, status

from app.db import DatabaseManager
from app.schemas.applications import (
    ApplicationCreate,
    ApplicationDetailResponse,
    ApplicationEventCreateRequest,
    ApplicationEventResponse,
    ApplicationResponse,
    ApplicationStateSpecResponse,
    ApplicationTransitionRequest,
    ApplicationUpdate,
)
from app.schemas.search import PaginatedResponse
from app.services.application_states import ApplicationState
from app.services.applications_service import (
    append_application_event,
    browse_applications,
    create_application,
    get_application_detail,
    list_application_events,
    list_applications,
    list_canonical_states,
    transition_application_state,
    update_application,
)

router = APIRouter(prefix="/applications", tags=["applications"])


@router.get("/states", response_model=list[ApplicationStateSpecResponse])
def read_canonical_states() -> list[ApplicationStateSpecResponse]:
    """Return canonical 16-state lifecycle specs and transition rules."""
    return list_canonical_states()


@router.get("/browse", response_model=PaginatedResponse[ApplicationResponse])
def browse_applications_endpoint(
    request: Request,
    status_filter: ApplicationState | None = Query(default=None, alias="status"),
    job_id: int | None = Query(default=None, ge=1),
    company_id: int | None = Query(default=None, ge=1),
    company_q: str | None = Query(default=None),
    title_q: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    q: str | None = Query(default=None),
    has_next_action: bool | None = Query(default=None),
    outcome_disposition: str | None = Query(default=None),
    sort_by: str = Query(default="last_activity_at"),
    sort_order: str = Query(default="desc"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> PaginatedResponse[ApplicationResponse]:
    """Paginated, filtered, and allowlist-sorted applications view."""
    db: DatabaseManager = request.app.state.db
    return browse_applications(
        db,
        status_filter=status_filter,
        job_id=job_id,
        company_id=company_id,
        company_q=company_q,
        title_q=title_q,
        date_from=date_from,
        date_to=date_to,
        query=q,
        has_next_action=has_next_action,
        outcome_disposition=outcome_disposition,
        sort_by=sort_by,
        sort_order=sort_order,
        limit=limit,
        offset=offset,
    )


@router.get("", response_model=list[ApplicationResponse])
def read_applications(
    request: Request,
    status_filter: ApplicationState | None = Query(default=None, alias="status"),
    job_id: int | None = Query(default=None, ge=1),
    company_id: int | None = Query(default=None, ge=1),
    company_q: str | None = Query(default=None),
    title_q: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    q: str | None = Query(default=None),
    has_next_action: bool | None = Query(default=None),
    outcome_disposition: str | None = Query(default=None),
    sort_by: str = Query(default="last_activity_at"),
    sort_order: str = Query(default="desc"),
) -> list[ApplicationResponse]:
    """List applications with state, company, title, date, and allowlisted sorting."""
    db: DatabaseManager = request.app.state.db
    return list_applications(
        db,
        status_filter=status_filter,
        job_id=job_id,
        company_id=company_id,
        company_q=company_q,
        title_q=title_q,
        date_from=date_from,
        date_to=date_to,
        query=q,
        has_next_action=has_next_action,
        outcome_disposition=outcome_disposition,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.post(
    "", response_model=ApplicationDetailResponse, status_code=status.HTTP_201_CREATED
)
def add_application(
    payload: ApplicationCreate, request: Request
) -> ApplicationDetailResponse:
    """Explicitly create an application tracking attempt for a saved job."""
    db: DatabaseManager = request.app.state.db
    return create_application(db, payload)


@router.get("/{application_id}", response_model=ApplicationDetailResponse)
def read_application_detail(
    application_id: int, request: Request
) -> ApplicationDetailResponse:
    """Fetch application metadata and immutable event timeline."""
    db: DatabaseManager = request.app.state.db
    return get_application_detail(db, application_id)


@router.patch("/{application_id}", response_model=ApplicationDetailResponse)
def edit_application(
    application_id: int, payload: ApplicationUpdate, request: Request
) -> ApplicationDetailResponse:
    """Update editable application fields (without modifying event history)."""
    db: DatabaseManager = request.app.state.db
    return update_application(db, application_id, payload)


@router.post("/{application_id}/transition", response_model=ApplicationDetailResponse)
def transition_application(
    application_id: int, payload: ApplicationTransitionRequest, request: Request
) -> ApplicationDetailResponse:
    """Transition application state atomically with append-only event audit."""
    db: DatabaseManager = request.app.state.db
    return transition_application_state(db, application_id, payload)


@router.post(
    "/{application_id}/events",
    response_model=ApplicationDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_application_event(
    application_id: int, payload: ApplicationEventCreateRequest, request: Request
) -> ApplicationDetailResponse:
    """Append an immutable note, correction, interview, or offer-decision event."""
    db: DatabaseManager = request.app.state.db
    return append_application_event(db, application_id, payload)


@router.get("/{application_id}/events", response_model=list[ApplicationEventResponse])
def read_application_events(
    application_id: int, request: Request
) -> list[ApplicationEventResponse]:
    """Read immutable event history for an application."""
    db: DatabaseManager = request.app.state.db
    return list_application_events(db, application_id)
