"""Reusable ORM mixins (UUID PK + timestamps).

- UUID primary keys: ``Uuid`` type column with a Python-side ``uuid.uuid4()``
  default **and** a database-side ``gen_random_uuid()`` default (core
  PostgreSQL ≥ 13 function — no extension, provider independent).
- Timestamps: ``TIMESTAMPTZ`` via ``DateTime(timezone=True)``.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Uuid, func, text
from sqlalchemy.orm import Mapped, mapped_column


class UUIDPrimaryKeyMixin:
    """``id UUID PRIMARY KEY DEFAULT gen_random_uuid()``."""

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )


class TimestampMixin:
    """``created_at`` / ``updated_at`` as timezone-aware TIMESTAMPTZ columns."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class CreatedAtMixin:
    """Append-only tables: only ``created_at``."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )