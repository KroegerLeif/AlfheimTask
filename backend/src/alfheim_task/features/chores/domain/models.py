"""Domain entities, value objects, and invariants for household chores."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID, uuid4

from alfheim_task.features.chores.domain.errors import ChoreStateError, ChoreValidationError
from alfheim_task.features.chores.domain.recurrence import calculate_next_due_at

MAX_TITLE_LENGTH = 200
MAX_ASSIGNEE_LENGTH = 100


class ChoreStatus(StrEnum):
    """Lifecycle status of a household chore."""

    OPEN = "open"
    COMPLETED = "completed"
    ARCHIVED = "archived"


class ChorePriority(StrEnum):
    """Urgency tier for sorting and filtering chores."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


PRIORITY_SORT_RANK: dict[ChorePriority, int] = {
    ChorePriority.HIGH: 0,
    ChorePriority.MEDIUM: 1,
    ChorePriority.LOW: 2,
}


class RecurrenceType(StrEnum):
    """Supported Phase 3 recurrence schedule patterns."""

    NONE = "none"
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    INTERVAL_DAYS = "interval_days"


class RecurrenceAnchor(StrEnum):
    """Reference timestamp used to calculate the next recurring due date."""

    DUE_AT = "due_at"
    COMPLETED_AT = "completed_at"


def default_anchor_for(recurrence_type: RecurrenceType) -> RecurrenceAnchor:
    """Return the default recurrence anchor for a given schedule type."""
    if recurrence_type is RecurrenceType.INTERVAL_DAYS:
        return RecurrenceAnchor.COMPLETED_AT
    return RecurrenceAnchor.DUE_AT


def ensure_utc(value: datetime, *, field_name: str) -> datetime:
    """Validate that a datetime is timezone-aware and normalize it to UTC."""
    if value.tzinfo is None or value.utcoffset() is None:
        raise ChoreValidationError(f"{field_name} must include timezone information")
    return value.astimezone(UTC)


def normalize_title(value: str) -> str:
    """Trim and validate a chore title."""
    normalized = value.strip()
    if not normalized:
        raise ChoreValidationError("Chore title must not be blank")
    if len(normalized) > MAX_TITLE_LENGTH:
        raise ChoreValidationError(f"Chore title must not exceed {MAX_TITLE_LENGTH} characters")
    return normalized


def normalize_optional_text(
    value: str | None,
    *,
    field_name: str,
    max_length: int | None = None,
) -> str | None:
    """Trim optional text fields, converting whitespace-only input to None."""
    if value is None:
        return None
    normalized = value.strip()
    if not normalized:
        return None
    if max_length is not None and len(normalized) > max_length:
        raise ChoreValidationError(f"{field_name} must not exceed {max_length} characters")
    return normalized


@dataclass(frozen=True, slots=True)
class RecurrenceRule:
    """Value object defining how a chore repeats after completion."""

    type: RecurrenceType = RecurrenceType.NONE
    interval: int = 1
    weekdays: tuple[int, ...] = ()
    day_of_month: int | None = None
    anchor: RecurrenceAnchor = RecurrenceAnchor.DUE_AT

    def __post_init__(self) -> None:
        if self.interval < 1:
            raise ChoreValidationError("Recurrence interval must be at least 1")

        if any(day < 0 or day > 6 for day in self.weekdays):
            raise ChoreValidationError("Recurrence weekdays must be integers between 0 and 6")

        if tuple(sorted(set(self.weekdays))) != self.weekdays:
            raise ChoreValidationError("Recurrence weekdays must be unique and sorted")

        if self.day_of_month is not None and not (1 <= self.day_of_month <= 31):
            raise ChoreValidationError("Recurrence day_of_month must be between 1 and 31")

        if self.type is RecurrenceType.NONE:
            if self.interval != 1:
                raise ChoreValidationError("Non-recurring chores must use interval=1")
            if self.weekdays:
                raise ChoreValidationError("Non-recurring chores cannot specify weekdays")
            if self.day_of_month is not None:
                raise ChoreValidationError("Non-recurring chores cannot specify day_of_month")
            return

        if self.weekdays and self.type is not RecurrenceType.WEEKLY:
            raise ChoreValidationError("Recurrence weekdays are only supported for weekly rules")

        if self.day_of_month is not None and self.type is not RecurrenceType.MONTHLY:
            raise ChoreValidationError(
                "Recurrence day_of_month is only supported for monthly rules"
            )

    @property
    def is_recurring(self) -> bool:
        """Return True when completing the chore schedules a future occurrence."""
        return self.type is not RecurrenceType.NONE

    @classmethod
    def create(
        cls,
        *,
        recurrence_type: RecurrenceType = RecurrenceType.NONE,
        interval: int = 1,
        weekdays: Iterable[int] | None = None,
        day_of_month: int | None = None,
        anchor: RecurrenceAnchor | None = None,
    ) -> RecurrenceRule:
        """Build a normalized RecurrenceRule with schedule-appropriate anchor defaults."""
        normalized_weekdays = tuple(sorted(set(weekdays))) if weekdays else ()
        resolved_anchor = anchor if anchor is not None else default_anchor_for(recurrence_type)
        return cls(
            type=recurrence_type,
            interval=interval,
            weekdays=normalized_weekdays,
            day_of_month=day_of_month,
            anchor=resolved_anchor,
        )


@dataclass(frozen=True, slots=True)
class ChoreCompletion:
    """Immutable audit entry recording a single chore completion event."""

    id: UUID
    chore_id: UUID
    household_slug: str
    completed_by: str
    completed_at: datetime
    previous_due_at: datetime | None
    next_due_at: datetime | None
    notes: str | None


@dataclass(slots=True)
class Chore:
    """Household-scoped chore aggregate with recurrence and lifecycle behavior."""

    id: UUID
    household_slug: str
    title: str
    description: str | None
    status: ChoreStatus
    priority: ChorePriority
    assignee: str | None
    due_at: datetime | None
    recurrence: RecurrenceRule
    last_completed_at: datetime | None
    last_completed_by: str | None
    completion_count: int
    created_by: str
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None

    @classmethod
    def create(
        cls,
        *,
        household_slug: str,
        title: str,
        created_by: str,
        now: datetime,
        description: str | None = None,
        priority: ChorePriority = ChorePriority.MEDIUM,
        assignee: str | None = None,
        due_at: datetime | None = None,
        recurrence: RecurrenceRule | None = None,
    ) -> Chore:
        """Create a new open chore with validated invariants."""
        now_utc = ensure_utc(now, field_name="now")
        due_at_utc = ensure_utc(due_at, field_name="due_at") if due_at is not None else None
        return cls(
            id=uuid4(),
            household_slug=household_slug,
            title=normalize_title(title),
            description=normalize_optional_text(description, field_name="description"),
            status=ChoreStatus.OPEN,
            priority=priority,
            assignee=normalize_optional_text(
                assignee,
                field_name="assignee",
                max_length=MAX_ASSIGNEE_LENGTH,
            ),
            due_at=due_at_utc,
            recurrence=recurrence or RecurrenceRule.create(),
            last_completed_at=None,
            last_completed_by=None,
            completion_count=0,
            created_by=created_by,
            created_at=now_utc,
            updated_at=now_utc,
            archived_at=None,
        )

    def complete(
        self,
        *,
        completed_by: str,
        completed_at: datetime,
        now: datetime,
        tz_name: str,
        notes: str | None = None,
    ) -> ChoreCompletion:
        """Record completion, advancing recurring chores or closing one-off chores."""
        if self.status is ChoreStatus.ARCHIVED:
            raise ChoreStateError("Cannot complete an archived chore")
        if self.status is ChoreStatus.COMPLETED:
            raise ChoreStateError("Chore is already completed")

        completed_at_utc = ensure_utc(completed_at, field_name="completed_at")
        now_utc = ensure_utc(now, field_name="now")
        normalized_notes = normalize_optional_text(notes, field_name="notes")
        previous_due_at = self.due_at

        if self.recurrence.is_recurring:
            next_due_at = calculate_next_due_at(
                self.recurrence,
                current_due_at=previous_due_at,
                completed_at=completed_at_utc,
                tz_name=tz_name,
            )
            self.due_at = next_due_at
            self.status = ChoreStatus.OPEN
        else:
            next_due_at = None
            self.status = ChoreStatus.COMPLETED

        self.last_completed_at = completed_at_utc
        self.last_completed_by = completed_by
        self.completion_count += 1
        self.updated_at = now_utc

        return ChoreCompletion(
            id=uuid4(),
            chore_id=self.id,
            household_slug=self.household_slug,
            completed_by=completed_by,
            completed_at=completed_at_utc,
            previous_due_at=previous_due_at,
            next_due_at=next_due_at,
            notes=normalized_notes,
        )

    def reopen(self, *, now: datetime) -> None:
        """Return a completed or archived chore to open status."""
        if self.status is ChoreStatus.OPEN:
            raise ChoreStateError("Chore is already open")
        now_utc = ensure_utc(now, field_name="now")
        self.status = ChoreStatus.OPEN
        self.archived_at = None
        self.updated_at = now_utc

    def archive(self, *, now: datetime) -> None:
        """Soft-archive a chore while preserving completion history."""
        if self.status is ChoreStatus.ARCHIVED:
            raise ChoreStateError("Chore is already archived")
        now_utc = ensure_utc(now, field_name="now")
        self.status = ChoreStatus.ARCHIVED
        self.archived_at = now_utc
        self.updated_at = now_utc
