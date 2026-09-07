"""Shared audit-log writer (extracted in Phase 9).

``app/api/v1/complaints.py`` owned the only audit writer until Phase 9; the
assignment service also writes audit rows, so the logic lives here instead —
one writer, no duplication, and no service→router import.
"""

from __future__ import annotations

import ipaddress
import uuid

from fastapi import Request
from sqlalchemy.orm import Session

from app.models.audit import AuditLog


def record_complaint_audit(
    db: Session,
    *,
    user_id: uuid.UUID,
    action: str,
    entity_id: uuid.UUID,
    old_values: dict | None = None,
    new_values: dict | None = None,
    request: Request | None = None,
) -> None:
    """Append an ``audit_logs`` row for a complaint mutation (no sensitive data)."""
    ip = None
    if request is not None and request.client is not None:
        # Only persist values that are actually valid IP addresses (INET column).
        try:
            ip = str(ipaddress.ip_address(request.client.host))
        except ValueError:
            ip = None
    user_agent = (
        request.headers.get("user-agent") if request is not None and request.headers else None
    )
    db.add(
        AuditLog(
            user_id=user_id,
            action=action,
            entity_type="complaint",
            entity_id=str(entity_id),
            old_values=old_values,
            new_values=new_values,
            ip_address=ip,
            user_agent=user_agent,
        )
    )
