"""Analytics endpoints (Phase 15).

Read-only rollups over the complaint lifecycle. Scoping reuses the Phase 5
``_apply_rbac_scope`` helper (the same one the dashboard uses), so staff/heads
see their department and ADMIN sees everything. No request ever writes.

Access is restricted to the same role allow-list the frontend Analytics
navigation uses (``Layout.tsx``): DEPARTMENT_HEAD, ADMIN. STUDENT, FACULTY,
STAFF and PBL_COORDINATOR are refused with 403 — only department heads and
admins have an analytics page, so the API must not be more permissive than
the UI. The allow-list reuses the existing ``require_roles`` dependency
factory; no new RBAC mechanism is introduced.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.complaints import _apply_rbac_scope
from app.api.v1.dependencies import require_roles
from app.core import permissions
from app.db.session import get_db
from app.models.complaint import Complaint
from app.models.identity import User
from app.schemas.analytics import AnalyticsOverview
from app.services.analytics_service import build_overview

router = APIRouter(prefix="/analytics", tags=["analytics"])

ANALYTICS_ROLES = (
    permissions.DEPARTMENT_HEAD,
    permissions.ADMIN,
)
"""Mirrors the ``roles`` array of the frontend Analytics nav entry."""


@router.get("/overview", response_model=AnalyticsOverview)
def analytics_overview(
    days: int = Query(default=14, ge=1, le=90, description="UTC-day window for the trend"),
    db: Session = Depends(get_db),
    current: User = Depends(require_roles(*ANALYTICS_ROLES)),
) -> AnalyticsOverview:
    """Role-scoped complaint analytics (counts, slices, trend, SLA health)."""
    stmt = _apply_rbac_scope(current, select(Complaint).order_by(Complaint.created_at.desc()))
    return build_overview(db, stmt, days=days)
