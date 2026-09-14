"""Notification inbox endpoints (Phase 13).

Recipients read their own notifications only — every query is scoped to the
authenticated user, so one user can never see another's inbox. No new tables:
rows are written by ``notification_service`` during the complaint lifecycle.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.v1.dependencies import require_authenticated_user
from app.db.session import get_db
from app.models.identity import User
from app.models.notification import Notification
from app.schemas.notifications import NotificationListResponse, NotificationOut

router = APIRouter(prefix="/notifications", tags=["notifications"])


def _own_or_404(db: Session, user: User, notification_id: uuid.UUID) -> Notification:
    notification = db.get(Notification, notification_id)
    if notification is None or notification.user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found."
        )
    return notification


@router.get("", response_model=NotificationListResponse)
def list_notifications(
    unread_only: bool = Query(default=False),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    current: User = Depends(require_authenticated_user),
) -> NotificationListResponse:
    """List the caller's own notifications (newest first)."""
    stmt = (
        select(Notification)
        .where(Notification.user_id == current.id)
        .order_by(Notification.created_at.desc())
    )
    if unread_only:
        stmt = stmt.where(Notification.is_read.is_(False))
    total = (
        db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
        or 0
    )
    unread = (
        db.scalar(
            select(func.count())
            .select_from(Notification.__table__)
            .where(Notification.user_id == current.id, Notification.is_read.is_(False))
        )
        or 0
    )
    rows = db.scalars(stmt.limit(limit)).all()
    return NotificationListResponse(
        items=[NotificationOut.model_validate(r) for r in rows],
        total=total,
        unread=unread,
    )


@router.post("/{notification_id}/read", response_model=NotificationOut)
def mark_read(
    notification_id: uuid.UUID,
    db: Session = Depends(get_db),
    current: User = Depends(require_authenticated_user),
) -> NotificationOut:
    """Mark one of the caller's notifications as read (idempotent)."""
    notification = _own_or_404(db, current, notification_id)
    notification.is_read = True  # type: ignore[assignment]
    db.commit()
    db.refresh(notification)
    return NotificationOut.model_validate(notification)
