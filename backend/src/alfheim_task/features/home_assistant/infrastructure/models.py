"""SQLAlchemy 2.x ORM models for Home Assistant automation rules and webhook events."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from alfheim_task.core.database import Base


class AutomationRuleRecord(Base):
    """Persistent household-scoped mapping from a Home Assistant external_key to a chore."""

    __tablename__ = "ha_automation_rules"
    __table_args__ = (
        UniqueConstraint(
            "household_slug",
            "external_key",
            name="uq_ha_automation_rules_household_external_key",
        ),
        CheckConstraint(
            "trigger_action IN ('ensure_open', 'reopen_only')",
            name="trigger_action_valid",
        ),
        CheckConstraint(
            "default_priority IN ('low', 'medium', 'high')",
            name="default_priority_valid",
        ),
        CheckConstraint(
            "default_due_offset_minutes IS NULL OR default_due_offset_minutes >= 0",
            name="default_due_offset_non_negative",
        ),
        CheckConstraint(
            "callback_type IN ('none', 'webhook', 'service')",
            name="callback_type_valid",
        ),
        CheckConstraint(
            "(callback_type = 'none' AND callback_webhook_id IS NULL "
            "AND callback_service_domain IS NULL AND callback_service_name IS NULL) OR "
            "(callback_type = 'webhook' AND callback_webhook_id IS NOT NULL "
            "AND callback_service_domain IS NULL AND callback_service_name IS NULL) OR "
            "(callback_type = 'service' AND callback_webhook_id IS NULL "
            "AND callback_service_domain IS NOT NULL AND callback_service_name IS NOT NULL)",
            name="callback_target_consistent",
        ),
        CheckConstraint(
            "last_callback_status IS NULL OR "
            "last_callback_status IN ('succeeded', 'failed', 'skipped')",
            name="last_callback_status_valid",
        ),
        Index(
            "ix_ha_automation_rules_household_chore_id",
            "household_slug",
            "chore_id",
        ),
        Index(
            "ix_ha_automation_rules_household_enabled",
            "household_slug",
            "enabled",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    household_slug: Mapped[str] = mapped_column(String(64), nullable=False)
    external_key: Mapped[str] = mapped_column(String(128), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=text("true"),
    )
    chore_id: Mapped[UUID | None] = mapped_column(
        Uuid,
        ForeignKey("chores.id", ondelete="SET NULL"),
        nullable=True,
    )
    trigger_action: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        server_default=text("'ensure_open'"),
    )
    default_title: Mapped[str] = mapped_column(String(200), nullable=False)
    default_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    default_priority: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        server_default=text("'medium'"),
    )
    default_assignee: Mapped[str | None] = mapped_column(String(100), nullable=True)
    default_due_offset_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    callback_type: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        server_default=text("'none'"),
    )
    callback_webhook_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    callback_service_domain: Mapped[str | None] = mapped_column(String(64), nullable=True)
    callback_service_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    callback_payload: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    last_triggered_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    last_callback_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    last_callback_status: Mapped[str | None] = mapped_column(String(24), nullable=True)
    created_by: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class WebhookEventRecord(Base):
    """Idempotency ledger and audit record for inbound Home Assistant webhook triggers."""

    __tablename__ = "ha_webhook_events"
    __table_args__ = (
        UniqueConstraint(
            "household_slug",
            "idempotency_key",
            name="uq_ha_webhook_events_household_idempotency_key",
        ),
        CheckConstraint(
            "outcome IN ('pending', 'created', 'reopened', 'updated', 'noop', 'skipped', 'failed')",
            name="outcome_valid",
        ),
        Index(
            "ix_ha_webhook_events_household_received_at",
            "household_slug",
            "received_at",
        ),
        Index(
            "ix_ha_webhook_events_household_external_key",
            "household_slug",
            "external_key",
            "received_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    household_slug: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(160), nullable=True)
    external_key: Mapped[str] = mapped_column(String(128), nullable=False)
    rule_id: Mapped[UUID | None] = mapped_column(
        Uuid,
        ForeignKey("ha_automation_rules.id", ondelete="SET NULL"),
        nullable=True,
    )
    chore_id: Mapped[UUID | None] = mapped_column(
        Uuid,
        ForeignKey("chores.id", ondelete="SET NULL"),
        nullable=True,
    )
    source: Mapped[str] = mapped_column(String(100), nullable=False)
    outcome: Mapped[str] = mapped_column(String(24), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class HomeAssistantSettingsRecord(Base):
    """Household-scoped Home Assistant connection overrides with encrypted credentials."""

    __tablename__ = "ha_integration_settings"

    household_slug: Mapped[str] = mapped_column(String(64), primary_key=True)
    base_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    callback_enabled: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    api_token_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    webhook_secret_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_by: Mapped[str] = mapped_column(String(100), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
