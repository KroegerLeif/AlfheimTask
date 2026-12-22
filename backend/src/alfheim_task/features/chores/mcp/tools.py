"""Authenticated FastMCP tools delegating directly to the shared ChoreService."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any
from uuid import UUID

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pydantic import ValidationError

from alfheim_task.core.auth import AuthContext, AuthResolver
from alfheim_task.core.errors import AlfheimError
from alfheim_task.core.settings import Settings
from alfheim_task.features.chores.api.schemas import (
    ChoreCompleteResponse,
    ChoreCompletionListResponse,
    ChoreCompletionResponse,
    ChoreListResponse,
    ChoreResponse,
    RecurrenceRuleInput,
)
from alfheim_task.features.chores.application.dto import (
    UNSET,
    CompleteChoreCommand,
    CreateChoreCommand,
    ListChoresQuery,
    UpdateChoreCommand,
)
from alfheim_task.features.chores.application.service import ChoreServiceScope
from alfheim_task.features.chores.domain.errors import ChoreDomainError
from alfheim_task.features.chores.domain.models import ChorePriority, ChoreStatus
from alfheim_task.features.chores.domain.repository import DEFAULT_CHORE_LIST_LIMIT


def _parse_uuid(raw_id: str) -> UUID:
    try:
        return UUID(raw_id)
    except ValueError as exc:
        raise ToolError(f"Invalid chore_id UUID: {raw_id!r}") from exc


def _parse_optional_datetime(raw: str | None, *, field_name: str) -> datetime | None:
    if raw is None:
        return None
    try:
        return datetime.fromisoformat(raw)
    except ValueError as exc:
        raise ToolError(f"Invalid ISO-8601 datetime for {field_name}: {raw!r}") from exc


def _parse_optional_status(raw: str | None) -> ChoreStatus | None:
    if raw is None:
        return None
    try:
        return ChoreStatus(raw)
    except ValueError as exc:
        allowed = ", ".join(item.value for item in ChoreStatus)
        raise ToolError(f"Invalid status {raw!r}; expected one of: {allowed}") from exc


def _parse_optional_priority(raw: str | None) -> ChorePriority | None:
    if raw is None:
        return None
    try:
        return ChorePriority(raw)
    except ValueError as exc:
        allowed = ", ".join(item.value for item in ChorePriority)
        raise ToolError(f"Invalid priority {raw!r}; expected one of: {allowed}") from exc


def _parse_recurrence(raw: dict[str, Any] | None) -> RecurrenceRuleInput | None:
    if raw is None:
        return None
    try:
        return RecurrenceRuleInput.model_validate(raw)
    except ValidationError as exc:
        raise ToolError(f"Invalid recurrence specification: {exc}") from exc


def register_chore_tools(
    mcp: FastMCP,
    *,
    settings: Settings,
    auth_resolver: AuthResolver,
    service_scope: ChoreServiceScope,
    resolve_auth: Callable[[AuthResolver, Settings], AuthContext],
) -> None:
    """Register authenticated chore management tools on the mounted FastMCP server."""

    def _require_auth() -> AuthContext:
        try:
            return resolve_auth(auth_resolver, settings)
        except AlfheimError as exc:
            raise ToolError(exc.message) from exc

    @mcp.tool(
        name="chores_list",
        description="List household chores filtered by status, assignee, priority, or due window.",
    )
    async def chores_list(
        status: str | None = None,
        assignee: str | None = None,
        priority: str | None = None,
        due_before: str | None = None,
        due_after: str | None = None,
        include_archived: bool = False,
        limit: int = DEFAULT_CHORE_LIST_LIMIT,
        offset: int = 0,
    ) -> dict[str, Any]:
        auth = _require_auth()
        try:
            query = ListChoresQuery(
                status=_parse_optional_status(status),
                assignee=assignee,
                priority=_parse_optional_priority(priority),
                due_before=_parse_optional_datetime(due_before, field_name="due_before"),
                due_after=_parse_optional_datetime(due_after, field_name="due_after"),
                include_archived=include_archived,
                limit=limit,
                offset=offset,
            )
            async with service_scope() as service:
                result = await service.list_chores(auth, query)
        except (ChoreDomainError, AlfheimError) as exc:
            raise ToolError(exc.message) from exc

        payload = ChoreListResponse(
            items=[ChoreResponse.from_domain(item) for item in result.items],
            total=result.total,
            limit=result.limit,
            offset=result.offset,
        )
        return payload.model_dump(mode="json")

    @mcp.tool(
        name="chores_get",
        description="Fetch a single household chore by UUID.",
    )
    async def chores_get(chore_id: str) -> dict[str, Any]:
        auth = _require_auth()
        parsed_id = _parse_uuid(chore_id)
        try:
            async with service_scope() as service:
                chore = await service.get_chore(auth, parsed_id)
        except (ChoreDomainError, AlfheimError) as exc:
            raise ToolError(exc.message) from exc
        return ChoreResponse.from_domain(chore).model_dump(mode="json")

    @mcp.tool(
        name="chores_create",
        description=(
            "Create a new household chore with optional assignee, due date, and recurrence."
        ),
    )
    async def chores_create(
        title: str,
        description: str | None = None,
        priority: str = ChorePriority.MEDIUM.value,
        assignee: str | None = None,
        due_at: str | None = None,
        recurrence: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        auth = _require_auth()
        resolved_priority = _parse_optional_priority(priority)
        if resolved_priority is None:
            raise ToolError("priority must not be null")
        recurrence_input = _parse_recurrence(recurrence)
        try:
            cmd = CreateChoreCommand(
                title=title,
                description=description,
                priority=resolved_priority,
                assignee=assignee,
                due_at=_parse_optional_datetime(due_at, field_name="due_at"),
                recurrence=recurrence_input.to_domain() if recurrence_input is not None else None,
            )
            async with service_scope() as service:
                created = await service.create_chore(auth, cmd)
        except (ChoreDomainError, AlfheimError) as exc:
            raise ToolError(exc.message) from exc
        return ChoreResponse.from_domain(created).model_dump(mode="json")

    @mcp.tool(
        name="chores_update",
        description="Partially update an open or completed household chore.",
    )
    async def chores_update(
        chore_id: str,
        title: str | None = None,
        description: str | None = None,
        priority: str | None = None,
        assignee: str | None = None,
        due_at: str | None = None,
        recurrence: dict[str, Any] | None = None,
        clear_description: bool = False,
        clear_assignee: bool = False,
        clear_due_at: bool = False,
    ) -> dict[str, Any]:
        auth = _require_auth()
        parsed_id = _parse_uuid(chore_id)
        parsed_priority = _parse_optional_priority(priority)
        parsed_due_at = _parse_optional_datetime(due_at, field_name="due_at")
        recurrence_input = _parse_recurrence(recurrence)

        try:
            cmd = UpdateChoreCommand(
                title=title if title is not None else UNSET,
                description=(
                    None
                    if clear_description
                    else (description if description is not None else UNSET)
                ),
                priority=parsed_priority if parsed_priority is not None else UNSET,
                assignee=(
                    None if clear_assignee else (assignee if assignee is not None else UNSET)
                ),
                due_at=(
                    None
                    if clear_due_at
                    else (parsed_due_at if parsed_due_at is not None else UNSET)
                ),
                recurrence=(
                    recurrence_input.to_domain() if recurrence_input is not None else UNSET
                ),
            )
            async with service_scope() as service:
                updated = await service.update_chore(auth, parsed_id, cmd)
        except (ChoreDomainError, AlfheimError) as exc:
            raise ToolError(exc.message) from exc
        return ChoreResponse.from_domain(updated).model_dump(mode="json")

    @mcp.tool(
        name="chores_complete",
        description="Mark a chore completed, advancing its due date when recurring.",
    )
    async def chores_complete(
        chore_id: str,
        notes: str | None = None,
        completed_at: str | None = None,
    ) -> dict[str, Any]:
        auth = _require_auth()
        parsed_id = _parse_uuid(chore_id)
        parsed_completed_at = _parse_optional_datetime(completed_at, field_name="completed_at")
        try:
            cmd = CompleteChoreCommand(completed_at=parsed_completed_at, notes=notes)
            async with service_scope() as service:
                result = await service.complete_chore(auth, parsed_id, cmd)
        except (ChoreDomainError, AlfheimError) as exc:
            raise ToolError(exc.message) from exc

        payload = ChoreCompleteResponse(
            chore=ChoreResponse.from_domain(result.chore),
            completion=ChoreCompletionResponse.from_domain(result.completion),
        )
        return payload.model_dump(mode="json")

    @mcp.tool(
        name="chores_reopen",
        description="Reopen a completed or archived household chore.",
    )
    async def chores_reopen(chore_id: str) -> dict[str, Any]:
        auth = _require_auth()
        parsed_id = _parse_uuid(chore_id)
        try:
            async with service_scope() as service:
                reopened = await service.reopen_chore(auth, parsed_id)
        except (ChoreDomainError, AlfheimError) as exc:
            raise ToolError(exc.message) from exc
        return ChoreResponse.from_domain(reopened).model_dump(mode="json")

    @mcp.tool(
        name="chores_archive",
        description="Soft-archive a household chore while preserving its completion history.",
    )
    async def chores_archive(chore_id: str) -> dict[str, Any]:
        auth = _require_auth()
        parsed_id = _parse_uuid(chore_id)
        try:
            async with service_scope() as service:
                archived = await service.archive_chore(auth, parsed_id)
        except (ChoreDomainError, AlfheimError) as exc:
            raise ToolError(exc.message) from exc
        return ChoreResponse.from_domain(archived).model_dump(mode="json")

    @mcp.tool(
        name="chores_list_completions",
        description="List completion history entries for a household chore, newest first.",
    )
    async def chores_list_completions(
        chore_id: str,
        limit: int = DEFAULT_CHORE_LIST_LIMIT,
        offset: int = 0,
    ) -> dict[str, Any]:
        auth = _require_auth()
        parsed_id = _parse_uuid(chore_id)
        try:
            async with service_scope() as service:
                completions = await service.list_completions(
                    auth,
                    parsed_id,
                    limit=limit,
                    offset=offset,
                )
        except (ChoreDomainError, AlfheimError) as exc:
            raise ToolError(exc.message) from exc

        payload = ChoreCompletionListResponse(
            items=[ChoreCompletionResponse.from_domain(item) for item in completions],
            limit=limit,
            offset=offset,
        )
        return payload.model_dump(mode="json")
