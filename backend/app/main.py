"""FastAPI application factory and lifespan management for JOB OS."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.v1.router import api_v1_router
from app.core.config import Settings, get_settings
from app.core.exceptions import DatabaseError, register_exception_handlers
from app.core.logging import configure_logging
from app.db import DatabaseManager, apply_migrations
from app.services.agents.orchestrator import AgentOrchestrator
from app.services import autofill_service
from app.services.autofill_browser_manager import GLOBAL_AUTOFILL_REGISTRY
from app.services.vault import WorkspaceVaultManager


def create_app(
    settings: Settings | None = None,
    *,
    enable_file_logging: bool = True,
    init_db: bool = True,
    init_vault: bool = True,
) -> FastAPI:
    """Create and configure a FastAPI application instance."""
    resolved_settings = settings or get_settings()
    logger = configure_logging(resolved_settings, enable_file_logging=enable_file_logging)
    db_manager = DatabaseManager(resolved_settings.sqlite_db_path)
    vault_manager = WorkspaceVaultManager(resolved_settings.jobos_data_dir)
    orchestrator = AgentOrchestrator(db_manager, vault_manager, resolved_settings)

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI):
        if init_vault:
            try:
                created_dirs = vault_manager.initialize_workspace()
                if created_dirs:
                    logger.info(
                        "Workspace vault initialized",
                        extra={"created_dirs": len(created_dirs)},
                    )
            except OSError as exc:
                logger.error("Workspace vault initialization failed: %s", type(exc).__name__)
        if init_db:
            try:
                result = apply_migrations(db_manager)
                logger.info(
                    "SQLite database ready",
                    extra={
                        "db_path": str(db_manager.db_path),
                        "applied_migrations": result.applied,
                        "total_migrations": result.total_applied,
                    },
                )
                recovered = orchestrator.startup()
                if recovered:
                    logger.warning(
                        "Recovered interrupted agent runs on startup",
                        extra={"interrupted_run_ids": recovered},
                    )
                rec_autofill = autofill_service.recover_interrupted_sessions_on_startup(db_manager)
                if rec_autofill:
                    logger.warning(
                        "Recovered interrupted autofill sessions safely on startup",
                        extra={"recovered_autofill_ids": rec_autofill},
                    )
            except DatabaseError as exc:
                logger.error("Database initialization failed: %s", exc.message)
        logger.info(
            "JOB OS backend starting",
            extra={
                "version": __version__,
                "environment": resolved_settings.jobos_env,
                "data_dir": str(resolved_settings.jobos_data_dir),
            },
        )
        try:
            yield
        finally:
            GLOBAL_AUTOFILL_REGISTRY.close_all()
            orchestrator.shutdown()
            logger.info("JOB OS backend shutting down")
            for handler in list(logger.handlers):
                handler.flush()

    application = FastAPI(
        title="JOB OS API",
        version=__version__,
        description="Local-first Career & Placement Operating System API",
        lifespan=lifespan,
    )
    application.state.settings = resolved_settings
    application.state.logger = logger
    application.state.db = db_manager
    application.state.vault = vault_manager
    application.state.orchestrator = orchestrator

    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Accept"],
    )

    register_exception_handlers(application)
    application.include_router(api_v1_router)
    return application


app = create_app()
