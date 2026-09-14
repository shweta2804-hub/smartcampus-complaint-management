"""Analytics endpoints (Phase 15).

Read-only rollups over the complaint lifecycle. Scoping reuses the Phase 5
``_apply_rbac_scope`` helper (the same one the dashboard uses), so a student
sees only their own numbers, staff/heads see their department, and ADMIN sees
everything. No request ever writes.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.complaints import _apply_rbac_scope
from app.api.v1.dependencies import require_authenticated_user
from app.db.session import get_db
from app.models.complaint import Complaint
from app.models.identity import User
from app.schemas.analytics import AnalyticsOverview
from app.services.analytics_service import build_overview

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/overview", response_model=AnalyticsOverview)
def analytics_overview(
    days: int = Query(default=14, ge=1, le=90, description="UTC-day window for the trend"),
    db: Session = Depends(get_db),
    current: User = Depends(require_authenticated_user),
) -> AnalyticsOverview:
    """Role-scoped complaint analytics (counts, slices, trend, SLA health)."""
    stmt = _apply_rbac_scope(current, select(Complaint).order_by(Complaint.created_at.desc()))
    return build_overview(db, stmt, days=days)
