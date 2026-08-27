"""Shared enums + reusable SQLAlchemy type instances.

Python-level string enums are the ORM-facing vocabulary; the native PostgreSQL
ENUM types are created once (``smartstatus``, ``smartpriority``,
``smartseverity``) and reused by every column so the DB enforces value
validity at the constraint level (see DATABASE_SCHEMA.md "Enums").
"""

from __future__ import annotations

import enum

from sqlalchemy import Enum as SAEnum


class SmartStatus(str, enum.Enum):
    """Complaint workflow states (ways: SUBMITTED → … → CLOSED)."""

    SUBMITTED = "SUBMITTED"
    CLASSIFIED = "CLASSIFIED"
    ASSIGNED = "ASSIGNED"
    IN_PROGRESS = "IN_PROGRESS"
    RESOLVED = "RESOLVED"
    REJECTED = "REJECTED"
    ESCALATED = "ESCALATED"
    CLOSED = "CLOSED"


class SmartPriority(str, enum.Enum):
    """Priority tiers used for SLA rule lookup and escalation."""

    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class SmartSeverity(str, enum.Enum):
    """Reporter-chosen impact severity."""

    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


# Reusable SQLAlchemy enum type instances (native PostgreSQL ENUMs). A single
# instance per type avoids duplicated CREATE TYPE during DDL generation.
smartstatus = SAEnum(SmartStatus, name="smartstatus", validate_strings=True)
smartpriority = SAEnum(SmartPriority, name="smartpriority", validate_strings=True)
smartseverity = SAEnum(SmartSeverity, name="smartseverity", validate_strings=True)

__all__ = [
    "SmartStatus",
    "SmartPriority",
    "SmartSeverity",
    "smartstatus",
    "smartpriority",
    "smartseverity",
]