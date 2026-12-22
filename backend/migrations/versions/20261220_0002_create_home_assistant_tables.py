"""Create Home Assistant automation rules and webhook events tables.

Revision ID: 20261220_0002
Revises: 20261219_0001
Create Date: 2026-12-20 12:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261220_0002"
down_revision: str | Sequence[str] | None = "20261219_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ha_automation_rules",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("household_slug", sa.String(length=64), nullable=False),
        sa.Column("external_key", sa.String(length=128), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column(
            "enabled",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column("chore_id", sa.Uuid(), nullable=True),
        sa.Column(
            "trigger_action",
            sa.String(length=24),
            server_default=sa.text("'ensure_open'"),
            nullable=False,
        ),
        sa.Column("default_title", sa.String(length=200), nullable=False),
        sa.Column("default_description", sa.Text(), nullable=True),
        sa.Column(
            "default_priority",
            sa.String(length=16),
            server_default=sa.text("'medium'"),
            nullable=False,
        ),
        sa.Column("default_assignee", sa.String(length=100), nullable=True),
        sa.Column("default_due_offset_minutes", sa.Integer(), nullable=True),
        sa.Column(
            "callback_type",
            sa.String(length=24),
            server_default=sa.text("'none'"),
            nullable=False,
        ),
        sa.Column("callback_webhook_id", sa.String(length=128), nullable=True),
        sa.Column("callback_service_domain", sa.String(length=64), nullable=True),
        sa.Column("callback_service_name", sa.String(length=64), nullable=True),
        sa.Column("callback_payload", sa.JSON(), nullable=True),
        sa.Column("last_triggered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_callback_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_callback_status", sa.String(length=24), nullable=True),
        sa.Column("created_by", sa.String(length=100), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "trigger_action IN ('ensure_open', 'reopen_only')",
            name=op.f("ck_ha_automation_rules_trigger_action_valid"),
        ),
        sa.CheckConstraint(
            "default_priority IN ('low', 'medium', 'high')",
            name=op.f("ck_ha_automation_rules_default_priority_valid"),
        ),
        sa.CheckConstraint(
            "default_due_offset_minutes IS NULL OR default_due_offset_minutes >= 0",
            name=op.f("ck_ha_automation_rules_default_due_offset_non_negative"),
        ),
        sa.CheckConstraint(
            "callback_type IN ('none', 'webhook', 'service')",
            name=op.f("ck_ha_automation_rules_callback_type_valid"),
        ),
        sa.CheckConstraint(
            "(callback_type = 'none' AND callback_webhook_id IS NULL "
            "AND callback_service_domain IS NULL AND callback_service_name IS NULL) OR "
            "(callback_type = 'webhook' AND callback_webhook_id IS NOT NULL "
            "AND callback_service_domain IS NULL AND callback_service_name IS NULL) OR "
            "(callback_type = 'service' AND callback_webhook_id IS NULL "
            "AND callback_service_domain IS NOT NULL AND callback_service_name IS NOT NULL)",
            name=op.f("ck_ha_automation_rules_callback_target_consistent"),
        ),
        sa.CheckConstraint(
            "last_callback_status IS NULL OR "
            "last_callback_status IN ('succeeded', 'failed', 'skipped')",
            name=op.f("ck_ha_automation_rules_last_callback_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["chore_id"],
            ["chores.id"],
            name=op.f("fk_ha_automation_rules_chore_id_chores"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ha_automation_rules")),
        sa.UniqueConstraint(
            "household_slug",
            "external_key",
            name="uq_ha_automation_rules_household_external_key",
        ),
    )
    op.create_index(
        "ix_ha_automation_rules_household_chore_id",
        "ha_automation_rules",
        ["household_slug", "chore_id"],
        unique=False,
    )
    op.create_index(
        "ix_ha_automation_rules_household_enabled",
        "ha_automation_rules",
        ["household_slug", "enabled"],
        unique=False,
    )

    op.create_table(
        "ha_webhook_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("household_slug", sa.String(length=64), nullable=False),
        sa.Column("idempotency_key", sa.String(length=160), nullable=True),
        sa.Column("external_key", sa.String(length=128), nullable=False),
        sa.Column("rule_id", sa.Uuid(), nullable=True),
        sa.Column("chore_id", sa.Uuid(), nullable=True),
        sa.Column("source", sa.String(length=100), nullable=False),
        sa.Column("outcome", sa.String(length=24), nullable=False),
        sa.Column("payload_hash", sa.String(length=64), nullable=False),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "outcome IN ('pending', 'created', 'reopened', 'updated', 'noop', 'skipped', 'failed')",
            name=op.f("ck_ha_webhook_events_outcome_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["rule_id"],
            ["ha_automation_rules.id"],
            name=op.f("fk_ha_webhook_events_rule_id_ha_automation_rules"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["chore_id"],
            ["chores.id"],
            name=op.f("fk_ha_webhook_events_chore_id_chores"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ha_webhook_events")),
        sa.UniqueConstraint(
            "household_slug",
            "idempotency_key",
            name="uq_ha_webhook_events_household_idempotency_key",
        ),
    )
    op.create_index(
        "ix_ha_webhook_events_household_received_at",
        "ha_webhook_events",
        ["household_slug", "received_at"],
        unique=False,
    )
    op.create_index(
        "ix_ha_webhook_events_household_external_key",
        "ha_webhook_events",
        ["household_slug", "external_key", "received_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_ha_webhook_events_household_external_key",
        table_name="ha_webhook_events",
    )
    op.drop_index(
        "ix_ha_webhook_events_household_received_at",
        table_name="ha_webhook_events",
    )
    op.drop_table("ha_webhook_events")

    op.drop_index(
        "ix_ha_automation_rules_household_enabled",
        table_name="ha_automation_rules",
    )
    op.drop_index(
        "ix_ha_automation_rules_household_chore_id",
        table_name="ha_automation_rules",
    )
    op.drop_table("ha_automation_rules")
