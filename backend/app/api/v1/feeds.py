"""Permitted Free Job Feed endpoints under /api/v1/feeds."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request

from app.core.config import Settings, get_settings
from app.db import DatabaseManager
from app.schemas.feeds import (
    FeedInterestPresetsResponse,
    FeedSearchParams,
    FeedSearchPreviewResponse,
    FeedSourceResponse,
    FeedSourceUpdate,
    FeedSyncExecutionResponse,
    FeedSyncRequest,
    FeedSyncRunResponse,
    FeedTestConnectionResponse,
)
from app.services.feeds_service import (
    check_jobicy_stored_expiries,
    get_interest_presets,
    list_feed_sources,
    list_feed_sync_runs,
    search_preview_feed,
    sync_feed_source,
    test_feed_connection,
    update_feed_source,
)

router = APIRouter(prefix="/feeds", tags=["feeds"])


def _get_runtime_settings(request: Request) -> Settings:
    return getattr(request.app.state, "settings", None) or get_settings()


@router.get("/presets", response_model=FeedInterestPresetsResponse)
def read_feed_presets() -> FeedInterestPresetsResponse:
    """Return user's default target role keywords and India/remote location presets."""
    return get_interest_presets()


@router.get("/sources", response_model=list[FeedSourceResponse])
def read_feed_sources(request: Request) -> list[FeedSourceResponse]:
    """List all registered public job feed sources with live credential & rate-limit status."""
    db: DatabaseManager = request.app.state.db
    settings = _get_runtime_settings(request)
    return list_feed_sources(db, settings=settings)


@router.patch("/sources/{source_id}", response_model=FeedSourceResponse)
def edit_feed_source(
    source_id: int, payload: FeedSourceUpdate, request: Request
) -> FeedSourceResponse:
    """Enable/disable a feed source or save default search query preferences."""
    db: DatabaseManager = request.app.state.db
    settings = _get_runtime_settings(request)
    return update_feed_source(db, source_id, payload, settings=settings)


@router.post("/sources/{source_id}/test", response_model=FeedTestConnectionResponse)
def test_feed_source(source_id: int, request: Request) -> FeedTestConnectionResponse:
    """Verify connectivity to a permitted public feed endpoint without modifying jobs."""
    db: DatabaseManager = request.app.state.db
    settings = _get_runtime_settings(request)
    return test_feed_connection(db, source_id, settings=settings)


@router.post("/sources/{source_id}/preview", response_model=FeedSearchPreviewResponse)
def preview_feed_jobs(
    source_id: int, params: FeedSearchParams, request: Request
) -> FeedSearchPreviewResponse:
    """Search a public feed and preview normalized openings before importing."""
    db: DatabaseManager = request.app.state.db
    settings = _get_runtime_settings(request)
    return search_preview_feed(db, source_id, params, settings=settings)


@router.post("/sources/{source_id}/sync", response_model=FeedSyncExecutionResponse)
def sync_feed_jobs(
    source_id: int, payload: FeedSyncRequest, request: Request
) -> FeedSyncExecutionResponse:
    """Explicitly import or update selected/all public feed postings idempotently."""
    db: DatabaseManager = request.app.state.db
    vault = getattr(request.app.state, "vault", None)
    settings = _get_runtime_settings(request)
    return sync_feed_source(db, vault, source_id, payload, settings=settings)


@router.post("/sources/{source_id}/check-expiries")
def verify_feed_expiries(source_id: int, request: Request) -> dict[str, int]:
    """Check stored active Jobicy listings via /api/jobs/status and flag closed openings."""
    db: DatabaseManager = request.app.state.db
    settings = _get_runtime_settings(request)
    return check_jobicy_stored_expiries(db, source_id, settings=settings)


@router.get("/sources/{source_id}/runs", response_model=list[FeedSyncRunResponse])
def read_feed_sync_runs(
    source_id: int,
    request: Request,
    limit: int = Query(default=25, ge=1, le=100),
) -> list[FeedSyncRunResponse]:
    """Inspect historical test/preview/sync runs for a public feed source."""
    db: DatabaseManager = request.app.state.db
    return list_feed_sync_runs(db, source_id, limit=limit)
