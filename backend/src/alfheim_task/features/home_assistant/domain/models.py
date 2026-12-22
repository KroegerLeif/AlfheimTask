"""Domain entities, value objects, and invariants for Home Assistant automations."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID, uuid4

from alfheim_task.core.home_assistant import validate_service_target, validate_webhook_id
from alfheim_task.features.chores.domain.errors import ChoreValidationError
from alfheim_task.features.chores.domain.models import (
    MAX_ASSIGNEE_LENGTH,
    ChorePriority,
    ensure_utc,
    normalize_optional_text,
    normalize_title,
)
from alfheim_task.features.home_assistant.domain.errors import AutomationValidationError

MAX_EXTERNAL_KEY_LENGTH = 128
MAX_RULE_NAME_LENGTH = 120
MAX_IDEMPOTENCY_KEY_LENGTH = 160
MAX_SOURCE_LENGTH = 100
MAX_WEBHOOK_ID_LENGTH = 128
MAX_SERVICE_SEGMENT_LENGTH = 64
MAX_BASE_URL_LENGTH = 512
MIN_WEBHOOK_SECRET_LENGTH = 16
MIN_API_TOKEN_LENGTH = 8

SettingSource = Literal["database", "env"]
SecretSource = Literal["database", "env", "none"]

_EXTERNAL_KEY_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._:-]{0,127}$")


class TriggerAction(StrEnum):
    """Behavior when an inbound Home Assistant trigger matches a rule."""

    ENSURE_OPEN = "ensure_open"
    REOPEN_ONLY = "reopen_only"


class CallbackType(StrEnum):
    """Supported outbound Home Assistant callback mechanisms."""

    NONE = "none"
    WEBHOOK = "webhook"
    SERVICE = "service"


class CallbackStatus(StrEnum):
    """Persisted status of the latest outbound callback attempt for a rule."""

    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"


class WebhookEventOutcome(StrEnum):
    """Lifecycle outcome recorded in the inbound webhook idempotency ledger."""

    PENDING = "pending"
    CREATED = "created"
    REOPENED = "reopened"
    UPDATED = "updated"
    NOOP = "noop"
    SKIPPED = "skipped"
    FAILED = "failed"


def normalize_external_key(value: str) -> str:
    """Normalize and validate an external Home Assistant trigger key."""
    normalized = value.strip().lower()
    if not normalized:
        raise AutomationValidationError("external_key must not be blank")
    if len(normalized) > MAX_EXTERNAL_KEY_LENGTH or not _EXTERNAL_KEY_PATTERN.match(normalized):
        raise AutomationValidationError(
            "external_key must start with an alphanumeric character and contain only "
            "lowercase letters, digits, '.', '_', ':', or '-' (max 128 chars)"
        )
    return normalized


def normalize_rule_name(value: str) -> str:
    """Trim and validate a human-readable automation rule name."""
    normalized = value.strip()
    if not normalized:
        raise AutomationValidationError("Rule name must not be blank")
    if len(normalized) > MAX_RULE_NAME_LENGTH:
        raise AutomationValidationError(
            f"Rule name must not exceed {MAX_RULE_NAME_LENGTH} characters"
        )
    return normalized


def normalize_idempotency_key(value: str | None) -> str | None:
    """Trim an optional webhook idempotency key, converting whitespace-only input to None."""
    if value is None:
        return None
    normalized = value.strip()
    if not normalized:
        return None
    if len(normalized) > MAX_IDEMPOTENCY_KEY_LENGTH:
        raise AutomationValidationError(
            f"idempotency_key must not exceed {MAX_IDEMPOTENCY_KEY_LENGTH} characters"
        )
    return normalized


def normalize_source(value: str | None) -> str:
    """Normalize an inbound trigger source identifier for audit trails."""
    if value is None:
        return "home-assistant"
    normalized = value.strip()
    if not normalized:
        return "home-assistant"
    if len(normalized) > MAX_SOURCE_LENGTH:
        raise AutomationValidationError(f"source must not exceed {MAX_SOURCE_LENGTH} characters")
    return normalized


def normalize_due_offset_minutes(value: int | None) -> int | None:
    """Validate an optional non-negative relative due offset in minutes."""
    if value is None:
        return None
    if value < 0:
        raise AutomationValidationError("default_due_offset_minutes must be >= 0")
    return value


def _normalize_chore_title(value: str) -> str:
    try:
        return normalize_title(value)
    except ChoreValidationError as exc:
        raise AutomationValidationError(exc.message) from exc


def _normalize_chore_text(
    value: str | None,
    *,
    field_name: str,
    max_length: int | None = None,
) -> str | None:
    try:
        return normalize_optional_text(value, field_name=field_name, max_length=max_length)
    except ChoreValidationError as exc:
        raise AutomationValidationError(exc.message) from exc


def _ensure_utc(value: datetime, *, field_name: str) -> datetime:
    try:
        return ensure_utc(value, field_name=field_name)
    except ChoreValidationError as exc:
        raise AutomationValidationError(exc.message) from exc


@dataclass(frozen=True, slots=True)
class OutboundCallbackConfig:
    """Validated outbound Home Assistant callback specification bound to HA_BASE_URL."""

    type: CallbackType = CallbackType.NONE
    webhook_id: str | None = None
    service_domain: str | None = None
    service_name: str | None = None
    payload: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        if self.payload is not None and not isinstance(self.payload, dict):
            raise AutomationValidationError("callback_payload must be a JSON object")

        if self.type is CallbackType.NONE:
            if any(
                item is not None
                for item in (self.webhook_id, self.service_domain, self.service_name)
            ):
                raise AutomationValidationError(
                    "callback target fields must be omitted when callback_type is 'none'"
                )
            return

        if self.type is CallbackType.WEBHOOK:
            if self.webhook_id is None:
                raise AutomationValidationError(
                    "callback_webhook_id is required when callback_type is 'webhook'"
                )
            if self.service_domain is not None or self.service_name is not None:
                raise AutomationValidationError(
                    "service fields cannot be set when callback_type is 'webhook'"
                )
            try:
                validate_webhook_id(self.webhook_id)
            except ValueError as exc:
                raise AutomationValidationError(str(exc)) from exc
            return

        if self.type is CallbackType.SERVICE:
            if self.service_domain is None or self.service_name is None:
                raise AutomationValidationError(
                    "callback_service_domain and callback_service_name are required "
                    "when callback_type is 'service'"
                )
            if self.webhook_id is not None:
                raise AutomationValidationError(
                    "callback_webhook_id cannot be set when callback_type is 'service'"
                )
            try:
                validate_service_target(self.service_domain, self.service_name)
            except ValueError as exc:
                raise AutomationValidationError(str(exc)) from exc

    @classmethod
    def create(
        cls,
        *,
        callback_type: CallbackType = CallbackType.NONE,
        webhook_id: str | None = None,
        service_domain: str | None = None,
        service_name: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> OutboundCallbackConfig:
        """Normalize and construct a validated OutboundCallbackConfig."""
        if callback_type is CallbackType.NONE:
            return cls(type=CallbackType.NONE, payload=None)

        if callback_type is CallbackType.WEBHOOK:
            if webhook_id is None:
                raise AutomationValidationError(
                    "callback_webhook_id is required when callback_type is 'webhook'"
                )
            try:
                normalized_id = validate_webhook_id(webhook_id)
            except ValueError as exc:
                raise AutomationValidationError(str(exc)) from exc
            return cls(
                type=CallbackType.WEBHOOK,
                webhook_id=normalized_id,
                payload=dict(payload) if payload is not None else None,
            )

        if service_domain is None or service_name is None:
            raise AutomationValidationError(
                "callback_service_domain and callback_service_name are required "
                "when callback_type is 'service'"
            )
        try:
            norm_domain, norm_service = validate_service_target(service_domain, service_name)
        except ValueError as exc:
            raise AutomationValidationError(str(exc)) from exc
        return cls(
            type=CallbackType.SERVICE,
            service_domain=norm_domain,
            service_name=norm_service,
            payload=dict(payload) if payload is not None else None,
        )

    @property
    def is_configured(self) -> bool:
        """Return True when this callback invokes a Home Assistant target."""
        return self.type is not CallbackType.NONE


@dataclass(slots=True)
class AutomationRule:
    """Household-scoped mapping from a Home Assistant external_key to a chore and callback."""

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
    callback: OutboundCallbackConfig
    last_triggered_at: datetime | None
    last_callback_at: datetime | None
    last_callback_status: CallbackStatus | None
    created_by: str
    created_at: datetime
    updated_at: datetime

    @classmethod
    def create(
        cls,
        *,
        household_slug: str,
        external_key: str,
        name: str,
        default_title: str,
        created_by: str,
        now: datetime,
        enabled: bool = True,
        chore_id: UUID | None = None,
        trigger_action: TriggerAction = TriggerAction.ENSURE_OPEN,
        default_description: str | None = None,
        default_priority: ChorePriority = ChorePriority.MEDIUM,
        default_assignee: str | None = None,
        default_due_offset_minutes: int | None = None,
        callback: OutboundCallbackConfig | None = None,
    ) -> AutomationRule:
        """Construct a validated AutomationRule entity."""
        now_utc = _ensure_utc(now, field_name="now")
        return cls(
            id=uuid4(),
            household_slug=household_slug,
            external_key=normalize_external_key(external_key),
            name=normalize_rule_name(name),
            enabled=enabled,
            chore_id=chore_id,
            trigger_action=trigger_action,
            default_title=_normalize_chore_title(default_title),
            default_description=_normalize_chore_text(
                default_description,
                field_name="default_description",
            ),
            default_priority=default_priority,
            default_assignee=_normalize_chore_text(
                default_assignee,
                field_name="default_assignee",
                max_length=MAX_ASSIGNEE_LENGTH,
            ),
            default_due_offset_minutes=normalize_due_offset_minutes(default_due_offset_minutes),
            callback=callback or OutboundCallbackConfig(),
            last_triggered_at=None,
            last_callback_at=None,
            last_callback_status=None,
            created_by=created_by,
            created_at=now_utc,
            updated_at=now_utc,
        )


@dataclass(slots=True)
class WebhookEvent:
    """Idempotency ledger and audit record for an inbound Home Assistant trigger."""

    id: UUID
    household_slug: str
    idempotency_key: str | None
    external_key: str
    rule_id: UUID | None
    chore_id: UUID | None
    source: str
    outcome: WebhookEventOutcome
    payload_hash: str
    detail: str | None
    received_at: datetime
    processed_at: datetime | None

    @classmethod
    def start(
        cls,
        *,
        household_slug: str,
        idempotency_key: str | None,
        external_key: str,
        source: str,
        payload_hash: str,
        received_at: datetime,
        rule_id: UUID | None = None,
    ) -> WebhookEvent:
        """Create a pending webhook event entry prior to invoking ChoreService."""
        received_utc = _ensure_utc(received_at, field_name="received_at")
        return cls(
            id=uuid4(),
            household_slug=household_slug,
            idempotency_key=normalize_idempotency_key(idempotency_key),
            external_key=normalize_external_key(external_key),
            rule_id=rule_id,
            chore_id=None,
            source=normalize_source(source),
            outcome=WebhookEventOutcome.PENDING,
            payload_hash=payload_hash,
            detail=None,
            received_at=received_utc,
            processed_at=None,
        )

    def finish(
        self,
        *,
        outcome: WebhookEventOutcome,
        processed_at: datetime,
        rule_id: UUID | None = None,
        chore_id: UUID | None = None,
        detail: str | None = None,
    ) -> None:
        """Transition a pending webhook event into its terminal audit outcome."""
        if outcome is WebhookEventOutcome.PENDING:
            raise AutomationValidationError("Finalized webhook event cannot remain pending")
        self.outcome = outcome
        self.processed_at = _ensure_utc(processed_at, field_name="processed_at")
        if rule_id is not None:
            self.rule_id = rule_id
        if chore_id is not None:
            self.chore_id = chore_id
        self.detail = detail


@dataclass(slots=True)
class StoredHomeAssistantSettings:
    """Household-scoped DB overrides for Home Assistant integration with encrypted secrets."""

    household_slug: str
    base_url: str | None
    callback_enabled: bool | None
    api_token_encrypted: str | None
    webhook_secret_encrypted: str | None
    updated_by: str
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class HomeAssistantSettingsView:
    """Non-secret effective view of household Home Assistant settings and override sources."""

    base_url: str
    base_url_source: SettingSource
    callback_enabled: bool
    callback_enabled_source: SettingSource
    api_token_configured: bool
    api_token_source: SecretSource
    webhook_secret_configured: bool
    webhook_secret_source: SecretSource
    encryption_available: bool
    updated_by: str | None
    updated_at: datetime | None


@dataclass(frozen=True, slots=True)
class EffectiveHomeAssistantRuntimeConfig:
    """Internal runtime-only resolved HA configuration; never serialize to API responses."""

    base_url: str
    callback_enabled: bool
    api_token: str
    webhook_secret: str
