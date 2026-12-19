"""Add optimization_settings and subscription_preferences tables for Module 7.

Revision ID: 0004_optimization_prefs
Revises: 0003_add_duplicate_rows
Create Date: 2026-12-19 20:55:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0004_optimization_prefs"
down_revision: Union[str, None] = "0003_add_duplicate_rows"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "optimization_settings",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("target_monthly_budget", sa.Numeric(precision=15, scale=2), nullable=True),
        sa.Column(
            "goal",
            sa.String(length=20),
            server_default=sa.text("'balanced'"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "target_monthly_budget IS NULL OR target_monthly_budget >= 0",
            name=op.f("ck_optimization_settings_target_budget_non_negative"),
        ),
        sa.CheckConstraint(
            "goal IN ('balanced','aggressive','conservative')",
            name=op.f("ck_optimization_settings_optimization_goal_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_optimization_settings_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_optimization_settings")),
        sa.UniqueConstraint("user_id", name=op.f("uq_optimization_settings_user_id")),
    )

    op.create_table(
        "subscription_preferences",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("merchant", sa.String(length=255), nullable=False),
        sa.Column(
            "usage_level",
            sa.String(length=20),
            server_default=sa.text("'unknown'"),
            nullable=False,
        ),
        sa.Column("priority", sa.String(length=20), nullable=True),
        sa.Column(
            "keep",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "usage_level IN ('frequent','occasional','rarely','unused','unknown')",
            name=op.f("ck_subscription_preferences_usage_level_valid"),
        ),
        sa.CheckConstraint(
            "priority IS NULL OR priority IN ('essential','nice_to_have','low_priority')",
            name=op.f("ck_subscription_preferences_priority_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_subscription_preferences_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_subscription_preferences")),
        sa.UniqueConstraint(
            "user_id",
            "merchant",
            name="uq_subscription_preferences_user_merchant",
        ),
    )
    op.create_index(
        "ix_subscription_preferences_user_id",
        "subscription_preferences",
        ["user_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_subscription_preferences_user_id", table_name="subscription_preferences")
    op.drop_table("subscription_preferences")
    op.drop_table("optimization_settings")
