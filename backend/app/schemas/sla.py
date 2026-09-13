"""SLA + escalation schemas (Phase 11)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import SmartPriority


class SlaState(str, Enum):
    """Computed SLA state (never a database column - see sla_service)."""

    NO_SLA = "NO_SLA"
    ON_TRACK = "ON_TRACK"
    WARNING = "WARNING"
    BREACHED = "BREACHED"
    RESOLVED_OK = "RESOLVED_OK"
    RESOLVED_LATE = "RESOLVED_LATE"


class SlaRuleOut(BaseModel):
    """One SLA rule row (admin view; includes the referenced names)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    category_id: uuid.UUID | None
    category_code: str | None
    category_name: str | None
    priority: SmartPriority
    resolve_within_hours: Decimal
    warning_at_pct: Decimal
    escalate_after_hours: Decimal | None
    escalation_target_role_id: int | None
    escalation_target_role_code: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class SlaRuleCreate(BaseModel):
    """Contract for POST /sla-rules (ADMIN only)."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    category_id: uuid.UUID | None = None
    priority: SmartPriority
    resolve_within_hours: Decimal = Field(gt=0)
    warning_at_pct: Decimal = Field(default=Decimal("0.80"), gt=0, le=1)
    escalate_after_hours: Decimal | None = Field(default=None, gt=0)
    escalation_target_role_id: int | None = None
    is_active: bool = True

    @field_validator("name", mode="before")
    @classmethod
    def _strip(cls, value):
        return value.strip() if isinstance(value, str) else value


class SlaRuleUpdate(BaseModel):
    """Contract for PATCH /sla-rules/{id} (ADMIN only; partial update)."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=120)
    category_id: uuid.UUID | None = None
    priority: SmartPriority | None = None
    resolve_within_hours: Decimal | None = Field(default=None, gt=0)
    warning_at_pct: Decimal | None = Field(default=None, gt=0, le=1)
    escalate_after_hours: Decimal | None = Field(default=None, gt=0)
    escalation_target_role_id: int | None = None
    is_active: bool | None = None

    @field_validator("name", mode="before")
    @classmethod
    def _strip(cls, value):
        return value.strip() if isinstance(value, str) else value


class SlaEvaluationOut(BaseModel):
    """Point-in-time SLA evaluation for one complaint (GET /complaints/{id}/sla)."""

    complaint_id: uuid.UUID
    state: SlaState
    rule_name: str | None
    sla_due_at: datetime | None
    warning_at: datetime | None
    escalate_at: datetime | None
    resolved_at: datetime | None
    escalated_count: int
    evaluated_at: datetime | None = None
    reason: str


class EscalationResultOut(BaseModel):
    """Outcome of one escalation decision (POST /sla-rules/escalation-sweep item).

    ``escalated=False`` entries are skipped complaints - the batch sweep is
    intentionally non-raising so one ineligible complaint never aborts a run;
    the machine-readable reason explains every skip.
    """

    complaint_id: uuid.UUID
    escalated: bool
    reason: str
    target_role_code: str | None = None
    target_user_id: uuid.UUID | None = None


class EscalationPassOut(BaseModel):
    """Outcome of POST /sla-rules/run-escalation-pass (ADMIN sweep)."""

    evaluated: int
    escalated: int
    results: list[EscalationResultOut]
