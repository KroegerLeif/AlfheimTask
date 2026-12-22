"""In-memory repository and Home Assistant client fakes for fast deterministic unit tests."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Mapping
from contextlib import asynccontextmanager
from copy import deepcopy
from typing import Any
from uuid import UUID

from alfheim_task.core.crypto import SecretCipher
from alfheim_task.core.home_assistant import HomeAssistantDeliveryResult
from alfheim_task.features.chores.application.service import ChoreCompletedHook, ChoreService
from alfheim_task.features.home_assistant.application.service import (
    HomeAssistantService,
    HomeAssistantServiceScope,
)
from alfheim_task.features.home_assistant.domain.errors import (
    AutomationRuleConflictError,
    AutomationRuleNotFoundError,
)
from alfheim_task.features.home_assistant.domain.models import (
    AutomationRule,
    StoredHomeAssistantSettings,
    WebhookEvent,
)
from alfheim_task.features.home_assistant.domain.repository import (
    EventListFilter,
    RuleListFilter,
)
from tests.features.chores.fakes import FixedClock, InMemoryChoreRepository


class InMemoryAutomationRepository:
    """Household-scoped in-memory AutomationRepository matching SQL constraints and ordering."""

    def __init__(self) -> None:
        self._rules: dict[UUID, AutomationRule] = {}
        self._events: dict[UUID, WebhookEvent] = {}
        self._settings: dict[str, StoredHomeAssistantSettings] = {}

    async def create_rule(self, rule: AutomationRule) -> AutomationRule:
        for existing in self._rules.values():
            if (
                existing.household_slug == rule.household_slug
                and existing.external_key == rule.external_key
            ):
                raise AutomationRuleConflictError(
                    f"Automation rule for external_key {rule.external_key!r} already exists"
                )
        stored = deepcopy(rule)
        self._rules[stored.id] = stored
        return deepcopy(stored)

    async def get_rule_by_id(self, household_slug: str, rule_id: UUID) -> AutomationRule | None:
        rule = self._rules.get(rule_id)
        if rule is None or rule.household_slug != household_slug:
            return None
        return deepcopy(rule)

    async def get_rule_by_external_key(
        self,
        household_slug: str,
        external_key: str,
    ) -> AutomationRule | None:
        for rule in self._rules.values():
            if rule.household_slug == household_slug and rule.external_key == external_key:
                return deepcopy(rule)
        return None

    async def list_rules(
        self,
        household_slug: str,
        filters: RuleListFilter,
    ) -> tuple[list[AutomationRule], int]:
        matched = [
            rule
            for rule in self._rules.values()
            if rule.household_slug == household_slug
            and (filters.enabled is None or rule.enabled is filters.enabled)
            and (filters.chore_id is None or rule.chore_id == filters.chore_id)
        ]
        matched.sort(key=lambda item: (item.external_key, item.created_at))
        total = len(matched)
        page = matched[filters.offset : filters.offset + filters.limit]
        return [deepcopy(item) for item in page], total

    async def list_rules_for_chore(
        self,
        household_slug: str,
        chore_id: UUID,
        *,
        enabled_only: bool = True,
    ) -> list[AutomationRule]:
        matched = [
            rule
            for rule in self._rules.values()
            if rule.household_slug == household_slug
            and rule.chore_id == chore_id
            and (not enabled_only or rule.enabled)
        ]
        matched.sort(key=lambda item: item.external_key)
        return [deepcopy(item) for item in matched]

    async def update_rule(self, rule: AutomationRule) -> AutomationRule:
        existing = self._rules.get(rule.id)
        if existing is None or existing.household_slug != rule.household_slug:
            raise AutomationRuleNotFoundError(f"Automation rule {rule.id} was not found")
        for other in self._rules.values():
            if (
                other.id != rule.id
                and other.household_slug == rule.household_slug
                and other.external_key == rule.external_key
            ):
                raise AutomationRuleConflictError(
                    f"Automation rule for external_key {rule.external_key!r} already exists"
                )
        stored = deepcopy(rule)
        self._rules[stored.id] = stored
        return deepcopy(stored)

    async def delete_rule(self, household_slug: str, rule_id: UUID) -> bool:
        existing = self._rules.get(rule_id)
        if existing is None or existing.household_slug != household_slug:
            return False
        del self._rules[rule_id]
        return True

    async def reserve_event(self, event: WebhookEvent) -> tuple[WebhookEvent, bool]:
        if event.idempotency_key is not None:
            for existing in self._events.values():
                if (
                    existing.household_slug == event.household_slug
                    and existing.idempotency_key == event.idempotency_key
                ):
                    return deepcopy(existing), False
        stored = deepcopy(event)
        self._events[stored.id] = stored
        return deepcopy(stored), True

    async def finalize_event(self, event: WebhookEvent) -> WebhookEvent:
        stored = deepcopy(event)
        self._events[stored.id] = stored
        return deepcopy(stored)

    async def list_events(
        self,
        household_slug: str,
        filters: EventListFilter,
    ) -> tuple[list[WebhookEvent], int]:
        matched = [
            event
            for event in self._events.values()
            if event.household_slug == household_slug
            and (filters.external_key is None or event.external_key == filters.external_key)
            and (filters.outcome is None or event.outcome is filters.outcome)
        ]
        matched.sort(key=lambda item: (item.received_at, str(item.id)), reverse=True)
        total = len(matched)
        page = matched[filters.offset : filters.offset + filters.limit]
        return [deepcopy(item) for item in page], total

    async def get_settings(self, household_slug: str) -> StoredHomeAssistantSettings | None:
        stored = self._settings.get(household_slug)
        return deepcopy(stored) if stored is not None else None

    async def upsert_settings(
        self,
        settings: StoredHomeAssistantSettings,
    ) -> StoredHomeAssistantSettings:
        stored = deepcopy(settings)
        self._settings[stored.household_slug] = stored
        return deepcopy(stored)


class RecordingHomeAssistantClient:
    """In-memory HomeAssistantClient recording calls and simulating delivery outcomes."""

    def __init__(
        self,
        *,
        result: HomeAssistantDeliveryResult | None = None,
        fail_with: Exception | None = None,
    ) -> None:
        self.webhook_calls: list[tuple[str, dict[str, Any]]] = []
        self.service_calls: list[tuple[str, str, dict[str, Any]]] = []
        self.call_overrides: list[tuple[str | None, str | None]] = []
        self.closed = False
        self._result = result or HomeAssistantDeliveryResult(
            delivered=True,
            outcome="succeeded",
            attempts=1,
            status_code=200,
        )
        self._fail_with = fail_with

    async def trigger_webhook(
        self,
        webhook_id: str,
        payload: Mapping[str, Any],
        *,
        base_url: str | None = None,
    ) -> HomeAssistantDeliveryResult:
        self.webhook_calls.append((webhook_id, dict(payload)))
        self.call_overrides.append((base_url, None))
        if self._fail_with is not None:
            raise self._fail_with
        return self._result

    async def call_service(
        self,
        domain: str,
        service: str,
        payload: Mapping[str, Any],
        *,
        base_url: str | None = None,
        api_token: str | None = None,
    ) -> HomeAssistantDeliveryResult:
        self.service_calls.append((domain, service, dict(payload)))
        self.call_overrides.append((base_url, api_token))
        if self._fail_with is not None:
            raise self._fail_with
        return self._result

    async def aclose(self) -> None:
        self.closed = True


def make_home_assistant_service_scope(
    automation_repo: InMemoryAutomationRepository,
    chore_repo: InMemoryChoreRepository,
    *,
    ha_client: RecordingHomeAssistantClient | None = None,
    callback_enabled: bool = False,
    allow_auto_create_rules: bool = False,
    env_base_url: str = "http://homeassistant.local:8123",
    env_api_token: str = "",
    env_webhook_secret: str = "",
    allowed_hosts: tuple[str, ...] = (),
    secret_cipher: SecretCipher | None = None,
    tz_name: str = "Europe/Berlin",
    clock: FixedClock | None = None,
    on_chore_completed: ChoreCompletedHook | None = None,
) -> HomeAssistantServiceScope:
    """Build a HomeAssistantServiceScope backed by in-memory repositories."""

    @asynccontextmanager
    async def _scope() -> AsyncGenerator[HomeAssistantService]:
        chore_service = ChoreService(
            chore_repo,
            tz_name=tz_name,
            clock=clock,
            on_chore_completed=on_chore_completed,
        )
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
        )

    return _scope
