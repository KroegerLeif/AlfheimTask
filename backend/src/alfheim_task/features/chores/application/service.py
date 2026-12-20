"""Shared application service for household chores and recurrence."""

from __future__ import annotations

import logging
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import UTC, datetime
from uuid import UUID

from alfheim_task.core.auth import AuthContext
from alfheim_task.core.database import DatabaseLifecycle, DatabaseManager
from alfheim_task.core.errors import DatabaseUnavailableError
from alfheim_task.features.chores.application.dto import (
    UNSET,
    ChoreListResult,
    CompleteChoreCommand,
    CompleteChoreResult,
    CreateChoreCommand,
    ListChoresQuery,
    UpdateChoreCommand,
)
from alfheim_task.features.chores.domain.errors import (
    ChoreNotFoundError,
    ChoreStateError,
    ChoreValidationError,
)
from alfheim_task.features.chores.domain.models import (
    MAX_ASSIGNEE_LENGTH,
    Chore,
    ChoreCompletion,
    ChoreStatus,
    ensure_utc,
    normalize_optional_text,
    normalize_title,
)
from alfheim_task.features.chores.domain.repository import (
    DEFAULT_CHORE_LIST_LIMIT,
    MAX_CHORE_LIST_LIMIT,
    ChoreListFilter,
    ChoreRepository,
)
from alfheim_task.features.chores.infrastructure.repository import SqlAlchemyChoreRepository

logger = logging.getLogger(__name__)

type Clock = Callable[[], datetime]
type ChoreCompletedHook = Callable[[AuthContext, CompleteChoreResult], Awaitable[None]]
type ChoreServiceScope = Callable[[], AbstractAsyncContextManager[ChoreService]]


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _validate_pagination(*, limit: int, offset: int) -> None:
    if limit < 1 or limit > MAX_CHORE_LIST_LIMIT:
        raise ChoreValidationError(f"limit must be between 1 and {MAX_CHORE_LIST_LIMIT}")
    if offset < 0:
        raise ChoreValidationError("offset must be greater than or equal to 0")


class ChoreService:
    """Use-case orchestration shared by FastAPI routes and mounted FastMCP tools."""

    def __init__(
        self,
        repository: ChoreRepository,
        *,
        tz_name: str,
        clock: Clock | None = None,
        on_chore_completed: ChoreCompletedHook | None = None,
    ) -> None:
        self._repository = repository
        self._tz_name = tz_name
        self._clock = clock or _utc_now
        self._on_chore_completed = on_chore_completed

    def _now(self) -> datetime:
        return ensure_utc(self._clock(), field_name="clock")

    async def create_chore(self, auth: AuthContext, cmd: CreateChoreCommand) -> Chore:
        """Create and persist a new chore scoped to the caller's household."""
        chore = Chore.create(
            household_slug=auth.household_slug,
            title=cmd.title,
            description=cmd.description,
            priority=cmd.priority,
            assignee=cmd.assignee,
            due_at=cmd.due_at,
            recurrence=cmd.recurrence,
            created_by=auth.user_id,
            now=self._now(),
        )
        created = await self._repository.create(chore)
        logger.info(
            "Created chore %s for household=%s by user=%s",
            created.id,
            auth.household_slug,
            auth.user_id,
        )
        return created

    async def get_chore(self, auth: AuthContext, chore_id: UUID) -> Chore:
        """Fetch a single chore within the caller's household."""
        chore = await self._repository.get_by_id(auth.household_slug, chore_id)
        if chore is None:
            raise ChoreNotFoundError(f"Chore {chore_id} was not found")
        return chore

    async def list_chores(
        self,
        auth: AuthContext,
        query: ListChoresQuery | None = None,
    ) -> ChoreListResult:
        """List household chores using validated filters and pagination."""
        resolved = query or ListChoresQuery()
        _validate_pagination(limit=resolved.limit, offset=resolved.offset)

        due_before = (
            ensure_utc(resolved.due_before, field_name="due_before")
            if resolved.due_before is not None
            else None
        )
        due_after = (
            ensure_utc(resolved.due_after, field_name="due_after")
            if resolved.due_after is not None
            else None
        )
        if due_before is not None and due_after is not None and due_after > due_before:
            raise ChoreValidationError("due_after must be earlier than or equal to due_before")

        assignee_filter = normalize_optional_text(
            resolved.assignee,
            field_name="assignee",
            max_length=MAX_ASSIGNEE_LENGTH,
        )
        filters = ChoreListFilter(
            status=resolved.status,
            assignee=assignee_filter,
            priority=resolved.priority,
            due_before=due_before,
            due_after=due_after,
            include_archived=resolved.include_archived,
            limit=resolved.limit,
            offset=resolved.offset,
        )
        items, total = await self._repository.list_chores(auth.household_slug, filters)
        return ChoreListResult(
            items=items,
            total=total,
            limit=resolved.limit,
            offset=resolved.offset,
        )

    async def update_chore(
        self,
        auth: AuthContext,
        chore_id: UUID,
        cmd: UpdateChoreCommand,
    ) -> Chore:
        """Apply partial updates to a non-archived household chore."""
        chore = await self.get_chore(auth, chore_id)
        if chore.status is ChoreStatus.ARCHIVED:
            raise ChoreStateError("Cannot update an archived chore; reopen it first")

        if cmd.title is not UNSET:
            chore.title = normalize_title(cmd.title)
        if cmd.description is not UNSET:
            chore.description = normalize_optional_text(cmd.description, field_name="description")
        if cmd.priority is not UNSET:
            chore.priority = cmd.priority
        if cmd.assignee is not UNSET:
            chore.assignee = normalize_optional_text(
                cmd.assignee,
                field_name="assignee",
                max_length=MAX_ASSIGNEE_LENGTH,
            )
        if cmd.due_at is not UNSET:
            chore.due_at = (
                ensure_utc(cmd.due_at, field_name="due_at") if cmd.due_at is not None else None
            )
        if cmd.recurrence is not UNSET:
            chore.recurrence = cmd.recurrence

        chore.updated_at = self._now()
        return await self._repository.update(chore)

    async def complete_chore(
        self,
        auth: AuthContext,
        chore_id: UUID,
        cmd: CompleteChoreCommand | None = None,
    ) -> CompleteChoreResult:
        """Complete a chore, advance recurring schedules, and persist completion history."""
        chore = await self.get_chore(auth, chore_id)
        now = self._now()
        completed_at = cmd.completed_at if cmd is not None and cmd.completed_at is not None else now
        notes = cmd.notes if cmd is not None else None

        completion = chore.complete(
            completed_by=auth.user_id,
            completed_at=completed_at,
            now=now,
            tz_name=self._tz_name,
            notes=notes,
        )
        persisted_chore, persisted_completion = await self._repository.record_completion(
            chore,
            completion,
        )
        logger.info(
            "Completed chore %s for household=%s by user=%s next_due_at=%s",
            persisted_chore.id,
            auth.household_slug,
            auth.user_id,
            persisted_completion.next_due_at,
        )
        result = CompleteChoreResult(
            chore=persisted_chore,
            completion=persisted_completion,
        )
        if self._on_chore_completed is not None:
            # Isolate post-commit listeners so external integration outages never break completion.
            try:
                await self._on_chore_completed(auth, result)
            except Exception:
                logger.exception(
                    "Post-completion listener failed for chore %s in household=%s",
                    persisted_chore.id,
                    auth.household_slug,
                )
        return result

    async def reopen_chore(self, auth: AuthContext, chore_id: UUID) -> Chore:
        """Reopen a completed or archived chore."""
        chore = await self.get_chore(auth, chore_id)
        chore.reopen(now=self._now())
        return await self._repository.update(chore)

    async def archive_chore(self, auth: AuthContext, chore_id: UUID) -> Chore:
        """Soft-archive a household chore while preserving its completion log."""
        chore = await self.get_chore(auth, chore_id)
        chore.archive(now=self._now())
        return await self._repository.update(chore)

    async def list_completions(
        self,
        auth: AuthContext,
        chore_id: UUID,
        *,
        limit: int = DEFAULT_CHORE_LIST_LIMIT,
        offset: int = 0,
    ) -> list[ChoreCompletion]:
        """Return completion history entries for a chore owned by the caller's household."""
        _validate_pagination(limit=limit, offset=offset)
        await self.get_chore(auth, chore_id)
        return await self._repository.list_completions(
            auth.household_slug,
            chore_id,
            limit=limit,
            offset=offset,
        )


def build_database_chore_service_scope(
    database: DatabaseLifecycle,
    *,
    tz_name: str,
    clock: Clock | None = None,
    on_chore_completed: ChoreCompletedHook | None = None,
) -> ChoreServiceScope:
    """Create a per-operation async scope yielding a DB-backed ChoreService."""

    @asynccontextmanager
    async def _scope() -> AsyncGenerator[ChoreService]:
        if not isinstance(database, DatabaseManager):
            raise DatabaseUnavailableError("Database session factory is unavailable")
        async with database.session_factory() as session:
            repository = SqlAlchemyChoreRepository(session)
            yield ChoreService(
                repository,
                tz_name=tz_name,
                clock=clock,
                on_chore_completed=on_chore_completed,
            )

    return _scope
