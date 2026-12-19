"""Shared backend exception hierarchy and FastAPI error handlers."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from opentelemetry import trace


class AlfheimError(Exception):
    """Base error for domain and infrastructure failures mapped to HTTP responses."""

    status_code: int = 500
    code: str = "internal_error"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code


class ConfigurationError(AlfheimError):
    """Raised when runtime configuration violates a required invariant."""

    status_code = 500
    code = "configuration_error"


class AuthenticationError(AlfheimError):
    """Raised when an incoming request cannot be associated with an authenticated user."""

    status_code = 401
    code = "authentication_required"


class DatabaseUnavailableError(AlfheimError):
    """Raised when PostgreSQL cannot be reached or fails a readiness probe."""

    status_code = 503
    code = "database_unavailable"


def _active_trace_id() -> str | None:
    span_context = trace.get_current_span().get_span_context()
    if span_context is None or not span_context.is_valid:
        return None
    return f"{span_context.trace_id:032x}"


def register_exception_handlers(app: FastAPI) -> None:
    """Attach consistent JSON error handlers for core AlfheimTask exceptions."""

    @app.exception_handler(AlfheimError)
    async def handle_alfheim_error(_request: Request, exc: AlfheimError) -> JSONResponse:
        error_payload: dict[str, Any] = {
            "code": exc.code,
            "message": exc.message,
        }
        trace_id = _active_trace_id()
        if trace_id is not None:
            error_payload["trace_id"] = trace_id
        return JSONResponse(status_code=exc.status_code, content={"error": error_payload})
