"""Department-management schemas (Phase 4).

Departments are reference data: ``code`` is the immutable natural key used by
seeds, registration and routing; ``name`` is unique too (DB-enforced). ``head``
is the department-leadership link from the Phase 2 schema
(``departments.head_user_id``).
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field, field_validator


class DepartmentRef(BaseModel):
    """Slim embedded reference (used by categories and user payloads)."""

    id: uuid.UUID
    name: str
    code: str


class DepartmentCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    code: str = Field(min_length=2, max_length=40, pattern=r"^[A-Z][A-Z0-9_]*$")
    description: str | None = Field(default=None, max_length=2000)
    head_user_id: uuid.UUID | None = None

    @field_validator("description")
    @classmethod
    def _strip(cls, value: str | None) -> str | None:
        return value.strip() if value else value


class DepartmentUpdate(BaseModel):
    """PATCH /departments/{id} — ``code`` is immutable.

    ``head_user_id`` uses explicit-null semantics: absent = unchanged,
    ``null`` = clear the head. The router reads ``model_fields_set``.
    """

    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    is_active: bool | None = None
    head_user_id: uuid.UUID | None = None

    @field_validator("description")
    @classmethod
    def _strip(cls, value: str | None) -> str | None:
        return value.strip() if value else value


class DepartmentOut(DepartmentRef):
    is_active: bool
    description: str | None
    head_user_id: uuid.UUID | None
    head_name: str | None
    created_at: datetime
    updated_at: datetime