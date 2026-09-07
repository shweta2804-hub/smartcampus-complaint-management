"""Complaint routing + staff assignment orchestration (Phase 9).

Keeps workflow logic out of the API routers: the router checks *who* may call
(RBAC), this service checks *what* is valid (department/staff relationships),
routes the complaint and records history + audit rows.

Decisions are delegated to the pure Smart-Engine modules so they stay easy to
explain and test:

- routing   → :class:`app.smart.routing_engine.RoutingEngine`
- selection → :class:`app.smart.assignment_engine.AssignmentEngine`

Assignment modes (``POST /complaints/{id}/assign``):

- **AUTO** — ``assignee_id`` omitted: route the complaint to its category's
  default department (moving it only if it was filed elsewhere), then assign
  the least-busy active STAFF member of that department.
- **MANUAL** — ``assignee_id`` given, complaint unassigned.
- **REASSIGNED** — ``assignee_id`` given, complaint already assigned.

Manual assignment never moves a complaint between departments — that stays an
explicit management decision (Phase 5 update endpoint).
"""

from __future__ import annotations

import uuid

from fastapi import HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import permissions
from app.models.complaint import AssignmentHistory, Complaint, ComplaintStatusHistory
from app.models.enums import SmartStatus
from app.models.identity import Role, User
from app.models.organization import ComplaintCategory, Department
from app.schemas.assignments import StaffWorkloadOut
from app.services.audit import record_complaint_audit
from app.smart.assignment_engine import AssignmentEngine, StaffCandidate
from app.smart.routing_engine import RoutingEngine

# Statuses that count as "open work" for workload balancing. RESOLVED,
# REJECTED and CLOSED are terminal and no longer load a staff member.
ACTIVE_STATUSES: frozenset[SmartStatus] = frozenset(
    {
        SmartStatus.SUBMITTED,
        SmartStatus.CLASSIFIED,
        SmartStatus.ASSIGNED,
        SmartStatus.IN_PROGRESS,
        SmartStatus.ESCALATED,
    }
)


# --- routing ------------------------------------------------------------------


def route_complaint(db: Session, complaint: Complaint) -> tuple[Department, str, str]:
    """Resolve the target department for a complaint.

    Returns ``(department, rule, reason)``. Raises 409 when the routing target
    does not exist as an active department (never invents one).
    """
    engine = RoutingEngine()
    category = (
        db.get(ComplaintCategory, complaint.category_id)
        if complaint.category_id is not None
        else None
    )
    default_code = None
    if category is not None:
        default_department = db.get(Department, category.default_department_id)
        default_code = default_department.code if default_department else None
    result = engine.route(
        category_code=category.code if category is not None else None,
        default_department_code=default_code,
    )

    target = db.scalar(select(Department).where(Department.code == result.department_code))
    if target is None or not target.is_active:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "No active department is available to route this complaint "
                f"(rule: {result.rule})."
            ),
        )
    return target, result.rule, result.reason


# --- workload -----------------------------------------------------------------


def _open_counts(db: Session, user_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    """Open-complaint count per user id (one grouped query)."""
    if not user_ids:
        return {}
    rows = db.execute(
        select(Complaint.assigned_to, func.count())
        .where(
            Complaint.assigned_to.in_(user_ids),
            Complaint.status.in_(ACTIVE_STATUSES),
        )
        .group_by(Complaint.assigned_to)
    ).all()
    return {user_id: count for user_id, count in rows}


def department_staff_workload(
    db: Session, department_id: uuid.UUID
) -> list[StaffCandidate]:
    """Active STAFF users of one department + their open-complaint counts."""
    staff_role = db.scalar(select(Role).where(Role.code == permissions.STAFF))
    users = db.scalars(
        select(User).where(
            User.role_id == staff_role.id,
            User.is_active.is_(True),
            User.department_id == department_id,
        )
    ).all()
    counts = _open_counts(db, [u.id for u in users])
    return [
        StaffCandidate(user_id=u.id, full_name=u.full_name, open_count=counts.get(u.id, 0))
        for u in users
    ]


def workload_rows(
    db: Session, *, department_id: uuid.UUID | None = None
) -> list[StaffWorkloadOut]:
    """Open complaints per active STAFF user (optionally one department)."""
    staff_role = db.scalar(select(Role).where(Role.code == permissions.STAFF))
    stmt = select(User).where(User.role_id == staff_role.id, User.is_active.is_(True))
    if department_id is not None:
        stmt = stmt.where(User.department_id == department_id)
    users = db.scalars(stmt).all()
    counts = _open_counts(db, [u.id for u in users])
    rows = [
        StaffWorkloadOut(
            user_id=u.id,
            full_name=u.full_name,
            email=u.email,
            department_id=u.department_id,
            open_count=counts.get(u.id, 0),
        )
        for u in users
    ]
    # Deterministic order: least-busy first, then name, then id.
    rows.sort(key=lambda r: (r.open_count, r.full_name, str(r.user_id)))
    return rows


# --- assignment ---------------------------------------------------------------


def assign_automatically(
    db: Session,
    complaint: Complaint,
    *,
    assigned_by: uuid.UUID,
    notes: str | None = None,
    request: Request | None = None,
) -> AssignmentHistory:
    """AUTO: route to the category's default department, then assign the
    least-busy active staff member of that department."""
    target, rule, reason = route_complaint(db, complaint)
    if target.id != complaint.department_id:
        complaint.department_id = target.id  # type: ignore[assignment]

    selection = AssignmentEngine().select(
        department_staff_workload(db, complaint.department_id)
    )
    if selection.assignee_id is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "No eligible staff member is available in department "
                f"'{target.name}' ({reason}). Assign a category or a staff "
                "member manually."
            ),
        )
    staff = db.get(User, selection.assignee_id)
    return _apply_assignment(
        db,
        complaint,
        staff,
        assignment_type="AUTO",
        notes=notes,
        assigned_by=assigned_by,
        request=request,
        audit_extra={"routing_rule": rule, "routing_reason": reason},
    )


def assign_manually(
    db: Session,
    complaint: Complaint,
    *,
    assignee_id: uuid.UUID,
    assigned_by: uuid.UUID,
    notes: str | None = None,
    request: Request | None = None,
) -> AssignmentHistory:
    """MANUAL / REASSIGNED: assign the given staff member of the complaint's
    department (the complaint itself never moves department here)."""
    staff = db.get(User, assignee_id)
    if staff is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Unknown assignee.",
        )
    if not staff.is_active:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Assignee account is inactive.",
        )
    if staff.role.code != permissions.STAFF:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Only STAFF users can be assigned complaints.",
        )
    if staff.department_id != complaint.department_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Assignee does not belong to the complaint's department.",
        )

    assignment_type = "REASSIGNED" if complaint.assigned_to is not None else "MANUAL"
    return _apply_assignment(
        db,
        complaint,
        staff,
        assignment_type=assignment_type,
        notes=notes,
        assigned_by=assigned_by,
        request=request,
    )


def _apply_assignment(
    db: Session,
    complaint: Complaint,
    staff: User,
    *,
    assignment_type: str,
    notes: str | None,
    assigned_by: uuid.UUID,
    request: Request | None = None,
    audit_extra: dict | None = None,
) -> AssignmentHistory:
    """Apply one assignment: complaint row + history + status trail + audit."""
    previous_assignee = complaint.assigned_to
    complaint.assigned_to = staff.id  # type: ignore[assignment]

    # A complaint that has not been picked up yet moves to ASSIGNED; one that
    # is already IN_PROGRESS (etc.) keeps its status when reassigned.
    if complaint.status in (SmartStatus.SUBMITTED, SmartStatus.CLASSIFIED):
        previous_status = complaint.status
        complaint.status = SmartStatus.ASSIGNED
        db.add(
            ComplaintStatusHistory(
                complaint_id=complaint.id,
                from_status=previous_status,
                to_status=SmartStatus.ASSIGNED,
                changed_by=assigned_by,
                comment=f"Assigned to {staff.full_name} ({assignment_type}).",
            )
        )

    history = AssignmentHistory(
        complaint_id=complaint.id,
        assigned_to=staff.id,
        assigned_by=assigned_by,
        assignment_type=assignment_type,
        status="PENDING",
        notes=notes,
    )
    db.add(history)
    db.flush()  # materialise history.id before the audit row

    record_complaint_audit(
        db,
        user_id=assigned_by,
        action="COMPLAINT.ASSIGN",
        entity_id=complaint.id,
        old_values={
            "assigned_to": str(previous_assignee) if previous_assignee else None,
            "department_id": str(complaint.department_id),
        },
        new_values={
            "assigned_to": str(staff.id),
            "assignment_type": assignment_type,
            **(audit_extra or {}),
        },
        request=request,
    )
    return history
