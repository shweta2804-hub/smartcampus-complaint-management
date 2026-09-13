"""Phase 11 — complaints.escalated_count for SLA escalation tracking.

DEVELOPMENT_PLAN.md Phase 11 explicitly lists ``complaints.escalated_count``
as a DB change (``sla_due_at`` and the ``sla_rules`` table already exist from
Phase 2). The counter records how many times a complaint has been escalated;
repeated-escalation *prevention* itself is handled by the complaint status
(ESCALATED is not re-escalatable), never by resetting this counter.

Revision ID: e5f6a7b8c9d0
Revises: 469efd093aa6
Create Date: 2026-09-11
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "e5f6a7b8c9d0"
down_revision = "469efd093aa6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "complaints",
        sa.Column("escalated_count", sa.Integer(), server_default="0", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("complaints", "escalated_count")
