"""Complaint aggregate + child aggregates (see DATABASE_SCHEMA.md).

- :class:`Complaint` — core aggregate.
- :class:`ComplaintAttachment` — metadata only; never stores file binaries.
- :class:`AssignmentHistory` — every (re)assignment event.
- :class:`ComplaintComment` — public + internal (staff-only) notes.
- :class:`ComplaintStatusHistory` — append-only status transitions.
- :class:`DuplicateGroup` — master-incident ↔ member grouping.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CHAR,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import SmartPriority, SmartSeverity, SmartStatus
from app.models.enums import smartpriority, smartseverity, smartstatus
from app.models.mixins import CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin


class Complaint(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Core complaint aggregate — the report that flows through the lifecycle."""

    __tablename__ = "complaints"

    ticket_number: Mapped[str] = mapped_column(String(20), nullable=False, unique=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("complaint_categories.id", ondelete="RESTRICT"),
        nullable=True,
    )
    issue: Mapped[str | None] = mapped_column(String(100), nullable=True)
    location: Mapped[str | None] = mapped_column(String(120), nullable=True)
    reported_by: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    department_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"),
        nullable=False,
    )
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    priority: Mapped[SmartPriority] = mapped_column(
        smartpriority,
        nullable=False,
        server_default="MEDIUM",
        default=SmartPriority.MEDIUM,
    )
    priority_score: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2), nullable=True
    )
    priority_elements: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    severity: Mapped[SmartSeverity] = mapped_column(
        smartseverity,
        nullable=False,
        server_default=SmartSeverity.MEDIUM,
        default=SmartSeverity.MEDIUM,
    )
    affected_users_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    status: Mapped[SmartStatus] = mapped_column(
        smartstatus,
        nullable=False,
        server_default=SmartStatus.SUBMITTED,
        default=SmartStatus.SUBMITTED,
    )
    is_duplicate: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    master_incident_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("complaints.id", ondelete="SET NULL"), nullable=True
    )
    sla_rule_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("sla_rules.id", ondelete="SET NULL"), nullable=True
    )
    sla_due_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    first_response_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    escalated_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    feedback_rating: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "affected_users_count >= 1",
            name="affected_users_count_positive",
        ),
        CheckConstraint(
            "feedback_rating IS NULL OR (feedback_rating BETWEEN 1 AND 5)",
            name="feedback_rating_1_5",
        ),
        CheckConstraint(
            "priority_score IS NULL OR (priority_score BETWEEN 0 AND 100)",
            name="priority_score_0_100",
        ),
        # Hot query patterns (DATABASE_SCHEMA.md).
        Index("ix_complaints_status_priority", "status", "priority"),
        Index("ix_complaints_department_status", "department_id", "status"),
        Index("ix_complaints_category_location", "category_id", "location"),
        Index("ix_complaints_reported_by", "reported_by"),
        Index("ix_complaints_assigned_to_status", "assigned_to", "status"),
        Index("ix_complaints_sla_due_at", "sla_due_at"),
        Index("ix_complaints_created_at", "created_at"),
    )

    # Relationships
    category: Mapped[ComplaintCategory | None] = relationship(
        back_populates="complaints"
    )
    reporter: Mapped[User] = relationship(
        back_populates="reported_complaints", foreign_keys=[reported_by]
    )
    department: Mapped[Department] = relationship(back_populates="complaints")
    assignee: Mapped[User | None] = relationship(
        back_populates="assigned_complaints", foreign_keys=[assigned_to]
    )
    sla_rule: Mapped[SlaRule | None] = relationship(back_populates="complaints")
    master_incident: Mapped[Complaint | None] = relationship(
        back_populates="duplicates",
        remote_side="Complaint.id",
        foreign_keys=[master_incident_id],
    )
    duplicates: Mapped[list[Complaint]] = relationship(
        back_populates="master_incident", foreign_keys=[master_incident_id]
    )
    attachments: Mapped[list[ComplaintAttachment]] = relationship(
        back_populates="complaint"
    )
    comments: Mapped[list[ComplaintComment]] = relationship(back_populates="complaint")
    status_entries: Mapped[list[ComplaintStatusHistory]] = relationship(
        back_populates="complaint"
    )
    assignment_history: Mapped[list[AssignmentHistory]] = relationship(
        back_populates="complaint"
    )
    notifications: Mapped[list[Notification]] = relationship(
        back_populates="complaint"
    )
    duplicate_group_memberships: Mapped[list[DuplicateGroup]] = relationship(
        back_populates="master_complaint",
        foreign_keys="DuplicateGroup.master_complaint_id",
    )
    duplicate_membership: Mapped[DuplicateGroup | None] = relationship(
        back_populates="member_complaint",
        foreign_keys="DuplicateGroup.member_complaint_id",
        uselist=False,
    )

    def __repr__(self) -> str:
        return f"<Complaint ticket={self.ticket_number!r} status={self.status}>"


class ComplaintAttachment(Base, UUIDPrimaryKeyMixin, CreatedAtMixin):
    """File metadata only — binaries live in object storage (Phase 6)."""

    __tablename__ = "complaint_attachments"

    complaint_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("complaints.id", ondelete="CASCADE"), nullable=False, index=True
    )
    uploaded_by: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(120), nullable=False)
    storage_provider: Mapped[str] = mapped_column(String(20), nullable=False)
    object_key: Mapped[str] = mapped_column(String(500), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "file_size_bytes >= 0",
            name="file_size_non_negative",
        ),
        # Same file must not be attached twice to one complaint.
        UniqueConstraint(
            "complaint_id", "sha256_hash", name="uq_complaint_attachments_content"
        ),
    )

    # Relationships
    complaint: Mapped[Complaint] = relationship(back_populates="attachments")
    uploader: Mapped[User] = relationship(back_populates="attachments_uploaded")

    def __repr__(self) -> str:
        return f"<ComplaintAttachment key={self.object_key!r}>"


class AssignmentHistory(Base, UUIDPrimaryKeyMixin, CreatedAtMixin):
    """Append-only record of every (re)assignment of a complaint."""

    __tablename__ = "assignment_history"

    complaint_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("complaints.id", ondelete="CASCADE"), nullable=False, index=True
    )
    assigned_to: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    assigned_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    assignment_type: Mapped[str] = mapped_column(
        String(20), nullable=False, default="AUTO", server_default="AUTO"
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="PENDING", server_default="PENDING"
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "assignment_type IN ('AUTO','MANUAL','REASSIGNED','ESCALATION')",
            name="assignment_type_valid",
        ),
        CheckConstraint(
            "status IN ('PENDING','ACCEPTED','REJECTED')",
            name="status_valid",
        ),
    )

    # Relationships
    complaint: Mapped[Complaint] = relationship(back_populates="assignment_history")
    assignee: Mapped[User] = relationship(
        back_populates="assignments_received", foreign_keys=[assigned_to]
    )
    assigner: Mapped[User | None] = relationship(
        back_populates="assignments_created", foreign_keys=[assigned_by]
    )

    def __repr__(self) -> str:
        return f"<AssignmentHistory complaint={self.complaint_id} to={self.assigned_to}>"


class ComplaintComment(Base, UUIDPrimaryKeyMixin, CreatedAtMixin):
    """A (public or staff-internal) note on a complaint."""

    __tablename__ = "complaint_comments"

    complaint_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("complaints.id", ondelete="CASCADE"), nullable=False, index=True
    )
    author_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)
    is_internal: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )

    # Relationships
    complaint: Mapped[Complaint] = relationship(back_populates="comments")
    author: Mapped[User] = relationship(back_populates="comments_authored")

    def __repr__(self) -> str:
        return f"<ComplaintComment complaint={self.complaint_id}>"


class ComplaintStatusHistory(Base, UUIDPrimaryKeyMixin, CreatedAtMixin):
    """Append-only record of complaint status transitions."""

    __tablename__ = "complaint_status_history"

    complaint_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("complaints.id", ondelete="CASCADE"), nullable=False, index=True
    )
    from_status: Mapped[SmartStatus | None] = mapped_column(
        smartstatus, nullable=True
    )
    to_status: Mapped[SmartStatus] = mapped_column(smartstatus, nullable=False)
    changed_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "from_status IS NULL OR to_status IS NULL OR from_status <> to_status",
            name="noop",
        ),
    )

    # Relationships
    complaint: Mapped[Complaint] = relationship(back_populates="status_entries")
    changed_by_user: Mapped[User | None] = relationship(
        back_populates="status_history_changes"
    )


class DuplicateGroup(Base, UUIDPrimaryKeyMixin, CreatedAtMixin):
    """Master-incident ↔ member grouping (Phase 10 duplicate detection)."""

    __tablename__ = "duplicate_groups"

    master_complaint_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("complaints.id", ondelete="CASCADE"), nullable=False, index=True
    )
    member_complaint_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("complaints.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    similarity_score: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    matched_by: Mapped[str] = mapped_column(
        String(20), nullable=False, default="RULE", server_default="RULE"
    )

    __table_args__ = (
        CheckConstraint(
            "similarity_score BETWEEN 0 AND 1",
            name="similarity_0_1",
        ),
        CheckConstraint(
            "master_complaint_id <> member_complaint_id",
            name="master_not_member",
        ),
        CheckConstraint(
            "matched_by IN ('RULE','JACCARD','TFIDF','EMBEDDING','MANUAL')",
            name="matched_by_valid",
        ),
    )

    # Relationships
    master_complaint: Mapped[Complaint] = relationship(
        back_populates="duplicate_group_memberships",
        foreign_keys=[master_complaint_id],
    )
    member_complaint: Mapped[Complaint] = relationship(
        back_populates="duplicate_membership", foreign_keys=[member_complaint_id]
    )

    def __repr__(self) -> str:
        return f"<DuplicateGroup member={self.member_complaint_id}>"