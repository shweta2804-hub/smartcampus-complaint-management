"""Identity aggregate: ``Role`` and ``User`` (see DATABASE_SCHEMA.md)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin


class Role(Base, CreatedAtMixin):
    """System role (STUDENT / FACULTY / STAFF / DEPARTMENT_HEAD / …)."""

    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Relationships
    users: Mapped[list[User]] = relationship(back_populates="role")

    def __repr__(self) -> str:
        return f"<Role code={self.code!r}>"


class User(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """A registered system user (student / faculty / staff / admin / …)."""

    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    roll_no: Mapped[str | None] = mapped_column(String(32), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role_id: Mapped[int] = mapped_column(
        SmallInteger,
        ForeignKey("roles.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("departments.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    skills: Mapped[list] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
        index=True,
    )
    last_login_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        # Emails are stored lowercased — enforced here, not just in the app.
        CheckConstraint("email = lower(email)", name="email_lowercase"),
        # Partial index for the hot "active staff of a department" lookup.
        Index(
            "ix_users_active_by_department",
            "department_id",
            postgresql_where=text("is_active"),
        ),
    )

    # Relationships
    role: Mapped[Role] = relationship(back_populates="users")
    department: Mapped[Department | None] = relationship(
        back_populates="users",
        foreign_keys=[department_id],
    )
    headed_departments: Mapped[list[Department]] = relationship(
        back_populates="head",
        foreign_keys="Department.head_user_id",
    )
    reported_complaints: Mapped[list[Complaint]] = relationship(
        back_populates="reporter",
        foreign_keys="Complaint.reported_by",
    )
    assigned_complaints: Mapped[list[Complaint]] = relationship(
        back_populates="assignee",
        foreign_keys="Complaint.assigned_to",
    )
    attachments_uploaded: Mapped[list[ComplaintAttachment]] = relationship(
        back_populates="uploader"
    )
    comments_authored: Mapped[list[ComplaintComment]] = relationship(
        back_populates="author"
    )
    status_history_changes: Mapped[list[ComplaintStatusHistory]] = relationship(
        back_populates="changed_by_user"
    )
    assignments_received: Mapped[list[AssignmentHistory]] = relationship(
        back_populates="assignee",
        foreign_keys="AssignmentHistory.assigned_to",
    )
    assignments_created: Mapped[list[AssignmentHistory]] = relationship(
        back_populates="assigner",
        foreign_keys="AssignmentHistory.assigned_by",
    )
    notifications: Mapped[list[Notification]] = relationship(back_populates="recipient")
    audit_logs: Mapped[list[AuditLog]] = relationship(back_populates="actor")
    refresh_tokens: Mapped[list[RefreshToken]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return f"<User email={self.email!r}>"