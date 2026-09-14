"""SLA + Escalation service (Phase 11).

Deterministic SLA rule selection, deadline calculation, SLA state evaluation
and escalation.  No background scheduling — the caller decides when to invoke
these functions.  Phase 12 will wire a Redis/worker watchdog that calls
``run_escalation_pass`` on a 60-second tick.

Rule-selection precedence (most specific first):
  1. Active rule matching both category_id AND priority.
  2. Active rule matching category_id only (any priority on the rule).
  3. Active rule matching priority only (category_id = NULL) — seeded default.
  4. None — no rule configured; caller must NOT invent SLA values.

SLA state (computed, never stored as a column):
  NO_SLA        — complaint has no sla_due_at / sla_rule_id
  ON_TRACK      — not yet at the warning threshold
  WARNING       — past warning time, not yet breached
  BREACHED      — past sla_due_at, complaint still open
  RESOLVED_OK   — resolved at or before deadline
  RESOLVED_LATE — resolved after deadline
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import permissions
from app.models.complaint import (
    AssignmentHistory,
    Complaint,
    ComplaintStatusHistory,
)
from app.models.enums import SmartPriority, SmartStatus
from app.models.identity import Role, User
from app.models.sla import SlaRule
from app.schemas.sla import SlaState
from app.services.audit import record_complaint_audit
from app.services.assignment_service import ACTIVE_STATUSES

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

TERMINAL_STATUSES: frozenset[SmartStatus] = frozenset(
    {SmartStatus.RESOLVED, SmartStatus.CLOSED, SmartStatus.REJECTED}
)

ESCALATABLE_STATUSES: frozenset[SmartStatus] = frozenset(
    {
        SmartStatus.SUBMITTED,
        SmartStatus.CLASSIFIED,
        SmartStatus.ASSIGNED,
        SmartStatus.IN_PROGRESS,
    }
)


# ---------------------------------------------------------------------------
# Result dataclasses
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SlaEvaluation:
    """Point-in-time SLA evaluation for one complaint."""

    complaint_id: uuid.UUID
    state: SlaState
    sla_due_at: datetime | None
    warning_at: datetime | None
    escalate_at: datetime | None
    resolved_at: datetime | None
    now: datetime
    rule_name: str | None = None
    reason: str = ""


@dataclass
class EscalationResult:
    """Result of a single escalation operation."""

    complaint_id: uuid.UUID
    escalated: bool
    reason: str
    target_role_code: str | None = None
    target_user_id: uuid.UUID | None = None


# ---------------------------------------------------------------------------
# Rule selection
# ---------------------------------------------------------------------------


def select_sla_rule(
    db: Session,
    *,
    category_id: uuid.UUID | None,
    priority: SmartPriority,
) -> SlaRule | None:
    """Return the most-specific active SLA rule for (category, priority).

    Precedence:
      1. category_id + priority  (most specific)
      2. category_id only        (category default, any priority on the rule)
      3. priority only           (global priority default — seeded)
      4. None                    (no rule configured)
    """
    if category_id is not None:
        # 1. Exact category + priority match.
        rule = db.scalar(
            select(SlaRule).where(
                SlaRule.category_id == category_id,
                SlaRule.priority == priority,
                SlaRule.is_active.is_(True),
            )
        )
        if rule is not None:
            return rule

        # 2. Category only (any priority value stored on the rule).
        rule = db.scalar(
            select(SlaRule).where(
                SlaRule.category_id == category_id,
                SlaRule.is_active.is_(True),
            )
        )
        if rule is not None:
            return rule

    # 3. Priority only (seeded global defaults, category_id IS NULL).
    rule = db.scalar(
        select(SlaRule).where(
            SlaRule.category_id.is_(None),
            SlaRule.priority == priority,
            SlaRule.is_active.is_(True),
        )
    )
    return rule  # None when nothing is configured


# ---------------------------------------------------------------------------
# Deadline helpers
# ---------------------------------------------------------------------------


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def calculate_sla_due_at(
    start_time: datetime,
    resolve_within_hours: Decimal,
) -> datetime:
    """Timezone-aware SLA deadline = start + resolve_within_hours."""
    return _ensure_utc(start_time) + timedelta(hours=float(resolve_within_hours))


def calculate_warning_at(
    start_time: datetime,
    resolve_within_hours: Decimal,
    warning_at_pct: Decimal,
) -> datetime:
    """Warning threshold = start + (resolve_within_hours × warning_at_pct)."""
    hours = float(resolve_within_hours) * float(warning_at_pct)
    return _ensure_utc(start_time) + timedelta(hours=hours)


def calculate_escalate_at(
    start_time: datetime,
    escalate_after_hours: Decimal | None,
) -> datetime | None:
    """Escalation trigger time (None if the rule has no escalation window)."""
    if escalate_after_hours is None:
        return None
    return _ensure_utc(start_time) + timedelta(hours=float(escalate_after_hours))


# ---------------------------------------------------------------------------
# SLA evaluation (pure computation over existing columns)
# ---------------------------------------------------------------------------


def evaluate_complaint(db: Session, complaint: Complaint, *, now: datetime) -> SlaEvaluation:
    """Classify one complaint into a deterministic SLA state.

    ``now`` is injected by the caller (API or tests) so evaluation never
    depends on wall-clock time. States:

    - ``NO_SLA``        — no rule/deadline was stamped for this complaint.
    - ``RESOLVED_OK``   — terminal complaint, resolved at/before the deadline
                          (or closed/rejected without a resolution timestamp).
    - ``RESOLVED_LATE`` — terminal complaint resolved *after* the deadline.
    - ``BREACHED``      — still open and past ``sla_due_at``.
    - ``WARNING``       — still open, past the ``warning_at_pct`` threshold.
    - ``ON_TRACK``      — still open, before the warning threshold.
    """
    rule = db.get(SlaRule, complaint.sla_rule_id) if complaint.sla_rule_id else None
    now = _ensure_utc(now)

    if complaint.sla_due_at is None:
        return SlaEvaluation(
            complaint_id=complaint.id,
            state=SlaState.NO_SLA,
            sla_due_at=None,
            warning_at=None,
            escalate_at=None,
            resolved_at=None,
            now=now,
            rule_name=rule.name if rule else None,
            reason="No SLA rule is configured for this complaint.",
        )

    due_at = _ensure_utc(complaint.sla_due_at)
    start_time = complaint.created_at if complaint.created_at is not None else now
    warning_at = (
        calculate_warning_at(start_time, rule.resolve_within_hours, rule.warning_at_pct)
        if rule is not None
        else None
    )
    escalate_at = (
        calculate_escalate_at(start_time, rule.escalate_after_hours)
        if rule is not None
        else None
    )
    resolved_at = (
        _ensure_utc(complaint.resolved_at) if complaint.resolved_at is not None else None
    )

    if complaint.status in TERMINAL_STATUSES:
        # A complaint that is no longer open is never *currently* breached;
        # lateness is only provable with a resolution timestamp.
        if resolved_at is not None and resolved_at > due_at:
            state, reason = SlaState.RESOLVED_LATE, "Resolved after the SLA deadline."
        else:
            state, reason = SlaState.RESOLVED_OK, "Closed within the SLA window."
    elif now > due_at:
        state, reason = SlaState.BREACHED, "Past the SLA deadline while still open."
    elif warning_at is not None and now >= warning_at:
        state, reason = SlaState.WARNING, "Past the configured warning threshold."
    else:
        state, reason = SlaState.ON_TRACK, "Within the SLA window."

    return SlaEvaluation(
        complaint_id=complaint.id,
        state=state,
        sla_due_at=due_at,
        warning_at=warning_at,
        escalate_at=escalate_at,
        resolved_at=resolved_at,
        now=now,
        rule_name=rule.name if rule else None,
        reason=reason,
    )


# ---------------------------------------------------------------------------
# SLA assignment (creation integration)
# ---------------------------------------------------------------------------


def apply_sla_to_complaint(
    db: Session, complaint: Complaint, *, now: datetime | None = None
) -> SlaRule | None:
    """Select the most specific active rule for a complaint and stamp its deadline.

    Called from the create pipeline *after* the final category + priority are
    known (Phases 7/8) and after ``flush()`` so ``created_at`` — the SLA clock
    reference — is materialised. Idempotent: an already-stamped complaint is
    never overwritten.
    """
    if complaint.sla_due_at is not None:
        return None  # never overwrite an existing SLA deadline
    rule = select_sla_rule(
        db, category_id=complaint.category_id, priority=complaint.priority
    )
    if rule is None:
        return None  # no rule configured — do not invent SLA values
    start_time = complaint.created_at or (now or datetime.now(timezone.utc))
    complaint.sla_rule_id = rule.id  # type: ignore[assignment]
    complaint.sla_due_at = calculate_sla_due_at(start_time, rule.resolve_within_hours)
    return rule



# ---------------------------------------------------------------------------
# Escalation engine (callable service — automated execution is Phase 12)
# ---------------------------------------------------------------------------


def is_escalation_due(complaint: Complaint, rule: SlaRule, *, now: datetime) -> bool:
    """Escalation trigger check for one complaint under one SLA rule.

    The trigger time is ``complaint.created_at + rule.escalate_after_hours``
    when the rule defines an escalation window, otherwise the SLA deadline
    itself (``sla_due_at``). The clock reference is the same creation time the
    deadline was computed from, so the whole system stays consistent.
    """
    if complaint.sla_due_at is None:
        return False
    start_time = complaint.created_at or _ensure_utc(now)
    escalate_at = calculate_escalate_at(start_time, rule.escalate_after_hours)
    trigger = escalate_at if escalate_at is not None else _ensure_utc(complaint.sla_due_at)
    return _ensure_utc(now) >= trigger


def _escalation_target(db: Session, rule: SlaRule) -> tuple[User | None, str | None]:
    """Resolve the escalation recipient for a rule (deterministic).

    Returns ``(target_user, target_role_code)``:

    - ``target_role_code`` — the code of ``rule.escalation_target_role_id``
      (``None`` when the rule configures no target role).
    - ``target_user`` — the least-busy *active* member of that role (open
      complaint count ascending, ties broken by smallest user id — the same
      deterministic pick the Phase 9 Assignment Engine uses). ``None`` when the
      configured role has no active members.
    """
    if rule.escalation_target_role_id is None:
        return None, None
    role = db.get(Role, rule.escalation_target_role_id)
    if role is None:
        return None, None

    users = db.scalars(
        select(User).where(
            User.role_id == role.id,
            User.is_active.is_(True),
        )
    ).all()
    if not users:
        return None, role.code

    # Open-complaint counts per candidate (one grouped query; STAFF semantics
    # as in the workload engine — other roles simply count as zero).
    rows = db.execute(
        select(Complaint.assigned_to, func.count())
        .where(
            Complaint.assigned_to.in_([u.id for u in users]),
            Complaint.status.in_(ACTIVE_STATUSES),
        )
        .group_by(Complaint.assigned_to)
    ).all()
    counts = {user_id: count for user_id, count in rows}

    def _workload_key(user: User) -> tuple[int, str]:
        return counts.get(user.id, 0), str(user.id)

    return min(users, key=_workload_key), role.code


def escalate_complaint(
    db: Session,
    complaint: Complaint,
    *,
    actor: User | None = None,
    now: datetime | None = None,
    request: Request | None = None,
) -> EscalationResult:
    """Escalate one complaint according to its SLA rule (idempotent, callable).

    The configured condition is ``now >= created_at + escalate_after_hours``
    (falling back to the SLA deadline when the rule sets no window). The
    operation is a **no-op** — never duplicating state — when the complaint:

    - has no SLA rule / deadline,
    - is already ``ESCALATED`` or in a terminal status (RESOLVED/REJECTED/CLOSED),
    - has not reached its escalation trigger yet.

    When it fires it records, through the *existing* workflow structures:

    1. ``complaint.status → ESCALATED`` (+ ``complaint_status_history`` row),
    2. ``assignment_history`` row with ``assignment_type='ESCALATION'``
       (target = least-busy active member of the rule's target role),
    3. ``escalated_count`` increment (plan-required escalation identity),
    4. a ``COMPLAINT.ESCALATE`` audit entry (old + new values).

    ``now`` is injectable for deterministic tests; ``actor`` is the user that
    triggered the escalation (``None`` = system/worker, recorded as such).
    """
    now = _ensure_utc(now) if now is not None else datetime.now(timezone.utc)
    rule = db.get(SlaRule, complaint.sla_rule_id) if complaint.sla_rule_id else None
    if rule is None:
        return EscalationResult(complaint.id, False, "Complaint has no SLA rule.")
    if complaint.status not in ESCALATABLE_STATUSES:
        return EscalationResult(
            complaint.id,
            False,
            f"Complaint in status {complaint.status.value} cannot be escalated.",
        )
    if not is_escalation_due(complaint, rule, now=now):
        return EscalationResult(
            complaint.id, False, "SLA escalation window has not been reached."
        )

    target_user, target_role_code = _escalation_target(db, rule)
    actor_id = actor.id if actor is not None else None
    previous_status = complaint.status
    previous_assignee = complaint.assigned_to

    complaint.status = SmartStatus.ESCALATED
    complaint.escalated_count = (complaint.escalated_count or 0) + 1
    if target_user is not None:
        complaint.assigned_to = target_user.id  # type: ignore[assignment]

    reason = (
        f"SLA escalation: rule '{rule.name}' triggered at {now.isoformat()}"
        + (
            f" (escalate after {rule.escalate_after_hours}h)."
            if rule.escalate_after_hours is not None
            else " (at the SLA deadline)."
        )
    )
    db.add(
        ComplaintStatusHistory(
            complaint_id=complaint.id,
            from_status=previous_status,
            to_status=SmartStatus.ESCALATED,
            changed_by=actor_id,
            comment=reason,
        )
    )
    if target_user is not None:
        db.add(
            AssignmentHistory(
                complaint_id=complaint.id,
                assigned_to=target_user.id,
                assigned_by=actor_id,
                assignment_type="ESCALATION",
                status="PENDING",
                notes=reason,
            )
        )
    db.flush()

    record_complaint_audit(
        db,
        user_id=actor_id,
        action="COMPLAINT.ESCALATE",
        entity_id=complaint.id,
        old_values={
            "status": previous_status.value,
            "assigned_to": str(previous_assignee) if previous_assignee else None,
        },
        new_values={
            "status": SmartStatus.ESCALATED.value,
            "assigned_to": str(target_user.id) if target_user is not None else None,
            "assignment_type": "ESCALATION" if target_user is not None else None,
            "sla_rule": rule.name,
            "target_role": target_role_code,
            "escalated_count": complaint.escalated_count,
        },
        request=request,
    )
    # Phase 13 — reporter + escalation target learn about the escalation.
    from app.services.notification_service import notify_escalated

    notify_escalated(db, complaint, target_user=target_user)
    db.flush()
    return EscalationResult(
        complaint_id=complaint.id,
        escalated=True,
        reason=reason,
        target_role_code=target_role_code,
        target_user_id=target_user.id if target_user is not None else None,
    )


def run_escalation_pass(
    db: Session,
    *,
    actor: User | None = None,
    now: datetime | None = None,
    request: Request | None = None,
) -> list[EscalationResult]:
    """Evaluate every open, SLA-stamped complaint and escalate those due.

    Deterministic iteration order (``ticket_number``, ``id``) so repeated runs
    behave identically. This is the entry point the Phase 12 worker watchdog
    will call on a schedule; Phase 11 exposes it as an explicit, authorized
    API/service operation only — no scheduling happens here.
    """
    now = _ensure_utc(now) if now is not None else datetime.now(timezone.utc)
    complaint_ids = db.scalars(
        select(Complaint.id)
        .where(
            Complaint.status.in_(ESCALATABLE_STATUSES),
            Complaint.sla_due_at.is_not(None),
        )
        .order_by(Complaint.ticket_number, Complaint.id)
    ).all()
    results: list[EscalationResult] = []
    for complaint_id in complaint_ids:
        complaint = db.get(Complaint, complaint_id)
        if complaint is None:  # pragma: no cover — deleted mid-sweep
            continue
        results.append(
            escalate_complaint(db, complaint, actor=actor, now=now, request=request)
        )
    return results