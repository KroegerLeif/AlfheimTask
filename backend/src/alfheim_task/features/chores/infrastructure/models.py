"""SQLAlchemy 2.x ORM models for household chores and completion history."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from alfheim_task.core.database import Base


class ChoreRecord(Base):
    """Persistent household-scoped chore record."""

    __tablename__ = "chores"
    __table_args__ = (
        CheckConstraint(
            "status IN ('open', 'completed', 'archived')",
            name="status_valid",
        ),
        CheckConstraint(
            "priority IN ('low', 'medium', 'high')",
            name="priority_valid",
        ),
        CheckConstraint(
            "recurrence_type IN ('none', 'daily', 'weekly', 'monthly', 'interval_days')",
            name="recurrence_type_valid",
        ),
        CheckConstraint(
            "recurrence_anchor IN ('due_at', 'completed_at')",
            name="recurrence_anchor_valid",
        ),
        CheckConstraint(
            "recurrence_interval >= 1",
            name="recurrence_interval_positive",
        ),
        CheckConstraint(
            "recurrence_day_of_month IS NULL OR "
            "(recurrence_day_of_month >= 1 AND recurrence_day_of_month <= 31)",
            name="recurrence_day_of_month_range",
        ),
        CheckConstraint(
            "completion_count >= 0",
            name="completion_count_non_negative",
        ),
        Index("ix_chores_household_status_due_at", "household_slug", "status", "due_at"),
        Index("ix_chores_household_assignee", "household_slug", "assignee"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    household_slug: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        server_default=text("'open'"),
    )
    priority: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        server_default=text("'medium'"),
    )
    assignee: Mapped[str | None] = mapped_column(String(100), nullable=True)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    recurrence_type: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        server_default=text("'none'"),
    )
    recurrence_interval: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default=text("1"),
    )
    recurrence_weekdays: Mapped[list[int] | None] = mapped_column(JSON, nullable=True)
    recurrence_day_of_month: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    recurrence_anchor: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        server_default=text("'due_at'"),
    )
    last_completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    last_completed_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    completion_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default=text("0"),
    )
    created_by: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ChoreCompletionRecord(Base):
    """Append-only audit record for each chore completion event."""

    __tablename__ = "chore_completions"
    __table_args__ = (
        Index(
            "ix_chore_completions_household_chore_completed_at",
            "household_slug",
            "chore_id",
            "completed_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    chore_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("chores.id", ondelete="CASCADE"),
        nullable=False,
    )
    household_slug: Mapped[str] = mapped_column(String(64), nullable=False)
    completed_by: Mapped[str] = mapped_column(String(100), nullable=False)
    completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    previous_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
