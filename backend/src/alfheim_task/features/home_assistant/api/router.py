"""FastAPI routes for Home Assistant inbound webhooks and automation rule management."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status

from alfheim_task.core.auth import AuthContext, get_auth_context
from alfheim_task.features.home_assistant.api.dependencies import (
    get_home_assistant_service,
    translate_home_assistant_errors,
    verify_ha_webhook_auth,
)
from alfheim_task.features.home_assistant.api.schemas import (
    AutomationRuleCreateRequest,
    AutomationRuleListResponse,
    AutomationRuleResponse,
    AutomationRuleTestRequest,
    AutomationRuleTestResponse,
    AutomationRuleUpdateRequest,
    HomeAssistantSettingsResponse,
    HomeAssistantSettingsUpdateRequest,
    InboundTriggerRequest,
    InboundTriggerResponse,
    WebhookEventListResponse,
    WebhookEventResponse,
)
from alfheim_task.features.home_assistant.application.dto import (
    ListEventsQuery,
    ListRulesQuery,
)
from alfheim_task.features.home_assistant.application.service import HomeAssistantService
from alfheim_task.features.home_assistant.domain.models import WebhookEventOutcome
from alfheim_task.features.home_assistant.domain.repository import (
    DEFAULT_AUTOMATION_LIST_LIMIT,
    MAX_AUTOMATION_LIST_LIMIT,
)

router = APIRouter(prefix="/home-assistant", tags=["home-assistant"])

AuthDep = Annotated[AuthContext, Depends(get_auth_context)]
WebhookAuthDep = Annotated[AuthContext, Depends(verify_ha_webhook_auth)]
ServiceDep = Annotated[HomeAssistantService, Depends(get_home_assistant_service)]


@router.post("/webhooks/trigger", response_model=InboundTriggerResponse)
async def trigger_webhook(
    payload: InboundTriggerRequest,
    webhook_auth: WebhookAuthDep,
    service: ServiceDep,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> InboundTriggerResponse:
    """Idempotently process an inbound Home Assistant webhook trigger."""
    resolved_source = payload.source.strip() if payload.source and payload.source.strip() else None
    effective_auth = (
        AuthContext(
            household_slug=webhook_auth.household_slug,
            user_id=f"ha:{resolved_source}"[:100],
            auth_source="ha_webhook",
        )
        if resolved_source is not None
        else webhook_auth
    )
    with translate_home_assistant_errors():
        result = await service.process_inbound_trigger(
            effective_auth,
            payload.to_command(header_idempotency_key=idempotency_key),
        )
    return InboundTriggerResponse.from_result(result)


@router.get("/rules", response_model=AutomationRuleListResponse)
async def list_rules(
    auth: AuthDep,
    service: ServiceDep,
    enabled: Annotated[bool | None, Query()] = None,
    chore_id: Annotated[UUID | None, Query()] = None,
    limit: Annotated[
        int,
        Query(ge=1, le=MAX_AUTOMATION_LIST_LIMIT),
    ] = DEFAULT_AUTOMATION_LIST_LIMIT,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AutomationRuleListResponse:
    """List household Home Assistant automation rules."""
    with translate_home_assistant_errors():
        result = await service.list_rules(
            auth,
            ListRulesQuery(
                enabled=enabled,
                chore_id=chore_id,
                limit=limit,
                offset=offset,
            ),
        )
    return AutomationRuleListResponse(
        items=[AutomationRuleResponse.from_domain(item) for item in result.items],
        total=result.total,
        limit=result.limit,
        offset=result.offset,
    )


@router.post(
    "/rules",
    response_model=AutomationRuleResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_rule(
    payload: AutomationRuleCreateRequest,
    auth: AuthDep,
    service: ServiceDep,
) -> AutomationRuleResponse:
    """Create a household Home Assistant automation rule."""
    with translate_home_assistant_errors():
        created = await service.create_rule(auth, payload.to_command())
    return AutomationRuleResponse.from_domain(created)


@router.get("/rules/{rule_id}", response_model=AutomationRuleResponse)
async def get_rule(
    rule_id: UUID,
    auth: AuthDep,
    service: ServiceDep,
) -> AutomationRuleResponse:
    """Fetch a single household Home Assistant automation rule."""
    with translate_home_assistant_errors():
        rule = await service.get_rule(auth, rule_id)
    return AutomationRuleResponse.from_domain(rule)


@router.patch("/rules/{rule_id}", response_model=AutomationRuleResponse)
async def update_rule(
    rule_id: UUID,
    payload: AutomationRuleUpdateRequest,
    auth: AuthDep,
    service: ServiceDep,
) -> AutomationRuleResponse:
    """Partially update an existing household Home Assistant automation rule."""
    with translate_home_assistant_errors():
        updated = await service.update_rule(auth, rule_id, payload.to_command())
    return AutomationRuleResponse.from_domain(updated)


@router.delete("/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_rule(
    rule_id: UUID,
    auth: AuthDep,
    service: ServiceDep,
) -> Response:
    """Delete a household Home Assistant automation rule."""
    with translate_home_assistant_errors():
        await service.delete_rule(auth, rule_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/rules/{rule_id}/test", response_model=AutomationRuleTestResponse)
async def test_rule(
    rule_id: UUID,
    auth: AuthDep,
    service: ServiceDep,
    payload: AutomationRuleTestRequest | None = None,
) -> AutomationRuleTestResponse:
    """Dry-run (default) or safely test a household Home Assistant automation rule."""
    with translate_home_assistant_errors():
        result = await service.test_rule(
            auth,
            rule_id,
            payload.to_command() if payload is not None else None,
        )
    return AutomationRuleTestResponse.from_result(result)


@router.get("/events", response_model=WebhookEventListResponse)
async def list_events(
    auth: AuthDep,
    service: ServiceDep,
    external_key: Annotated[str | None, Query()] = None,
    outcome: Annotated[WebhookEventOutcome | None, Query()] = None,
    limit: Annotated[
        int,
        Query(ge=1, le=MAX_AUTOMATION_LIST_LIMIT),
    ] = DEFAULT_AUTOMATION_LIST_LIMIT,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> WebhookEventListResponse:
    """List recent inbound Home Assistant webhook events for the household."""
    with translate_home_assistant_errors():
        result = await service.list_events(
            auth,
            ListEventsQuery(
                external_key=external_key,
                outcome=outcome,
                limit=limit,
                offset=offset,
            ),
        )
    return WebhookEventListResponse(
        items=[WebhookEventResponse.from_domain(item) for item in result.items],
        total=result.total,
        limit=result.limit,
        offset=result.offset,
    )


@router.get("/settings", response_model=HomeAssistantSettingsResponse)
async def get_settings(
    request: Request,
    auth: AuthDep,
    service: ServiceDep,
) -> HomeAssistantSettingsResponse:
    """Return effective Home Assistant integration settings without exposing secret values."""
    with translate_home_assistant_errors():
        view = await service.get_integration_settings(auth)
    api_base_path = request.app.state.settings.api_base_path
    return HomeAssistantSettingsResponse.from_view(
        view,
        webhook_endpoint_path=f"{api_base_path}/home-assistant/webhooks/trigger",
    )


@router.patch("/settings", response_model=HomeAssistantSettingsResponse)
async def update_settings(
    payload: HomeAssistantSettingsUpdateRequest,
    request: Request,
    auth: AuthDep,
    service: ServiceDep,
) -> HomeAssistantSettingsResponse:
    """Update encrypted Home Assistant integration settings (null clears DB override to .env)."""
    with translate_home_assistant_errors():
        view = await service.update_integration_settings(auth, payload.to_command())
    api_base_path = request.app.state.settings.api_base_path
    return HomeAssistantSettingsResponse.from_view(
        view,
        webhook_endpoint_path=f"{api_base_path}/home-assistant/webhooks/trigger",
    )
