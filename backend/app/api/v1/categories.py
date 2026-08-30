"""Complaint-category management endpoints (Phase 4).

Reference data only — classification logic arrives with the Smart Engine
(Phase 7). Reads are for any authenticated user; mutations are ADMIN-only.
``code`` is the immutable natural key; every category points at its default
department (NOT NULL + RESTRICT in the Phase 2 schema).
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.dependencies import require_admin, require_authenticated_user
from app.db.session import get_db
from app.models.identity import User
from app.models.organization import ComplaintCategory, Department
from app.schemas.categories import CategoryCreate, CategoryOut, CategoryUpdate
from app.schemas.departments import DepartmentRef

router = APIRouter(prefix="/categories", tags=["categories"])


def _to_out(category: ComplaintCategory) -> CategoryOut:
    department = category.default_department
    return CategoryOut(
        id=category.id,
        code=category.code,
        name=category.name,
        description=category.description,
        is_active=category.is_active,
        default_department=DepartmentRef(
            id=department.id, name=department.name, code=department.code
        ),
        created_at=category.created_at,
        updated_at=category.updated_at,
    )


def _get_or_404(db: Session, category_id: uuid.UUID) -> ComplaintCategory:
    category = db.get(ComplaintCategory, category_id)
    if category is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Category not found."
        )
    return category


def _validate_department(db: Session, department_id: uuid.UUID) -> Department:
    """Body-reference validation: the department must exist and be active."""
    department = db.get(Department, department_id)
    if department is None or not department.is_active:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Unknown or inactive department.",
        )
    return department


@router.get("", response_model=list[CategoryOut])
def list_categories(
    department_id: uuid.UUID | None = None,
    department_code: str | None = None,
    is_active: bool | None = None,
    db: Session = Depends(get_db),
    _current: User = Depends(require_authenticated_user),
) -> list[CategoryOut]:
    """List categories, optionally filtered by department and/or status."""
    stmt = select(ComplaintCategory).order_by(ComplaintCategory.name)
    if department_id is not None:
        stmt = stmt.where(ComplaintCategory.default_department_id == department_id)
    if department_code is not None:
        stmt = stmt.join(Department).where(Department.code == department_code)
    if is_active is not None:
        stmt = stmt.where(ComplaintCategory.is_active.is_(is_active))
    return [_to_out(category) for category in db.scalars(stmt).all()]


@router.post("", response_model=CategoryOut, status_code=status.HTTP_201_CREATED)
def create_category(
    payload: CategoryCreate,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
) -> CategoryOut:
    """Create a category (ADMIN). Enforces unique code + valid department."""
    _validate_department(db, payload.default_department_id)
    if (
        db.scalar(
            select(ComplaintCategory.id).where(ComplaintCategory.code == payload.code)
        )
        is not None
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A category with this code already exists.",
        )
    category = ComplaintCategory(
        code=payload.code,
        name=payload.name,
        description=payload.description,
        default_department_id=payload.default_department_id,
    )
    db.add(category)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A category with this code already exists.",
        )
    db.refresh(category)
    return _to_out(category)


@router.get("/{category_id}", response_model=CategoryOut)
def get_category(
    category_id: uuid.UUID,
    db: Session = Depends(get_db),
    _current: User = Depends(require_authenticated_user),
) -> CategoryOut:
    """Fetch one category by ID."""
    return _to_out(_get_or_404(db, category_id))


@router.patch("/{category_id}", response_model=CategoryOut)
def update_category(
    category_id: uuid.UUID,
    payload: CategoryUpdate,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
) -> CategoryOut:
    """Update a category (ADMIN). ``code`` is immutable; the department
    reference is validated whenever it is part of the payload."""
    category = _get_or_404(db, category_id)
    fields = payload.model_fields_set

    if "default_department_id" in fields:
        if payload.default_department_id is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="default_department_id is required.",
            )
        _validate_department(db, payload.default_department_id)
        category.default_department_id = payload.default_department_id
    if "name" in fields:
        category.name = payload.name  # type: ignore[assignment]
    if "description" in fields:
        category.description = payload.description
    if "is_active" in fields:
        category.is_active = bool(payload.is_active)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A category with this code already exists.",
        )
    db.refresh(category)
    return _to_out(category)