"""FastAPI dependencies and domain-to-HTTP error translation for chores."""

from __future__ import annotations

from collections.abc import AsyncIterator, Generator
from contextlib import contextmanager

from fastapi import Request

from alfheim_task.core.errors import AlfheimError
from alfheim_task.features.chores.application.service import ChoreService, ChoreServiceScope
from alfheim_task.features.chores.domain.errors import (
    ChoreDomainError,
    ChoreNotFoundError,
    ChoreStateError,
    ChoreValidationError,
)


async def get_chore_service(request: Request) -> AsyncIterator[ChoreService]:
    """FastAPI dependency yielding a request-scoped ChoreService."""
    scope: ChoreServiceScope = request.app.state.chore_service_scope
    async with scope() as service:
        yield service


def map_chore_domain_error(exc: ChoreDomainError) -> AlfheimError:
    """Translate framework-agnostic chore domain errors into structured AlfheimError HTTP errors."""
    if isinstance(exc, ChoreNotFoundError):
        return AlfheimError(exc.message, code="chore_not_found", status_code=404)
    if isinstance(exc, ChoreValidationError):
        return AlfheimError(exc.message, code="chore_validation_error", status_code=422)
    if isinstance(exc, ChoreStateError):
        return AlfheimError(exc.message, code="chore_state_conflict", status_code=409)
    return AlfheimError(exc.message, code="chore_error", status_code=400)


@contextmanager
def translate_chore_errors() -> Generator[None]:
    """Convert chore domain exceptions to AlfheimError so core handlers format JSON + trace_id."""
    try:
        yield
    except ChoreDomainError as exc:
        raise map_chore_domain_error(exc) from exc
