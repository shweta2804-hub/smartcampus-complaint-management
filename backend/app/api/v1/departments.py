"""Department management endpoints (Phase 4).

Departments are routing/reference data. Reads are available to any
authenticated user; mutations are ADMIN-only (DEVELOPMENT_PLAN Phase 4:
"admin-only mutators"). ``code`` is the immutable natural key used by seeds,
registration and later routing; ``name`` is unique as well (Phase 2 schema).
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.dependencies import require_admin, require_authenticated_user
from app.core import permissions
from app.db.session import get_db
from app.models.identity import User
from app.models.organization import Department
from app.schemas.auth import UserOut
from app.schemas.departments import DepartmentCreate, DepartmentOut, DepartmentUpdate
from app.schemas.users import to_user_out

router = APIRouter(prefix="/departments", tags=["departments"])


def _to_out(department: Department) -> DepartmentOut:
    head = department.head
    return DepartmentOut(
        id=department.id,
        name=department.name,
        code=department.code,
        description=department.description,
        is_active=department.is_active,
        head_user_id=department.head_user_id,
        head_name=head.full_name if head is not None else None,
        created_at=department.created_at,
        updated_at=department.updated_at,
    )


def _get_or_404(db: Session, department_id: uuid.UUID) -> Department:
    department = db.get(Department, department_id)
    if department is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Department not found."
        )
    return department


def _validate_head(db: Session, head_user_id: uuid.UUID | None) -> None:
    """Body-reference validation: the head must be an existing, active user."""
    if head_user_id is None:
        return
    head = db.get(User, head_user_id)
    if head is None or not head.is_active:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Head user must be an existing, active user.",
        )


@router.get("", response_model=list[DepartmentOut])
def list_departments(
    is_active: bool | None = None,
    q: str | None = None,
    db: Session = Depends(get_db),
    _current: User = Depends(require_authenticated_user),
) -> list[DepartmentOut]:
    """List departments (reference data). Filter by status and/or name search."""
    stmt = select(Department).order_by(Department.name)
    if is_active is not None:
        stmt = stmt.where(Department.is_active.is_(is_active))
    if q:
        stmt = stmt.where(Department.name.ilike(f"%{q}%"))
    return [_to_out(department) for department in db.scalars(stmt).all()]


@router.post("", response_model=DepartmentOut, status_code=status.HTTP_201_CREATED)
def create_department(
    payload: DepartmentCreate,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
) -> DepartmentOut:
    """Create a department (ADMIN). Enforces the unique code/name constraints."""
    _validate_head(db, payload.head_user_id)
    duplicate = db.scalar(
        select(Department.id).where(
            (Department.code == payload.code) | (Department.name == payload.name)
        )
    )
    if duplicate is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A department with this code or name already exists.",
        )
    department = Department(
        name=payload.name,
        code=payload.code,
        description=payload.description,
        head_user_id=payload.head_user_id,
    )
    db.add(department)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A department with this code or name already exists.",
        )
    db.refresh(department)
    return _to_out(department)


@router.get("/{department_id}", response_model=DepartmentOut)
def get_department(
    department_id: uuid.UUID,
    db: Session = Depends(get_db),
    _current: User = Depends(require_authenticated_user),
) -> DepartmentOut:
    """Fetch one department by ID."""
    return _to_out(_get_or_404(db, department_id))


@router.patch("/{department_id}", response_model=DepartmentOut)
def update_department(
    department_id: uuid.UUID,
    payload: DepartmentUpdate,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
) -> DepartmentOut:
    """Update a department (ADMIN). ``code`` is immutable; explicit-null clears
    the head. Unknown/inactive head users are rejected."""
    department = _get_or_404(db, department_id)
    fields = payload.model_fields_set

    if "head_user_id" in fields:
        _validate_head(db, payload.head_user_id)
        department.head_user_id = payload.head_user_id
    if "name" in fields and payload.name != department.name:
        department.name = payload.name  # type: ignore[assignment]
    if "description" in fields:
        department.description = payload.description
    if "is_active" in fields:
        department.is_active = bool(payload.is_active)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A department with this name already exists.",
        )
    db.refresh(department)
    return _to_out(department)


@router.get("/{department_id}/users", response_model=list[UserOut])
def list_department_users(
    department_id: uuid.UUID,
    db: Session = Depends(get_db),
    current: User = Depends(require_authenticated_user),
) -> list[UserOut]:
    """Members of a department — ADMIN sees any; a DEPARTMENT_HEAD sees their
    own department; everyone else is forbidden."""
    department = _get_or_404(db, department_id)
    allowed = current.role.code == permissions.ADMIN or (
        current.role.code == permissions.DEPARTMENT_HEAD
        and current.department_id == department.id
    )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to perform this action.",
        )
    members = db.scalars(
        select(User).where(User.department_id == department.id).order_by(User.full_name)
    ).all()
    return [to_user_out(member) for member in members]