"""Complaint-management endpoints (Phase 5).

Implements the complaint lifecycle on the Phase 2 schema — no new tables, no
construction of protected fields, no Smart Engine logic (classification,
priority, routing, assignment, duplicates, SLA all belong to later phases and
are absent here).

Design notes
------------
- **Reporter integrity:** POST /complaints always stamps ``reported_by`` from
  the authenticated user. Request schemas forbid unknown fields, so a client
  cannot impersonate another reporter or set ``status``/``priority``
  score/assignee/SLA fields at creation.
- **Object-level authorization (IDOR):** every read and mutation re-checks the
  complaint against the requester's role + department + ownership. Fetching a
  complaint someone may not see returns 403 — never the data.
- **Status flow:** the DB enum is the controlled vocabulary; only
  STAFF/DEPARTMENT_HEAD/ADMIN may transition status. Every transition appends a
  ``complaint_status_history`` row (from, to, actor, comment) and is audited.
  ``resolved_at`` is stamped on RESOLVED/CLOSED and cleared when reopened.
- **Comments:** any user with access may add a public comment; internal
  (staff-only) comments are restricted to management roles and hidden from
  regular reporters.
- **Attachments:** metadata only. No upload endpoint exists until the Phase 6
  StorageService; read models expose stored metadata.
- **Audit:** important mutations append to the Phase 2 ``audit_logs`` table.
"""

from __future__ import annotations

import ipaddress
import math
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.api.v1.dependencies import require_authenticated_user
from app.core import permissions
from app.db.session import get_db
from app.models.audit import AuditLog
from app.models.complaint import Complaint, ComplaintComment, ComplaintStatusHistory
from app.models.enums import SmartPriority, SmartSeverity, SmartStatus
from app.models.identity import User
from app.models.organization import ComplaintCategory, Department
from app.schemas.complaints import (
    CategoryRef,
    CommentCreate,
    CommentOut,
    ComplaintCreate,
    ComplaintListResponse,
    ComplaintOut,
    ComplaintUpdate,
    ComplaintUserRef,
    DepartmentRef,
    ResolveRequest,
    StatusHistoryOut,
    StatusUpdateRequest,
)

router = APIRouter(prefix="/complaints", tags=["complaints"])

# Statuses that represent a resolved/completed complaint (stamp resolved_at).
RESOLVED_STATUSES: frozenset[SmartStatus] = frozenset(
    {SmartStatus.RESOLVED, SmartStatus.CLOSED}
)

# Roles permitted to run management actions (update fields, change status,
# write internal comments, resolve).
MANAGEMENT_ROLES: frozenset[str] = frozenset(
    {permissions.ADMIN, permissions.STAFF, permissions.DEPARTMENT_HEAD}
)

def _now() -> datetime:
    """Current UTC time — captured once per request by callers.

    ``resolved_at`` must reflect the moment the request actually ran, so each
    handler calls :func:`_now` at the top and reuses that single value for all
    of its stamps (never a module-import-time constant).
    """

    return datetime.now(timezone.utc)


def _can_view_complaint(user: User, complaint: Complaint) -> bool:
    """Role-scoped object-level read access (used after the object is loaded)."""
    role = user.role.code
    if complaint.reported_by == user.id:
        return True
    if role == permissions.ADMIN:
        return True
    if role in (permissions.STAFF, permissions.DEPARTMENT_HEAD):
        return user.department_id is not None and user.department_id == complaint.department_id
    if role == permissions.PBL_COORDINATOR:
        # PBL responsibilities map to the PBL_MANAGEMENT service department.
        return complaint.department is not None and complaint.department.code == "PBL_MANAGEMENT"
    return False


def _can_manage_complaint(user: User, complaint: Complaint) -> bool:
    """Management actions (update fields / status / resolve / internal notes)."""
    if user.role.code == permissions.ADMIN:
        return True
    if user.role.code in (permissions.STAFF, permissions.DEPARTMENT_HEAD):
        return user.department_id is not None and user.department_id == complaint.department_id
    return False


def _ensure_view(user: User, complaint: Complaint) -> None:
    if not _can_view_complaint(user, complaint):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to perform this action.",
        )


def _ensure_manage(user: User, complaint: Complaint) -> None:
    if not _can_manage_complaint(user, complaint):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to perform this action.",
        )


def _apply_rbac_scope(user: User, stmt):
    """Restrict a SELECT to the complaints the user is permitted to list."""
    role = user.role.code
    if role == permissions.ADMIN:
        return stmt
    if role in (permissions.STAFF, permissions.DEPARTMENT_HEAD):
        cond = Complaint.reported_by == user.id
        if user.department_id is not None:
            cond = or_(cond, Complaint.department_id == user.department_id)
        return stmt.where(cond)
    if role == permissions.PBL_COORDINATOR:
        pbl_department_ids = select(Department.id).where(Department.code == "PBL_MANAGEMENT")
        return stmt.where(
            or_(
                Complaint.reported_by == user.id,
                Complaint.department_id.in_(pbl_department_ids),
            )
        )
    # STUDENT and FACULTY: their own reports only.
    return stmt.where(Complaint.reported_by == user.id)
def _get_complaint(db: Session, complaint_id: uuid.UUID) -> Complaint:
    """Load a complaint with its relationships (avoids N+1 on serialisation)."""
    complaint = db.scalar(
        select(Complaint)
        .where(Complaint.id == complaint_id)
        .options(
            selectinload(Complaint.category),
            selectinload(Complaint.department),
            selectinload(Complaint.reporter),
            selectinload(Complaint.assignee),
            selectinload(Complaint.attachments),
        )
    )
    if complaint is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Complaint not found."
        )
    return complaint


def _to_out(complaint: Complaint) -> ComplaintOut:
    category = complaint.category
    department = complaint.department
    assignee = complaint.assignee
    return ComplaintOut(
        id=complaint.id,
        ticket_number=complaint.ticket_number,
        title=complaint.title,
        description=complaint.description,
        category=(
            CategoryRef(id=category.id, code=category.code, name=category.name)
            if category is not None
            else None
        ),
        issue=complaint.issue,
        location=complaint.location,
        reporter=ComplaintUserRef(
            id=complaint.reporter.id, full_name=complaint.reporter.full_name
        ),
        department=DepartmentRef(
            id=department.id, name=department.name, code=department.code
        ),
        assigned_to=(
            ComplaintUserRef(id=assignee.id, full_name=assignee.full_name)
            if assignee is not None
            else None
        ),
        priority=complaint.priority,
        priority_score=complaint.priority_score,
        severity=complaint.severity,
        affected_users_count=complaint.affected_users_count,
        status=complaint.status,
        is_duplicate=complaint.is_duplicate,
        master_incident_id=complaint.master_incident_id,
        sla_due_at=complaint.sla_due_at,
        first_response_at=complaint.first_response_at,
        resolved_at=complaint.resolved_at,
        feedback_rating=complaint.feedback_rating,
        attachments=list(complaint.attachments),
        created_at=complaint.created_at,
        updated_at=complaint.updated_at,
    )


def _validate_department(db: Session, department_id: uuid.UUID) -> Department:
    department = db.get(Department, department_id)
    if department is None or not department.is_active:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Unknown or inactive department.",
        )
    return department


def _validate_category(db: Session, category_id: uuid.UUID | None) -> None:
    if category_id is None:
        return
    category = db.get(ComplaintCategory, category_id)
    if category is None or not category.is_active:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Unknown or inactive category.",
        )


def _safe_ip(host: str | None) -> str | None:
    """Only persist values that are actually valid IP addresses (INET column)."""
    if not host:
        return None
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        return None


def _audit(
    db: Session,
    *,
    user_id: uuid.UUID,
    action: str,
    entity_id: uuid.UUID,
    old_values: dict | None = None,
    new_values: dict | None = None,
    request: Request | None = None,
) -> None:
    """Append an audit_logs row for a complaint mutation (no sensitive data)."""
    ip = _safe_ip(request.client.host) if request is not None and request.client else None
    user_agent = (
        request.headers.get("user-agent")
        if request is not None and request.headers
        else None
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
# --- endpoints ---------------------------------------------------------------


@router.post("", response_model=ComplaintOut, status_code=status.HTTP_201_CREATED)
def create_complaint(
    payload: ComplaintCreate,
    request: Request,
    db: Session = Depends(get_db),
    current: User = Depends(require_authenticated_user),
) -> ComplaintOut:
    """Create a complaint. The authenticated user is always the reporter."""
    _validate_category(db, payload.category_id)
    department = _validate_department(db, payload.department_id)

    complaint = Complaint(
        title=payload.title,
        description=payload.description,
        category_id=payload.category_id,
        issue=payload.issue,
        location=payload.location,
        reported_by=current.id,
        department_id=department.id,
        priority=payload.priority,
        severity=payload.severity,
        affected_users_count=payload.affected_users_count,
    )
    db.add(complaint)
    db.flush()  # materialise id + ticket number (DB trigger)

    # Initial append-only status record: from_status=NULL marks creation.
    db.add(
        ComplaintStatusHistory(
            complaint_id=complaint.id,
            from_status=None,
            to_status=SmartStatus.SUBMITTED,
            changed_by=current.id,
            comment="Complaint submitted.",
        )
    )
    _audit(
        db,
        user_id=current.id,
        action="COMPLAINT.CREATE",
        entity_id=complaint.id,
        new_values={
            "ticket_number": complaint.ticket_number,
            "title": complaint.title,
            "department_id": str(department.id),
            "status": complaint.status.value,
        },
        request=request,
    )
    db.commit()
    db.refresh(complaint)
    return _to_out(complaint)
@router.get("", response_model=ComplaintListResponse)
def list_complaints(
    status: SmartStatus | None = None,
    priority: SmartPriority | None = None,
    severity: SmartSeverity | None = None,
    category_id: uuid.UUID | None = Query(default=None),
    department_id: uuid.UUID | None = Query(default=None),
    reported_by: uuid.UUID | None = Query(default=None),
    assignee_id: uuid.UUID | None = Query(default=None),
    location: str | None = Query(default=None, max_length=120),
    created_from: datetime | None = Query(default=None),
    created_to: datetime | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    current: User = Depends(require_authenticated_user),
) -> ComplaintListResponse:
    """List complaints (RBAC-scoped) with filters + pagination.

    Filters are SQL-side on the already permission-scoped query — the full
    complaints table is never loaded into Python.
    """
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
    stmt = _apply_rbac_scope(current, stmt)

    if status is not None:
        stmt = stmt.where(Complaint.status == status)
    if priority is not None:
        stmt = stmt.where(Complaint.priority == priority)
    if severity is not None:
        stmt = stmt.where(Complaint.severity == severity)
    if category_id is not None:
        stmt = stmt.where(Complaint.category_id == category_id)
    if department_id is not None:
        stmt = stmt.where(Complaint.department_id == department_id)
    if reported_by is not None:
        stmt = stmt.where(Complaint.reported_by == reported_by)
    if assignee_id is not None:
        stmt = stmt.where(Complaint.assigned_to == assignee_id)
    if location is not None:
        stmt = stmt.where(Complaint.location.ilike(f"%{location}%"))
    if created_from is not None:
        stmt = stmt.where(Complaint.created_at >= created_from)
    if created_to is not None:
        stmt = stmt.where(Complaint.created_at <= created_to)

    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    items = db.scalars(stmt.offset((page - 1) * limit).limit(limit)).all()
    return ComplaintListResponse(
        items=[_to_out(c) for c in items],
        total=total,
        page=page,
        limit=limit,
        pages=math.ceil(total / limit) if total else 0,
    )
@router.get("/{complaint_id}", response_model=ComplaintOut)
def get_complaint(
    complaint_id: uuid.UUID,
    db: Session = Depends(get_db),
    current: User = Depends(require_authenticated_user),
) -> ComplaintOut:
    """Fetch one complaint (IDOR-protected: 403 unless the user has access)."""
    complaint = _get_complaint(db, complaint_id)
    _ensure_view(current, complaint)
    return _to_out(complaint)


@router.patch("/{complaint_id}", response_model=ComplaintOut)
def update_complaint(
    complaint_id: uuid.UUID,
    payload: ComplaintUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current: User = Depends(require_authenticated_user),
) -> ComplaintOut:
    """Update permitted fields (STAFF/DEPARTMENT_HEAD for their dept, ADMIN)."""
    complaint = _get_complaint(db, complaint_id)
    _ensure_manage(current, complaint)

    fields = payload.model_fields_set
    if "department_id" in fields:
        if payload.department_id is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="department_id is required.",
            )
        department = _validate_department(db, payload.department_id)
        if complaint.department_id != department.id:
            complaint.department_id = department.id  # type: ignore[assignment]
    if "category_id" in fields:
        _validate_category(db, payload.category_id)
        complaint.category_id = payload.category_id

    old: dict[str, str | None] = {}
    new: dict[str, str | None] = {}
    if "title" in fields and payload.title is not None and payload.title != complaint.title:
        old["title"], new["title"] = complaint.title, payload.title
        complaint.title = payload.title  # type: ignore[assignment]
    if "description" in fields and payload.description is not None and payload.description != complaint.description:
        old["description"], new["description"] = complaint.description, payload.description
        complaint.description = payload.description  # type: ignore[assignment]
    if "issue" in fields and payload.issue != complaint.issue:
        old["issue"], new["issue"] = complaint.issue, payload.issue
        complaint.issue = payload.issue
    if "location" in fields and payload.location != complaint.location:
        old["location"], new["location"] = complaint.location, payload.location
        complaint.location = payload.location
    if "severity" in fields and payload.severity is not None and payload.severity != complaint.severity:
        old["severity"], new["severity"] = complaint.severity.value, payload.severity.value
        complaint.severity = payload.severity  # type: ignore[assignment]
    if "affected_users_count" in fields and payload.affected_users_count is not None and payload.affected_users_count != complaint.affected_users_count:
        old["affected_users_count"], new["affected_users_count"] = (
            complaint.affected_users_count,
            payload.affected_users_count,
        )
        complaint.affected_users_count = payload.affected_users_count  # type: ignore[assignment]
    if "category_id" in fields:
        old["category_id"] = str(complaint.category_id) if complaint.category_id else None
        new["category_id"] = str(payload.category_id) if payload.category_id else None
    if "department_id" in fields:
        old["department_id"] = complaint.department_id and str(complaint.department_id)
        new["department_id"] = str(department.id)

    if old:
        _audit(
            db,
            user_id=current.id,
            action="COMPLAINT.UPDATE",
            entity_id=complaint.id,
            old_values=old,
            new_values=new,
            request=request,
        )
    db.commit()
    db.refresh(complaint)
    return _to_out(complaint)
@router.patch("/{complaint_id}/status", response_model=ComplaintOut)
def update_status(
    complaint_id: uuid.UUID,
    payload: StatusUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current: User = Depends(require_authenticated_user),
) -> ComplaintOut:
    """Controlled status transition (STAFF/DEPARTMENT_HEAD dept-scoped, ADMIN).

    Appends a ``complaint_status_history`` row and stamps ``resolved_at`` when a
    complaint enters RESOLVED/CLOSED (cleared again when reopened).
    """
    complaint = _get_complaint(db, complaint_id)
    _ensure_manage(current, complaint)
    now = _now()

    if complaint.status == payload.status:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Complaint is already in status {payload.status.value}.",
        )

    previous = complaint.status
    complaint.status = payload.status  # type: ignore[assignment]
    if payload.status in RESOLVED_STATUSES and complaint.resolved_at is None:
        complaint.resolved_at = now
    elif payload.status not in RESOLVED_STATUSES and previous in RESOLVED_STATUSES:
        complaint.resolved_at = None

    db.add(
        ComplaintStatusHistory(
            complaint_id=complaint.id,
            from_status=previous,
            to_status=payload.status,
            changed_by=current.id,
            comment=payload.comment,
        )
    )
    _audit(
        db,
        user_id=current.id,
        action="COMPLAINT.STATUS_CHANGE",
        entity_id=complaint.id,
        old_values={"status": previous.value},
        new_values={"status": payload.status.value},
        request=request,
    )
    db.commit()
    db.refresh(complaint)
    return _to_out(complaint)


@router.post("/{complaint_id}/resolve", response_model=ComplaintOut)
def resolve_complaint(
    complaint_id: uuid.UUID,
    payload: ResolveRequest | None = None,
    request: Request = None,  # type: ignore[assignment]
    db: Session = Depends(get_db),
    current: User = Depends(require_authenticated_user),
) -> ComplaintOut:
    """Resolve a complaint the requester may manage (→ RESOLVED + history)."""
    comment = payload.comment if payload is not None else None

    complaint = _get_complaint(db, complaint_id)
    _ensure_manage(current, complaint)
    now = _now()

    if complaint.status in RESOLVED_STATUSES:
        state = complaint.status.value
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Complaint is already resolved (status {state}).",
        )

    previous = complaint.status
    complaint.status = SmartStatus.RESOLVED  # type: ignore[assignment]
    complaint.resolved_at = now

    db.add(
        ComplaintStatusHistory(
            complaint_id=complaint.id,
            from_status=previous,
            to_status=SmartStatus.RESOLVED,
            changed_by=current.id,
            comment=comment,
        )
    )
    _audit(
        db,
        user_id=current.id,
        action="COMPLAINT.RESOLVE",
        entity_id=complaint.id,
        old_values={"status": previous.value},
        new_values={"status": SmartStatus.RESOLVED.value},
        request=request,
    )
    db.commit()
    db.refresh(complaint)
    return _to_out(complaint)
@router.post("/{complaint_id}/comments", response_model=CommentOut, status_code=status.HTTP_201_CREATED)
def add_comment(
    complaint_id: uuid.UUID,
    payload: CommentCreate,
    request: Request,
    db: Session = Depends(get_db),
    current: User = Depends(require_authenticated_user),
) -> CommentOut:
    """Add a comment to an accessible complaint.

    Internal (staff-only) comments require a management role — regular reporters
    can never write internal notes.
    """
    complaint = _get_complaint(db, complaint_id)
    _ensure_view(current, complaint)
    if payload.is_internal and not _can_manage_complaint(current, complaint):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only staff, department heads and admins may write internal comments.",
        )

    comment = ComplaintComment(
        complaint_id=complaint.id,
        author_id=current.id,
        body=payload.body,
        is_internal=payload.is_internal,
    )
    db.add(comment)
    db.flush()
    _audit(
        db,
        user_id=current.id,
        action="COMPLAINT.COMMENT",
        entity_id=complaint.id,
        new_values={"comment_id": str(comment.id), "internal": comment.is_internal},
        request=request,
    )
    db.commit()
    return CommentOut(
        id=comment.id,
        complaint_id=comment.complaint_id,
        author=ComplaintUserRef(id=comment.author.id, full_name=comment.author.full_name),
        body=comment.body,
        is_internal=comment.is_internal,
        created_at=comment.created_at,
    )


@router.get("/{complaint_id}/comments", response_model=list[CommentOut])
def list_comments(
    complaint_id: uuid.UUID,
    db: Session = Depends(get_db),
    current: User = Depends(require_authenticated_user),
) -> list[CommentOut]:
    """Comments on a complaint. Internal notes are hidden from regular reporters."""
    complaint = _get_complaint(db, complaint_id)
    _ensure_view(current, complaint)

    stmt = select(ComplaintComment).where(ComplaintComment.complaint_id == complaint.id)
    if not _can_manage_complaint(current, complaint):
        stmt = stmt.where(ComplaintComment.is_internal.is_(False))
    stmt = stmt.options(selectinload(ComplaintComment.author)).order_by(
        ComplaintComment.created_at.asc()
    )

    comments = db.scalars(stmt).all()
    return [
        CommentOut(
            id=c.id,
            complaint_id=c.complaint_id,
            author=ComplaintUserRef(id=c.author.id, full_name=c.author.full_name),
            body=c.body,
            is_internal=c.is_internal,
            created_at=c.created_at,
        )
        for c in comments
    ]


@router.get("/{complaint_id}/status-history", response_model=list[StatusHistoryOut])
def get_status_history(
    complaint_id: uuid.UUID,
    db: Session = Depends(get_db),
    current: User = Depends(require_authenticated_user),
) -> list[StatusHistoryOut]:
    """Append-only status transitions for a complaint the user may view."""
    complaint = _get_complaint(db, complaint_id)
    _ensure_view(current, complaint)

    entries = db.scalars(
        select(ComplaintStatusHistory)
        .where(ComplaintStatusHistory.complaint_id == complaint.id)
        .options(selectinload(ComplaintStatusHistory.changed_by_user))
        .order_by(ComplaintStatusHistory.created_at.asc())
    ).all()

    return [
        StatusHistoryOut(
            id=e.id,
            complaint_id=e.complaint_id,
            from_status=e.from_status,
            to_status=e.to_status,
            changed_by=e.changed_by,
            changed_by_name=e.changed_by_user.full_name if e.changed_by_user else None,
            comment=e.comment,
            created_at=e.created_at,
        )
        for e in entries
    ]