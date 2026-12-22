"""Async SQLAlchemy 2.x repository implementation for household chores."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import ColumnElement, Select, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from alfheim_task.features.chores.domain.errors import ChoreNotFoundError
from alfheim_task.features.chores.domain.models import (
    Chore,
    ChoreCompletion,
    ChorePriority,
    ChoreStatus,
    RecurrenceAnchor,
    RecurrenceRule,
    RecurrenceType,
)
from alfheim_task.features.chores.domain.repository import ChoreListFilter
from alfheim_task.features.chores.infrastructure.models import (
    ChoreCompletionRecord,
    ChoreRecord,
)


def chore_from_record(record: ChoreRecord) -> Chore:
    """Convert a SQLAlchemy ChoreRecord into a domain Chore entity."""
    weekdays = tuple(record.recurrence_weekdays) if record.recurrence_weekdays else ()
    return Chore(
        id=record.id,
        household_slug=record.household_slug,
        title=record.title,
        description=record.description,
        status=ChoreStatus(record.status),
        priority=ChorePriority(record.priority),
        assignee=record.assignee,
        due_at=record.due_at,
        recurrence=RecurrenceRule(
            type=RecurrenceType(record.recurrence_type),
            interval=record.recurrence_interval,
            weekdays=weekdays,
            day_of_month=record.recurrence_day_of_month,
            anchor=RecurrenceAnchor(record.recurrence_anchor),
        ),
        last_completed_at=record.last_completed_at,
        last_completed_by=record.last_completed_by,
        completion_count=record.completion_count,
        created_by=record.created_by,
        created_at=record.created_at,
        updated_at=record.updated_at,
        archived_at=record.archived_at,
    )


def chore_to_record(chore: Chore) -> ChoreRecord:
    """Convert a domain Chore entity into a new SQLAlchemy ChoreRecord."""
    return ChoreRecord(
        id=chore.id,
        household_slug=chore.household_slug,
        title=chore.title,
        description=chore.description,
        status=chore.status.value,
        priority=chore.priority.value,
        assignee=chore.assignee,
        due_at=chore.due_at,
        recurrence_type=chore.recurrence.type.value,
        recurrence_interval=chore.recurrence.interval,
        recurrence_weekdays=list(chore.recurrence.weekdays) if chore.recurrence.weekdays else None,
        recurrence_day_of_month=chore.recurrence.day_of_month,
        recurrence_anchor=chore.recurrence.anchor.value,
        last_completed_at=chore.last_completed_at,
        last_completed_by=chore.last_completed_by,
        completion_count=chore.completion_count,
        created_by=chore.created_by,
        created_at=chore.created_at,
        updated_at=chore.updated_at,
        archived_at=chore.archived_at,
    )


def _apply_chore_fields(record: ChoreRecord, chore: Chore) -> None:
    record.title = chore.title
    record.description = chore.description
    record.status = chore.status.value
    record.priority = chore.priority.value
    record.assignee = chore.assignee
    record.due_at = chore.due_at
    record.recurrence_type = chore.recurrence.type.value
    record.recurrence_interval = chore.recurrence.interval
    record.recurrence_weekdays = (
        list(chore.recurrence.weekdays) if chore.recurrence.weekdays else None
    )
    record.recurrence_day_of_month = chore.recurrence.day_of_month
    record.recurrence_anchor = chore.recurrence.anchor.value
    record.last_completed_at = chore.last_completed_at
    record.last_completed_by = chore.last_completed_by
    record.completion_count = chore.completion_count
    record.updated_at = chore.updated_at
    record.archived_at = chore.archived_at


def completion_from_record(record: ChoreCompletionRecord) -> ChoreCompletion:
    """Convert a SQLAlchemy ChoreCompletionRecord into a domain ChoreCompletion."""
    return ChoreCompletion(
        id=record.id,
        chore_id=record.chore_id,
        household_slug=record.household_slug,
        completed_by=record.completed_by,
        completed_at=record.completed_at,
        previous_due_at=record.previous_due_at,
        next_due_at=record.next_due_at,
        notes=record.notes,
    )


def completion_to_record(completion: ChoreCompletion) -> ChoreCompletionRecord:
    """Convert a domain ChoreCompletion into a SQLAlchemy ChoreCompletionRecord."""
    return ChoreCompletionRecord(
        id=completion.id,
        chore_id=completion.chore_id,
        household_slug=completion.household_slug,
        completed_by=completion.completed_by,
        completed_at=completion.completed_at,
        previous_due_at=completion.previous_due_at,
        next_due_at=completion.next_due_at,
        notes=completion.notes,
    )


def build_chore_list_conditions(
    household_slug: str,
    filters: ChoreListFilter,
) -> list[ColumnElement[bool]]:
    """Build SQLAlchemy WHERE predicates enforcing household isolation and filters."""
    conditions: list[ColumnElement[bool]] = [ChoreRecord.household_slug == household_slug]

    if filters.status is not None:
        conditions.append(ChoreRecord.status == filters.status.value)
    elif not filters.include_archived:
        conditions.append(ChoreRecord.status != ChoreStatus.ARCHIVED.value)

    if filters.assignee is not None:
        conditions.append(ChoreRecord.assignee == filters.assignee)

    if filters.priority is not None:
        conditions.append(ChoreRecord.priority == filters.priority.value)

    if filters.due_before is not None:
        conditions.append(ChoreRecord.due_at.is_not(None))
        conditions.append(ChoreRecord.due_at <= filters.due_before)

    if filters.due_after is not None:
        conditions.append(ChoreRecord.due_at.is_not(None))
        conditions.append(ChoreRecord.due_at >= filters.due_after)

    return conditions


def build_chore_list_statement(
    household_slug: str,
    filters: ChoreListFilter,
) -> Select[ChoreRecord]:
    """Build the ordered, paginated SELECT statement for household chores."""
    conditions = build_chore_list_conditions(household_slug, filters)
    priority_rank = case(
        (ChoreRecord.priority == ChorePriority.HIGH.value, 0),
        (ChoreRecord.priority == ChorePriority.MEDIUM.value, 1),
        else_=2,
    )
    return (
        select(ChoreRecord)
        .where(*conditions)
        .order_by(
            ChoreRecord.due_at.asc().nulls_last(),
            priority_rank.asc(),
            ChoreRecord.created_at.asc(),
        )
        .limit(filters.limit)
        .offset(filters.offset)
    )


class SqlAlchemyChoreRepository:
    """Async PostgreSQL repository backed by SQLAlchemy 2.x AsyncSession."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(self, chore: Chore) -> Chore:
        record = chore_to_record(chore)
        self._session.add(record)
        await self._session.commit()
        return chore_from_record(record)

    async def get_by_id(self, household_slug: str, chore_id: UUID) -> Chore | None:
        stmt = select(ChoreRecord).where(
            ChoreRecord.household_slug == household_slug,
            ChoreRecord.id == chore_id,
        )
        result = await self._session.execute(stmt)
        record = result.scalar_one_or_none()
        return chore_from_record(record) if record is not None else None

    async def list_chores(
        self,
        household_slug: str,
        filters: ChoreListFilter,
    ) -> tuple[list[Chore], int]:
        conditions = build_chore_list_conditions(household_slug, filters)
        count_stmt = select(func.count()).select_from(ChoreRecord).where(*conditions)
        total_result = await self._session.execute(count_stmt)
        total = int(total_result.scalar_one())

        rows_stmt = build_chore_list_statement(household_slug, filters)
        rows_result = await self._session.execute(rows_stmt)
        items = [chore_from_record(record) for record in rows_result.scalars().all()]
        return items, total

    async def update(self, chore: Chore) -> Chore:
        stmt = select(ChoreRecord).where(
            ChoreRecord.household_slug == chore.household_slug,
            ChoreRecord.id == chore.id,
        )
        result = await self._session.execute(stmt)
        record = result.scalar_one_or_none()
        if record is None:
            raise ChoreNotFoundError(f"Chore {chore.id} was not found")

        _apply_chore_fields(record, chore)
        await self._session.commit()
        return chore_from_record(record)

    async def record_completion(
        self,
        chore: Chore,
        completion: ChoreCompletion,
    ) -> tuple[Chore, ChoreCompletion]:
        stmt = select(ChoreRecord).where(
            ChoreRecord.household_slug == chore.household_slug,
            ChoreRecord.id == chore.id,
        )
        result = await self._session.execute(stmt)
        record = result.scalar_one_or_none()
        if record is None:
            raise ChoreNotFoundError(f"Chore {chore.id} was not found")

        _apply_chore_fields(record, chore)
        completion_record = completion_to_record(completion)
        self._session.add(completion_record)
        await self._session.commit()
        return chore_from_record(record), completion_from_record(completion_record)

    async def list_completions(
        self,
        household_slug: str,
        chore_id: UUID,
        *,
        limit: int,
        offset: int,
    ) -> list[ChoreCompletion]:
        stmt = (
            select(ChoreCompletionRecord)
            .where(
                ChoreCompletionRecord.household_slug == household_slug,
                ChoreCompletionRecord.chore_id == chore_id,
            )
            .order_by(
                ChoreCompletionRecord.completed_at.desc(),
                ChoreCompletionRecord.id.desc(),
            )
            .limit(limit)
            .offset(offset)
        )
        result = await self._session.execute(stmt)
        return [completion_from_record(record) for record in result.scalars().all()]
