"""Complaint-management schemas (Phase 5).

Complaint lifecycle contracts: creation, detail/list views, permitted updates,
status transition, comments and status history. ``extra="forbid"`` is used on
every request schema so a raw client can never smuggle protected system fields
(``reported_by``, ``status``, ``assigned_to``, ``priority_score``, SLA/duplicate
fields, ...) into the API — the given field is the entire contract.

Attachment support in this phase is *metadata-only* (the Phase 2 schema stores
file references, never binaries). :class:`AttachmentMeta` is the validation
contract for Phase 6's ``StorageService`` upload flow; today no upload endpoint
exists, so the schema documents the accepted metadata shape and
:class:`AttachmentOut` exposes the stored metadata on complaint read models.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import SmartPriority, SmartSeverity, SmartStatus
from app.schemas.departments import DepartmentRef


class CategoryRef(BaseModel):
    """Slim embedded category reference (id + natural keys)."""

    id: uuid.UUID
    code: str
    name: str


class ComplaintUserRef(BaseModel):
    """Slim embedded user reference — never email/roll/PII material."""

    id: uuid.UUID
    full_name: str


class ComplaintCreate(BaseModel):
    """POST /complaints — reporter is always the authenticated user.

    Only user-meaningful fields may be set. Every protected system field is
    excluded from the schema (and any attempt to send one is a 422 because of
    ``extra="forbid"``), so there is no way to impersonate, self-classify,
    self-route, or stamp SLA fields at creation time.

    ``category_id`` and ``department_id`` are both optional: when the reporter
    leaves them blank the Phase 7 classifier and the Phase 9 routing engine
    resolve the category and the department server-side, so the plain student
    flow only needs title/description/location. An explicitly supplied
    department always wins over automatic routing.
    """

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=3, max_length=10000)
    category_id: uuid.UUID | None = None
    issue: str | None = Field(default=None, min_length=1, max_length=100)
    location: str | None = Field(default=None, min_length=1, max_length=120)
    department_id: uuid.UUID | None = None
    severity: SmartSeverity = SmartSeverity.MEDIUM
    affected_users_count: int = Field(default=1, ge=1, le=1_000_000)
    priority: SmartPriority = SmartPriority.MEDIUM

    @field_validator("title", "description", "issue", "location", mode="before")
    @classmethod
    def _strip(cls, value):
        """Trim before validation so blank-after-trim fails the constraints.

        ``mode="before"`` matters: constraints (min_length etc.) then run on the
        stripped value, so ``"   "`` cannot slip past as ``None``/``""``.
        """
        if value is None or not isinstance(value, str):
            return value
        value = value.strip()
        return value or None
class ComplaintUpdate(BaseModel):
    """PATCH /complaints/{id} — permitted field updates only.

    Explicit-null semantics: ``category_id``/``issue``/``location`` may be
    cleared with ``null``; the router reads ``model_fields_set`` so an absent
    key is never treated as "clear". ``department_id`` is NOT NULL in the
    schema, so a ``null`` here is rejected by the router. ``priority``/``status``
    and all system fields are intentionally not part of this contract.
    """

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=3, max_length=200)
    description: str | None = Field(default=None, min_length=3, max_length=10000)
    category_id: uuid.UUID | None = None
    issue: str | None = Field(default=None, min_length=1, max_length=100)
    location: str | None = Field(default=None, min_length=1, max_length=120)
    department_id: uuid.UUID | None = None
    severity: SmartSeverity | None = None
    affected_users_count: int | None = Field(default=None, ge=1, le=1_000_000)

    @field_validator("title", "description", "issue", "location", mode="before")
    @classmethod
    def _strip(cls, value):
        if value is None or not isinstance(value, str):
            return value
        value = value.strip()
        return value or None


class StatusUpdateRequest(BaseModel):
    """PATCH /complaints/{id}/status — controlled status transition."""

    model_config = ConfigDict(extra="forbid")

    status: SmartStatus
    comment: str | None = Field(default=None, max_length=2000)

    @field_validator("comment", mode="before")
    @classmethod
    def _strip_comment(cls, value):
        if value is None or not isinstance(value, str):
            return value
        value = value.strip()
        return value or None


class ResolveRequest(BaseModel):
    """POST /complaints/{id}/resolve — optional note attached to the transition."""

    model_config = ConfigDict(extra="forbid")

    comment: str | None = Field(default=None, max_length=2000)

    @field_validator("comment", mode="before")
    @classmethod
    def _strip_comment(cls, value):
        if value is None or not isinstance(value, str):
            return value
        value = value.strip()
        return value or None


class CommentCreate(BaseModel):
    """POST /complaints/{id}/comments — public note; staff may mark internal."""

    model_config = ConfigDict(extra="forbid")

    body: str = Field(min_length=1, max_length=5000)
    is_internal: bool = False

    @field_validator("body", mode="before")
    @classmethod
    def _strip_body(cls, value):
        """Blank comments (e.g. ``"   "``) must fail min_length=1 after trim."""
        if value is None or not isinstance(value, str):
            return value
        value = value.strip()
        return value or None


class AttachmentMeta(BaseModel):
    """Validation contract for attachment metadata (Phase 6 StorageService).

    Mirrors the ``complaint_attachments`` columns exactly. No binary payload is
    accepted anywhere in Phase 5 — PostgreSQL stores metadata only.
    """

    model_config = ConfigDict(extra="forbid")

    file_name: str = Field(min_length=1, max_length=255)
    content_type: str = Field(min_length=1, max_length=120)
    storage_provider: str = Field(min_length=1, max_length=20, pattern=r"^[a-z0-9_-]+$")
    object_key: str = Field(min_length=1, max_length=500)
    file_size_bytes: int = Field(ge=0)
    sha256_hash: str = Field(pattern=r"^[0-9a-fA-F]{64}$")


class AttachmentOut(BaseModel):
    """Stored attachment metadata (read model)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    complaint_id: uuid.UUID
    uploaded_by: uuid.UUID
    file_name: str
    content_type: str
    storage_provider: str
    object_key: str
    file_size_bytes: int
    sha256_hash: str
    created_at: datetime


class ComplaintOut(BaseModel):
    """Full complaint detail/list item (internal notes never included here)."""

    id: uuid.UUID
    ticket_number: str
    title: str
    description: str
    category: CategoryRef | None
    issue: str | None
    location: str | None
    reporter: ComplaintUserRef
    department: DepartmentRef
    assigned_to: ComplaintUserRef | None
    priority: SmartPriority
    priority_score: Decimal | None
    severity: SmartSeverity
    affected_users_count: int
    status: SmartStatus
    is_duplicate: bool
    master_incident_id: uuid.UUID | None
    sla_due_at: datetime | None
    first_response_at: datetime | None
    resolved_at: datetime | None
    feedback_rating: int | None
    attachments: list[AttachmentOut]
    created_at: datetime
    updated_at: datetime


class ComplaintListResponse(BaseModel):
    """Paginated complaint list envelope."""

    items: list[ComplaintOut]
    total: int
    page: int
    limit: int
    pages: int


class CommentOut(BaseModel):
    """A complaint comment (author ref; internal flag used for filtering)."""

    id: uuid.UUID
    complaint_id: uuid.UUID
    author: ComplaintUserRef
    body: str
    is_internal: bool
    created_at: datetime


class StatusHistoryOut(BaseModel):
    """One append-only status transition record."""

    id: uuid.UUID
    complaint_id: uuid.UUID
    from_status: SmartStatus | None
    to_status: SmartStatus
    changed_by: uuid.UUID | None
    changed_by_name: str | None
    comment: str | None
    created_at: datetime


# (End of Phase 5 complaint schemas.)