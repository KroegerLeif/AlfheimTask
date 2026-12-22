"""Create household-scoped encrypted Home Assistant integration settings table.

Revision ID: 20261222_0003
Revises: 20261220_0002
Create Date: 2026-12-22 17:15:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261222_0003"
down_revision: str | Sequence[str] | None = "20261220_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ha_integration_settings",
        sa.Column("household_slug", sa.String(length=64), nullable=False),
        sa.Column("base_url", sa.String(length=512), nullable=True),
        sa.Column("callback_enabled", sa.Boolean(), nullable=True),
        sa.Column("api_token_encrypted", sa.Text(), nullable=True),
        sa.Column("webhook_secret_encrypted", sa.Text(), nullable=True),
        sa.Column("updated_by", sa.String(length=100), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("household_slug", name=op.f("pk_ha_integration_settings")),
    )


def downgrade() -> None:
    op.drop_table("ha_integration_settings")
