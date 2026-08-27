"""Notifications aggregate: ``Notification`` (Phase 13 wires the services)."""

from __future__ import annotations

import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import CreatedAtMixin, UUIDPrimaryKeyMixin


class Notification(Base, UUIDPrimaryKeyMixin, CreatedAtMixin):
    """In-app / email notification for a single recipient."""

    __tablename__ = "notifications"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    type: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    complaint_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("complaints.id", ondelete="CASCADE"), nullable=True
    )
    channel: Mapped[str] = mapped_column(
        String(10), nullable=False, default="IN_APP", server_default="IN_APP"
    )
    is_read: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )

    __table_args__ = (
        CheckConstraint("channel IN ('IN_APP','EMAIL')", name="channel_valid"),
        # Hot per-recipient inbox query (DATABASE_SCHEMA.md).
        Index("ix_notifications_user_read_created", "user_id", "is_read", "created_at"),
    )

    # Relationships
    recipient: Mapped[User] = relationship(back_populates="notifications")
    complaint: Mapped[Complaint | None] = relationship(
        back_populates="notifications"
    )

    def __repr__(self) -> str:
        return f"<Notification user={self.user_id} type={self.type!r}>"