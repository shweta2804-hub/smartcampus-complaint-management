"""Dashboard schemas (Phase 14)."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.enums import SmartPriority, SmartStatus


class SlaRiskItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    ticket_number: str
    title: str
    status: SmartStatus
    priority: SmartPriority
    sla_due_at: datetime | None
    overdue: bool
    assigned_to_name: str | None = None


class StudentDashboardOut(BaseModel):
    total: int
    open: int
    resolved: int
    escalated: int
    sla_risk: list[SlaRiskItem]


class StaffDashboardOut(BaseModel):
    total: int
    open: int
    resolved: int
    escalated: int
    sla_risk: list[SlaRiskItem]


class AdminDashboardOut(BaseModel):
    total: int
    open: int
    resolved: int
    escalated: int
    unassigned_open: int
    sla_risk: list[SlaRiskItem]
    open_by_department: list[dict]
