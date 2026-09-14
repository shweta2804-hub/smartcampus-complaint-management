"""Dashboard service (Phase 14).

Thin aggregation over the existing complaint lifecycle: the three role
dashboards reuse the Phase 5 ``GET /complaints`` RBAC scoping
(``_apply_rbac_scope``) so a dashboard can never leak a complaint its caller
may not see. No new tables, no new business logic — just counts and a small
SLA-risk ranking computed from the existing SLA fields.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.complaint import Complaint
from app.models.enums import SmartStatus


def _now() -> datetime:
    return datetime.now(timezone.utc)


OPEN_STATUSES: frozenset[SmartStatus] = frozenset(
    {
        SmartStatus.SUBMITTED,
        SmartStatus.CLASSIFIED,
        SmartStatus.ASSIGNED,
        SmartStatus.IN_PROGRESS,
    }
)

RESOLVED_STATUSES: frozenset[SmartStatus] = frozenset(
    {SmartStatus.RESOLVED, SmartStatus.CLOSED}
)


def count_by_status(db: Session, stmt) -> dict[str, int]:
    """Open/resolved/terminal counts over an already RBAC-scoped statement."""
    sub = stmt.order_by(None).subquery()
    total = db.scalar(select(func.count()).select_from(sub)) or 0
    open_count = (
        db.scalar(
            select(func.count())
            .select_from(sub)
            .where(sub.c.status.in_([s.value for s in OPEN_STATUSES]))
        )
        or 0
    )
    resolved = (
        db.scalar(
            select(func.count())
            .select_from(sub)
            .where(sub.c.status.in_([s.value for s in RESOLVED_STATUSES]))
        )
        or 0
    )
    escalated = (
        db.scalar(
            select(func.count())
            .select_from(sub)
            .where(sub.c.status == SmartStatus.ESCALATED.value)
        )
        or 0
    )
    return {
        "total": total,
        "open": open_count,
        "resolved": resolved,
        "escalated": escalated,
    }


def sla_risk_rows(
    db: Session, stmt, *, now: datetime | None = None, limit: int = 20
) -> list[Complaint]:
    """Open complaints ordered by nearest SLA deadline (NULLs last).

    Operates on an already RBAC-scoped statement; the caller re-applies the
    same filters/pagination pattern as the list endpoint.
    """
    ref = now or _now()
    stmt = stmt.where(
        Complaint.status.in_([*OPEN_STATUSES, SmartStatus.ESCALATED])
    ).order_by(Complaint.sla_due_at.is_(None), Complaint.sla_due_at.asc())
    void = ref  # explicit: ordering is deadline-relative, no extra filtering
    return list(db.scalars(stmt.limit(limit)).all())
