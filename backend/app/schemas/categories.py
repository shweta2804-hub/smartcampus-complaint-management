"""Complaint-category management schemas (Phase 4).

Categories are pure reference data in this phase (classification arrives with
the Smart Engine in Phase 7). ``code`` is the immutable natural key; every
category points at its default department (NOT NULL + RESTRICT in the Phase 2
schema), so creation/update must validate that reference.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.schemas.departments import DepartmentRef


class CategoryCreate(BaseModel):
    code: str = Field(min_length=2, max_length=50, pattern=r"^[A-Z][A-Z0-9_]*$")
    name: str = Field(min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    default_department_id: uuid.UUID

    @field_validator("description")
    @classmethod
    def _strip(cls, value: str | None) -> str | None:
        return value.strip() if value else value


class CategoryUpdate(BaseModel):
    """PATCH /categories/{id} — ``code`` is immutable.

    ``default_department_id`` uses explicit-null semantics: absent = unchanged
    (the column is NOT NULL, so ``null`` is rejected by the router, not used to
    clear).
    """

    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    default_department_id: uuid.UUID | None = None
    is_active: bool | None = None

    @field_validator("description")
    @classmethod
    def _strip(cls, value: str | None) -> str | None:
        return value.strip() if value else value


class CategoryOut(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    description: str | None
    is_active: bool
    default_department: DepartmentRef
    created_at: datetime
    updated_at: datetime