"""Pydantic v2 request and response schemas for Home Assistant REST and MCP contracts."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from alfheim_task.core.home_assistant import CallbackDeliveryOutcome, HomeAssistantDeliveryResult
from alfheim_task.features.chores.api.schemas import ChoreResponse
from alfheim_task.features.chores.application.dto import UNSET
from alfheim_task.features.chores.domain.models import (
    MAX_ASSIGNEE_LENGTH,
    MAX_TITLE_LENGTH,
    ChorePriority,
)
from alfheim_task.features.home_assistant.application.dto import (
    CreateRuleCommand,
    DryRunPrediction,
    InboundTriggerCommand,
    InboundTriggerResult,
    TestRuleCommand,
    TestRuleResult,
    UpdateHomeAssistantSettingsCommand,
    UpdateRuleCommand,
)
from alfheim_task.features.home_assistant.domain.errors import AutomationValidationError
from alfheim_task.features.home_assistant.domain.models import (
    MAX_BASE_URL_LENGTH,
    MAX_EXTERNAL_KEY_LENGTH,
    MAX_IDEMPOTENCY_KEY_LENGTH,
    MAX_RULE_NAME_LENGTH,
    MAX_SERVICE_SEGMENT_LENGTH,
    MAX_SOURCE_LENGTH,
    MAX_WEBHOOK_ID_LENGTH,
    AutomationRule,
    CallbackStatus,
    CallbackType,
    HomeAssistantSettingsView,
    OutboundCallbackConfig,
    SecretSource,
    SettingSource,
    TriggerAction,
    WebhookEvent,
    WebhookEventOutcome,
)


class OutboundCallbackInput(BaseModel):
    """Input schema for configuring a rule's outbound Home Assistant callback."""

    model_config = ConfigDict(extra="forbid")

    type: CallbackType = CallbackType.NONE
    webhook_id: str | None = Field(default=None, max_length=MAX_WEBHOOK_ID_LENGTH)
    service_domain: str | None = Field(default=None, max_length=MAX_SERVICE_SEGMENT_LENGTH)
    service_name: str | None = Field(default=None, max_length=MAX_SERVICE_SEGMENT_LENGTH)
    payload: dict[str, Any] | None = None

    def to_domain(self) -> OutboundCallbackConfig:
        """Convert into a validated OutboundCallbackConfig value object."""
        return OutboundCallbackConfig.create(
            callback_type=self.type,
            webhook_id=self.webhook_id,
            service_domain=self.service_domain,
            service_name=self.service_name,
            payload=self.payload,
        )


class OutboundCallbackResponse(BaseModel):
    """Serialized outbound Home Assistant callback configuration."""

    type: CallbackType
    webhook_id: str | None
    service_domain: str | None
    service_name: str | None
    payload: dict[str, Any] | None

    @classmethod
    def from_domain(cls, callback: OutboundCallbackConfig) -> OutboundCallbackResponse:
        return cls(
            type=callback.type,
            webhook_id=callback.webhook_id,
            service_domain=callback.service_domain,
            service_name=callback.service_name,
            payload=dict(callback.payload) if callback.payload is not None else None,
        )


class AutomationRuleCreateRequest(BaseModel):
    """Request payload for creating a household Home Assistant automation rule."""

    model_config = ConfigDict(extra="forbid")

    external_key: str = Field(min_length=1, max_length=MAX_EXTERNAL_KEY_LENGTH)
    name: str = Field(min_length=1, max_length=MAX_RULE_NAME_LENGTH)
    default_title: str = Field(min_length=1, max_length=MAX_TITLE_LENGTH)
    enabled: bool = True
    chore_id: UUID | None = None
    trigger_action: TriggerAction = TriggerAction.ENSURE_OPEN
    default_description: str | None = None
    default_priority: ChorePriority = ChorePriority.MEDIUM
    default_assignee: str | None = Field(default=None, max_length=MAX_ASSIGNEE_LENGTH)
    default_due_offset_minutes: int | None = Field(default=None, ge=0)
    callback: OutboundCallbackInput | None = None

    def to_command(self) -> CreateRuleCommand:
        return CreateRuleCommand(
            external_key=self.external_key,
            name=self.name,
            default_title=self.default_title,
            enabled=self.enabled,
            chore_id=self.chore_id,
            trigger_action=self.trigger_action,
            default_description=self.default_description,
            default_priority=self.default_priority,
            default_assignee=self.default_assignee,
            default_due_offset_minutes=self.default_due_offset_minutes,
            callback=self.callback.to_domain() if self.callback is not None else None,
        )


class AutomationRuleUpdateRequest(BaseModel):
    """Partial PATCH payload distinguishing omitted fields from explicit nulls."""

    model_config = ConfigDict(extra="forbid")

    external_key: str | None = Field(default=None, min_length=1, max_length=MAX_EXTERNAL_KEY_LENGTH)
    name: str | None = Field(default=None, min_length=1, max_length=MAX_RULE_NAME_LENGTH)
    enabled: bool | None = None
    chore_id: UUID | None = None
    trigger_action: TriggerAction | None = None
    default_title: str | None = Field(default=None, min_length=1, max_length=MAX_TITLE_LENGTH)
    default_description: str | None = None
    default_priority: ChorePriority | None = None
    default_assignee: str | None = Field(default=None, max_length=MAX_ASSIGNEE_LENGTH)
    default_due_offset_minutes: int | None = Field(default=None, ge=0)
    callback: OutboundCallbackInput | None = None

    def to_command(self) -> UpdateRuleCommand:
        fields = self.model_fields_set
        if "external_key" in fields and self.external_key is None:
            raise AutomationValidationError("external_key must not be null")
        if "name" in fields and self.name is None:
            raise AutomationValidationError("name must not be null")
        if "enabled" in fields and self.enabled is None:
            raise AutomationValidationError("enabled must not be null")
        if "trigger_action" in fields and self.trigger_action is None:
            raise AutomationValidationError("trigger_action must not be null")
        if "default_title" in fields and self.default_title is None:
            raise AutomationValidationError("default_title must not be null")
        if "default_priority" in fields and self.default_priority is None:
            raise AutomationValidationError("default_priority must not be null")

        if "callback" in fields:
            callback_value = (
                self.callback.to_domain() if self.callback is not None else OutboundCallbackConfig()
            )
        else:
            callback_value = UNSET

        return UpdateRuleCommand(
            external_key=(
                self.external_key
                if "external_key" in fields and self.external_key is not None
                else UNSET
            ),
            name=self.name if "name" in fields and self.name is not None else UNSET,
            enabled=self.enabled if "enabled" in fields and self.enabled is not None else UNSET,
            chore_id=self.chore_id if "chore_id" in fields else UNSET,
            trigger_action=(
                self.trigger_action
                if "trigger_action" in fields and self.trigger_action is not None
                else UNSET
            ),
            default_title=(
                self.default_title
                if "default_title" in fields and self.default_title is not None
                else UNSET
            ),
            default_description=(
                self.default_description if "default_description" in fields else UNSET
            ),
            default_priority=(
                self.default_priority
                if "default_priority" in fields and self.default_priority is not None
                else UNSET
            ),
            default_assignee=self.default_assignee if "default_assignee" in fields else UNSET,
            default_due_offset_minutes=(
                self.default_due_offset_minutes if "default_due_offset_minutes" in fields else UNSET
            ),
            callback=callback_value,
        )


class AutomationRuleResponse(BaseModel):
    """Serialized household Home Assistant automation rule."""

    id: UUID
    household_slug: str
    external_key: str
    name: str
    enabled: bool
    chore_id: UUID | None
    trigger_action: TriggerAction
    default_title: str
    default_description: str | None
    default_priority: ChorePriority
    default_assignee: str | None
    default_due_offset_minutes: int | None
    callback: OutboundCallbackResponse
    last_triggered_at: datetime | None
    last_callback_at: datetime | None
    last_callback_status: CallbackStatus | None
    created_by: str
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_domain(cls, rule: AutomationRule) -> AutomationRuleResponse:
        return cls(
            id=rule.id,
            household_slug=rule.household_slug,
            external_key=rule.external_key,
            name=rule.name,
            enabled=rule.enabled,
            chore_id=rule.chore_id,
            trigger_action=rule.trigger_action,
            default_title=rule.default_title,
            default_description=rule.default_description,
            default_priority=rule.default_priority,
            default_assignee=rule.default_assignee,
            default_due_offset_minutes=rule.default_due_offset_minutes,
            callback=OutboundCallbackResponse.from_domain(rule.callback),
            last_triggered_at=rule.last_triggered_at,
            last_callback_at=rule.last_callback_at,
            last_callback_status=rule.last_callback_status,
            created_by=rule.created_by,
            created_at=rule.created_at,
            updated_at=rule.updated_at,
        )


class AutomationRuleListResponse(BaseModel):
    """Paginated list of household Home Assistant automation rules."""

    items: list[AutomationRuleResponse]
    total: int
    limit: int
    offset: int


class WebhookEventResponse(BaseModel):
    """Serialized inbound webhook idempotency/audit record."""

    id: UUID
    household_slug: str
    idempotency_key: str | None
    external_key: str
    rule_id: UUID | None
    chore_id: UUID | None
    source: str
    outcome: WebhookEventOutcome
    detail: str | None
    received_at: datetime
    processed_at: datetime | None

    @classmethod
    def from_domain(cls, event: WebhookEvent) -> WebhookEventResponse:
        return cls(
            id=event.id,
            household_slug=event.household_slug,
            idempotency_key=event.idempotency_key,
            external_key=event.external_key,
            rule_id=event.rule_id,
            chore_id=event.chore_id,
            source=event.source,
            outcome=event.outcome,
            detail=event.detail,
            received_at=event.received_at,
            processed_at=event.processed_at,
        )


class WebhookEventListResponse(BaseModel):
    """Paginated list of inbound Home Assistant webhook audit events."""

    items: list[WebhookEventResponse]
    total: int
    limit: int
    offset: int


class InboundTriggerRequest(BaseModel):
    """Inbound Home Assistant webhook payload."""

    model_config = ConfigDict(extra="forbid")

    external_key: str = Field(min_length=1, max_length=MAX_EXTERNAL_KEY_LENGTH)
    event_id: str | None = Field(default=None, max_length=MAX_IDEMPOTENCY_KEY_LENGTH)
    source: str | None = Field(default=None, max_length=MAX_SOURCE_LENGTH)
    household_slug: str | None = None
    title: str | None = Field(default=None, max_length=MAX_TITLE_LENGTH)
    description: str | None = None
    priority: ChorePriority | None = None
    assignee: str | None = Field(default=None, max_length=MAX_ASSIGNEE_LENGTH)
    due_at: datetime | None = None
    due_in_minutes: int | None = Field(default=None, ge=0)
    update_if_open: bool = False
    allow_auto_create: bool = False

    def to_command(self, *, header_idempotency_key: str | None = None) -> InboundTriggerCommand:
        resolved_key = (
            header_idempotency_key.strip()
            if header_idempotency_key is not None and header_idempotency_key.strip()
            else self.event_id
        )
        return InboundTriggerCommand(
            external_key=self.external_key,
            idempotency_key=resolved_key,
            source=self.source,
            household_slug=self.household_slug,
            title=self.title,
            description=self.description,
            priority=self.priority,
            assignee=self.assignee,
            due_at=self.due_at,
            due_in_minutes=self.due_in_minutes,
            update_if_open=self.update_if_open,
            allow_auto_create=self.allow_auto_create,
        )


class InboundTriggerResponse(BaseModel):
    """Response returned after processing an inbound Home Assistant trigger."""

    outcome: WebhookEventOutcome
    deduplicated: bool
    event: WebhookEventResponse
    rule_id: UUID | None
    chore: ChoreResponse | None

    @classmethod
    def from_result(cls, result: InboundTriggerResult) -> InboundTriggerResponse:
        return cls(
            outcome=result.event.outcome,
            deduplicated=result.deduplicated,
            event=WebhookEventResponse.from_domain(result.event),
            rule_id=result.rule.id if result.rule is not None else result.event.rule_id,
            chore=ChoreResponse.from_domain(result.chore) if result.chore is not None else None,
        )


class CallbackDeliveryResponse(BaseModel):
    """Serialized outbound Home Assistant callback delivery result."""

    delivered: bool
    outcome: CallbackDeliveryOutcome
    attempts: int
    status_code: int | None
    error: str | None

    @classmethod
    def from_domain(cls, delivery: HomeAssistantDeliveryResult) -> CallbackDeliveryResponse:
        return cls(
            delivered=delivery.delivered,
            outcome=delivery.outcome,
            attempts=delivery.attempts,
            status_code=delivery.status_code,
            error=delivery.error,
        )


class AutomationRuleTestRequest(BaseModel):
    """Request payload for dry-running or safely testing an automation rule."""

    model_config = ConfigDict(extra="forbid")

    dry_run: bool = True
    invoke_callback: bool = False
    title: str | None = Field(default=None, max_length=MAX_TITLE_LENGTH)
    description: str | None = None
    priority: ChorePriority | None = None
    assignee: str | None = Field(default=None, max_length=MAX_ASSIGNEE_LENGTH)
    due_at: datetime | None = None
    due_in_minutes: int | None = Field(default=None, ge=0)
    update_if_open: bool = False

    def to_command(self) -> TestRuleCommand:
        return TestRuleCommand(
            dry_run=self.dry_run,
            invoke_callback=self.invoke_callback,
            title=self.title,
            description=self.description,
            priority=self.priority,
            assignee=self.assignee,
            due_at=self.due_at,
            due_in_minutes=self.due_in_minutes,
            update_if_open=self.update_if_open,
        )


class AutomationRuleTestResponse(BaseModel):
    """Diagnostic response returned from testing an automation rule."""

    dry_run: bool
    predicted_action: DryRunPrediction
    rule: AutomationRuleResponse
    chore: ChoreResponse | None
    trigger_result: InboundTriggerResponse | None
    callback_result: CallbackDeliveryResponse | None
    detail: str | None

    @classmethod
    def from_result(cls, result: TestRuleResult) -> AutomationRuleTestResponse:
        return cls(
            dry_run=result.dry_run,
            predicted_action=result.predicted_action,
            rule=AutomationRuleResponse.from_domain(result.rule),
            chore=ChoreResponse.from_domain(result.chore) if result.chore is not None else None,
            trigger_result=(
                InboundTriggerResponse.from_result(result.trigger_result)
                if result.trigger_result is not None
                else None
            ),
            callback_result=(
                CallbackDeliveryResponse.from_domain(result.callback_result)
                if result.callback_result is not None
                else None
            ),
            detail=result.detail,
        )


class HomeAssistantSettingsResponse(BaseModel):
    """Non-secret effective Home Assistant settings and override sources."""

    base_url: str
    base_url_source: SettingSource
    callback_enabled: bool
    callback_enabled_source: SettingSource
    api_token_configured: bool
    api_token_source: SecretSource
    webhook_secret_configured: bool
    webhook_secret_source: SecretSource
    encryption_available: bool
    webhook_endpoint_path: str
    updated_by: str | None
    updated_at: datetime | None

    @classmethod
    def from_view(
        cls,
        view: HomeAssistantSettingsView,
        *,
        webhook_endpoint_path: str,
    ) -> HomeAssistantSettingsResponse:
        return cls(
            base_url=view.base_url,
            base_url_source=view.base_url_source,
            callback_enabled=view.callback_enabled,
            callback_enabled_source=view.callback_enabled_source,
            api_token_configured=view.api_token_configured,
            api_token_source=view.api_token_source,
            webhook_secret_configured=view.webhook_secret_configured,
            webhook_secret_source=view.webhook_secret_source,
            encryption_available=view.encryption_available,
            webhook_endpoint_path=webhook_endpoint_path,
            updated_by=view.updated_by,
            updated_at=view.updated_at,
        )


class HomeAssistantSettingsUpdateRequest(BaseModel):
    """Write-only partial update payload for Home Assistant settings (null reverts to .env)."""

    model_config = ConfigDict(extra="forbid")

    base_url: str | None = Field(default=None, max_length=MAX_BASE_URL_LENGTH)
    callback_enabled: bool | None = None
    api_token: str | None = Field(default=None, max_length=2048)
    webhook_secret: str | None = Field(default=None, max_length=512)

    def to_command(self) -> UpdateHomeAssistantSettingsCommand:
        fields = self.model_fields_set
        return UpdateHomeAssistantSettingsCommand(
            base_url=self.base_url if "base_url" in fields else UNSET,
            callback_enabled=self.callback_enabled if "callback_enabled" in fields else UNSET,
            api_token=self.api_token if "api_token" in fields else UNSET,
            webhook_secret=self.webhook_secret if "webhook_secret" in fields else UNSET,
        )
