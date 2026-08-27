"""Organization aggregate: ``Department`` and ``ComplaintCategory``."""

from __future__ import annotations

import uuid

from sqlalchemy import Boolean, ForeignKey, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class Department(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Service department that resolves complaints (routing destination)."""

    __tablename__ = "departments"

    name: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    code: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    head_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )

    # Relationships
    head: Mapped[User | None] = relationship(
        back_populates="headed_departments",
        foreign_keys=[head_user_id],
    )
    # Two FK paths exist between departments and users (head_user_id and
    # users.department_id), so this leg must name its join column explicitly.
    users: Mapped[list[User]] = relationship(
        back_populates="department",
        foreign_keys="User.department_id",
    )
    complaints: Mapped[list[Complaint]] = relationship(back_populates="department")
    default_categories: Mapped[list[ComplaintCategory]] = relationship(
        back_populates="default_department"
    )

    def __repr__(self) -> str:
        return f"<Department code={self.code!r}>"


class ComplaintCategory(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Complaint category used by the Smart Engine classification (Phase 7)."""

    __tablename__ = "complaint_categories"

    code: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    default_department_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )

    # Relationships
    default_department: Mapped[Department] = relationship(
        back_populates="default_categories"
    )
    complaints: Mapped[list[Complaint]] = relationship(back_populates="category")
    sla_rules: Mapped[list[SlaRule]] = relationship(back_populates="category")

    def __repr__(self) -> str:
        return f"<ComplaintCategory code={self.code!r}>"