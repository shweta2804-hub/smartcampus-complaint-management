"""Assignment + staff-workload schemas (Phase 9).

Follows the Phase 5 conventions: ``extra="forbid"`` on request schemas so a
client can never smuggle protected system fields, and slim embedded user
references (never email/roll/PII material) on read models.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.complaints import ComplaintUserRef


class AssignmentRequest(BaseModel):
    """POST /complaints/{id}/assign request body.

    ``assignee_id=None`` (or the key omitted) → automatic assignment: the
    routing engine picks the department and the assignment engine picks the
    least-busy staff member. ``assignee_id`` set → manual assignment, or a
    reassignment when the complaint already has an assignee.
    """

    model_config = ConfigDict(extra="forbid")

    assignee_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("notes", mode="before")
    @classmethod
    def _strip_notes(cls, value):
        """Trim so blank-after-trim notes are stored as ``None``."""
        if value is None or not isinstance(value, str):
            return value
        value = value.strip()
        return value or None


class StaffWorkloadOut(BaseModel):
    """One row of ``GET /staff/workload`` — a staff member's open workload."""

    user_id: uuid.UUID
    full_name: str
    email: str
    department_id: uuid.UUID | None
    open_count: int


class StaffWorkloadResponse(BaseModel):
    """Envelope for ``GET /staff/workload``."""

    items: list[StaffWorkloadOut]
    total: int
