"""SQLAlchemy ORM models — one file per aggregate (ARCHITECTURE.md §5).

Importing this package registers every model on ``Base.metadata`` so that
Alembic autogenerate and ``Base.metadata.create_all`` see the full schema.
"""

from __future__ import annotations

from app.models.audit import AuditLog
from app.models.auth import RefreshToken
from app.models.complaint import (
    AssignmentHistory,
    Complaint,
    ComplaintAttachment,
    ComplaintComment,
    ComplaintStatusHistory,
    DuplicateGroup,
)
from app.models.identity import Role, User
from app.models.organization import ComplaintCategory, Department
from app.models.notification import Notification
from app.models.sla import SlaRule

__all__ = [
    "Role",
    "User",
    "Department",
    "ComplaintCategory",
    "Complaint",
    "ComplaintAttachment",
    "AssignmentHistory",
    "ComplaintComment",
    "ComplaintStatusHistory",
    "SlaRule",
    "Notification",
    "DuplicateGroup",
    "AuditLog",
    "RefreshToken",
]