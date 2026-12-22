"""Authenticated FastMCP tools delegating directly to HomeAssistantService."""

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
from alfheim_task.features.chores.application.dto import UNSET
from alfheim_task.features.chores.domain.errors import ChoreDomainError
from alfheim_task.features.chores.domain.models import ChorePriority
from alfheim_task.features.home_assistant.api.schemas import (
    AutomationRuleListResponse,
    AutomationRuleResponse,
    AutomationRuleTestResponse,
    OutboundCallbackInput,
    WebhookEventListResponse,
    WebhookEventResponse,
)
from alfheim_task.features.home_assistant.application.dto import (
    CreateRuleCommand,
    ListEventsQuery,
    ListRulesQuery,
    TestRuleCommand,
    UpdateRuleCommand,
)
from alfheim_task.features.home_assistant.application.service import HomeAssistantServiceScope
from alfheim_task.features.home_assistant.domain.errors import HomeAssistantDomainError
from alfheim_task.features.home_assistant.domain.models import (
    TriggerAction,
    WebhookEventOutcome,
)
from alfheim_task.features.home_assistant.domain.repository import DEFAULT_AUTOMATION_LIST_LIMIT


def _parse_uuid(raw_id: str, *, field_name: str) -> UUID:
    try:
        return UUID(raw_id)
    except ValueError as exc:
        raise ToolError(f"Invalid {field_name} UUID: {raw_id!r}") from exc


def _parse_optional_uuid(raw_id: str | None, *, field_name: str) -> UUID | None:
    if raw_id is None:
        return None
    return _parse_uuid(raw_id, field_name=field_name)


def _parse_optional_datetime(raw: str | None, *, field_name: str) -> datetime | None:
    if raw is None:
        return None
    try:
        return datetime.fromisoformat(raw)
    except ValueError as exc:
        raise ToolError(f"Invalid ISO-8601 datetime for {field_name}: {raw!r}") from exc


def _parse_optional_priority(raw: str | None) -> ChorePriority | None:
    if raw is None:
        return None
    try:
        return ChorePriority(raw)
    except ValueError as exc:
        allowed = ", ".join(item.value for item in ChorePriority)
        raise ToolError(f"Invalid priority {raw!r}; expected one of: {allowed}") from exc


def _parse_optional_trigger_action(raw: str | None) -> TriggerAction | None:
    if raw is None:
        return None
    try:
        return TriggerAction(raw)
    except ValueError as exc:
        allowed = ", ".join(item.value for item in TriggerAction)
        raise ToolError(f"Invalid trigger_action {raw!r}; expected one of: {allowed}") from exc


def _parse_optional_outcome(raw: str | None) -> WebhookEventOutcome | None:
    if raw is None:
        return None
    try:
        return WebhookEventOutcome(raw)
    except ValueError as exc:
        allowed = ", ".join(item.value for item in WebhookEventOutcome)
        raise ToolError(f"Invalid outcome {raw!r}; expected one of: {allowed}") from exc


def _parse_callback(raw: dict[str, Any] | None) -> OutboundCallbackInput | None:
    if raw is None:
        return None
    try:
        return OutboundCallbackInput.model_validate(raw)
    except ValidationError as exc:
        raise ToolError(f"Invalid callback specification: {exc}") from exc


def register_home_assistant_tools(
    mcp: FastMCP,
    *,
    settings: Settings,
    auth_resolver: AuthResolver,
    service_scope: HomeAssistantServiceScope,
    resolve_auth: Callable[[AuthResolver, Settings], AuthContext],
) -> None:
    """Register authenticated Home Assistant automation tools on the mounted FastMCP server."""

    def _require_auth() -> AuthContext:
        try:
            return resolve_auth(auth_resolver, settings)
        except AlfheimError as exc:
            raise ToolError(exc.message) from exc

    @mcp.tool(
        name="ha_rules_list",
        description="List household Home Assistant automation rules with optional filters.",
    )
    async def ha_rules_list(
        enabled: bool | None = None,
        chore_id: str | None = None,
        limit: int = DEFAULT_AUTOMATION_LIST_LIMIT,
        offset: int = 0,
    ) -> dict[str, Any]:
        auth = _require_auth()
        parsed_chore_id = _parse_optional_uuid(chore_id, field_name="chore_id")
        try:
            async with service_scope() as service:
                result = await service.list_rules(
                    auth,
                    ListRulesQuery(
                        enabled=enabled,
                        chore_id=parsed_chore_id,
                        limit=limit,
                        offset=offset,
                    ),
                )
        except (HomeAssistantDomainError, ChoreDomainError, AlfheimError) as exc:
            raise ToolError(exc.message) from exc

        payload = AutomationRuleListResponse(
            items=[AutomationRuleResponse.from_domain(item) for item in result.items],
            total=result.total,
            limit=result.limit,
            offset=result.offset,
        )
        return payload.model_dump(mode="json")

    @mcp.tool(
        name="ha_rules_get",
        description="Fetch a Home Assistant automation rule by rule_id UUID or external_key.",
    )
    async def ha_rules_get(
        rule_id: str | None = None,
        external_key: str | None = None,
    ) -> dict[str, Any]:
        auth = _require_auth()
        if (rule_id is None) == (external_key is None):
            raise ToolError("Specify exactly one of rule_id or external_key")
        try:
            async with service_scope() as service:
                if rule_id is not None:
                    rule = await service.get_rule(
                        auth,
                        _parse_uuid(rule_id, field_name="rule_id"),
                    )
                else:
                    assert external_key is not None
                    rule = await service.get_rule_by_external_key(auth, external_key)
        except (HomeAssistantDomainError, ChoreDomainError, AlfheimError) as exc:
            raise ToolError(exc.message) from exc
        return AutomationRuleResponse.from_domain(rule).model_dump(mode="json")

    @mcp.tool(
        name="ha_rules_create",
        description=(
            "Create a household Home Assistant automation rule mapping an external_key "
            "to a chore template and optional outbound callback."
        ),
    )
    async def ha_rules_create(
        external_key: str,
        name: str,
        default_title: str,
        enabled: bool = True,
        chore_id: str | None = None,
        trigger_action: str = TriggerAction.ENSURE_OPEN.value,
        default_description: str | None = None,
        default_priority: str = ChorePriority.MEDIUM.value,
        default_assignee: str | None = None,
        default_due_offset_minutes: int | None = None,
        callback: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        auth = _require_auth()
        parsed_chore_id = _parse_optional_uuid(chore_id, field_name="chore_id")
        parsed_action = _parse_optional_trigger_action(trigger_action)
        parsed_priority = _parse_optional_priority(default_priority)
        if parsed_action is None or parsed_priority is None:
            raise ToolError("trigger_action and default_priority must not be null")
        callback_input = _parse_callback(callback)
        try:
            cmd = CreateRuleCommand(
                external_key=external_key,
                name=name,
                default_title=default_title,
                enabled=enabled,
                chore_id=parsed_chore_id,
                trigger_action=parsed_action,
                default_description=default_description,
                default_priority=parsed_priority,
                default_assignee=default_assignee,
                default_due_offset_minutes=default_due_offset_minutes,
                callback=callback_input.to_domain() if callback_input is not None else None,
            )
            async with service_scope() as service:
                created = await service.create_rule(auth, cmd)
        except (HomeAssistantDomainError, ChoreDomainError, AlfheimError) as exc:
            raise ToolError(exc.message) from exc
        return AutomationRuleResponse.from_domain(created).model_dump(mode="json")

    @mcp.tool(
        name="ha_rules_update",
        description="Partially update an existing Home Assistant automation rule.",
    )
    async def ha_rules_update(
        rule_id: str,
        external_key: str | None = None,
        name: str | None = None,
        enabled: bool | None = None,
        chore_id: str | None = None,
        clear_chore_id: bool = False,
        trigger_action: str | None = None,
        default_title: str | None = None,
        default_description: str | None = None,
        clear_default_description: bool = False,
        default_priority: str | None = None,
        default_assignee: str | None = None,
        clear_default_assignee: bool = False,
        default_due_offset_minutes: int | None = None,
        clear_default_due_offset_minutes: bool = False,
        callback: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        auth = _require_auth()
        parsed_rule_id = _parse_uuid(rule_id, field_name="rule_id")
        parsed_chore_id = _parse_optional_uuid(chore_id, field_name="chore_id")
        parsed_action = _parse_optional_trigger_action(trigger_action)
        parsed_priority = _parse_optional_priority(default_priority)
        callback_input = _parse_callback(callback)

        try:
            cmd = UpdateRuleCommand(
                external_key=external_key if external_key is not None else UNSET,
                name=name if name is not None else UNSET,
                enabled=enabled if enabled is not None else UNSET,
                chore_id=(
                    None
                    if clear_chore_id
                    else (parsed_chore_id if parsed_chore_id is not None else UNSET)
                ),
                trigger_action=parsed_action if parsed_action is not None else UNSET,
                default_title=default_title if default_title is not None else UNSET,
                default_description=(
                    None
                    if clear_default_description
                    else (default_description if default_description is not None else UNSET)
                ),
                default_priority=parsed_priority if parsed_priority is not None else UNSET,
                default_assignee=(
                    None
                    if clear_default_assignee
                    else (default_assignee if default_assignee is not None else UNSET)
                ),
                default_due_offset_minutes=(
                    None
                    if clear_default_due_offset_minutes
                    else (
                        default_due_offset_minutes
                        if default_due_offset_minutes is not None
                        else UNSET
                    )
                ),
                callback=callback_input.to_domain() if callback_input is not None else UNSET,
            )
            async with service_scope() as service:
                updated = await service.update_rule(auth, parsed_rule_id, cmd)
        except (HomeAssistantDomainError, ChoreDomainError, AlfheimError) as exc:
            raise ToolError(exc.message) from exc
        return AutomationRuleResponse.from_domain(updated).model_dump(mode="json")

    @mcp.tool(
        name="ha_rules_delete",
        description="Delete a household Home Assistant automation rule (keeps its linked chore).",
    )
    async def ha_rules_delete(rule_id: str) -> dict[str, Any]:
        auth = _require_auth()
        parsed_rule_id = _parse_uuid(rule_id, field_name="rule_id")
        try:
            async with service_scope() as service:
                await service.delete_rule(auth, parsed_rule_id)
        except (HomeAssistantDomainError, ChoreDomainError, AlfheimError) as exc:
            raise ToolError(exc.message) from exc
        return {"deleted": True, "rule_id": str(parsed_rule_id)}

    @mcp.tool(
        name="ha_rules_test",
        description=(
            "Dry-run (default dry_run=true) or safely trigger a Home Assistant automation rule "
            "to inspect its predicted or executed chore action."
        ),
    )
    async def ha_rules_test(
        rule_id: str,
        dry_run: bool = True,
        invoke_callback: bool = False,
        title: str | None = None,
        description: str | None = None,
        priority: str | None = None,
        assignee: str | None = None,
        due_at: str | None = None,
        due_in_minutes: int | None = None,
        update_if_open: bool = False,
    ) -> dict[str, Any]:
        auth = _require_auth()
        parsed_rule_id = _parse_uuid(rule_id, field_name="rule_id")
        parsed_priority = _parse_optional_priority(priority)
        parsed_due_at = _parse_optional_datetime(due_at, field_name="due_at")
        try:
            cmd = TestRuleCommand(
                dry_run=dry_run,
                invoke_callback=invoke_callback,
                title=title,
                description=description,
                priority=parsed_priority,
                assignee=assignee,
                due_at=parsed_due_at,
                due_in_minutes=due_in_minutes,
                update_if_open=update_if_open,
            )
            async with service_scope() as service:
                result = await service.test_rule(auth, parsed_rule_id, cmd)
        except (HomeAssistantDomainError, ChoreDomainError, AlfheimError) as exc:
            raise ToolError(exc.message) from exc
        return AutomationRuleTestResponse.from_result(result).model_dump(mode="json")

    @mcp.tool(
        name="ha_events_list",
        description="List recent inbound Home Assistant webhook events and deduplication outcomes.",
    )
    async def ha_events_list(
        external_key: str | None = None,
        outcome: str | None = None,
        limit: int = DEFAULT_AUTOMATION_LIST_LIMIT,
        offset: int = 0,
    ) -> dict[str, Any]:
        auth = _require_auth()
        parsed_outcome = _parse_optional_outcome(outcome)
        try:
            async with service_scope() as service:
                result = await service.list_events(
                    auth,
                    ListEventsQuery(
                        external_key=external_key,
                        outcome=parsed_outcome,
                        limit=limit,
                        offset=offset,
                    ),
                )
        except (HomeAssistantDomainError, ChoreDomainError, AlfheimError) as exc:
            raise ToolError(exc.message) from exc

        payload = WebhookEventListResponse(
            items=[WebhookEventResponse.from_domain(item) for item in result.items],
            total=result.total,
            limit=result.limit,
            offset=result.offset,
        )
        return payload.model_dump(mode="json")
