"""Pydantic v2 request and response schemas for the chores REST and MCP contracts."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from alfheim_task.features.chores.application.dto import (
    UNSET,
    CompleteChoreCommand,
    CreateChoreCommand,
    UpdateChoreCommand,
)
from alfheim_task.features.chores.domain.errors import ChoreValidationError
from alfheim_task.features.chores.domain.models import (
    MAX_ASSIGNEE_LENGTH,
    MAX_TITLE_LENGTH,
    Chore,
    ChoreCompletion,
    ChorePriority,
    ChoreStatus,
    RecurrenceAnchor,
    RecurrenceRule,
    RecurrenceType,
)


class RecurrenceRuleInput(BaseModel):
    """Input schema for configuring a chore's recurrence rule."""

    model_config = ConfigDict(extra="forbid")

    type: RecurrenceType = RecurrenceType.NONE
    interval: int = Field(default=1, ge=1)
    weekdays: list[int] = Field(default_factory=list)
    day_of_month: int | None = Field(default=None, ge=1, le=31)
    anchor: RecurrenceAnchor | None = None

    def to_domain(self) -> RecurrenceRule:
        """Convert into a validated domain RecurrenceRule with schedule defaults."""
        return RecurrenceRule.create(
            recurrence_type=self.type,
            interval=self.interval,
            weekdays=self.weekdays,
            day_of_month=self.day_of_month,
            anchor=self.anchor,
        )


class RecurrenceRuleResponse(BaseModel):
    """Serialized recurrence rule returned by API endpoints and MCP tools."""

    type: RecurrenceType
    interval: int
    weekdays: list[int]
    day_of_month: int | None
    anchor: RecurrenceAnchor

    @classmethod
    def from_domain(cls, rule: RecurrenceRule) -> RecurrenceRuleResponse:
        return cls(
            type=rule.type,
            interval=rule.interval,
            weekdays=list(rule.weekdays),
            day_of_month=rule.day_of_month,
            anchor=rule.anchor,
        )


class ChoreCreateRequest(BaseModel):
    """Request payload for creating a new household chore."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=MAX_TITLE_LENGTH)
    description: str | None = None
    priority: ChorePriority = ChorePriority.MEDIUM
    assignee: str | None = Field(default=None, max_length=MAX_ASSIGNEE_LENGTH)
    due_at: datetime | None = None
    recurrence: RecurrenceRuleInput | None = None

    def to_command(self) -> CreateChoreCommand:
        return CreateChoreCommand(
            title=self.title,
            description=self.description,
            priority=self.priority,
            assignee=self.assignee,
            due_at=self.due_at,
            recurrence=self.recurrence.to_domain() if self.recurrence is not None else None,
        )


class ChoreUpdateRequest(BaseModel):
    """Partial PATCH payload distinguishing omitted fields from explicit nulls."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=MAX_TITLE_LENGTH)
    description: str | None = None
    priority: ChorePriority | None = None
    assignee: str | None = Field(default=None, max_length=MAX_ASSIGNEE_LENGTH)
    due_at: datetime | None = None
    recurrence: RecurrenceRuleInput | None = None

    def to_command(self) -> UpdateChoreCommand:
        fields = self.model_fields_set
        if "title" in fields and self.title is None:
            raise ChoreValidationError("Chore title must not be null")
        if "priority" in fields and self.priority is None:
            raise ChoreValidationError("Chore priority must not be null")

        if "recurrence" in fields:
            recurrence_value = (
                self.recurrence.to_domain()
                if self.recurrence is not None
                else RecurrenceRule.create()
            )
        else:
            recurrence_value = UNSET

        return UpdateChoreCommand(
            title=self.title if "title" in fields and self.title is not None else UNSET,
            description=self.description if "description" in fields else UNSET,
            priority=self.priority if "priority" in fields and self.priority is not None else UNSET,
            assignee=self.assignee if "assignee" in fields else UNSET,
            due_at=self.due_at if "due_at" in fields else UNSET,
            recurrence=recurrence_value,
        )


class ChoreCompleteRequest(BaseModel):
    """Optional request payload when completing a chore."""

    model_config = ConfigDict(extra="forbid")

    completed_at: datetime | None = None
    notes: str | None = None

    def to_command(self) -> CompleteChoreCommand:
        return CompleteChoreCommand(
            completed_at=self.completed_at,
            notes=self.notes,
        )


class ChoreResponse(BaseModel):
    """Serialized household chore representation."""

    id: UUID
    household_slug: str
    title: str
    description: str | None
    status: ChoreStatus
    priority: ChorePriority
    assignee: str | None
    due_at: datetime | None
    recurrence: RecurrenceRuleResponse
    last_completed_at: datetime | None
    last_completed_by: str | None
    completion_count: int
    created_by: str
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None

    @classmethod
    def from_domain(cls, chore: Chore) -> ChoreResponse:
        return cls(
            id=chore.id,
            household_slug=chore.household_slug,
            title=chore.title,
            description=chore.description,
            status=chore.status,
            priority=chore.priority,
            assignee=chore.assignee,
            due_at=chore.due_at,
            recurrence=RecurrenceRuleResponse.from_domain(chore.recurrence),
            last_completed_at=chore.last_completed_at,
            last_completed_by=chore.last_completed_by,
            completion_count=chore.completion_count,
            created_by=chore.created_by,
            created_at=chore.created_at,
            updated_at=chore.updated_at,
            archived_at=chore.archived_at,
        )


class ChoreListResponse(BaseModel):
    """Paginated list of household chores."""

    items: list[ChoreResponse]
    total: int
    limit: int
    offset: int


class ChoreCompletionResponse(BaseModel):
    """Serialized completion audit entry."""

    id: UUID
    chore_id: UUID
    household_slug: str
    completed_by: str
    completed_at: datetime
    previous_due_at: datetime | None
    next_due_at: datetime | None
    notes: str | None

    @classmethod
    def from_domain(cls, completion: ChoreCompletion) -> ChoreCompletionResponse:
        return cls(
            id=completion.id,
            chore_id=completion.chore_id,
            household_slug=completion.household_slug,
            completed_by=completion.completed_by,
            completed_at=completion.completed_at,
            previous_due_at=completion.previous_due_at,
            next_due_at=completion.next_due_at,
            notes=completion.notes,
        )


class ChoreCompleteResponse(BaseModel):
    """Response returned after completing a chore."""

    chore: ChoreResponse
    completion: ChoreCompletionResponse


class ChoreCompletionListResponse(BaseModel):
    """Paginated completion history for a chore."""

    items: list[ChoreCompletionResponse]
    limit: int
    offset: int
