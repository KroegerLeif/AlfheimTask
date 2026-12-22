"""Async SQLAlchemy 2.x repository for Home Assistant rules and webhook idempotency ledger."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import ColumnElement, Select, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from alfheim_task.features.chores.domain.models import ChorePriority
from alfheim_task.features.home_assistant.domain.errors import (
    AutomationRuleConflictError,
    AutomationRuleNotFoundError,
)
from alfheim_task.features.home_assistant.domain.models import (
    AutomationRule,
    CallbackStatus,
    CallbackType,
    OutboundCallbackConfig,
    StoredHomeAssistantSettings,
    TriggerAction,
    WebhookEvent,
    WebhookEventOutcome,
)
from alfheim_task.features.home_assistant.domain.repository import (
    EventListFilter,
    RuleListFilter,
)
from alfheim_task.features.home_assistant.infrastructure.models import (
    AutomationRuleRecord,
    HomeAssistantSettingsRecord,
    WebhookEventRecord,
)


def rule_from_record(record: AutomationRuleRecord) -> AutomationRule:
    """Convert a SQLAlchemy AutomationRuleRecord into a domain AutomationRule."""
    return AutomationRule(
        id=record.id,
        household_slug=record.household_slug,
        external_key=record.external_key,
        name=record.name,
        enabled=record.enabled,
        chore_id=record.chore_id,
        trigger_action=TriggerAction(record.trigger_action),
        default_title=record.default_title,
        default_description=record.default_description,
        default_priority=ChorePriority(record.default_priority),
        default_assignee=record.default_assignee,
        default_due_offset_minutes=record.default_due_offset_minutes,
        callback=OutboundCallbackConfig(
            type=CallbackType(record.callback_type),
            webhook_id=record.callback_webhook_id,
            service_domain=record.callback_service_domain,
            service_name=record.callback_service_name,
            payload=dict(record.callback_payload) if record.callback_payload is not None else None,
        ),
        last_triggered_at=record.last_triggered_at,
        last_callback_at=record.last_callback_at,
        last_callback_status=(
            CallbackStatus(record.last_callback_status)
            if record.last_callback_status is not None
            else None
        ),
        created_by=record.created_by,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


def rule_to_record(rule: AutomationRule) -> AutomationRuleRecord:
    """Convert a domain AutomationRule into a new SQLAlchemy AutomationRuleRecord."""
    return AutomationRuleRecord(
        id=rule.id,
        household_slug=rule.household_slug,
        external_key=rule.external_key,
        name=rule.name,
        enabled=rule.enabled,
        chore_id=rule.chore_id,
        trigger_action=rule.trigger_action.value,
        default_title=rule.default_title,
        default_description=rule.default_description,
        default_priority=rule.default_priority.value,
        default_assignee=rule.default_assignee,
        default_due_offset_minutes=rule.default_due_offset_minutes,
        callback_type=rule.callback.type.value,
        callback_webhook_id=rule.callback.webhook_id,
        callback_service_domain=rule.callback.service_domain,
        callback_service_name=rule.callback.service_name,
        callback_payload=dict(rule.callback.payload) if rule.callback.payload is not None else None,
        last_triggered_at=rule.last_triggered_at,
        last_callback_at=rule.last_callback_at,
        last_callback_status=(
            rule.last_callback_status.value if rule.last_callback_status is not None else None
        ),
        created_by=rule.created_by,
        created_at=rule.created_at,
        updated_at=rule.updated_at,
    )


def _apply_rule_fields(record: AutomationRuleRecord, rule: AutomationRule) -> None:
    record.external_key = rule.external_key
    record.name = rule.name
    record.enabled = rule.enabled
    record.chore_id = rule.chore_id
    record.trigger_action = rule.trigger_action.value
    record.default_title = rule.default_title
    record.default_description = rule.default_description
    record.default_priority = rule.default_priority.value
    record.default_assignee = rule.default_assignee
    record.default_due_offset_minutes = rule.default_due_offset_minutes
    record.callback_type = rule.callback.type.value
    record.callback_webhook_id = rule.callback.webhook_id
    record.callback_service_domain = rule.callback.service_domain
    record.callback_service_name = rule.callback.service_name
    record.callback_payload = (
        dict(rule.callback.payload) if rule.callback.payload is not None else None
    )
    record.last_triggered_at = rule.last_triggered_at
    record.last_callback_at = rule.last_callback_at
    record.last_callback_status = (
        rule.last_callback_status.value if rule.last_callback_status is not None else None
    )
    record.updated_at = rule.updated_at


def event_from_record(record: WebhookEventRecord) -> WebhookEvent:
    """Convert a SQLAlchemy WebhookEventRecord into a domain WebhookEvent."""
    return WebhookEvent(
        id=record.id,
        household_slug=record.household_slug,
        idempotency_key=record.idempotency_key,
        external_key=record.external_key,
        rule_id=record.rule_id,
        chore_id=record.chore_id,
        source=record.source,
        outcome=WebhookEventOutcome(record.outcome),
        payload_hash=record.payload_hash,
        detail=record.detail,
        received_at=record.received_at,
        processed_at=record.processed_at,
    )


def event_to_record(event: WebhookEvent) -> WebhookEventRecord:
    """Convert a domain WebhookEvent into a new SQLAlchemy WebhookEventRecord."""
    return WebhookEventRecord(
        id=event.id,
        household_slug=event.household_slug,
        idempotency_key=event.idempotency_key,
        external_key=event.external_key,
        rule_id=event.rule_id,
        chore_id=event.chore_id,
        source=event.source,
        outcome=event.outcome.value,
        payload_hash=event.payload_hash,
        detail=event.detail,
        received_at=event.received_at,
        processed_at=event.processed_at,
    )


def settings_from_record(record: HomeAssistantSettingsRecord) -> StoredHomeAssistantSettings:
    """Convert a SQLAlchemy HomeAssistantSettingsRecord into a domain model."""
    return StoredHomeAssistantSettings(
        household_slug=record.household_slug,
        base_url=record.base_url,
        callback_enabled=record.callback_enabled,
        api_token_encrypted=record.api_token_encrypted,
        webhook_secret_encrypted=record.webhook_secret_encrypted,
        updated_by=record.updated_by,
        updated_at=record.updated_at,
    )


def settings_to_record(settings: StoredHomeAssistantSettings) -> HomeAssistantSettingsRecord:
    """Convert a domain StoredHomeAssistantSettings into a SQLAlchemy ORM record."""
    return HomeAssistantSettingsRecord(
        household_slug=settings.household_slug,
        base_url=settings.base_url,
        callback_enabled=settings.callback_enabled,
        api_token_encrypted=settings.api_token_encrypted,
        webhook_secret_encrypted=settings.webhook_secret_encrypted,
        updated_by=settings.updated_by,
        updated_at=settings.updated_at,
    )


def build_rule_list_conditions(
    household_slug: str,
    filters: RuleListFilter,
) -> list[ColumnElement[bool]]:
    """Build household-scoped WHERE predicates for listing automation rules."""
    conditions: list[ColumnElement[bool]] = [
        AutomationRuleRecord.household_slug == household_slug,
    ]
    if filters.enabled is not None:
        conditions.append(AutomationRuleRecord.enabled == filters.enabled)
    if filters.chore_id is not None:
        conditions.append(AutomationRuleRecord.chore_id == filters.chore_id)
    return conditions


def build_rule_list_statement(
    household_slug: str,
    filters: RuleListFilter,
) -> Select[AutomationRuleRecord]:
    """Build the ordered, paginated SELECT statement for household automation rules."""
    conditions = build_rule_list_conditions(household_slug, filters)
    return (
        select(AutomationRuleRecord)
        .where(*conditions)
        .order_by(
            AutomationRuleRecord.external_key.asc(),
            AutomationRuleRecord.created_at.asc(),
        )
        .limit(filters.limit)
        .offset(filters.offset)
    )


def build_event_list_conditions(
    household_slug: str,
    filters: EventListFilter,
) -> list[ColumnElement[bool]]:
    """Build household-scoped WHERE predicates for listing inbound webhook events."""
    conditions: list[ColumnElement[bool]] = [
        WebhookEventRecord.household_slug == household_slug,
    ]
    if filters.external_key is not None:
        conditions.append(WebhookEventRecord.external_key == filters.external_key)
    if filters.outcome is not None:
        conditions.append(WebhookEventRecord.outcome == filters.outcome.value)
    return conditions


def build_event_list_statement(
    household_slug: str,
    filters: EventListFilter,
) -> Select[WebhookEventRecord]:
    """Build the newest-first SELECT statement for household webhook audit events."""
    conditions = build_event_list_conditions(household_slug, filters)
    return (
        select(WebhookEventRecord)
        .where(*conditions)
        .order_by(
            WebhookEventRecord.received_at.desc(),
            WebhookEventRecord.id.desc(),
        )
        .limit(filters.limit)
        .offset(filters.offset)
    )


class SqlAlchemyAutomationRepository:
    """Async PostgreSQL repository for Home Assistant rules and idempotency events."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_rule(self, rule: AutomationRule) -> AutomationRule:
        record = rule_to_record(rule)
        self._session.add(record)
        try:
            await self._session.commit()
        except IntegrityError as exc:
            await self._session.rollback()
            raise AutomationRuleConflictError(
                f"Automation rule for external_key {rule.external_key!r} already exists"
            ) from exc
        return rule_from_record(record)

    async def get_rule_by_id(self, household_slug: str, rule_id: UUID) -> AutomationRule | None:
        stmt = select(AutomationRuleRecord).where(
            AutomationRuleRecord.household_slug == household_slug,
            AutomationRuleRecord.id == rule_id,
        )
        result = await self._session.execute(stmt)
        record = result.scalar_one_or_none()
        return rule_from_record(record) if record is not None else None

    async def get_rule_by_external_key(
        self,
        household_slug: str,
        external_key: str,
    ) -> AutomationRule | None:
        stmt = select(AutomationRuleRecord).where(
            AutomationRuleRecord.household_slug == household_slug,
            AutomationRuleRecord.external_key == external_key,
        )
        result = await self._session.execute(stmt)
        record = result.scalar_one_or_none()
        return rule_from_record(record) if record is not None else None

    async def list_rules(
        self,
        household_slug: str,
        filters: RuleListFilter,
    ) -> tuple[list[AutomationRule], int]:
        conditions = build_rule_list_conditions(household_slug, filters)
        count_stmt = select(func.count()).select_from(AutomationRuleRecord).where(*conditions)
        total_result = await self._session.execute(count_stmt)
        total = int(total_result.scalar_one())

        rows_stmt = build_rule_list_statement(household_slug, filters)
        rows_result = await self._session.execute(rows_stmt)
        items = [rule_from_record(record) for record in rows_result.scalars().all()]
        return items, total

    async def list_rules_for_chore(
        self,
        household_slug: str,
        chore_id: UUID,
        *,
        enabled_only: bool = True,
    ) -> list[AutomationRule]:
        conditions: list[ColumnElement[bool]] = [
            AutomationRuleRecord.household_slug == household_slug,
            AutomationRuleRecord.chore_id == chore_id,
        ]
        if enabled_only:
            conditions.append(AutomationRuleRecord.enabled.is_(True))
        stmt = (
            select(AutomationRuleRecord)
            .where(*conditions)
            .order_by(AutomationRuleRecord.external_key.asc())
        )
        result = await self._session.execute(stmt)
        return [rule_from_record(record) for record in result.scalars().all()]

    async def update_rule(self, rule: AutomationRule) -> AutomationRule:
        stmt = select(AutomationRuleRecord).where(
            AutomationRuleRecord.household_slug == rule.household_slug,
            AutomationRuleRecord.id == rule.id,
        )
        result = await self._session.execute(stmt)
        record = result.scalar_one_or_none()
        if record is None:
            raise AutomationRuleNotFoundError(f"Automation rule {rule.id} was not found")

        _apply_rule_fields(record, rule)
        try:
            await self._session.commit()
        except IntegrityError as exc:
            await self._session.rollback()
            raise AutomationRuleConflictError(
                f"Automation rule for external_key {rule.external_key!r} already exists"
            ) from exc
        return rule_from_record(record)

    async def delete_rule(self, household_slug: str, rule_id: UUID) -> bool:
        stmt = select(AutomationRuleRecord).where(
            AutomationRuleRecord.household_slug == household_slug,
            AutomationRuleRecord.id == rule_id,
        )
        result = await self._session.execute(stmt)
        record = result.scalar_one_or_none()
        if record is None:
            return False
        await self._session.delete(record)
        await self._session.commit()
        return True

    async def reserve_event(self, event: WebhookEvent) -> tuple[WebhookEvent, bool]:
        """Insert a pending event row, resolving unique idempotency conflicts race-safely."""
        record = event_to_record(event)
        self._session.add(record)
        try:
            await self._session.commit()
        except IntegrityError:
            await self._session.rollback()
            if event.idempotency_key is None:
                raise
            existing = await self._get_event_by_idempotency_key(
                event.household_slug,
                event.idempotency_key,
            )
            if existing is None:
                raise
            return existing, False
        return event_from_record(record), True

    async def _get_event_by_idempotency_key(
        self,
        household_slug: str,
        idempotency_key: str,
    ) -> WebhookEvent | None:
        stmt = select(WebhookEventRecord).where(
            WebhookEventRecord.household_slug == household_slug,
            WebhookEventRecord.idempotency_key == idempotency_key,
        )
        result = await self._session.execute(stmt)
        record = result.scalar_one_or_none()
        return event_from_record(record) if record is not None else None

    async def finalize_event(self, event: WebhookEvent) -> WebhookEvent:
        stmt = select(WebhookEventRecord).where(
            WebhookEventRecord.household_slug == event.household_slug,
            WebhookEventRecord.id == event.id,
        )
        result = await self._session.execute(stmt)
        record = result.scalar_one_or_none()
        if record is None:
            record = event_to_record(event)
            self._session.add(record)
        else:
            record.rule_id = event.rule_id
            record.chore_id = event.chore_id
            record.outcome = event.outcome.value
            record.detail = event.detail
            record.processed_at = event.processed_at
        await self._session.commit()
        return event_from_record(record)

    async def list_events(
        self,
        household_slug: str,
        filters: EventListFilter,
    ) -> tuple[list[WebhookEvent], int]:
        conditions = build_event_list_conditions(household_slug, filters)
        count_stmt = select(func.count()).select_from(WebhookEventRecord).where(*conditions)
        total_result = await self._session.execute(count_stmt)
        total = int(total_result.scalar_one())

        rows_stmt = build_event_list_statement(household_slug, filters)
        rows_result = await self._session.execute(rows_stmt)
        items = [event_from_record(record) for record in rows_result.scalars().all()]
        return items, total

    async def get_settings(self, household_slug: str) -> StoredHomeAssistantSettings | None:
        stmt = select(HomeAssistantSettingsRecord).where(
            HomeAssistantSettingsRecord.household_slug == household_slug,
        )
        result = await self._session.execute(stmt)
        record = result.scalar_one_or_none()
        return settings_from_record(record) if record is not None else None

    async def upsert_settings(
        self,
        settings: StoredHomeAssistantSettings,
    ) -> StoredHomeAssistantSettings:
        stmt = select(HomeAssistantSettingsRecord).where(
            HomeAssistantSettingsRecord.household_slug == settings.household_slug,
        )
        result = await self._session.execute(stmt)
        record = result.scalar_one_or_none()
        if record is None:
            record = settings_to_record(settings)
            self._session.add(record)
        else:
            record.base_url = settings.base_url
            record.callback_enabled = settings.callback_enabled
            record.api_token_encrypted = settings.api_token_encrypted
            record.webhook_secret_encrypted = settings.webhook_secret_encrypted
            record.updated_by = settings.updated_by
            record.updated_at = settings.updated_at
        await self._session.commit()
        return settings_from_record(record)
