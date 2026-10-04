"""SLA + escalation endpoints (Phase 11).

- ``/sla-rules``            — reference-data CRUD (reads any authenticated user,
                              mutations ADMIN) following the categories.py pattern.
- ``/complaints/{id}/sla``  — point-in-time SLA evaluation (view permission).
- ``/complaints/{id}/escalate`` — explicit SLA escalation (management permission,
                              same as the other complaint mutations; a student can
                              never escalate someone else's complaint).
- ``/sla-rules/run-escalation-pass`` — ADMIN sweep over all due complaints; this
                              is the callable entry point the Phase 12 worker
                              watchdog will invoke on a schedule.

All state changes go through :mod:`app.services.sla_service`, which uses the
existing status-history / assignment-history / audit writers — no second audit
trail is created here.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.complaints import _ensure_manage, _ensure_view, _get_complaint
from app.api.v1.dependencies import require_admin, require_authenticated_user, require_roles
from app.core import permissions
from app.db.session import get_db
from app.models.identity import Role, User
from app.models.organization import ComplaintCategory
from app.models.sla import SlaRule
from app.schemas.sla import (
    EscalationPassOut,
    EscalationResultOut,
    SlaEvaluationOut,
    SlaRuleCreate,
    SlaRuleOut,
    SlaRuleUpdate,
    SlaState,
)
from app.services.sla_service import (
    escalate_complaint,
    evaluate_complaint,
    run_escalation_pass,
)

sla_rules_router = APIRouter(prefix="/sla-rules", tags=["sla"])
complaint_sla_router = APIRouter(tags=["sla"])


def _to_out(rule: SlaRule, db: Session | None = None) -> SlaRuleOut:
    escalation_target_role_code = None
    if rule.escalation_target_role_id is not None and db is not None:
        role = db.get(Role, rule.escalation_target_role_id)
        escalation_target_role_code = role.code if role else None
    return SlaRuleOut(
        id=rule.id,
        name=rule.name,
        category_id=rule.category_id,
        category_code=rule.category.code if rule.category else None,
        category_name=rule.category.name if rule.category else None,
        priority=rule.priority,
        resolve_within_hours=rule.resolve_within_hours,
        warning_at_pct=rule.warning_at_pct,
        escalate_after_hours=rule.escalate_after_hours,
        escalation_target_role_id=rule.escalation_target_role_id,
        escalation_target_role_code=escalation_target_role_code,
        is_active=rule.is_active,
        created_at=rule.created_at,
        updated_at=rule.updated_at,
    )


def _get_rule_or_404(db: Session, rule_id: uuid.UUID) -> SlaRule:
    rule = db.get(SlaRule, rule_id)
    if rule is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="SLA rule not found."
        )
    return rule


def _validate_category(db: Session, category_id: uuid.UUID | None) -> None:
    if category_id is None:
        return
    category = db.get(ComplaintCategory, category_id)
    if category is None or not category.is_active:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Unknown or inactive category.",
        )


def _validate_role(db: Session, role_id: int | None) -> None:
    if role_id is None:
        return
    if db.get(Role, role_id) is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Unknown escalation target role.",
        )


# --- SLA rule CRUD ------------------------------------------------------------

SLA_RULE_READ_ROLES = (
    permissions.STAFF,
    permissions.DEPARTMENT_HEAD,
    permissions.PBL_COORDINATOR,
    permissions.ADMIN,
)
"""SLA rule rows are operational configuration (resolve windows, warning
percentages, escalation targets). Students never consume them — the complaint
SLA panel reads ``GET /complaints/{id}/sla`` instead, which stays available to
everybody who may view the complaint — so the rule list is restricted to the
roles that actually manage service levels. Writes remain ADMIN-only."""


@sla_rules_router.get("", response_model=list[SlaRuleOut])
def list_sla_rules(
    category_id: uuid.UUID | None = None,
    priority: str | None = None,
    is_active: bool | None = None,
    db: Session = Depends(get_db),
    _current: User = Depends(require_roles(*SLA_RULE_READ_ROLES)),
) -> list[SlaRuleOut]:
    """List SLA rules, optionally filtered by category/priority/status."""
    stmt = select(SlaRule).order_by(SlaRule.name)
    if category_id is not None:
        stmt = stmt.where(SlaRule.category_id == category_id)
    if priority is not None:
        stmt = stmt.where(SlaRule.priority == priority)
    if is_active is not None:
        stmt = stmt.where(SlaRule.is_active.is_(is_active))
    return [_to_out(rule, db) for rule in db.scalars(stmt).all()]


@sla_rules_router.post("", response_model=SlaRuleOut, status_code=status.HTTP_201_CREATED)
def create_sla_rule(
    payload: SlaRuleCreate,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
) -> SlaRuleOut:
    """Create an SLA rule (ADMIN)."""
    _validate_category(db, payload.category_id)
    _validate_role(db, payload.escalation_target_role_id)
    rule = SlaRule(
        name=payload.name,
        category_id=payload.category_id,
        priority=payload.priority,
        resolve_within_hours=payload.resolve_within_hours,
        warning_at_pct=payload.warning_at_pct,
        escalate_after_hours=payload.escalate_after_hours,
        escalation_target_role_id=payload.escalation_target_role_id,
        is_active=payload.is_active,
    )
    db.add(rule)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="SLA rule could not be created.",
        )
    db.refresh(rule)
    return _to_out(rule, db)


@sla_rules_router.get("/{rule_id}", response_model=SlaRuleOut)
def get_sla_rule(
    rule_id: uuid.UUID,
    db: Session = Depends(get_db),
    _current: User = Depends(require_roles(*SLA_RULE_READ_ROLES)),
) -> SlaRuleOut:
    """Fetch one SLA rule by ID."""
    return _to_out(_get_rule_or_404(db, rule_id), db)


@sla_rules_router.patch("/{rule_id}", response_model=SlaRuleOut)
def update_sla_rule(
    rule_id: uuid.UUID,
    payload: SlaRuleUpdate,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
) -> SlaRuleOut:
    """Update an SLA rule (ADMIN). Fields absent from the body stay unchanged."""
    rule = _get_rule_or_404(db, rule_id)
    fields = payload.model_fields_set
    if "category_id" in fields:
        _validate_category(db, payload.category_id)
        rule.category_id = payload.category_id
    if "escalation_target_role_id" in fields:
        _validate_role(db, payload.escalation_target_role_id)
        rule.escalation_target_role_id = payload.escalation_target_role_id
    for attr in ("name", "priority", "resolve_within_hours", "warning_at_pct",
                 "escalate_after_hours", "is_active"):
        if attr in fields and getattr(payload, attr) is not None:
            setattr(rule, attr, getattr(payload, attr))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="SLA rule could not be updated.",
        )
    db.refresh(rule)
    return _to_out(rule, db)

# --- complaint-level SLA evaluation + escalation -------------------------------


@complaint_sla_router.get("/complaints/{complaint_id}/sla", response_model=SlaEvaluationOut)
def get_complaint_sla(
    complaint_id: uuid.UUID,
    db: Session = Depends(get_db),
    current: User = Depends(require_authenticated_user),
) -> SlaEvaluationOut:
    """Point-in-time SLA state of a complaint (same read access as its detail)."""
    complaint = _get_complaint(db, complaint_id)
    _ensure_view(current, complaint)
    evaluation = evaluate_complaint(db, complaint, now=datetime.now(timezone.utc))
    return SlaEvaluationOut(
        complaint_id=evaluation.complaint_id,
        state=SlaState(evaluation.state),
        sla_due_at=evaluation.sla_due_at,
        warning_at=evaluation.warning_at,
        escalate_at=evaluation.escalate_at,
        resolved_at=evaluation.resolved_at,
        escalated_count=complaint.escalated_count,
        evaluated_at=evaluation.now,
        rule_name=evaluation.rule_name,
        reason=evaluation.reason,
    )


@complaint_sla_router.post(
    "/complaints/{complaint_id}/escalate", response_model=EscalationResultOut
)
def escalate_single_complaint(
    complaint_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    current: User = Depends(require_authenticated_user),
) -> EscalationResultOut:
    """Escalate one complaint per its SLA rule (management permission).

    Idempotent: re-invoking does nothing until the escalation condition is
    re-reached (it never re-fires for an already ESCALATED / terminal complaint).
    """
    complaint = _get_complaint(db, complaint_id)
    _ensure_manage(current, complaint)
    result = escalate_complaint(db, complaint, actor=current, request=request)
    db.commit()
    return EscalationResultOut(
        complaint_id=result.complaint_id,
        escalated=result.escalated,
        reason=result.reason,
        target_role_code=result.target_role_code,
        target_user_id=result.target_user_id,
    )


@complaint_sla_router.post(
    "/sla-rules/run-escalation-pass", response_model=EscalationPassOut
)
def run_escalation(
    request: Request,
    db: Session = Depends(get_db),
    current: User = Depends(require_admin),
) -> EscalationPassOut:
    """Sweep every open SLA-stamped complaint and escalate those due (ADMIN).

    Phase 12's worker watchdog will call the same service function on a
    schedule; this endpoint exposes it explicitly for authorised use.
    """
    results = run_escalation_pass(db, actor=current, request=request)
    db.commit()
    escalated = sum(1 for r in results if r.escalated)
    return EscalationPassOut(
        evaluated=len(results),
        escalated=escalated,
        results=[
            EscalationResultOut(
                complaint_id=r.complaint_id,
                escalated=r.escalated,
                reason=r.reason,
                target_role_code=r.target_role_code,
                target_user_id=r.target_user_id,
            )
            for r in results
        ],
    )
