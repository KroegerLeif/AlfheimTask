"""Repository port contract for household-scoped Home Assistant rules and events."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from alfheim_task.features.home_assistant.domain.models import (
    AutomationRule,
    StoredHomeAssistantSettings,
    WebhookEvent,
    WebhookEventOutcome,
)

DEFAULT_AUTOMATION_LIST_LIMIT = 50
MAX_AUTOMATION_LIST_LIMIT = 200


@dataclass(frozen=True, slots=True)
class RuleListFilter:
    """Query criteria for listing household Home Assistant automation rules."""

    enabled: bool | None = None
    chore_id: UUID | None = None
    limit: int = DEFAULT_AUTOMATION_LIST_LIMIT
    offset: int = 0


@dataclass(frozen=True, slots=True)
class EventListFilter:
    """Query criteria for listing inbound Home Assistant webhook audit events."""

    external_key: str | None = None
    outcome: WebhookEventOutcome | None = None
    limit: int = DEFAULT_AUTOMATION_LIST_LIMIT
    offset: int = 0


class AutomationRepository(Protocol):
    """Async persistence boundary for automation rules and webhook idempotency ledger."""

    async def create_rule(self, rule: AutomationRule) -> AutomationRule:
        """Persist a new household automation rule."""

    async def get_rule_by_id(self, household_slug: str, rule_id: UUID) -> AutomationRule | None:
        """Return an automation rule within the specified household, or None if absent."""

    async def get_rule_by_external_key(
        self,
        household_slug: str,
        external_key: str,
    ) -> AutomationRule | None:
        """Return an automation rule matching (household_slug, external_key), or None."""

    async def list_rules(
        self,
        household_slug: str,
        filters: RuleListFilter,
    ) -> tuple[list[AutomationRule], int]:
        """Return filtered rules and total matching count for the household."""

    async def list_rules_for_chore(
        self,
        household_slug: str,
        chore_id: UUID,
        *,
        enabled_only: bool = True,
    ) -> list[AutomationRule]:
        """Return automation rules linked to a specific chore within the household."""

    async def update_rule(self, rule: AutomationRule) -> AutomationRule:
        """Persist updates to an existing household automation rule."""

    async def delete_rule(self, household_slug: str, rule_id: UUID) -> bool:
        """Delete an automation rule; return True when a row was removed."""

    async def reserve_event(self, event: WebhookEvent) -> tuple[WebhookEvent, bool]:
        """Atomically insert an inbound webhook event or return the existing duplicate.

        Returns `(persisted_or_existing, created)` where `created=False` signals a replay
        of an existing `(household_slug, idempotency_key)` entry.
        """

    async def finalize_event(self, event: WebhookEvent) -> WebhookEvent:
        """Persist the terminal outcome of a previously reserved webhook event."""

    async def list_events(
        self,
        household_slug: str,
        filters: EventListFilter,
    ) -> tuple[list[WebhookEvent], int]:
        """Return recent inbound webhook events and total matching count, newest first."""

    async def get_settings(self, household_slug: str) -> StoredHomeAssistantSettings | None:
        """Return persisted DB overrides for the household's HA integration, or None."""

    async def upsert_settings(
        self,
        settings: StoredHomeAssistantSettings,
    ) -> StoredHomeAssistantSettings:
        """Insert or update persisted DB overrides for the household's HA integration."""
