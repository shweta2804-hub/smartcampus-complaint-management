"""User-management endpoints (Phase 4).

Access model (reuses Phase 3 dependencies + the seeded role vocabulary):

- Any authenticated user may read ``GET /users/{id}`` only for themself and may
  ``PATCH`` their own record for SELF-SERVICE fields (``full_name``, ``phone``).
- ADMIN may list/filter users, create users with any role (the controlled way
  to mint privileged roles — self-registration stays STUDENT/FACULTY only),
  and update privileged fields (``role_code``, ``department_code``,
  ``is_active``) on any user.
- DEPARTMENT_HEAD may list users in their own department and read them; they
  cannot mutate other users.

Privilege-escalation guard: on ``PATCH /users/{id}``, if the requester is not
an ADMIN, any privileged field in the payload → 403 (before any change).

``password_hash`` / token material are never exposed (single ``to_user_out``
serialiser).
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.dependencies import require_admin, require_authenticated_user
from app.core import permissions
from app.core.security import hash_password
from app.db.session import get_db
from app.models.identity import Role, User
from app.models.organization import Department
from app.schemas.auth import RoleOut, UserOut
from app.schemas.users import UserCreate, UserUpdate, to_user_out

router = APIRouter(prefix="/users", tags=["users"])
roles_router = APIRouter(prefix="/roles", tags=["users"])


def _get_or_404(db: Session, user_id: uuid.UUID) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return user


def _resolve_role(db: Session, role_code: str) -> Role:
    role = db.scalar(select(Role).where(Role.code == role_code))
    if role is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unknown role code: {role_code}.",
        )
    return role


def _resolve_department_by_code(db: Session, department_code: str | None) -> Department | None:
    if department_code is None:
        return None
    department = db.scalar(select(Department).where(Department.code == department_code))
    if department is None or not department.is_active:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Unknown or inactive department.",
        )
    return department


def _can_view_user(requester: User, target: User) -> bool:
    """ADMIN sees everyone; a DEPARTMENT_HEAD sees their own department;
    otherwise only the user themself."""
    if requester.id == target.id:
        return True
    if requester.role.code == permissions.ADMIN:
        return True
    if (
        requester.role.code == permissions.DEPARTMENT_HEAD
        and requester.department_id is not None
        and requester.department_id == target.department_id
    ):
        return True
    return False


@router.get("", response_model=list[UserOut])
def list_users(
    role_code: str | None = None,
    department_id: uuid.UUID | None = None,
    is_active: bool | None = None,
    q: str | None = None,
    db: Session = Depends(get_db),
    current: User = Depends(require_authenticated_user),
) -> list[UserOut]:
    """List users. ADMIN sees all (with filters); a DEPARTMENT_HEAD only users
    in their own department; other roles are forbidden."""
    if current.role.code == permissions.ADMIN:
        stmt = select(User)
    elif current.role.code == permissions.DEPARTMENT_HEAD:
        if current.department_id is None:
            return []
        stmt = select(User).where(User.department_id == current.department_id)
    else:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to perform this action.",
        )

    if role_code:
        stmt = stmt.join(Role).where(Role.code == role_code)
    if department_id is not None:
        stmt = stmt.where(User.department_id == department_id)
    if is_active is not None:
        stmt = stmt.where(User.is_active.is_(is_active))
    if q:
        stmt = stmt.where(
            (User.full_name.ilike(f"%{q}%")) | (User.email.ilike(f"%{q}%"))
        )

    stmt = stmt.order_by(User.full_name)
    return [to_user_out(user) for user in db.scalars(stmt).all()]


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
) -> UserOut:
    """Create a user with any role (ADMIN-only controlled path)."""
    email = payload.email.lower()
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )
    role = _resolve_role(db, payload.role_code)
    department = _resolve_department_by_code(db, payload.department_code)

    user = User(
        email=email,
        full_name=payload.full_name,
        role_id=role.id,
        department_id=department.id if department is not None else None,
        password_hash=hash_password(payload.password),
        roll_no=payload.roll_no,
        phone=payload.phone,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )
    db.refresh(user)
    return to_user_out(user)


@router.get("/{user_id}", response_model=UserOut)
def get_user(
    user_id: uuid.UUID,
    db: Session = Depends(get_db),
    current: User = Depends(require_authenticated_user),
) -> UserOut:
    """Fetch one user. Self and ADMIN; DEPARTMENT_HEAD for own department."""
    user = _get_or_404(db, user_id)
    if not _can_view_user(current, user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to perform this action.",
        )
    return to_user_out(user)


@router.patch("/{user_id}", response_model=UserOut)
def update_user(
    user_id: uuid.UUID,
    payload: UserUpdate,
    db: Session = Depends(get_db),
    current: User = Depends(require_authenticated_user),
) -> UserOut:
    """Update a user.

    - An authenticated user may edit their OWN ``full_name`` / ``phone``.
    - ADMIN may also edit ``role_code`` / ``department_code`` / ``is_active`` on
      any user (the only way to change roles — no self-promotion).
    - Any other combination → 403 (privilege-escalation guard).
    """
    user = _get_or_404(db, user_id)
    is_admin = current.role.code == permissions.ADMIN
    is_self = current.id == user.id

    privileged = payload.privileged_fields_set
    if not is_admin and (not is_self or privileged):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to perform this action.",
        )

    fields = payload.model_fields_set

    if "full_name" in fields:
        user.full_name = payload.full_name  # type: ignore[assignment]
    if "phone" in fields:
        user.phone = payload.phone
    if "role_code" in fields and is_admin:
        user.role_id = _resolve_role(db, payload.role_code).id  # type: ignore[assignment]
    if "department_code" in fields and is_admin:
        department = _resolve_department_by_code(db, payload.department_code)
        user.department_id = department.id if department is not None else None
    if "is_active" in fields and is_admin:
        user.is_active = bool(payload.is_active)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User update violates a uniqueness constraint.",
        )
    db.refresh(user)
    return to_user_out(user)


@roles_router.get("", response_model=list[RoleOut])
def list_roles(
    db: Session = Depends(get_db),
    _current: User = Depends(require_authenticated_user),
) -> list[RoleOut]:
    """List the seeded system roles (reference data)."""
    roles = db.scalars(select(Role).order_by(Role.id)).all()
    return [RoleOut(code=role.code, name=role.name) for role in roles]