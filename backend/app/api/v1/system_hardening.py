"""FastAPI v1 P12.03 Backup/Restore Drill, CSV/JSON Export, Security Audit & Release Verification Router."""

from __future__ import annotations

from fastapi import APIRouter, Path, Request
from fastapi.responses import FileResponse

from app.core.config import Settings
from app.core.exceptions import NotFoundError
from app.db import DatabaseManager
from app.schemas.system_hardening import (
    BackupCreateRequest,
    BackupPolicyConfig,
    BackupPolicyUpdateRequest,
    BackupRunResponse,
    ExportPreviewOrResultResponse,
    ExportRequest,
    ReleaseVerificationRunResponse,
    RestoreDrillResponse,
    RestoreRequest,
    SecurityAuditRunResponse,
    SystemHardeningWorkspaceResponse,
)
from app.services import (
    backup_service,
    export_service,
    release_verification_service,
    security_audit_service,
)
from app.services.vault import WorkspaceVaultManager

router = APIRouter(prefix="/system", tags=["Backups, Export & Hardening (P12.03)"])


@router.get("/workspace", response_model=SystemHardeningWorkspaceResponse)
def read_hardening_workspace(request: Request) -> SystemHardeningWorkspaceResponse:
    db: DatabaseManager = request.app.state.db
    return release_verification_service.get_system_hardening_workspace(db)


@router.patch("/backups/policy", response_model=BackupPolicyConfig)
def update_backup_policy(
    request: Request, payload: BackupPolicyUpdateRequest
) -> BackupPolicyConfig:
    db: DatabaseManager = request.app.state.db
    return backup_service.save_backup_policy(db, payload)


@router.post("/backups/run", response_model=BackupRunResponse)
def trigger_backup_run(
    request: Request, payload: BackupCreateRequest | None = None
) -> BackupRunResponse:
    db: DatabaseManager = request.app.state.db
    vault: WorkspaceVaultManager = request.app.state.vault
    return backup_service.create_atomic_backup(db, vault, payload)


@router.post("/backups/restore", response_model=RestoreDrillResponse)
def trigger_restore_workflow(
    request: Request, payload: RestoreRequest
) -> RestoreDrillResponse:
    db: DatabaseManager = request.app.state.db
    vault: WorkspaceVaultManager = request.app.state.vault
    return backup_service.run_restore_workflow(db, vault, payload)


@router.post("/exports/run", response_model=ExportPreviewOrResultResponse)
def preview_or_run_export(
    request: Request, payload: ExportRequest
) -> ExportPreviewOrResultResponse:
    db: DatabaseManager = request.app.state.db
    vault: WorkspaceVaultManager = request.app.state.vault
    return export_service.run_data_export(db, vault, payload)


@router.get("/exports/{export_id}/download")
def download_export_file(
    request: Request, export_id: int = Path(..., ge=1)
) -> FileResponse:
    db: DatabaseManager = request.app.state.db
    vault: WorkspaceVaultManager = request.app.state.vault
    with db.connection() as conn:
        row = conn.execute(
            "SELECT output_rel_path, export_format FROM export_history WHERE id = ?;",
            (export_id,),
        ).fetchone()
    if row is None:
        raise NotFoundError(f"Export id={export_id} not found.")
    file_path = vault.resolve_safe_path(str(row["output_rel_path"]))
    if not file_path.is_file():
        raise NotFoundError("Export bundle file missing on disk.")
    media = "application/zip" if str(row["export_format"]) == "csv_bundle" else "application/json"
    return FileResponse(path=file_path, media_type=media, filename=file_path.name)


@router.post("/security-audit/run", response_model=SecurityAuditRunResponse)
def trigger_security_audit(request: Request) -> SecurityAuditRunResponse:
    db: DatabaseManager = request.app.state.db
    settings: Settings = request.app.state.settings
    return security_audit_service.run_security_audit(db, settings)


@router.post("/release-verification/run", response_model=ReleaseVerificationRunResponse)
def trigger_release_verification(request: Request) -> ReleaseVerificationRunResponse:
    db: DatabaseManager = request.app.state.db
    vault: WorkspaceVaultManager = request.app.state.vault
    settings: Settings = request.app.state.settings
    return release_verification_service.run_release_verification(db, vault, settings)
