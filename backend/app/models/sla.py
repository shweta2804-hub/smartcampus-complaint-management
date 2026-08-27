"""SLA aggregate: ``SlaRule`` (see DATABASE_SCHEMA.md)."""

from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Numeric,
    SmallInteger,
    String,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import SmartPriority, smartpriority
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class SlaRule(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """SLA matrix: a resolution window keyed by (optional category, priority)."""

    __tablename__ = "sla_rules"

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("complaint_categories.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    priority: Mapped[SmartPriority] = mapped_column(smartpriority, nullable=False)
    resolve_within_hours: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    warning_at_pct: Mapped[Decimal] = mapped_column(
        Numeric(3, 2), nullable=False, default=Decimal("0.80"), server_default="0.80"
    )
    escalate_after_hours: Mapped[Decimal | None] = mapped_column(
        Numeric(6, 2), nullable=True
    )
    escalation_target_role_id: Mapped[int | None] = mapped_column(
        SmallInteger, ForeignKey("roles.id", ondelete="RESTRICT"), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )

    __table_args__ = (
        CheckConstraint(
            "resolve_within_hours > 0",
            name="resolve_within_hours_positive",
        ),
        CheckConstraint(
            "warning_at_pct > 0 AND warning_at_pct <= 1",
            name="warning_at_pct_range",
        ),
        CheckConstraint(
            "escalate_after_hours IS NULL OR escalate_after_hours > 0",
            name="escalate_after_hours_positive",
        ),
        # Lookup order: category-specific → priority-only (NULL category).
        Index("ix_sla_rules_category_priority", "category_id", "priority"),
    )

    # Relationships
    category: Mapped[ComplaintCategory | None] = relationship(
        back_populates="sla_rules"
    )
    complaints: Mapped[list[Complaint]] = relationship(back_populates="sla_rule")

    def __repr__(self) -> str:
        return f"<SlaRule {self.name!r} {self.priority}>"