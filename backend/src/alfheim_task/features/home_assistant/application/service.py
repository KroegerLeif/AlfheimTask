"""Shared application service and non-blocking callback dispatcher for Home Assistant."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from collections.abc import AsyncGenerator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from opentelemetry import metrics, trace
from opentelemetry.metrics import MeterProvider
from opentelemetry.trace import TracerProvider

from alfheim_task.core.auth import AuthContext
from alfheim_task.core.crypto import (
    EncryptionNotConfiguredError,
    SecretCipher,
    SecretDecryptionError,
)
from alfheim_task.core.database import DatabaseLifecycle, DatabaseManager
from alfheim_task.core.errors import DatabaseUnavailableError
from alfheim_task.core.home_assistant import (
    HomeAssistantClient,
    HomeAssistantDeliveryResult,
    validate_ha_base_url,
)
from alfheim_task.features.chores.application.dto import (
    UNSET,
    CompleteChoreResult,
    CreateChoreCommand,
    UpdateChoreCommand,
)
from alfheim_task.features.chores.application.service import (
    ChoreCompletedHook,
    ChoreService,
    Clock,
)
from alfheim_task.features.chores.domain.errors import ChoreNotFoundError, ChoreValidationError
from alfheim_task.features.chores.domain.models import (
    MAX_ASSIGNEE_LENGTH,
    Chore,
    ChorePriority,
    ChoreStatus,
    ensure_utc,
    normalize_optional_text,
    normalize_title,
)
from alfheim_task.features.chores.infrastructure.repository import SqlAlchemyChoreRepository
from alfheim_task.features.home_assistant.application.dto import (
    CreateRuleCommand,
    DryRunPrediction,
    EventListResult,
    InboundTriggerCommand,
    InboundTriggerResult,
    ListEventsQuery,
    ListRulesQuery,
    RuleCallbackDispatchResult,
    RuleListResult,
    TestRuleCommand,
    TestRuleResult,
    UpdateHomeAssistantSettingsCommand,
    UpdateRuleCommand,
)
from alfheim_task.features.home_assistant.domain.errors import (
    AutomationRuleConflictError,
    AutomationRuleNotFoundError,
    AutomationValidationError,
    IntegrationDecryptionError,
    IntegrationEncryptionUnavailableError,
    WebhookHouseholdMismatchError,
    WebhookIdempotencyConflictError,
)
from alfheim_task.features.home_assistant.domain.models import (
    MIN_API_TOKEN_LENGTH,
    MIN_WEBHOOK_SECRET_LENGTH,
    AutomationRule,
    CallbackStatus,
    CallbackType,
    EffectiveHomeAssistantRuntimeConfig,
    HomeAssistantSettingsView,
    OutboundCallbackConfig,
    SecretSource,
    SettingSource,
    StoredHomeAssistantSettings,
    TriggerAction,
    WebhookEvent,
    WebhookEventOutcome,
    normalize_due_offset_minutes,
    normalize_external_key,
    normalize_idempotency_key,
    normalize_rule_name,
    normalize_source,
)
from alfheim_task.features.home_assistant.domain.repository import (
    MAX_AUTOMATION_LIST_LIMIT,
    AutomationRepository,
    EventListFilter,
    RuleListFilter,
)
from alfheim_task.features.home_assistant.infrastructure.repository import (
    SqlAlchemyAutomationRepository,
)

logger = logging.getLogger(__name__)

type HomeAssistantServiceScope = Callable[[], AbstractAsyncContextManager[HomeAssistantService]]


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _validate_pagination(*, limit: int, offset: int) -> None:
    if limit < 1 or limit > MAX_AUTOMATION_LIST_LIMIT:
        raise AutomationValidationError(f"limit must be between 1 and {MAX_AUTOMATION_LIST_LIMIT}")
    if offset < 0:
        raise AutomationValidationError("offset must be greater than or equal to 0")


def _compute_payload_hash(cmd: InboundTriggerCommand, *, normalized_key: str) -> str:
    canonical = {
        "external_key": normalized_key,
        "title": cmd.title.strip() if cmd.title is not None else None,
        "description": cmd.description.strip() if cmd.description is not None else None,
        "priority": cmd.priority.value if cmd.priority is not None else None,
        "assignee": cmd.assignee.strip() if cmd.assignee is not None else None,
        "due_at": cmd.due_at.astimezone(UTC).isoformat()
        if cmd.due_at is not None and cmd.due_at.tzinfo is not None
        else (cmd.due_at.isoformat() if cmd.due_at is not None else None),
        "due_in_minutes": cmd.due_in_minutes,
        "update_if_open": cmd.update_if_open,
        "allow_auto_create": cmd.allow_auto_create,
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _resolve_due_at(
    *,
    now: datetime,
    explicit_due_at: datetime | None,
    due_in_minutes: int | None,
    default_due_offset_minutes: int | None,
) -> datetime | None:
    if explicit_due_at is not None and due_in_minutes is not None:
        raise AutomationValidationError("Specify either due_at or due_in_minutes, not both")
    if explicit_due_at is not None:
        try:
            return ensure_utc(explicit_due_at, field_name="due_at")
        except ChoreValidationError as exc:
            raise AutomationValidationError(exc.message) from exc
    if due_in_minutes is not None:
        if due_in_minutes < 0:
            raise AutomationValidationError("due_in_minutes must be >= 0")
        return now + timedelta(minutes=due_in_minutes)
    if default_due_offset_minutes is not None:
        return now + timedelta(minutes=default_due_offset_minutes)
    return None


def _build_completion_callback_payload(
    *,
    rule: AutomationRule,
    completion_result: CompleteChoreResult,
    is_test: bool = False,
) -> dict[str, Any]:
    chore = completion_result.chore
    completion = completion_result.completion
    payload: dict[str, Any] = {}
    if rule.callback.payload:
        payload.update(rule.callback.payload)
    payload.update(
        {
            "event": "chore_completed_test" if is_test else "chore_completed",
            "household_slug": chore.household_slug,
            "rule_id": str(rule.id),
            "external_key": rule.external_key,
            "chore_id": str(chore.id),
            "chore_title": chore.title,
            "chore_status": chore.status.value,
            "completion_id": str(completion.id),
            "completed_by": completion.completed_by,
            "completed_at": completion.completed_at.isoformat(),
            "next_due_at": completion.next_due_at.isoformat()
            if completion.next_due_at is not None
            else None,
            "notes": completion.notes,
        }
    )
    return payload


def _build_test_callback_payload(
    *,
    rule: AutomationRule,
    chore: Chore | None,
    actor: str,
    now: datetime,
) -> dict[str, Any]:
    payload: dict[str, Any] = {}
    if rule.callback.payload:
        payload.update(rule.callback.payload)
    payload.update(
        {
            "event": "rule_test",
            "household_slug": rule.household_slug,
            "rule_id": str(rule.id),
            "external_key": rule.external_key,
            "chore_id": str(chore.id) if chore is not None else None,
            "chore_title": chore.title if chore is not None else rule.default_title,
            "triggered_by": actor,
            "triggered_at": now.isoformat(),
        }
    )
    return payload


class HomeAssistantService:
    """Use-case orchestration for HA rules, idempotent webhooks, and outbound callbacks."""

    def __init__(
        self,
        repository: AutomationRepository,
        chore_service: ChoreService,
        *,
        ha_client: HomeAssistantClient | None = None,
        callback_enabled: bool = False,
        allow_auto_create_rules: bool = False,
        env_base_url: str = "http://homeassistant.local:8123",
        env_api_token: str = "",
        env_webhook_secret: str = "",
        allowed_hosts: tuple[str, ...] = (),
        secret_cipher: SecretCipher | None = None,
        clock: Clock | None = None,
        tracer_provider: TracerProvider | None = None,
        meter_provider: MeterProvider | None = None,
    ) -> None:
        self._repository = repository
        self._chore_service = chore_service
        self._ha_client = ha_client
        self._callback_enabled = callback_enabled
        self._allow_auto_create_rules = allow_auto_create_rules
        self._env_base_url = env_base_url.strip().rstrip("/")
        self._env_api_token = env_api_token.strip()
        self._env_webhook_secret = env_webhook_secret.strip()
        self._allowed_hosts = allowed_hosts
        self._secret_cipher = secret_cipher
        self._clock = clock or _utc_now
        self._tracer = (
            tracer_provider.get_tracer("alfheim_task.home_assistant")
            if tracer_provider is not None
            else trace.get_tracer("alfheim_task.home_assistant")
        )
        meter = (
            meter_provider.get_meter("alfheim_task.home_assistant")
            if meter_provider is not None
            else metrics.get_meter("alfheim_task.home_assistant")
        )
        self._webhook_counter = meter.create_counter(
            "alfheim_ha_webhooks_total",
            description="Total inbound Home Assistant webhook triggers by outcome.",
        )

    def _now(self) -> datetime:
        return ensure_utc(self._clock(), field_name="clock")

    def _secret_aad(self, household_slug: str, field_name: str) -> str:
        return f"{household_slug}:{field_name}"

    def _encrypt_secret(self, plaintext: str, *, household_slug: str, field_name: str) -> str:
        if self._secret_cipher is None or not self._secret_cipher.is_configured:
            raise IntegrationEncryptionUnavailableError(
                "APP_ENCRYPTION_KEY must be configured on the server before saving secrets"
            )
        try:
            return self._secret_cipher.encrypt(
                plaintext,
                aad=self._secret_aad(household_slug, field_name),
            )
        except EncryptionNotConfiguredError as exc:
            raise IntegrationEncryptionUnavailableError(str(exc)) from exc

    def _decrypt_secret(self, ciphertext: str, *, household_slug: str, field_name: str) -> str:
        if self._secret_cipher is None or not self._secret_cipher.is_configured:
            raise IntegrationEncryptionUnavailableError(
                "APP_ENCRYPTION_KEY is required to decrypt stored Home Assistant secrets"
            )
        try:
            return self._secret_cipher.decrypt(
                ciphertext,
                aad=self._secret_aad(household_slug, field_name),
            )
        except EncryptionNotConfiguredError as exc:
            raise IntegrationEncryptionUnavailableError(str(exc)) from exc
        except SecretDecryptionError as exc:
            raise IntegrationDecryptionError(
                f"Failed to decrypt stored Home Assistant {field_name}; verify APP_ENCRYPTION_KEY"
            ) from exc

    def _build_settings_view(
        self,
        stored: StoredHomeAssistantSettings | None,
    ) -> HomeAssistantSettingsView:
        if stored is not None and stored.base_url is not None:
            effective_base_url = stored.base_url
            base_url_source: SettingSource = "database"
        else:
            effective_base_url = self._env_base_url
            base_url_source = "env"

        if stored is not None and stored.callback_enabled is not None:
            effective_callback_enabled = stored.callback_enabled
            callback_source: SettingSource = "database"
        else:
            effective_callback_enabled = self._callback_enabled
            callback_source = "env"

        if stored is not None and stored.api_token_encrypted is not None:
            api_token_configured = True
            api_token_source: SecretSource = "database"
        elif self._env_api_token:
            api_token_configured = True
            api_token_source = "env"
        else:
            api_token_configured = False
            api_token_source = "none"

        if stored is not None and stored.webhook_secret_encrypted is not None:
            webhook_secret_configured = True
            webhook_secret_source: SecretSource = "database"
        elif self._env_webhook_secret:
            webhook_secret_configured = True
            webhook_secret_source = "env"
        else:
            webhook_secret_configured = False
            webhook_secret_source = "none"

        return HomeAssistantSettingsView(
            base_url=effective_base_url,
            base_url_source=base_url_source,
            callback_enabled=effective_callback_enabled,
            callback_enabled_source=callback_source,
            api_token_configured=api_token_configured,
            api_token_source=api_token_source,
            webhook_secret_configured=webhook_secret_configured,
            webhook_secret_source=webhook_secret_source,
            encryption_available=bool(
                self._secret_cipher is not None and self._secret_cipher.is_configured
            ),
            updated_by=stored.updated_by if stored is not None else None,
            updated_at=stored.updated_at if stored is not None else None,
        )

    async def get_integration_settings(self, auth: AuthContext) -> HomeAssistantSettingsView:
        """Return effective Home Assistant settings and sources without exposing secrets."""
        stored = await self._repository.get_settings(auth.household_slug)
        return self._build_settings_view(stored)

    async def update_integration_settings(
        self,
        auth: AuthContext,
        cmd: UpdateHomeAssistantSettingsCommand,
    ) -> HomeAssistantSettingsView:
        """Validate, encrypt secrets at rest, and persist DB-over-.env HA settings overrides."""
        existing = await self._repository.get_settings(auth.household_slug)
        next_base_url = existing.base_url if existing is not None else None
        next_callback_enabled = existing.callback_enabled if existing is not None else None
        next_api_token_enc = existing.api_token_encrypted if existing is not None else None
        next_webhook_secret_enc = (
            existing.webhook_secret_encrypted if existing is not None else None
        )

        if cmd.base_url is not UNSET:
            if cmd.base_url is None:
                next_base_url = None
            else:
                try:
                    next_base_url = validate_ha_base_url(
                        cmd.base_url,
                        allowed_hosts=self._allowed_hosts,
                    )
                except ValueError as exc:
                    raise AutomationValidationError(str(exc)) from exc

        if cmd.callback_enabled is not UNSET:
            next_callback_enabled = cmd.callback_enabled

        if cmd.api_token is not UNSET:
            if cmd.api_token is None:
                next_api_token_enc = None
            else:
                candidate = cmd.api_token.strip()
                if not candidate or candidate.lower() == "change-me":
                    raise AutomationValidationError(
                        "api_token must not be blank or the placeholder 'change-me'"
                    )
                if len(candidate) < MIN_API_TOKEN_LENGTH:
                    raise AutomationValidationError(
                        f"api_token must be at least {MIN_API_TOKEN_LENGTH} characters"
                    )
                next_api_token_enc = self._encrypt_secret(
                    candidate,
                    household_slug=auth.household_slug,
                    field_name="api_token",
                )

        if cmd.webhook_secret is not UNSET:
            if cmd.webhook_secret is None:
                next_webhook_secret_enc = None
            else:
                candidate = cmd.webhook_secret.strip()
                if not candidate or candidate.lower() == "change-me":
                    raise AutomationValidationError(
                        "webhook_secret must not be blank or the placeholder 'change-me'"
                    )
                if len(candidate) < MIN_WEBHOOK_SECRET_LENGTH:
                    raise AutomationValidationError(
                        f"webhook_secret must be at least {MIN_WEBHOOK_SECRET_LENGTH} characters"
                    )
                next_webhook_secret_enc = self._encrypt_secret(
                    candidate,
                    household_slug=auth.household_slug,
                    field_name="webhook_secret",
                )

        updated = StoredHomeAssistantSettings(
            household_slug=auth.household_slug,
            base_url=next_base_url,
            callback_enabled=next_callback_enabled,
            api_token_encrypted=next_api_token_enc,
            webhook_secret_encrypted=next_webhook_secret_enc,
            updated_by=auth.user_id,
            updated_at=self._now(),
        )
        persisted = await self._repository.upsert_settings(updated)
        logger.info(
            "Updated Home Assistant integration settings for household=%s by=%s",
            auth.household_slug,
            auth.user_id,
        )
        return self._build_settings_view(persisted)

    async def resolve_webhook_secret(
        self,
        household_slug: str,
        *,
        fallback_secret: str | None = None,
    ) -> str:
        """Resolve effective inbound webhook secret using DB-over-.env precedence."""
        stored = await self._repository.get_settings(household_slug)
        if stored is not None and stored.webhook_secret_encrypted is not None:
            return self._decrypt_secret(
                stored.webhook_secret_encrypted,
                household_slug=household_slug,
                field_name="webhook_secret",
            )
        if fallback_secret is not None:
            return fallback_secret.strip()
        return self._env_webhook_secret

    async def resolve_runtime_config(
        self,
        household_slug: str,
        *,
        include_webhook_secret: bool = False,
    ) -> EffectiveHomeAssistantRuntimeConfig:
        """Resolve effective runtime HA settings using DB-over-.env precedence."""
        stored = await self._repository.get_settings(household_slug)
        effective_base_url = (
            stored.base_url
            if stored is not None and stored.base_url is not None
            else self._env_base_url
        )
        effective_callback_enabled = (
            stored.callback_enabled
            if stored is not None and stored.callback_enabled is not None
            else self._callback_enabled
        )
        effective_api_token = (
            self._decrypt_secret(
                stored.api_token_encrypted,
                household_slug=household_slug,
                field_name="api_token",
            )
            if stored is not None and stored.api_token_encrypted is not None
            else self._env_api_token
        )
        effective_webhook_secret = ""
        if include_webhook_secret:
            effective_webhook_secret = (
                self._decrypt_secret(
                    stored.webhook_secret_encrypted,
                    household_slug=household_slug,
                    field_name="webhook_secret",
                )
                if stored is not None and stored.webhook_secret_encrypted is not None
                else self._env_webhook_secret
            )
        return EffectiveHomeAssistantRuntimeConfig(
            base_url=effective_base_url,
            callback_enabled=effective_callback_enabled,
            api_token=effective_api_token,
            webhook_secret=effective_webhook_secret,
        )

    async def create_rule(self, auth: AuthContext, cmd: CreateRuleCommand) -> AutomationRule:
        """Create a household automation rule, verifying linked chore ownership via ChoreService."""
        if cmd.chore_id is not None:
            await self._chore_service.get_chore(auth, cmd.chore_id)

        rule = AutomationRule.create(
            household_slug=auth.household_slug,
            external_key=cmd.external_key,
            name=cmd.name,
            default_title=cmd.default_title,
            enabled=cmd.enabled,
            chore_id=cmd.chore_id,
            trigger_action=cmd.trigger_action,
            default_description=cmd.default_description,
            default_priority=cmd.default_priority,
            default_assignee=cmd.default_assignee,
            default_due_offset_minutes=cmd.default_due_offset_minutes,
            callback=cmd.callback,
            created_by=auth.user_id,
            now=self._now(),
        )
        created = await self._repository.create_rule(rule)
        logger.info(
            "Created HA automation rule %s external_key=%s household=%s",
            created.id,
            created.external_key,
            auth.household_slug,
        )
        return created

    async def get_rule(self, auth: AuthContext, rule_id: UUID) -> AutomationRule:
        """Fetch a single automation rule owned by the caller's household."""
        rule = await self._repository.get_rule_by_id(auth.household_slug, rule_id)
        if rule is None:
            raise AutomationRuleNotFoundError(f"Automation rule {rule_id} was not found")
        return rule

    async def get_rule_by_external_key(
        self,
        auth: AuthContext,
        external_key: str,
    ) -> AutomationRule:
        """Fetch a single automation rule by external_key within the caller's household."""
        normalized_key = normalize_external_key(external_key)
        rule = await self._repository.get_rule_by_external_key(
            auth.household_slug,
            normalized_key,
        )
        if rule is None:
            raise AutomationRuleNotFoundError(
                f"No automation rule registered for external_key {normalized_key!r}"
            )
        return rule

    async def list_rules(
        self,
        auth: AuthContext,
        query: ListRulesQuery | None = None,
    ) -> RuleListResult:
        """List household automation rules with optional filters and pagination."""
        resolved = query or ListRulesQuery()
        _validate_pagination(limit=resolved.limit, offset=resolved.offset)
        filters = RuleListFilter(
            enabled=resolved.enabled,
            chore_id=resolved.chore_id,
            limit=resolved.limit,
            offset=resolved.offset,
        )
        items, total = await self._repository.list_rules(auth.household_slug, filters)
        return RuleListResult(
            items=items,
            total=total,
            limit=resolved.limit,
            offset=resolved.offset,
        )

    async def update_rule(
        self,
        auth: AuthContext,
        rule_id: UUID,
        cmd: UpdateRuleCommand,
    ) -> AutomationRule:
        """Partially update an existing household automation rule."""
        rule = await self.get_rule(auth, rule_id)

        if cmd.external_key is not UNSET:
            rule.external_key = normalize_external_key(cmd.external_key)
        if cmd.name is not UNSET:
            rule.name = normalize_rule_name(cmd.name)
        if cmd.enabled is not UNSET:
            rule.enabled = cmd.enabled
        if cmd.chore_id is not UNSET:
            if cmd.chore_id is not None:
                await self._chore_service.get_chore(auth, cmd.chore_id)
            rule.chore_id = cmd.chore_id
        if cmd.trigger_action is not UNSET:
            rule.trigger_action = cmd.trigger_action
        if cmd.default_title is not UNSET:
            try:
                rule.default_title = normalize_title(cmd.default_title)
            except ChoreValidationError as exc:
                raise AutomationValidationError(exc.message) from exc
        if cmd.default_description is not UNSET:
            try:
                rule.default_description = normalize_optional_text(
                    cmd.default_description,
                    field_name="default_description",
                )
            except ChoreValidationError as exc:
                raise AutomationValidationError(exc.message) from exc
        if cmd.default_priority is not UNSET:
            rule.default_priority = cmd.default_priority
        if cmd.default_assignee is not UNSET:
            try:
                rule.default_assignee = normalize_optional_text(
                    cmd.default_assignee,
                    field_name="default_assignee",
                    max_length=MAX_ASSIGNEE_LENGTH,
                )
            except ChoreValidationError as exc:
                raise AutomationValidationError(exc.message) from exc
        if cmd.default_due_offset_minutes is not UNSET:
            rule.default_due_offset_minutes = normalize_due_offset_minutes(
                cmd.default_due_offset_minutes
            )
        if cmd.callback is not UNSET:
            rule.callback = cmd.callback

        rule.updated_at = self._now()
        return await self._repository.update_rule(rule)

    async def delete_rule(self, auth: AuthContext, rule_id: UUID) -> None:
        """Delete a household automation rule while preserving its linked chore and audit log."""
        deleted = await self._repository.delete_rule(auth.household_slug, rule_id)
        if not deleted:
            raise AutomationRuleNotFoundError(f"Automation rule {rule_id} was not found")

    async def list_events(
        self,
        auth: AuthContext,
        query: ListEventsQuery | None = None,
    ) -> EventListResult:
        """List recent inbound Home Assistant webhook events for the household."""
        resolved = query or ListEventsQuery()
        _validate_pagination(limit=resolved.limit, offset=resolved.offset)
        normalized_key = (
            normalize_external_key(resolved.external_key)
            if resolved.external_key is not None
            else None
        )
        filters = EventListFilter(
            external_key=normalized_key,
            outcome=resolved.outcome,
            limit=resolved.limit,
            offset=resolved.offset,
        )
        items, total = await self._repository.list_events(auth.household_slug, filters)
        return EventListResult(
            items=items,
            total=total,
            limit=resolved.limit,
            offset=resolved.offset,
        )

    async def process_inbound_trigger(
        self,
        auth: AuthContext,
        cmd: InboundTriggerCommand,
    ) -> InboundTriggerResult:
        """Process an inbound HA trigger idempotently via ChoreService."""
        with self._tracer.start_as_current_span("ha.rule.trigger") as span:
            span.set_attribute("alfheim.household.slug", auth.household_slug)

            if (
                cmd.household_slug is not None
                and cmd.household_slug.strip().lower() != auth.household_slug
            ):
                self._webhook_counter.add(1, attributes={"outcome": "rejected"})
                raise WebhookHouseholdMismatchError(
                    "Inbound webhook household_slug does not match this deployment's household"
                )

            normalized_key = normalize_external_key(cmd.external_key)
            idempotency_key = normalize_idempotency_key(cmd.idempotency_key)
            source = normalize_source(cmd.source)
            span.set_attribute("ha.external_key", normalized_key)

            payload_hash = _compute_payload_hash(cmd, normalized_key=normalized_key)
            now = self._now()

            # Reserve the ledger entry before mutating chores so concurrent replays cannot race.
            pending_event = WebhookEvent.start(
                household_slug=auth.household_slug,
                idempotency_key=idempotency_key,
                external_key=normalized_key,
                source=source,
                payload_hash=payload_hash,
                received_at=now,
            )
            persisted_event, is_new = await self._repository.reserve_event(pending_event)
            if not is_new:
                return await self._handle_duplicate_event(
                    auth=auth,
                    existing=persisted_event,
                    payload_hash=payload_hash,
                )

            try:
                result = await self._apply_trigger_to_rule(
                    auth=auth,
                    cmd=cmd,
                    normalized_key=normalized_key,
                    event=persisted_event,
                    now=now,
                )
            except Exception as exc:
                persisted_event.finish(
                    outcome=WebhookEventOutcome.FAILED,
                    processed_at=self._now(),
                    detail=str(exc),
                )
                await self._repository.finalize_event(persisted_event)
                self._webhook_counter.add(1, attributes={"outcome": "failed"})
                raise

            span.set_attribute("ha.trigger.outcome", result.event.outcome.value)
            self._webhook_counter.add(1, attributes={"outcome": result.event.outcome.value})
            return result

    async def _handle_duplicate_event(
        self,
        *,
        auth: AuthContext,
        existing: WebhookEvent,
        payload_hash: str,
    ) -> InboundTriggerResult:
        if existing.payload_hash != payload_hash:
            self._webhook_counter.add(1, attributes={"outcome": "rejected"})
            raise WebhookIdempotencyConflictError(
                "idempotency_key was already used with a different trigger payload"
            )
        if existing.outcome is WebhookEventOutcome.PENDING:
            self._webhook_counter.add(1, attributes={"outcome": "rejected"})
            raise WebhookIdempotencyConflictError(
                "Webhook event for this idempotency_key is currently being processed"
            )

        rule = (
            await self._repository.get_rule_by_id(auth.household_slug, existing.rule_id)
            if existing.rule_id is not None
            else None
        )
        chore: Chore | None = None
        if existing.chore_id is not None:
            try:
                chore = await self._chore_service.get_chore(auth, existing.chore_id)
            except ChoreNotFoundError:
                chore = None

        self._webhook_counter.add(1, attributes={"outcome": "deduplicated"})
        return InboundTriggerResult(
            event=existing,
            rule=rule,
            chore=chore,
            deduplicated=True,
        )

    async def _apply_trigger_to_rule(
        self,
        *,
        auth: AuthContext,
        cmd: InboundTriggerCommand,
        normalized_key: str,
        event: WebhookEvent,
        now: datetime,
    ) -> InboundTriggerResult:
        rule = await self._repository.get_rule_by_external_key(auth.household_slug, normalized_key)
        if rule is None:
            rule = await self._maybe_auto_create_rule(
                auth=auth,
                cmd=cmd,
                normalized_key=normalized_key,
                now=now,
            )

        if not rule.enabled:
            event.finish(
                outcome=WebhookEventOutcome.SKIPPED,
                processed_at=self._now(),
                rule_id=rule.id,
                chore_id=rule.chore_id,
                detail="Automation rule is disabled",
            )
            finalized = await self._repository.finalize_event(event)
            return InboundTriggerResult(
                event=finalized,
                rule=rule,
                chore=None,
                deduplicated=False,
            )

        computed_due_at = _resolve_due_at(
            now=now,
            explicit_due_at=cmd.due_at,
            due_in_minutes=cmd.due_in_minutes,
            default_due_offset_minutes=rule.default_due_offset_minutes,
        )

        linked_chore: Chore | None = None
        if rule.chore_id is not None:
            try:
                linked_chore = await self._chore_service.get_chore(auth, rule.chore_id)
            except ChoreNotFoundError:
                linked_chore = None

        if linked_chore is None:
            if rule.trigger_action is TriggerAction.REOPEN_ONLY:
                event.finish(
                    outcome=WebhookEventOutcome.SKIPPED,
                    processed_at=self._now(),
                    rule_id=rule.id,
                    detail="Rule uses trigger_action='reopen_only' and has no linked chore",
                )
                finalized = await self._repository.finalize_event(event)
                return InboundTriggerResult(
                    event=finalized,
                    rule=rule,
                    chore=None,
                    deduplicated=False,
                )

            created_chore = await self._chore_service.create_chore(
                auth,
                CreateChoreCommand(
                    title=cmd.title if cmd.title is not None else rule.default_title,
                    description=(
                        cmd.description if cmd.description is not None else rule.default_description
                    ),
                    priority=cmd.priority if cmd.priority is not None else rule.default_priority,
                    assignee=(cmd.assignee if cmd.assignee is not None else rule.default_assignee),
                    due_at=computed_due_at,
                ),
            )
            rule.chore_id = created_chore.id
            rule.last_triggered_at = now
            rule.updated_at = self._now()
            updated_rule = await self._repository.update_rule(rule)

            event.finish(
                outcome=WebhookEventOutcome.CREATED,
                processed_at=self._now(),
                rule_id=updated_rule.id,
                chore_id=created_chore.id,
                detail="Created linked chore from automation rule",
            )
            finalized = await self._repository.finalize_event(event)
            return InboundTriggerResult(
                event=finalized,
                rule=updated_rule,
                chore=created_chore,
                deduplicated=False,
            )

        if linked_chore.status is ChoreStatus.OPEN:
            update_cmd = self._build_open_update_command(
                linked_chore,
                cmd=cmd,
                explicit_due_at=(
                    computed_due_at
                    if cmd.due_at is not None or cmd.due_in_minutes is not None
                    else None
                ),
            )
            if update_cmd is not None:
                updated_chore = await self._chore_service.update_chore(
                    auth,
                    linked_chore.id,
                    update_cmd,
                )
                outcome = WebhookEventOutcome.UPDATED
                detail = "Updated existing open chore"
            else:
                updated_chore = linked_chore
                outcome = WebhookEventOutcome.NOOP
                detail = "Linked chore is already open"

            rule.last_triggered_at = now
            rule.updated_at = self._now()
            updated_rule = await self._repository.update_rule(rule)
            event.finish(
                outcome=outcome,
                processed_at=self._now(),
                rule_id=updated_rule.id,
                chore_id=updated_chore.id,
                detail=detail,
            )
            finalized = await self._repository.finalize_event(event)
            return InboundTriggerResult(
                event=finalized,
                rule=updated_rule,
                chore=updated_chore,
                deduplicated=False,
            )

        reopened_chore = await self._chore_service.reopen_chore(auth, linked_chore.id)
        reopen_update = self._build_reopen_update_command(
            reopened_chore,
            cmd=cmd,
            computed_due_at=computed_due_at,
        )
        if reopen_update is not None:
            reopened_chore = await self._chore_service.update_chore(
                auth,
                reopened_chore.id,
                reopen_update,
            )

        rule.last_triggered_at = now
        rule.updated_at = self._now()
        updated_rule = await self._repository.update_rule(rule)
        event.finish(
            outcome=WebhookEventOutcome.REOPENED,
            processed_at=self._now(),
            rule_id=updated_rule.id,
            chore_id=reopened_chore.id,
            detail="Reopened linked chore",
        )
        finalized = await self._repository.finalize_event(event)
        return InboundTriggerResult(
            event=finalized,
            rule=updated_rule,
            chore=reopened_chore,
            deduplicated=False,
        )

    async def _maybe_auto_create_rule(
        self,
        *,
        auth: AuthContext,
        cmd: InboundTriggerCommand,
        normalized_key: str,
        now: datetime,
    ) -> AutomationRule:
        if not (self._allow_auto_create_rules and cmd.allow_auto_create):
            raise AutomationRuleNotFoundError(
                f"No automation rule registered for external_key {normalized_key!r}"
            )
        if cmd.title is None or not cmd.title.strip():
            raise AutomationValidationError(
                "title is required to auto-create an automation rule for an unknown external_key"
            )

        candidate = AutomationRule.create(
            household_slug=auth.household_slug,
            external_key=normalized_key,
            name=cmd.title.strip()[:120],
            default_title=cmd.title,
            default_description=cmd.description,
            default_priority=cmd.priority or ChorePriority.MEDIUM,
            default_assignee=cmd.assignee,
            default_due_offset_minutes=cmd.due_in_minutes,
            created_by=auth.user_id,
            now=now,
        )
        try:
            return await self._repository.create_rule(candidate)
        except AutomationRuleConflictError:
            # Another concurrent trigger registered the same external_key first.
            existing = await self._repository.get_rule_by_external_key(
                auth.household_slug,
                normalized_key,
            )
            if existing is None:
                raise
            return existing

    def _build_open_update_command(
        self,
        chore: Chore,
        *,
        cmd: InboundTriggerCommand,
        explicit_due_at: datetime | None,
    ) -> UpdateChoreCommand | None:
        if not cmd.update_if_open:
            return None

        title_change = (
            cmd.title if cmd.title is not None and cmd.title.strip() != chore.title else UNSET
        )
        description_change = (
            cmd.description
            if cmd.description is not None and cmd.description.strip() != (chore.description or "")
            else UNSET
        )
        priority_change = (
            cmd.priority
            if cmd.priority is not None and cmd.priority is not chore.priority
            else UNSET
        )
        assignee_change = (
            cmd.assignee
            if cmd.assignee is not None and cmd.assignee.strip() != (chore.assignee or "")
            else UNSET
        )
        due_change = (
            explicit_due_at
            if explicit_due_at is not None and explicit_due_at != chore.due_at
            else UNSET
        )
        if all(
            field is UNSET
            for field in (
                title_change,
                description_change,
                priority_change,
                assignee_change,
                due_change,
            )
        ):
            return None
        return UpdateChoreCommand(
            title=title_change,
            description=description_change,
            priority=priority_change,
            assignee=assignee_change,
            due_at=due_change,
        )

    def _build_reopen_update_command(
        self,
        chore: Chore,
        *,
        cmd: InboundTriggerCommand,
        computed_due_at: datetime | None,
    ) -> UpdateChoreCommand | None:
        title_change = cmd.title if cmd.title is not None else UNSET
        description_change = cmd.description if cmd.description is not None else UNSET
        priority_change = cmd.priority if cmd.priority is not None else UNSET
        assignee_change = cmd.assignee if cmd.assignee is not None else UNSET
        due_change = (
            computed_due_at
            if computed_due_at is not None and computed_due_at != chore.due_at
            else UNSET
        )
        if all(
            field is UNSET
            for field in (
                title_change,
                description_change,
                priority_change,
                assignee_change,
                due_change,
            )
        ):
            return None
        return UpdateChoreCommand(
            title=title_change,
            description=description_change,
            priority=priority_change,
            assignee=assignee_change,
            due_at=due_change,
        )

    async def test_rule(
        self,
        auth: AuthContext,
        rule_id: UUID,
        cmd: TestRuleCommand | None = None,
    ) -> TestRuleResult:
        """Dry-run (default) or safely execute a rule trigger and optional test callback."""
        resolved = cmd or TestRuleCommand()
        rule = await self.get_rule(auth, rule_id)
        now = self._now()

        # Validate relative/explicit due override syntax even in dry-run mode.
        _resolve_due_at(
            now=now,
            explicit_due_at=resolved.due_at,
            due_in_minutes=resolved.due_in_minutes,
            default_due_offset_minutes=rule.default_due_offset_minutes,
        )

        linked_chore: Chore | None = None
        if rule.chore_id is not None:
            try:
                linked_chore = await self._chore_service.get_chore(auth, rule.chore_id)
            except ChoreNotFoundError:
                linked_chore = None

        predicted = self._predict_action(rule, linked_chore, update_if_open=resolved.update_if_open)
        if resolved.dry_run:
            return TestRuleResult(
                dry_run=True,
                rule=rule,
                predicted_action=predicted,
                chore=linked_chore,
                detail="Dry-run completed without mutating chores or calling Home Assistant",
            )

        trigger_result = await self.process_inbound_trigger(
            auth,
            InboundTriggerCommand(
                external_key=rule.external_key,
                source="manual-test",
                title=resolved.title,
                description=resolved.description,
                priority=resolved.priority,
                assignee=resolved.assignee,
                due_at=resolved.due_at,
                due_in_minutes=resolved.due_in_minutes,
                update_if_open=resolved.update_if_open,
            ),
        )
        refreshed_rule = trigger_result.rule or await self.get_rule(auth, rule.id)
        callback_result: HomeAssistantDeliveryResult | None = None
        if resolved.invoke_callback and refreshed_rule.callback.is_configured:
            callback_result = await self._dispatch_single_callback(
                rule=refreshed_rule,
                payload=_build_test_callback_payload(
                    rule=refreshed_rule,
                    chore=trigger_result.chore,
                    actor=auth.user_id,
                    now=self._now(),
                ),
            )
            refreshed_rule = await self.get_rule(auth, rule.id)

        return TestRuleResult(
            dry_run=False,
            rule=refreshed_rule,
            predicted_action=predicted,
            chore=trigger_result.chore,
            trigger_result=trigger_result,
            callback_result=callback_result,
            detail="Live rule test executed",
        )

    def _predict_action(
        self,
        rule: AutomationRule,
        linked_chore: Chore | None,
        *,
        update_if_open: bool,
    ) -> DryRunPrediction:
        if not rule.enabled:
            return "would_skip"
        if linked_chore is None:
            if rule.trigger_action is TriggerAction.REOPEN_ONLY:
                return "would_skip"
            return "would_create"
        if linked_chore.status is ChoreStatus.OPEN:
            return "would_update" if update_if_open else "would_noop"
        return "would_reopen"

    async def dispatch_callbacks_for_completion(
        self,
        auth: AuthContext,
        completion_result: CompleteChoreResult,
    ) -> list[RuleCallbackDispatchResult]:
        """Dispatch outbound callbacks for all enabled rules linked to a completed chore."""
        with self._tracer.start_as_current_span("ha.callback.dispatch") as span:
            span.set_attribute("alfheim.household.slug", auth.household_slug)
            span.set_attribute("alfheim.chore.id", str(completion_result.chore.id))

            rules = await self._repository.list_rules_for_chore(
                auth.household_slug,
                completion_result.chore.id,
                enabled_only=True,
            )
            results: list[RuleCallbackDispatchResult] = []
            for rule in rules:
                if not rule.callback.is_configured:
                    continue
                payload = _build_completion_callback_payload(
                    rule=rule,
                    completion_result=completion_result,
                )
                delivery = await self._dispatch_single_callback(rule=rule, payload=payload)
                results.append(
                    RuleCallbackDispatchResult(
                        rule_id=rule.id,
                        external_key=rule.external_key,
                        delivery=delivery,
                    )
                )
            return results

    async def _dispatch_single_callback(
        self,
        *,
        rule: AutomationRule,
        payload: dict[str, Any],
    ) -> HomeAssistantDeliveryResult:
        now = self._now()
        try:
            runtime_config = await self.resolve_runtime_config(rule.household_slug)
        except Exception as exc:
            logger.exception(
                "Failed to resolve Home Assistant runtime config for rule %s",
                rule.id,
            )
            delivery = HomeAssistantDeliveryResult(
                delivered=False,
                outcome="failed",
                attempts=0,
                error=f"{type(exc).__name__}: {exc}",
            )
            await self._record_callback_status(rule, CallbackStatus.FAILED, now=now)
            return delivery

        if not runtime_config.callback_enabled:
            delivery = HomeAssistantDeliveryResult(
                delivered=False,
                outcome="skipped_disabled",
                attempts=0,
                error="HA_CALLBACK_ENABLED is false",
            )
            await self._record_callback_status(rule, CallbackStatus.SKIPPED, now=now)
            return delivery

        if self._ha_client is None:
            delivery = HomeAssistantDeliveryResult(
                delivered=False,
                outcome="skipped_unconfigured",
                attempts=0,
                error="Home Assistant client is not configured",
            )
            await self._record_callback_status(rule, CallbackStatus.SKIPPED, now=now)
            return delivery

        try:
            delivery = await self._invoke_client(
                rule.callback,
                payload,
                base_url=runtime_config.base_url,
                api_token=runtime_config.api_token,
            )
        except Exception as exc:
            logger.exception(
                "Unexpected error delivering Home Assistant callback for rule %s",
                rule.id,
            )
            delivery = HomeAssistantDeliveryResult(
                delivered=False,
                outcome="failed",
                attempts=1,
                error=f"{type(exc).__name__}: {exc}",
            )

        status = (
            CallbackStatus.SUCCEEDED
            if delivery.delivered
            else (
                CallbackStatus.SKIPPED
                if delivery.outcome in {"skipped_disabled", "skipped_unconfigured"}
                else CallbackStatus.FAILED
            )
        )
        await self._record_callback_status(rule, status, now=self._now())
        return delivery

    async def _invoke_client(
        self,
        callback: OutboundCallbackConfig,
        payload: dict[str, Any],
        *,
        base_url: str,
        api_token: str,
    ) -> HomeAssistantDeliveryResult:
        assert self._ha_client is not None
        if callback.type is CallbackType.WEBHOOK and callback.webhook_id is not None:
            return await self._ha_client.trigger_webhook(
                callback.webhook_id,
                payload,
                base_url=base_url,
            )
        if (
            callback.type is CallbackType.SERVICE
            and callback.service_domain is not None
            and callback.service_name is not None
        ):
            return await self._ha_client.call_service(
                callback.service_domain,
                callback.service_name,
                payload,
                base_url=base_url,
                api_token=api_token,
            )
        return HomeAssistantDeliveryResult(
            delivered=False,
            outcome="skipped_unconfigured",
            attempts=0,
            error="Rule callback target is not configured",
        )

    async def _record_callback_status(
        self,
        rule: AutomationRule,
        status: CallbackStatus,
        *,
        now: datetime,
    ) -> None:
        rule.last_callback_at = now
        rule.last_callback_status = status
        rule.updated_at = now
        try:
            await self._repository.update_rule(rule)
        except Exception:
            logger.exception(
                "Failed to persist last_callback_status for automation rule %s",
                rule.id,
            )


class CompletionCallbackDispatcher:
    """Tracked asyncio.Task runner decoupling HA callback latency from chore completion."""

    def __init__(self, service_scope: HomeAssistantServiceScope) -> None:
        self._service_scope = service_scope
        self._tasks: set[asyncio.Task[None]] = set()
        self._closing = False

    @property
    def pending_count(self) -> int:
        return len(self._tasks)

    async def on_chore_completed(
        self,
        auth: AuthContext,
        completion_result: CompleteChoreResult,
    ) -> None:
        """Schedule outbound HA callback dispatch on the active event loop without blocking."""
        if self._closing:
            logger.warning(
                "Skipping HA callback dispatch for chore %s because dispatcher is shutting down",
                completion_result.chore.id,
            )
            return

        task = asyncio.create_task(
            self._run_dispatch(auth, completion_result),
            name=f"ha-callback-{completion_result.chore.id}",
        )
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _run_dispatch(
        self,
        auth: AuthContext,
        completion_result: CompleteChoreResult,
    ) -> None:
        try:
            # Open a dedicated scope/session because the originating request session has closed.
            async with self._service_scope() as service:
                await service.dispatch_callbacks_for_completion(auth, completion_result)
        except Exception:
            logger.exception(
                "Background Home Assistant callback dispatch failed for chore %s",
                completion_result.chore.id,
            )

    async def drain(self, *, timeout_seconds: float = 5.0) -> None:
        """Await in-flight callback tasks cleanly on shutdown, cancelling stragglers on timeout."""
        self._closing = True
        if not self._tasks:
            return
        pending = list(self._tasks)
        try:
            async with asyncio.timeout(timeout_seconds):
                await asyncio.gather(*pending, return_exceptions=True)
        except TimeoutError:
            logger.warning(
                "Timed out draining %d Home Assistant callback task(s); cancelling remaining",
                len(self._tasks),
            )
            for task in list(self._tasks):
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)


def build_database_home_assistant_service_scope(
    database: DatabaseLifecycle,
    *,
    tz_name: str,
    ha_client: HomeAssistantClient | None = None,
    callback_enabled: bool = False,
    allow_auto_create_rules: bool = False,
    env_base_url: str = "http://homeassistant.local:8123",
    env_api_token: str = "",
    env_webhook_secret: str = "",
    allowed_hosts: tuple[str, ...] = (),
    secret_cipher: SecretCipher | None = None,
    clock: Clock | None = None,
    tracer_provider: TracerProvider | None = None,
    meter_provider: MeterProvider | None = None,
    on_chore_completed: ChoreCompletedHook | None = None,
) -> HomeAssistantServiceScope:
    """Create a per-operation async scope yielding a DB-backed HomeAssistantService."""

    @asynccontextmanager
    async def _scope() -> AsyncGenerator[HomeAssistantService]:
        if not isinstance(database, DatabaseManager):
            raise DatabaseUnavailableError("Database session factory is unavailable")
        async with database.session_factory() as session:
            chore_repo = SqlAlchemyChoreRepository(session)
            chore_service = ChoreService(
                chore_repo,
                tz_name=tz_name,
                clock=clock,
                on_chore_completed=on_chore_completed,
            )
            automation_repo = SqlAlchemyAutomationRepository(session)
            yield HomeAssistantService(
                automation_repo,
                chore_service,
                ha_client=ha_client,
                callback_enabled=callback_enabled,
                allow_auto_create_rules=allow_auto_create_rules,
                env_base_url=env_base_url,
                env_api_token=env_api_token,
                env_webhook_secret=env_webhook_secret,
                allowed_hosts=allowed_hosts,
                secret_cipher=secret_cipher,
                clock=clock,
                tracer_provider=tracer_provider,
                meter_provider=meter_provider,
            )

    return _scope
