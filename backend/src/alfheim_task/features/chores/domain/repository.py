"""Repository port contract for household-scoped chore persistence."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from alfheim_task.features.chores.domain.models import (
    Chore,
    ChoreCompletion,
    ChorePriority,
    ChoreStatus,
)

DEFAULT_CHORE_LIST_LIMIT = 50
MAX_CHORE_LIST_LIMIT = 200


@dataclass(frozen=True, slots=True)
class ChoreListFilter:
    """Query criteria for listing household chores."""

    status: ChoreStatus | None = None
    assignee: str | None = None
    priority: ChorePriority | None = None
    due_before: datetime | None = None
    due_after: datetime | None = None
    include_archived: bool = False
    limit: int = DEFAULT_CHORE_LIST_LIMIT
    offset: int = 0


class ChoreRepository(Protocol):
    """Async persistence boundary enforcing explicit household scoping on every query."""

    async def create(self, chore: Chore) -> Chore:
        """Persist a newly created chore."""

    async def get_by_id(self, household_slug: str, chore_id: UUID) -> Chore | None:
        """Return a chore within the specified household, or None if absent."""

    async def list_chores(
        self,
        household_slug: str,
        filters: ChoreListFilter,
    ) -> tuple[list[Chore], int]:
        """Return filtered, ordered chores and total matching count for the household."""

    async def update(self, chore: Chore) -> Chore:
        """Persist modifications to an existing household chore."""

    async def record_completion(
        self,
        chore: Chore,
        completion: ChoreCompletion,
    ) -> tuple[Chore, ChoreCompletion]:
        """Atomically persist the updated chore state and its new completion record."""

    async def list_completions(
        self,
        household_slug: str,
        chore_id: UUID,
        *,
        limit: int,
        offset: int,
    ) -> list[ChoreCompletion]:
        """Return completion history entries for a household chore, newest first."""
