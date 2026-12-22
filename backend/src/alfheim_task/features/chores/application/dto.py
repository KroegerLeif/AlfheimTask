"""Application-layer command and query DTOs shared by REST and MCP adapters."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from alfheim_task.features.chores.domain.models import (
    Chore,
    ChoreCompletion,
    ChorePriority,
    ChoreStatus,
    RecurrenceRule,
)
from alfheim_task.features.chores.domain.repository import DEFAULT_CHORE_LIST_LIMIT


class _UnsetType(Enum):
    """Sentinel distinguishing omitted PATCH fields from explicit None values."""

    UNSET = "UNSET"


UNSET = _UnsetType.UNSET
type Unset = _UnsetType


@dataclass(frozen=True, slots=True)
class CreateChoreCommand:
    """Input payload for creating a household chore."""

    title: str
    description: str | None = None
    priority: ChorePriority = ChorePriority.MEDIUM
    assignee: str | None = None
    due_at: datetime | None = None
    recurrence: RecurrenceRule | None = None


@dataclass(frozen=True, slots=True)
class UpdateChoreCommand:
    """Partial update payload where UNSET preserves the current stored value."""

    title: str | Unset = UNSET
    description: str | None | Unset = UNSET
    priority: ChorePriority | Unset = UNSET
    assignee: str | None | Unset = UNSET
    due_at: datetime | None | Unset = UNSET
    recurrence: RecurrenceRule | Unset = UNSET


@dataclass(frozen=True, slots=True)
class CompleteChoreCommand:
    """Optional overrides when recording a chore completion."""

    completed_at: datetime | None = None
    notes: str | None = None


@dataclass(frozen=True, slots=True)
class ListChoresQuery:
    """Filter and pagination parameters for listing household chores."""

    status: ChoreStatus | None = None
    assignee: str | None = None
    priority: ChorePriority | None = None
    due_before: datetime | None = None
    due_after: datetime | None = None
    include_archived: bool = False
    limit: int = DEFAULT_CHORE_LIST_LIMIT
    offset: int = 0


@dataclass(frozen=True, slots=True)
class ChoreListResult:
    """Paginated list result returned by ChoreService.list_chores."""

    items: list[Chore]
    total: int
    limit: int
    offset: int


@dataclass(frozen=True, slots=True)
class CompleteChoreResult:
    """Combined updated chore state and new completion audit record."""

    chore: Chore
    completion: ChoreCompletion
