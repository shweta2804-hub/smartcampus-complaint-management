"""Audit-log read endpoints (Phase 15).

Visibility rule (mirrors the complaint RBAC, one line per role):
- ADMIN sees every row.
- STAFF / DEPARTMENT_HEAD see rows for complaints in their department (or
  reported by them) plus every row where they are the actor.
- PBL_COORDINATOR sees PBL_MANAGEMENT complaints (or own) plus own actions.
- STUDENT / FACULTY see rows for complaints they reported plus own actions.

Non-complaint rows (users, SLA rules, …) are only visible to their actor and
to ADMIN — nobody else can browse system-level history.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import String, and_, cast, func, or_, select, true
from sqlalchemy.orm import Session, selectinload

from app.api.v1.dependencies import require_authenticated_user
from app.core import permissions
from app.db.session import get_db
from app.models.audit import AuditLog
from app.models.complaint import Complaint
from app.models.identity import User
from app.models.organization import Department
from app.schemas.audit import AuditLogOut, AuditPage

router = APIRouter(prefix="/audit", tags=["audit"])

COMPLAINT_ENTITY = "complaint"  # entity_type written by the shared audit writer


def _complaint_scope(user: User):
    """The complaint-visibility condition, identical to the list endpoint."""
    role = user.role.code
    if role == permissions.ADMIN:
        return true()
    if role in (permissions.STAFF, permissions.DEPARTMENT_HEAD):
        condition = Complaint.reported_by == user.id
        if user.department_id is not None:
            condition = or_(condition, Complaint.department_id == user.department_id)
        return condition
    if role == permissions.PBL_COORDINATOR:
        pbl_department_ids = select(Department.id).where(Department.code == "PBL_MANAGEMENT")
        return or_(
            Complaint.reported_by == user.id,
            Complaint.department_id.in_(pbl_department_ids),
        )
    return Complaint.reported_by == user.id


def _visibility_condition(user: User):
    """Which audit rows the caller may read."""
    if user.role.code == permissions.ADMIN:
        return true()
    own_complaints = and_(
        AuditLog.entity_type == COMPLAINT_ENTITY,
        AuditLog.entity_id.in_(
            select(cast(Complaint.id, String)).where(_complaint_scope(user))
        ),
    )
    return or_(AuditLog.user_id == user.id, own_complaints)


@router.get("", response_model=AuditPage)
def list_audit(
    entity_type: str | None = Query(default=None),
    entity_id: str | None = Query(default=None),
    action: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current: User = Depends(require_authenticated_user),
) -> AuditPage:
    """Newest-first audit page, filtered and scoped to the caller."""
    stmt = select(AuditLog).where(_visibility_condition(current))
    if entity_type is not None:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    if entity_id is not None:
        stmt = stmt.where(AuditLog.entity_id == entity_id)
    if action is not None:
        stmt = stmt.where(AuditLog.action == action)

    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    rows = db.scalars(
        stmt.options(selectinload(AuditLog.actor))
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return AuditPage(
        items=[
            AuditLogOut(
                id=row.id,
                action=row.action,
                entity_type=row.entity_type,
                entity_id=row.entity_id,
                actor_name=row.actor.full_name if row.actor is not None else None,
                old_values=row.old_values,
                new_values=row.new_values,
                # PostgreSQL INET round-trips as ipaddress.IPv4Address/IPv6Address
                # (psycopg); the API contract is a string. Coerce on the way out.
                ip_address=str(row.ip_address) if row.ip_address is not None else None,
                user_agent=row.user_agent,
                created_at=row.created_at,
            )
            for row in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
    )
