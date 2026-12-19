import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class OptimizationSettings(Base):
    """Optional user-level budget target and optimization goal for Module 7."""

    __tablename__ = "optimization_settings"
    __table_args__ = (
        CheckConstraint(
            "target_monthly_budget IS NULL OR target_monthly_budget >= 0",
            name="target_budget_non_negative",
        ),
        CheckConstraint(
            "goal IN ('balanced','aggressive','conservative')",
            name="optimization_goal_valid",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    target_monthly_budget: Mapped[Decimal | None] = mapped_column(Numeric(15, 2), nullable=True)
    goal: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="balanced",
        server_default=text("'balanced'"),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    def __repr__(self) -> str:
        return (
            f"OptimizationSettings(id={self.id!s}, user_id={self.user_id!s}, "
            f"goal={self.goal!r})"
        )


class SubscriptionPreference(Base):
    """Optional per-subscription usage signal, priority, and keep-pin for Module 7."""

    __tablename__ = "subscription_preferences"
    __table_args__ = (
        CheckConstraint(
            "usage_level IN ('frequent','occasional','rarely','unused','unknown')",
            name="usage_level_valid",
        ),
        CheckConstraint(
            "priority IS NULL OR priority IN ('essential','nice_to_have','low_priority')",
            name="priority_valid",
        ),
        UniqueConstraint("user_id", "merchant", name="uq_subscription_preferences_user_merchant"),
        Index("ix_subscription_preferences_user_id", "user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    merchant: Mapped[str] = mapped_column(String(255), nullable=False)
    usage_level: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="unknown",
        server_default=text("'unknown'"),
    )
    priority: Mapped[str | None] = mapped_column(String(20), nullable=True)
    keep: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    def __repr__(self) -> str:
        return (
            f"SubscriptionPreference(id={self.id!s}, user_id={self.user_id!s}, "
            f"merchant={self.merchant!r}, usage_level={self.usage_level!r}, keep={self.keep!r})"
        )
