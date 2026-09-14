"""Analytics service (Phase 15).

Read-only rollups over the complaint lifecycle. Every function receives the
already RBAC-scoped ``select(Complaint)`` statement used by the complaint list
and the dashboards (``_apply_rbac_scope``), so the numbers can never exceed
the caller's visibility. Counts and slices are plain SQL group-bys; the daily
trend, averages and SLA health come from one explicit Python scan so the
UTC-day bucketing is deterministic and easy to explain.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.enums import SmartPriority, SmartStatus
from app.models.organization import ComplaintCategory, Department
from app.schemas.analytics import (
    AnalyticsOverview,
    CategorySlice,
    DailySlice,
    DepartmentSlice,
    PrioritySlice,
    SlaHealth,
)
from app.services.dashboard_service import (
    OPEN_STATUSES,
    RESOLVED_STATUSES,
    count_by_status,
)


def _avg(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 2) if values else None


def build_overview(
    db: Session,
    stmt,
    *,
    days: int = 14,
    now: datetime | None = None,
) -> AnalyticsOverview:
    """Role-scoped analytics: counts, slices, UTC-day trend, averages, SLA health.

    ``stmt`` must already be RBAC-scoped. ``now`` is injectable so tests (and
    future callers) can evaluate the SLA window deterministically.
    """
    ref = now or datetime.now(timezone.utc)
    counts = count_by_status(db, stmt)
    sub = stmt.order_by(None).subquery()
    open_values = {s.value for s in OPEN_STATUSES} | {SmartStatus.ESCALATED.value}
    resolved_values = {s.value for s in RESOLVED_STATUSES}

    priority_counts = dict(
        db.execute(select(sub.c.priority, func.count()).group_by(sub.c.priority)).all()
    )
    by_priority = [
        PrioritySlice(priority=p.value, count=int(priority_counts.get(p.value, 0)))
        for p in SmartPriority
    ]

    by_category = [
        CategorySlice(category=name, count=int(n))
        for name, n in db.execute(
            select(ComplaintCategory.name, func.count())
            .join(sub, sub.c.category_id == ComplaintCategory.id)
            .group_by(ComplaintCategory.name)
            .order_by(func.count().desc(), ComplaintCategory.name)
        ).all()
    ]
    by_department = [
        DepartmentSlice(department=name, count=int(n))
        for name, n in db.execute(
            select(Department.name, func.count())
            .join(sub, sub.c.department_id == Department.id)
            .group_by(Department.name)
            .order_by(func.count().desc(), Department.name)
        ).all()
    ]

    # One scan drives trend + averages + SLA health with identical UTC rules.
    window_start = (ref - timedelta(days=days - 1)).date()
    created_counts: dict = {}
    resolved_counts: dict = {}
    first_response_deltas: list[float] = []
    resolution_deltas: list[float] = []
    resolved_on_time = resolved_late = open_overdue = open_within = 0
    for row in db.execute(
        select(
            sub.c.created_at,
            sub.c.resolved_at,
            sub.c.first_response_at,
            sub.c.status,
            sub.c.sla_due_at,
        )
    ):
        created_at, resolved_at, first_response_at, status, sla_due_at = row
        if created_at is not None:
            day = created_at.date()
            if day >= window_start:
                created_counts[day] = created_counts.get(day, 0) + 1
        if first_response_at is not None and created_at is not None:
            first_response_deltas.append(
                (first_response_at - created_at).total_seconds() / 3600.0
            )
        if resolved_at is not None and created_at is not None:
            resolution_deltas.append(
                (resolved_at - created_at).total_seconds() / 3600.0
            )
            day = resolved_at.date()
            if day >= window_start:
                resolved_counts[day] = resolved_counts.get(day, 0) + 1
        if sla_due_at is None:
            continue
        if status in resolved_values:
            # No resolved_at -> outcome unknown; neither bucket counts it.
            if resolved_at is not None:
                if resolved_at <= sla_due_at:
                    resolved_on_time += 1
                else:
                    resolved_late += 1
        elif status in open_values:
            if sla_due_at < ref:
                open_overdue += 1
            else:
                open_within += 1

    daily = [
        DailySlice(
            day=(window_start + timedelta(days=i)).isoformat(),
            created=created_counts.get(window_start + timedelta(days=i), 0),
            resolved=resolved_counts.get(window_start + timedelta(days=i), 0),
        )
        for i in range(days)
    ]

    return AnalyticsOverview(
        total=counts["total"],
        open=counts["open"],
        resolved=counts["resolved"],
        escalated=counts["escalated"],
        by_priority=by_priority,
        by_category=by_category,
        by_department=by_department,
        daily=daily,
        avg_first_response_hours=_avg(first_response_deltas),
        avg_resolution_hours=_avg(resolution_deltas),
        sla=SlaHealth(
            resolved_on_time=resolved_on_time,
            resolved_late=resolved_late,
            open_overdue=open_overdue,
            open_within_sla=open_within,
        ),
    )