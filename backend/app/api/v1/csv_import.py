"""Bulk CSV Job Importer endpoints under /api/v1/jobs/import/csv."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response

from app.db import DatabaseManager
from app.schemas.csv_import import (
    CsvBatchPreviewResponse,
    CsvCommitRequest,
    CsvPreviewRequest,
    CsvRemapRequest,
)
from app.services.csv_import_service import (
    commit_csv_batch,
    export_csv_batch_summary,
    get_csv_batch,
    preview_csv_upload,
    remap_csv_batch,
    render_csv_template,
)

router = APIRouter(prefix="/jobs/import/csv", tags=["csv-import"])


@router.get("/template")
def download_csv_template() -> Response:
    """Download sample UTF-8 CSV template for bulk job imports."""
    return Response(
        content=render_csv_template(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="job_os_import_template.csv"'},
    )


@router.post("/preview", response_model=CsvBatchPreviewResponse)
def preview_csv_import(
    payload: CsvPreviewRequest, request: Request
) -> CsvBatchPreviewResponse:
    """Parse uploaded UTF-8 / BOM CSV, resolve headers, and run per-row dry-run validation."""
    db: DatabaseManager = request.app.state.db
    return preview_csv_upload(db, payload)


@router.get("/{batch_id}", response_model=CsvBatchPreviewResponse)
def read_csv_batch(batch_id: int, request: Request) -> CsvBatchPreviewResponse:
    """Inspect a staged or completed CSV import batch."""
    db: DatabaseManager = request.app.state.db
    return get_csv_batch(db, batch_id)


@router.post("/{batch_id}/remap", response_model=CsvBatchPreviewResponse)
def remap_csv_batch_headers(
    batch_id: int, payload: CsvRemapRequest, request: Request
) -> CsvBatchPreviewResponse:
    """Re-map headers cleanly on an uncommitted CSV batch and re-validate every row."""
    db: DatabaseManager = request.app.state.db
    return remap_csv_batch(db, batch_id, payload)


@router.post("/{batch_id}/commit", response_model=CsvBatchPreviewResponse)
def commit_csv_import_batch(
    batch_id: int, payload: CsvCommitRequest, request: Request
) -> CsvBatchPreviewResponse:
    """Commit valid or selected rows transactionally or cancel the staged CSV batch."""
    db: DatabaseManager = request.app.state.db
    vault = getattr(request.app.state, "vault", None)
    return commit_csv_batch(db, vault, batch_id, payload)


@router.get("/{batch_id}/summary.csv")
def download_csv_batch_summary(batch_id: int, request: Request) -> Response:
    """Download formula-neutralized summary CSV for a completed or staged CSV batch."""
    db: DatabaseManager = request.app.state.db
    csv_text = export_csv_batch_summary(db, batch_id)
    return Response(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="csv_import_batch_{batch_id}.csv"'},
    )
