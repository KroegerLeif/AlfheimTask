"""In-memory repository and deterministic clock fakes for chores unit tests."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from uuid import UUID

from alfheim_task.core.database import DatabaseReadiness
from alfheim_task.features.chores.application.service import ChoreService, ChoreServiceScope
from alfheim_task.features.chores.domain.errors import ChoreNotFoundError
from alfheim_task.features.chores.domain.models import (
    PRIORITY_SORT_RANK,
    Chore,
    ChoreCompletion,
    ChoreStatus,
)
from alfheim_task.features.chores.domain.repository import ChoreListFilter


class FixedClock:
    """Deterministic UTC clock for repeatable unit tests."""

    def __init__(self, initial: datetime) -> None:
        self._current = initial.astimezone(UTC)

    def __call__(self) -> datetime:
        return self._current

    def set(self, value: datetime) -> None:
        self._current = value.astimezone(UTC)

    def advance(self, **kwargs: float) -> datetime:
        self._current = self._current + timedelta(**kwargs)
        return self._current


class StubDatabaseManager:
    """Minimal DatabaseLifecycle stub for API and MCP tests using fake repositories."""

    async def check_readiness(self, *, timeout_seconds: float | None = None) -> DatabaseReadiness:
        del timeout_seconds
        return DatabaseReadiness(ready=True, detail="ok")

    async def dispose(self) -> None:
        return None


class InMemoryChoreRepository:
    """Household-scoped in-memory ChoreRepository matching SQL ordering and filtering."""

    def __init__(self) -> None:
        self._chores: dict[UUID, Chore] = {}
        self._completions: list[ChoreCompletion] = []

    async def create(self, chore: Chore) -> Chore:
        stored = deepcopy(chore)
        self._chores[stored.id] = stored
        return deepcopy(stored)

    async def get_by_id(self, household_slug: str, chore_id: UUID) -> Chore | None:
        chore = self._chores.get(chore_id)
        if chore is None or chore.household_slug != household_slug:
            return None
        return deepcopy(chore)

    async def list_chores(
        self,
        household_slug: str,
        filters: ChoreListFilter,
    ) -> tuple[list[Chore], int]:
        matched: list[Chore] = []
        for chore in self._chores.values():
            if chore.household_slug != household_slug:
                continue
            if filters.status is not None:
                if chore.status is not filters.status:
                    continue
            elif not filters.include_archived and chore.status is ChoreStatus.ARCHIVED:
                continue
            if filters.assignee is not None and chore.assignee != filters.assignee:
                continue
            if filters.priority is not None and chore.priority is not filters.priority:
                continue
            if filters.due_before is not None and (
                chore.due_at is None or chore.due_at > filters.due_before
            ):
                continue
            if filters.due_after is not None and (
                chore.due_at is None or chore.due_at < filters.due_after
            ):
                continue
            matched.append(chore)

        matched.sort(
            key=lambda item: (
                item.due_at is None,
                item.due_at or datetime.max.replace(tzinfo=UTC),
                PRIORITY_SORT_RANK[item.priority],
                item.created_at,
            )
        )
        total = len(matched)
        page = matched[filters.offset : filters.offset + filters.limit]
        return [deepcopy(item) for item in page], total

    async def update(self, chore: Chore) -> Chore:
        existing = self._chores.get(chore.id)
        if existing is None or existing.household_slug != chore.household_slug:
            raise ChoreNotFoundError(f"Chore {chore.id} was not found")
        stored = deepcopy(chore)
        self._chores[stored.id] = stored
        return deepcopy(stored)

    async def record_completion(
        self,
        chore: Chore,
        completion: ChoreCompletion,
    ) -> tuple[Chore, ChoreCompletion]:
        existing = self._chores.get(chore.id)
        if existing is None or existing.household_slug != chore.household_slug:
            raise ChoreNotFoundError(f"Chore {chore.id} was not found")
        stored_chore = deepcopy(chore)
        stored_completion = deepcopy(completion)
        self._chores[stored_chore.id] = stored_chore
        self._completions.append(stored_completion)
        return deepcopy(stored_chore), deepcopy(stored_completion)

    async def list_completions(
        self,
        household_slug: str,
        chore_id: UUID,
        *,
        limit: int,
        offset: int,
    ) -> list[ChoreCompletion]:
        matched = [
            entry
            for entry in self._completions
            if entry.household_slug == household_slug and entry.chore_id == chore_id
        ]
        matched.sort(key=lambda item: (item.completed_at, str(item.id)), reverse=True)
        return [deepcopy(item) for item in matched[offset : offset + limit]]


def make_chore_service_scope(
    repository: InMemoryChoreRepository,
    *,
    tz_name: str = "Europe/Berlin",
    clock: FixedClock | None = None,
) -> ChoreServiceScope:
    """Build a ChoreServiceScope backed by an in-memory repository for fast tests."""

    @asynccontextmanager
    async def _scope() -> AsyncGenerator[ChoreService]:
        yield ChoreService(repository, tz_name=tz_name, clock=clock)

    return _scope
