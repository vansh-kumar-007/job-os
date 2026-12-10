"""FastAPI routes for follow-up dates, reminders, suggestions, and dashboard action queue (P2.09)."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request, status

from app.db import DatabaseManager
from app.schemas.followups import (
    DashboardActionQueueResponse,
    FollowUpApplySuggestionRequest,
    FollowUpCreate,
    FollowUpResponse,
    FollowUpSnoozeRequest,
    FollowUpSuggestionsResponse,
    FollowUpUpdate,
)
from app.schemas.search import PaginatedResponse
from app.services.followups_service import (
    apply_suggested_follow_up,
    browse_follow_ups,
    complete_follow_up,
    create_follow_up,
    delete_follow_up,
    dismiss_follow_up,
    get_dashboard_action_queue,
    get_follow_up,
    get_suggestions_for_application,
    list_follow_ups,
    reopen_follow_up,
    snooze_follow_up,
    update_follow_up,
)

router = APIRouter(prefix="/follow-ups", tags=["Follow-Ups & Reminders"])


@router.get("/queue", response_model=DashboardActionQueueResponse)
def get_queue_endpoint(request: Request) -> DashboardActionQueueResponse:
    db: DatabaseManager = request.app.state.db
    return get_dashboard_action_queue(db)


@router.get("/suggestions/{application_id}", response_model=FollowUpSuggestionsResponse)
def get_suggestions_endpoint(
    request: Request,
    application_id: int,
) -> FollowUpSuggestionsResponse:
    db: DatabaseManager = request.app.state.db
    return get_suggestions_for_application(db, application_id)


@router.post(
    "/suggestions/{application_id}/apply",
    response_model=FollowUpResponse,
    status_code=status.HTTP_201_CREATED,
)
def apply_suggestion_endpoint(
    request: Request,
    application_id: int,
    payload: FollowUpApplySuggestionRequest,
) -> FollowUpResponse:
    db: DatabaseManager = request.app.state.db
    return apply_suggested_follow_up(db, application_id, payload)


@router.get("/browse", response_model=PaginatedResponse[FollowUpResponse])
def browse_follow_ups_endpoint(
    request: Request,
    bucket: str | None = Query(default=None),
    application_id: int | None = Query(default=None),
    company_id: int | None = Query(default=None),
    contact_id: int | None = Query(default=None),
    priority: str | None = Query(default=None),
    stale_only: bool = Query(default=False),
    q: str | None = Query(default=None),
    sort_by: str = Query(default="due_date"),
    sort_order: str = Query(default="asc"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> PaginatedResponse[FollowUpResponse]:
    db: DatabaseManager = request.app.state.db
    return browse_follow_ups(
        db,
        bucket=bucket,
        application_id=application_id,
        company_id=company_id,
        contact_id=contact_id,
        priority=priority,
        stale_only=stale_only,
        q=q,
        sort_by=sort_by,
        sort_order=sort_order,
        limit=limit,
        offset=offset,
    )


@router.get("", response_model=list[FollowUpResponse])
def list_follow_ups_endpoint(
    request: Request,
    bucket: str | None = Query(default=None),
    application_id: int | None = Query(default=None),
    company_id: int | None = Query(default=None),
    contact_id: int | None = Query(default=None),
    priority: str | None = Query(default=None),
    stale_only: bool = Query(default=False),
    q: str | None = Query(default=None),
    sort_by: str = Query(default="due_date"),
    sort_order: str = Query(default="asc"),
) -> list[FollowUpResponse]:
    db: DatabaseManager = request.app.state.db
    return list_follow_ups(
        db,
        bucket=bucket,
        application_id=application_id,
        company_id=company_id,
        contact_id=contact_id,
        priority=priority,
        stale_only=stale_only,
        q=q,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.post("", response_model=FollowUpResponse, status_code=status.HTTP_201_CREATED)
def create_follow_up_endpoint(
    request: Request,
    payload: FollowUpCreate,
) -> FollowUpResponse:
    db: DatabaseManager = request.app.state.db
    return create_follow_up(db, payload)


@router.get("/{follow_up_id}", response_model=FollowUpResponse)
def get_follow_up_endpoint(
    request: Request,
    follow_up_id: int,
) -> FollowUpResponse:
    db: DatabaseManager = request.app.state.db
    return get_follow_up(db, follow_up_id)


@router.patch("/{follow_up_id}", response_model=FollowUpResponse)
def update_follow_up_endpoint(
    request: Request,
    follow_up_id: int,
    payload: FollowUpUpdate,
) -> FollowUpResponse:
    db: DatabaseManager = request.app.state.db
    return update_follow_up(db, follow_up_id, payload)


@router.post("/{follow_up_id}/complete", response_model=FollowUpResponse)
def complete_follow_up_endpoint(
    request: Request,
    follow_up_id: int,
) -> FollowUpResponse:
    db: DatabaseManager = request.app.state.db
    return complete_follow_up(db, follow_up_id)


@router.post("/{follow_up_id}/dismiss", response_model=FollowUpResponse)
def dismiss_follow_up_endpoint(
    request: Request,
    follow_up_id: int,
) -> FollowUpResponse:
    db: DatabaseManager = request.app.state.db
    return dismiss_follow_up(db, follow_up_id)


@router.post("/{follow_up_id}/snooze", response_model=FollowUpResponse)
def snooze_follow_up_endpoint(
    request: Request,
    follow_up_id: int,
    payload: FollowUpSnoozeRequest,
) -> FollowUpResponse:
    db: DatabaseManager = request.app.state.db
    return snooze_follow_up(db, follow_up_id, payload)


@router.post("/{follow_up_id}/reopen", response_model=FollowUpResponse)
def reopen_follow_up_endpoint(
    request: Request,
    follow_up_id: int,
) -> FollowUpResponse:
    db: DatabaseManager = request.app.state.db
    return reopen_follow_up(db, follow_up_id)


@router.delete("/{follow_up_id}")
def delete_follow_up_endpoint(
    request: Request,
    follow_up_id: int,
) -> dict[str, object]:
    db: DatabaseManager = request.app.state.db
    return delete_follow_up(db, follow_up_id)
