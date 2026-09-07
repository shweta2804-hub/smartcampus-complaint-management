"""Staff workload endpoint (Phase 9).

``GET /staff/workload`` — DEPARTMENT_HEAD (own department) and ADMIN (any one
or all departments) see the open-complaint count per active staff member.
Used to verify the least-busy assignment strategy and for dashboard views.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.v1.dependencies import require_authenticated_user
from app.core import permissions
from app.db.session import get_db
from app.models.identity import User
from app.schemas.assignments import StaffWorkloadResponse
from app.services.assignment_service import workload_rows

router = APIRouter(prefix="/staff", tags=["staff"])


@router.get("/workload", response_model=StaffWorkloadResponse)
def staff_workload(
    department_id: uuid.UUID | None = Query(default=None),
    db: Session = Depends(get_db),
    current: User = Depends(require_authenticated_user),
) -> StaffWorkloadResponse:
    """Open complaints per staff member, scoped by role.

    - ADMIN: any department via ``department_id``, or all when omitted.
    - DEPARTMENT_HEAD: always their own department (querying another one is a
      403, never another department's data).
    - Everyone else: 403.
    """
    role = current.role.code
    if role == permissions.ADMIN:
        target_department_id = department_id  # None → all departments
    elif role == permissions.DEPARTMENT_HEAD:
        if current.department_id is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You are not part of any department.",
            )
        if department_id is not None and department_id != current.department_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Department heads can only view their own department.",
            )
        target_department_id = current.department_id
    else:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to perform this action.",
        )

    items = workload_rows(db, department_id=target_department_id)
    return StaffWorkloadResponse(items=items, total=len(items))
