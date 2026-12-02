"""Centralized application exceptions and uniform HTTP error handlers."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("job_os.exceptions")


class JobOSError(Exception):
    """Base domain exception returning structured API error envelopes."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "JOBOS_ERROR",
        status_code: int = 400,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.details = details or {}


class BadRequestError(JobOSError):
    """Raised for invalid business-level request inputs."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="BAD_REQUEST", status_code=400, details=details)


class NotFoundError(JobOSError):
    """Raised when a requested entity does not exist."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="NOT_FOUND", status_code=404, details=details)


class ConflictError(JobOSError):
    """Raised on duplicate or state-conflict violations."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="CONFLICT", status_code=409, details=details)


class PathSecurityError(JobOSError):
    """Raised when a file operation attempts to escape JOBOS_DATA_DIR or uses unsafe names."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="PATH_SECURITY_ERROR", status_code=403, details=details)


class DatabaseError(JobOSError):
    """Raised when a database initialization, migration, or query fails unexpectedly."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="DATABASE_ERROR", status_code=500, details=details)


def _envelope(code: str, message: str, details: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "details": details or {}}}


def register_exception_handlers(app: FastAPI) -> None:
    """Register uniform exception handlers matching docs/API_DESIGN.md."""

    @app.exception_handler(JobOSError)
    async def _handle_jobos_error(_: Request, exc: JobOSError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_envelope(exc.code, exc.message, exc.details),
        )

    @app.exception_handler(RequestValidationError)
    async def _handle_validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content=_envelope(
                "VALIDATION_ERROR",
                "Request validation failed.",
                {"errors": jsonable_encoder(exc.errors(), custom_encoder={BaseException: str})},
            ),
        )

    @app.exception_handler(StarletteHTTPException)
    async def _handle_http_exception(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        detail = exc.detail if isinstance(exc.detail, str) else "HTTP request failed."
        extra = exc.detail if isinstance(exc.detail, dict) else {}
        return JSONResponse(
            status_code=exc.status_code,
            content=_envelope(f"HTTP_{exc.status_code}", detail, extra),
        )

    @app.exception_handler(Exception)
    async def _handle_unexpected_error(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled application error: %s", type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content=_envelope(
                "INTERNAL_SERVER_ERROR",
                "An unexpected internal error occurred.",
                {},
            ),
        )
