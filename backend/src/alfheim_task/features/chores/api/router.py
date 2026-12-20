"""Authenticated FastAPI routes for household chores and recurrence."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from alfheim_task.core.auth import AuthContext, get_auth_context
from alfheim_task.features.chores.api.dependencies import (
    get_chore_service,
    translate_chore_errors,
)
from alfheim_task.features.chores.api.schemas import (
    ChoreCompleteRequest,
    ChoreCompleteResponse,
    ChoreCompletionListResponse,
    ChoreCompletionResponse,
    ChoreCreateRequest,
    ChoreListResponse,
    ChoreResponse,
    ChoreUpdateRequest,
)
from alfheim_task.features.chores.application.dto import ListChoresQuery
from alfheim_task.features.chores.application.service import ChoreService
from alfheim_task.features.chores.domain.models import ChorePriority, ChoreStatus
from alfheim_task.features.chores.domain.repository import (
    DEFAULT_CHORE_LIST_LIMIT,
    MAX_CHORE_LIST_LIMIT,
)

router = APIRouter(prefix="/chores", tags=["chores"])

AuthDep = Annotated[AuthContext, Depends(get_auth_context)]
ServiceDep = Annotated[ChoreService, Depends(get_chore_service)]


@router.get("", response_model=ChoreListResponse)
async def list_chores(
    auth: AuthDep,
    service: ServiceDep,
    status_filter: Annotated[ChoreStatus | None, Query(alias="status")] = None,
    assignee: Annotated[str | None, Query()] = None,
    priority: Annotated[ChorePriority | None, Query()] = None,
    due_before: Annotated[datetime | None, Query()] = None,
    due_after: Annotated[datetime | None, Query()] = None,
    include_archived: Annotated[bool, Query()] = False,
    limit: Annotated[int, Query(ge=1, le=MAX_CHORE_LIST_LIMIT)] = DEFAULT_CHORE_LIST_LIMIT,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ChoreListResponse:
    """List household chores ordered by due date, priority, and creation timestamp."""
    with translate_chore_errors():
        result = await service.list_chores(
            auth,
            ListChoresQuery(
                status=status_filter,
                assignee=assignee,
                priority=priority,
                due_before=due_before,
                due_after=due_after,
                include_archived=include_archived,
                limit=limit,
                offset=offset,
            ),
        )
    return ChoreListResponse(
        items=[ChoreResponse.from_domain(item) for item in result.items],
        total=result.total,
        limit=result.limit,
        offset=result.offset,
    )


@router.post("", response_model=ChoreResponse, status_code=status.HTTP_201_CREATED)
async def create_chore(
    payload: ChoreCreateRequest,
    auth: AuthDep,
    service: ServiceDep,
) -> ChoreResponse:
    """Create a new household chore."""
    with translate_chore_errors():
        created = await service.create_chore(auth, payload.to_command())
    return ChoreResponse.from_domain(created)


@router.get("/{chore_id}", response_model=ChoreResponse)
async def get_chore(
    chore_id: UUID,
    auth: AuthDep,
    service: ServiceDep,
) -> ChoreResponse:
    """Fetch a single chore within the caller's household."""
    with translate_chore_errors():
        chore = await service.get_chore(auth, chore_id)
    return ChoreResponse.from_domain(chore)


@router.patch("/{chore_id}", response_model=ChoreResponse)
async def update_chore(
    chore_id: UUID,
    payload: ChoreUpdateRequest,
    auth: AuthDep,
    service: ServiceDep,
) -> ChoreResponse:
    """Partially update a household chore."""
    with translate_chore_errors():
        updated = await service.update_chore(auth, chore_id, payload.to_command())
    return ChoreResponse.from_domain(updated)


@router.post("/{chore_id}/complete", response_model=ChoreCompleteResponse)
async def complete_chore(
    chore_id: UUID,
    auth: AuthDep,
    service: ServiceDep,
    payload: ChoreCompleteRequest | None = None,
) -> ChoreCompleteResponse:
    """Complete a chore, advancing its due date if recurring and logging completion history."""
    with translate_chore_errors():
        result = await service.complete_chore(
            auth,
            chore_id,
            payload.to_command() if payload is not None else None,
        )
    return ChoreCompleteResponse(
        chore=ChoreResponse.from_domain(result.chore),
        completion=ChoreCompletionResponse.from_domain(result.completion),
    )


@router.post("/{chore_id}/reopen", response_model=ChoreResponse)
async def reopen_chore(
    chore_id: UUID,
    auth: AuthDep,
    service: ServiceDep,
) -> ChoreResponse:
    """Reopen a completed or archived household chore."""
    with translate_chore_errors():
        reopened = await service.reopen_chore(auth, chore_id)
    return ChoreResponse.from_domain(reopened)


@router.delete("/{chore_id}", response_model=ChoreResponse)
async def archive_chore(
    chore_id: UUID,
    auth: AuthDep,
    service: ServiceDep,
) -> ChoreResponse:
    """Soft-archive a household chore while preserving completion history."""
    with translate_chore_errors():
        archived = await service.archive_chore(auth, chore_id)
    return ChoreResponse.from_domain(archived)


@router.get("/{chore_id}/completions", response_model=ChoreCompletionListResponse)
async def list_chore_completions(
    chore_id: UUID,
    auth: AuthDep,
    service: ServiceDep,
    limit: Annotated[int, Query(ge=1, le=MAX_CHORE_LIST_LIMIT)] = DEFAULT_CHORE_LIST_LIMIT,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ChoreCompletionListResponse:
    """Return completion history entries for a household chore, newest first."""
    with translate_chore_errors():
        completions = await service.list_completions(
            auth,
            chore_id,
            limit=limit,
            offset=offset,
        )
    return ChoreCompletionListResponse(
        items=[ChoreCompletionResponse.from_domain(item) for item in completions],
        limit=limit,
        offset=offset,
    )
