"""Create household chores and chore_completions tables.

Revision ID: 20261219_0001
Revises:
Create Date: 2026-12-19 15:30:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261219_0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "chores",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("household_slug", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "status",
            sa.String(length=24),
            server_default=sa.text("'open'"),
            nullable=False,
        ),
        sa.Column(
            "priority",
            sa.String(length=16),
            server_default=sa.text("'medium'"),
            nullable=False,
        ),
        sa.Column("assignee", sa.String(length=100), nullable=True),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "recurrence_type",
            sa.String(length=24),
            server_default=sa.text("'none'"),
            nullable=False,
        ),
        sa.Column(
            "recurrence_interval",
            sa.Integer(),
            server_default=sa.text("1"),
            nullable=False,
        ),
        sa.Column("recurrence_weekdays", sa.JSON(), nullable=True),
        sa.Column("recurrence_day_of_month", sa.SmallInteger(), nullable=True),
        sa.Column(
            "recurrence_anchor",
            sa.String(length=24),
            server_default=sa.text("'due_at'"),
            nullable=False,
        ),
        sa.Column("last_completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_completed_by", sa.String(length=100), nullable=True),
        sa.Column(
            "completion_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("created_by", sa.String(length=100), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('open', 'completed', 'archived')",
            name=op.f("ck_chores_status_valid"),
        ),
        sa.CheckConstraint(
            "priority IN ('low', 'medium', 'high')",
            name=op.f("ck_chores_priority_valid"),
        ),
        sa.CheckConstraint(
            "recurrence_type IN ('none', 'daily', 'weekly', 'monthly', 'interval_days')",
            name=op.f("ck_chores_recurrence_type_valid"),
        ),
        sa.CheckConstraint(
            "recurrence_anchor IN ('due_at', 'completed_at')",
            name=op.f("ck_chores_recurrence_anchor_valid"),
        ),
        sa.CheckConstraint(
            "recurrence_interval >= 1",
            name=op.f("ck_chores_recurrence_interval_positive"),
        ),
        sa.CheckConstraint(
            "recurrence_day_of_month IS NULL OR "
            "(recurrence_day_of_month >= 1 AND recurrence_day_of_month <= 31)",
            name=op.f("ck_chores_recurrence_day_of_month_range"),
        ),
        sa.CheckConstraint(
            "completion_count >= 0",
            name=op.f("ck_chores_completion_count_non_negative"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chores")),
    )
    op.create_index(
        "ix_chores_household_status_due_at",
        "chores",
        ["household_slug", "status", "due_at"],
        unique=False,
    )
    op.create_index(
        "ix_chores_household_assignee",
        "chores",
        ["household_slug", "assignee"],
        unique=False,
    )

    op.create_table(
        "chore_completions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("chore_id", sa.Uuid(), nullable=False),
        sa.Column("household_slug", sa.String(length=64), nullable=False),
        sa.Column("completed_by", sa.String(length=100), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("previous_due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["chore_id"],
            ["chores.id"],
            name=op.f("fk_chore_completions_chore_id_chores"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chore_completions")),
    )
    op.create_index(
        "ix_chore_completions_household_chore_completed_at",
        "chore_completions",
        ["household_slug", "chore_id", "completed_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_chore_completions_household_chore_completed_at",
        table_name="chore_completions",
    )
    op.drop_table("chore_completions")
    op.drop_index("ix_chores_household_assignee", table_name="chores")
    op.drop_index("ix_chores_household_status_due_at", table_name="chores")
    op.drop_table("chores")
