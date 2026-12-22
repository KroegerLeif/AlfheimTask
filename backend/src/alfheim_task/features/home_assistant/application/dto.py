"""Application-layer command and query DTOs for Home Assistant automations."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

from alfheim_task.core.home_assistant import HomeAssistantDeliveryResult
from alfheim_task.features.chores.application.dto import UNSET, Unset
from alfheim_task.features.chores.domain.models import Chore, ChorePriority
from alfheim_task.features.home_assistant.domain.models import (
    AutomationRule,
    OutboundCallbackConfig,
    TriggerAction,
    WebhookEvent,
    WebhookEventOutcome,
)
from alfheim_task.features.home_assistant.domain.repository import DEFAULT_AUTOMATION_LIST_LIMIT

DryRunPrediction = Literal[
    "would_create",
    "would_reopen",
    "would_update",
    "would_noop",
    "would_skip",
]


@dataclass(frozen=True, slots=True)
class CreateRuleCommand:
    """Input command for creating a household Home Assistant automation rule."""

    external_key: str
    name: str
    default_title: str
    enabled: bool = True
    chore_id: UUID | None = None
    trigger_action: TriggerAction = TriggerAction.ENSURE_OPEN
    default_description: str | None = None
    default_priority: ChorePriority = ChorePriority.MEDIUM
    default_assignee: str | None = None
    default_due_offset_minutes: int | None = None
    callback: OutboundCallbackConfig | None = None


@dataclass(frozen=True, slots=True)
class UpdateRuleCommand:
    """Partial update payload where UNSET preserves stored rule attributes."""

    external_key: str | Unset = UNSET
    name: str | Unset = UNSET
    enabled: bool | Unset = UNSET
    chore_id: UUID | None | Unset = UNSET
    trigger_action: TriggerAction | Unset = UNSET
    default_title: str | Unset = UNSET
    default_description: str | None | Unset = UNSET
    default_priority: ChorePriority | Unset = UNSET
    default_assignee: str | None | Unset = UNSET
    default_due_offset_minutes: int | None | Unset = UNSET
    callback: OutboundCallbackConfig | Unset = UNSET


@dataclass(frozen=True, slots=True)
class ListRulesQuery:
    """Filter and pagination parameters for listing automation rules."""

    enabled: bool | None = None
    chore_id: UUID | None = None
    limit: int = DEFAULT_AUTOMATION_LIST_LIMIT
    offset: int = 0


@dataclass(frozen=True, slots=True)
class RuleListResult:
    """Paginated list result returned by HomeAssistantService.list_rules."""

    items: list[AutomationRule]
    total: int
    limit: int
    offset: int


@dataclass(frozen=True, slots=True)
class ListEventsQuery:
    """Filter and pagination parameters for listing inbound webhook events."""

    external_key: str | None = None
    outcome: WebhookEventOutcome | None = None
    limit: int = DEFAULT_AUTOMATION_LIST_LIMIT
    offset: int = 0


@dataclass(frozen=True, slots=True)
class EventListResult:
    """Paginated list result returned by HomeAssistantService.list_events."""

    items: list[WebhookEvent]
    total: int
    limit: int
    offset: int


@dataclass(frozen=True, slots=True)
class InboundTriggerCommand:
    """Normalized inbound Home Assistant webhook trigger payload."""

    external_key: str
    idempotency_key: str | None = None
    source: str | None = None
    household_slug: str | None = None
    title: str | None = None
    description: str | None = None
    priority: ChorePriority | None = None
    assignee: str | None = None
    due_at: datetime | None = None
    due_in_minutes: int | None = None
    update_if_open: bool = False
    allow_auto_create: bool = False


@dataclass(frozen=True, slots=True)
class InboundTriggerResult:
    """Result returned after idempotently processing an inbound HA webhook trigger."""

    event: WebhookEvent
    rule: AutomationRule | None
    chore: Chore | None
    deduplicated: bool


@dataclass(frozen=True, slots=True)
class RuleCallbackDispatchResult:
    """Outcome of dispatching a single rule's outbound Home Assistant callback."""

    rule_id: UUID
    external_key: str
    delivery: HomeAssistantDeliveryResult


@dataclass(frozen=True, slots=True)
class TestRuleCommand:
    """Options for dry-running or safely testing an automation rule."""

    dry_run: bool = True
    invoke_callback: bool = False
    title: str | None = None
    description: str | None = None
    priority: ChorePriority | None = None
    assignee: str | None = None
    due_at: datetime | None = None
    due_in_minutes: int | None = None
    update_if_open: bool = False


@dataclass(frozen=True, slots=True)
class TestRuleResult:
    """Diagnostic result of dry-running or executing a rule test."""

    dry_run: bool
    rule: AutomationRule
    predicted_action: DryRunPrediction
    chore: Chore | None
    trigger_result: InboundTriggerResult | None = None
    callback_result: HomeAssistantDeliveryResult | None = None
    detail: str | None = None


@dataclass(frozen=True, slots=True)
class UpdateHomeAssistantSettingsCommand:
    """Partial settings update where UNSET preserves existing overrides and None reverts to .env."""

    base_url: str | None | Unset = UNSET
    callback_enabled: bool | None | Unset = UNSET
    api_token: str | None | Unset = UNSET
    webhook_secret: str | None | Unset = UNSET
