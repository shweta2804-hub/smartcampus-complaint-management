"""Dashboard endpoints (Phase 14)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.v1.complaints import _apply_rbac_scope
from app.api.v1.dependencies import require_authenticated_user
from app.core import permissions
from app.db.session import get_db
from app.models.complaint import Complaint
from app.models.enums import SmartStatus
from app.models.identity import User
from app.models.organization import Department
from app.schemas.dashboard import (
    AdminDashboardOut,
    SlaRiskItem,
    StaffDashboardOut,
    StudentDashboardOut,
)
from app.services.dashboard_service import count_by_status, sla_risk_rows

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


def _scoped_stmt(current: User):
    stmt = (
        select(Complaint)
        .options(
            selectinload(Complaint.category),
            selectinload(Complaint.department),
            selectinload(Complaint.reporter),
            selectinload(Complaint.attachments),
        )
        .order_by(Complaint.created_at.desc())
    )
    return _apply_rbac_scope(current, stmt)


def _risk_items(rows: list[Complaint]) -> list[SlaRiskItem]:
    now = datetime.now(timezone.utc)
    items: list[SlaRiskItem] = []
    for complaint in rows:
        due = complaint.sla_due_at
        items.append(
            SlaRiskItem(
                id=complaint.id,
                ticket_number=complaint.ticket_number,
                title=complaint.title,
                status=complaint.status,
                priority=complaint.priority,
                sla_due_at=due,
                overdue=due is not None and due < now,
                assigned_to_name=(
                    complaint.assignee.full_name
                    if complaint.assignee is not None
                    else None
                ),
            )
        )
    return items


@router.get("/student", response_model=StudentDashboardOut)
def student_dashboard(
    db: Session = Depends(get_db),
    current: User = Depends(require_authenticated_user),
) -> StudentDashboardOut:
    """The caller's own complaints (reported_by = me)."""
    stmt = _scoped_stmt(current).where(Complaint.reported_by == current.id)
    counts = count_by_status(db, stmt)
    risk = sla_risk_rows(db, stmt, limit=5)
    return StudentDashboardOut(
        total=counts["total"],
        open=counts["open"],
        resolved=counts["resolved"],
        escalated=counts["escalated"],
        sla_risk=_risk_items(risk),
    )


@router.get("/staff", response_model=StaffDashboardOut)
def staff_dashboard(
    db: Session = Depends(get_db),
    current: User = Depends(require_authenticated_user),
) -> StaffDashboardOut:
    """The caller's work queue (assigned_to = me)."""
    stmt = _scoped_stmt(current).where(Complaint.assigned_to == current.id)
    counts = count_by_status(db, stmt)
    risk = sla_risk_rows(db, stmt, limit=10)
    return StaffDashboardOut(
        total=counts["total"],
        open=counts["open"],
        resolved=counts["resolved"],
        escalated=counts["escalated"],
        sla_risk=_risk_items(risk),
    )


@router.get("/admin", response_model=AdminDashboardOut)
def admin_dashboard(
    department_id: uuid.UUID | None = Query(default=None),
    db: Session = Depends(get_db),
    current: User = Depends(require_authenticated_user),
) -> AdminDashboardOut:
    """Department/college overview (heads see their scope; ADMIN may narrow)."""
    stmt = _scoped_stmt(current)
    if current.role.code == permissions.DEPARTMENT_HEAD:
        stmt = stmt.where(Complaint.department_id == current.department_id)
    elif department_id is not None:
        stmt = stmt.where(Complaint.department_id == department_id)
    counts = count_by_status(db, stmt)
    sub = stmt.order_by(None).subquery()
    unassigned = (
        db.scalar(
            select(func.count())
            .select_from(sub)
            .where(
                sub.c.assigned_to.is_(None),
                sub.c.status.in_(
                    [
                        SmartStatus.SUBMITTED.value,
                        SmartStatus.CLASSIFIED.value,
                        SmartStatus.ASSIGNED.value,
                        SmartStatus.IN_PROGRESS.value,
                    ]
                ),
            )
        )
        or 0
    )
    risk = sla_risk_rows(db, stmt, limit=10)
    dept_stmt = (
        select(Department.name, func.count(Complaint.id))
        .join(Complaint, Complaint.department_id == Department.id)
        .where(
            Complaint.status.in_(
                [
                    SmartStatus.SUBMITTED,
                    SmartStatus.CLASSIFIED,
                    SmartStatus.ASSIGNED,
                    SmartStatus.IN_PROGRESS,
                    SmartStatus.ESCALATED,
                ]
            )
        )
    )
    if current.role.code == permissions.DEPARTMENT_HEAD:
        dept_stmt = dept_stmt.where(Department.id == current.department_id)
    elif department_id is not None:
        dept_stmt = dept_stmt.where(Department.id == department_id)
    dept_rows = db.execute(
        dept_stmt.group_by(Department.name).order_by(func.count(Complaint.id).desc())
    ).all()
    return AdminDashboardOut(
        total=counts["total"],
        open=counts["open"],
        resolved=counts["resolved"],
        escalated=counts["escalated"],
        unassigned_open=unassigned,
        sla_risk=_risk_items(risk),
        open_by_department=[
            {"department": name, "open": count} for name, count in dept_rows
        ],
    )

