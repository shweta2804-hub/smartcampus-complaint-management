"""Analytics API schemas (Phase 15).

Every slice is a plain (label, count) pair so the UI can render simple bars
without a chart library. ``daily`` is always zero-filled for the requested
window, so the response shape is deterministic.
"""

from __future__ import annotations

from pydantic import BaseModel


class PrioritySlice(BaseModel):
    priority: str
    count: int


class CategorySlice(BaseModel):
    category: str
    count: int


class DepartmentSlice(BaseModel):
    department: str
    count: int


class DailySlice(BaseModel):
    """One UTC calendar day; ISO date string, e.g. ``2026-09-14``."""

    day: str
    created: int
    resolved: int


class SlaHealth(BaseModel):
    """SLA outcomes over complaints that carry an SLA stamp.

    ``resolved_on_time``/``resolved_late`` cover resolved complaints with a
    deadline; complaints resolved without an SLA stamp count in neither.
    ``open_overdue``/``open_within_sla`` cover still-open or escalated ones.
    """

    resolved_on_time: int
    resolved_late: int
    open_overdue: int
    open_within_sla: int


class AnalyticsOverview(BaseModel):
    total: int
    open: int
    resolved: int
    escalated: int
    by_priority: list[PrioritySlice]
    by_category: list[CategorySlice]
    by_department: list[DepartmentSlice]
    daily: list[DailySlice]
    avg_first_response_hours: float | None
    avg_resolution_hours: float | None
    sla: SlaHealth